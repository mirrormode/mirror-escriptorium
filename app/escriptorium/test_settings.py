import os.path

import celery.app.trace
from celery import signals

from escriptorium import settings
from reporting.tasks import create_task_reporting

# keeps --parallel workers from sharing MEDIA_ROOT folders and Redis keys
TEST_RUNNER = 'escriptorium.test_runner.TestRunner'

CELERY_TASK_ALWAYS_EAGER = True
CELERY_TASK_EAGER_PROPAGATES = True
REDIS_DB = 1
# keep the tests' activity out of the instance status of a dev stack sharing this Redis
INSTANCE_STATUS = {**settings.INSTANCE_STATUS, 'redis_prefix': 'test-status:'}

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MEDIA_ROOT = os.path.join(BASE_DIR, 'test_media')
STATICFILES_STORAGE = 'django.contrib.staticfiles.storage.StaticFilesStorage'

WEBPACK_LOADER = {
    'DEFAULT': {
        'LOADER_CLASS': 'webpack_loader.loaders.FakeWebpackLoader',
    }
}


class DisableMigrations(object):

    def __contains__(self, item):
        return True

    def __getitem__(self, item):
        return None


MIGRATION_MODULES = DisableMigrations()

# websocket events stay in the process: a test must never wait on Redis for
# a notification nobody listens to
CHANNEL_LAYERS = {
    'default': {'BACKEND': 'channels.layers.InMemoryChannelLayer'},
}

# disable cache
CACHES = {
    'default': {
        'BACKEND': 'django.core.cache.backends.dummy.DummyCache',
    }
}

KRAKEN_TRAINING_LOAD_THREADS = 0

# no thumbnails: each one decodes the full page image again
THUMBNAIL_ENABLE = False

# no pngcrush on every test image (core.tests.test_models.CompressTestCase turns it on)
COMPRESS_ENABLE = False

# Disables easy-thumbnail spamming
THUMBNAIL_OPTIMIZE_COMMAND = {}

# Trigger before_task_publish signal even using celery eager mode
old_build_tracer = celery.app.trace.build_tracer

# show all errors during exports
EXPORT_STRICT = True


def build_tracer_patched(name, task, *args, **kwargs):
    before_task_publish_receivers = signals.before_task_publish.receivers
    old_trace_task = old_build_tracer(name, task, *args, **kwargs)

    def trace_task_patched(uuid, args, kwargs, request=None):
        if before_task_publish_receivers:
            create_task_reporting(sender=name, body=(args, kwargs), headers={"id": uuid})
        return old_trace_task(uuid, args, kwargs, request)

    return trace_task_patched


celery.app.trace.build_tracer = build_tracer_patched
