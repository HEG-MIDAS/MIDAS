import json
import os
import subprocess
import sys
from urllib.parse import urlencode
import mimetypes
import django
import datetime
from wsgiref import headers
import requests
from django.http import HttpResponse, FileResponse, Http404, JsonResponse, StreamingHttpResponse
from django.shortcuts import redirect, render
from django.conf import settings
from django.contrib.auth.decorators import login_required, user_passes_test
from os import listdir
from os.path import isfile, join, splitext
from .forms import DateSelection, TokenForm
from .models import GroupOfFavorite, Favorite, Token, Source, Station
from . import seo
from MIDAS_app.models import Favorite, User
from django.middleware import csrf
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.gzip import gzip_page
from django.views.decorators.http import require_http_methods
import random
from MIDAS_api.data import (MAX_DOWNLOAD_CELLS, csv_chunks, csv_table, dashboard_series, date_text, search,
                             station_columns)
from MIDAS_api.serializers import StationDashboardSerializer
from MIDAS_api.views import parameter_groups
from django.contrib import messages
from . import update_db
from .source_status import source_name, is_available, statuses
from .visits import log_visit
from MIDAS_api.limits import (GlobalRateThrottle, SessionRateThrottle, parse_date, period_error,
                              selection_error, throttled, volume_error)
import threading


def index(request):
    log_visit(request, request.user)
    context = {'sources': list(Source.objects.values('name', 'slug'))}
    return render(request, 'index.html', context)


# Listes envoyées par le tableau de bord pour remplir les cases à cocher (requêtes légères)
MAX_LIST_ITEMS = 100


def json_body(request):
    try:
        body = json.loads(request.body or b'{}')
    except (ValueError, UnicodeDecodeError):
        return None
    return body if isinstance(body, dict) else None


def is_text_list(value, maximum=MAX_LIST_ITEMS):
    return isinstance(value, list) and len(value) <= maximum and all(isinstance(v, str) for v in value)


def dashboard_error(message, status=400):
    return JsonResponse({'error': message}, status=status)


def too_many_requests(wait):
    response = dashboard_error('Trop de requêtes : réessayez dans quelques secondes.', 429)
    response['Retry-After'] = str(wait)
    return response


@gzip_page
@require_http_methods(["POST"])
def stations_dashboard(request):
    log_visit(request, request.user)
    wait = throttled(request, SessionRateThrottle('dashboard'), GlobalRateThrottle('dashboard_global'))
    if wait:
        return too_many_requests(wait)

    jsonData = json_body(request)
    if jsonData is None:
        return dashboard_error('Corps JSON attendu')
    sources = jsonData.get('sources')
    if not (isinstance(sources, str) or is_text_list(sources)):
        return dashboard_error('sources : liste de textes attendue')

    source_slugs = [sources] if isinstance(sources, str) else sources
    stations = Station.objects.filter(source__slug__in=source_slugs).select_related('source').order_by('id')
    return JsonResponse(StationDashboardSerializer(stations, many=True).data, safe=False)


@gzip_page
@require_http_methods(["POST"])
def parameters_dashboard(request):
    log_visit(request, request.user)
    wait = throttled(request, SessionRateThrottle('dashboard'), GlobalRateThrottle('dashboard_global'))
    if wait:
        return too_many_requests(wait)

    jsonData = json_body(request)
    if jsonData is None:
        return dashboard_error('Corps JSON attendu')
    sources = jsonData.get('sources')
    stations = jsonData.get('stations')
    for value in (sources, stations):
        if not (value is None or isinstance(value, str) or is_text_list(value)):
            return dashboard_error('sources et stations : listes de textes attendues')

    if stations is None:
        return JsonResponse([], safe=False)
    data = []
    for parameter, links in parameter_groups([stations] if isinstance(stations, str) else stations):
        data.append({'source': ','.join(link.station.source.slug for link in links),
                     'station': ','.join(link.station.slug for link in links),
                     'name': parameter.name, 'slug': parameter.slug, 'infos': parameter.infos})
    return JsonResponse(data, safe=False)


def dashboard_selection(request):
    """Sélection d'une requête de données du tableau de bord : (dict, None) ou (None, réponse d'erreur)."""
    wait = throttled(request, SessionRateThrottle('dashboard_data'), GlobalRateThrottle('dashboard_data_global'))
    if wait:
        return None, too_many_requests(wait)
    body = json_body(request)
    if body is None:
        return None, dashboard_error('Corps JSON attendu')
    sources, stations, parameters = body.get('sources'), body.get('stations'), body.get('parameters')
    error = selection_error(sources, stations, parameters)
    if error:
        return None, dashboard_error(error)
    try:
        start, end = parse_date(body.get('starting_date')), parse_date(body.get('ending_date'))
    except ValueError:
        return None, dashboard_error('Dates invalides')
    if start is None or end is None:
        return None, dashboard_error('Dates de début et de fin attendues')
    error = period_error(start, end) or volume_error(start, end, stations, parameters)
    if error:
        return None, dashboard_error(error)
    return {'sources': sources, 'stations': stations, 'parameters': parameters, 'start': start, 'end': end}, None


def dashboard_columns(selection):
    """Lecture des colonnes demandées : ({source: {station: colonnes}}, message d'erreur ou None)."""
    start_text, end_text = date_text(selection['start']), date_text(selection['end'])
    return search(selection['sources'], selection['stations'], selection['parameters'],
                  lambda folder, names: station_columns(folder, names, start_text, end_text))


@gzip_page
@require_http_methods(["POST"])
def request_data_dasboard(request):
    """Séries du graphique : voir MIDAS_api.data.dashboard_series pour le format."""
    log_visit(request, request.user)
    selection, error_response = dashboard_selection(request)
    if error_response:
        return error_response
    found, error = dashboard_columns(selection)
    if error:
        return dashboard_error(error)
    return JsonResponse(dashboard_series(found, selection['start'], selection['end']))


@gzip_page
@require_http_methods(["POST"])
def download_data_dashboard(request):
    """Fichier CSV des mesures (horaires, non agrégées) de la sélection."""
    log_visit(request, request.user)
    selection, error_response = dashboard_selection(request)
    if error_response:
        return error_response
    found, error = dashboard_columns(selection)
    if error:
        return dashboard_error(error)
    labels, moments, grid = csv_table(found)
    if not labels:
        return dashboard_error('Aucune donnée pour cette sélection')
    cells = len(moments) * len(labels)
    if cells > MAX_DOWNLOAD_CELLS:
        count, maximum = (f'{n:,}'.replace(',', "'") for n in (cells, MAX_DOWNLOAD_CELLS))
        return dashboard_error(f'Trop de valeurs pour un fichier ({count}, au plus {maximum}) : '
                               'réduisez la période ou la sélection')
    response = StreamingHttpResponse(csv_chunks(labels, moments, grid), content_type='text/csv; charset=utf-8')
    name = 'gexplore_{}_{}.csv'.format(*(date_text(selection[k])[:10] for k in ('start', 'end')))
    response['Content-Disposition'] = f'attachment; filename="{name}"'
    return response


def statut(request):
    log_visit(request, request.user)
    context = {'sources': statuses()}
    return render(request, 'statut.html', context)

def statut_badge(request, source):
    name = source_name(source)
    if name is None:
        raise Http404
    context = {'source': name, 'msg': 'ok' if is_available(name) else 'error'}
    return render(request, 'includes/statut_badge.html', context, 'image/svg+xml')

@login_required
@require_http_methods(["POST"])
def favorite_deletion(request,slug):
    user_favorites_group = GroupOfFavorite.objects.filter(user=request.user.id).filter(slug=slug).delete()
    return redirect(manage_favorite)

@login_required
def manage_favorite(request):
    log_visit(request, request.user)
    user_favorites_group = GroupOfFavorite.objects.filter(user=request.user.id)
    list = {}
    i = 0
    for g in user_favorites_group:
        list[i] = {
            'name': g.name,
            'slug': g.slug,
            'favorites': []
        }
        for f in g.favorite.all():
            stations = []
            params = []
            for p in f.parameters_of_station.all():
                if p.station.name not in stations:
                    stations.append(p.station.name)
                if p.parameter.name not in params:
                    params.append(p.parameter.name)
            list[i]['favorites'].append({
                'id': f.id,
                'starting_date':datetime.datetime.strftime(f.starting_date,'%Y-%m-%d'),
                'ending_date':datetime.datetime.strftime(f.ending_date,'%Y-%m-%d'),
                'stations':stations,
                'parameters':params
            })
        i+=1
    context = {
        'list': list
    }
    return render(request, 'favorites.html',context)


@login_required
@require_http_methods(["POST"])
def token_deletion(request,slug):
    user_favorites_group = Token.objects.filter(user=request.user.id).filter(slug=slug).delete()
    return redirect(manage_token)

def token_form_errors(request, form):
    for errors in form.errors.values():
        for error in errors:
            messages.error(request, error, extra_tags="form")


@login_required
def manage_token(request):
    log_visit(request, request.user)
    tokens = Token.objects.filter(user=request.user.id)
    context = {
        'form': TokenForm(),
        'list': tokens,
        'form_errors': [],
    }
    if request.method == 'POST':
        # seuls les jetons de l'utilisateur connecté peuvent être renouvelés ; un nom pris par un
        # autre compte est refusé par le formulaire (nom unique)
        tk = Token.objects.filter(name=request.POST.get("name", ""), user=request.user).first()
        if tk is not None:
            post_form = TokenForm(request.POST,instance=tk)
            if post_form.is_valid():
                tk = post_form.save(request.user)
                messages.info(request,tk,extra_tags="token")
                return redirect('account_token')
            token_form_errors(request, post_form)
            return redirect('account_token')
        else:
            post_form = TokenForm(request.POST)
            if post_form.is_valid():
                tk = post_form.save(request.user)
                messages.info(request,tk,extra_tags="token")
                return redirect('account_token')
            else:
                token_form_errors(request, post_form)
                return redirect('account_token')

    storage = messages.get_messages(request)
    for message in storage:
        if message.extra_tags == "form":
            context['form_errors'].append(message)
        else:
            context[message.extra_tags] = message
    return render(request, 'manage_token.html',context)

DOWNLOADABLE_EXTENSIONS = (".csv", ".txt", ".zip")


def media_subpath(parts):
    """(chemin relatif, chemin absolu) sous MEDIA_ROOT à partir de segments venus de la requête.

    None si un segment remonte (..), est caché (verrous et fichiers temporaires des collecteurs)
    ou si le chemin réel sort de media/ (chemin absolu, lien symbolique).
    """
    root = os.path.realpath(settings.MEDIA_ROOT)
    relative = []
    for part in parts:
        for piece in str(part).replace('\\', '/').split('/'):
            if piece in ('', '.'):
                continue
            if piece.startswith('.') or '\x00' in piece:
                return None
            relative.append(piece)
    full = os.path.realpath(join(root, *relative))
    if os.path.commonpath([root, full]) != root:
        return None
    return '/'.join(relative), full


@login_required
def manage_data(request):
    sources_input = Source.objects.all()
    # Téléchargement : filename est relatif à media/ (« transformed/Source/Station/2025_Station.csv »)
    if request.method == 'POST':
        filename = request.POST.get('filename', '')
        target = media_subpath(request.GET.getlist('path') + [filename]) if filename else None
        if target is None or not isfile(target[1]) or not target[1].endswith(DOWNLOADABLE_EXTENSIONS):
            raise Http404
        return FileResponse(open(target[1], 'rb'), as_attachment=True, filename=os.path.basename(target[1]))

    # Navigation dans les dossiers de media/
    target = media_subpath(request.GET.getlist('path'))
    if target is None or not os.path.isdir(target[1]):
        raise Http404
    path, media_path = target
    segments = path.split('/') if path else []
    # lien d'un sous-dossier = path_redirect + nom du dossier (encodé dans le gabarit)
    path_redirect = '?' + urlencode([('path', p) for p in segments] + [('path', '')])

    folder_tuples = []
    # Iterate over each element of the media path and create tuple (name, True if file else False)
    for e in listdir(media_path):
        if e.startswith('.'):
            continue
        if not isfile(join(media_path, e)):
            folder_tuples.append((e, False))
        elif e.endswith(DOWNLOADABLE_EXTENSIONS):
            folder_tuples.append((e, True))

    # Filter the tuples by alphabetical order
    folder_tuples.sort(key=lambda tup: tup[0])

    originFlavourText = 'Données transformées' if request.GET.get('origin', '') == 'transformed' else 'Données originelles'
    form = DateSelection
    context = {
        'sources_input': sources_input,
        'file': folder_tuples,
        'origin': request.GET.get('origin', ''),
        'origin_flavour': originFlavourText,
        'source': request.GET.get('source', ''),
        'path_redirect': path_redirect,
        'path': path,
        'form': form,
    }
    return render(request, 'manage_data.html', context)


def run_in_background(commands, cwd):
    """Lance les commandes l'une après l'autre sans faire attendre la page (une récolte peut durer
    bien plus que le délai accordé à une requête). Résultats dans les journaux du conteneur."""
    def run():
        for command in commands:
            print("Récolte : lancement de {}".format(' '.join(command[1:])))
            code = subprocess.run(command, cwd=cwd).returncode
            print("Récolte : {} terminé (code {})".format(' '.join(command[1:]), code))
    if commands:
        threading.Thread(target=run, daemon=True).start()


@user_passes_test(lambda u: u.is_superuser)
@require_http_methods(["POST"])
def harvest_data(request):
    log_visit(request, request.user)
    if 'updateOperation' in request.POST and request.POST['updateOperation'] == 'files':
        try:
            start = datetime.date.fromisoformat(request.POST.get('starting_date', '')[:10]).isoformat()
            end = datetime.date.fromisoformat(request.POST.get('ending_date', '')[:10]).isoformat()
        except ValueError:
            start = end = None
        if start and end:
            # slug de la source -> commande (liste d'arguments, sans shell) ; les scripts sans dates
            # récupèrent tout ce que leur source garde (MétéoSuisse : tout l'historique, OFEV : 40 jours)
            source_dict = {
                "climacity": ['Climacity/climacity.py', '-s', start, '-e', end],
                "sabra": ['SABRA/sabra.py', '-s', start, '-e', end],
                "vhg": ['VHG/vhg_public.py', '--valide', '-s', start, '-e', end],
                "meteosuisse": ['MeteoSuisse/meteosuisse.py', '--historique'],
                "agrometeo": ['Agrometeo/agrometeo.py', '-s', start, '-e', end],
                "ofev": ['OFEV/ofev.py', '--graphiques', '40'],
                "alplakes": ['Alplakes/alplakes.py', '-s', start, '-e', end],
            }
            root = os.path.join(settings.BASE_DIR, '..')
            commands = [[sys.executable] + source_dict[s] for s in request.POST.getlist('source_list') if s in source_dict]
            run_in_background(commands, root)
    elif request.POST.get('updateOperation') == 'db':
        run_in_background([[sys.executable, 'MIDAS/manage.py', 'insert_ssp_db']], os.path.join(settings.BASE_DIR, '..'))
    elif request.POST.get('updateOperation') == 'dbInfos':
        run_in_background([[sys.executable, 'MIDAS/manage.py', 'update_db_params_infos']], os.path.join(settings.BASE_DIR, '..'))

    return redirect(manage_data)


def about(request):
    log_visit(request, request.user)
    return render(request, 'about.html')


def hackathon(request):
    log_visit(request, request.user)
    return render(request, 'hackathon.html')


def robots_txt(request):
    return HttpResponse(seo.robots_txt(request), content_type='text/plain; charset=utf-8')


def sitemap_xml(request):
    return render(request, 'sitemap.xml', {'urls': seo.sitemap_urls(request)}, content_type='application/xml; charset=utf-8')

