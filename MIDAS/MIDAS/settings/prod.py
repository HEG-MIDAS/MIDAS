from .base import *
import os

# Debug desactive en production (DJANGO_DEBUG=1 pour le reactiver ponctuellement).
# Sans DEBUG, Django ne sert plus /static/ lui-meme : c'est WhiteNoise (middleware dans base.py) qui le fait.
DEBUG = os.environ.get('DJANGO_DEBUG', '0') == '1'
LANGUAGE_CODE = 'fr-ch'
STATIC_ROOT=os.path.join(BASE_DIR,'../static')
COMPRESS_ENABLED = True

# Noms d'hôte servis (en-tête Host) ; DJANGO_ALLOWED_HOSTS="a.ch,b.ch" pour en changer
ALLOWED_HOSTS = [h.strip() for h in os.environ.get('DJANGO_ALLOWED_HOSTS', 'gexplore.ch,www.gexplore.ch,localhost,127.0.0.1').split(',') if h.strip()]

# HTTPS : Traefik termine TLS (et redirige HTTP vers HTTPS) puis transmet X-Forwarded-Proto
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_HSTS_SECONDS = 31536000