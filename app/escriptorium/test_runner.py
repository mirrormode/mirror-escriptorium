"""Test runner that keeps `manage.py test --parallel` workers apart.

Each worker gets its own database from Django, but MEDIA_ROOT and Redis
are shared: workers would write their users' files to the same
users/<pk>/ folders (pks restart at 1 in every database) and read each
other's instance status keys.

With TEST_JUNIT_FILE set (CI), it also writes a JUnit report of the run
there, with unittest-xml-reporting.
"""
import os

from django.conf import settings
from django.test import runner


def init_worker(*args, **kwargs):
    # Django's process_setup hook only runs when workers are spawned, not
    # forked (the default on Linux), so this wraps the worker initializer
    runner._init_worker(*args, **kwargs)
    worker = runner._worker_id
    settings.MEDIA_ROOT = os.path.join(settings.MEDIA_ROOT, 'worker-%d' % worker)
    settings.INSTANCE_STATUS = {
        **settings.INSTANCE_STATUS,
        'redis_prefix': '%sworker-%d:' % (settings.INSTANCE_STATUS['redis_prefix'], worker),
    }


class ParallelTestSuite(runner.ParallelTestSuite):
    # a plain function: Django passes init_worker.__func__ to the pool
    init_worker = init_worker


class TestRunner(runner.DiscoverRunner):
    parallel_test_suite = ParallelTestSuite

    def run_suite(self, suite, **kwargs):
        junit_file = os.environ.get('TEST_JUNIT_FILE')
        if not junit_file:
            return super().run_suite(suite, **kwargs)
        import xmlrunner

        kwargs = self.get_test_runner_kwargs()
        # xmlrunner brings its own result class
        kwargs.pop('resultclass', None)
        with open(junit_file, 'wb') as output:
            return xmlrunner.XMLTestRunner(output=output, **kwargs).run(suite)
