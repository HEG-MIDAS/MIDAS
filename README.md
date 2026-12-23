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

Les données disponibles sur [https://www.gexplore.ch/](https://www.gexplore.ch/) proviennent de sources publiques sur le canton de Genève : la station de mesures de l'HEPIA ([Climacity](https://www.climacity.org/)), les stations du Service de l'air, du bruit et des rayonnements non ionisants ([SABRA](https://www.ge.ch/organisation/ocev-service-air-du-bruit-rayonnements-non-ionisants)), la Veille hydrologique de l'Office cantonal de l'eau ([VHG](https://vhg.ch/), OCEau), l'open data de [MétéoSuisse](https://opendatadocs.meteoswiss.ch/), les stations [Agrometeo](https://www.agrometeo.ch/) d'Agroscope, les stations hydrologiques fédérales de l'[OFEV](https://www.hydrodaten.admin.ch/) et le modèle du Léman d'[Alplakes](https://www.alplakes.eawag.ch/) (Eawag). Les mentions de source et licences à respecter sont listées sur la page « À propos » (section Crédits).

### Format commun

Chaque collecteur écrit `media/transformed/<Source>/<Station>/<année>_<Station>.csv` :

- première colonne = heure **UTC** (`gmt`, ou `localtime` pour VHG, qui est aussi de l'UTC : le conteneur de production tourne en UTC) ; une ligne par heure, la ligne `H:00` couvre l'intervalle `[H, H+1[` ;
- mêmes noms de paramètres d'une source à l'autre (`Tamb_Avg`, `HRamb_Avg`, `Prec_Tot`, `Vv_Avg`, `Vv_Max`, `Dv_Avg`, `Pa_Avg`, `Gh_Avg`, `DEB`, `Teau_Avg`, ...) ; les descriptions des nouveaux paramètres sont dans [`parameters.csv`](parameters.csv) ;
- les valeurs journalières sont placées sur une seule ligne : à 06:00 pour les cumuls 6 h-6 h UTC de MétéoSuisse (`*_Jour`), à 00:00 pour la série homogène ; la phénologie (jour de l'année de l'observation) au 1er janvier ;
- une valeur absente est une case vide ; une nouvelle colonne est ajoutée à la fin de l'en-tête sans toucher aux anciennes lignes ([`collect_common.py`](collect_common.py) fusionne colonne par colonne et écrit les fichiers de façon atomique).

Les noms de stations ne contiennent ni `_` ni `.` (ils sont relus dans le nom des fichiers) et sont uniques toutes sources confondues. Leurs coordonnées sont dans [`stations_coordinates.csv`](stations_coordinates.csv) : `insert_ssp_db` les reporte sur les stations qui n'en ont pas encore.

### Récolte automatique

Le service `collector` (même image que l'application, commande `supercronic -passthrough-logs /app/docker/crontab`) lance les collecteurs selon [`docker/crontab`](docker/crontab) ; leur sortie apparaît dans les logs du conteneur. [`collect.py`](collect.py) lance chaque source : celles « avec rattrapage » reprennent là où leurs fichiers s'arrêtent, par tranches de 31 jours, jusqu'à la veille ; les autres relisent une fenêtre récente. Une récolte manquée ou en échec est donc rattrapée au passage suivant. Un verrou (`media/.collect_<source>.lock`) empêche deux exécutions simultanées du même collecteur.

| Source (`collect.py`) | Collecteur | Fréquence (UTC) | Remarques |
|---|---|---|---|
| Climacity (`climacity`) | `Climacity/climacity.py` | toutes les 6 h | Depuis 2025, climacity.org est un Grafana : le collecteur lit son tableau de bord public, qui ne donne que les **48 dernières heures** (pas de rattrapage possible). Visibilité, PM2.5 et PM10 n'y figurent plus ; hc, az et tsv sont calculés. |
| SABRA (`sabra`) | `SABRA/sabra.py` | 04:30, rattrapage | Scraping de ropag-data.ch avec Firefox headless. |
| MétéoSuisse (`meteosuisse`) | `MeteoSuisse/meteosuisse.py` | toutes les 6 h | Open data (CC BY 4.0) : Genève-Cointrin (horaire), précipitations et neige journalières de Genève-Aïre et Jussy, pollen de Genève, série homogène de Genève, phénologie de Cartigny et Versoix. Les heures MétéoSuisse marquent la **fin** de l'intervalle : décalées d'une heure. `--historique` relit toute l'histoire (Cointrin depuis 1981, Jussy depuis 1900, série homogène depuis 1864). |
| Agrometeo (`agrometeo`) | `Agrometeo/agrometeo.py` | 04:15, rattrapage | 11 stations genevoises d'Agroscope. Valeurs 10 min en heure locale (avec heure d'été) converties en UTC puis agrégées à l'heure (6 valeurs pour les cumuls, au moins 5 sinon) ; les prévisions Meteoblue renvoyées après la dernière mesure sont écartées. Historique depuis 2003 environ : `agrometeo.py -s 2003-01-01 -e <hier>`. Usage commercial soumis à autorisation. |
| OFEV (`ofev`, `ofev-graphiques`) | `OFEV/ofev.py` | toutes les 10 min, et 03:45 | Débit, niveau et température de l'eau de 5 stations (Léman à Sécheron, Arve, Rhône à la Halle de l'Île et à Chancy, Allondon). LINDAS ne donne que la dernière mesure : les mesures brutes sont gardées dans `media/original/OFEV` et moyennées par heure. `--graphiques 7` (chaque nuit) ou `40` relit les graphiques d'hydrodaten.admin.ch pour combler les trous ; l'OFEV ne publie pas plus de 40 jours (historique sur commande auprès de l'OFEV). Données provisoires. |
| Alplakes (`alplakes`) | `Alplakes/alplakes.py` | 07:00 | Température de l'eau du Léman **calculée par un modèle** (Delft3D, Eawag, CC BY 4.0), pas de 3 h, rade de Genève (1 m) et Petit-Lac (1, 10, 30 m). 7 derniers jours par défaut, `-s 2019-01-01` pour l'historique (lent : tranches de 14 jours). Les prévisions ne sont pas enregistrées. |
| VHG (`vhg`, `vhg-valide`) | `VHG/vhg_public.py` | 01/07/13/19 h, et dimanche 02:00 | Portail public vhg.ch de l'OCEau. Sans option : 7 derniers jours (valeurs brutes, non validées, relues dans les graphiques du portail ; une station dont la dernière valeur ne correspond pas à celle affichée par le portail est ignorée). `--valide [-s -e]` : export des valeurs horaires validées (débit, température, pluie ; l'année précédente par défaut), qui remplacent les valeurs brutes. La validation a du retard (12.2026 : validé jusqu'à fin 2025, température 2025 pas encore validée) ; le niveau (`HLM`) n'existe qu'en temps réel. |
| VHG, ancienne API (`vhg-api`) | `VHG/vhg.py` | — | API authentifiée de vhg.ch (identifiants `env_username_VHG` et `env_encrypted_password_VHG`) ; le compte de la HES n'a plus accès (12.2026). Gardée au cas où un accès serait rétabli. |

Ensuite `insert_ssp_db` (05:30) ajoute en base les sources, stations et paramètres apparus (descriptions et coordonnées comprises), et `zip-folder.sh` (03:00) refait les archives téléchargeables. Lancement à la main : `python3 collect.py <source> --dry-run` affiche la commande, sans `--dry-run` il récolte.

## Backend

Le backend gère la récolte de données auprès de différentes sources, soit au travers de scraping, ou de requêtes sur leur API. Les données sont traitées, normalisées, puis stockées. 

Le principal enjeu auquel nous avons fait face lors de la normalisation des données a été de convenir d'une échelle de temps identique pour toutes les données indépandemment de leur fréquence de mesure. Afin de conserver une certaine granularité sans détériorer artificiellement des mesures journalières, nous avons opté pour un interval horaire. Les mesures ont donc été ajustées soit en réalisant une moyenne, soit en duplicant la valeur sur cette unité.

Les emplacements des stations de mesure sont également enregistrés dans notre base de données. Un système d'utilisateur a également été implémenté afin de permettre la création de Tokens pour l'utilisation de l'API REST mise à disposition.

## Frontend

La partie frontend est quant à elle écrite en JavaScript à l'aide de la librairie [ECharts](https://echarts.apache.org/en/index.html) pour la visualisation des données. Le dashboard peut être utilisé de deux façons :

La première utilise une carte d'OpenStreetMap, centre la vue de celle-ci sur Genève et dessine des marqueurs sur les emplacements dont nous possédons des données. La sélection s'effectue directement sur les stations et il est possible de choisir le type de mesures à afficher. Elle a spécifiquement été développée pour l'accessibilité et l'expérience utilisateur.

La seconde est une vue simplifiée où la sélection des données à afficher s'effectue en choisisant d'abord la source des données, puis la station qui nous intéresse, et finalement les paramètres. Il devient alors possible de croiser plusieurs paramètres différents ou à des échelles de temps différentes. Cette version est destinée à un public qui sait ce qu'il recherche ou souhaite effectuer des requêtes plus complexes.

Le style du site est écrit avec [Tailwind CSS 4](https://tailwindcss.com/) et [DaisyUI 5](https://daisyui.com/) (thèmes `clair` et `sombre`, choisis par le bouton de la barre de navigation ou d'après le système). Les sources sont dans `frontend/` : `frontend/gexplore.css` décrit les deux thèmes et les composants du site (classes `gx-*`), et Tailwind en tire `MIDAS/MIDAS_app/static/css/gexplore.css` en ne gardant que les classes employées dans les gabarits, `forms.py`, les template tags et `static/js/`. Ce fichier construit n'est pas versionné : l'image Docker le construit (étape `css` du `Dockerfile`) et le devcontainer le reconstruit à chaque modification. Les icônes sont des SVG du jeu [Lucide](https://lucide.dev/) (`{% icon 'nom' %}`, `templatetags/icons.py`), les polices Inter et Space Grotesk sont servies par le site (`static/font/`, licence OFL).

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

Le dossier `.devcontainer/` fournit un environnement complet : Python 3.13, dépendances de `requirements.txt` dans un venv persistant (`/opt/venv`), Firefox ESR et geckodriver pour le scraper SABRA, Node.js pour la feuille de style.

```sh
devcontainer up --workspace-folder .
```

Au démarrage, le conteneur installe les dépendances, génère et applique les migrations, crée le compte `admin` / `pw` (variables `admin_username`, `admin_password`, `admin_email` de `.devcontainer/docker-compose.yml`), insère les sources de `sources.csv`, construit la feuille de style puis lance `runserver` ; Tailwind reste lancé en mode `watch` (journal : `/tmp/tailwind-watch.log`) et reconstruit `static/css/gexplore.css` dès qu'un gabarit ou `frontend/gexplore.css` change. Le site répond sur le port 8282 de l'hôte (8000 dans le conteneur).

Depuis un terminal du conteneur (`devcontainer exec --workspace-folder . bash`) :

- `python MIDAS/manage.py <commande>` : commandes Django (`insert_ssp_db`, `update_db_params_infos`, `test`, ...)
- `python Climacity/climacity.py` : récolte Climacity (48 dernières heures)
- `python SABRA/sabra.py -s 2024-01-01 -e 2024-01-02` : récolte SABRA (Firefox headless)
- `python collect.py <source>` : récolte comme en production (sources : voir le tableau « Récolte automatique »)
- `python MeteoSuisse/meteosuisse.py --historique`, `python OFEV/ofev.py --graphiques 40`, `python VHG/vhg_public.py --valide -s 2025-01-01 -e 2025-12-31` : historiques
- `pip install <paquet>` puis ajout de la version dans `requirements.txt`
- `cd frontend && npm run build` : reconstruit la feuille de style à la main (`npm run watch` pour la surveiller)

Les variables d'environnement `DJANGO_SECRET_KEY`, `DJANGO_DEBUG` (`1`/`0`) et `DJANGO_CSRF_TRUSTED_ORIGINS` (origines séparées par des virgules) surchargent `MIDAS/MIDAS/settings/base.py`.

L'image de production (`Dockerfile`, `docker-compose.prod.yml`) repose sur `python:3.13-slim-bookworm` avec Firefox ESR, geckodriver, supercronic, Node.js et Google Closure Compiler (minification JS de django-compressor) installés au build ; une première étape (`node:22-bookworm-slim`) y construit la feuille de style Tailwind CSS + DaisyUI. `MIDAS/MIDAS/settings/prod.py` désactive `DEBUG` et WhiteNoise sert les fichiers statiques collectés par `collectstatic`.

## Code Open Source

Le Dashboard est open source sous la licence GPL version 3. Il se veut transparent et réutilisable par d'autres organismes souhaitant développer une solution similaire. De plus, le projet est ouvert aux contributions, et nous encourageons les développeurs à participer à l'amélioration et l'évolution de cet outil.
