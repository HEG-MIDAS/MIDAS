"""Garde-fous des requêtes de données (API publique et tableau de bord).

Une requête de données lit des fichiers CSV annuels : son coût dépend du nombre de stations et d'années
demandées. Ces plafonds bornent le travail d'une requête, les limites de débit bornent le nombre de
requêtes.
"""
import datetime

from django.conf import settings
from rest_framework.throttling import SimpleRateThrottle

MAX_SOURCES = 10
MAX_STATIONS = 8
MAX_PARAMETERS = 8
MAX_YEARS = 50
# Volume d'une requête : stations × paramètres × années (une année horaire = 8 760 lignes).
# 200 : par ex. 1 station et 4 paramètres sur 50 ans, ou 8 stations et 8 paramètres sur 3 ans.
MAX_VOLUME = 200

DATE_FORMAT = "%Y-%m-%d %H:%M:%S"


def parse_date(value):
    """Date « AAAA-MM-JJ HH:MM:SS » (chiffres non complétés acceptés, comme avant) ou ISO 8601."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(value)
    try:
        return datetime.datetime.strptime(value, DATE_FORMAT)
    except ValueError:
        parsed = datetime.datetime.fromisoformat(value.replace('Z', '+00:00'))
        if parsed.tzinfo is not None:
            parsed = parsed.astimezone(datetime.timezone.utc).replace(tzinfo=None)
        return parsed


def selection_error(sources, stations, parameters):
    """Message d'erreur si la sélection est mal formée ou trop grande, sinon None."""
    for name, values, maximum in (('sources', sources, MAX_SOURCES), ('stations', stations, MAX_STATIONS),
                                  ('parameters', parameters, MAX_PARAMETERS)):
        if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
            return f"{name} doit être une liste de textes"
        if len(values) > maximum:
            return f"Au plus {maximum} {name} par requête"
    return None


def period_error(start, end):
    if start is not None and end is not None:
        if end < start:
            return "End Date smaller than start Date"
        if end - start > datetime.timedelta(days=366 * MAX_YEARS):
            return f"Période limitée à {MAX_YEARS} ans par requête"
    return None


def volume_error(start, end, stations, parameters):
    """Message si la période est trop longue pour le nombre de stations et de paramètres demandés."""
    if start is None or end is None:
        return None
    station_count, parameter_count = max(1, len(set(stations))), max(1, len(set(parameters)))
    allowed = min(MAX_YEARS, MAX_VOLUME // (station_count * parameter_count))
    if end - start > datetime.timedelta(days=366 * allowed):
        return (f"Pour {station_count} station(s) et {parameter_count} paramètre(s), la période est limitée "
                f"à {allowed} ans par requête")
    return None


class SessionRateThrottle(SimpleRateThrottle):
    """Limite de débit par session de navigateur.

    En prod, le proxy Docker Swarm masque l'adresse des visiteurs : une limite par adresse IP serait
    commune à tous. La session (obligatoire pour le jeton CSRF des vues du tableau de bord) sert donc
    d'identifiant.
    """
    scope = 'dashboard'

    def __init__(self, scope=None):
        if scope:
            self.scope = scope
        super().__init__()

    def get_cache_key(self, request, view):
        session = getattr(request, 'session', None)
        if session is None:
            return None
        if not session.session_key:
            session.save()
        return self.cache_format % {'scope': self.scope, 'ident': session.session_key}


class GlobalRateThrottle(SimpleRateThrottle):
    """Plafond commun à tous les visiteurs, pour que le serveur reste disponible."""
    scope = 'dashboard_global'

    def __init__(self, scope=None):
        if scope:
            self.scope = scope
        super().__init__()

    def get_cache_key(self, request, view):
        return self.cache_format % {'scope': self.scope, 'ident': 'tous'}


def throttled(request, *throttles):
    """Secondes à attendre si une des limites est atteinte, sinon None."""
    for throttle in throttles:
        if not throttle.allow_request(request, None):
            return max(1, int(throttle.wait() or 1))
    return None
