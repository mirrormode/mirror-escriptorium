from datetime import timedelta

from django.urls import reverse
from django.utils import timezone

from core.models import DocumentPart, OcrModel
from core.tests.factory import CoreFactoryTestCase
from reporting.models import TaskReport


class QuotasLeaderboardTestCase(CoreFactoryTestCase):
    """The instance leaderboard: sortable columns and user search."""

    def setUp(self):
        super().setUp()
        self.staff = self.factory.make_user(username='staff', is_staff=True)
        # alice: little runtime, the most disk; bob: the most runtime; carol: nothing
        self.alice = self.factory.make_user(username='alice', email='alice@example.org')
        self.bob = self.factory.make_user(username='bob', email='bob@lab.example.org',
                                          first_name='Robert')
        self.carol = self.factory.make_user(username='carol')
        self.add_tasks(self.alice, count=3, minutes=1)
        self.add_tasks(self.bob, count=1, minutes=60)
        self.add_disk(self.alice, images=(1000, 2000), models=(500,))
        self.add_disk(self.bob, images=(100,), models=())

    def add_tasks(self, user, count, minutes):
        now = timezone.now()
        for _ in range(count):
            report = TaskReport.objects.create(user=user, label='task', method='core.tasks.segment')
            TaskReport.objects.filter(pk=report.pk).update(
                workflow_state=TaskReport.WORKFLOW_STATE_DONE,
                started_at=now - timedelta(minutes=minutes),
                done_at=now)

    def add_disk(self, user, images, models):
        document = self.factory.make_document(owner=user)
        for size in images:
            part = self.factory.make_part(document=document)
            DocumentPart.objects.filter(pk=part.pk).update(image_file_size=size)
        for size in models:
            OcrModel.objects.create(name='model', owner=user, file_size=size,
                                    job=OcrModel.MODEL_JOB_RECOGNIZE)

    def get(self, **params):
        self.client.force_login(self.staff)
        response = self.client.get(reverse('quotas-leaderboard'), params)
        self.assertEqual(response.status_code, 200)
        return response

    def usernames(self, response):
        return [user.username for user in response.context['page_obj']]

    def test_staff_only(self):
        self.client.force_login(self.alice)
        response = self.client.get(reverse('quotas-leaderboard'))
        self.assertEqual(response.status_code, 302)

    def test_default_sort_is_total_runtime(self):
        response = self.get()
        self.assertEqual(response.context['sort'], '-runtime')
        # users without any task come last
        self.assertEqual(self.usernames(response)[:2], ['bob', 'alice'])

    def test_disk_usage(self):
        users = {u.username: u for u in self.get().context['page_obj']}
        # one subquery per kind: the task report rows don't multiply the sizes
        self.assertEqual(users['alice'].disk_usage, 3500)
        self.assertEqual(users['bob'].disk_usage, 100)
        self.assertEqual(users['carol'].disk_usage, 0)
        self.assertEqual(users['alice'].total_tasks, 3)

    def test_sort_by_disk(self):
        # carol and staff use no disk: ties are ordered by user id
        self.assertEqual(self.usernames(self.get(sort='-disk'))[:2], ['alice', 'bob'])
        names = self.usernames(self.get(sort='disk'))
        self.assertLess(names.index('carol'), names.index('bob'))
        self.assertLess(names.index('bob'), names.index('alice'))

    def test_sort_by_username(self):
        names = self.usernames(self.get(sort='username'))
        self.assertEqual(names, sorted(names))
        names = self.usernames(self.get(sort='-username'))
        self.assertEqual(names, sorted(names, reverse=True))

    def test_sort_by_tasks(self):
        self.assertEqual(self.usernames(self.get(sort='-tasks'))[:2], ['alice', 'bob'])

    def test_unknown_sort_falls_back(self):
        response = self.get(sort='-password')
        self.assertEqual(response.context['sort'], '-runtime')

    def test_sort_links(self):
        sorting = self.get(sort='-disk').context['sorting']
        # the current column flips and shows its arrow
        self.assertEqual(sorting['disk'], {'url': '?sort=disk', 'arrow': '▼'})
        # text columns start ascending, numbers descending
        self.assertEqual(sorting['username']['url'], '?sort=username')
        self.assertEqual(sorting['runtime']['url'], '?sort=-runtime')
        self.assertEqual(sorting['runtime']['arrow'], '')

    def test_search(self):
        self.assertEqual(self.usernames(self.get(q='ali')), ['alice'])
        self.assertEqual(self.usernames(self.get(q='LAB.example')), ['bob'])
        self.assertEqual(self.usernames(self.get(q='robert')), ['bob'])
        self.assertEqual(self.usernames(self.get(q=str(self.carol.pk))), ['carol'])
        response = self.get(q='nobody-has-this-name')
        self.assertEqual(self.usernames(response), [])
        self.assertContains(response, 'No user matches this search.')

    def test_search_kept_in_sort_links(self):
        sorting = self.get(q='ali', sort='-disk').context['sorting']
        self.assertEqual(sorting['username']['url'], '?sort=username&q=ali')

    def test_page_out_of_range_shows_the_last_page(self):
        response = self.get(page=99)
        self.assertEqual(response.context['page_obj'].number, 1)
        self.assertIn('alice', self.usernames(response))
