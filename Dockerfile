# Image de production MIDAS / GExplore : application Django + collecteurs (Climacity, SABRA, VHG,
# MeteoSuisse, Agrometeo, OFEV, Alplakes)
# Le meme image sert deux services : l'application web (CMD par defaut) et la recolte planifiee
# (« collector » : supercronic /app/docker/crontab, voir docker-compose.prod.yml).

# Étape « css » : feuille de style du site (Tailwind CSS 4 + DaisyUI 5) construite depuis frontend/,
# d'après les classes des gabarits, des balises de gabarit et du JS du tableau de bord
FROM node:22-bookworm-slim AS css
WORKDIR /src/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
COPY MIDAS/MIDAS_app/templates /src/MIDAS/MIDAS_app/templates
COPY MIDAS/MIDAS_api/templates /src/MIDAS/MIDAS_api/templates
COPY MIDAS/MIDAS_app/templatetags /src/MIDAS/MIDAS_app/templatetags
COPY MIDAS/MIDAS_app/forms.py /src/MIDAS/MIDAS_app/forms.py
COPY MIDAS/MIDAS_app/static/js /src/MIDAS/MIDAS_app/static/js
RUN npm run build

FROM python:3.13-slim-bookworm

ARG GECKODRIVER_VERSION=0.37.1
ARG SUPERCRONIC_VERSION=v0.2.52
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# Firefox ESR + geckodriver : scraper SABRA (Selenium) ; zip : archives (zip-folder.sh)
RUN apt-get update && export DEBIAN_FRONTEND=noninteractive \
    && apt-get -y install --no-install-recommends firefox-esr zip curl ca-certificates \
    && apt-get clean && rm -rf /var/lib/apt/lists/*
RUN case "$(dpkg --print-architecture)" in \
         amd64) GD_ARCH=linux64 ;; \
         arm64) GD_ARCH=linux-aarch64 ;; \
         *) echo "Architecture non geree pour geckodriver" && exit 1 ;; \
       esac \
    && curl -fsSL "https://github.com/mozilla/geckodriver/releases/download/v${GECKODRIVER_VERSION}/geckodriver-v${GECKODRIVER_VERSION}-${GD_ARCH}.tar.gz" \
       | tar -xz -C /usr/local/bin \
    && chmod +x /usr/local/bin/geckodriver

# supercronic : cron pour conteneur (sortie des taches dans les logs Docker, pas de demon systeme)
RUN case "$(dpkg --print-architecture)" in \
         amd64) SC_ARCH=amd64; SC_SHA256=e618162b8c48b42027460defcfebf68349011c99c65e263a9965623a035be48f ;; \
         arm64) SC_ARCH=arm64; SC_SHA256=24b5a952bd025cb4d49f900b9c68e3d7c525e155296b08457cb9bc6514be2a1d ;; \
         *) echo "Architecture non geree pour supercronic" && exit 1 ;; \
       esac \
    && curl -fsSL -o /usr/local/bin/supercronic \
       "https://github.com/aptible/supercronic/releases/download/${SUPERCRONIC_VERSION}/supercronic-linux-${SC_ARCH}" \
    && echo "${SC_SHA256}  /usr/local/bin/supercronic" | sha256sum -c - \
    && chmod +x /usr/local/bin/supercronic

# Node.js + Google Closure Compiler (filtre JS de django-compressor), installes au build : plus de nvm/npm au demarrage
COPY --from=node:22-bookworm-slim /usr/local/bin/node /usr/local/bin/node
COPY --from=node:22-bookworm-slim /usr/local/lib/node_modules /usr/local/lib/node_modules
RUN ln -s ../lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
    && npm install -g google-closure-compiler \
    && npm cache clean --force

WORKDIR /app

# Dependances Python (couche separee : pas reinstallees a chaque changement de code)
COPY requirements.txt /app/requirements.txt
COPY packaging_merge_csv_by_date /app/packaging_merge_csv_by_date
RUN pip install -r requirements.txt \
    && rm -rf requirements.txt packaging_merge_csv_by_date

## Docker Env
COPY docker /app/docker
COPY MIDAS_docker_launcher.sh /app/MIDAS_docker_launcher.sh
## Scrapers
COPY Climacity /app/Climacity
COPY SABRA /app/SABRA
COPY VHG /app/VHG
COPY MeteoSuisse /app/MeteoSuisse
COPY Agrometeo /app/Agrometeo
COPY OFEV /app/OFEV
COPY Alplakes /app/Alplakes
COPY logs /app/logs
## Django App
COPY MIDAS /app/MIDAS
COPY --from=css /src/MIDAS/MIDAS_app/static/css/gexplore.css /app/MIDAS/MIDAS_app/static/css/gexplore.css
COPY static /app/static
COPY media /app/media
## DB Update Default value
COPY sources.csv stations_coordinates.csv parameters.csv /app/
## Taches planifiees (docker/crontab) : collect.py (recolte avec rattrapage) ; zip-folder.sh : archives
COPY collect.py collect_common.py zip-folder.sh /app/

# Env variables
ARG DJANGO_SETTINGS_MODULE=MIDAS.settings.prod
ENV DJANGO_SETTINGS_MODULE=${DJANGO_SETTINGS_MODULE}

# Expose the port for Django
EXPOSE 8000

CMD ["./MIDAS_docker_launcher.sh"]
