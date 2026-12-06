"""URLs of the end-to-end tests: the app's, plus the media files, which
nginx serves in production (see e2e_settings)."""
from django.conf import settings
from django.urls import re_path
from django.views.static import serve

from escriptorium.urls import urlpatterns as app_urlpatterns

urlpatterns = app_urlpatterns + [
    re_path(r'^%s(?P<path>.*)$' % settings.MEDIA_URL.lstrip('/'), serve,
            {'document_root': settings.MEDIA_ROOT}),
]
