from types import SimpleNamespace
from unittest.mock import patch

from django.urls import reverse

from core.models import Block, DocumentPart, InstanceSettings, Line, OcrModel
from core.tests.factory import CoreFactoryTestCase
from reporting.models import TaskReport

BOX = [[10, 10], [300, 10], [300, 100], [10, 100]]


class TranscribeUnsegmentedTestCase(CoreFactoryTestCase):
    """
    A transcription first segments the pages which are not segmented yet, and
    only those. Celery tasks run eagerly; kraken is replaced by a segmenter
    which finds one region with one line, and by an empty transcription.
    """

    def setUp(self):
        super().setUp()
        self.user = self.factory.make_user()
        self.document = self.factory.make_document(owner=self.user)
        self.part = self.make_part()
        self.transcription = self.factory.make_transcription(document=self.document)
        # only a model with a file can transcribe; kraken is replaced, so the
        # file needn't exist
        self.model = OcrModel.objects.create(
            name='rec', owner=self.user, job=OcrModel.MODEL_JOB_RECOGNIZE,
            file='models/rec/rec.safetensors', file_size=0)
        self.client.force_login(self.user)

        patcher = patch('core.models.SegmentationTaskModel')
        self.load_segmenter = patcher.start().load_model
        self.addCleanup(patcher.stop)
        self.load_segmenter.return_value.predict.return_value = SimpleNamespace(
            type='baselines',
            regions={'text': [SimpleNamespace(boundary=BOX)]},
            lines=[SimpleNamespace(baseline=[[20, 50], [290, 50]], boundary=BOX, tags=None)])

        # the number of lines each page has when its transcription starts
        self.transcribed = {}

        def transcribe(part, *args, **kwargs):
            self.transcribed[part.pk] = part.lines.count()

        patcher = patch.object(DocumentPart, 'transcribe', autospec=True, side_effect=transcribe)
        patcher.start()
        self.addCleanup(patcher.stop)

    def make_part(self, state=DocumentPart.WORKFLOW_STATE_CONVERTED):
        return self.factory.make_part(document=self.document, workflow_state=state)

    def transcribe_legacy(self, *parts):
        return self.client.post(
            reverse('document-parts-process', kwargs={'pk': self.document.pk}),
            {'document': self.document.pk, 'task': 'transcribe',
             'parts': [part.pk for part in parts],
             'model': self.model.pk, 'transcription': self.transcription.pk})

    def transcribe_api(self, *parts):
        return self.client.post(
            reverse('api:document-transcribe', kwargs={'pk': self.document.pk}),
            {'parts': [part.pk for part in parts],
             'model': self.model.pk, 'transcription': self.transcription.pk},
            content_type='application/json')

    def reset_calls(self):
        self.transcribed.clear()
        self.load_segmenter.reset_mock()

    def test_unsegmented_page_is_segmented_first(self):
        for transcribe in (self.transcribe_legacy, self.transcribe_api):
            with self.subTest(transcribe.__name__):
                self.reset_calls()
                part = self.make_part()
                response = transcribe(part)
                self.assertEqual(response.status_code, 200, response.content)
                self.assertEqual(self.transcribed, {part.pk: 1})
                self.assertEqual(part.blocks.count(), 1)
                # the default model, not the one of the transcription
                self.load_segmenter.assert_called_once_with()

    def test_empty_segmented_page_is_left_alone(self):
        for transcribe in (self.transcribe_legacy, self.transcribe_api):
            with self.subTest(transcribe.__name__):
                self.reset_calls()
                part = self.make_part()
                part.segment(steps='both')
                part.lines.all().delete()
                part.blocks.all().delete()
                self.load_segmenter.reset_mock()
                transcribe(part)
                self.assertFalse(self.load_segmenter.called)
                self.assertEqual(self.transcribed, {part.pk: 0})

    def test_lines_without_segmentation_are_kept(self):
        # drawn by hand or imported: the state is still "converted"
        for transcribe in (self.transcribe_legacy, self.transcribe_api):
            with self.subTest(transcribe.__name__):
                self.reset_calls()
                part = self.make_part()
                line = Line.objects.create(document_part=part, baseline=[[0, 0], [9, 0]])
                transcribe(part)
                self.assertFalse(self.load_segmenter.called)
                self.assertEqual(part.lines.get(), line)

    def test_existing_regions_are_kept(self):
        for transcribe in (self.transcribe_legacy, self.transcribe_api):
            with self.subTest(transcribe.__name__):
                self.reset_calls()
                part = self.make_part()
                block = Block.objects.create(document_part=part, box=BOX)
                transcribe(part)
                self.assertEqual(part.blocks.get(), block)
                self.assertEqual(self.transcribed, {part.pk: 1})

    def test_regions_only_segmentation_still_needs_lines(self):
        self.part.segment(steps='regions')
        self.part.refresh_from_db()
        self.assertFalse(self.part.segmented)
        self.transcribe_api(self.part)
        self.assertEqual(self.transcribed, {self.part.pk: 1})

    def test_page_segmented_while_the_task_was_queued(self):
        tasks = self.part.task('transcribe', commit=False, user_pk=self.user.pk,
                               model_pk=self.model.pk, transcription_pk=self.transcription.pk)
        self.part.segment(steps='both')
        self.load_segmenter.reset_mock()
        for task in tasks:
            task.apply()
        self.assertFalse(self.load_segmenter.called)
        self.assertEqual(self.transcribed, {self.part.pk: 1})

    def test_api_batches(self):
        done = [self.make_part(DocumentPart.WORKFLOW_STATE_SEGMENTED) for _ in range(3)]
        todo = [self.part, self.make_part(), self.make_part()]
        settings = InstanceSettings.get_solo()
        for recognition, segmentation, segment_tasks, transcribe_tasks in (
                (2, 1, 3, 5), (1, -1, 3, 6), (-1, -1, 1, 2)):
            with self.subTest(recognition=recognition, segmentation=segmentation):
                settings.page_batch_recognition = recognition
                settings.page_batch_segmentation = segmentation
                settings.save()
                TaskReport.objects.all().delete()
                for part in todo:
                    part.lines.all().delete()
                self.document.parts.filter(pk__in=[part.pk for part in todo]).update(
                    workflow_state=DocumentPart.WORKFLOW_STATE_CONVERTED)
                self.transcribed.clear()
                self.transcribe_api(*done, *todo)
                self.assertEqual(self.transcribed,
                                 {**{part.pk: 0 for part in done}, **{part.pk: 1 for part in todo}})
                for method, count in (('segment', segment_tasks), ('transcribe', transcribe_tasks)):
                    reports = TaskReport.objects.filter(method=f'core.tasks.{method}')
                    self.assertEqual(reports.values('task_id').distinct().count(), count, method)
