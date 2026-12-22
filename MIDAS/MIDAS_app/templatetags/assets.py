"""Adresse versionnée des fichiers statiques du site.

Le serveur statique n'envoie pas d'en-tête de cache : un navigateur garde alors un CSS d'autant
plus longtemps qu'il était ancien (cache heuristique), et ne voit pas les changements après une
mise à jour. ?v=<empreinte du contenu> change l'adresse dès que le fichier change.
"""
import hashlib
from functools import lru_cache

from django import template
from django.contrib.staticfiles import finders
from django.templatetags.static import static

register = template.Library()


@lru_cache(maxsize=None)
def _fingerprint(path):
    found = finders.find(path)
    if not found:
        return ''
    with open(found, 'rb') as f:
        return hashlib.md5(f.read(), usedforsecurity=False).hexdigest()[:10]


@register.simple_tag
def asset(path):
    """{% asset 'css/main.css' %} -> /static/css/main.css?v=0123456789"""
    fingerprint = _fingerprint(path)
    url = static(path)
    return '{}?v={}'.format(url, fingerprint) if fingerprint else url
