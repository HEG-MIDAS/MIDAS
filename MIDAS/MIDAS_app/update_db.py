from .models import Source, Station, Parameter, ParametersOfStation
from django.conf import settings
import csv
import os
import re


header_dictionary = {
    'PM25': 'PM2.5',
    'CS125_Vis': 'Dvis_Avg',
    'Baro': 'Pa_Avg',
}


def insert_sources():
    """Crée les sources de sources.csv ; met à jour l'url et la description de celles qui existent."""
    print("Inserting sources")
    sources_csv_path = os.path.join(settings.BASE_DIR, '../sources.csv')
    if os.path.isfile(sources_csv_path):
        with open(sources_csv_path, encoding='utf-8', newline='') as sources_csv:
            for row in csv.DictReader(sources_csv):
                name = (row.get('name') or '').strip()
                if not name:
                    continue
                url, infos = (row.get('url') or '').strip(), (row.get('infos') or '').strip()
                source = Source.objects.filter(name=name).first()
                if source is None:
                    Source(name=name, url=url, infos=infos).save()
                elif (source.url, source.infos) != (url, infos):
                    source.url, source.infos = url, infos
                    source.save()


def insert_stations():
    print("Inserting stations")
    station_transformed_path = os.path.join(settings.MEDIA_ROOT, 'transformed/')
    sources_dir = [source.name for source in Source.objects.all()]
    for dir in sources_dir:
        working_path = os.path.join(station_transformed_path, dir)
        if os.path.isdir(working_path):
            for station in os.listdir(working_path):
                if os.path.isdir(os.path.join(working_path, station)):
                    station = station.replace(':', ' ')
                    station = station.replace("’", "'")
                    print(station)
                    if len(Station.objects.filter(name=station)) == 0:
                        try:
                            s = Station(name=station, source=Source.objects.get(name=dir))
                            s.save()
                        except:
                            pass


PHENOLOGY_PREFIX = 'Phéno '
PHENOLOGY_INFOS = "Date de l'observation, en jour de l'année (1 = 1er janvier)"


def parameter_descriptions():
    """{nom: description} de parameters.csv (paramètres des collecteurs sans en-tête descriptif)."""
    path = os.path.join(settings.BASE_DIR, '../parameters.csv')
    if not os.path.isfile(path):
        return {}
    with open(path, encoding='utf-8', newline='') as f:
        return {row['name'].strip(): row['infos'].strip() for row in csv.DictReader(f) if row.get('name')}


def describe_parameters():
    """Remplit la description des paramètres qui n'en ont pas encore (sans écraser celles des sources)."""
    descriptions = parameter_descriptions()
    for parameter in Parameter.objects.filter(infos=''):
        infos = descriptions.get(parameter.name)
        if infos is None and parameter.name.startswith(PHENOLOGY_PREFIX):
            infos = '{} : {}'.format(parameter.name[len(PHENOLOGY_PREFIX):], PHENOLOGY_INFOS)
        if infos:
            parameter.infos = infos
            parameter.save()


def insert_parameters():
    print("Inserting parameters")
    station_transformed_path = os.path.join(settings.MEDIA_ROOT, 'transformed/')
    sources_dir = [source.name for source in Source.objects.all()]
    for dir in sources_dir:
        working_path = os.path.join(station_transformed_path, dir)
        if os.path.isdir(working_path):
            for station in os.listdir(working_path):
                station_path = os.path.join(working_path, station)
                if os.path.isdir(station_path):
                    for file in os.listdir(station_path):
                        if file.split('.')[-1] == 'csv':
                            stationfile = file.split('.')[0].split('_')[1].replace(':', ' ')
                            header = ''
                            with open(os.path.join(station_path, file)) as f:
                                header = f.readline()
                            for parameter in header.split(','):
                                param = parameter.replace('*', '').replace('\n', '').replace("’", "'")
                                if param not in ['gmt', 'localtime', 'Date [GMT+1]']:
                                    if len(Parameter.objects.filter(name=param)) == 0:
                                        p = Parameter(name=param)
                                        p.save()
                                    if len(ParametersOfStation.objects.filter(name="{}-{}".format(stationfile, param))) == 0:
                                        if len(Station.objects.filter(name=stationfile)) > 0 :
                                            p = ParametersOfStation(station=Station.objects.get(name=stationfile), parameter=Parameter.objects.get(name=param))
                                            p.save()


def update_infos_parameters():
    print("Updating parameters")
    station_original_path = os.path.join(settings.MEDIA_ROOT, 'original/')
    # Get all the sources in the DB (Directories should be called the same)
    sources_dir = [source.name for source in Source.objects.all()]
    # Get all the paramaters and do a list to work with
    parameters = [parameter.name for parameter in Parameter.objects.all()]
    try:
        # Check that we have at least one parameter
        if len(parameters) > 0:
            for dir in sources_dir:
                working_path = os.path.join(station_original_path, dir)
                if os.path.isdir(working_path):
                    for station in os.listdir(working_path):
                        station_path = os.path.join(working_path, station)
                        print(station_path)
                        if os.path.isdir(station_path):
                            if dir == 'Climacity':
                                station_path = os.path.join(station_path, )
                                for file in os.listdir(station_path):
                                    if file.split('.')[-1] == 'csv':
                                        with open(os.path.join(station_path, file)) as f:
                                            for line in f:
                                                line_array = re.split(r'\s{3,}', line.rstrip())
                                                if re.match("^-+-$", line.rstrip()):
                                                    break
                                                if line_array[0] in parameters:
                                                    Parameter.objects.filter(name=line_array[0]).update(infos=line_array[1])
                                                    parameters.remove(line_array[0])
                                                if line_array[0] in header_dictionary.keys():
                                                    Parameter.objects.filter(name=header_dictionary[line_array[0]]).update(infos=line_array[1])
                                                    parameters.remove(header_dictionary[line_array[0]])
                                    if len(parameters) <= 0:
                                        break
                            if dir == 'SABRA':
                                for file in os.listdir(station_path):
                                    if file.split('.')[-1] == 'csv' and file.split('_')[-1].split('.')[0] in parameters:
                                        with open(os.path.join(station_path, file)) as f:
                                            for line in f:
                                                if ' Polluant:  ' in line:
                                                    polluant = line.rstrip().split(' Polluant:  ')[1]
                                                    Parameter.objects.filter(name=polluant.split('(')[1][:-1]).update(infos=polluant.split('(')[0].replace('  ', ' '))
                                                    parameters.remove(polluant.split('(')[1][:-1])
                                                elif line == '\n':
                                                    break
                                    if len(parameters) <= 0:
                                        break
                if len(parameters) <= 0:
                    break
    except:
        print("An error occured")


# regex detecting 3 or more spaces : \s{3,}


def insert_missing_coordinates():
    """Coordonnées de stations_coordinates.csv pour les stations qui n'en ont pas encore."""
    path = os.path.join(settings.BASE_DIR, '../stations_coordinates.csv')
    if not os.path.isfile(path):
        return
    missing = {station.name: station for station in Station.objects.filter(latitude__isnull=True)}
    if not missing:
        return
    with open(path, encoding='utf-8', newline='') as f:
        rows = csv.reader(f)
        next(rows, None)
        for row in rows:
            if len(row) < 4 or row[0] not in missing:
                continue
            station = missing.pop(row[0])
            station.latitude, station.longitude = row[1].strip(), row[2].strip()
            station.coordinates_exact = row[3].strip() == 'True'
            station.save()
            print("Coordinates added for station : '{}'".format(station.name))


def insert_lat_long_from_csv():
    print("Inserting latitude and longitude from csv file")
    sources_csv_path = os.path.join(settings.BASE_DIR, '../stations_coordinates.csv')

    with open(sources_csv_path) as f:
        next(f)
        for line in f:
            formatted_line = line.replace('\n', '').split(',')
            if formatted_line != ['']:
                station = None
                try:
                    station = Station.objects.get(name=formatted_line[0])
                except:
                    print("Station : '"+formatted_line[0]+"' not found in database...")
                else:
                    try:
                        station.latitude = formatted_line[1]
                        station.longitude = formatted_line[2]
                        station.coordinates_exact = formatted_line[3]

                        station.save()
                    except:
                        print("Error when editing station : '"+formatted_line[0]+"' ...")
