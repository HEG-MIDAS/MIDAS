#!/bin/sh

echo "Starting"
echo "Making migrations"
python MIDAS/manage.py makemigrations MIDAS_app --noinput
echo "Migrating"
python MIDAS/manage.py migrate --noinput
echo "Collect Static Files"
python MIDAS/manage.py collectstatic --noinput
echo "Creating super user"
DJANGO_SUPERUSER_USERNAME=$admin_username DJANGO_SUPERUSER_PASSWORD=$admin_password DJANGO_SUPERUSER_EMAIL=$admin_email python MIDAS/manage.py createsuperuser --noinput || echo "Super user already exists"
echo "Running compression module (Closure Compiler)"
python MIDAS/manage.py compress --force
echo "Running server (gunicorn)"
# Serveur de production : plusieurs processus, délai maximal par requête. Le journal des requêtes
# n'écrit pas l'adresse du client (données personnelles ; c'est de toute façon celle du proxy Swarm).
exec gunicorn MIDAS.wsgi:application --chdir MIDAS --bind 0.0.0.0:8000 \
    --workers "${GUNICORN_WORKERS:-3}" --threads "${GUNICORN_THREADS:-2}" --timeout 120 \
    --no-control-socket --access-logfile - --access-logformat '%(t)s "%(r)s" %(s)s %(b)s %(L)ss'
