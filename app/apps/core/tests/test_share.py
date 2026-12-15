import random

from django.test import TestCase
from django.urls import reverse

from core.models import Document, Project
from core.tests.factory import CoreFactory, CoreFactoryTestCase
from users.models import Group, User


class DocumentShareTestCase(TestCase):
    def setUp(self):
        factory = CoreFactory()
        self.owner = User.objects.create(username='owner', email='o@test.com', password='test')
        self.target_user = User.objects.create(username='t1', email='t1@test.com', password='test')
        self.group = Group.objects.create(name='test group')
        self.target_group = User.objects.create(username='t2', email='t2@test.com', password='test')
        self.target_group.groups.add(self.group)
        self.owner.groups.add(self.group)
        self.doc = factory.make_document(owner=self.owner)

    def test_share_with_group(self):
        uri = reverse('document-update', kwargs={'pk': self.doc.pk})
        self.client.force_login(self.target_group)
        resp = self.client.get(uri)
        self.assertEqual(resp.status_code, 403)

        self.client.force_login(self.owner)
        resp = self.client.post(reverse('document-share', kwargs={'pk': self.doc.pk}), {
            'shared_with_groups': self.group.pk
        })
        self.assertEqual(resp.status_code, 302)

        self.client.force_login(self.target_group)
        resp = self.client.get(uri)
        self.assertEqual(resp.status_code, 200)

    def test_share_with_known_user(self):
        uri = reverse('document-update', kwargs={'pk': self.doc.pk})
        self.client.force_login(self.target_user)
        resp = self.client.get(uri)
        self.assertEqual(resp.status_code, 403)

        self.target_user.groups.add(self.group)
        self.owner.groups.add(self.group)
        self.client.force_login(self.owner)
        resp = self.client.post(reverse('document-share', kwargs={'pk': self.doc.pk}), {
            'shared_with_users': [self.target_user.pk, ]
        })
        self.assertEqual(resp.status_code, 302)

        self.client.force_login(self.target_user)
        resp = self.client.get(uri)
        self.assertEqual(resp.status_code, 200)

    def test_share_with_unknown_user(self):
        uri = reverse('document-update', kwargs={'pk': self.doc.pk})
        self.client.force_login(self.target_user)
        resp = self.client.get(uri)
        self.assertEqual(resp.status_code, 403)

        self.client.force_login(self.owner)
        resp = self.client.post(reverse('document-share', kwargs={'pk': self.doc.pk}), {
            'username': self.target_user.username
        })
        self.assertEqual(resp.status_code, 302)

        self.client.force_login(self.target_user)
        resp = self.client.get(uri)
        self.assertEqual(resp.status_code, 200)

    def test_only_owner_can_share(self):
        self.client.force_login(self.target_user)
        self.assertEqual(self.doc.shared_with_groups.count(), 0)
        resp = self.client.post(reverse('document-share', kwargs={'pk': self.doc.pk}), {
            'shared_with_groups': [self.group.pk]
        })
        self.assertEqual(resp.status_code, 404)
        self.assertEqual(self.doc.shared_with_groups.count(), 0)


class ShareVisibilityTestCase(TestCase):
    """for_user / for_user_read across every way a user can reach a document:
    ownership, project share (user or group), document share (user or group),
    among enough noise to catch a join that duplicates or leaks rows."""
    DOCS_PER_PROJECT = 4

    @classmethod
    def setUpTestData(cls):
        factory = CoreFactory()
        rng = random.Random(0)

        groups = [factory.make_group() for i in range(10)]

        users = []
        for i in range(50):
            u = factory.make_user()
            users.append(u)
            for j in range(i % 3 + 1):
                u.groups.add(rng.choice(groups))

        projects = []
        for i in range(25):
            proj = factory.make_project(owner=rng.choice(users), name='proj-%i' % i)
            projects.append(proj)
            for j in range(cls.DOCS_PER_PROJECT):
                factory.make_document(project=proj, name='doc-%i-%i' % (i, j))

        user = factory.make_user()
        for group in groups:
            user.groups.add(group)

        # owns 5 projects
        for proj in projects[:5]:
            proj.owner = user
            proj.save()

        # 5 projects shared with the user
        for proj in projects[5:10]:
            proj.shared_with_users.add(user)

        # 5 projects shared through one of the user's groups
        for proj in projects[10:15]:
            proj.shared_with_groups.add(rng.choice(groups))

        # 2 documents in each of 5 projects shared with the user
        for proj in projects[15:20]:
            for doc in proj.documents.order_by('pk')[:2]:
                doc.shared_with_users.add(user)

        # 2 documents in each of 5 projects shared through a group
        for proj in projects[20:25]:
            for doc in proj.documents.order_by('pk')[:2]:
                doc.shared_with_groups.add(rng.choice(groups))

        cls.user = user

    def test_projects_visible(self):
        # a shared document makes its project readable too
        self.assertEqual(Project.objects.for_user_read(self.user).count(), 25)

    def test_documents_visible(self):
        whole_projects = 15 * self.DOCS_PER_PROJECT
        self.assertEqual(Document.objects.for_user(self.user).count(),
                         whole_projects + 5 * 2 + 5 * 2)
        # no duplicates from the joins
        self.assertEqual(len(set(Document.objects.for_user(self.user).values_list('pk', flat=True))),
                         Document.objects.for_user(self.user).count())


class SharedDocumentRightsTestCase(CoreFactoryTestCase):
    """What a document's collaborators can do through the API, whichever way
    it reached them, and what an unrelated user or an archived document gives."""

    def setUp(self):
        super().setUp()
        self.owner = self.factory.make_user()
        self.doc = self.factory.make_document(owner=self.owner, name='shared doc')
        self.part = self.factory.make_part(document=self.doc)

        self.direct = self.factory.make_user()
        self.doc.shared_with_users.add(self.direct)
        self.in_group = self.factory.make_user()
        self.doc.shared_with_groups.add(self.factory.make_group(users=[self.in_group]))
        self.in_project = self.factory.make_user()
        self.doc.project.shared_with_users.add(self.in_project)
        self.stranger = self.factory.make_user()

    def collaborators(self):
        return {'owner': self.owner, 'direct': self.direct,
                'group': self.in_group, 'project': self.in_project}

    def doc_uri(self):
        return reverse('api:document-detail', kwargs={'pk': self.doc.pk})

    def part_uri(self):
        return reverse('api:part-detail', kwargs={'document_pk': self.doc.pk, 'pk': self.part.pk})

    def test_collaborators_read_and_edit(self):
        for who, user in self.collaborators().items():
            with self.subTest(who=who):
                self.client.force_login(user)
                self.assertEqual(self.client.get(self.doc_uri()).status_code, 200)
                self.assertEqual(self.client.get(self.part_uri()).status_code, 200)
                resp = self.client.patch(self.doc_uri(), {'name': 'renamed by %s' % who},
                                         content_type='application/json')
                self.assertEqual(resp.status_code, 200, resp.content)
                self.doc.refresh_from_db()
                self.assertEqual(self.doc.name, 'renamed by %s' % who)

    def test_stranger_can_neither_read_nor_edit(self):
        self.client.force_login(self.stranger)
        self.assertEqual(self.client.get(self.doc_uri()).status_code, 404)
        self.assertEqual(self.client.get(self.part_uri()).status_code, 403)
        self.client.patch(self.doc_uri(), {'name': 'hijacked'}, content_type='application/json')
        self.client.patch(self.part_uri(), {'name': 'hijacked'}, content_type='application/json')
        self.doc.refresh_from_db()
        self.part.refresh_from_db()
        self.assertEqual(self.doc.name, 'shared doc')
        self.assertNotEqual(self.part.name, 'hijacked')
        self.assertNotIn(self.doc.pk, [d['pk'] for d in
                                       self.client.get(reverse('api:document-list')).json()['results']])

    def test_unsharing_removes_access(self):
        self.doc.shared_with_users.remove(self.direct)
        self.client.force_login(self.direct)
        self.assertEqual(self.client.get(self.doc_uri()).status_code, 404)

    def test_archived_document_is_hidden_from_everyone(self):
        self.doc.workflow_state = Document.WORKFLOW_STATE_ARCHIVED
        self.doc.save()
        for who, user in self.collaborators().items():
            with self.subTest(who=who):
                self.client.force_login(user)
                self.assertEqual(self.client.get(self.doc_uri()).status_code, 404)


class LeaveProjectTestCase(CoreFactoryTestCase):
    """A user removes a shared project from the own list of projects."""

    def setUp(self):
        super().setUp()
        self.project = self.factory.make_project(name='shared')
        self.user = self.factory.make_user()
        self.other = self.factory.make_user()
        self.project.shared_with_users.add(self.user, self.other)
        self.user.legacy_mode = True  # only the legacy interface has the button
        self.user.save()
        self.client.force_login(self.user)

    def test_leave_project(self):
        url = reverse('delete-project-share')
        self.assertContains(self.client.get(reverse('projects-list')), f'action="{url}"')
        response = self.client.post(url, {'project': self.project.pk})
        self.assertRedirects(response, reverse('projects-list'))
        self.assertEqual(list(self.project.shared_with_users.all()), [self.other])

    def test_project_named_like_the_url(self):
        project = self.factory.make_project(name='delete_share', owner=self.user)
        self.assertEqual(project.slug, 'delete_share')
        response = self.client.get(reverse('project-dashboard', kwargs={'slug': project.slug}))
        self.assertEqual(response.status_code, 200)
