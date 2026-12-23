from django import template

from MIDAS_app.source_status import SOURCES, unavailable_count

register = template.Library()


@register.simple_tag
def sources_online():
    """Pastille de la barre de navigation : {'online': n, 'total': N, 'level': 'ok' | 'warn' | 'ko'}."""
    total = len(SOURCES)
    online = total - unavailable_count()
    level = 'ok' if online == total else ('ko' if online <= 0 else 'warn')
    return {'online': online, 'total': total, 'level': level}
