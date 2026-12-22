# MIDAS

Le projet MIDAS porte sur le climat urbain à Genève. Celui-ci a été réalisé en collaboration entre la Haute école de gestion de Genève ([HEG-GE](https://www.hesge.ch/heg)) et la Haute école du paysage, d'ingénierie et d'architecture ([HEPIA](https://www.hesge.ch/hepia/)). Il a notamment donné lieu à deux Hackathons SmartCity Xperience, et plusieurs Data Stories. Plus d'informations sur le projet au lien suivant : [https://campus.hesge.ch/id_bilingue/projekte/MIDAS/index.html](https://campus.hesge.ch/id_bilingue/projekte/MIDAS/index.html).

Dans le cadre de ce projet, il est apparu le besoin de centraliser divers types de données climatiques et de pouvoir les visualiser rapidement et facilement à l'aide d'un dashboard dédié afin de mieux comprendre et anticiper les phénomènes liés au climat urbain. 

Celui-ci est accessible à l'url suivante : [https://www.gexplore.ch/](https://www.gexplore.ch/).

## Architecture

Architecture de l'application web :

![](midas_diagramme.png)

## Choix des technologies

Pour réaliser le dashboard, nous avons décidé d'utiliser le framework Django (Django 5.2 LTS sur Python 3.13). Celui-ci nous offre une grande flexibilité pour la récolte de données et leur traitement à l'aide du langage Python, ainsi que la possibilité de créer simplement et efficacement une API REST dédiée grâce aux modules déjà existants.

Concernant la base de données, nous avons opté pour SQLite pour sa rapidité, stabilité et facilité d'utilisation.

## Données

Les données disponibles sur [https://www.gexplore.ch/](https://www.gexplore.ch/) sont extraites de la station de mesures de l'HEPIA ([Climacity](https://www.climacity.org/)), des stations de mesure du Service de l'air, du bruit et des rayonnements non ionisants ([SABRA](https://www.ge.ch/organisation/ocev-service-air-du-bruit-rayonnements-non-ionisants)) de Genève, ainsi que des mesures de l'Office cantonal de l'eau ([OCEau](https://www.ge.ch/organisation/office-cantonal-eau-oceau)).

### Récolte automatique

Le service `collector` (même image que l'application, commande `supercronic -passthrough-logs /app/docker/crontab`) lance les collecteurs selon [`docker/crontab`](docker/crontab) ; leur sortie apparaît dans les logs du conteneur. [`collect.py`](collect.py) reprend chaque source là où ses fichiers s'arrêtent, par tranches de 31 jours, jusqu'à la veille : une récolte manquée ou en échec est rattrapée au passage suivant.

| Source | Collecteur | Fréquence (UTC) | Remarques |
|---|---|---|---|
| Climacity (station Prairie, HEPIA) | `Climacity/climacity.py` | toutes les 6 h | Depuis 2025, climacity.org est un Grafana : le collecteur lit son tableau de bord public, qui ne donne que les **48 dernières heures** (pas de rattrapage possible). Visibilité, PM2.5 et PM10 n'y figurent plus ; hc, az et tsv sont calculés. |
| SABRA | `SABRA/sabra.py` | 04:30 | Scraping de ropag-data.ch avec Firefox headless. |
| VHG | `VHG/vhg.py` | 05:00 | API vhg.ch, identifiants `env_username_VHG` et `env_encrypted_password_VHG`. |

Ensuite `insert_ssp_db` (05:30) ajoute en base les stations et paramètres apparus, et `zip-folder.sh` (03:00) refait les archives téléchargeables. Lancement à la main : `python3 collect.py sabra --dry-run` affiche les commandes, sans `--dry-run` il récolte.

## Backend

Le backend gère la récolte de données auprès de différentes sources, soit au travers de scraping, ou de requêtes sur leur API. Les données sont traitées, normalisées, puis stockées. 

Le principal enjeu auquel nous avons fait face lors de la normalisation des données a été de convenir d'une échelle de temps identique pour toutes les données indépandemment de leur fréquence de mesure. Afin de conserver une certaine granularité sans détériorer artificiellement des mesures journalières, nous avons opté pour un interval horaire. Les mesures ont donc été ajustées soit en réalisant une moyenne, soit en duplicant la valeur sur cette unité.

Les emplacements des stations de mesure sont également enregistrés dans notre base de données. Un système d'utilisateur a également été implémenté afin de permettre la création de Tokens pour l'utilisation de l'API REST mise à disposition.

## Frontend

La partie frontend est quant à elle écrite en JavaScript à l'aide de la librairie [ECharts](https://echarts.apache.org/en/index.html) pour la visualisation des données. Le dashboard peut être utilisé de deux façons :

La première utilise une carte d'OpenStreetMap, centre la vue de celle-ci sur Genève et dessine des marqueurs sur les emplacements dont nous possédons des données. La sélection s'effectue directement sur les stations et il est possible de choisir le type de mesures à afficher. Elle a spécifiquement été développée pour l'accessibilité et l'expérience utilisateur.

La seconde est une vue simplifiée où la sélection des données à afficher s'effectue en choisisant d'abord la source des données, puis la station qui nous intéresse, et finalement les paramètres. Il devient alors possible de croiser plusieurs paramètres différents ou à des échelles de temps différentes. Cette version est destinée à un public qui sait ce qu'il recherche ou souhaite effectuer des requêtes plus complexes.

## API

Afin de permettre non seulement la visualisation des données, mais également leur exploitation. Nous avons mis en place une API REST accessible pour les personnes possèdant un compte. Ils peuvent ainsi créer des tokens pour des accès sécurisés et un usage contrôlé afin d'effectuer des requêtes adaptées à leurs besoins en matière de recherche climatique.

L'objectif est de faciliter l'accès des données climatiques du canton de Genève aux institutions et aux chercheurs. 

## Intégration et déploiement continu

Afin de faciliter l'intégration et le déploiement de l'application web, nous avons conteneurisé cette dernière avec Docker grâce aux GitHub Actions : à chaque push sur `master`, l'image est construite sur un runner GitHub et publiée sur `ghcr.io/heg-midas/midas:master` et `ghcr.io/heg-midas/midas:sha-<commit>` (un lancement manuel depuis l'onglet Actions publie l'image d'une autre branche sous le nom de cette branche).

Le déploiement se fait ensuite sur le serveur de production, qui héberge son propre `docker-compose.yml` (base SQLite montée depuis l'hôte, nginx pour `/static/`, Traefik devant) :

```sh
docker pull ghcr.io/heg-midas/midas:master
docker stack deploy --with-registry-auth --resolve-image always -c /home/docker/midas/docker-compose.yml midas
```

## Développement local (devcontainer)

Le dossier `.devcontainer/` fournit un environnement complet : Python 3.13, dépendances de `requirements.txt` dans un venv persistant (`/opt/venv`), Firefox ESR et geckodriver pour le scraper SABRA.

```sh
devcontainer up --workspace-folder .
```

Au démarrage, le conteneur installe les dépendances, génère et applique les migrations, crée le compte `admin` / `pw` (variables `admin_username`, `admin_password`, `admin_email` de `.devcontainer/docker-compose.yml`), insère les sources de `sources.csv` puis lance `runserver`. Le site répond sur le port 8282 de l'hôte (8000 dans le conteneur).

Depuis un terminal du conteneur (`devcontainer exec --workspace-folder . bash`) :

- `python MIDAS/manage.py <commande>` : commandes Django (`insert_ssp_db`, `update_db_params_infos`, `test`, ...)
- `python Climacity/climacity.py` : récolte Climacity (48 dernières heures)
- `python SABRA/sabra.py -s 2024-01-01 -e 2024-01-02` : récolte SABRA (Firefox headless)
- `python collect.py sabra|vhg|climacity` : récolte avec rattrapage, comme en production
- `pip install <paquet>` puis ajout de la version dans `requirements.txt`

Les variables d'environnement `DJANGO_SECRET_KEY`, `DJANGO_DEBUG` (`1`/`0`) et `DJANGO_CSRF_TRUSTED_ORIGINS` (origines séparées par des virgules) surchargent `MIDAS/MIDAS/settings/base.py`.

L'image de production (`Dockerfile`, `docker-compose.prod.yml`) repose sur `python:3.13-slim-bookworm` avec Firefox ESR, geckodriver, supercronic, Node.js et Google Closure Compiler (minification JS de django-compressor) installés au build. `MIDAS/MIDAS/settings/prod.py` désactive `DEBUG` et WhiteNoise sert les fichiers statiques collectés par `collectstatic`.

## Code Open Source

Le Dashboard est open source sous la licence GPL version 3. Il se veut transparent et réutilisable par d'autres organismes souhaitant développer une solution similaire. De plus, le projet est ouvert aux contributions, et nous encourageons les développeurs à participer à l'amélioration et l'évolution de cet outil.
