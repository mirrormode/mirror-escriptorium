from importlib import import_module

from django.apps import apps
from django.test import TestCase

from core.models import Script

migration = import_module('core.migrations.0088_rtl_scripts_text_direction')


class RtlScriptsMigrationTestCase(TestCase):
    def test_sets_rtl_scripts_left_at_the_default(self):
        Script.objects.create(iso_code='Aran', name='Arabic (Nastaliq variant)')
        Script.objects.create(iso_code='Syre', name='Syriac (Estrangelo variant)',
                              text_direction='vertical-rl')
        Script.objects.create(iso_code='Latn', name='Latin')

        migration.set_rtl(apps, None)

        directions = dict(Script.objects.values_list('iso_code', 'text_direction'))
        self.assertEqual(directions['Aran'], 'horizontal-rl')
        # a direction set by hand is kept
        self.assertEqual(directions['Syre'], 'vertical-rl')
        self.assertEqual(directions['Latn'], 'horizontal-lr')
