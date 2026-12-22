#!/usr/bin/env python3
"""Collecteur VHG par le portail public « Veille hydrologique » du canton (vhg.ch).

Stations de l'Office cantonal de l'eau (OCEau) déjà suivies par MIDAS (mêmes noms et mêmes
fichiers que VHG/vhg.py) : débit (DEB, m³/s), niveau (HLM, m), température de l'eau (Teau_Avg,
°C) des cours d'eau, et pluie horaire (PLU, mm) des pluviomètres. Ce portail est public, sans
compte : il remplace l'API de vhg.ch, refusée au compte guest_hes depuis septembre 2024.

- Sans option : données en temps réel non validées des 7 derniers jours (graphiques des pages
  de stations, pas de 5 minutes), moyennées par heure.
- --valide -s AAAA-MM-JJ -e AAAA-MM-JJ : export public des données validées (valeurs horaires),
  disponible pour les années déjà validées par l'OCEau (chaque année pour la précédente). Elles
  remplacent alors les valeurs en temps réel. Le niveau d'eau n'y figure pas.

Heures en UTC, la ligne 15:00 couvrant 15:00 à 16:00 (colonne « localtime » des fichiers VHG
existants, écrits eux aussi en UTC). Valeurs absentes laissées vides.
"""
import argparse
import datetime as dt
import html
import json
import os
import re
import sys
import time
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.join(os.path.dirname(os.path.realpath(__file__)), '..'))
from collect_common import aggregate, hour_of, http, log, single_run, store  # noqa: E402
from vhg import map_station_acronyme_name, stations_DEB_HLM, stations_PLU  # noqa: E402

SOURCE = 'VHG'
BASE = 'https://vhg.ch/xt_vh_718536/'
COOKIES = {'ck3_screen_width': '1920'}  # sans lui, le portail renvoie une page de redirection
ZURICH = ZoneInfo('Europe/Zurich')
TIME_COLUMN = 'localtime'
RIVER_COLUMNS = ['DEB', 'HLM', 'Teau_Avg']
RAIN_COLUMNS = ['PLU']
PUBLIC_CODE = {'XPA_': 'PA_'}  # code de l'ancienne API -> code du portail
MIN_SAMPLES = 6  # mesures de 5 minutes nécessaires pour une moyenne horaire (une demi-heure)
UNITS = {'m3/s': ('DEB', 1.0), 'l/s': ('DEB', 0.001), 'm': ('HLM', 1.0), '°C': ('Teau_Avg', 1.0)}
EXPORT_MEDIA = {'Débit': 'DEB', 'Température': 'Teau_Avg', 'Pluviométrie': 'PLU'}

PLOT_RE = re.compile(r'(\w+)\.parameters = JSON\.parse\("((?:[^"\\]|\\.)*)"\)')
ROW_RE = re.compile(r'<tr[^>]*>(.*?)</tr>', re.S)
CELL_RE = re.compile(r'<t[dh][^>]*>(.*?)</t[dh]>', re.S)


def page(path: str, **kwargs) -> str:
    return http(kwargs.pop('method', 'GET'), BASE + path, cookies=COOKIES, **kwargs).text


def cells(row: str) -> list:
    return [html.unescape(re.sub(r'<[^>]+>', '', c)).strip() for c in CELL_RE.findall(row)]


def station_list(cfg: int) -> dict:
    """{code: (measurement_set_id, cellules de la ligne)} d'une liste du portail (0 : débits, 2 : pluie)."""
    stations = {}
    for row in ROW_RE.findall(page('station_list.php', params={'cfg': cfg})):
        ids = re.findall(r'station_view\.php\?measurement_set_id=(\d+)', row)
        values = cells(row)
        if ids and values:
            stations[values[0]] = (int(ids[0]), values)
    return stations


def stations() -> list:
    """[(station MIDAS, measurement_set_id, cfg, colonnes, cellules de la liste)] des stations suivies."""
    lists = {0: station_list(0), 2: station_list(2)}
    result = []
    for code, name in map_station_acronyme_name.items():
        cfg, columns = (0, RIVER_COLUMNS) if code in stations_DEB_HLM else (2, RAIN_COLUMNS)
        found = lists[cfg].get(PUBLIC_CODE.get(code, code))
        if found is None:
            log('vhg', '{} ({}) absente du portail'.format(name, code))
            continue
        result.append((name, found[0], cfg, columns, found[1]))
    return result


def plots(text: str):
    for match in PLOT_RE.finditer(text):
        yield json.loads(json.loads('"' + match.group(2) + '"'))


def series(text: str) -> dict:
    """{colonne: [(moment UTC, valeur)]} des courbes d'une page de cours d'eau."""
    result = {}
    for plot in plots(text):
        options = plot.get('options', {})
        for i, layer in enumerate(plot.get('layers', [])):
            if layer.get('type') != 'line' or 'x_offset' not in layer:
                continue
            right = layer.get('color') == options.get('title_right_color') if options.get('title_right_color') else i == 1
            unit = (options.get('title_right') if right else options.get('title_left')) or ''
            if unit not in UNITS:
                continue
            column, factor = UNITS[unit]
            points = result.setdefault(column, [])
            for v in layer.get('values', []):
                if 'x' in v and 'y' in v:
                    moment = dt.datetime.fromtimestamp(layer['x_offset'] + v['x'] * layer['x_span'], dt.timezone.utc)
                    points.append((moment.replace(tzinfo=None), (layer['y_offset'] + v['y'] * layer['y_span']) * factor))
    return result


def rain(text: str, last: dt.datetime) -> dict:
    """{heure UTC: pluie en mm} : barres horaires du graphique, 0 pour les heures sans barre jusqu'à last."""
    for plot in plots(text):
        for layer in plot.get('layers', []):
            if layer.get('type') != 'histo' or 'x_offset' not in layer:
                continue
            first = dt.datetime.fromtimestamp(layer['x_offset'], dt.timezone.utc).replace(tzinfo=None)
            hours = {}
            hour = hour_of(first)
            while hour + dt.timedelta(hours=1) <= last:
                hours[hour] = 0.0
                hour += dt.timedelta(hours=1)
            for v in layer.get('values', []):
                # x : milieu de la barre, w : sa largeur (une heure, moins la marge du dessin)
                middle = layer['x_offset'] + v['x'] * layer['x_span']
                moment = hour_of(dt.datetime.fromtimestamp(middle, dt.timezone.utc).replace(tzinfo=None))
                if moment + dt.timedelta(hours=1) <= last:
                    hours[moment] = layer['y_offset'] + v['y'] * layer['y_span']
            return hours
    return {}


def last_rain_time(listed: list):
    """Fin de l'intervalle « 24 h » de la liste des pluviomètres (heure de la dernière mesure)."""
    match = re.search(r'- (\d{2}\.\d{2}\.\d{4} \d{2}:\d{2})', ' '.join(listed))
    if not match:
        return None
    local = dt.datetime.strptime(match.group(1), '%d.%m.%Y %H:%M').replace(tzinfo=ZURICH)
    return local.astimezone(dt.timezone.utc).replace(tzinfo=None)


def plausible(points: dict, listed: list, name: str) -> bool:
    """Compare la dernière valeur reconstituée à la « dernière mesure » affichée dans la liste.

    Garde-fou contre un changement du format des graphiques : la station est ignorée si elles
    diffèrent nettement.
    """
    shown = ' '.join(listed[3:4])
    match = re.match(r'(-?[\d.]+)\s*(m3/s|l/s|m)\b', shown)
    if not match:
        return True
    column, factor = UNITS[match.group(2)]
    if not points.get(column):
        return True
    expected = float(match.group(1)) * factor
    got = points[column][-1][1]
    if abs(got - expected) > 0.1 * abs(expected) + 0.05:
        log('vhg', '{} : valeur reconstituée {:.3f} au lieu de {:.3f} ({}), station ignorée'.format(
            name, got, expected, column))
        return False
    return True


def realtime() -> int:
    failures = 0
    for name, set_id, cfg, columns, listed in stations():
        try:
            text = page('station_view.php', params={'measurement_set_id': set_id, 'cfg': cfg})
            if cfg == 2:
                last = last_rain_time(listed)
                rows = {h: {'PLU': v} for h, v in rain(text, last).items()} if last else {}
            else:
                points = series(text)
                if not plausible(points, listed, name):
                    failures += 1
                    continue
                samples = {}
                for column, values in points.items():
                    for moment, value in values:
                        samples.setdefault(hour_of(moment), {}).setdefault(column, []).append(value)
                rows = {}
                for hour, by_column in samples.items():
                    values = {c: aggregate(v, 'mean') for c, v in by_column.items() if len(v) >= MIN_SAMPLES}
                    if values:
                        rows[hour] = values
            store(SOURCE, name, rows, columns, time_column=TIME_COLUMN)
            log('vhg', '{} : {} heures (temps réel)'.format(name, len(rows)))
        except Exception as e:
            failures += 1
            log('vhg', '{} : échec ({})'.format(name, e))
        time.sleep(1)
    return failures


def export(set_id: int, media: str, start: dt.date, end: dt.date) -> dict:
    """{heure UTC: valeur} validées (export public, valeurs horaires datées par la fin de l'heure)."""
    data = {
        'year_start': start.year, 'month_start': start.month, 'day_start': start.day,
        'year_end': end.year, 'month_end': end.month, 'day_end': end.day,
        'media': media, 'interval_duration': 3600, 'export': 'Exporter',
        'operation': 'export_data_analyzed', 'measurement_set_id': set_id,
    }
    text = page('export_data.php', method='POST', data=data, timeout=300)
    values = {}
    for line in text.splitlines()[2:]:
        parts = line.split(';')
        if len(parts) < 4 or parts[3].strip() in ('', 'NAN'):
            continue
        end_of_hour = dt.datetime.fromtimestamp(int(parts[2]), dt.timezone.utc).replace(tzinfo=None)
        values[end_of_hour - dt.timedelta(hours=1)] = float(parts[3])
    return values


def validated(start: dt.date, end: dt.date) -> int:
    failures = 0
    for name, set_id, cfg, columns, _ in stations():
        try:
            form = page('station_view.php', params={'measurement_set_id': set_id, 'cfg': cfg})
            select = re.search(r"<select name='media'>(.*?)</select>", form, re.S)
            options = re.findall(r"<option value='(\d+)'>([^<]+)</option>", select.group(1)) if select else []
            for media, label in options:
                column = EXPORT_MEDIA.get(label.strip())
                if column not in columns:
                    continue
                year = start.year
                while year <= end.year:
                    values = export(set_id, media, max(start, dt.date(year, 1, 1)), min(end, dt.date(year, 12, 31)))
                    store(SOURCE, name, {h: {column: v} for h, v in values.items()}, columns, time_column=TIME_COLUMN)
                    log('vhg', '{} {} {} : {} heures validées'.format(name, column, year, len(values)))
                    year += 1
                    time.sleep(1)
        except Exception as e:
            failures += 1
            log('vhg', '{} : échec de l\'export ({})'.format(name, e))
    return failures


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--valide', action='store_true', help='export des données validées')
    parser.add_argument('-s', '--start_date', type=dt.date.fromisoformat)
    parser.add_argument('-e', '--end_date', type=dt.date.fromisoformat)
    args = parser.parse_args()
    with single_run('vhg'):
        if args.valide:
            today = dt.date.today()
            start = args.start_date or dt.date(today.year - 1, 1, 1)  # par défaut : l'année passée
            end = args.end_date or dt.date(today.year - 1, 12, 31)
            failures = validated(start, end)
        else:
            failures = realtime()
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
