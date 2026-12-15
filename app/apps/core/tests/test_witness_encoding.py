import json
import os
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase
from django.urls import reverse

from core.models import TextualWitness
from core.tests.factory import CoreFactoryTestCase
from core.validators import validate_utf8

TEXT = "Voilà une référence\nשלום\n"
LATIN1 = "Voilà une référence".encode("latin-1")
MAC_ROMAN = "Voilà une référence\rligne 2".encode("mac_roman")
UTF16 = TEXT.encode("utf-16")


def text_file(content):
    return SimpleUploadedFile("reference.txt", content, content_type="text/plain")


class ValidateUtf8TestCase(SimpleTestCase):
    def test_valid(self):
        for content in (TEXT.encode(), TEXT.encode("utf-8-sig"), b"ascii\rold Mac", b""):
            with self.subTest(content):
                file = text_file(content)
                validate_utf8(file)
                self.assertEqual(file.read(), content)  # still readable from the start

    def test_character_split_between_chunks(self):
        file = text_file("aé".encode())
        with patch.object(file, "chunks", lambda: iter([b"a\xc3", b"\xa9"])):
            validate_utf8(file)

    def test_invalid(self):
        for content in (LATIN1, MAC_ROMAN, UTF16, TEXT.encode() + b"\xc3"):
            with self.subTest(content), self.assertRaises(ValidationError):
                validate_utf8(text_file(content))


class WitnessEncodingTestCase(CoreFactoryTestCase):
    """Reference texts which are not in UTF-8 are refused before the alignment starts."""

    def setUp(self):
        super().setUp()
        self.part = self.factory.make_part()
        self.document = self.part.document
        self.user = self.document.owner
        self.transcription = self.factory.make_transcription(document=self.document)
        self.client.force_login(self.user)
        patcher = patch("core.models.Document.queue_alignment")
        self.queue = patcher.start()
        self.addCleanup(patcher.stop)

    def make_witness(self, content):
        return TextualWitness.objects.create(name="old", owner=self.user, file=text_file(content))

    def data(self, **kwargs):
        return {"parts": [self.part.pk], "transcription": self.transcription.pk, "n_gram": 4, "gap": 600,
                "threshold": 0.8, "region_types": ["Orphan"], "layer_name": "aligned", **kwargs}

    def align_api(self, **kwargs):
        response = self.client.post(reverse("api:document-align", kwargs={"pk": self.document.pk}),
                                    self.data(**kwargs))
        return response, response.json().get("error")

    def align_form(self, **kwargs):
        response = self.client.post(reverse("document-parts-process", kwargs={"pk": self.document.pk}),
                                    self.data(task="align", **kwargs))
        error = response.json().get("error")
        return response, error and json.loads(error)

    def test_upload(self):
        for align in (self.align_api, self.align_form):
            with self.subTest(align.__name__):
                self.queue.reset_mock()
                response, error = align(witness_file=text_file(LATIN1))
                self.assertEqual(response.status_code, 400)
                # only one message, at the field
                self.assertEqual(list(error), ["witness_file"])
                self.assertIn("UTF-8", error["witness_file"][0])
                self.queue.assert_not_called()
                self.assertFalse(TextualWitness.objects.exists())

                response, error = align(witness_file=text_file(TEXT.encode()))
                self.assertEqual(response.status_code, 200, error)
                self.queue.assert_called_once()
                witness = TextualWitness.objects.get()
                with witness.file.open("rb") as file:
                    self.assertEqual(file.read().decode(), TEXT)
                witness.delete()

    def test_existing_witness(self):
        bad, good, missing = (self.make_witness(content) for content in (MAC_ROMAN, TEXT.encode(), b"gone"))
        os.remove(missing.file.path)
        for align in (self.align_api, self.align_form):
            for witness, message in ((bad, "UTF-8"), (missing, "missing")):
                with self.subTest(align.__name__, message=message):
                    response, error = align(existing_witness=witness.pk)
                    self.assertEqual(response.status_code, 400)
                    self.assertEqual(list(error), ["existing_witness"])
                    self.assertIn(message, error["existing_witness"][0])
                    self.queue.assert_not_called()
            response, error = align(existing_witness=good.pk)
            self.assertEqual(response.status_code, 200, error)
            self.queue.assert_called_once()
            self.queue.reset_mock()

    def test_witness_endpoint(self):
        url = reverse("api:textualwitness-list")
        response = self.client.post(url, {"name": "reference", "file": text_file(LATIN1)})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(list(response.json()), ["file"])
        response = self.client.post(url, {"name": "reference", "file": text_file(TEXT.encode())})
        self.assertEqual(response.status_code, 201, response.content)

    def test_a_witness_is_still_required(self):
        for align, key in ((self.align_api, "non_field_errors"), (self.align_form, "__all__")):
            with self.subTest(align.__name__):
                response, error = align()
                self.assertEqual(response.status_code, 400)
                self.assertEqual(list(error), [key])
