import os
from contextlib import ExitStack
from unittest.mock import MagicMock, patch

from django.conf import settings
from django.contrib.auth.models import Permission
from django.core.files.base import ContentFile
from django.urls import reverse

from core.forms import RecTrainForm, SegmentForm, SegTrainForm, TranscribeForm
from core.models import OcrModel
from core.tasks import DidNotConverge, segtrain, train
from core.tests.factory import CoreFactoryTestCase


def write_model(paths, dest):
    with open(dest, 'wb') as file:
        file.write(b'model')


class TrainingFileMixin:
    """
    The file of a new model is written at the end of its training. The model
    must not refer to it before, because the training can fail or be killed.
    """

    def setUp(self):
        super().setUp()
        self.parts = [self.factory.make_part()]
        self.document = self.parts[0].document
        self.parts.append(self.factory.make_part(document=self.document))
        self.transcription = self.factory.make_transcription(document=self.document)
        self.factory.make_content(self.parts[0], amount=20, transcription=self.transcription)
        self.files_while_training = []

        stack = ExitStack()
        self.addCleanup(stack.close)
        for name in ('send_event', 'qualify_model', 'build_binary_dataset',
                     'recognition_training_classes', 'make_checkpoint_callback'):
            mock = stack.enter_context(patch(f'core.tasks.{name}'))
            if name == 'recognition_training_classes':
                mock.return_value = [MagicMock(__name__='mock') for _ in range(4)]
        stack.enter_context(patch('users.models.User.notify'))
        stack.enter_context(patch('core.tasks.convert_models', side_effect=write_model))
        self.trainer = stack.enter_context(patch('core.tasks.KrakenTrainer')).return_value
        self.trainer.checkpoint_callback.best_model_path = 'best.ckpt'
        self.trainer.checkpoint_callback.best_model_score = 0.9
        self.trainer.callbacks = []
        self.trainer.fit.side_effect = self.fit
        self.fit_segmentation = stack.enter_context(patch('core.tasks.fit_segmentation'))
        self.fit_segmentation.side_effect = self.fit
        stack.enter_context(patch('core.tasks.segmentation_parts', return_value=[]))

    def fit(self, *args, **kwargs):
        self.files_while_training.append(OcrModel.objects.get().file.name)
        return 'best.ckpt', 0.9

    def make_model(self):
        # nothing of this name is left in the name of the file
        return OcrModel.objects.create(
            name='דגם', owner=self.document.owner, job=self.job, file_size=0)

    def train(self, model):
        if self.job == OcrModel.MODEL_JOB_RECOGNIZE:
            train(transcription_pk=self.transcription.pk, model_pk=model.pk,
                  part_pks=[self.parts[0].pk], user_pk=self.document.owner.pk)
        else:
            segtrain(model_pk=model.pk, part_pks=[part.pk for part in self.parts],
                     document_pk=self.document.pk, user_pk=self.document.owner.pk)

    def test_file_is_set_after_the_training(self):
        model = self.make_model()
        self.train(model)
        self.assertEqual(self.files_while_training, [''])
        model.refresh_from_db()
        self.assertTrue(os.path.isfile(model.file.path), model.file.path)
        self.assertTrue(model.file.name.startswith('models/'), model.file.name)
        self.assertEqual(model.file_size, len(b'model'))
        self.assertFalse(model.training)

    def test_failed_training_leaves_no_file(self):
        self.trainer.fit.side_effect = self.fit_segmentation.side_effect = RuntimeError('failed')
        model = self.make_model()
        try:
            self.train(model)
        except RuntimeError:
            pass  # segtrain raises it again
        model.refresh_from_db()
        self.assertFalse(model.file)
        self.assertFalse(model.training)

    def test_training_an_existing_model_keeps_its_file(self):
        self.trainer.fit.side_effect = self.fit_segmentation.side_effect = RuntimeError('failed')
        model = self.make_model()
        model.file.save('base.safetensors', ContentFile(b'base'))
        name = model.file.name
        with patch('core.tasks.detect_model_architecture'):
            try:
                self.train(model)
            except RuntimeError:
                pass
        model.refresh_from_db()
        self.assertEqual(model.file.name, name)
        self.assertTrue(os.path.isfile(os.path.join(settings.MEDIA_ROOT, name)))

    def test_model_which_did_not_converge_stays_deleted(self):
        self.trainer.fit.side_effect = self.fit_segmentation.side_effect = DidNotConverge
        self.train(self.make_model())
        self.assertFalse(OcrModel.objects.exists())


class RecognitionTrainingFileTestCase(TrainingFileMixin, CoreFactoryTestCase):
    job = OcrModel.MODEL_JOB_RECOGNIZE


class SegmentationTrainingFileTestCase(TrainingFileMixin, CoreFactoryTestCase):
    job = OcrModel.MODEL_JOB_SEGMENT


class ModelWithoutFileTestCase(CoreFactoryTestCase):
    """A model without a file cannot be selected."""

    def setUp(self):
        super().setUp()
        self.part = self.factory.make_part()
        self.document = self.part.document
        self.user = self.document.owner
        self.transcription = self.factory.make_transcription(document=self.document)
        self.user.user_permissions.add(Permission.objects.get(codename='can_train'))
        self.client.force_login(self.user)

    def make_models(self, job):
        return [OcrModel.objects.create(name='model', owner=self.user, job=job,
                                        file_size=0, file=file)
                for file in ('models/complete/model.safetensors', '', None)]

    def test_forms(self):
        for form_class, job in ((SegmentForm, OcrModel.MODEL_JOB_SEGMENT),
                                (SegTrainForm, OcrModel.MODEL_JOB_SEGMENT),
                                (TranscribeForm, OcrModel.MODEL_JOB_RECOGNIZE),
                                (RecTrainForm, OcrModel.MODEL_JOB_RECOGNIZE)):
            with self.subTest(form_class.__name__):
                OcrModel.objects.all().delete()
                complete = self.make_models(job)[0]
                form = form_class(document=self.document, user=self.user)
                self.assertEqual(list(form.fields['model'].queryset), [complete])

    # no task must be started, even if the test fails
    @patch('core.tasks.forced_align.delay')
    @patch('api.serializers.transcribe')
    @patch('api.serializers.train')
    @patch('api.serializers.segtrain')
    @patch('api.serializers.segment')
    def test_api(self, *tasks):
        parts = [self.part.pk, self.factory.make_part(document=self.document).pk]
        for action, job in (('segment', OcrModel.MODEL_JOB_SEGMENT),
                            ('segtrain', OcrModel.MODEL_JOB_SEGMENT),
                            ('transcribe', OcrModel.MODEL_JOB_RECOGNIZE),
                            ('train', OcrModel.MODEL_JOB_RECOGNIZE),
                            ('forced-align', OcrModel.MODEL_JOB_RECOGNIZE)):
            with self.subTest(action):
                model = self.make_models(job)[1]
                response = self.client.post(
                    reverse(f'api:document-{action}', kwargs={'pk': self.document.pk}),
                    data={'parts': parts, 'model': model.pk, 'override': True,
                          'transcription': self.transcription.pk},
                    content_type='application/json')
                self.assertEqual(response.status_code, 400, response.content)
                self.assertIn('model', response.content.decode())
