#!/usr/bin/env python3
"""Récolte planifiée des sources de MIDAS (lancé par supercronic, voir docker/crontab).

    python3 collect.py <source> [--max-days N] [--dry-run]

Sources avec rattrapage (sabra, agrometeo, vhg-api) : on cherche la dernière heure présente dans
media/transformed/<Source>/<station>/<année>_<station>.csv (toutes stations confondues) et on
récolte de ce jour-là jusqu'à hier (Europe/Zurich), par tranches de --max-days jours. Une récolte
qui échoue est donc refaite au passage suivant, sans fichier de logs à rejouer.

Sources lancées sans dates, chaque script sait ce qu'il doit relire :
  climacity        tableau de bord Grafana public, 48 dernières heures seulement
  meteosuisse      fichiers « recent » + « now » de MétéoSuisse (open data)
  ofev             dernière mesure des stations hydrologiques (LINDAS), toutes les 10 minutes
  ofev-graphiques  7 derniers jours des graphiques hydrodaten (comble les trous de « ofev »)
  alplakes         7 derniers jours du modèle Alplakes (Léman)
  vhg              portail public vhg.ch : 7 derniers jours, valeurs non validées
  vhg-valide       portail public vhg.ch : export des valeurs validées de l'année précédente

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
    # Une date de départ en timedelta se compte depuis hier : le gros historique se récolte à la main
    # (voir README), pas au premier passage de cron.
    'sabra': ('SABRA/sabra.py', 31, dt.date(2025, 9, 1)),
    'agrometeo': ('Agrometeo/agrometeo.py', 31, dt.timedelta(days=7)),
    # ancienne API authentifiée de vhg.ch (compte HES refusé depuis 2025, voir README)
    'vhg-api': ('VHG/vhg.py', 31, dt.date(2024, 9, 1)),
}
FOLDERS = {'sabra': 'SABRA', 'agrometeo': 'Agrometeo', 'vhg-api': 'VHG'}

# source : commande lancée telle quelle
DIRECT = {
    'climacity': ['Climacity/climacity.py'],
    'meteosuisse': ['MeteoSuisse/meteosuisse.py'],
    'ofev': ['OFEV/ofev.py'],
    'ofev-graphiques': ['OFEV/ofev.py', '--graphiques', '7'],
    'alplakes': ['Alplakes/alplakes.py'],
    'vhg': ['VHG/vhg_public.py'],
    'vhg-valide': ['VHG/vhg_public.py', '--valide'],
}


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
    if last:
        start = last
    elif isinstance(fallback, dt.timedelta):
        start = yesterday - fallback
    else:
        start = fallback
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
    parser.add_argument('source', choices=sorted(list(SOURCES) + list(DIRECT)))
    parser.add_argument('--max-days', type=int, default=0, help='taille des tranches de rattrapage (jours)')
    parser.add_argument('--dry-run', action='store_true', help='affiche les commandes sans les lancer')
    args = parser.parse_args()
    if args.source in DIRECT:
        return 1 if run([sys.executable] + DIRECT[args.source], args.dry_run) else 0
    return 1 if collect_range(args.source, args.max_days, args.dry_run) else 0


if __name__ == '__main__':
    sys.exit(main())
