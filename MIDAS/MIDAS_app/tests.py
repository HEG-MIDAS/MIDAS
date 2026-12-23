import os
import tempfile
from unittest import mock

from django.test import TestCase, override_settings

from .models import User


class ManageDataTest(TestCase):
    """« Gestion des données » ne sert que des fichiers de media/."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.media = os.path.join(self.tmp.name, 'media')
        station = os.path.join(self.media, 'transformed', 'Source', 'Station')
        os.makedirs(station)
        os.makedirs(os.path.join(self.media, '.tmp'))
        with open(os.path.join(station, '2025_Station.csv'), 'w') as f:
            f.write('gmt,A\n2025-01-01 00:00:00,1\n')
        with open(os.path.join(self.media, '.collect_source.lock'), 'w') as f:
            f.write('')
        with open(os.path.join(self.tmp.name, 'secret.txt'), 'w') as f:
            f.write('hors de media')
        # icône de statut de la barre de navigation : pas d'appel aux sources pendant les tests
        status_patch = mock.patch('MIDAS_app.templatetags.sources.unavailable_count', return_value=0)
        status_patch.start()
        self.addCleanup(status_patch.stop)
        settings_patch = override_settings(MEDIA_ROOT=self.media)
        settings_patch.enable()
        self.addCleanup(settings_patch.disable)
        user = User.objects.create_user(username='lecteur', email='lecteur@example.invalid', password='x')
        self.client.force_login(user)

    def download(self, filename):
        return self.client.post('/manage-data/', {'filename': filename})

    def test_download_file_of_media(self):
        response = self.download('transformed/Source/Station/2025_Station.csv')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(b''.join(response.streaming_content), b'gmt,A\n2025-01-01 00:00:00,1\n')

    def test_refuses_paths_outside_media(self):
        for filename in ['../secret.txt', '/etc/hostname', 'transformed/../../secret.txt',
                         os.path.join(self.tmp.name, 'secret.txt'), '..\\secret.txt']:
            with self.subTest(filename=filename):
                self.assertEqual(self.download(filename).status_code, 404)

    def test_refuses_hidden_and_other_files(self):
        self.assertEqual(self.download('.collect_source.lock').status_code, 404)
        self.assertEqual(self.download('transformed').status_code, 404)

    def test_refuses_traversal_in_listing(self):
        for path in ['..', '../..', '/etc', '.tmp', 'inexistant']:
            with self.subTest(path=path):
                self.assertEqual(self.client.get('/manage-data/', {'path': path}).status_code, 404)

    def test_listing_hides_hidden_entries_and_escapes_names(self):
        response = self.client.get('/manage-data/')
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, '.tmp')
        self.assertNotContains(response, '.collect_source.lock')
        os.makedirs(os.path.join(self.media, '<b>x'))
        response = self.client.get('/manage-data/', {'path': ['<b>x']})
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, '<b>x')
        self.assertContains(response, '&lt;b&gt;x')

    def test_listing_of_a_station(self):
        response = self.client.get('/manage-data/', {'path': ['transformed', 'Source', 'Station']})
        self.assertContains(response, '2025_Station.csv')
        self.assertContains(response, 'value="transformed/Source/Station/2025_Station.csv"')

    def test_requires_login(self):
        self.client.logout()
        response = self.download('transformed/Source/Station/2025_Station.csv')
        self.assertEqual(response.status_code, 302)


class AssetTagTest(TestCase):
    """Les CSS du site ont une adresse qui change avec leur contenu (cache des navigateurs)."""

    def render(self, path):
        from django.template import Context, Template
        return Template("{% load assets %}{% asset '" + path + "' %}").render(Context())

    def test_versioned_url(self):
        self.assertRegex(self.render('js/site.js'), r'^/static/js/site\.js\?v=[0-9a-f]{10}$')

    def test_unknown_file_has_no_version(self):
        self.assertEqual(self.render('css/inexistant.css'), '/static/css/inexistant.css')

    def test_rebuilt_file_gets_a_new_version(self):
        with tempfile.TemporaryDirectory() as folder, override_settings(STATICFILES_DIRS=[folder]):
            path = os.path.join(folder, 'reconstruit.css')
            with open(path, 'w') as f:
                f.write('a{color:red}')
            first = self.render('reconstruit.css')
            with open(path, 'w') as f:
                f.write('a{color:blue}')
            os.utime(path, ns=(1, 1))
            self.assertNotEqual(first, self.render('reconstruit.css'))


class TemplateTagsTest(TestCase):
    """Pastille des sources de la barre de navigation et icônes SVG."""

    def render(self, text):
        from django.template import Context, Template
        return Template(text).render(Context())

    def test_sources_online_levels(self):
        from MIDAS_app.source_status import SOURCES
        from MIDAS_app.templatetags.sources import sources_online
        total = len(SOURCES)
        for down, level in [(0, 'ok'), (1, 'warn'), (total, 'ko')]:
            with self.subTest(down=down), mock.patch('MIDAS_app.templatetags.sources.unavailable_count', return_value=down):
                self.assertEqual(sources_online(), {'online': total - down, 'total': total, 'level': level})

    def test_icon(self):
        svg = self.render("{% load icons %}{% icon 'search' 16 'text-muted' %}")
        self.assertIn('width="16"', svg)
        self.assertIn('class="text-muted', svg)
        self.assertIn('aria-hidden="true"', svg)
        self.assertIn('<circle', svg)
        with self.assertRaises(Exception):
            self.render("{% load icons %}{% icon 'inexistante' %}")


class RegistrationDisabledTest(TestCase):
    """L'inscription est fermée : les comptes sont créés par un administrateur."""

    def setUp(self):
        status_patch = mock.patch('MIDAS_app.templatetags.sources.unavailable_count', return_value=0)
        status_patch.start()
        self.addCleanup(status_patch.stop)

    def test_registration_page_is_gone(self):
        self.assertEqual(self.client.get('/registration/').status_code, 404)
        self.assertEqual(self.client.post('/registration/', {'username': 'x'}).status_code, 404)
        self.assertEqual(User.objects.count(), 0)

    def test_no_registration_link(self):
        with mock.patch('MIDAS_app.views.requests.get', side_effect=OSError):
            response = self.client.get('/')
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, '/registration')
        self.assertNotContains(response, 'Inscription')
        self.assertContains(response, 'href="/login"')


class PagesTest(TestCase):
    """Les pages du site s'affichent avec la nouvelle feuille de style (Tailwind CSS + DaisyUI)."""

    def setUp(self):
        status_patch = mock.patch('MIDAS_app.templatetags.sources.unavailable_count', return_value=1)
        status_patch.start()
        self.addCleanup(status_patch.stop)

    def get(self, url, status=200):
        response = self.client.get(url)
        self.assertEqual(response.status_code, status, url)
        return response

    def test_public_pages(self):
        statuses = [{'name': 'VHG', 'slug': 'vhg', 'site': 'https://example.invalid', 'available': False}]
        with mock.patch('MIDAS_app.views.statuses', return_value=statuses), \
                mock.patch('MIDAS_app.views.requests.get', side_effect=OSError):
            for url in ['/', '/a-propos/', '/statut/', '/login/', '/hackathon/', '/api/doc/', '/reset-password/']:
                with self.subTest(url=url):
                    response = self.get(url)
                    self.assertContains(response, '/static/css/gexplore.css')
                    self.assertNotContains(response, 'bootstrap')
                    self.assertNotContains(response, 'font-awesome')
            self.assertContains(self.get('/statut/'), 'Hors ligne')

    def test_navbar_pill_and_theme(self):
        with mock.patch('MIDAS_app.views.requests.get', side_effect=OSError):
            response = self.get('/a-propos/')
        self.assertContains(response, 'gx-pill gx-pill-warn')
        self.assertContains(response, 'data-gx-theme-toggle')
        self.assertContains(response, 'aria-current="page"')

    def test_not_found_page(self):
        self.assertContains(self.get('/page-inexistante/', 404), 'Retour à la carte', status_code=404)

    def test_account_pages(self):
        user = User.objects.create_user(username='lecteur', email='lecteur@example.invalid', password='x')
        self.client.force_login(user)
        for url in ['/manage-favorite', '/manage-token/', '/change-password/', '/login/']:
            with self.subTest(url=url):
                response = self.get(url)
                self.assertContains(response, 'form="logout-form"')
                self.assertContains(response, 'id="logout-form"', count=1)
        self.client.post('/logout/')
        self.assertEqual(self.client.get('/manage-token/').status_code, 302)


LOCMEM_CACHE = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}}


@override_settings(CACHES=LOCMEM_CACHE)
class SeoTest(TestCase):
    """Moteurs de recherche et aperçus de lien : robots.txt, sitemap.xml, balises Open Graph et noindex."""

    def setUp(self):
        for target, kwargs in [('MIDAS_app.templatetags.sources.unavailable_count', {'return_value': 0}),
                               ('MIDAS_app.views.statuses', {'return_value': []}),
                               ('MIDAS_app.views.requests.get', {'side_effect': OSError})]:
            patch = mock.patch(target, **kwargs)
            patch.start()
            self.addCleanup(patch.stop)

    def test_robots_txt(self):
        response = self.client.get('/robots.txt')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'text/plain; charset=utf-8')
        text = response.content.decode()
        self.assertIn('Sitemap: http://testserver/sitemap.xml', text)
        self.assertIn('Allow: /api/doc/', text)
        for path in ['/admin/', '/api/', '/login/', '/manage-token/', '/download-data-dashboard/']:
            self.assertIn(f'Disallow: {path}\n', text)

    def test_sitemap_lists_public_pages(self):
        response = self.client.get('/sitemap.xml')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/xml; charset=utf-8')
        for path in ['/', '/a-propos/', '/statut/', '/api/doc/', '/hackathon/']:
            self.assertContains(response, f'<loc>http://testserver{path}</loc>')
        self.assertNotContains(response, 'login')

    def test_public_pages_share_tags(self):
        for url, title in [('/', 'GExplore — climat et eau du Grand Genève'), ('/a-propos/', 'À propos de GExplore'),
                           ('/statut/', 'Statut des sources — GExplore'), ('/hackathon/', 'Hackathon'),
                           ('/api/doc/', "Documentation de l&#x27;API GExplore")]:
            with self.subTest(url=url):
                response = self.client.get(url + '?ref=partage')
                self.assertContains(response, f'<link rel="canonical" href="http://testserver{url}">')
                self.assertContains(response, f'<meta property="og:url" content="http://testserver{url}">')
                self.assertContains(response, '<meta property="og:site_name" content="GExplore">')
                self.assertContains(response, '<meta property="og:locale" content="fr_CH">')
                self.assertContains(response, '<meta property="og:image" '
                                              'content="http://testserver/static/img/partage/gexplore.jpg">')
                self.assertContains(response, '<meta name="twitter:card" content="summary_large_image">')
                self.assertContains(response, '<title>' + title)
                self.assertNotContains(response, 'noindex')

    def test_home_structured_data(self):
        response = self.client.get('/')
        self.assertContains(response, '<script type="application/ld+json">')
        self.assertContains(response, '"@type": "Dataset"')
        self.assertNotContains(self.client.get('/a-propos/'), 'application/ld+json')

    def test_private_and_error_pages_noindex(self):
        user = User.objects.create_user(username='lecteur', email='lecteur@example.invalid', password='x')
        for url, status in [('/login/', 200), ('/reset-password/', 200), ('/page-inexistante/', 404)]:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertContains(response, '<meta name="robots" content="noindex">', status_code=status)
                self.assertNotContains(response, 'rel="canonical"', status_code=status)
        self.client.force_login(user)
        self.assertContains(self.client.get('/manage-token/'), '<meta name="robots" content="noindex">')

    def test_share_image_exists(self):
        from django.contrib.staticfiles import finders
        self.assertIsNotNone(finders.find('img/partage/gexplore.jpg'))


class FavoritesIsolationTest(TestCase):
    """Un compte ne voit que ses propres groupes de favoris dans l'API."""

    def setUp(self):
        from .models import GroupOfFavorite
        self.alice = User.objects.create_user(username='alice', email='alice@example.invalid', password='x')
        self.bob = User.objects.create_user(username='bob', email='bob@example.invalid', password='x')
        GroupOfFavorite.objects.create(name='Groupe Alice', user=self.alice)
        GroupOfFavorite.objects.create(name='Groupe Bob', user=self.bob)
        self.client.force_login(self.alice)

    def test_list_only_own_groups(self):
        names = [g['name'] for g in self.client.get('/api/favorites-group/').json()]
        self.assertEqual(names, ['Groupe Alice'])

    def test_detail_of_other_user_is_404(self):
        from .models import GroupOfFavorite
        bob_group = GroupOfFavorite.objects.get(user=self.bob)
        self.assertEqual(self.client.get(f'/api/favorites-group/{bob_group.pk}/').status_code, 404)
        self.assertEqual(self.client.get(f'/api/favorites-group/{bob_group.slug}/').status_code, 404)


@override_settings(CACHES=LOCMEM_CACHE)
class ApiTokenTest(TestCase):
    """Jetons API : aléatoires, conservés hachés, propres à chaque compte."""

    def setUp(self):
        status_patch = mock.patch('MIDAS_app.templatetags.sources.unavailable_count', return_value=0)
        status_patch.start()
        self.addCleanup(status_patch.stop)
        self.alice = User.objects.create_user(username='alice', email='alice@example.invalid', password='x')
        self.bob = User.objects.create_user(username='bob', email='bob@example.invalid', password='x')

    def create_token(self, user, name='mon-jeton'):
        self.client.force_login(user)
        response = self.client.post('/manage-token/', {'name': name, 'expire': 'M1'}, follow=True)
        return response.context.get('token')

    def api_status(self, user, token):
        return self.client.get('/api/favorites-group/', HTTP_AUTHORIZATION=f'Midas {user.username} {token}').status_code

    def test_token_is_hashed_and_works(self):
        import hashlib
        from .models import Token
        token = str(self.create_token(self.alice))
        self.assertGreaterEqual(len(token), 32)
        stored = Token.objects.get(name='mon-jeton')
        self.assertEqual(stored.hash, hashlib.sha256(token.encode()).hexdigest())
        self.client.logout()
        self.assertEqual(self.api_status(self.alice, token), 200)
        self.assertEqual(self.api_status(self.alice, 'faux'), 403)

    def test_renewal_replaces_the_token(self):
        old = str(self.create_token(self.alice))
        new = str(self.create_token(self.alice))
        self.assertNotEqual(old, new)
        self.client.logout()
        self.assertEqual(self.api_status(self.alice, new), 200)
        self.assertEqual(self.api_status(self.alice, old), 403)

    def test_cannot_take_over_token_of_other_user(self):
        from .models import Token
        token = str(self.create_token(self.alice))
        before = Token.objects.get(name='mon-jeton')
        self.assertIsNone(self.create_token(self.bob))
        after = Token.objects.get(name='mon-jeton')
        self.assertEqual((after.user, after.hash), (before.user, before.hash))
        self.client.logout()
        self.assertEqual(self.api_status(self.alice, token), 200)


@override_settings(CACHES=LOCMEM_CACHE)
class DashboardLimitsTest(TestCase):
    """Les requêtes de données du tableau de bord sont bornées et limitées en débit."""

    def setUp(self):
        from django.core.cache import cache
        cache.clear()

    def post(self, url, body):
        import json
        return self.client.post(url, json.dumps(body), content_type='application/json')

    def data(self, **changes):
        body = {'sources': ['s'], 'stations': ['a'], 'parameters': ['p'],
                'starting_date': '2025-01-01 00:00:00', 'ending_date': '2025-02-01 00:00:00'}
        body.update(changes)
        return self.post('/request-data-dashboard/', body)

    def test_rejects_malformed_bodies(self):
        self.assertEqual(self.client.post('/request-data-dashboard/', 'pas du json', content_type='application/json').status_code, 400)
        self.assertEqual(self.data(stations='a').status_code, 400)
        self.assertEqual(self.data(starting_date='hier').status_code, 400)
        self.assertEqual(self.post('/stations-dashboard/', {'sources': [1, 2]}).status_code, 400)

    def test_caps_selection_and_period(self):
        self.assertEqual(self.data(stations=[f's{i}' for i in range(9)]).status_code, 400)
        self.assertEqual(self.data(parameters=[f'p{i}' for i in range(9)]).status_code, 400)
        self.assertEqual(self.data(starting_date='1950-01-01 00:00:00').status_code, 400)
        self.assertEqual(self.data(ending_date='2024-01-01 00:00:00').status_code, 400)

    def test_rate_limited_per_session(self):
        from MIDAS_api.limits import SessionRateThrottle
        with mock.patch.dict(SessionRateThrottle.THROTTLE_RATES, {'dashboard_data': '2/min'}):
            codes = [self.data().status_code for _ in range(3)]
        self.assertNotEqual(codes[0], 429)
        self.assertEqual(codes[2], 429)

    def test_api_search_is_capped_too(self):
        response = self.post('/api/search/', {'sources': ['s'], 'stations': [f's{i}' for i in range(9)], 'parameters': ['p']})
        self.assertEqual(response.status_code, 400)


@override_settings(CACHES=LOCMEM_CACHE)
class DataReaderTest(TestCase):
    """Lecture des CSV (MIDAS_api/data.py) : mêmes réponses qu'avant, en plus rapide, limite respectée."""

    FILES = {
        'Cointrin/2024_Cointrin.csv': 'gmt,Tamb_Avg*,PM10\n2024-12-31 22:00:00,1.5,\n2024-12-31 23:00:00,nan,7\n',
        # lignes dans le désordre, trou de deux heures, cellules vides ou illisibles
        'Cointrin/2025_Cointrin.csv': ('gmt,Tamb_Avg*,PM10\n2025-01-01 01:00:00,2.0,8\n2025-01-01 00:00:00,1.0,\n'
                                       '2025-01-01 03:00:00,,x\n2025-01-01 04:00:00,4.0,9\n'),
        # comme Climacity : le fichier d'une année contient une ligne de l'année précédente
        'Cointrin/2026_Cointrin.csv': 'gmt,Tamb_Avg*,PM10\n2025-12-31 23:00:00,5.0,10\n2026-01-01 00:00:00,6.0,11\n',
        # dossier dont le nom contient « Cointrin » : ne doit pas être pris pour la station Cointrin
        'Genève-Cointrin/2025_Genève-Cointrin.csv': 'gmt,Tamb_Avg*\n2025-01-01 00:00:00,99\n',
        'Lully (GE)/2025_Lully.csv': 'gmt,PM10\n2025-01-01 00:00:00,3\n',
    }

    def setUp(self):
        import json
        from django.core.cache import cache
        from .models import Parameter, ParametersOfStation, Source, Station
        cache.clear()
        self.json = json
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for path, content in self.FILES.items():
            full = os.path.join(tmp.name, 'transformed', 'Source', path)
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, 'w') as f:
                f.write(content)
        settings_patch = override_settings(MEDIA_ROOT=tmp.name)
        settings_patch.enable()
        self.addCleanup(settings_patch.disable)
        source = Source.objects.create(name='Source')
        Source.objects.create(name='Vide')
        params = [Parameter.objects.create(name='Tamb_Avg'), Parameter.objects.create(name='PM10')]
        for name in ('Cointrin', 'Genève-Cointrin', 'Lully'):
            station = Station.objects.create(name=name, source=source)
            for param in params:
                ParametersOfStation.objects.create(station=station, parameter=param)

    def post(self, url, body, **extra):
        return self.client.post(url, self.json.dumps(body), content_type='application/json', **extra)

    def search(self, **changes):
        body = {'sources': ['source'], 'stations': ['cointrin'], 'parameters': ['tamb_avg', 'pm10']}
        body.update(changes)
        response = self.post('/api/search/', body)
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()['Source']['Cointrin']

    def test_period_is_sorted_and_reads_the_neighbour_year(self):
        rows = self.search(start_date='2025-01-01 00:00:00', end_date='2025-12-31 23:00:00')
        self.assertEqual(rows, {
            '2025-01-01 00:00:00': {'Tamb_Avg*': 1.0},
            '2025-01-01 01:00:00': {'Tamb_Avg*': 2.0, 'PM10': 8.0},
            '2025-01-01 04:00:00': {'Tamb_Avg*': 4.0, 'PM10': 9.0},
            '2025-12-31 23:00:00': {'Tamb_Avg*': 5.0, 'PM10': 10.0},
        })
        self.assertEqual(list(rows), sorted(rows))

    def test_limit_counts_rows_per_station(self):
        self.assertEqual(list(self.search(limit=2)), ['2024-12-31 22:00:00', '2024-12-31 23:00:00'])
        self.assertEqual(list(self.search(limit=2, order='DESC')), ['2025-12-31 23:00:00', '2026-01-01 00:00:00'])
        self.assertEqual(list(self.search(end_date='2025-01-01 02:00:00', limit=3)),
                         ['2024-12-31 23:00:00', '2025-01-01 00:00:00', '2025-01-01 01:00:00'])
        self.assertEqual(list(self.search(start_date='2025-01-01 02:00:00', limit=1)), ['2025-01-01 04:00:00'])

    def test_station_folder_falls_back_to_a_folder_containing_the_name(self):
        response = self.post('/api/search/', {'sources': ['source'], 'stations': ['lully'], 'parameters': ['pm10']})
        self.assertEqual(response.json(), {'Source': {'Lully': {'2025-01-01 00:00:00': {'PM10': 3.0}}}})

    def dashboard(self, url='/request-data-dashboard/', **changes):
        body = {'sources': ['source'], 'stations': ['cointrin'], 'parameters': ['tamb_avg', 'pm10'],
                'starting_date': '2025-01-01T00:00:00Z', 'ending_date': '2025-01-01T05:00:00Z'}
        body.update(changes)
        return self.post(url, body)

    def test_dashboard_series_are_compact(self):
        response = self.dashboard()
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual((data['start'], data['end'], data['daily'], data['empty']),
                         ('2025-01-01T00:00:00Z', '2025-01-01T05:00:00Z', False, []))
        midnight = 1735689600  # 2025-01-01 00:00 UTC
        # « Tamb_Avg* » de l'en-tête devient « Tamb_Avg » ; heure manquante = null
        self.assertEqual(data['series'], [
            {'source': 'Source', 'station': 'Cointrin', 'parameter': 'Tamb_Avg',
             'start': midnight, 'step': 3600, 'values': [1.0, 2.0, None, None, 4.0]},
            {'source': 'Source', 'station': 'Cointrin', 'parameter': 'PM10',
             'start': midnight + 3600, 'step': 10800, 'values': [8.0, 9.0]},
        ])

    def test_dashboard_reports_stations_without_data(self):
        data = self.dashboard(stations=['cointrin', 'lully'], starting_date='2025-06-01T00:00:00Z',
                              ending_date='2025-06-30T00:00:00Z').json()
        self.assertEqual((data['series'], data['empty']), ([], ['Cointrin', 'Lully']))

    def test_daily_values(self):
        import numpy as np
        from MIDAS_api.data import DAY, daily, daily_reducer
        # deux jours complets (24 mesures) et un jour à 10 mesures, laissé vide (moins de 75 %)
        times = np.arange(58) * 3600
        values = np.arange(58, dtype=float)
        self.assertEqual([daily_reducer(n) for n in ('Prec_Tot', 'PLU', 'Tamb_Max', 'Tamb_Min', 'Tamb_Avg')],
                         ['sum', 'sum', 'max', 'min', 'mean'])
        days, means = daily(times, values, 3600, 'mean')
        self.assertEqual((days.tolist(), means.tolist()), ([0, DAY], [11.5, 35.5]))
        self.assertEqual(daily(times, values, 3600, 'sum')[1].tolist(), [276.0, 852.0])
        self.assertEqual(daily(times, values, 3600, 'max')[1].tolist(), [23.0, 47.0])

    def test_long_periods_are_daily_and_bounded(self):
        data = self.dashboard(starting_date='2024-01-01T00:00:00Z', ending_date='2026-12-31T00:00:00Z').json()
        self.assertTrue(data['daily'])
        self.assertTrue(all(serie.get('daily') for serie in data['series']))
        # 8 stations × 8 paramètres : 3 ans au plus
        response = self.dashboard(stations=[f's{i}' for i in range(8)], parameters=[f'p{i}' for i in range(8)],
                                  starting_date='2020-01-01T00:00:00Z', ending_date='2025-01-01T00:00:00Z')
        self.assertEqual(response.status_code, 400)
        self.assertIn('limitée à 3 ans', response.json()['error'])

    def test_csv_download_has_hourly_values(self):
        response = self.dashboard('/download-data-dashboard/')
        self.assertEqual(response.status_code, 200)
        self.assertIn('attachment; filename="gexplore_2025-01-01_2025-01-01.csv"', response['Content-Disposition'])
        lines = b''.join(response.streaming_content).decode().splitlines()
        self.assertEqual(lines, [
            'gmt,Source - Cointrin - Tamb_Avg,Source - Cointrin - PM10',
            '2025-01-01 00:00:00,1.0,',
            '2025-01-01 01:00:00,2.0,8.0',
            '2025-01-01 04:00:00,4.0,9.0',
        ])
        self.assertEqual(self.dashboard('/download-data-dashboard/', starting_date='2025-06-01T00:00:00Z',
                                        ending_date='2025-06-30T00:00:00Z').status_code, 400)

    def test_dashboard_lists(self):
        stations = self.post('/stations-dashboard/', {'sources': ['source']}).json()
        self.assertEqual([s['slug'] for s in stations], ['cointrin', 'geneve_cointrin', 'lully'])
        self.assertEqual(stations[0]['source'], {'name': 'Source', 'slug': 'source'})
        self.assertEqual(self.post('/stations-dashboard/', {'sources': ['vide']}).json(), [])
        params = self.post('/parameters-dashboard/', {'sources': ['source'], 'stations': ['cointrin', 'lully']}).json()
        self.assertEqual([(p['slug'], p['station'], p['source']) for p in params],
                         [('tamb_avg', 'cointrin,lully', 'source,source'), ('pm10', 'cointrin,lully', 'source,source')])

    def test_large_responses_are_compressed(self):
        response = self.post('/api/search/', {'sources': ['source'], 'stations': ['cointrin'], 'parameters': ['tamb_avg', 'pm10'],
                                              'start_date': '2024-01-01 00:00:00', 'end_date': '2026-12-31 23:00:00'},
                             HTTP_ACCEPT_ENCODING='gzip')
        self.assertEqual(response['Content-Encoding'], 'gzip')

    def test_station_list_query_count_does_not_grow(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        from .models import Source, Station
        with CaptureQueriesContext(connection) as before:
            self.client.get('/api/stations/')
        for i in range(5):
            Station.objects.create(name=f'Autre {i}', source=Source.objects.get(name='Vide'))
        with CaptureQueriesContext(connection) as after:
            self.assertEqual(len(self.client.get('/api/stations/').json()), 8)
        self.assertEqual(len(before), len(after))
