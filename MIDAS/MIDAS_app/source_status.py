"""Disponibilité des sources externes.

Une seule liste pour la page Statut, l'icône de la barre de navigation, les badges SVG et
l'API (status/third-party). Le résultat est gardé quelques minutes en cache : la barre de
navigation l'affiche sur chaque page, et sans cache chaque affichage interrogeait les sources.
Les sources sont testées en parallèle : une source lente ne retarde pas les autres.
"""
import unicodedata
import warnings
from concurrent.futures import ThreadPoolExecutor
from typing import NamedTuple

import requests
from django.core.cache import cache


class Check(NamedTuple):
    url: str           # adresse testée (réponse 200 attendue)
    site: str          # site du fournisseur, lien de la page Statut
    verify: bool = True  # vérification du certificat TLS


# nom affiché -> test ; l'ordre est celui de la page Statut
SOURCES = {
    'ClimaCity': Check(
        # Tableau de bord public Grafana (l'ancien export Axis n'existe plus).
        # Son certificat TLS ne correspond pas au nom (12.2026) : pas de vérification pour ce test.
        'https://www.climacity.org/api/public/dashboards/f10b921888664b1a92a62d95efc7e7b7',
        'https://www.climacity.org/',
        False,
    ),
    'SABRA': Check('https://www.ropag-data.ch/gechairmo/i_extr.php', 'https://www.ropag-data.ch/'),
    # portail public de la Veille hydrologique (page d'accueil des stations)
    'VHG': Check('https://vhg.ch/xt_vh_718536/index.php', 'https://vhg.ch/'),
    # catalogue STAC de l'open data MétéoSuisse, station Genève-Cointrin
    'MétéoSuisse': Check('https://data.geo.admin.ch/api/stac/v1/collections/ch.meteoschweiz.ogd-smn/items/gve',
                         'https://opendatadocs.meteoswiss.ch/'),
    'Agrometeo': Check('https://www.agrometeo.ch/backend/api/sensors', 'https://www.agrometeo.ch/'),
    # LINDAS : la dernière observation du Rhône à la Halle de l'Île existe
    'OFEV': Check('https://ld.admin.ch/query?query=ASK%20%7B%20%3Chttps%3A//environment.ld.admin.ch/foen/hydro'
                  '/river/observation/2606%3E%20%3Fp%20%3Fo%20%7D',
                  'https://www.hydrodaten.admin.ch/'),
    'Alplakes': Check('https://alplakes-api.eawag.ch/simulations/metadata/delft3d-flow/geneva',
                      'https://www.alplakes.eawag.ch/'),
}

TIMEOUT = 10
CACHE_SECONDS = 300


def slug(name):
    """« MétéoSuisse » -> « meteosuisse » : adresse du badge et clé de cache (ASCII)."""
    decomposed = unicodedata.normalize('NFKD', name.lower())
    return ''.join(c for c in decomposed if c.isascii() and c.isalnum())


def source_name(source):
    """Nom de la source tel que dans SOURCES (« meteosuisse » -> « MétéoSuisse »), ou None."""
    wanted = slug(source)
    for name in SOURCES:
        if slug(name) == wanted:
            return name
    return None


def _check(name):
    check = SOURCES[name]
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')  # InsecureRequestWarning quand verify=False
            response = requests.get(check.url, timeout=TIMEOUT, verify=check.verify,
                                    headers={'User-Agent': 'GExplore-MIDAS statut (https://gexplore.ch)'})
        return response.status_code == 200
    except requests.RequestException:
        return False


def is_available(source):
    """True si la source répond 200, False sinon (source inconnue comprise)."""
    name = source_name(source)
    if name is None:
        return False
    key = 'source_status_' + slug(name)
    available = cache.get(key)
    if available is None:
        available = _check(name)
        cache.set(key, available, CACHE_SECONDS)
    return available


def statuses():
    """[{'name', 'slug', 'site', 'available'}] pour toutes les sources, testées en parallèle."""
    names = list(SOURCES)
    with ThreadPoolExecutor(max_workers=len(names)) as pool:
        results = list(pool.map(is_available, names))
    return [{'name': name, 'slug': slug(name), 'site': SOURCES[name].site, 'available': available}
            for name, available in zip(names, results)]


def unavailable_count():
    """Nombre de sources de SOURCES qui ne répondent pas."""
    return sum(not s['available'] for s in statuses())
