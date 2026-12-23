"""Adresse versionnée des fichiers statiques du site.

Le serveur statique n'envoie pas d'en-tête de cache : un navigateur garde alors un CSS d'autant
plus longtemps qu'il était ancien (cache heuristique), et ne voit pas les changements après une
mise à jour. ?v=<empreinte du contenu> change l'adresse dès que le fichier change.
"""
import hashlib
import os
from functools import lru_cache

from django import template
from django.contrib.staticfiles import finders
from django.templatetags.static import static

register = template.Library()


@lru_cache(maxsize=256)
def _hash(found, mtime_ns):
    with open(found, 'rb') as f:
        return hashlib.md5(f.read(), usedforsecurity=False).hexdigest()[:10]


def _fingerprint(path):
    # Clé (fichier, date de modification) : une feuille reconstruite (Tailwind en mode watch)
    # reçoit aussitôt une nouvelle adresse, sans relire le fichier à chaque page.
    found = finders.find(path)
    if not found:
        return ''
    try:
        mtime_ns = os.stat(found).st_mtime_ns
    except OSError:
        return ''
    return _hash(found, mtime_ns)


@register.simple_tag
def asset(path):
    """{% asset 'css/gexplore.css' %} -> /static/css/gexplore.css?v=0123456789"""
    fingerprint = _fingerprint(path)
    url = static(path)
    return '{}?v={}'.format(url, fingerprint) if fingerprint else url
