"""ASGI entry point of the end-to-end tests: the app's, with the static
files served by Django, as nginx does in production (see e2e_settings)."""
from django.contrib.staticfiles.handlers import ASGIStaticFilesHandler

from escriptorium.asgi import application

application.application_mapping['http'] = ASGIStaticFilesHandler(
    application.application_mapping['http'])
