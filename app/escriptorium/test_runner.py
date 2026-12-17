"""Test runner that keeps `manage.py test --parallel` workers apart.

Each worker gets its own database from Django, but MEDIA_ROOT and Redis
are shared: workers would write their users' files to the same
users/<pk>/ folders (pks restart at 1 in every database) and read each
other's instance status keys.

A failed subtest is sent to the main process as it was when it failed (see
RemoteTestResult), so that a test case holding mocks can't crash its worker.

With TEST_JUNIT_FILE set (CI), it also writes a JUnit report of the run
there, with unittest-xml-reporting.
"""
import os
import pickle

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


class RemoteTestResult(runner.RemoteTestResult):
    def addSubTest(self, test, subtest, err):
        # A subtest refers to its test case. Django pickles a test case without
        # its unpicklable attributes (mocks, ...) only while it runs, but the
        # worker sends its results when all its tests are done: the pickling
        # then fails, the worker crashes and the failure is lost. Send a copy
        # made now instead.
        if err is not None:
            try:
                subtest = pickle.loads(pickle.dumps(subtest))
            except Exception:
                # Django's own check says why
                pass
        super().addSubTest(test, subtest, err)


class RemoteTestRunner(runner.RemoteTestRunner):
    resultclass = RemoteTestResult


class ParallelTestSuite(runner.ParallelTestSuite):
    # a plain function: Django passes init_worker.__func__ to the pool
    init_worker = init_worker
    runner_class = RemoteTestRunner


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
