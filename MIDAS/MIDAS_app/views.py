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
from django.http import HttpRequest, HttpResponse, FileResponse, Http404, JsonResponse
from django.shortcuts import redirect, render
from django.conf import settings
from django.contrib.auth.decorators import login_required, user_passes_test
from os import listdir
from os.path import isfile, join, splitext
from .forms import DateSelection, TokenForm
from .models import GroupOfFavorite, Favorite, Token, Source
from MIDAS_app.models import Favorite, User
from django.middleware import csrf
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_http_methods
import random
from MIDAS_api.views import *
from rest_framework.request import Request
from django.contrib import messages
from . import update_db
from .source_status import source_name, is_available, statuses
import time
from .visits import log_visit
from MIDAS_api.limits import (GlobalRateThrottle, SessionRateThrottle, parse_date, period_error,
                              selection_error, throttled)
import threading
import decimal


class DecimalEncoder(json.JSONEncoder):
    def default(self, o):
        if isinstance(o, decimal.Decimal):
            return str(o)
        return super(DecimalEncoder, self).default(o)
    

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


@require_http_methods(["POST"])
def stations_dashboard(request):
    log_visit(request, request.user)
    wait = throttled(request, SessionRateThrottle('dashboard'), GlobalRateThrottle('dashboard_global'))
    if wait:
        return too_many_requests(wait)
    data = []

    jsonData = json_body(request)
    if jsonData is None:
        return dashboard_error('Corps JSON attendu')
    sources = jsonData.get('sources')
    if not (isinstance(sources, str) or is_text_list(sources)):
        return dashboard_error('sources : liste de textes attendue')

    request_user = request.user

    request = HttpRequest()
    new_request = Request(request)
    new_request.method = 'POST'
    new_request.data['sources'] = sources

    new_request.user = request_user

    data_stations_response = json.loads(json.dumps(FilterView().post(new_request).data))
    # print(data_stations_response)
    for station in data_stations_response:
        data.append({'source': station['source'], 'name': station['name'], 'slug': station['slug'], 'latitude': station['latitude'], 'longitude': station['longitude'], 'coordinates_exact': station['coordinates_exact']})

    return JsonResponse(json.dumps(data), safe=False)


@require_http_methods(["POST"])
def parameters_dashboard(request):
    log_visit(request, request.user)
    wait = throttled(request, SessionRateThrottle('dashboard'), GlobalRateThrottle('dashboard_global'))
    if wait:
        return too_many_requests(wait)
    data = []

    jsonData = json_body(request)
    if jsonData is None:
        return dashboard_error('Corps JSON attendu')
    sources = jsonData.get('sources')
    stations = jsonData.get('stations')
    for value in (sources, stations):
        if not (value is None or isinstance(value, str) or is_text_list(value)):
            return dashboard_error('sources et stations : listes de textes attendues')

    request_user = request.user

    request = HttpRequest()
    new_request = Request(request)
    new_request.method = 'POST'
    new_request.data['sources'] = sources
    new_request.data['stations'] = stations

    new_request.user = request_user

    # print(FilterView().post(new_request).data)

    data_parameters_response = json.loads(json.dumps(FilterView().post(new_request).data, cls=DecimalEncoder))
    # print(data_parameters_response)
    for parameter in data_parameters_response:
        stations_tmp = []
        sources_tmp = []

        for station in parameter['stations']:
            stations_tmp.append(station['slug'])
            sources_tmp.append(station['source']['slug'])

        data.append({'source': ','.join(sources_tmp), 'station': ','.join(stations_tmp), 'name': parameter['name'], 'slug': parameter['slug'], 'infos': parameter['infos']})

    return JsonResponse(json.dumps(data), safe=False)


@require_http_methods(["POST"])
def request_data_dasboard(request):
    log_visit(request, request.user)
    wait = throttled(request, SessionRateThrottle('dashboard_data'), GlobalRateThrottle('dashboard_data_global'))
    if wait:
        return too_many_requests(wait)
    data = []

    jsonData = json_body(request)
    if jsonData is None:
        return dashboard_error('Corps JSON attendu')
    sources = jsonData.get('sources')
    stations = jsonData.get('stations')
    parameters = jsonData.get('parameters')
    starting_date = jsonData.get('starting_date')
    ending_date = jsonData.get('ending_date')
    error = selection_error(sources, stations, parameters)
    if error:
        return dashboard_error(error)
    try:
        start, end = parse_date(starting_date), parse_date(ending_date)
    except ValueError:
        return dashboard_error('Dates invalides')
    if start is None or end is None:
        return dashboard_error('Dates de début et de fin attendues')
    error = period_error(start, end)
    if error:
        return dashboard_error(error)

    request_user = request.user

    request = HttpRequest()
    new_request = Request(request)
    new_request.method = 'POST'
    new_request.data['sources'] = sources
    new_request.data['stations'] = stations
    new_request.data['parameters'] = parameters
    new_request.data['start_date'] = starting_date
    new_request.data['end_date'] = ending_date

    new_request.user = request_user

    search_response = SearchView().post(new_request)
    if search_response.status_code != 200:
        return dashboard_error(search_response.data.get('error', 'Aucune donnée'), search_response.status_code)
    data_stations_response = json.loads(json.dumps(search_response.data))
    formatted_data = {}

    for source in data_stations_response:
        formatted_data_source = {}
        for station in data_stations_response[str(source)]:
            formatted_data_station = {}
            last_hour = time.strftime("%Y-%m-%d %H:%M:%S")
            for hour in data_stations_response[str(source)][str(station)]:
                for parameter in data_stations_response[str(source)][str(station)][str(hour)]:
                    if str(parameter) not in formatted_data_station:
                        formatted_data_station[str(parameter)] = [[hour, data_stations_response[str(source)][str(station)][str(hour)][str(parameter)]]]
                        # print("If : " + hour)
                    else:
                        #if formatted_data_station[str(parameter)][-1] != [] and (datetime.datetime.strptime(hour, '%Y-%m-%d %H:%M:%S')-datetime.datetime.strptime(formatted_data_station[str(parameter)][-1][0], '%Y-%m-%d %H:%M:%S')) == datetime.timedelta(hours=1):
                        while (datetime.datetime.strptime(last_hour, '%Y-%m-%d %H:%M:%S') + datetime.timedelta(hours=1) < datetime.datetime.strptime(hour, '%Y-%m-%d %H:%M:%S')):
                            last_hour = (datetime.datetime.strptime(last_hour, '%Y-%m-%d %H:%M:%S') + datetime.timedelta(hours=1)).strftime('%Y-%m-%d %H:%M:%S')
                            formatted_data_station[str(parameter)].append([last_hour, ""])
                            # print(last_hour)

                        formatted_data_station[str(parameter)].append([hour, data_stations_response[str(source)][str(station)][str(hour)][str(parameter)]])
                        # print("Else : " + hour)
                        #else:
                            #formatted_data_station[str(parameter)].append([])
                    last_hour = hour # datetime.datetime.strptime(hour, '%Y-%m-%d')
            formatted_data_source[str(station)] = formatted_data_station
        formatted_data[str(source)] = formatted_data_source

    return JsonResponse(json.dumps(formatted_data), safe=False)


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

