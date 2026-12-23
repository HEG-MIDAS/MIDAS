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
