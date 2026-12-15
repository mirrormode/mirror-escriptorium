from unittest.mock import patch

from core.models import Document, DocumentPart
from core.tasks import align
from core.tests.factory import CoreFactoryTestCase
from reporting.models import TaskReport

QUEUED = TaskReport.WORKFLOW_STATE_QUEUED
STARTED = TaskReport.WORKFLOW_STATE_STARTED
ERROR = TaskReport.WORKFLOW_STATE_ERROR
DONE = TaskReport.WORKFLOW_STATE_DONE
CANCELED = TaskReport.WORKFLOW_STATE_CANCELED


class WorkflowStatusTestCase(CoreFactoryTestCase):
    """The status of the tasks of a page, as shown on the images page."""

    def setUp(self):
        super().setUp()
        self.part = self.factory.make_part(workflow_state=DocumentPart.WORKFLOW_STATE_SEGMENTED)

    def make_report(self, state, task='segment'):
        return TaskReport.objects.create(
            user=self.part.document.owner, document=self.part.document, document_part=self.part,
            label='test', method=f'core.tasks.{task}', workflow_state=state)

    def test_latest_report_wins(self):
        for states, status in (
                ([ERROR, DONE], 'done'),
                ([CANCELED, DONE], 'done'),
                ([ERROR, CANCELED, DONE], 'done'),
                ([DONE, ERROR], 'error'),
                ([DONE, CANCELED], 'canceled'),
                ([ERROR, QUEUED], 'pending'),
                ([ERROR, STARTED], 'ongoing')):
            with self.subTest(states=states):
                self.part.reports.all().delete()
                for state in states:
                    self.make_report(state)
                self.assertEqual(self.part.workflow['segment'], status)

    def test_updated_old_report_does_not_win(self):
        # without an explicit order, PostgreSQL returns an updated row last
        old = self.make_report(STARTED)
        self.make_report(STARTED)
        old.error('failed')
        self.assertEqual(self.part.workflow['segment'], 'ongoing')

    def test_tasks_are_independent(self):
        self.make_report(ERROR, 'transcribe')
        self.make_report(DONE, 'segment')
        workflow = self.part.workflow
        self.assertEqual(workflow['segment'], 'done')
        self.assertEqual(workflow['transcribe'], 'error')

    def test_failed_alignment_is_an_error(self):
        report = self.make_report(STARTED, 'align')
        with patch.object(Document, 'align', side_effect=RuntimeError('passim failed')):
            with self.assertRaises(RuntimeError):
                align.run(document_pk=self.part.document.pk, part_pks=[self.part.pk])
        report.refresh_from_db()
        self.assertEqual(report.workflow_state, ERROR)
        self.assertIn('passim failed', report.messages)
        self.assertEqual(self.part.workflow['align'], 'error')
