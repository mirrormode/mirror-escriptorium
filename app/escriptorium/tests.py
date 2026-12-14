from unittest.mock import patch

from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse

from escriptorium.context_processors import esc_languages
from users.models import User


class APIAuthURLTestCase(TestCase):
    def test_browsable_api_login_page(self):
        # rest_framework.urls is included at the top level so that the
        # 'rest_framework' namespace resolves from DRF's own templates
        # (namespaces nested inside an app_name-ed include do not)
        self.assertEqual(reverse('rest_framework:login'),
                         '/api/api-auth/login/')
        response = self.client.get('/api/api-auth/login/')
        self.assertEqual(response.status_code, 200)


class HealthTestCase(TestCase):
    def test_liveness(self):
        response = self.client.get(reverse('health'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {'status': 'ok'})

    def test_liveness_needs_no_database(self):
        with self.assertNumQueries(0):
            self.client.get(reverse('health'))

    def test_liveness_is_not_cached(self):
        response = self.client.get(reverse('health'))
        self.assertIn('no-cache', response['Cache-Control'])

    def test_readiness(self):
        response = self.client.get(reverse('health-ready'))
        self.assertEqual(response.status_code, 200)
        content = response.json()
        self.assertEqual(content['status'], 'ok')
        # the test settings swap in a dummy cache and an eager celery, but
        # every check should still report on itself
        self.assertEqual(set(content['checks']),
                         {'database', 'cache', 'celery_broker'})
        self.assertEqual(set(content['checks'].values()), {'ok'})

    def test_readiness_reports_a_dead_dependency(self):
        with patch('escriptorium.views.check_database',
                   side_effect=Exception('connection refused')):
            response = self.client.get(reverse('health-ready'))

        self.assertEqual(response.status_code, 503)
        content = response.json()
        self.assertEqual(content['status'], 'error')
        self.assertEqual(content['checks']['database'], 'connection refused')
        # the other checks still run and are still reported
        self.assertEqual(content['checks']['cache'], 'ok')

    def test_readiness_truncates_long_errors(self):
        with patch('escriptorium.views.check_database',
                   side_effect=Exception('x' * 500)):
            response = self.client.get(reverse('health-ready'))

        self.assertEqual(len(response.json()['checks']['database']), 200)


THREE_LANGUAGES = [('en', 'English'), ('fr', 'French'), ('de', 'German')]


class LanguageSwitcherTestCase(TestCase):
    def test_context_uses_local_names(self):
        with override_settings(LANGUAGES=THREE_LANGUAGES):
            context = esc_languages(RequestFactory().get('/'))
        self.assertEqual(context['ESC_LANGUAGES'], [
            {'code': 'en', 'name': 'English'},
            {'code': 'fr', 'name': 'français'},
            {'code': 'de', 'name': 'Deutsch'},
        ])

    def test_context_accepts_a_language_unknown_to_django(self):
        with override_settings(LANGUAGES=[('en', 'English'), ('x-own', 'Own language')]):
            context = esc_languages(RequestFactory().get('/'))
        self.assertEqual(context['ESC_LANGUAGES'][1],
                         {'code': 'x-own', 'name': 'Own language'})

    @override_settings(LANGUAGES=THREE_LANGUAGES)
    def test_navigation_gets_the_languages(self):
        response = self.client.get(reverse('login'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'set-language-url="%s"' % reverse('set_language'))
        self.assertContains(response, 'current-language="en"')
        # the list is JSON in an HTML attribute, read by Vue as an expression
        self.assertContains(
            response,
            '{&quot;code&quot;: &quot;de&quot;, &quot;name&quot;: &quot;Deutsch&quot;}')

    @override_settings(LANGUAGES=THREE_LANGUAGES)
    def test_legacy_navbar_lists_the_languages(self):
        user = User.objects.create(username='legacy', email='legacy@test.com',
                                   legacy_mode=True)
        self.client.force_login(user)
        response = self.client.get(reverse('profile'))
        self.assertEqual(response.status_code, 200)
        for code, name in (('en', 'English'), ('fr', 'français'), ('de', 'Deutsch')):
            self.assertContains(
                response,
                '<button class="btn" type="submit" name="language" title="%s" value="%s">'
                % (name, code))

    def test_legacy_navbar_has_no_switcher_for_one_language(self):
        user = User.objects.create(username='legacy', email='legacy@test.com',
                                   legacy_mode=True)
        self.client.force_login(user)
        with override_settings(LANGUAGES=[('en', 'English')]):
            response = self.client.get(reverse('profile'))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'name="language"')

    @override_settings(LANGUAGES=THREE_LANGUAGES)
    def test_switching_the_language(self):
        login = reverse('login')
        response = self.client.post(reverse('set_language'),
                                    {'language': 'fr', 'next': login})
        self.assertRedirects(response, login)
        response = self.client.get(login)
        self.assertContains(response, '<html lang="fr"')
        self.assertContains(response, 'current-language="fr"')
