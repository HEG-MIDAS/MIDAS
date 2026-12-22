#!/usr/bin/env python3
"""Collecteur Alplakes (Eawag) : température de l'eau du Léman dans les eaux genevoises.

Alplakes publie les résultats d'un modèle hydrodynamique 3D du Léman (Delft3D-Flow, Eawag,
licence CC BY 4.0, « Source : Alplakes, Eawag »). Ce sont des valeurs calculées, pas des
mesures : un point toutes les 3 heures (UTC), à la profondeur demandée. Le modèle calcule aussi
5 jours de prévision, que le collecteur n'écrit pas.

Usage : python3 alplakes.py [-s AAAA-MM-JJ] [-e AAAA-MM-JJ]
Sans dates : les 7 derniers jours (le modèle est recalculé chaque jour). Les longues périodes
sont demandées par tranches de 14 jours, comme le recommande l'API (rattrapage : depuis 2019).
"""
import argparse
import datetime as dt
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.realpath(__file__)), '..'))
from collect_common import http, log, single_run, store, to_utc  # noqa: E402

SOURCE = 'Alplakes'
URL = 'https://alplakes-api.eawag.ch/simulations/point/delft3d-flow/geneva/{start}/{end}/{depth}/{lat}/{lng}'
CHUNK_DAYS = 14

# station MIDAS -> (latitude, longitude, {profondeur en m: colonne})
# La rade n'a pas 10 m de fond dans le modèle : surface seulement.
STATIONS = {
    'Rade de Genève': (46.2117, 6.1556, {1: 'Teau_Avg'}),
    'Petit-Lac au large de Bellevue': (46.2602, 6.1881, {1: 'Teau_Avg', 10: 'Teau_10m', 30: 'Teau_30m'}),
}


def fetch(start: dt.datetime, end: dt.datetime, depth: int, lat: float, lng: float) -> dict:
    url = URL.format(start=start.strftime('%Y%m%d%H%M'), end=end.strftime('%Y%m%d%H%M'), depth=depth, lat=lat, lng=lng)
    data = http('GET', url, timeout=300).json()
    values = data['variables']['temperature']['data']
    return {to_utc(dt.datetime.fromisoformat(t)): v for t, v in zip(data['time'], values) if v is not None}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('-s', '--start_date', type=dt.date.fromisoformat)
    parser.add_argument('-e', '--end_date', type=dt.date.fromisoformat)
    args = parser.parse_args()
    now = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
    start = dt.datetime.combine(args.start_date, dt.time()) if args.start_date else now - dt.timedelta(days=7)
    end = min(dt.datetime.combine(args.end_date, dt.time(23, 59)) if args.end_date else now, now)
    failures = 0
    with single_run('alplakes'):
        while start < end:
            chunk_end = min(start + dt.timedelta(days=CHUNK_DAYS), end)
            for station, (lat, lng, depths) in STATIONS.items():
                rows = {}
                try:
                    for depth, column in depths.items():
                        for moment, value in fetch(start, chunk_end, depth, lat, lng).items():
                            if moment <= now:  # pas de prévision
                                rows.setdefault(moment, {})[column] = value
                except Exception as e:
                    failures += 1
                    log('alplakes', '{} du {} au {} : échec ({})'.format(station, start, chunk_end, e))
                    continue
                store(SOURCE, station, rows, list(depths.values()))
                log('alplakes', '{} du {:%Y-%m-%d} au {:%Y-%m-%d} : {} pas de temps'.format(station, start, chunk_end, len(rows)))
            start = chunk_end
            time.sleep(2)  # API sans clé : on la ménage pendant un rattrapage
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
