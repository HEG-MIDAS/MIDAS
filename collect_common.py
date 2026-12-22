"""Outils communs aux collecteurs de MIDAS (MétéoSuisse, Agrometeo, OFEV, Alplakes, VHG public).

Format des fichiers, le même que pour les sources existantes :

- media/transformed/<Source>/<Station>/<année>_<Station>.csv
- première colonne : l'heure (UTC, « AAAA-MM-JJ HH:MM:SS »), nommée gmt pour les nouvelles sources ;
  une ligne par heure, la valeur de la ligne 15:00 couvrant 15:00 à 16:00 (comme Climacity) ;
- colonnes suivantes : un paramètre chacune, avec les noms déjà utilisés quand la grandeur existe
  (Tamb_Avg, Prec_Tot, DEB...) ; voir parameters.csv pour les descriptions et les unités.

La fusion se fait colonne par colonne : une récolte qui n'apporte que certaines colonnes (par
exemple les données validées de VHG, sans le niveau d'eau) ne vide pas les autres. Une colonne
nouvelle est ajoutée à la fin de l'en-tête existant et laissée vide pour les anciennes lignes.
"""
import contextlib
import datetime as dt
import fcntl
import math
import os
import sys
import tempfile
import time

import requests

ROOT = os.path.dirname(os.path.realpath(__file__))
MEDIA = os.path.join(ROOT, 'media')
DATE_FORMAT = '%Y-%m-%d %H:%M:%S'
USER_AGENT = 'GExplore-MIDAS collecteur (HEG Geneve, https://gexplore.ch)'

_session = None


def log(source: str, message: str) -> None:
    print('[{} {}] {}'.format(source, dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC'), message),
          flush=True)


def session() -> requests.Session:
    global _session
    if _session is None:
        _session = requests.Session()
        _session.headers['User-Agent'] = USER_AGENT
    return _session


def http(method: str, url: str, attempts: int = 3, timeout: int = 60, **kwargs) -> requests.Response:
    """Requête HTTP avec quelques reprises (erreurs réseau et réponses 5xx/429)."""
    for attempt in range(1, attempts + 1):
        try:
            r = session().request(method, url, timeout=timeout, **kwargs)
            if r.status_code < 500 and r.status_code != 429:
                r.raise_for_status()
                return r
            error = '{} {}'.format(r.status_code, r.reason)
        except requests.RequestException as e:
            if isinstance(e, requests.HTTPError):
                raise
            error = str(e)
        if attempt == attempts:
            raise RuntimeError('{} {} : {}'.format(method, url, error))
        time.sleep(5 * attempt)


def fmt(value) -> str:
    """Nombre court et sans perte utile (6 décimales au plus), chaîne vide si absent."""
    if value is None or value == '':
        return ''
    value = float(value)
    if math.isnan(value) or math.isinf(value):
        return ''
    text = '{:.6f}'.format(value).rstrip('0').rstrip('.')
    return '0' if text in ('-0', '') else text


def aggregate(values: list, method: str):
    """Agrège des valeurs : mean, sum, max, min ou direction (moyenne vectorielle des angles)."""
    values = [v for v in values if v is not None]
    if not values:
        return None
    if method == 'sum':
        return sum(values)
    if method == 'max':
        return max(values)
    if method == 'min':
        return min(values)
    if method == 'direction':
        x = sum(math.cos(math.radians(v)) for v in values)
        y = sum(math.sin(math.radians(v)) for v in values)
        return math.degrees(math.atan2(y, x)) % 360
    return sum(values) / len(values)


def hour_of(moment: dt.datetime) -> dt.datetime:
    return moment.replace(minute=0, second=0, microsecond=0)


def to_utc(moment: dt.datetime) -> dt.datetime:
    """datetime avec fuseau -> datetime UTC sans fuseau (forme utilisée dans les fichiers)."""
    return moment.astimezone(dt.timezone.utc).replace(tzinfo=None)


def store(source: str, station: str, rows: dict, columns: list, time_column: str = 'gmt',
          kind: str = 'transformed', suffix: str = '') -> int:
    """Fusionne rows ({datetime UTC: {colonne: valeur}}) dans les fichiers annuels de la station.

    columns : colonnes de la station, dans l'ordre, utilisé pour créer un fichier. Une valeur
    None efface la valeur existante ; une colonne absente d'une ligne ne la touche pas.
    Renvoie le nombre de lignes reçues.
    """
    if not rows:
        return 0  # pas de dossier vide : insert_ssp_db en ferait une station sans données
    folder = os.path.join(MEDIA, kind, source, station)
    os.makedirs(folder, exist_ok=True)
    years = {}
    for moment, values in rows.items():
        years.setdefault(moment.year, {})[moment.strftime(DATE_FORMAT)] = values
    for year, year_rows in sorted(years.items()):
        merge_file(os.path.join(folder, '{}_{}{}.csv'.format(year, station, suffix)), year_rows, columns, time_column)
    return len(rows)


def merge_file(path: str, rows: dict, columns: list, time_column: str) -> None:
    header = [time_column] + list(columns)
    existing = {}
    if os.path.isfile(path):
        with open(path, encoding='utf-8') as f:
            lines = f.read().splitlines()
        if lines:
            old = lines[0].split(',')
            known = {name.strip('*') for name in old[1:]}
            header = old + [c for c in columns if c.strip('*') not in known]
            keys = [name.strip('*') for name in old[1:]]
            for line in lines[1:]:
                parts = line.split(',')
                if parts[0]:
                    existing[parts[0]] = dict(zip(keys, parts[1:]))
    for moment, values in rows.items():
        record = existing.setdefault(moment, {})
        for column, value in values.items():
            record[column.strip('*')] = fmt(value)
    keys = [name.strip('*') for name in header[1:]]
    # Fichier temporaire hors des dossiers de stations (l'API liste ces dossiers pour trouver
    # les années), sur le même volume que media/ pour que os.replace reste atomique.
    tmp_dir = os.path.join(MEDIA, '.tmp')
    os.makedirs(tmp_dir, exist_ok=True)
    with tempfile.NamedTemporaryFile('w', encoding='utf-8', dir=tmp_dir, prefix='merge_',
                                     suffix='.part', delete=False) as tmp:
        tmp.write(','.join(header) + '\n')
        for moment in sorted(existing):
            record = existing[moment]
            tmp.write(','.join([moment] + [record.get(k, '') for k in keys]) + '\n')
    os.replace(tmp.name, path)


def read_rows(source: str, station: str, years: list, kind: str = 'transformed', suffix: str = '') -> dict:
    """Relit des fichiers annuels : {datetime: {colonne: valeur float ou None}}."""
    rows = {}
    for year in years:
        path = os.path.join(MEDIA, kind, source, station, '{}_{}{}.csv'.format(year, station, suffix))
        if not os.path.isfile(path):
            continue
        with open(path, encoding='utf-8') as f:
            lines = f.read().splitlines()
        keys = [name.strip('*') for name in lines[0].split(',')[1:]]
        for line in lines[1:]:
            parts = line.split(',')
            try:
                moment = dt.datetime.strptime(parts[0], DATE_FORMAT)
            except ValueError:
                continue
            rows[moment] = {k: (float(v) if v not in ('', None) else None) for k, v in zip(keys, parts[1:])}
    return rows


def last_moment(source: str, station: str):
    """Dernière heure présente dans les fichiers de la station (None si aucun)."""
    folder = os.path.join(MEDIA, 'transformed', source, station)
    if not os.path.isdir(folder):
        return None
    files = sorted(f for f in os.listdir(folder) if f.endswith('.csv') and f[:4].isdigit())
    for name in reversed(files):
        with open(os.path.join(folder, name), encoding='utf-8') as f:
            lines = f.read().splitlines()
        for line in reversed(lines[1:]):
            try:
                return dt.datetime.strptime(line.split(',')[0], DATE_FORMAT)
            except ValueError:
                continue
    return None


@contextlib.contextmanager
def single_run(name: str):
    """Empêche deux récoltes de la même source en même temps (cron + rattrapage manuel)."""
    os.makedirs(MEDIA, exist_ok=True)
    with open(os.path.join(MEDIA, '.collect_{}.lock'.format(name)), 'w') as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            log(name, 'une autre récolte est en cours, abandon')
            sys.exit(0)
        yield
