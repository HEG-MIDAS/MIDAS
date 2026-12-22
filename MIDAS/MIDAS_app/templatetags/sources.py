from django import template

from MIDAS_app.source_status import SOURCES, is_available, unavailable_count

register = template.Library()


@register.simple_tag
def status(source):
    if is_available(source):
        return "<i class='status fa-solid fa-circle-check'></i> La source est accessible"
    return "<i class='status fa-solid fa-circle-xmark'></i> La source n'est pas accessible"


@register.simple_tag
def all_status():
    count = unavailable_count()
    if count == 0:
        return '<i class="status fa-solid fa-circle-check" data-bs-toggle="tooltip" data-bs-placement="bottom" title="Toutes les sources sont opérationnelles"></i>'
    elif count < len(SOURCES):
        return '<i class="status fa-solid fa-circle-exclamation" data-bs-toggle="tooltip" data-bs-placement="bottom" title="Certaines sources ne sont pas accessibles"></i>'
    else:
        return '<i class="status fa-solid fa-circle-xmark" data-bs-toggle="tooltip" data-bs-placement="bottom" title="Aucune des sources n\'est accessible"></i>'
