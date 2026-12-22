#!/usr/bin/env python3
"""Collecteur Climacity : station Prairie de l'HEPIA (Genève).

Depuis 2025, climacity.org n'est plus l'application « Axis » (export CSV par période) mais un
Grafana qui publie un tableau de bord public. Ce collecteur lit les panneaux de ce tableau de bord
par l'API publique de Grafana, calcule les moyennes horaires et les fusionne dans les fichiers de
MIDAS :

- media/transformed/Climacity/Prairie/<année>_Prairie.csv : valeurs horaires (heure UTC, colonne gmt),
  mêmes colonnes et mêmes règles que l'ancien collecteur ;
- media/original/Climacity/Prairie/<année>_climacity_grafana_original.csv : valeurs brutes reçues.

Limite de la source : le tableau de bord public n'accepte pas de période ; il renvoie toujours
les 48 dernières heures (pas de 1 ou 10 minutes). Le collecteur doit donc tourner au moins une
fois par jour (voir docker/crontab), et les périodes plus anciennes ne peuvent pas être récupérées
par ce moyen. Absents du nouveau tableau de bord : visibilité (Dvis_Avg), PM2.5 et PM10 (colonnes
laissées vides). La hauteur et l'azimut du soleil (hc, az, radians) et l'heure solaire (tsv) sont
calculés.

Usage : python3 climacity.py [-s AAAA-MM-JJ] [-e AAAA-MM-JJ]
Les dates (UTC) limitent les heures écrites ; sans dates, toutes les heures complètes reçues.
"""
import datetime as dt
import getopt
import math
import os
import sys
import tempfile
import warnings

import requests
from merge_csv_by_date_package import merge_csv_by_date

BASE_URL = os.environ.get('CLIMACITY_URL', 'https://www.climacity.org')
DASHBOARD_TOKEN = os.environ.get('CLIMACITY_PUBLIC_DASHBOARD', 'f10b921888664b1a92a62d95efc7e7b7')

LATITUDE, LONGITUDE = 46.20931, 6.13563  # station Prairie (stations_coordinates.csv)

__location__ = os.path.realpath(os.path.join(os.getcwd(), os.path.dirname(__file__)))
PATH_ORIGINAL = os.path.join(__location__, '..', 'media', 'original', 'Climacity', 'Prairie')
PATH_TRANSFORMED = os.path.join(__location__, '..', 'media', 'transformed', 'Climacity', 'Prairie')

DATE_FORMAT = '%Y-%m-%d %H:%M:%S'

# (panneau Grafana, requête, champ Grafana) -> colonne MIDAS, agrégation horaire.
# Pour Prec_Tot : le panneau 7 donne la pluie de chaque minute ; le panneau 8 donne un cumul
# glissant sur 1 h, à ne pas utiliser ici.
SERIES = [
    (10, 'A', 'Gh_Avg', 'Gh_Avg', 'mean'),
    (10, 'A', 'Dh_Avg', 'Dh_Avg', 'mean'),
    (5, 'A', 'Tamb_Avg', 'Tamb_Avg', 'mean'),
    (9, 'A', 'HRel_Avg', 'HRamb_Avg', 'mean'),
    (7, 'A', 'Prec_Tot', 'Prec_Tot', 'sum'),
    (11, 'B', 'Vv_Avg', 'Vv_Avg', 'mean'),
    (11, 'A', 'Vv_Max', 'Vv_Max', 'max'),
    (11, 'A', 'meanDv', 'Dv_Avg', 'direction'),
    (8, 'A', 'Baro_Avg', 'Pa_Avg', 'mean'),
]

# Colonnes du fichier transformé, dans l'ordre historique (une * marque les valeurs moyennées).
COLUMNS = ['Gh_Avg', 'Dh_Avg', 'Tamb_Avg', 'HRamb_Avg', 'Prec_Tot', 'Vv_Avg', 'Vv_Max', 'Dv_Avg',
           'Pa_Avg', 'Dvis_Avg', 'PM2.5', 'PM10', 'hc', 'az', 'tsv']

DESCRIPTIONS = {
    'gmt': 'Greenwich Mean Time',
    'Gh_Avg': 'Global Horizontal Solar Irradiation [W/m²]',
    'Dh_Avg': 'Rayonnement solaire diffus horizontal corrigé [W/m²]',
    'Tamb_Avg': 'Température ambiante [°C]',
    'HRamb_Avg': 'Humidité relative [%]',
    'Prec_Tot': 'Précipitations [mm/h]',
    'Vv_Avg': 'Vitesse moyenne du vent [m/s]',
    'Vv_Max': 'Vitesse du vent maximum (rafales) [m/s]',
    'Dv_Avg': 'Direction du vent [0°=N, 90°=E 180°=S 270°=W]',
    'Pa_Avg': 'Pression atmosphérique QFF [hPa]',
}


_verify_tls = True


def post_query(panel_id: int) -> dict:
    """Interroge un panneau du tableau de bord public.

    Le certificat de www.climacity.org ne correspond pas au nom (décembre 2026) : en cas d'erreur
    TLS, la requête est refaite sans vérification (données publiques en lecture seule).
    """
    global _verify_tls
    url = '{}/api/public/dashboards/{}/panels/{}/query'.format(BASE_URL, DASHBOARD_TOKEN, panel_id)
    body = {'intervalMs': 60000, 'maxDataPoints': 5000}
    try:
        if not _verify_tls:
            raise requests.exceptions.SSLError()
        r = requests.post(url, json=body, timeout=60)
    except requests.exceptions.SSLError:
        if _verify_tls:
            print('Certificat TLS de climacity.org invalide : requêtes faites sans vérification')
            _verify_tls = False
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            r = requests.post(url, json=body, timeout=60, verify=False)
    r.raise_for_status()
    return r.json()


def fetch_series() -> dict:
    """Renvoie {colonne MIDAS: {datetime UTC: valeur}} pour toutes les séries de SERIES."""
    responses = {}
    series = {}
    for panel_id, ref_id, field, column, _ in SERIES:
        if panel_id not in responses:
            responses[panel_id] = post_query(panel_id)
        result = responses[panel_id].get('results', {}).get(ref_id, {})
        if result.get('error'):
            raise RuntimeError('panneau {} {} : {}'.format(panel_id, ref_id, result['error']))
        found = False
        for frame in result.get('frames', []):
            names = [f['name'] for f in frame['schema']['fields']]
            if field in names and frame['data']['values']:
                times = frame['data']['values'][0]
                values = frame['data']['values'][names.index(field)]
                series[column] = {
                    dt.datetime.fromtimestamp(t // 1000, dt.timezone.utc).replace(tzinfo=None): v
                    for t, v in zip(times, values) if v is not None
                }
                found = True
        if not found:
            raise RuntimeError('champ {} absent du panneau {} (tableau de bord modifié ?)'.format(field, panel_id))
    return series


def solar_position(moment: dt.datetime) -> tuple:
    """Hauteur et azimut du soleil (radians, azimut depuis le nord) et heure solaire moyenne (h).

    Formule de la NOAA (année fractionnaire). Les anciennes données Axis donnaient les mêmes
    grandeurs, à environ 1° près.
    """
    hour = moment.hour + moment.minute / 60 + moment.second / 3600
    g = 2 * math.pi / 365 * (moment.timetuple().tm_yday - 1 + (hour - 12) / 24)
    eqt = 229.18 * (0.000075 + 0.001868 * math.cos(g) - 0.032077 * math.sin(g)
                    - 0.014615 * math.cos(2 * g) - 0.040849 * math.sin(2 * g))
    decl = (0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g) - 0.006758 * math.cos(2 * g)
            + 0.000907 * math.sin(2 * g) - 0.002697 * math.cos(3 * g) + 0.00148 * math.sin(3 * g))
    hour_angle = math.radians((hour * 60 + eqt + 4 * LONGITUDE) / 4 - 180)
    lat = math.radians(LATITUDE)
    cos_zenith = math.sin(lat) * math.sin(decl) + math.cos(lat) * math.cos(decl) * math.cos(hour_angle)
    hc = math.pi / 2 - math.acos(max(-1.0, min(1.0, cos_zenith)))
    az = math.atan2(math.sin(hour_angle),
                    math.cos(hour_angle) * math.sin(lat) - math.tan(decl) * math.cos(lat)) + math.pi
    tsv = (hour + LONGITUDE / 15) % 24
    return hc, az, tsv


def aggregate(values: list, method: str):
    if not values:
        return None
    if method == 'sum':
        return sum(values)
    if method == 'max':
        return max(values)
    if method == 'direction':
        # moyenne vectorielle : 350° et 10° donnent 0°, pas 180°
        x = sum(math.cos(math.radians(v)) for v in values)
        y = sum(math.sin(math.radians(v)) for v in values)
        return math.degrees(math.atan2(y, x)) % 360
    return sum(values) / len(values)


def fmt(value) -> str:
    return '' if value is None else repr(round(float(value), 6))


def hourly_rows(series: dict, start: dt.datetime = None, end: dt.datetime = None) -> list:
    """Lignes horaires [heure, valeurs...] pour les heures entièrement couvertes par les données."""
    first = max(min(s) for s in series.values() if s)
    last = min(max(s) for s in series.values() if s)
    # première heure entière après le début des données ; dernière heure close avant la fin
    hour = first.replace(minute=0, second=0, microsecond=0)
    if hour < first:
        hour += dt.timedelta(hours=1)
    stop = last.replace(minute=0, second=0, microsecond=0)
    methods = {column: method for _, _, _, column, method in SERIES}
    rows = []
    while hour < stop:
        if (start is None or hour >= start) and (end is None or hour <= end):
            following = hour + dt.timedelta(hours=1)
            values = {column: aggregate([v for t, v in s.items() if hour <= t < following], methods[column])
                      for column, s in series.items()}
            # mêmes garde-fous que l'ancien collecteur
            if values.get('Tamb_Avg') is not None and values['Tamb_Avg'] > 50:
                values = {}
            if values.get('Prec_Tot') is not None and values['Prec_Tot'] > 150:
                values['Prec_Tot'] = None
            sun = [solar_position(hour + dt.timedelta(minutes=m)) for m in range(60)]
            for i, column in enumerate(('hc', 'az', 'tsv')):
                values[column] = sum(s[i] for s in sun) / 60
            rows.append([hour.strftime(DATE_FORMAT)] + [fmt(values.get(c)) for c in COLUMNS])
        hour += dt.timedelta(hours=1)
    return rows


def raw_rows(series: dict) -> list:
    columns = [column for _, _, _, column, _ in SERIES]
    moments = sorted(set().union(*(s.keys() for s in series.values())))
    return columns, [[m.strftime(DATE_FORMAT)] + [fmt(series[c].get(m)) for c in columns] for m in moments]


def merge_by_year(rows: list, header: list, folder: str, filename: str, preamble: list = ()) -> None:
    """Fusionne les lignes dans un fichier par année (<année>_<filename>)."""
    os.makedirs(folder, exist_ok=True)
    years = sorted({row[0][:4] for row in rows})
    for year in years:
        target = os.path.join(folder, '{}_{}'.format(year, filename))
        with tempfile.NamedTemporaryFile('w', suffix='.csv', delete=False, encoding='utf-8') as tmp:
            for line in preamble:
                tmp.write(line + '\n')
            tmp.write(','.join(header) + '\n')
            for row in rows:
                if row[0].startswith(year):
                    tmp.write(','.join(row) + '\n')
        try:
            merge_csv_by_date.merge_csv_by_date(target, tmp.name, DATE_FORMAT)
        finally:
            os.remove(tmp.name)
        print('Écrit {}'.format(target))


def parse_args(argv: list) -> tuple:
    start = end = None
    try:
        opts, _ = getopt.getopt(argv, 'hs:e:', ['start_date=', 'end_date='])
    except getopt.GetoptError:
        print('climacity.py [-s <start_date>] [-e <end_date>]')
        sys.exit(2)
    for opt, arg in opts:
        if opt == '-h':
            print(__doc__)
            sys.exit()
        elif opt in ('-s', '--start_date'):
            start = dt.datetime.strptime(arg, '%Y-%m-%d')
        elif opt in ('-e', '--end_date'):
            end = dt.datetime.strptime(arg, '%Y-%m-%d').replace(hour=23)
    if start and end and start > end:
        print('The end date is inferior to the start date !')
        sys.exit(1)
    return start, end


def main() -> None:
    start, end = parse_args(sys.argv[1:])
    print('--------------- Climacity (Grafana public) : {} ---------------'.format(
        dt.datetime.now(dt.timezone.utc).strftime(DATE_FORMAT)))
    series = fetch_series()
    window = (max(min(s) for s in series.values() if s), min(max(s) for s in series.values() if s))
    print('Données reçues de {} à {} (UTC)'.format(*(m.strftime(DATE_FORMAT) for m in window)))
    if start and start < window[0] - dt.timedelta(hours=1):
        print('Attention : la source ne fournit que les 48 dernières heures, '
              'la période demandée avant {} ne peut pas être récupérée'.format(window[0].strftime(DATE_FORMAT)))

    rows = hourly_rows(series, start, end)
    if not rows:
        print('Aucune heure complète dans la période demandée')
        return
    merge_by_year(rows, ['gmt*'] + [c + '*' for c in COLUMNS], PATH_TRANSFORMED, 'Prairie.csv')

    columns, raw = raw_rows(series)
    raw = [r for r in raw if (start is None or r[0] >= start.strftime(DATE_FORMAT))]
    preamble = ['HEPIA/leea Données météo Prairie, tableau de bord public Grafana {}'.format(BASE_URL), '']
    preamble += ['{:<12}{}'.format(c, DESCRIPTIONS.get(c, '')) for c in ['gmt'] + columns]
    preamble += ['', '-' * 80]
    merge_by_year(raw, ['gmt'] + columns, PATH_ORIGINAL, 'climacity_grafana_original.csv', preamble)
    print('--------------- Climacity : {} heures de {} à {} ---------------'.format(len(rows), rows[0][0], rows[-1][0]))


if __name__ == '__main__':
    main()
