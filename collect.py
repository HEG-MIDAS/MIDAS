#!/usr/bin/env python3
"""Récolte planifiée des sources de MIDAS (lancé par supercronic, voir docker/crontab).

    python3 collect.py climacity|sabra|vhg [--max-days N] [--dry-run]

Chaque source reprend là où ses fichiers s'arrêtent : on cherche la dernière heure présente dans
media/transformed/<Source>/<station>/<année>_<station>.csv (toutes stations confondues) et on
récolte de ce jour-là jusqu'à hier (Europe/Zurich), par tranches de --max-days jours. Une récolte
qui échoue est donc refaite au passage suivant, sans fichier de logs à rejouer.

Climacity ne fournit que les 48 dernières heures (tableau de bord Grafana public) : le script est
lancé sans dates et le rattrapage n'est pas possible.

Code de sortie non nul si une tranche a échoué (visible dans les logs du conteneur).
"""
import argparse
import datetime as dt
import os
import re
import subprocess
import sys
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.realpath(__file__))
TRANSFORMED = os.path.join(ROOT, 'media', 'transformed')
TZ = ZoneInfo('Europe/Zurich')
FILE_RE = re.compile(r'^(\d{4})_.+\.csv$')

SOURCES = {
    # source : (script, tranche par défaut en jours, date de départ si aucun fichier)
    'sabra': ('SABRA/sabra.py', 31, dt.date(2025, 9, 1)),
    'vhg': ('VHG/vhg.py', 31, dt.date(2024, 9, 1)),
}
FOLDERS = {'sabra': 'SABRA', 'vhg': 'VHG'}


def log(message: str) -> None:
    print('[collect {}] {}'.format(dt.datetime.now(TZ).strftime('%Y-%m-%d %H:%M:%S'), message), flush=True)


def last_date(source_folder: str):
    """Date de la dernière ligne datée, toutes stations confondues (None si aucun fichier)."""
    latest = None
    folder = os.path.join(TRANSFORMED, source_folder)
    if not os.path.isdir(folder):
        return None
    for station in os.listdir(folder):
        station_path = os.path.join(folder, station)
        if not os.path.isdir(station_path):
            continue
        files = sorted(f for f in os.listdir(station_path) if FILE_RE.match(f))
        if not files:
            continue
        with open(os.path.join(station_path, files[-1]), 'rb') as f:
            f.seek(0, os.SEEK_END)
            f.seek(max(0, f.tell() - 4096))
            lines = f.read().decode('utf-8', 'replace').splitlines()
        for line in reversed(lines):
            try:
                day = dt.datetime.strptime(line[:10], '%Y-%m-%d').date()
            except ValueError:
                continue
            latest = day if latest is None or day > latest else latest
            break
    return latest


def run(command: list, dry_run: bool) -> int:
    log('$ ' + ' '.join(command))
    if dry_run:
        return 0
    return subprocess.run(command, cwd=ROOT).returncode


def collect_range(source: str, max_days: int, dry_run: bool) -> int:
    script, default_days, fallback = SOURCES[source]
    max_days = max_days or default_days
    yesterday = dt.datetime.now(TZ).date() - dt.timedelta(days=1)
    last = last_date(FOLDERS[source])
    # le dernier jour présent est souvent incomplet : on le récolte à nouveau (la fusion remplace)
    start = last if last else fallback
    log('{} : dernières données le {}, récolte du {} au {}'.format(source, last, start, yesterday))
    if start > yesterday:
        log('{} : rien à récolter'.format(source))
        return 0
    failures = 0
    while start <= yesterday:
        end = min(start + dt.timedelta(days=max_days - 1), yesterday)
        if end.year != start.year:  # les scripts écrivent un fichier par année
            end = dt.date(start.year, 12, 31)
        if source == 'sabra' and not dry_run:
            remove_leftover_exports()
        before = last_date(FOLDERS[source])
        code = run([sys.executable, script, '-s', start.isoformat(), '-e', end.isoformat()], dry_run)
        if code != 0:
            failures += 1
            log('{} : échec du {} au {} (code {}), arrêt ; reprise au prochain passage'.format(source, start, end, code))
            break
        after = last_date(FOLDERS[source])
        if not dry_run and (after is None or (before is not None and after <= before)) and end > (before or start):
            # rien de neuf n'a été écrit : source muette ou accès refusé, inutile d'insister
            log('{} : aucune donnée nouvelle reçue pour le {} au {}, arrêt'.format(source, start, end))
            failures += 1
            break
        start = end + dt.timedelta(days=1)
    return failures


def remove_leftover_exports() -> None:
    """sabra.py traite tous les CSV de son dossier : ceux d'une récolte interrompue seraient fusionnés
    dans la mauvaise année."""
    folder = os.path.join(ROOT, 'SABRA')
    for name in os.listdir(folder):
        if name.endswith('.csv'):
            log('sabra : suppression de l\'export restant {}'.format(name))
            os.remove(os.path.join(folder, name))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('source', choices=['climacity', 'sabra', 'vhg'])
    parser.add_argument('--max-days', type=int, default=0, help='taille des tranches de rattrapage (jours)')
    parser.add_argument('--dry-run', action='store_true', help='affiche les commandes sans les lancer')
    args = parser.parse_args()
    if args.source == 'climacity':
        return 1 if run([sys.executable, 'Climacity/climacity.py'], args.dry_run) else 0
    return 1 if collect_range(args.source, args.max_days, args.dry_run) else 0


if __name__ == '__main__':
    sys.exit(main())
