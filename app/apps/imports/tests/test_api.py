import os.path
from io import BytesIO
from unittest import mock
from zipfile import ZipFile

from django.contrib.sites.models import Site
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection, transaction
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from PIL import Image

from core.models import (
    Block,
    BlockType,
    Line,
    LineTranscription,
    LineType,
    Transcription,
)
from core.tests.factory import CoreFactoryTestCase
from imports.models import DocumentImport
from imports.parsers import AltoParser, IIIFManifestParser
from reporting.models import Download, TaskReport

# DO NOT REMOVE THIS IMPORT, it will break a lot of tests
# It is used to trigger Celery signals when running tests
from reporting.tasks import end_task_reporting  # noqa F401
from reporting.tasks import start_task_reporting  # noqa F401


class XmlImportTestCase(CoreFactoryTestCase):
    def setUp(self):
        super().setUp()
        self.document = self.factory.make_document()
        self.part1 = self.factory.make_part(name='part 1',
                                            document=self.document,
                                            original_filename='test1.png')
        self.part2 = self.factory.make_part(name='part 2',
                                            document=self.document,
                                            original_filename='test2.png')
        self.part3 = self.factory.make_part(name='part 3',
                                            document=self.document,
                                            original_filename='test3.png')
        self.client.force_login(self.document.owner)

        # don't download the schemas
        patcher = mock.patch('requests.get', return_value=mock.Mock(
            content=b'<schema xmlns="http://www.w3.org/2001/XMLSchema"/>', status_code=200))
        self.get_schema = patcher.start()
        self.addCleanup(patcher.stop)

    def test_alto_single_no_match(self):
        self.part1.original_filename = 'temp'
        self.part1.save()

        uri = reverse('api:document-imports', kwargs={'pk': self.document.pk})
        filename = 'test_single.alto'
        mock_path = os.path.join(os.path.dirname(__file__), 'mocks', filename)
        with open(mock_path, 'rb') as fh:
            with self.assertNumQueries(27):
                response = self.client.post(uri, {
                    'upload_file': SimpleUploadedFile(filename, fh.read())
                })
                # # Note: the ParseError is raised by the processing of the import,
                # not the validation!
                # # the error is sent via websocket so no need to catch it here
                self.assertEqual(response.status_code, 200)

        # failed, didn't create anything
        self.assertEqual(self.part1.blocks.count(), 0)
        self.assertEqual(self.part1.lines.count(), 0)

        # import was created since the form validated
        imp = DocumentImport.objects.first()
        self.assertTrue(imp.report.messages.startswith('No match found for file test_single'))

    def test_alto_invalid_xml(self):
        uri = reverse('api:document-imports', kwargs={'pk': self.document.pk})
        filename = 'test_invalid_alto.xml'
        mock_path = os.path.join(os.path.dirname(__file__), 'mocks', filename)
        with open(mock_path, 'rb') as fh:
            with self.assertNumQueries(6):
                response = self.client.post(uri, {
                    'upload_file': SimpleUploadedFile(filename, fh.read())
                })
                self.assertEqual(response.status_code, 400)

    def test_alto_single_bbox(self):
        uri = reverse('api:document-imports', kwargs={'pk': self.document.pk})
        filename = 'test_single.alto'
        mock_path = os.path.join(os.path.dirname(__file__), 'mocks', filename)
        with open(mock_path, 'rb') as fh:
            with self.assertNumQueries(63):
                response = self.client.post(uri, {
                    'upload_file': SimpleUploadedFile(filename, fh.read())
                })
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.content, b'{"status":"ok"}')

        self.assertEqual(DocumentImport.objects.count(), 1)
        imp = DocumentImport.objects.first()
        self.assertEqual(imp.error_message, None)
        self.assertEqual(imp.workflow_state, DocumentImport.WORKFLOW_STATE_DONE)
        self.assertEqual(self.part1.blocks.count(), 1)
        self.assertEqual(self.part1.blocks.first().box, [[0, 0], [850, 0], [850, 1083], [0, 1083]])
        self.assertEqual(self.part1.lines.count(), 3)
        self.assertEqual(self.part1.lines.first().box, [160, 771, 220, 771])
        self.assertEqual(self.part1.lines.first().transcriptions.first().content, 'This is a test')
        self.assertEqual(self.part2.blocks.count(), 0)
        self.assertEqual(self.part2.lines.count(), 0)

    def test_alto_without_schema_location(self):
        # the parser imports such a file with a warning: the upload must not refuse it
        uri = reverse('api:document-imports', kwargs={'pk': self.document.pk})
        filename = 'test_single.alto'
        mock_path = os.path.join(os.path.dirname(__file__), 'mocks', filename)
        with open(mock_path, 'rb') as fh:
            content = fh.read().replace(
                b'xsi:schemaLocation="http://www.loc.gov/standards/alto/ns-v4# '
                b'http://www.loc.gov/standards/alto/v4/alto-4-0.xsd"', b'')
        self.assertNotIn(b'schemaLocation', content)
        response = self.client.post(uri, {
            'upload_file': SimpleUploadedFile(filename, content)
        })
        self.assertEqual(response.status_code, 200, response.content)

        imp = DocumentImport.objects.get()
        self.assertEqual(imp.workflow_state, DocumentImport.WORKFLOW_STATE_DONE)
        self.assertIn('Cannot Find Schema location', imp.report.messages)
        self.assertEqual(self.part1.lines.count(), 3)

    def test_alto_single_baseline(self):
        uri = reverse('api:document-imports', kwargs={'pk': self.document.pk})
        filename = 'test_single_baselines.alto'
        mock_path = os.path.join(os.path.dirname(__file__), 'mocks', filename)
        with open(mock_path, 'rb') as fh:
            with self.assertNumQueries(47):
                response = self.client.post(uri, {
                    'upload_file': SimpleUploadedFile(filename, fh.read())
                })
                self.assertEqual(response.status_code, 200, response.content)
                self.assertEqual(response.content, b'{"status":"ok"}')

        self.assertEqual(DocumentImport.objects.count(), 1)
        imp = DocumentImport.objects.first()
        self.assertEqual(imp.error_message, None)
        self.assertEqual(imp.workflow_state, DocumentImport.WORKFLOW_STATE_DONE)
        self.assertEqual(self.part1.blocks.count(), 1)
        self.assertEqual(self.part1.blocks.first().box, [[0, 0], [850, 0], [850, 1083], [0, 1083]])
        self.assertEqual(self.part1.lines.count(), 1)
        line = self.part1.lines.first()
        self.assertEqual(line.baseline, [[160, 771], [170, 772], [190, 782], [220, 772]])
        self.assertEqual(line.mask, [[158, 770], [225, 770], [225, 750], [158, 750]])
        self.assertEqual(line.transcriptions.first().content, 'This is a test')

    def test_alto_multi(self):
        uri = reverse('api:document-imports', kwargs={'pk': self.document.pk})
        filename = 'test.zip'
        mock_path = os.path.join(os.path.dirname(__file__), 'mocks', filename)
        with open(mock_path, 'rb') as fh:
            with self.assertNumQueries(82):
                response = self.client.post(uri, {
                    'upload_file': SimpleUploadedFile(filename, fh.read())
                })
                self.assertEqual(response.content, b'{"status":"ok"}', response.content)
                self.assertEqual(response.status_code, 200)

        self.assertEqual(DocumentImport.objects.count(), 1)
        self.assertEqual(DocumentImport.objects.first().workflow_state,
                         DocumentImport.WORKFLOW_STATE_DONE)

        self.assertEqual(self.part1.blocks.count(), 1)
        self.assertEqual(self.part1.lines.count(), 3)
        self.assertEqual(self.part2.blocks.count(), 1)
        self.assertEqual(self.part2.lines.count(), 1)

    def test_alto_types(self):
        BlockType.objects.create(name="test_block_type", document=self.document)
        LineType.objects.create(name="test_line_type", document=self.document)
        uri = reverse('api:document-imports', kwargs={'pk': self.document.pk})
        filename = 'test_composedblock.alto'
        mock_path = os.path.join(os.path.dirname(__file__), 'mocks', filename)
        with open(mock_path, 'rb') as fh:
            with self.assertNumQueries(95):
                response = self.client.post(uri, {
                    'upload_file': SimpleUploadedFile(filename, fh.read())
                })
                self.assertEqual(response.content, b'{"status":"ok"}', response.content)
                self.assertEqual(response.status_code, 200)

        self.assertEqual(DocumentImport.objects.count(), 1)
        self.assertEqual(DocumentImport.objects.first().workflow_state,
                         DocumentImport.WORKFLOW_STATE_DONE)
        self.assertEqual(self.part1.blocks.count(), 3)

        # one of each created automatically
        self.assertEqual(self.document.block_types.count(), 2)
        self.assertEqual(self.document.line_types.count(), 2)

        self.assertEqual(self.part1.blocks.all()[0].typology, None)
        self.assertEqual(self.part1.blocks.all()[1].typology.name, 'test_block_type')
        self.assertEqual(self.part1.blocks.all()[2].typology.name, 'new_block_type')
        self.assertEqual(self.part1.lines.all()[0].typology, None)
        self.assertEqual(self.part1.lines.all()[1].typology.name, 'test_line_type')
        self.assertEqual(self.part1.lines.all()[2].typology.name, 'new_line_type')
        self.assertEqual(self.part1.lines.count(), 3)

    def test_schema_server_in_maintenance(self):
        # an HTML page with status 200, not encoded in UTF-8
        self.get_schema.return_value.content = '<html><body>réessayer<br/></body></html>'.encode('latin-1')
        mock_path = os.path.join(os.path.dirname(__file__), 'mocks', 'test_single_baselines.alto')
        with open(mock_path, 'rb') as fh:
            response = self.client.post(reverse('api:document-imports', kwargs={'pk': self.document.pk}), {
                'upload_file': SimpleUploadedFile('test_single_baselines.alto', fh.read())
            })
        self.get_schema.assert_called_once()
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(self.part1.lines.count(), 1)

    def test_alto_import_twice_dedups_types(self):
        # importing a file that introduces a new type ("new_block_type") twice
        # should not create a second BlockType row for that name.
        uri = reverse('api:document-imports', kwargs={'pk': self.document.pk})
        filename = 'test_composedblock.alto'
        mock_path = os.path.join(os.path.dirname(__file__), 'mocks', filename)

        for _ in range(2):
            with open(mock_path, 'rb') as fh:
                response = self.client.post(uri, {
                    'upload_file': SimpleUploadedFile(filename, fh.read())
                })
                self.assertEqual(response.status_code, 200)

        self.assertEqual(
            self.document.block_types.filter(name='new_block_type').count(), 1
        )
        self.assertEqual(
            self.document.line_types.filter(name='new_line_type').count(), 1
        )

    def test_resume(self):
        uri = reverse('api:document-imports', kwargs={'pk': self.document.pk})
        filename = 'test.zip'
        mock_path = os.path.join(os.path.dirname(__file__), 'mocks', filename)
        with open(mock_path, 'rb') as fh:
            with transaction.atomic():
                imp = DocumentImport.objects.create(
                    document=self.document,
                    started_by=self.document.owner,
                    import_file=SimpleUploadedFile(filename, fh.read()),
                    workflow_state=DocumentImport.WORKFLOW_STATE_ERROR,
                    processed=0)

        response = self.client.post(uri, {'resume_import': True})
        self.assertEqual(response.status_code, 200)
        imp.refresh_from_db()
        self.assertEqual(imp.workflow_state, imp.WORKFLOW_STATE_DONE)

    def test_name(self):
        trans = Transcription.objects.create(name=AltoParser.DEFAULT_NAME, document=self.document)
        b = Block.objects.create(document_part=self.part1, external_id="textblock_0",
                                 box=[[0, 0], [100, 100]])
        line = Line.objects.create(document_part=self.part1, block=b, external_id="line_0",
                                   baseline=((5, 5), (5, 10)),
                                   mask=((0, 0), (0, 10), (10, 0), (10, 10)))
        LineTranscription.objects.create(transcription=trans, line=line)

        uri = reverse('api:document-imports', kwargs={'pk': self.document.pk})
        filename = 'test_single.alto'
        mock_path = os.path.join(os.path.dirname(__file__), 'mocks', filename)
        with open(mock_path, 'rb') as fh:
            response = self.client.post(uri, {
                'name': AltoParser.DEFAULT_NAME,
                'upload_file': SimpleUploadedFile(filename, fh.read())
            })
            self.assertEqual(response.content, b'{"status":"ok"}')
            self.assertEqual(response.status_code, 200)
            self.assertEqual(self.document.transcriptions.count(), 2)  # manual and 'test import'
            self.assertEqual(self.part1.lines.count(), 3)

            fh.seek(0)
            response = self.client.post(uri, {
                'upload_file': SimpleUploadedFile(filename, fh.read())
            })
            self.assertEqual(response.content, b'{"status":"ok"}')
            self.assertEqual(response.status_code, 200)
            # we created a new transcription
            self.assertEqual(self.document.transcriptions.count(), 2)
            # still the same number of lines
            self.assertEqual(self.part1.lines.count(), 3)

    def test_override(self):
        trans = Transcription.objects.create(name=AltoParser.DEFAULT_NAME, document=self.document)
        b = Block.objects.create(document_part=self.part1, external_id="textblock_0",
                                 box=[[0, 0], [100, 100]])
        line = Line.objects.create(document_part=self.part1, block=b, external_id="line_0",
                                   baseline=((5, 5), (5, 10)),
                                   mask=((0, 0), (0, 10), (10, 0), (10, 10)))
        lt = LineTranscription.objects.create(transcription=trans, line=line, content="test history")

        # historic line without external_id
        b2 = Block.objects.create(document_part=self.part1, box=[[0, 0], [100, 100]])
        l2 = Line.objects.create(document_part=self.part1, block=b2, baseline=((10, 10), (50, 20)))
        LineTranscription.objects.create(transcription=trans, line=l2, content="test dummy")

        uri = reverse('api:document-imports', kwargs={'pk': self.document.pk})
        filename = 'test_single.alto'
        mock_path = os.path.join(os.path.dirname(__file__), 'mocks', filename)
        with open(mock_path, 'rb') as fh:
            response = self.client.post(uri, {
                'override': False,
                'upload_file': SimpleUploadedFile(filename, fh.read())
            })
            self.assertEqual(response.content, b'{"status":"ok"}')
            self.assertEqual(response.status_code, 200)
            self.assertEqual(self.part1.lines.count(), 4)  # 3 from import + 1 existing
            lt.refresh_from_db()

            self.assertEqual(len(lt.history), 1)
            self.assertEqual(lt.history[0].content, 'test history')

            fh.seek(0)
            response = self.client.post(uri, {
                'override': True,
                'upload_file': SimpleUploadedFile(filename, fh.read())
            })
            self.assertEqual(response.content, b'{"status":"ok"}')
            self.assertEqual(response.status_code, 200)
            # this time we erased the existing line
            self.assertEqual(self.part1.lines.count(), 3)

    def test_pagexml_single_no_match(self):
        self.part3.original_filename = 'temp'
        self.part3.save()

        uri = reverse('api:document-imports', kwargs={'pk': self.document.pk})
        filename = 'pagexml_test.xml'
        mock_path = os.path.join(os.path.dirname(__file__), 'mocks', filename)
        with open(mock_path, 'rb') as fh:
            with self.assertNumQueries(27):
                response = self.client.post(uri, {'upload_file': SimpleUploadedFile(filename,
                                                                                    fh.read())})
                # Note: the ParseError is raised by the processing of the import,
                # not the validation!
                # the error is sent via websocket so no need to catch it here
                self.assertEqual(response.status_code, 200)

        # failed, didn't create anything
        self.assertEqual(self.part3.blocks.count(), 0)
        self.assertEqual(self.part3.lines.count(), 0)
        # import was created since the form validated
        imp = DocumentImport.objects.first()
        self.assertTrue(imp.report.messages.startswith('No match found'))
        self.part3.original_filename = 'test3.png'
        self.part3.save()

    def test_parse_pagexml_single_file(self):
        trans = Transcription.objects.create(name="test import", document=self.document)
        block = Block.objects.create(document_part=self.part3, external_id="r2",
                                     box=[[0, 0], [100, 100]])
        line = Line.objects.create(document_part=self.part3, block=block, external_id="r2l1",
                                   baseline=((5, 5), (5, 10)),
                                   mask=((0, 0), (0, 10), (10, 0), (10, 10)))
        LineTranscription.objects.create(transcription=trans, line=line)

        uri = reverse('api:document-imports', kwargs={'pk': self.document.pk})
        filename = 'pagexml_test.xml'
        mock_path = os.path.join(os.path.dirname(__file__), 'mocks', filename)
        with open(mock_path, 'rb') as fh:
            response = self.client.post(uri, {
                'upload_file': SimpleUploadedFile(filename, fh.read())
            })
        self.assertEqual(response.content, b'{"status":"ok"}', response.content)
        self.assertEqual(response.status_code, 200)
        # we created a new transcription
        self.assertEqual(self.document.transcriptions.count(), 3)
        self.assertEqual(self.part3.lines.count(), 21)
        self.assertEqual(self.part3.blocks.count(), 2)

    def test_parse_transkribus_pagexml(self):

        trans = Transcription.objects.create(name="test import", document=self.document)
        block = Block.objects.create(document_part=self.part3, external_id="r2",
                                     box=[[0, 0], [100, 100]])
        line = Line.objects.create(document_part=self.part3,
                                   block=block,
                                   external_id="r2l1",
                                   baseline=((5, 5), (5, 10)),
                                   mask=((0, 0), (0, 10), (10, 0), (10, 10)))
        LineTranscription.objects.create(transcription=trans, line=line)

        uri = reverse('api:document-imports', kwargs={'pk': self.document.pk})
        filename = 'transkribus_test.xml'
        mock_path = os.path.join(os.path.dirname(__file__), 'mocks', filename)
        with open(mock_path, 'rb') as fh:
            response = self.client.post(uri, {
                'upload_file': SimpleUploadedFile(filename, fh.read())
            })
        self.assertEqual(response.content, b'{"status":"ok"}')
        self.assertEqual(response.status_code, 200)
        # we created a new transcription

        block.refresh_from_db()
        line.refresh_from_db()
        self.assertEqual(block.box, [[113, -29], [113, 1021], [697, 1021], [697, 29]])
        self.assertEqual(line.mask, [[150.3, 64], [0, 60], [425, 81], [460, 60], [616, 64], [621, 5]])
        self.assertEqual(line.baseline, [[155.0, 55.0], [180.0, 55.0], [0, 55.0], [231.3, 55.0]])

    def test_parse_pagexml_zipped_file(self):
        uri = reverse('api:document-imports', kwargs={'pk': self.document.pk})
        filename = 'test_pagexml.zip'
        mock_path = os.path.join(os.path.dirname(__file__), 'mocks', filename)
        with open(mock_path, 'rb') as fh:
            with self.assertNumQueries(419):  # there's a lot of lines in there
                response = self.client.post(uri, {
                    'upload_file': SimpleUploadedFile(filename, fh.read())
                })
                self.assertEqual(response.content, b'{"status":"ok"}', response.content)
                self.assertEqual(response.status_code, 200)

        self.assertEqual(DocumentImport.objects.count(), 1)
        self.assertEqual(DocumentImport.objects.first().workflow_state,
                         DocumentImport.WORKFLOW_STATE_DONE)
        self.assertEqual(self.part1.blocks.count(), 0)
        self.assertEqual(self.part1.lines.count(), 18)
        self.assertEqual(self.part2.blocks.count(), 0)
        self.assertEqual(self.part2.lines.count(), 57)
        self.assertEqual(self.part3.blocks.count(), 0)
        self.assertEqual(self.part3.lines.count(), 19)

    def test_pagexml_types(self):
        non_word_block_type = "test-non-word-block-type"
        word_block_type = 'heading'
        non_word_line_type = 'test-non-word_line_type'
        BlockType.objects.create(name=word_block_type, document=self.document)
        BlockType.objects.create(name=non_word_block_type, document=self.document)
        LineType.objects.create(name=non_word_line_type, document=self.document)

        uri = reverse('api:document-imports', kwargs={'pk': self.document.pk})
        filename = 'test_pagexml_types.xml'
        mock_path = os.path.join(os.path.dirname(__file__), 'mocks', filename)
        with open(mock_path, 'rb') as fh:
            with self.assertNumQueries(103):
                response = self.client.post(uri, {
                    'upload_file': SimpleUploadedFile(filename, fh.read())
                })
                self.assertEqual(response.content, b'{"status":"ok"}', response.content)
                self.assertEqual(response.status_code, 200)

        self.assertEqual(DocumentImport.objects.count(), 1)
        self.assertEqual(DocumentImport.objects.first().workflow_state,
                         DocumentImport.WORKFLOW_STATE_DONE)
        self.assertEqual(self.part1.blocks.count(), 4)

        # 1 of each created automatically
        self.assertEqual(self.document.block_types.count(), 3)
        self.assertEqual(self.document.line_types.count(), 2)

        self.assertEqual(self.part1.blocks.all()[0].typology, None)
        self.assertEqual(self.part1.blocks.all()[1].typology.name, non_word_block_type)
        self.assertEqual(self.part1.blocks.all()[2].typology.name, word_block_type)
        self.assertEqual(self.part1.blocks.all()[3].typology.name, 'new_block_type')  # created
        self.assertEqual(self.part1.lines.all()[0].typology, None)
        self.assertEqual(self.part1.lines.all()[1].typology.name, non_word_line_type)
        self.assertEqual(self.part1.lines.all()[2].typology.name, 'new_line_type')  # created
        self.assertEqual(self.part1.lines.count(), 3)

    def test_iiif(self):
        filename = 'iiif.json'
        mock_path = os.path.join(os.path.dirname(__file__), 'mocks', filename)
        with open(mock_path, 'rb') as fh:

            imp = DocumentImport(
                document=self.document,
                name='test',
                started_by=self.document.owner,
                report=TaskReport.objects.create(
                    user=self.document.owner,
                    label="Test import",
                    document=self.document,
                    method="imports.tasks.document_import",
                )
            )
            imp.import_file.save(
                'iiif_manifest.json',
                ContentFile(fh.read()))

            # we don't go through the form but we want to test json validation
            fh.seek(0)
            IIIFManifestParser(self.document, fh, imp.report).validate()

            imp.save()

        # mock images grabbing
        filename = 'test.png'
        mock_path = os.path.join(os.path.dirname(__file__), 'mocks', filename)
        with open(mock_path, 'rb') as fh:
            # mock the image grabbing
            mock_resp = mock.Mock(content=fh.read(), status_code=200)
            with mock.patch('requests.get', return_value=mock_resp), \
                    mock.patch('imports.fetch.resolve',
                               return_value=['93.184.216.34']):
                for part in imp.process():  # exhaust the generator
                    pass

        self.assertEqual(imp.workflow_state, imp.WORKFLOW_STATE_DONE)
        self.assertEqual(imp.processed, 5)

        # +2 from factory # change 7 by 8 i addedpart 3 manually
        self.assertEqual(self.document.parts.count(), 8)

    def test_cancel(self):
        # Note: not actually testing celery's revoke
        DocumentImport.objects.create(
            document=self.document,
            import_file=ContentFile('', name='doesntmatter.xml'),
            workflow_state=DocumentImport.WORKFLOW_STATE_STARTED,
            started_by=self.document.owner,
            processed=0)
        uri = reverse('api:document-cancel-import', kwargs={'pk': self.document.pk})
        response = self.client.post(uri)
        self.assertEqual(response.status_code, 200)

        # already canceled
        response = self.client.post(uri)
        self.assertEqual(response.status_code, 400)


class ImportEndpointTestCase(CoreFactoryTestCase):
    def setUp(self):
        super().setUp()
        self.doc = self.factory.make_document()
        self.user = self.doc.owner

        # don't depend on real DNS
        patcher = mock.patch('imports.fetch.resolve', return_value=['93.184.216.34'])
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_iiif(self):
        self.client.force_login(self.user)
        mock_iiif = os.path.join(os.path.dirname(__file__), 'mocks', 'iiif.json')

        # Note image grabbing get mocked with the same .json file but it doesn't matter
        with open(mock_iiif, 'rb') as fh:
            mock_resp = mock.Mock(content=fh.read(), status_code=200)
            with mock.patch('requests.get', return_value=mock_resp):
                with mock.patch('imports.parsers.ParserDocument.post_process_image'):
                    uri = reverse('api:import-list', kwargs={'document_pk': self.doc.pk})
                    resp = self.client.post(uri, {
                        'mode': 'iiif',
                        'iiif_uri': 'http://some.com/url/'})
                    self.assertEqual(resp.status_code, 201, resp.content)
                    self.assertEqual(DocumentImport.objects.count(), 1)
                    self.assertEqual(self.doc.parts.count(), 5)

    def test_mets_local(self):
        self.client.force_login(self.user)
        mock_mets = os.path.join(os.path.dirname(__file__), 'samples', 'simple_archive.zip')
        with open(mock_mets, 'rb') as fh:
            uri = reverse('api:import-list', kwargs={'document_pk': self.doc.pk})
            resp = self.client.post(uri, {
                'mode': 'mets',
                'mets_type': 'local',
                'upload_file': SimpleUploadedFile('arch.zip', fh.read())})

            self.assertEqual(resp.status_code, 201, resp.content)

            self.assertEqual(DocumentImport.objects.count(), 1)

            self.assertEqual(self.doc.metadatas.count(), 4)
            self.assertEqual(self.doc.parts.count(), 4)

    def test_mets_uri(self):
        self.client.force_login(self.user)

        mock_mets = os.path.join(os.path.dirname(__file__), 'samples', 'mets_with_images.xml')
        mock_xml = os.path.join(os.path.dirname(__file__), 'mocks', 'pagexml_test.xml')
        mock_image = os.path.join(os.path.dirname(__file__), 'mocks', 'test.png')

        with open(mock_mets, 'rb') as fh:
            mock_mets_resp = mock.Mock(content=fh.read(),
                                       status_code=200,
                                       headers={'content-type': 'text/xml'})
        with open(mock_xml, 'rb') as fh:
            mock_xml_resp = mock.Mock(content=fh.read(),
                                      status_code=200,
                                      headers={'content-type': 'text/xml'})
        with open(mock_image, 'rb') as fh:
            mock_img_resp = mock.Mock(content=fh.read(),
                                      status_code=200,
                                      headers={'content-type': 'image/png'})

        with mock.patch('requests.get', side_effect=[mock_mets_resp,
                                                     mock_img_resp,
                                                     mock_xml_resp,
                                                     mock_img_resp,
                                                     mock_xml_resp]):
            uri = reverse('api:import-list', kwargs={'document_pk': self.doc.pk})
            resp = self.client.post(uri, {
                'mode': 'mets',
                'mets_type': 'url',
                'mets_uri': 'http://some.com/url/'})

            self.assertEqual(resp.status_code, 201, resp.content)

            self.assertEqual(DocumentImport.objects.count(), 1)
            self.assertEqual(self.doc.parts.count(), 2)

    def test_xml(self):
        part1 = self.factory.make_part(name='part 1',
                                       document=self.doc,
                                       original_filename='test1.png')

        self.client.force_login(self.user)
        mock_xml = os.path.join(os.path.dirname(__file__), 'mocks', 'test.zip')
        with open(mock_xml, 'rb') as fh:
            uri = reverse('api:import-list', kwargs={'document_pk': self.doc.pk})
            resp = self.client.post(uri, {
                'mode': 'xml',
                'upload_file': SimpleUploadedFile('test.zip', fh.read())
            })
            self.assertEqual(resp.status_code, 201, resp.content)
            self.assertEqual(DocumentImport.objects.count(), 1)
            self.assertEqual(part1.blocks.count(), 1)
            self.assertEqual(part1.blocks.first().box, [[0, 0], [850, 0], [850, 1083], [0, 1083]])
            self.assertEqual(part1.lines.count(), 3)

    def post_upload(self, mode, filename, content):
        self.client.force_login(self.user)
        uri = reverse('api:import-list', kwargs={'document_pk': self.doc.pk})
        return self.client.post(uri, {
            'mode': mode,
            'upload_file': SimpleUploadedFile(filename, content)
        })

    def test_pdf(self):
        pages = [Image.new('RGB', (200, 300), color) for color in ('white', 'gray')]
        pdf = BytesIO()
        pages[0].save(pdf, format='PDF', save_all=True, append_images=pages[1:])

        resp = self.post_upload('pdf', 'scan.pdf', pdf.getvalue())
        self.assertEqual(resp.status_code, 201, resp.content)

        parts = list(self.doc.parts.order_by('order'))
        self.assertEqual([p.original_filename for p in parts],
                         ['scan.pdf_page_1.png', 'scan.pdf_page_2.png'])
        for part in parts:
            self.assertEqual(part.source, 'pdf//scan.pdf')
            self.assertGreater(part.image_file_size, 0)
            # rendered at 300 dpi from a 200x300 pt page
            self.assertGreater(part.image.width, 200)

    def test_pdf_invalid(self):
        resp = self.post_upload('pdf', 'scan.pdf', b'not a pdf')
        self.assertEqual(resp.status_code, 400, resp.content)
        self.assertEqual(self.doc.parts.count(), 0)
        self.assertEqual(DocumentImport.objects.count(), 0)

    def test_zip_of_images(self):
        mock_png = os.path.join(os.path.dirname(__file__), 'mocks', 'test.png')
        archive = BytesIO()
        with ZipFile(archive, 'w') as zf:
            zf.write(mock_png, 'folio1.png')
            zf.write(mock_png, 'folio2.png')
            zf.writestr('notes.txt', 'not an image, skipped')

        resp = self.post_upload('xml', 'images.zip', archive.getvalue())
        self.assertEqual(resp.status_code, 201, resp.content)
        self.assertEqual(sorted(self.doc.parts.values_list('original_filename', 'source')),
                         [('folio1.png', 'zip//images.zip/folio1.png'),
                          ('folio2.png', 'zip//images.zip/folio2.png')])

    def test_zip_made_on_macos(self):
        # macOS adds a __MACOSX/ folder and ._ AppleDouble files that carry
        # the real files' extensions: they are neither images nor XML (#980)
        mock_png = os.path.join(os.path.dirname(__file__), 'mocks', 'test.png')
        archive = BytesIO()
        with ZipFile(archive, 'w') as zf:
            zf.writestr('scans/', '')
            zf.write(mock_png, 'scans/folio1.png')
            zf.writestr('scans/._folio1.png', b'\x00\x05\x16\x07 not an image')
            zf.writestr('__MACOSX/scans/._folio1.png', b'\x00\x05\x16\x07 not an image')
            zf.writestr('__MACOSX/scans/._page.xml', b'\x00\x05\x16\x07 not xml')

        resp = self.post_upload('xml', 'images.zip', archive.getvalue())
        self.assertEqual(resp.status_code, 201, resp.content)
        self.assertEqual(list(self.doc.parts.values_list('original_filename', flat=True)),
                         ['folio1.png'])
        self.assertEqual(DocumentImport.objects.get().total, 1)


class DocumentExportTestCase(CoreFactoryTestCase):
    def setUp(self):
        super().setUp()

        # clear the cached site so query counts stay stable
        Site.objects.clear_cache()

        self.trans = self.factory.make_transcription()
        self.user = self.trans.document.owner  # shortcut
        self.parts = []
        for i in range(1, 3):
            part = self.factory.make_part(name='part %d' % i,
                                          document=self.trans.document)
            self.parts.append(part)
            for j in range(1, 4):
                line = Line.objects.create(document_part=part,
                                           baseline=((5, 5), (5, 10)),
                                           mask=((0, 0), (0, 10), (10, 0), (10, 10)))
                LineTranscription.objects.create(
                    line=line,
                    transcription=self.trans,
                    content='line %d:%d' % (i, j))

        self.region_types_choices = list(
            self.trans.document.block_types.values_list('id', flat=True)
        ) + ['Undefined', 'Orphan']

    def exported_file(self):
        return Download.objects.get(user=self.user).file_path

    def test_simple(self):
        self.client.force_login(self.user)
        with self.assertNumQueries(25):
            response = self.client.post(reverse('api:document-export',
                                                kwargs={'pk': self.trans.document.pk}),
                                        {'transcription': self.trans.pk,
                                         'file_format': 'text',
                                         'parts': [str(p.pk) for p in self.parts],
                                         'region_types': self.region_types_choices})
            self.assertEqual(response.status_code, 200)

        with open(self.exported_file()) as fh:
            content = [line for line in fh.read().splitlines()
                       if not line.startswith('---')]
        self.assertEqual(content, ['line 1:1', 'line 1:2', 'line 1:3',
                                   'line 2:1', 'line 2:2', 'line 2:3'])

    def test_alto(self):
        self.client.force_login(self.user)
        with self.assertNumQueries(35):
            response = self.client.post(reverse('api:document-export',
                                                kwargs={'pk': self.trans.document.pk}),
                                        {'transcription': self.trans.pk,
                                         'file_format': 'alto',
                                         'parts': [str(p.pk) for p in self.parts],
                                         'region_types': self.region_types_choices})
            self.assertEqual(response.status_code, 200)

        with ZipFile(self.exported_file()) as archive:
            pages = [name for name in archive.namelist()
                     if name.endswith('.xml') and name != 'METS.xml']
            self.assertEqual(len(pages), 2)
            alto = b''.join(archive.read(name) for name in pages).decode()
        for i in (1, 2):
            for j in (1, 2, 3):
                self.assertIn('CONTENT="line %d:%d"' % (i, j), alto)

    def export_alto(self, parts):
        with CaptureQueriesContext(connection) as queries:
            response = self.client.post(reverse('api:document-export',
                                                kwargs={'pk': self.trans.document.pk}),
                                        {'transcription': self.trans.pk,
                                         'file_format': 'alto',
                                         'parts': [str(p.pk) for p in parts],
                                         'region_types': self.region_types_choices})
        self.assertEqual(response.status_code, 200)
        return len(queries)

    def test_alto_qs_scaling(self):
        """A page costs the same number of queries whatever its number of
        lines: no query per line."""
        for i in range(4, 20):
            part = self.factory.make_part(name='part %d' % i,
                                          document=self.trans.document)
            block = Block.objects.create(document_part=part,
                                         box=[[0, 0], [100, 0], [100, 100], [0, 100]])
            for j in range(1, 4 + i):  # more lines on later pages
                line = Line.objects.create(document_part=part,
                                           block=block,
                                           baseline=((5, 5), (5, 10)),
                                           mask=((0, 0), (0, 10), (10, 0), (10, 10)))
                LineTranscription.objects.create(
                    line=line,
                    transcription=self.trans,
                    content='line %d:%d' % (i, j))
        self.client.force_login(self.user)
        all_parts = list(self.trans.document.parts.all())

        short_page, long_page = all_parts[2], all_parts[-1]  # 4 and 22 lines
        # warm up the one-time lookups with both, then compare
        self.export_alto([short_page])
        self.export_alto([long_page])
        self.assertEqual(self.export_alto([long_page]), self.export_alto([short_page]))

        Download.objects.all().delete()
        self.export_alto(all_parts)
        with ZipFile(self.exported_file()) as archive:
            pages = [name for name in archive.namelist()
                     if name.endswith('.xml') and name != 'METS.xml']
            self.assertEqual(len(pages), len(all_parts))
            alto = archive.read(pages[-1]).decode()
        self.assertIn('CONTENT="line 19:22"', alto)

    def test_invalid(self):
        self.client.force_login(self.user)
        # invalid file format
        response = self.client.post(reverse('api:document-export',
                                            kwargs={'pk': self.trans.document.pk}),
                                    {'transcription': self.trans.pk,
                                     'file_format': 'pouet',
                                     'parts': [str(p.pk) for p in self.parts],
                                     'region_types': self.region_types_choices})
        self.assertEqual(response.status_code, 400)
