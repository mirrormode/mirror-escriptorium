"""Test runner that keeps `manage.py test --parallel` workers apart.

Each worker gets its own database from Django, but MEDIA_ROOT and Redis
are shared: workers would write their users' files to the same
users/<pk>/ folders (pks restart at 1 in every database) and read each
other's instance status keys.
"""
import os

from django.conf import settings
from django.test import runner


def separate_worker():
    worker = runner._worker_id
    settings.MEDIA_ROOT = os.path.join(settings.MEDIA_ROOT, 'worker-%d' % worker)
    settings.INSTANCE_STATUS = {
        **settings.INSTANCE_STATUS,
        'redis_prefix': '%sworker-%d:' % (settings.INSTANCE_STATUS['redis_prefix'], worker),
    }


class ParallelTestSuite(runner.ParallelTestSuite):
    # called in each worker, as a plain function: Django takes its __func__
    process_setup = separate_worker


class TestRunner(runner.DiscoverRunner):
    parallel_test_suite = ParallelTestSuite
