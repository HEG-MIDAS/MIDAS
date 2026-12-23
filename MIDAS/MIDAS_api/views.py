import datetime
from hashlib import sha256
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import BasePermission, IsAuthenticated, SAFE_METHODS
from rest_framework import views
from rest_framework.response import Response
from rest_framework import authentication
from rest_framework import generics
from .serializers import StatusSerializer, SourceSerializer, StationSerializer, ParameterSerializer, FavoriteGroupSerializer, ParametersOfStationStationsSerializer
from django.db.models import Prefetch
from MIDAS_app.models import Source, Station, Parameter, ParametersOfStation, GroupOfFavorite, Favorite, Token
from MIDAS_app.source_status import SOURCES, unavailable_count
from MIDAS_app.visits import log_visit
from rest_framework import exceptions
from rest_framework.throttling import BaseThrottle, UserRateThrottle,AnonRateThrottle
from .data import date_text, search, station_rows
from .limits import parse_date, period_error, selection_error, volume_error


class MidasTokenAuthentication(authentication.BaseAuthentication):
    """En-tête « Authorization: Midas <utilisateur> <jeton> » ; le jeton est conservé haché (SHA-256)."""

    def authenticate(self, request):
        auth = request.headers.get("Authorization")
        user = None
        try:
            if not auth:
                return None
            list_auth = auth.split()
            if len(list_auth) != 3 or list_auth[0] != "Midas":
                return None
            username, raw_token = list_auth[1], list_auth[2]
            try:
                token = Token.objects.select_related('user').get(hash=sha256(raw_token.encode()).hexdigest())
            except Token.DoesNotExist:
                raise exceptions.AuthenticationFailed('No such token')
            if token.user.username != username or (token.expire_at is not None and token.expire_at < datetime.date.today()):
                return None
            user = token.user
            return (user, None)
        finally:
            # pas de request.user ici : on est en train de le calculer
            log_visit(request, user if user is not None else ('jeton refusé' if auth else None))

class LocalThrottle(AnonRateThrottle):
    def allow_request(self, request, view):
        if(request.META['REMOTE_ADDR'] == '127.0.0.1'):
            return True
        return super().allow_request(request, view)

class StatusView(views.APIView):
    """
    Return the status of the website.

    Returns
    -------
    json -> Response
    """
    authentication_classes = [SessionAuthentication,MidasTokenAuthentication]
    throttle_classes = [LocalThrottle,UserRateThrottle]

    def get(self, request):

        data = {}

        data['status'] = "MIDAS Service running"

        result = StatusSerializer(data).data
        return Response(result)


class StatusThirdPartyView(views.APIView):
    """
    Return the status of the websites used by GExplore, more precisely, if the sources of the website are all available, some, or none of them.

    Returns
    -------
    json -> Response
    """
    authentication_classes = [SessionAuthentication,MidasTokenAuthentication]
    throttle_classes = [LocalThrottle,UserRateThrottle]

    def get(self, request):

        data = {}
        count = unavailable_count()
        if(count == 0):
            data['status'] = "Toutes les sources sont opérationnelles"
        elif(count < len(SOURCES)):
            data['status'] = "Certaines sources ne sont pas accessibles"
        else:
            data['status'] = "Aucune des sources n\'est accessible"

        result = StatusSerializer(data).data
        return Response(result)


class SearchView(views.APIView):
    authentication_classes = [SessionAuthentication,MidasTokenAuthentication]
    throttle_classes = [LocalThrottle,UserRateThrottle]

    def post(self, request):

        """Search datas in files

        POST Parameters
        ----------
        sources : array
            list of sources (required)
        stations : array
            list of stations (required)
        parameters : array
            list of parameters (required)
        start_date: date
            Date of to begin retrieving (included)
            If specified alongside end_date, limit is overriden
            If specified alone, override order to ASC
        end_date: date
            Date of to stop retrieving (included)
            If specified alongside start_date, limit is overriden
            If specified alone, override order to DESC
        limit: int
            number of rows (timestamps) per station. (default 20, max 100)
        order: str
            order in which the file is read (default ASC, choice [ASC, DESC])

        Returns
        -------
        json
            source -> station -> timestamp -> parameters
        """
        if('sources' not in request.data or 'stations' not in request.data or 'parameters' not in request.data):
            return Response({"error":"Missing POST body"}, status=400)
        elif(type(request.data['sources']) is not list or type(request.data['stations']) is not list or type(request.data['parameters']) is not list):
            return Response({"error":"stations, sources and parameters needs to be array"}, status=400)
        error = selection_error(request.data['sources'], request.data['stations'], request.data['parameters'])
        if error:
            return Response({"error": error}, status=400)
        # Get required params
        sources = request.data["sources"]
        stations = request.data["stations"]
        parameters = request.data["parameters"]
        # Set default (Might be better to move to settings?)
        limitDefault = 20
        orderDefault = 'ASC'
        # Setting the optional values : limit = number of rows (timestamps) per station
        limitMax = request.data["limit"] if ('limit' in request.data) else limitDefault
        limitMax = limitMax if (type(limitMax) is int) else limitDefault
        limitMax = limitMax if limitMax > 0 else 1
        limitMax = limitMax if limitMax <= 100 else 100
        order = request.data["order"] if ('order' in request.data) else orderDefault
        order = order if (order in ['ASC','DESC']) else orderDefault
        # Date
        try:
            start_date = parse_date(request.data["start_date"]) if ('start_date' in request.data) else None
            end_date = parse_date(request.data["end_date"]) if ('end_date' in request.data) else None
        except (TypeError, ValueError):
            return Response({"error":"Incorrect Date"}, status=400)
        # Deal with limit and order depending on the dates
        if(start_date != None and end_date != None):
            # Don't use the limit if both start and end date exists
            limitMax = None
            error = period_error(start_date, end_date) or volume_error(start_date, end_date, stations, parameters)
            if error:
                return Response({"error": error}, status=400)
        # If only end date is giving, get <limit> from the end
        elif(start_date == None and end_date != None):
            order = 'DESC'
        # If only start date is giving, get <limit> from the beginning
        elif(start_date != None and end_date == None):
            order = 'ASC'

        start_text, end_text = date_text(start_date), date_text(end_date)
        found, error = search(sources, stations, parameters,
                              lambda folder, names: station_rows(folder, names, start_text, end_text, limitMax, order == 'DESC'))
        if error:
            return Response({"error": error}, status=400)
        results = {source: {station: dict(rows) for station, rows in found[source].items()} for source in found}
        return Response(results, status=200)


class FilterView(views.APIView):
    authentication_classes = [SessionAuthentication,MidasTokenAuthentication]
    throttle_classes = [LocalThrottle,UserRateThrottle]


    def post(self, request):

        """Filter data. If stations, filter params, if sources, filter stations

        POST Parameters
        ----------
        sources : array or string
            list of sources or one source (required)
        stations : array or string
            list of stations or one station

        Returns
        -------
        json
            list of stations or parameters for the corresponding parameters in json format
            source -> station -> timestamp -> parameters
        """
        if('stations' in request.data):
            station_slugs = slug_list(request.data['stations'])
            if station_slugs is None:
                return Response({"error":"stations needs to be array or string"}, status=400)
            data = parameters_with_stations(station_slugs)
        elif('sources' in request.data):
            source_slugs = slug_list(request.data['sources'])
            if source_slugs is None:
                return Response({"error":"sources needs to be array or string"}, status=400)
            query = stations_queryset().filter(source__slug__in=source_slugs)
            data = StationSerializer(query,many=True).data
        else:
            return Response({"error":"No POST body found"}, status=400)

        if(len(data)>0):
            return Response(data)
        else:
            return Response({"error":"No content found"}, status=400)


def slug_list(value):
    """Liste de slugs à partir d'un texte ou d'une liste de textes ; None si la valeur est mal formée."""
    if isinstance(value, str):
        return [value]
    if isinstance(value, list) and all(isinstance(v, str) for v in value):
        return value
    return None


def stations_queryset():
    """Stations avec leur source et leurs paramètres, en 3 requêtes au lieu d'une par station."""
    links = ParametersOfStation.objects.select_related('parameter').order_by('id')
    return (Station.objects.select_related('source').order_by('id')
            .prefetch_related(Prefetch('parameters_of_station', queryset=links)))


def parameter_groups(station_slugs):
    """[(paramètre, [liens vers les stations])] pour les stations données, dans l'ordre des id."""
    links = (ParametersOfStation.objects.filter(station__slug__in=station_slugs)
             .select_related('parameter', 'station__source').order_by('parameter_id', 'id'))
    groups = {}
    for link in links:
        groups.setdefault(link.parameter_id, (link.parameter, []))[1].append(link)
    return list(groups.values())


def parameters_with_stations(station_slugs):
    """Paramètres des stations données, chacun avec la liste des stations qui le mesurent."""
    data = []
    for parameter, links in parameter_groups(station_slugs):
        item = ParameterSerializer(parameter).data
        item['stations'] = ParametersOfStationStationsSerializer(links, many=True).data
        data.append(item)
    return data


class SourceList(generics.ListAPIView):
    """List all Sources
    """
    queryset = Source.objects.order_by('id').prefetch_related(Prefetch('station', queryset=Station.objects.order_by('id')))
    serializer_class = SourceSerializer
    authentication_classes = [SessionAuthentication,MidasTokenAuthentication]
    throttle_classes = [LocalThrottle,UserRateThrottle]


class SourceDetail(generics.RetrieveAPIView):
    """Retrieve a specific Source by the slug or the id
    """
    queryset = Source.objects.order_by('id').prefetch_related(Prefetch('station', queryset=Station.objects.order_by('id')))
    serializer_class = SourceSerializer
    authentication_classes = [SessionAuthentication,MidasTokenAuthentication]
    throttle_classes = [LocalThrottle,UserRateThrottle]


class StationList(generics.ListAPIView):
    """List all Stations
    """
    queryset = stations_queryset()
    serializer_class = StationSerializer
    authentication_classes = [SessionAuthentication,MidasTokenAuthentication]
    throttle_classes = [LocalThrottle,UserRateThrottle]


class StationDetail(generics.RetrieveAPIView):
    """Retrieve a specific Station by the slug
    """
    queryset = stations_queryset()
    serializer_class = StationSerializer
    authentication_classes = [SessionAuthentication,MidasTokenAuthentication]
    throttle_classes = [LocalThrottle,UserRateThrottle]


class ParameterList(generics.ListAPIView):
    """List all Parameters
    """
    queryset = Parameter.objects.all()
    serializer_class = ParameterSerializer
    authentication_classes = [SessionAuthentication,MidasTokenAuthentication]
    throttle_classes = [LocalThrottle,UserRateThrottle]


class ParameterDetail(generics.RetrieveAPIView):
    """Retrieve a specific Parameter by the slug  or the id
    """
    queryset = Parameter.objects.all()
    serializer_class = ParameterSerializer
    authentication_classes = [SessionAuthentication,MidasTokenAuthentication]
    throttle_classes = [LocalThrottle,UserRateThrottle]


def favorite_groups(user):
    """Groupes de favoris d'un utilisateur, avec favoris, stations et paramètres préchargés."""
    links = ParametersOfStation.objects.select_related('station', 'parameter')
    favorites = Favorite.objects.prefetch_related(Prefetch('parameters_of_station', queryset=links))
    return (GroupOfFavorite.objects.filter(user=user).select_related('user')
            .prefetch_related(Prefetch('favorite', queryset=favorites)))


class FavoriteGroupList(generics.ListAPIView):
    """List the favorite groups of the authenticated user
    """
    serializer_class = FavoriteGroupSerializer
    authentication_classes = [SessionAuthentication,MidasTokenAuthentication]
    throttle_classes = [LocalThrottle,UserRateThrottle]
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return favorite_groups(self.request.user)

class FavoriteGroupDetail(generics.RetrieveAPIView):
    """Retrieve one favorite group of the authenticated user by the slug or the id
    """
    serializer_class = FavoriteGroupSerializer
    authentication_classes = [SessionAuthentication,MidasTokenAuthentication]
    throttle_classes = [LocalThrottle,UserRateThrottle]
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return favorite_groups(self.request.user)
