from django.test import SimpleTestCase

from core.forms import FindAndReplaceForm


class FindAndReplaceFormTestCase(SimpleTestCase):
    def test_replacement_keeps_leading_and_trailing_spaces(self):
        field = FindAndReplaceForm.base_fields['replacement']
        self.assertEqual(field.clean(' and '), ' and ')
        self.assertEqual(field.clean(' '), ' ')
