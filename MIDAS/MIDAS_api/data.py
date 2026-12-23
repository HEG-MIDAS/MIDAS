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
import math
from os import listdir
from os.path import isdir, join

from django.conf import settings

from MIDAS_app.models import ParametersOfStation, Source, Station

TIME_FORMAT = '%Y-%m-%d %H:%M:%S'
HOUR = datetime.timedelta(hours=1)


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


def station_rows(folder, names, start=None, end=None, limit=None, descending=False):
    """Lignes triées (heure, {colonne: valeur}) d'une station.

    start, end : bornes incluses au format TIME_FORMAT, ou None.
    limit : nombre maximal de lignes, prises au début (à la fin si descending).
    """
    files = year_files(folder)
    years = sorted(files, reverse=descending)
    if start is not None:
        years = [y for y in years if y >= int(start[:4]) - 1]
    if end is not None:
        years = [y for y in years if y <= int(end[:4]) + 1]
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


def search(sources, stations, parameters, start=None, end=None, limit=None, descending=False):
    """Données demandées : ({source: {station: lignes}}, message d'erreur ou None).

    Les sources sont rendues dans l'ordre de la demande, les stations dans l'ordre de la base.
    Seuls les paramètres liés à la station (ParametersOfStation) sont lus.
    """
    # isoformat garde 4 chiffres pour l'année (strftime écrit « 5 » pour l'an 5)
    start_text = start.isoformat(' ', 'seconds') if start is not None else None
    end_text = end.isoformat(' ', 'seconds') if end is not None else None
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
            wanted = names.get(station.id, [])
            rows = station_rows(folder, wanted, start_text, end_text, limit, descending) if wanted else []
            results.setdefault(source.name, {})[station.name] = rows
    if not results:
        return results, 'No matching station found' if missing_folder else 'No Data found'
    return results, None


def hourly_series(rows):
    """{colonne: [[heure, valeur], ...]} pour le tableau de bord.

    Les heures manquantes entre deux valeurs d'une même colonne sont ajoutées avec "".
    """
    series = {}
    previous = {}
    for moment, values in rows:
        current = None
        for key, value in values.items():
            points = series.get(key)
            if current is None:
                current = datetime.datetime.fromisoformat(moment)
            if points is None:
                series[key] = [[moment, value]]
            else:
                gap = previous[key] + HOUR
                while gap < current:
                    points.append([gap.strftime(TIME_FORMAT), ""])
                    gap += HOUR
                points.append([moment, value])
            previous[key] = current
    return series
