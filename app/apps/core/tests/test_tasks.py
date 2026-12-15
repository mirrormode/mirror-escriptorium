import json
import os
from unittest.mock import Mock, patch

from django.conf import settings
from django.contrib.auth.models import Permission
from django.urls import reverse

from core.models import Document, OcrModel
from core.tasks import (
    FrontendFeedback,
    align,
    detect_model_architecture,
    qualify_model,
    train,
)
from core.tests.factory import CoreFactoryTestCase

# DO NOT REMOVE THIS IMPORT, it will break a lot of tests
# It is used to trigger Celery signals when running tests
from reporting.tasks import end_task_reporting  # noqa F401
from reporting.tasks import start_task_reporting  # noqa F401


class TasksTestCase(CoreFactoryTestCase):
    def makeTranscriptionContent(self):
        self.part = self.factory.make_part()
        self.factory.make_part(document=self.part.document)
        self.factory.make_part(document=self.part.document)
        self.transcription = self.factory.make_transcription(document=self.part.document)
        self.factory.make_content(self.part, transcription=self.transcription)

    def grant_training(self, user):
        user.user_permissions.add(
            Permission.objects.get(content_type__app_label='core', codename='can_train'))

    def process(self, document, **data):
        uri = reverse('document-parts-process', kwargs={'pk': document.pk})
        return self.client.post(uri, {'document': document.pk, **data})

    @patch('core.models.DocumentPart.task')
    def test_process_segment(self, part_task):
        self.part = self.factory.make_part()
        self.client.force_login(self.part.document.owner)
        response = self.process(self.part.document,
                                task='segment',
                                parts=[str(self.part.pk)],
                                segmentation_steps='lines')
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json(), {'status': 'ok'})
        args, kwargs = part_task.call_args
        self.assertEqual(args, ('segment',))
        self.assertEqual(kwargs['steps'], 'lines')
        self.assertIsNone(kwargs['model_pk'])  # the default model

    @patch('core.models.DocumentPart.task')
    def test_process_transcribe_creates_a_layer(self, part_task):
        self.makeTranscriptionContent()
        document = self.part.document
        model = self.factory.make_model(document, job=OcrModel.MODEL_JOB_RECOGNIZE)
        self.client.force_login(document.owner)
        response = self.process(document,
                                task='transcribe',
                                parts=[str(part.pk) for part in document.parts.all()],
                                model=model.pk)
        self.assertEqual(response.status_code, 200, response.content)
        layer = document.transcriptions.get(name='kraken:' + model.name)
        self.assertEqual(part_task.call_count, 3)
        args, kwargs = part_task.call_args
        self.assertEqual(args, ('transcribe',))
        self.assertEqual(kwargs['model_pk'], model.pk)
        self.assertEqual(kwargs['transcription_pk'], layer.pk)

    @patch('core.models.DocumentPart.task')
    def test_process_transcribe_needs_a_model(self, part_task):
        self.makeTranscriptionContent()
        self.client.force_login(self.part.document.owner)
        response = self.process(self.part.document,
                                task='transcribe',
                                parts=[str(self.part.pk)])
        self.assertEqual(response.status_code, 400)
        self.assertFalse(part_task.called)

    @patch('core.models.OcrModel.train')
    def test_train_new_transcription_model(self, model_train):
        self.makeTranscriptionContent()
        document = self.part.document
        self.grant_training(document.owner)
        self.client.force_login(document.owner)
        response = self.process(document,
                                task='train',
                                transcription=self.transcription.pk,
                                parts=[str(part.pk) for part in document.parts.all()],
                                model_name='new_test_model')
        self.assertEqual(response.status_code, 200, response.content)
        model = OcrModel.objects.get(name='new_test_model')
        self.assertEqual(model.job, OcrModel.MODEL_JOB_RECOGNIZE)
        self.assertEqual(model.owner, document.owner)
        self.assertEqual(model_train.call_args.args[1], self.transcription)

    @patch('core.models.OcrModel.train')
    def test_train_from_existing_transcription_model_clones_it(self, model_train):
        self.makeTranscriptionContent()
        document = self.part.document
        model = self.factory.make_model(document, job=OcrModel.MODEL_JOB_RECOGNIZE)
        self.grant_training(document.owner)
        self.client.force_login(document.owner)
        response = self.process(document,
                                task='train',
                                transcription=self.transcription.pk,
                                parts=[str(part.pk) for part in document.parts.all()],
                                model=model.pk,
                                model_name='retrained')
        self.assertEqual(response.status_code, 200, response.content)
        self.assertTrue(OcrModel.objects.filter(pk=model.pk).exists())
        OcrModel.objects.get(name='retrained', job=OcrModel.MODEL_JOB_RECOGNIZE)
        self.assertTrue(model_train.called)

    @patch('core.models.OcrModel.segtrain')
    def test_train_new_segmentation_model(self, model_segtrain):
        self.part = self.factory.make_part()
        part2 = self.factory.make_part(document=self.part.document)
        document = self.part.document
        self.grant_training(document.owner)
        self.client.force_login(document.owner)
        response = self.process(document,
                                task='segtrain',
                                parts=[str(self.part.pk), str(part2.pk)],
                                model_name='new_seg_model')
        self.assertEqual(response.status_code, 200, response.content)
        model = OcrModel.objects.get(name='new_seg_model')
        self.assertEqual(model.job, OcrModel.MODEL_JOB_SEGMENT)
        self.assertEqual(model_segtrain.call_args.args[0], document)

    @patch('core.models.OcrModel.segtrain')
    def test_segtrain_needs_two_images(self, model_segtrain):
        self.part = self.factory.make_part()
        self.grant_training(self.part.document.owner)
        self.client.force_login(self.part.document.owner)
        response = self.process(self.part.document,
                                task='segtrain',
                                parts=[str(self.part.pk)],
                                model_name='new_seg_model')
        self.assertEqual(response.status_code, 400)
        self.assertFalse(model_segtrain.called)
        self.assertFalse(OcrModel.objects.exists())

    @patch('core.tasks.send_event')
    @patch('core.tasks.build_binary_dataset', side_effect=AssertionError('the training started'))
    @patch('users.models.User.notify')
    def test_train_on_too_few_lines_says_why(self, notify, build_dataset, send_event):
        part = self.factory.make_part()
        transcription = self.factory.make_transcription(document=part.document)
        self.factory.make_content(part, amount=9, transcription=transcription)
        model = OcrModel.objects.create(name='too-few-lines', owner=part.document.owner,
                                        job=OcrModel.MODEL_JOB_RECOGNIZE, file_size=0)
        train(transcription_pk=transcription.pk, model_pk=model.pk,
              part_pks=[part.pk], user_pk=part.document.owner.pk)
        self.assertFalse(build_dataset.called)
        message = notify.call_args.args[0]
        self.assertIn('at least 10 transcribed lines, it got 9', message)
        model.refresh_from_db()
        self.assertFalse(model.training)

    @patch('core.tasks.send_event')
    def test_training_again_after_the_first_epoch(self, send_event):
        # a training which was stopped after its first epoch and is started
        # again stores the same version a second time
        document = self.factory.make_document()
        model = OcrModel.objects.create(name='again', owner=document.owner,
                                        job=OcrModel.MODEL_JOB_RECOGNIZE, file_size=0)
        model_dir = os.path.join(settings.MEDIA_ROOT, 'models', 'again')

        def train_epochs(*accuracies):
            callback = FrontendFeedback(model, model_dir, document.pk)
            for epoch, accuracy in enumerate(accuracies):
                callback.on_train_epoch_end(
                    Mock(current_epoch=epoch, logged_metrics={'val_accuracy': accuracy}), None)

        train_epochs(0.0)
        train_epochs(0.0, 0.5)

        model.refresh_from_db()
        self.assertEqual([version['data']['file'] for version in model.versions],
                         ['models/again/checkpoint_epoch=1.ckpt',
                          'models/again/checkpoint_epoch=0.ckpt'])
        self.assertEqual(model.training_epoch, 1)
        self.assertEqual(model.training_accuracy, 0.5)
        # the user interface is informed about each epoch
        self.assertEqual([call.args[3]['epoch'] for call in send_event.call_args_list], [0, 0, 1])

    def test_align_task(self):
        """Unit tests for document alignment task"""
        # should log error on bad DocumentPart PK
        try:
            # ensure document with this pk actually does not exist
            Document.objects.get(pk=123456789).delete()
        except Document.DoesNotExist:
            pass
        with self.assertLogs('core.tasks') as mock_log:
            align.delay(document_pk=123456789)
            self.assertEqual(mock_log.output, ["ERROR:core.tasks:Trying to align text on non-existent Document: 123456789"])

        with patch("core.tasks.apps") as apps_mock:
            # should call apps.get_model and Document.objects.get
            align.delay(document_pk=1)
            apps_mock.get_model.assert_called_with('core', 'Document')
            apps_mock.get_model.return_value.objects.get.assert_called_with(pk=1)

            with patch("core.tasks.get_user_model") as get_user_model_mock:
                # should call User.objects.get
                align.delay(document_pk=1, user_pk=2)
                get_user_model_mock.assert_called()
                get_user_model_mock.return_value.objects.get.assert_called_with(pk=2)

                # should call part.align with transcription, witness pks (and default no parts [], n-gram of 4, merge=False)
                align.delay(document_pk=1, user_pk=2, transcription_pk=3, witness_pk=4)
                doc = apps_mock.get_model.return_value.objects.get.return_value
                doc.align.assert_called_with([], 3, 4, 25, 0, False, True, 0.8, ["Orphan", "Undefined"], None, 20, 600, False)

                # should call part.align with set n-gram value
                align.delay(document_pk=1, user_pk=2, transcription_pk=3, witness_pk=4, n_gram=2)
                doc.align.assert_called_with([], 3, 4, 2, 0, False, True, 0.8, ["Orphan", "Undefined"], None, 20, 600, False)

                # should call part.align with set parts
                align.delay(document_pk=1, part_pks=[1], user_pk=2, transcription_pk=3, witness_pk=4, n_gram=2)
                doc.align.assert_called_with([1], 3, 4, 2, 0, False, True, 0.8, ["Orphan", "Undefined"], None, 20, 600, False)

                # when part.align raises an exception:
                doc.align.side_effect = Exception
                # should notify the user about the exception, set the workflow state
                # back to transcribing, log the exception, and raise the exception
                with self.assertLogs('core.tasks') as mock_log:
                    with self.assertRaises(Exception):
                        align.delay(document_pk=1, part_pks=[1], user_pk=2, transcription_pk=3, witness_pk=4)
                    user = get_user_model_mock.return_value.objects.get.return_value
                    user.notify.assert_called()
                    apps_mock.get_model.assert_called_with('core', 'DocumentPart')
                    apps_mock.get_model.return_value.objects.filter.assert_called_with(pk__in=[1])
                    parts = apps_mock.get_model.return_value.objects.filter.return_value
                    apps_mock.get_model.return_value.objects.bulk_update.assert_called_with(parts, ["workflow_state"])
                    self.assertEqual(mock_log.output[0][:17], "ERROR:core.tasks:")


def make_safetensors_file(path, kraken_meta):
    """Writes a minimal safetensors file at `path` with the given kraken_meta dict as metadata."""
    import torch
    from safetensors.torch import save_file
    os.makedirs(os.path.dirname(path), exist_ok=True)
    save_file({'weight': torch.zeros(2, 2)}, path, metadata={'kraken_meta': json.dumps(kraken_meta)})


class QualifyModelTestCase(CoreFactoryTestCase):
    def setUp(self):
        super().setUp()
        self.document = self.factory.make_document()

    def make_ocr_model(self, filename, kraken_meta=None):
        model = OcrModel.objects.create(
            name=filename, owner=self.document.owner,
            job=OcrModel.MODEL_JOB_SEGMENT, file_size=0)
        modeldir = os.path.join(settings.MEDIA_ROOT, os.path.split(
            model.file.field.upload_to(model, filename))[0])
        modelpath = os.path.join(modeldir, filename)
        if kraken_meta is not None:
            make_safetensors_file(modelpath, kraken_meta)
        else:
            os.makedirs(modeldir, exist_ok=True)
            with open(modelpath, 'wb') as f:
                f.write(b'not a safetensors file')
        relative_path = os.path.relpath(modelpath, settings.MEDIA_ROOT)
        model.file = relative_path
        model.save()
        return model

    def test_detect_model_architecture_dfine(self):
        model = self.make_ocr_model('dfine.safetensors', {'model': {'_model': 'DFINEModel'}})
        self.assertEqual(detect_model_architecture(model.file.path), 'DFINEModel')

    def test_detect_model_architecture_no_kraken_meta(self):
        model = self.make_ocr_model('nometa.safetensors', {})
        self.assertIsNone(detect_model_architecture(model.file.path))

    def test_detect_model_architecture_invalid_file(self):
        model = self.make_ocr_model('legacy.mlmodel', kraken_meta=None)
        self.assertIsNone(detect_model_architecture(model.file.path))

    def test_qualify_model_sets_architecture(self):
        model = self.make_ocr_model('dfine.safetensors', {'model': {'_model': 'DFINEModel'}})
        self.assertIsNone(model.architecture)
        qualify_model.delay(model.pk)
        model.refresh_from_db()
        self.assertEqual(model.architecture, 'DFINEModel')

    def test_qualify_model_non_gpu_architecture(self):
        model = self.make_ocr_model('legacy.mlmodel', kraken_meta=None)
        qualify_model.delay(model.pk)
        model.refresh_from_db()
        self.assertIsNone(model.architecture)

    def test_qualify_model_missing_model_does_not_raise(self):
        # should silently no-op when the OcrModel no longer exists
        qualify_model.delay(999999999)
