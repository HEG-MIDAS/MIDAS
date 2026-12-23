from urllib.parse import urlencode

from django import template
from django.utils.html import format_html
from django.utils.safestring import mark_safe

register = template.Library()
@register.simple_tag
def check_type(filename):
    """Icône d'un fichier (templatetags/icons.py) : {% check_type name as kind %}{% icon kind %}"""
    if filename.endswith('.zip'):
        return 'file-archive'
    elif filename.endswith('.csv'):
        return 'file-table'
    return 'file'

@register.filter(name='split')
def split(value, key):
    """
        Returns the value turned into a list.
    """
    return value.split(key)

FOLDER_LABELS = {'original': 'Données originelles', 'transformed': 'Données transformées'}


@register.simple_tag
def breadcrumb(path):
    """
        Returns breadcrumb from given path (noms échappés : ils viennent de l'adresse)
    """
    if path == "":
        return mark_safe('<li class="breadcrumb-item">Données</li>')
    items = [mark_safe('<li class="breadcrumb-item"><a href="/manage-data/">Données</a></li>')]
    parts = path.split("/")
    for i, part in enumerate(parts):
        label = FOLDER_LABELS.get(part, part)
        if i < len(parts) - 1:
            url = '/manage-data/?' + urlencode([('path', p) for p in parts[:i + 1]])
            items.append(format_html('<li class="breadcrumb-item"><a href="{}">{}</a></li>', url, label))
        else:
            items.append(format_html('<li class="breadcrumb-item">{}</li>', label))
    return mark_safe(''.join(items))
