"""Disponibilité des sources externes.

Une seule liste pour la page Statut, l'icône de la barre de navigation, les badges SVG et
l'API (status/third-party). Le résultat est gardé quelques minutes en cache : la barre de
navigation l'affiche sur chaque page, et sans cache chaque affichage interrogeait les sources.
"""
import warnings

import requests
from django.core.cache import cache

# nom affiché -> (url testée, vérification du certificat TLS)
SOURCES = {
    'ClimaCity': (
        # Tableau de bord public Grafana (l'ancien export Axis n'existe plus).
        # Son certificat TLS ne correspond pas au nom (12.2026) : pas de vérification pour ce test.
        'https://www.climacity.org/api/public/dashboards/f10b921888664b1a92a62d95efc7e7b7',
        False,
    ),
    'SABRA': ('https://www.ropag-data.ch/gechairmo/i_extr.php', True),
}

TIMEOUT = 10
CACHE_SECONDS = 300


def source_name(source):
    """Nom de la source tel que dans SOURCES (« climacity » -> « ClimaCity »), ou None."""
    for name in SOURCES:
        if source.lower() == name.lower():
            return name
    return None


def is_available(source):
    """True si la source répond 200, False sinon (source inconnue comprise)."""
    name = source_name(source)
    if name is None:
        return False
    key = 'source_status_' + name.lower()
    available = cache.get(key)
    if available is None:
        url, verify = SOURCES[name]
        try:
            with warnings.catch_warnings():
                warnings.simplefilter('ignore')  # InsecureRequestWarning quand verify=False
                available = requests.get(url, timeout=TIMEOUT, verify=verify).status_code == 200
        except requests.RequestException:
            available = False
        cache.set(key, available, CACHE_SECONDS)
    return available


def unavailable_count():
    """Nombre de sources de SOURCES qui ne répondent pas."""
    return sum(not is_available(name) for name in SOURCES)
