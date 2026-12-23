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
        self.assertRegex(self.render('css/main.css'), r'^/static/css/main\.css\?v=[0-9a-f]{10}$')

    def test_unknown_file_has_no_version(self):
        self.assertEqual(self.render('css/inexistant.css'), '/static/css/inexistant.css')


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


LOCMEM_CACHE = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}}


@override_settings(CACHES=LOCMEM_CACHE)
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
