#!/usr/bin/env python3
"""Collecteur MétéoSuisse (open data, licence CC BY 4.0, « Source : MétéoSuisse »).

Fichiers CSV publiés par station sur data.geo.admin.ch (API STAC), pour les stations du canton :

- Genève-Cointrin (GVE, SwissMetNet) : valeurs horaires depuis 1980 ;
- Genève-Aïre (GEA) et Jussy (JUS) : pluie et neige journalières, relevées à 6 h UTC ;
- Genève-Pollen (PGE) : pollen horaire (depuis 2020) et journalier (depuis 1979) ;
- Cointrin (série homogène) : températures journalières homogénéisées (série climatique) ;
- Cartigny (CAR) et Versoix (VES) : phénologie (feuillaison, floraison...) en jour de l'année.

Heures en UTC. MétéoSuisse date une valeur horaire par la fin de l'heure (16:00 = de 15:00 à 16:00) :
elle est écrite à 15:00, comme les autres sources de MIDAS. Une valeur journalière est datée du
début de son intervalle (06:00 pour la pluie et la neige, mesurées de 6 h à 6 h UTC). Avant 2018,
MétéoSuisse calculait les valeurs horaires sur un autre intervalle (de HH:50 à HH+1:40).

Usage : python3 meteosuisse.py [--historique]
Sans option : fichiers « recent » (1er janvier à hier) et « now » (aujourd'hui).
--historique : en plus, toute l'histoire (rattrapage, une fois).
"""
import argparse
import csv
import datetime as dt
import io
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.realpath(__file__)), '..'))
from collect_common import http, log, single_run, store  # noqa: E402

SOURCE = 'MétéoSuisse'
STAC = 'https://data.geo.admin.ch/api/stac/v1/collections/ch.meteoschweiz.{}/items/{}'
PHENOLOGY_PARAMETERS = 'https://data.geo.admin.ch/ch.meteoschweiz.ogd-phenology/ogd-phenology_meta_parameters.csv'

HOUR = dt.timedelta(hours=1)
SIX_HOURS = dt.timedelta(hours=6)
ZERO = dt.timedelta(0)

COINTRIN_HOURLY = {
    'tre200h0': 'Tamb_Avg', 'tre200hn': 'Tamb_Min', 'tre200hx': 'Tamb_Max', 'tre005h0': 'T5cm_Avg',
    'ure200h0': 'HRamb_Avg', 'tde200h0': 'Tdew_Avg', 'rre150h0': 'Prec_Tot', 'fkl010h0': 'Vv_Avg',
    'fkl010h1': 'Vv_Max', 'dkl010h0': 'Dv_Avg', 'pp0qffh0': 'Pa_Avg', 'gre000h0': 'Gh_Avg',
    'ods000h0': 'Dh_Avg', 'sre000h0': 'Sun_Tot', 'erefaoh0': 'ETo_Tot', 'htoauths': 'Neige',
}
MANUAL_RAIN = {'rre150d0': 'Prec_Jour', 'hns000d0': 'NeigeFraiche_Jour', 'hto000d0': 'Neige'}
POLLEN_TAXA = {'kabetu': 'Bouleau', 'khpoac': 'Graminees', 'kaalnu': 'Aulne', 'kacory': 'Noisetier',
               'kafagu': 'Hetre', 'kafrax': 'Frene', 'kaquer': 'Chene'}
POLLEN_HOURLY = {code + 'h0': 'Pollen_' + name for code, name in POLLEN_TAXA.items()}
POLLEN_DAILY = {code + 'd0': 'Pollen_{}_Jour'.format(name) for code, name in POLLEN_TAXA.items()}
HOMOGENEOUS = {'ths200d0': 'Tamb_Hom_Jour', 'ths200dn': 'TambMin_Hom_Jour', 'ths200dx': 'TambMax_Hom_Jour'}

# station MIDAS -> [(collection, station MétéoSuisse, granularité, colonnes, décalage de l'heure)]
# Colonnes à None (phénologie) : toutes les phases du fichier, nommées d'après leur description.
STATIONS = {
    'Genève-Cointrin': [('ogd-smn', 'gve', 'h', COINTRIN_HOURLY, -HOUR)],
    'Genève-Aïre': [('ogd-nime', 'gea', 'd', MANUAL_RAIN, SIX_HOURS)],
    'Jussy': [('ogd-nime', 'jus', 'd', MANUAL_RAIN, SIX_HOURS)],
    'Genève-Pollen': [('ogd-pollen', 'pge', 'h', POLLEN_HOURLY, -HOUR),
                      ('ogd-pollen', 'pge', 'd', POLLEN_DAILY, SIX_HOURS)],
    'Cointrin (série homogène)': [('ogd-nbcn', 'gve', 'd', HOMOGENEOUS, ZERO)],
    'Cartigny': [('ogd-phenology', 'car', 'y', None, ZERO)],
    'Versoix': [('ogd-phenology', 'ves', 'y', None, ZERO)],
}


def decode(raw: bytes) -> str:
    # MétéoSuisse publie en Windows-1252 (accents des noms de stations)
    try:
        return raw.decode('utf-8')
    except UnicodeDecodeError:
        return raw.decode('cp1252')


def assets(collection: str, station: str, granularity: str, historical: bool) -> list:
    """URL des fichiers d'une station pour une granularité, du plus ancien au plus récent."""
    item = http('GET', STAC.format(collection, station)).json()
    urls = []
    for name, asset in item['assets'].items():
        if not name.endswith('.csv'):
            continue
        if granularity == 'y':
            if name.endswith('_y.csv'):
                urls.append((0, name, asset['href']))
        elif '_{}_'.format(granularity) in name:
            if '_historical' in name and historical:
                urls.append((0, name, asset['href']))
            elif name.endswith('_recent.csv'):
                urls.append((1, name, asset['href']))
            elif name.endswith('_now.csv'):
                urls.append((2, name, asset['href']))
    return [href for _, _, href in sorted(urls)]


def phenology_names() -> dict:
    text = decode(http('GET', PHENOLOGY_PARAMETERS).content)
    names = {}
    for row in csv.DictReader(io.StringIO(text), delimiter=';'):
        # le nom devient un en-tête CSV et du texte affiché par le tableau de bord : ni virgule ni balise
        description = re.sub(r'[,<>&"`]', '', row.get('parameter_description_fr') or row['parameter_shortname'])
        names[row['parameter_shortname']] = 'Phéno ' + ' '.join(description.split())
    return names


def read(url: str, mapping: dict, shift: dt.timedelta, rows: dict) -> int:
    text = decode(http('GET', url, timeout=180).content)
    reader = csv.reader(io.StringIO(text), delimiter=';')
    header = next(reader)
    columns = [(i, mapping[name]) for i, name in enumerate(header) if name in mapping]
    count = 0
    for line in reader:
        if len(line) < 2 or not line[1]:
            continue
        moment = dt.datetime.strptime(line[1], '%d.%m.%Y %H:%M') + shift
        values = {}
        for i, column in columns:
            value = line[i] if i < len(line) else ''
            if value == '':
                continue
            if column.startswith('Phéno '):
                # date de l'observation (AAAAMMJJ) -> jour de l'année
                value = dt.datetime.strptime(value, '%Y%m%d').timetuple().tm_yday
            values[column] = float(value)
        if values:
            rows.setdefault(moment, {}).update(values)
            count += 1
    return count


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--historique', action='store_true', help='récupère aussi toute l\'histoire')
    args = parser.parse_args()
    failures = 0
    pheno = None
    with single_run('meteosuisse'):
        for station, feeds in STATIONS.items():
            rows = {}
            columns = []
            try:
                for collection, abbr, granularity, mapping, shift in feeds:
                    if mapping is None:
                        pheno = pheno or phenology_names()
                        mapping = {code: name for code, name in pheno.items() if code.endswith('d')}
                    for url in assets(collection, abbr, granularity, args.historique):
                        count = read(url, mapping, shift, rows)
                        log('meteosuisse', '{} : {} lignes de {}'.format(station, count, url.rsplit('/', 1)[-1]))
                    columns += [c for c in mapping.values() if c not in columns]
                if any(c.startswith('Phéno ') for c in columns):
                    # phénologie : seulement les phases observées à cette station
                    seen = {c for values in rows.values() for c in values}
                    columns = [c for c in columns if c in seen]
                store(SOURCE, station, rows, columns)
                log('meteosuisse', '{} : {} heures écrites'.format(station, len(rows)))
            except Exception as e:  # une station en échec n'empêche pas les autres
                failures += 1
                log('meteosuisse', '{} : échec ({})'.format(station, e))
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
