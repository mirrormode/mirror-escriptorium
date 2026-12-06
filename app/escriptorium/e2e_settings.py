"""Settings for the end-to-end tests (e2e/ at the root of the repository).

The app runs as it does in production (DEBUG off, real migrations, a real
Celery worker, daphne for HTTP and websockets), with three differences:
daphne also serves the static and media files (no nginx), mails are written
to files the tests read, and the e2e_seed command is allowed.
"""
import os

from escriptorium.settings import *  # noqa: F401,F403
from escriptorium.settings import BASE_DIR

E2E = True

ROOT_URLCONF = 'escriptorium.e2e_urls'
ASGI_APPLICATION = 'escriptorium.e2e_asgi.application'

MEDIA_ROOT = os.getenv('E2E_MEDIA_ROOT', os.path.join(BASE_DIR, 'e2e_media'))

EMAIL_BACKEND = 'django.core.mail.backends.filebased.EmailBackend'
EMAIL_FILE_PATH = os.getenv('E2E_MAIL_DIR', os.path.join(BASE_DIR, 'e2e_mail'))

# no captcha to solve on the sign-up and contact forms
CAPTCHA_TEST_MODE = True

# the files the tests upload, and the IIIF manifest of e2e_urls
E2E_FIXTURES_DIR = os.path.join(BASE_DIR, '..', 'e2e', 'fixtures')
# that manifest is served by the app itself, on localhost
IMPORT_ALLOW_PRIVATE_ADDRESSES = True

# the exports that are off by default, so that their tests run
EXPORT_OPENITI_MARKDOWN_ENABLED = True
EXPORT_TEI_XML_ENABLED = True
