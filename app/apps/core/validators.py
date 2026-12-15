import codecs

import django
import jsonschema
from django.core.exceptions import ValidationError
from django.core.validators import BaseValidator
from django.utils.translation import gettext_lazy as _


# Straight from https://stackoverflow.com/questions/37642742/django-postgresql-json-field-schema-validation/49755623
class JSONSchemaValidator(BaseValidator):
    def compare(self, value, schema):
        try:
            jsonschema.validate(value, schema)
        except jsonschema.exceptions.ValidationError:
            raise django.core.exceptions.ValidationError(
                "%(value)s failed JSON schema check", params={"value": value}
            )


def validate_utf8(file):
    """Check that an uploaded or stored text file can be read as UTF-8."""
    decoder = codecs.getincrementaldecoder("utf-8")()
    try:
        for chunk in file.chunks():
            decoder.decode(chunk)
        decoder.decode(b"", final=True)
    except UnicodeDecodeError:
        raise ValidationError(
            _("The reference text is not encoded in UTF-8. Please convert the file to UTF-8 and upload it again."),
            code="invalid_encoding",
        )
    finally:
        file.seek(0)


def validate_witness_encoding(witness):
    """Check a reference text which was uploaded before the encoding was validated."""
    try:
        file = witness.file.open("rb")
    except FileNotFoundError:
        raise ValidationError(_("The file of this reference text is missing. Please upload it again."))
    with file:
        validate_utf8(file)
