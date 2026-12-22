#!/usr/bin/env python3
"""Collecteur OFEV (Office fédéral de l'environnement) : stations hydrologiques fédérales à Genève.

Débit, niveau et température de l'eau du Rhône, de l'Arve, de l'Allondon et du Léman.
Source : OFEV, données hydrologiques (« Source : OFEV »).

- Sans option : dernière mesure de chaque station par LINDAS, le service de données liées de la
  Confédération (SPARQL, mis à jour toutes les 10 minutes). LINDAS ne donne que la valeur
  actuelle : le collecteur tourne toutes les 10 minutes pour constituer l'historique.
- --graphiques N : les N derniers jours (7 ou 40) des graphiques de hydrodaten.admin.ch, au pas
  de 5 minutes. Sert au rattrapage (40 jours au plus ; au-delà, l'OFEV livre les données sur
  commande) et à combler chaque jour les trous éventuels.

Les mesures brutes sont gardées dans media/original/OFEV ; les valeurs horaires (moyenne des
mesures de l'heure, UTC, la ligne 15:00 couvrant 15:00 à 16:00) dans media/transformed/OFEV.
"""
import argparse
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.realpath(__file__)), '..'))
from collect_common import aggregate, hour_of, http, log, read_rows, single_run, store, to_utc  # noqa: E402

SOURCE = 'OFEV'
LINDAS = 'https://ld.admin.ch/query'
PLOTS = 'https://www.hydrodaten.admin.ch/plots/{plot}_{days}days/{station}_{plot}_{days}days_de.json'

# numéro OFEV -> (station MIDAS, type LINDAS, graphique de température disponible)
STATIONS = {
    2028: ('Le Léman à Sécheron', 'lake', False),
    2170: ("L'Arve au Bout du Monde", 'river', True),
    2606: ("Le Rhône à la Halle de l'Île", 'river', True),
    2174: ('Le Rhône à Chancy', 'river', True),
    2490: ("L'Allondon à Dardagny", 'river', False),
}
# mesure brute -> colonne MIDAS (moyenne horaire)
MEASURES = {'discharge': 'DEB', 'waterLevel': 'Niv_Abs', 'waterTemperature': 'Teau_Avg'}
RAW_COLUMNS = list(MEASURES)
MIN_SAMPLES = 3  # mesures nécessaires pour écrire une moyenne horaire


def lindas() -> dict:
    """{station: {moment UTC: {mesure: valeur}}} : la dernière mesure de chaque station."""
    values = ' '.join('<https://environment.ld.admin.ch/foen/hydro/{}/observation/{}>'.format(kind, number)
                      for number, (_, kind, _) in STATIONS.items())
    query = """
        PREFIX h: <https://environment.ld.admin.ch/foen/hydro/dimension/>
        SELECT ?obs ?time ?discharge ?waterLevel ?waterTemperature WHERE {
          VALUES ?obs { %s }
          ?obs h:measurementTime ?time .
          OPTIONAL { ?obs h:discharge ?discharge }
          OPTIONAL { ?obs h:waterLevel ?waterLevel }
          OPTIONAL { ?obs h:waterTemperature ?waterTemperature }
        }""" % values
    r = http('POST', LINDAS, data={'query': query}, headers={'Accept': 'application/sparql-results+json'})
    result = {}
    for binding in r.json()['results']['bindings']:
        number = int(binding['obs']['value'].rsplit('/', 1)[-1])
        moment = to_utc(dt.datetime.fromisoformat(binding['time']['value']))
        measures = {m: float(binding[m]['value']) for m in RAW_COLUMNS if m in binding}
        if measures:
            result.setdefault(number, {})[moment] = measures
    return result


def plots(days: int) -> dict:
    """Mêmes données que lindas(), sur les N derniers jours, d'après les graphiques hydrodaten."""
    names = {'Abfluss': 'discharge', 'Wasserstand': 'waterLevel', 'Temperatur': 'waterTemperature'}
    result = {}
    for number, (_, _, has_temperature) in STATIONS.items():
        for plot in ['p_q'] + (['temperature'] if has_temperature else []):
            url = PLOTS.format(plot=plot, days=days, station=number)
            try:
                traces = http('GET', url).json()['plot']['data']
            except Exception as e:
                log('ofev', '{} : graphique {} indisponible ({})'.format(number, plot, e))
                continue
            for trace in traces:
                measure = next((m for key, m in names.items() if key in (trace.get('name') or '')), None)
                if measure is None:
                    continue
                for x, y in zip(trace.get('x') or [], trace.get('y') or []):
                    if y is None:
                        continue
                    moment = to_utc(dt.datetime.fromisoformat(x))
                    result.setdefault(number, {}).setdefault(moment, {})[measure] = float(y)
    return result


def save(raw: dict) -> int:
    """Garde les mesures brutes puis recalcule les heures concernées à partir de toutes les mesures."""
    hours_written = 0
    for number, rows in raw.items():
        station = STATIONS[number][0]
        store(SOURCE, station, rows, RAW_COLUMNS, kind='original', suffix='_original')
        hours = {hour_of(m) for m in rows}
        stored = read_rows(SOURCE, station, sorted({h.year for h in hours}), kind='original', suffix='_original')
        by_hour = {}
        for moment, values in stored.items():
            if hour_of(moment) in hours:
                by_hour.setdefault(hour_of(moment), []).append(values)
        hourly = {}
        for hour, samples in by_hour.items():
            values = {}
            for measure, column in MEASURES.items():
                measures = [s.get(measure) for s in samples if s.get(measure) is not None]
                if len(measures) >= MIN_SAMPLES:
                    values[column] = aggregate(measures, 'mean')
            if values:
                hourly[hour] = values
        present = {c for values in hourly.values() for c in values}
        store(SOURCE, station, hourly, [c for c in MEASURES.values() if c in present])
        hours_written += len(hourly)
    return hours_written


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--graphiques', type=int, choices=[7, 40], help='récupère les N derniers jours')
    args = parser.parse_args()
    with single_run('ofev'):
        raw = plots(args.graphiques) if args.graphiques else lindas()
        count = sum(len(rows) for rows in raw.values())
        written = save(raw)
    log('ofev', '{} mesures de {} stations, {} heures mises à jour'.format(count, len(raw), written))
    return 0 if raw else 1


if __name__ == '__main__':
    sys.exit(main())
