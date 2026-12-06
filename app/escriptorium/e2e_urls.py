"""URLs of the end-to-end tests: the app's, plus the media files, which
nginx serves in production, and a minimal IIIF server for the import test
(see e2e_settings)."""
import io
import os

from django.conf import settings
from django.http import Http404, HttpResponse, JsonResponse
from django.urls import path, re_path
from django.views.static import serve
from PIL import Image

from escriptorium.urls import urlpatterns as app_urlpatterns

IIIF_PAGES = ('folio1', 'folio2')


def iiif_manifest(request):
    """A IIIF Presentation 2 manifest of the two fixture pages."""
    canvases = []
    for name in IIIF_PAGES:
        with Image.open(os.path.join(settings.E2E_FIXTURES_DIR, '%s.png' % name)) as image:
            width, height = image.size
        service = request.build_absolute_uri('/e2e/iiif/%s' % name)
        canvases.append({
            '@id': service + '/canvas', '@type': 'sc:Canvas', 'label': name,
            'width': width, 'height': height,
            'images': [{
                '@type': 'oa:Annotation', 'motivation': 'sc:painting', 'on': service + '/canvas',
                'resource': {
                    '@id': service + '/full/full/0/default.jpg', '@type': 'dctypes:Image',
                    'format': 'image/jpeg', 'width': width, 'height': height,
                    'service': {'@id': service, 'profile': 'http://iiif.io/api/image/2/level0.json'},
                },
            }],
        })
    return JsonResponse({
        '@context': 'http://iiif.io/api/presentation/2/context.json',
        '@id': request.build_absolute_uri(), '@type': 'sc:Manifest',
        'label': 'E2E manifest',
        'metadata': [{'label': 'Origin', 'value': 'e2e fixtures'}],
        'sequences': [{'@type': 'sc:Sequence', 'canvases': canvases}],
    })


def iiif_image(request, name):
    """The full image of a fixture page, the only size this server knows."""
    if name not in IIIF_PAGES:
        raise Http404
    buffer = io.BytesIO()
    with Image.open(os.path.join(settings.E2E_FIXTURES_DIR, '%s.png' % name)) as image:
        image.convert('RGB').save(buffer, 'jpeg')
    return HttpResponse(buffer.getvalue(), content_type='image/jpeg')


urlpatterns = app_urlpatterns + [
    re_path(r'^%s(?P<path>.*)$' % settings.MEDIA_URL.lstrip('/'), serve,
            {'document_root': settings.MEDIA_ROOT}),
    path('e2e/iiif/manifest.json', iiif_manifest),
    path('e2e/iiif/<str:name>/full/full/0/default.jpg', iiif_image),
]
