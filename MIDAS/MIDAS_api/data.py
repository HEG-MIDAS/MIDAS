"""Lecture des fichiers de données transformés.

Les fichiers sont rangés ainsi : media/transformed/<Source>/<Station>/<année>_<Station>.csv.
La première colonne (gmt) contient l'heure UTC au format « AAAA-MM-JJ HH:MM:SS ». Toutes les
lignes de la production ont ce format : on compare donc les dates comme des textes, ce qui est
bien plus rapide que de les convertir une à une (strptime prenait 90 % du temps).

Quelques fichiers ne sont pas tout à fait triés, et un fichier peut contenir des lignes de
l'année voisine (Climacity : 2006_Prairie.csv contient 2005). On lit donc aussi les fichiers
des années voisines, puis on trie le résultat.
"""
import csv
import datetime
import io
import math
from array import array
from os import listdir
from os.path import isdir, join

import numpy as np
from django.conf import settings

from MIDAS_app.models import ParametersOfStation, Source, Station

TIME_FORMAT = '%Y-%m-%d %H:%M:%S'
EPOCH = datetime.datetime(1970, 1, 1)
SECOND = datetime.timedelta(seconds=1)
DAY = 86400
# Au-delà de cette période, le graphique montre des valeurs journalières
DAILY_AFTER = datetime.timedelta(days=366)
# Un jour dont moins de 75 % des mesures existent reste vide
DAILY_COVERAGE = 0.75
# Taille maximale d'un fichier CSV téléchargé (lignes × colonnes)
MAX_DOWNLOAD_CELLS = 3_000_000


def date_text(moment):
    """datetime -> « AAAA-MM-JJ HH:MM:SS » (4 chiffres pour l'année, contrairement à strftime)."""
    return moment.isoformat(' ', 'seconds') if moment is not None else None


def data_root():
    return join(settings.MEDIA_ROOT, 'transformed')


def station_folder(source_name, station_name):
    """Dossier des fichiers d'une station : celui qui porte son nom, sinon le premier qui le contient."""
    source_folder = join(data_root(), source_name)
    if not isdir(source_folder):
        return None
    exact = join(source_folder, station_name)
    if isdir(exact):
        return exact
    for name in sorted(listdir(source_folder)):
        if station_name in name and isdir(join(source_folder, name)):
            return join(source_folder, name)
    return None


def year_files(folder):
    """{année: chemin} des fichiers « <année>_<station>.csv » d'un dossier."""
    files = {}
    for name in listdir(folder):
        if not name.endswith('.csv') or name.startswith('.'):
            continue
        year = name.split('_', 1)[0]
        if year.isdigit():
            files[int(year)] = join(folder, name)
    return files


def read_file(path, names, start=None, end=None):
    """Lignes (heure, {colonne: valeur}) d'un fichier, entre start et end inclus.

    names : noms des paramètres voulus ; une étoile finale dans l'en-tête (« Tamb_Avg* »)
    est ignorée pour la comparaison, mais la colonne garde son nom d'origine comme clé.
    Les cellules vides ou illisibles sont ignorées, et une ligne sans valeur n'est pas rendue.
    """
    rows = []
    with open(path, newline='', encoding='utf-8', errors='replace') as handle:
        reader = csv.reader(handle)
        header = next(reader, None)
        if not header:
            return rows
        wanted = set(names)
        columns = [(i, header[i]) for i in range(1, len(header)) if header[i].strip('*') in wanted]
        if not columns:
            return rows
        isfinite = math.isfinite
        for row in reader:
            if not row:
                continue
            moment = row[0]
            if (start is not None and moment < start) or (end is not None and moment > end):
                continue
            size = len(row)
            values = {}
            for i, key in columns:
                if i < size:
                    cell = row[i]
                    if cell and cell != ' ':
                        try:
                            value = float(cell)
                        except ValueError:
                            continue
                        if isfinite(value):
                            values[key] = value
            if values:
                rows.append((moment, values))
    return rows


def years_to_read(files, start, end, descending=False):
    """Années des fichiers à lire pour la période, plus les années voisines (voir plus haut)."""
    years = sorted(files, reverse=descending)
    if start is not None:
        years = [y for y in years if y >= int(start[:4]) - 1]
    if end is not None:
        years = [y for y in years if y <= int(end[:4]) + 1]
    return years


def station_rows(folder, names, start=None, end=None, limit=None, descending=False):
    """Lignes triées (heure, {colonne: valeur}) d'une station.

    start, end : bornes incluses au format TIME_FORMAT, ou None.
    limit : nombre maximal de lignes, prises au début (à la fin si descending).
    """
    if not names:
        return []
    files = year_files(folder)
    years = years_to_read(files, start, end, descending)
    merged = {}
    last_file = False
    for year in years:
        for moment, values in read_file(files[year], names, start, end):
            known = merged.get(moment)
            if known is None:
                merged[moment] = values
            else:
                known.update(values)
        if last_file:
            break
        # limite atteinte : encore un fichier, qui peut contenir des lignes de l'année voisine
        if limit is not None and len(merged) >= limit:
            last_file = True
    rows = sorted(merged.items())
    if limit is not None:
        rows = rows[-limit:] if descending else rows[:limit]
    return rows


def station_columns(folder, names, start=None, end=None):
    """{paramètre: (secondes, valeurs)} d'une station, en tableaux numpy triés par heure.

    Pour le tableau de bord : 16 octets par mesure, au lieu d'un dictionnaire par ligne.
    L'étoile des en-têtes est retirée : « Tamb_Avg* » et « Tamb_Avg » forment une seule série.
    """
    if not names:
        return {}
    files = year_files(folder)
    wanted = set(names)
    columns = {}
    fromiso = datetime.datetime.fromisoformat
    isfinite = math.isfinite
    for year in years_to_read(files, start, end):
        with open(files[year], newline='', encoding='utf-8', errors='replace') as handle:
            reader = csv.reader(handle)
            header = next(reader, None) or []
            targets = []
            for i in range(1, len(header)):
                name = header[i].strip('*')
                if name in wanted:
                    targets.append((i, columns.setdefault(name, (array('q'), array('d')))))
            if not targets:
                continue
            for row in reader:
                if not row:
                    continue
                moment = row[0]
                if (start is not None and moment < start) or (end is not None and moment > end):
                    continue
                second = None
                size = len(row)
                for i, (times, values) in targets:
                    if i < size:
                        cell = row[i]
                        if cell and cell != ' ':
                            try:
                                value = float(cell)
                            except ValueError:
                                continue
                            if isfinite(value):
                                if second is None:
                                    second = (fromiso(moment) - EPOCH) // SECOND
                                times.append(second)
                                values.append(value)
    result = {}
    for name, (times, values) in columns.items():
        if times:
            result[name] = sorted_unique(np.frombuffer(times, dtype=np.int64), np.frombuffer(values, dtype=np.float64))
    return result


def sorted_unique(times, values):
    """Mesures triées par heure ; pour une heure en double, la première lue est gardée."""
    if len(times) > 1 and not np.all(times[1:] > times[:-1]):
        order = np.argsort(times, kind='stable')
        times, values = times[order], values[order]
        keep = np.concatenate(([True], times[1:] != times[:-1]))
        times, values = times[keep], values[keep]
    return times, values


def search(sources, stations, parameters, read):
    """Données demandées : ({source: {station: read(dossier, paramètres)}}, message d'erreur ou None).

    read lit une station : station_rows (API) ou station_columns (tableau de bord).
    Les sources sont rendues dans l'ordre de la demande, les stations dans l'ordre de la base.
    Seuls les paramètres liés à la station (ParametersOfStation) sont lus.
    """
    by_slug = {s.slug: s for s in Source.objects.filter(slug__in=sources)}
    station_list = list(Station.objects.filter(slug__in=stations, source__in=by_slug.values()).order_by('id'))
    names = {}
    links = ParametersOfStation.objects.filter(station__in=station_list, parameter__slug__in=parameters)
    for station_id, name in links.order_by('id').values_list('station_id', 'parameter__name'):
        names.setdefault(station_id, []).append(name)

    results = {}
    missing_folder = False
    for slug in dict.fromkeys(sources):
        source = by_slug.get(slug)
        if source is None:
            continue
        for station in station_list:
            if station.source_id != source.id:
                continue
            folder = station_folder(source.name, station.name)
            if folder is None:
                missing_folder = True
                continue
            results.setdefault(source.name, {})[station.name] = read(folder, names.get(station.id, []))
    if not results:
        return results, 'No matching station found' if missing_folder else 'No Data found'
    return results, None


def daily_reducer(name):
    """Calcul d'une valeur journalière : somme des cumuls, extrêmes des max/min, moyenne sinon."""
    if name.endswith('_Tot') or name == 'PLU':
        return 'sum'
    if name.endswith('_Max'):
        return 'max'
    if name.endswith('_Min'):
        return 'min'
    return 'mean'


def usual_step(times):
    """Écart le plus fréquent entre deux mesures, en secondes (None s'il y a moins de deux mesures)."""
    if len(times) < 2:
        return None
    steps, counts = np.unique(np.diff(times), return_counts=True)
    return int(steps[np.argmax(counts)])


def daily(times, values, step, reducer):
    """Valeurs par jour UTC ; un jour couvert à moins de DAILY_COVERAGE est laissé vide."""
    days = times // DAY
    first, counts = np.unique(days, return_index=True, return_counts=True)[1:]
    if reducer == 'max':
        result = np.maximum.reduceat(values, first)
    elif reducer == 'min':
        result = np.minimum.reduceat(values, first)
    else:
        result = np.add.reduceat(values, first)
        if reducer == 'mean':
            result = result / counts
    keep = counts >= DAILY_COVERAGE * (DAY / step)
    return days[first][keep] * DAY, np.round(result[keep], 3)


def as_json_values(values):
    """Valeurs numpy -> liste JSON, None à la place de NaN (aucune mesure)."""
    return [None if v != v else v for v in values.tolist()]


def compact(times, values, step):
    """Série pour le graphique.

    Mesures régulières : {start, step, values}, une valeur par pas et null quand il manque une mesure.
    Mesures irrégulières (phénologie, données éparses) : {times, values}.
    Heures en secondes depuis 1970 (UTC).
    """
    if step and len(times) > 1 and np.all((times - times[0]) % step == 0):
        size = int((times[-1] - times[0]) // step) + 1
        if size <= 4 * len(times) + 1000:
            grid = np.full(size, np.nan)
            grid[(times - times[0]) // step] = values
            return {'start': int(times[0]), 'step': step, 'values': as_json_values(grid)}
    return {'times': times.tolist(), 'values': as_json_values(values)}


def dashboard_series(found, start, end):
    """Réponse du tableau de bord pour les colonnes lues par station_columns.

    Au-delà de DAILY_AFTER, les séries plus fines qu'un jour sont ramenées à une valeur par jour.
    """
    to_daily = end - start > DAILY_AFTER
    series, empty = [], []
    for source, stations in found.items():
        for station, columns in stations.items():
            if not columns:
                empty.append(station)
                continue
            for name, (times, values) in columns.items():
                step = usual_step(times)
                item = {'source': source, 'station': station, 'parameter': name}
                if to_daily and step and step < DAY:
                    item['daily'] = daily_reducer(name)
                    times, values = daily(times, values, step, item['daily'])
                    step = DAY
                item.update(compact(times, values, step))
                series.append(item)
    return {'start': start.isoformat() + 'Z', 'end': end.isoformat() + 'Z', 'daily': to_daily,
            'series': series, 'empty': empty}


def csv_table(found):
    """(en-tête, heures, colonnes) pour un fichier CSV : une ligne par heure présente, une colonne par série."""
    labels, columns = [], []
    for source, stations in found.items():
        for station, station_cols in stations.items():
            for name, column in station_cols.items():
                labels.append(f'{source} - {station} - {name}')
                columns.append(column)
    if not columns:
        return labels, np.array([], dtype=np.int64), []
    moments = np.unique(np.concatenate([times for times, _ in columns]))
    grid = []
    for times, values in columns:
        filled = np.full(len(moments), np.nan)
        filled[np.searchsorted(moments, times)] = values
        grid.append(filled)
    return labels, moments, grid


def csv_chunks(labels, moments, grid, rows_per_chunk=5000):
    """Texte CSV par morceaux (réponse en flux) ; cellule vide quand il n'y a pas de mesure."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator='\n')
    writer.writerow(['gmt'] + labels)
    texts = np.datetime_as_string(moments.astype('datetime64[s]'), unit='s')
    columns = [as_json_values(column) for column in grid]
    for i, text in enumerate(texts):
        writer.writerow([text.replace('T', ' ')] + ['' if column[i] is None else column[i] for column in columns])
        if i % rows_per_chunk == rows_per_chunk - 1:
            yield buffer.getvalue()
            buffer.seek(0)
            buffer.truncate()
    yield buffer.getvalue()
