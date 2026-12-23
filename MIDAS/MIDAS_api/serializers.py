from rest_framework import serializers
from MIDAS_app.models import Source, Station, Parameter, ParametersOfStation, GroupOfFavorite, Favorite

class StatusSerializer(serializers.Serializer):
    """
    It's the status serializer
    """
    status = serializers.CharField(max_length=200)

class StationForSourceSerializer(serializers.ModelSerializer):
    class Meta:
        model = Station
        fields = ['id','name','slug']
        lookup_field = 'slug'
class SourceSerializer(serializers.ModelSerializer):
    # Retrieve Stations by Name (or any value added in slug_field)
    # To retrieve by id, use PrimaryKeyRelatedField
    station = StationForSourceSerializer(many=True)

    class Meta:
        model = Source
        fields = ['id','name','slug','url','infos','station']

# Stations
class ParametersForStationSerializer(serializers.ModelSerializer):
    name = serializers.ReadOnlyField(source='parameter.name')
    slug = serializers.ReadOnlyField(source='parameter.slug')
    infos = serializers.ReadOnlyField(source='parameter.infos')
    class Meta:
        model = ParametersOfStation
        fields = ['name','slug','infos']


class Source4Serializer(serializers.ModelSerializer):
    class Meta:
        model = Source
        fields = ['name', 'slug']


class StationSerializer(serializers.ModelSerializer):
    source = Source4Serializer()
    parameters_list = ParametersForStationSerializer(many=True,source="parameters_of_station")
    class Meta:
        model = Station
        fields = ['id','name','slug','source','infos','latitude','longitude','height', 'coordinates_exact','parameters_list']

# Liste de stations du tableau de bord (sans les paramètres)
class StationDashboardSerializer(serializers.ModelSerializer):
    source = Source4Serializer()
    class Meta:
        model = Station
        fields = ['source', 'name', 'slug', 'latitude', 'longitude', 'coordinates_exact']

# Favorites
class ParametersOfStationFavoriteSerializer(serializers.ModelSerializer):
    parameter = serializers.ReadOnlyField(source='parameter.name')
    station = serializers.ReadOnlyField(source='station.name')
    class Meta:
        model = ParametersOfStation
        fields = ['station','parameter']

class FavoriteSerializer(serializers.ModelSerializer):
    parameters_of_station = ParametersOfStationFavoriteSerializer(many=True)
    class Meta:
        model = Favorite
        fields = ['id','parameters_of_station']

class FavoriteGroupSerializer(serializers.ModelSerializer):
    favorites_list = FavoriteSerializer(many=True,source="favorite")
    user = serializers.ReadOnlyField(source='user.username')
    class Meta:
        model = GroupOfFavorite
        fields = ['name','slug','user','favorites_list']

# Views Serializer
class ParametersOfStationSerializer(serializers.ModelSerializer):
    parameter = serializers.ReadOnlyField(source='parameter.id')
    class Meta:
        model = ParametersOfStation
        fields = ['parameter']

# Views Serializer
class ParametersOfStationStationsSourceSerializer(serializers.ModelSerializer):
    class Meta:
        model = Source
        fields = ['id','name','slug','url','infos']

class ParametersOfStationStationsSerializer(serializers.ModelSerializer):
    name = serializers.ReadOnlyField(source='station.name')
    slug = serializers.ReadOnlyField(source='station.slug')
    infos = serializers.ReadOnlyField(source='station.infos')
    source = ParametersOfStationStationsSourceSerializer(source='station.source')
    latitude = serializers.ReadOnlyField(source='station.latitude')
    longitude = serializers.ReadOnlyField(source='station.longitude')
    height = serializers.ReadOnlyField(source='station.height')
    coordinates_exact = serializers.ReadOnlyField(source='station.coordinates_exact')
    class Meta:
        model = ParametersOfStation
        fields = ['name','slug','infos','source','latitude','longitude','height', 'coordinates_exact']

class ParameterSerializer(serializers.ModelSerializer):
    class Meta:
        model = Parameter
        fields = ['id','name','slug','infos']
