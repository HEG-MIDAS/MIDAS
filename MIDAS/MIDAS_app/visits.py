"""Journal des visites : une ligne par requête, sans l'adresse IP du visiteur.

L'adresse n'est jamais écrite dans les journaux (données personnelles). Derrière le proxy Docker Swarm
de la prod, l'application ne voit de toute façon que l'adresse interne du proxy ; le pays n'est indiqué
que lorsque l'adresse reçue est publique.
"""
import ipaddress

from django.contrib.gis.geoip2 import GeoIP2


def client_ip(request):
    forwarded = request.META.get('HTTP_X_FORWARDED_FOR')
    if forwarded:
        return forwarded.split(',')[0].strip()
    return request.META.get('REMOTE_ADDR', '')


def country_of(ip):
    try:
        if not ipaddress.ip_address(ip).is_global:
            return None
        return GeoIP2().country_name(ip)
    except Exception:
        return None


def log_visit(request, user=None):
    """user : utilisateur ou libellé déjà connu (ne jamais lire request.user d'une requête DRF ici :
    l'authentification DRF appelle cette fonction et y reviendrait en boucle)."""
    country = country_of(client_ip(request)) or 'inconnu'
    who = 'anonyme' if user is None or getattr(user, 'is_anonymous', False) or str(user) == '' else user
    print(f"Visite | Pays : {country} | Utilisateur : {who} | {request.method} {request.path}")
