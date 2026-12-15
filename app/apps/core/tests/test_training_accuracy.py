import tempfile
from unittest.mock import patch

import torch
from lightning.pytorch import LightningModule, Trainer
from torch.utils.data import DataLoader

from core.models import OcrModel
from core.tasks import FrontendFeedback, make_checkpoint_callback
from core.tests.factory import CoreFactoryTestCase


class FakeModel(LightningModule):
    """Logs the given metrics, one dictionary for each epoch."""

    def __init__(self, metrics):
        super().__init__()
        self.metrics = metrics
        self.layer = torch.nn.Linear(1, 1)

    def training_step(self, batch, batch_idx):
        return self.layer(batch).sum()

    def validation_step(self, batch, batch_idx):
        pass

    def on_validation_epoch_end(self):
        self.log_dict(self.metrics[self.current_epoch])

    def configure_optimizers(self):
        return torch.optim.SGD(self.parameters(), lr=0.1)


class TrainingAccuracyTestCase(CoreFactoryTestCase):
    """
    The accuracy of the epochs must be the one which is used to select the
    best epoch, because that one is the accuracy of the final model.
    """

    def train(self, *metrics):
        document = self.factory.make_document()
        model = OcrModel.objects.create(name='model', owner=document.owner,
                                        job=OcrModel.MODEL_JOB_SEGMENT, file_size=0)
        data = DataLoader(torch.ones(1, 1))
        with tempfile.TemporaryDirectory() as model_dir, patch('core.tasks.send_event') as send_event:
            checkpoint = make_checkpoint_callback(model_dir)
            trainer = Trainer(accelerator='cpu', max_epochs=len(metrics), logger=False,
                              num_sanity_val_steps=0, enable_progress_bar=False,
                              enable_model_summary=False, log_every_n_steps=1,
                              callbacks=[FrontendFeedback(model, model_dir, document.pk), checkpoint])
            trainer.fit(FakeModel(metrics), data, data)
        model.refresh_from_db()
        epochs = [version['data']['training_accuracy'] for version in reversed(model.versions)]
        self.assertEqual([call.args[3]['accuracy'] for call in send_event.call_args_list], epochs)
        return epochs, float(checkpoint.best_model_score)

    def test_segmentation(self):
        # most pixels are background, so the pixel accuracy is always high
        epochs, best = self.train(
            {'val_accuracy': 0.98, 'val_mean_iu': 0.25, 'val_metric': 0.25},
            {'val_accuracy': 0.97, 'val_mean_iu': 0.5, 'val_metric': 0.5})
        self.assertEqual(epochs, [0.25, 0.5])
        self.assertEqual(best, 0.5)

    def test_recognition(self):
        epochs, best = self.train({'val_accuracy': 0.75, 'val_metric': 0.75},
                                  {'val_accuracy': 0.5, 'val_metric': 0.5})
        self.assertEqual(epochs, [0.75, 0.5])
        self.assertEqual(best, 0.75)
