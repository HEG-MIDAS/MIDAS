#!/usr/bin/env python3
"""Collecteur Agrometeo (Agroscope) : stations agrométéorologiques du canton de Genève.

Données de www.agrometeo.ch (utilisation libre hors usage commercial, source à citer :
« Source : Agrometeo, Agroscope »). L'API publique renvoie des valeurs toutes les 10 minutes en
heure de Zurich (heure d'été comprise) ; au-delà de la dernière mesure, elle complète avec des
prévisions Meteoblue au pas horaire. Le collecteur ne garde que les mesures : une heure n'est
écrite que si elle compte au moins 5 valeurs de 10 minutes (6 pour les cumuls, pluie et
humectage). Valeurs horaires en UTC ; la ligne 15:00 couvre 15:00 à 16:00, comme les moyennes
horaires d'Agrometeo.

Usage : python3 agrometeo.py -s AAAA-MM-JJ -e AAAA-MM-JJ   (dates de Zurich, incluses)
Les longues périodes sont récoltées par tranches de 14 jours (rattrapage : depuis 2003).
"""
import argparse
import datetime as dt
import os
import sys
import time
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.join(os.path.dirname(os.path.realpath(__file__)), '..'))
from collect_common import aggregate, hour_of, http, log, single_run, store, to_utc  # noqa: E402

SOURCE = 'Agrometeo'
URL = 'https://www.agrometeo.ch/backend/api/meteo/data'
ZURICH = ZoneInfo('Europe/Zurich')
CHUNK_DAYS = 14

# identifiant Agrometeo -> station MIDAS (stations situées dans le canton de Genève).
# « Anières » est déjà une station SABRA : les noms de stations sont uniques dans MIDAS.
STATIONS = {
    43: 'Soral', 44: 'Dardagny', 45: 'La Plaine', 46: 'Satigny', 47: 'Peissy', 48: 'Anières (Agrometeo)',
    49: 'Lully', 52: 'Lullier', 67: 'Bernex', 68: 'Troinex', 71: 'Meinier',
}

# capteur Agrometeo -> (colonne MIDAS, agrégation horaire)
SENSORS = {
    1: ('Tamb_Avg', 'mean'),
    2: ('T5cm_Avg', 'mean'),
    4: ('HRamb_Avg', 'mean'),
    13: ('Tdew_Avg', 'mean'),
    6: ('Prec_Tot', 'sum'),
    9: ('Vv_Avg', 'mean'),
    14: ('Vv_Max', 'max'),
    8: ('Dv_Avg', 'direction'),
    11: ('Gh_Avg', 'mean'),
    19: ('Tsol20_Avg', 'mean'),
    7: ('Hdf_Tot', 'sum'),
}
ORDER = [column for column, _ in SENSORS.values()]


def fetch(start: dt.date, end: dt.date) -> list:
    params = {
        'from': start.isoformat(), 'to': end.isoformat(), 'scale': 'none',
        'sensors': ','.join(str(s) for s in SENSORS), 'stations': ','.join(str(s) for s in STATIONS),
    }
    return http('GET', URL, params=params, timeout=180).json()['data']


def hourly(data: list) -> dict:
    """{station: {heure UTC: {colonne: valeur}}} à partir des valeurs de 10 minutes."""
    samples = {}
    for row in data:
        local = dt.datetime.strptime(row['date'], '%Y-%m-%d %H:%M:%S').replace(tzinfo=ZURICH)
        hour = hour_of(to_utc(local))
        for key, value in row.items():
            if key == 'date' or value in (None, ''):
                continue
            station, sensor, _ = key.split('_', 2)
            station, sensor = int(station), int(sensor)
            if station in STATIONS and sensor in SENSORS:
                samples.setdefault(station, {}).setdefault(hour, {}).setdefault(sensor, []).append(float(value))
    result = {}
    for station, hours in samples.items():
        for hour, sensors in hours.items():
            values = {}
            for sensor, measures in sensors.items():
                column, method = SENSORS[sensor]
                # cumul : exactement 6 valeurs (une heure en double au passage à l'heure d'hiver
                # en donnerait 12) ; une prévision n'apporte qu'une valeur par heure
                enough = (len(measures) == 6) if method == 'sum' else (len(measures) >= 5)
                if enough:
                    values[column] = aggregate(measures, method)
            if values:
                result.setdefault(station, {})[hour] = values
    return result


def collect(start: dt.date, end: dt.date) -> int:
    written = 0
    while start <= end:
        chunk_end = min(start + dt.timedelta(days=CHUNK_DAYS - 1), end)
        by_station = hourly(fetch(start, chunk_end))
        for station, rows in by_station.items():
            present = {c for values in rows.values() for c in values}
            store(SOURCE, STATIONS[station], rows, [c for c in ORDER if c in present])
            written += len(rows)
        log('agrometeo', '{} au {} : {} heures pour {} stations'.format(start, chunk_end, sum(
            len(r) for r in by_station.values()), len(by_station)))
        start = chunk_end + dt.timedelta(days=1)
        if start <= end:
            time.sleep(1)  # ménage le serveur pendant un rattrapage
    return written


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('-s', '--start_date', required=True, type=dt.date.fromisoformat)
    parser.add_argument('-e', '--end_date', required=True, type=dt.date.fromisoformat)
    args = parser.parse_args()
    if args.start_date > args.end_date:
        print('The end date is inferior to the start date !')
        return 1
    with single_run('agrometeo'):
        written = collect(args.start_date, args.end_date)
    log('agrometeo', '{} heures écrites'.format(written))
    return 0


if __name__ == '__main__':
    sys.exit(main())
