"""Search engines and link previews (Open Graph): description, sharing title and indexing of each page.

Only the public pages listed in PAGES are indexed and listed in sitemap.xml; every other page (account,
data management, errors) gets <meta name="robots" content="noindex">.
"""
import json

from django.urls import reverse
from django.utils.safestring import mark_safe

SITE_NAME = 'GExplore'
SHARE_IMAGE = '/static/img/partage/gexplore.jpg'
SHARE_IMAGE_SIZE = (1200, 630)
SHARE_IMAGE_ALT = "Carte des stations de mesure GExplore autour du Léman et de Genève, à côté du titre " \
                  "« Le climat et l'eau du Grand Genève en données »."

DEFAULT = {
    'title': "GExplore — climat et eau du Grand Genève",
    'description': "Données climatiques et hydrologiques du Grand Genève : carte des stations, graphiques, "
                   "téléchargement CSV et API.",
}

# url_name -> sharing title and description (about 150 characters: search engines cut longer ones)
PAGES = {
    'index': {
        'title': "GExplore — climat et eau du Grand Genève",
        'description': "Le climat et l'eau du Grand Genève en données : températures, pluie, débits, lacs, qualité "
                       "de l'air et pollens, en carte, en graphiques et en CSV.",
    },
    'about': {
        'title': "À propos de GExplore",
        'description': "GExplore, issu du projet MIDAS de la HEG et de l'HEPIA Genève, réunit les données "
                       "climatiques et hydrologiques du Grand Genève. Sources et crédits.",
    },
    'statut': {
        'title': "Statut des sources — GExplore",
        'description': "État en direct des sources de données de GExplore : MétéoSuisse, OFEV, SABRA, Veille "
                       "hydrologique, Agrometeo, Alplakes et Climacity.",
    },
    'doc': {
        'title': "Documentation de l'API GExplore",
        'description': "Documentation de l'API GExplore : sources, stations, paramètres et séries de mesures du "
                       "climat et de l'eau du Grand Genève, en JSON.",
    },
    'hackathon': {
        'title': "Hackathon Smart City Xperience — GExplore",
        'description': "Hackathon Smart City Xperience du projet MIDAS (HEG et HEPIA) : 24 heures pour créer un "
                       "prototype à partir des données climatiques du Grand Genève.",
    },
}

# Order of the pages in sitemap.xml
SITEMAP = ['index', 'about', 'statut', 'doc', 'hackathon']

# Paths crawlers skip: accounts, data management, raw API data and the dashboard's data endpoints
# (/api/doc/ stays allowed: the longest matching rule wins)
ROBOTS_DISALLOW = [
    '/admin/', '/api/',
    '/login/', '/logout/', '/password_change/', '/password_reset/', '/reset/',
    '/change-password/', '/change-password-success/', '/reset-password/', '/reset-password-success/',
    '/reset-success/',
    '/manage-data/', '/harvest-data/', '/manage-favorite', '/delete-favorite/', '/manage-token/', '/delete-token/',
    '/stations-dashboard/', '/parameters-dashboard/', '/request-data-dashboard/', '/download-data-dashboard/',
]


def seo(request):
    """Context processor: `seo` for layouts/base.html."""
    match = getattr(request, 'resolver_match', None)
    name = match.url_name if match else None
    page = PAGES.get(name)
    return {'seo': {
        **(page or DEFAULT),
        'indexed': page is not None,
        'canonical': request.build_absolute_uri(request.path),
        'site_name': SITE_NAME,
        'image': request.build_absolute_uri(SHARE_IMAGE),
        'image_width': SHARE_IMAGE_SIZE[0],
        'image_height': SHARE_IMAGE_SIZE[1],
        'image_alt': SHARE_IMAGE_ALT,
        'json_ld': structured_data(request) if name == 'index' else None,
    }}


# Same escaping as Django's json_script: no "</script>" can close the tag early
JSON_SCRIPT_ESCAPES = {ord('>'): '\\u003E', ord('<'): '\\u003C', ord('&'): '\\u0026'}


def structured_data(request):
    """JSON-LD of the home page (schema.org WebSite + Dataset), for search engines' rich results."""
    home = request.build_absolute_uri(reverse('index'))
    creators = [
        {'@type': 'Organization', 'name': "Haute école de gestion de Genève (HEG)"},
        {'@type': 'Organization', 'name': "Haute école du paysage, d'ingénierie et d'architecture de Genève (HEPIA)"},
    ]
    data = {'@context': 'https://schema.org', '@graph': [
        {
            '@type': 'WebSite',
            'name': SITE_NAME,
            'url': home,
            'inLanguage': 'fr-CH',
            'description': PAGES['index']['description'],
        },
        {
            '@type': 'Dataset',
            'name': "Données climatiques et hydrologiques du Grand Genève",
            'description': "Mesures de stations du Grand Genève réunies par le projet MIDAS : température de "
                           "l'air, pluie, humidité, rayonnement, vent, neige, ensoleillement, température de "
                           "l'eau, débits et niveaux des cours d'eau et des lacs, qualité de l'air (NO2, O3, PM10, "
                           "PM2.5), pollens et phénologie des plantes. Consultables sur une carte, en graphiques et "
                           "téléchargeables en CSV.",
            'url': home,
            'inLanguage': 'fr-CH',
            'isAccessibleForFree': True,
            'creator': creators,
            'keywords': ['climat', 'météo', 'hydrologie', 'Genève', 'Grand Genève', 'Léman', 'température',
                         'précipitations', 'débit', "qualité de l'air", 'pollens', 'phénologie'],
            'spatialCoverage': {
                '@type': 'Place',
                'name': 'Grand Genève',
                'geo': {'@type': 'GeoShape', 'box': '46.139 5.971 46.348 6.293'},
            },
        },
    ]}
    return mark_safe(json.dumps(data, ensure_ascii=False).translate(JSON_SCRIPT_ESCAPES))


def sitemap_urls(request):
    return [request.build_absolute_uri(reverse(name)) for name in SITEMAP]


def robots_txt(request):
    lines = ['User-agent: *', 'Allow: /', 'Allow: /api/doc/']
    lines += [f'Disallow: {path}' for path in ROBOTS_DISALLOW]
    lines += ['', f"Sitemap: {request.build_absolute_uri(reverse('sitemap_xml'))}"]
    return '\n'.join(lines) + '\n'
