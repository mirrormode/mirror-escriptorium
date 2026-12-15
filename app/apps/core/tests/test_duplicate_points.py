from unittest.mock import patch

from django.test import SimpleTestCase
from django.urls import reverse

from core.baseline import remove_duplicate_points
from core.models import Line, OcrModel
from core.tasks import make_recognition_segmentation
from core.tests.factory import CoreFactoryTestCase

CLEAN = [[30, 100], [150, 102], [300, 100]]
DUPLICATES = [[30, 100], [30, 100], [150, 102], [150, 102], [150, 102], [300, 100], [300, 100]]
MASK = [[30, 70], [300, 70], [300, 120], [30, 120]]


class RemoveDuplicatePointsTestCase(SimpleTestCase):
    def test_consecutive_points(self):
        self.assertEqual(remove_duplicate_points(DUPLICATES), CLEAN)
        self.assertEqual(remove_duplicate_points([(1, 2), [1, 2], (3, 4)]), [(1, 2), (3, 4)])

    def test_unchanged(self):
        closed = [[0, 0], [5, 5], [0, 0]]  # the same point, but not consecutive
        for baseline in (None, [], CLEAN, closed, [[1, 1], [1, 1]]):
            with self.subTest(baseline):
                self.assertEqual(remove_duplicate_points(baseline), baseline)


class DuplicatePointsTestCase(CoreFactoryTestCase):
    def setUp(self):
        super().setUp()
        self.part = self.factory.make_part()
        self.document = self.part.document
        self.transcription = self.factory.make_transcription(document=self.document)
        self.client.force_login(self.document.owner)

    def url(self, name, **kwargs):
        return reverse(f'api:line-{name}', kwargs={
            'document_pk': self.document.pk, 'part_pk': self.part.pk, **kwargs})

    def make_stored_line(self):
        """A line which was saved before duplicate points were removed."""
        line = Line.objects.create(document_part=self.part, baseline=CLEAN, mask=MASK)
        Line.objects.filter(pk=line.pk).update(baseline=DUPLICATES)
        line.refresh_from_db()
        self.assertEqual(line.baseline, DUPLICATES)
        return line

    def test_create(self):
        response = self.client.post(
            self.url('list'), {'document_part': self.part.pk, 'baseline': DUPLICATES, 'mask': MASK},
            content_type='application/json')
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(response.json()['baseline'], CLEAN)
        self.assertEqual(self.part.lines.get().baseline, CLEAN)

    def test_bulk_create_and_update(self):
        response = self.client.post(
            self.url('bulk-create'), {'lines': [{'baseline': DUPLICATES, 'mask': MASK}]},
            content_type='application/json')
        self.assertEqual(response.status_code, 200, response.content)
        line = self.part.lines.get()
        self.assertEqual(line.baseline, CLEAN)
        response = self.client.put(
            self.url('bulk-update'), {'lines': [{'pk': line.pk, 'baseline': CLEAN[:2] + CLEAN[1:2]}]},
            content_type='application/json')
        self.assertEqual(response.status_code, 200, response.content)
        line.refresh_from_db()
        self.assertEqual(line.baseline, CLEAN[:2])

    def test_merge_lines_with_a_common_point(self):
        lines = [Line.objects.create(document_part=self.part, baseline=baseline, mask=MASK)
                 for baseline in (CLEAN[:2], CLEAN[1:])]
        response = self.client.post(self.url('merge'), {'lines': [line.pk for line in lines]},
                                    content_type='application/json')
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(self.part.lines.get().baseline, CLEAN)

    @patch('core.models.RecognitionTaskModel.load_model')
    def test_transcribe_stored_line(self, load_model):
        self.make_stored_line()
        predict = load_model.return_value.predict
        predict.return_value = []
        model = OcrModel(name='model', job=OcrModel.MODEL_JOB_RECOGNIZE, file='models/model.mlmodel')
        self.part.transcribe(model, self.transcription)
        line, = predict.call_args.kwargs['segmentation'].lines
        self.assertEqual([list(point) for point in line.baseline], CLEAN)

    def test_train_with_stored_line(self):
        line = self.make_stored_line()
        segmentation, = make_recognition_segmentation([
            {'image': 'a.png', 'baseline': line.baseline, 'mask': line.mask, 'content': 'text'}])
        self.assertEqual([list(point) for point in segmentation.lines[0].baseline], CLEAN)
