from django.test import SimpleTestCase

from imports.parsers import custom_structure_type


class CustomStructureTypeTestCase(SimpleTestCase):
    def test_type_followed_by_other_properties(self):
        custom = ("readingOrder {index:0;} structure {type:heading;} "
                  "textStyle {fontFamily:Arial; bold:true;}")
        self.assertEqual(custom_structure_type(custom), 'heading')

    def test_type_without_trailing_semicolon(self):
        self.assertEqual(custom_structure_type('structure {type:paragraph}'), 'paragraph')

    def test_type_with_spaces(self):
        self.assertEqual(custom_structure_type('structure { type: main text; }'), 'main text')

    def test_type_after_another_structure_property(self):
        self.assertEqual(custom_structure_type('structure {id:r1; type:footnote;}'), 'footnote')

    def test_no_type(self):
        self.assertIsNone(custom_structure_type('readingOrder {index:0;}'))
        self.assertIsNone(custom_structure_type('structure {id:r1;} other {type:x;}'))
