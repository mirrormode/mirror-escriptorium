import os
from datetime import timedelta
from unittest.mock import patch

from django.conf import settings
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from core.templatetags.timedelta import format_seconds
from escriptorium import status
from reporting.models import TaskReport
from users.models import User

QUEUES = [q.name for q in settings.CELERY_TASK_QUEUES]
ONE_WORKER = {'worker@a': {'queues': list(QUEUES), 'running': 0}}


class StatusTestCase(TestCase):
    """The Celery round trips are mocked (no worker runs in the tests); the
    database and Redis are real, as in the CI."""

    def setUp(self):
        os.makedirs(settings.MEDIA_ROOT, exist_ok=True)
        self.lengths = {name: 0 for name in QUEUES}
        self.workers = dict(ONE_WORKER)
        for target, value in (('broker_queue_lengths', lambda names: self.lengths),
                              ('inspect_workers', lambda: self.workers)):
            patcher = patch('escriptorium.status.%s' % target, side_effect=value)
            patcher.start()
            self.addCleanup(patcher.stop)
        status.get_redis().delete(status.active_users_key(), status.websockets_key())

        self.user = User.objects.create(username='user', email='user@test.com')
        self.staff = User.objects.create(username='staff', email='staff@test.com', is_staff=True)
        self.admin = User.objects.create(username='admin', email='admin@test.com',
                                         is_staff=True, is_superuser=True)

    def make_report(self, state, queued_ago=None, started_ago=None, method='core.tasks.segment'):
        now = timezone.now()
        report = TaskReport.objects.create(user=self.user, label='a task', method=method,
                                           workflow_state=state)
        updates = {}
        if queued_ago is not None:
            updates['queued_at'] = now - queued_ago
        if started_ago is not None:
            updates['started_at'] = now - started_ago
        if state in (TaskReport.WORKFLOW_STATE_DONE, TaskReport.WORKFLOW_STATE_ERROR):
            updates['done_at'] = now
        TaskReport.objects.filter(pk=report.pk).update(**updates)
        return report


class PermissionsTestCase(StatusTestCase):
    def test_page_anonymous_goes_to_login(self):
        response = self.client.get(reverse('instance-status'))
        self.assertEqual(response.status_code, 302)
        self.assertIn(settings.LOGIN_URL, response['Location'])

    def test_page_refused_to_users_and_staff(self):
        for user in (self.user, self.staff):
            self.client.force_login(user)
            self.assertEqual(self.client.get(reverse('instance-status')).status_code, 403)

    def test_page_superuser(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse('instance-status'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Instance status')
        self.assertContains(response, 'Task queues and workers')

    def test_json_refused_without_superuser_or_token(self):
        self.assertEqual(self.client.get(reverse('instance-status-json')).status_code, 403)
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(reverse('instance-status-json')).status_code, 403)

    def test_json_superuser(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse('instance-status-json'))
        self.assertEqual(response.status_code, 200)
        content = response.json()
        self.assertEqual(set(content['sections']), set(status.SECTIONS))
        self.assertIn(content['status'], status.LEVELS)

    @override_settings(INSTANCE_STATUS_TOKEN='s3cret')
    def test_json_token(self):
        url = reverse('instance-status-json')
        self.assertEqual(self.client.get(url, HTTP_AUTHORIZATION='Bearer s3cret').status_code, 200)
        self.assertEqual(self.client.get(url, HTTP_AUTHORIZATION='Bearer wrong').status_code, 403)
        self.assertEqual(self.client.get(url, HTTP_AUTHORIZATION='s3cret').status_code, 403)

    def test_json_no_token_configured(self):
        response = self.client.get(reverse('instance-status-json'), HTTP_AUTHORIZATION='Bearer ')
        self.assertEqual(response.status_code, 403)


class SectionsTestCase(StatusTestCase):
    def test_all_green(self):
        result = status.collect()
        self.assertEqual(result['status'], status.OK, result)
        self.assertEqual(result['sections']['services']['checks']['database']['status'], status.OK)

    def test_failing_section_only_breaks_itself(self):
        with patch.dict(status.SECTIONS, storage=lambda: 1 / 0):
            result = status.collect()
        self.assertEqual(result['sections']['storage']['status'], status.ERROR)
        self.assertIn('division by zero', result['sections']['storage']['error'])
        self.assertEqual(result['sections']['users']['status'], status.OK)
        self.assertEqual(result['status'], status.ERROR)

    def test_json_503_on_error(self):
        self.client.force_login(self.admin)
        with patch.dict(status.SECTIONS, storage=lambda: 1 / 0):
            response = self.client.get(reverse('instance-status-json'))
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()['status'], status.ERROR)

    def test_page_renders_a_failing_section(self):
        self.client.force_login(self.admin)
        with patch.dict(status.SECTIONS, tasks=lambda: 1 / 0):
            response = self.client.get(reverse('instance-status'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'division by zero')

    def test_dead_database_check(self):
        with patch('escriptorium.views.check_database', side_effect=Exception('refused')):
            services = status.collect_services()
        self.assertEqual(services['status'], status.ERROR)
        self.assertEqual(services['checks']['database']['error'], 'refused')
        self.assertEqual(services['checks']['cache']['status'], status.OK)

    @override_settings(CACHES={'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}})
    def test_cached(self):
        with patch('escriptorium.status.collect', wraps=status.collect) as collect:
            status.get_status()
            status.get_status()
        self.assertEqual(collect.call_count, 1)


class CeleryTestCase(StatusTestCase):
    def test_queue_waiting_without_worker(self):
        self.workers = {'worker@a': {'queues': ['default'], 'running': 1}}
        self.lengths['gpu'] = 2
        celery = status.collect_celery()
        self.assertEqual(celery['queues']['default'],
                         {'status': status.OK, 'waiting': 0, 'workers': 1, 'running': 1})
        self.assertEqual(celery['queues']['gpu']['status'], status.ERROR)
        # nobody consumes it, but nothing waits either: shown, not alarming
        self.assertEqual(celery['queues']['live']['status'], status.INFO)
        self.assertEqual(celery['status'], status.ERROR)

    def test_no_worker_answers(self):
        self.workers = {}
        self.assertEqual(status.collect_celery()['status'], status.ERROR)

    def test_queue_for(self):
        self.assertEqual(status.queue_for('core.tasks.train'), 'gpu')
        self.assertEqual(status.queue_for('imports.tasks.document_import'), 'low-priority')
        self.assertEqual(status.queue_for('core.tasks.segment'), 'default')
        self.assertEqual(status.queue_for(None), 'default')


class TasksTestCase(StatusTestCase):
    def test_no_task(self):
        tasks = status.collect_tasks()
        self.assertEqual(tasks['status'], status.OK)
        self.assertEqual(tasks['pending'], [])

    def test_queued_for_long(self):
        self.make_report(TaskReport.WORKFLOW_STATE_QUEUED, queued_ago=timedelta(minutes=15))
        self.assertEqual(status.collect_tasks()['status'], status.WARNING)
        self.make_report(TaskReport.WORKFLOW_STATE_QUEUED, queued_ago=timedelta(hours=2))
        tasks = status.collect_tasks()
        self.assertEqual(tasks['status'], status.ERROR)
        self.assertEqual(tasks['queued'], 2)
        self.assertGreaterEqual(tasks['pending'][0]['oldest_queued_s'], 2 * 3600)

    def test_running_for_long(self):
        self.make_report(TaskReport.WORKFLOW_STATE_STARTED, queued_ago=timedelta(hours=5),
                         started_ago=timedelta(hours=5), method='core.tasks.train')
        # a 5 h training is normal
        self.assertEqual(status.collect_tasks()['status'], status.OK)
        self.make_report(TaskReport.WORKFLOW_STATE_STARTED, queued_ago=timedelta(hours=5),
                         started_ago=timedelta(hours=5))
        # a 5 h segmentation is not, but it isn't an outage
        self.assertEqual(status.collect_tasks()['status'], status.WARNING)

    def test_stale_reports_dont_alarm(self):
        self.make_report(TaskReport.WORKFLOW_STATE_QUEUED, queued_ago=timedelta(days=30))
        tasks = status.collect_tasks()
        self.assertEqual(tasks['status'], status.OK)
        self.assertEqual(tasks['stale'], 1)

    def test_crash_rate(self):
        for _ in range(3):
            self.make_report(TaskReport.WORKFLOW_STATE_DONE)
        for _ in range(3):
            report = self.make_report(TaskReport.WORKFLOW_STATE_ERROR)
        TaskReport.objects.filter(pk=report.pk).update(messages='starting\nValueError: boom\n\n')
        tasks = status.collect_tasks()
        self.assertEqual(tasks['crash_rate_1h'], 0.5)
        self.assertEqual(tasks['status'], status.ERROR)
        self.assertEqual(tasks['last_crashes'][0]['error'], 'ValueError: boom')

    def test_few_crashes_dont_alarm(self):
        self.make_report(TaskReport.WORKFLOW_STATE_ERROR)
        self.assertEqual(status.collect_tasks()['status'], status.OK)


class ActivityTestCase(StatusTestCase):
    def test_requests_record_active_users(self):
        self.client.get(reverse('health'))
        self.assertEqual(status.collect_users()['active_users']['5m'], 0)
        self.client.force_login(self.user)
        self.client.get(reverse('health'))
        self.client.get(reverse('health'))
        users = status.collect_users()
        self.assertEqual(users['active_users']['5m'], 1)
        self.assertEqual(users['logins_24h'], 1)  # force_login sets last_login too

    def test_old_activity_is_trimmed(self):
        r = status.get_redis()
        r.zadd(status.active_users_key(), {'1': 0})
        r.zadd(status.websockets_key(), {'1:old': 0})
        users = status.collect_users()
        self.assertEqual(users['active_users']['24h'], 0)
        self.assertEqual(users['open_pages'], 0)
        self.assertEqual(r.zcard(status.active_users_key()), 0)

    def test_open_pages(self):
        status.record_websocket(1, 'chan-a', connected=True)
        status.record_websocket(1, 'chan-b', connected=True)
        status.record_websocket(2, 'chan-c', connected=True)
        status.record_websocket(2, 'chan-c', connected=False)
        users = status.collect_users()
        self.assertEqual(users['open_pages'], 2)
        self.assertEqual(users['open_pages_users'], 1)

    def test_redis_down_doesnt_break_requests(self):
        with patch('escriptorium.status.get_redis', side_effect=ConnectionError('down')):
            self.client.force_login(self.user)
            self.assertEqual(self.client.get(reverse('health')).status_code, 200)
            status.record_websocket(1, 'chan', connected=True)


class FormatSecondsTestCase(TestCase):
    def test_format(self):
        self.assertEqual(format_seconds(None), 'Ø')
        self.assertEqual(format_seconds(0), '0s')
        self.assertEqual(format_seconds(3725), '1h 2m 5s')
