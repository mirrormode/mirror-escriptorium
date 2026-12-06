"""Create the users and the small document the end-to-end tests start from.

Only runs with escriptorium.e2e_settings: it creates accounts with a known
password. Safe to run again: what exists already is kept.
"""
import json
from io import BytesIO

from django.conf import settings
from django.contrib.auth.models import Permission
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from PIL import Image, ImageDraw

from core.models import (
    Block,
    Document,
    DocumentPart,
    Line,
    LineTranscription,
    Project,
    Transcription,
)
from users.models import User

PASSWORD = 'e2e-password'

USERS = {
    # the document's owner, allowed to train models
    'owner': {'username': 'e2e-owner'},
    # the document is shared with them
    'collaborator': {'username': 'e2e-collaborator'},
    # the project is shared with them; they use the legacy interface
    'legacy': {'username': 'e2e-legacy', 'legacy_mode': True},
    # no access to anything
    'stranger': {'username': 'e2e-stranger'},
    # staff pages (instance status, quotas leaderboard)
    'staff': {'username': 'e2e-staff', 'is_staff': True, 'is_superuser': True},
}

PAGES = [
    ['In principio erat verbum', 'et verbum erat apud Deum', 'et Deus erat verbum'],
    ['Hoc erat in principio', 'apud Deum omnia per ipsum', 'facta sunt et sine ipso'],
]

# page geometry: three lines of "ink" on a light background, small enough
# for the segmentation to run on a CPU in a few seconds
WIDTH, HEIGHT = 1000, 600
LINE_X = (100, 900)
LINE_Y = (180, 300, 420)


def page_image(index):
    image = Image.new('L', (WIDTH, HEIGHT), 235)
    draw = ImageDraw.Draw(image)
    for y in LINE_Y:
        # one dark bar per word, sitting on the baseline
        x = LINE_X[0]
        while x < LINE_X[1] - 60:
            width = 40 + (x * 7 + index * 13) % 80
            draw.rectangle([x, y - 40, min(x + width, LINE_X[1]), y], fill=30)
            x += width + 25
    buffer = BytesIO()
    image.save(buffer, 'png')
    return buffer.getvalue()


class Command(BaseCommand):
    help = __doc__

    def add_arguments(self, parser):
        parser.add_argument('--output', help='write the ids of what was created to this JSON file')

    @transaction.atomic
    def handle(self, *args, **options):
        if not getattr(settings, 'E2E', False):
            raise CommandError('e2e_seed creates accounts with a known password: '
                               'it only runs with DJANGO_SETTINGS_MODULE=escriptorium.e2e_settings')

        users = {}
        for role, attrs in USERS.items():
            user, created = User.objects.get_or_create(
                username=attrs['username'],
                defaults=dict(attrs, email='%s@example.com' % attrs['username']))
            if created:
                user.set_password(PASSWORD)
                user.save()
            users[role] = user
        users['owner'].user_permissions.add(
            Permission.objects.get(content_type__app_label='core', codename='can_train'))

        owner = users['owner']
        project, _ = Project.objects.get_or_create(
            slug='e2e-project', defaults={'name': 'E2E project', 'owner': owner})
        document, created = Document.objects.get_or_create(
            name='E2E document', project=project, defaults={'owner': owner})
        if created:
            document.shared_with_users.add(users['collaborator'])
            project.shared_with_users.add(users['legacy'])
            self.add_pages(document)

        seed = {
            'password': PASSWORD,
            'users': {role: user.username for role, user in users.items()},
            'project': {'pk': project.pk, 'slug': project.slug},
            'document': {
                'pk': document.pk,
                'parts': list(document.parts.order_by('order').values_list('pk', flat=True)),
                'transcription': Transcription.objects.get(document=document,
                                                           name='E2E transcription').pk,
            },
        }
        if options['output']:
            with open(options['output'], 'w') as fh:
                json.dump(seed, fh, indent=2)
        self.stdout.write(json.dumps(seed))

    def add_pages(self, document):
        transcription = Transcription.objects.create(document=document, name='E2E transcription')
        for index, texts in enumerate(PAGES):
            content = page_image(index)
            part = DocumentPart(document=document, name='Page %d' % (index + 1),
                                original_filename='page%d.png' % (index + 1))
            part.image.save('page%d.png' % (index + 1), ContentFile(content), save=False)
            part.image_file_size = len(content)
            part.workflow_state = DocumentPart.WORKFLOW_STATE_TRANSCRIBING
            part.save()

            block = Block.objects.create(
                document_part=part,
                box=[[LINE_X[0] - 20, LINE_Y[0] - 70], [LINE_X[1] + 20, LINE_Y[0] - 70],
                     [LINE_X[1] + 20, LINE_Y[-1] + 30], [LINE_X[0] - 20, LINE_Y[-1] + 30]])
            for order, (y, text) in enumerate(zip(LINE_Y, texts)):
                line = Line.objects.create(
                    document_part=part, block=block, order=order,
                    baseline=[[LINE_X[0], y], [LINE_X[1], y]],
                    mask=[[LINE_X[0], y - 50], [LINE_X[1], y - 50],
                          [LINE_X[1], y + 10], [LINE_X[0], y + 10]])
                LineTranscription.objects.create(transcription=transcription, line=line,
                                                 content=text)
