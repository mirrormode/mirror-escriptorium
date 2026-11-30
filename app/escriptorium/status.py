"""
Instance status: is eScriptorium working properly right now?

Collects, for the superusers' status page and its JSON twin (see views.py):
backing services, active users and open pages, the Celery queues and workers,
the task reports and the storage. Each section is a dict with a 'status'
(one of LEVELS) and its data. A section that fails is reported as an error
on its own and never breaks the others.

Activity is recorded in Redis, never in the database:
- ActiveUserMiddleware stores 'user id -> last request time' in a sorted set;
- the notification websocket consumer stores 'user id:channel -> connect time'
  while a page is open.
"""
import fnmatch
import logging
import shutil
import time
from datetime import timedelta
from importlib import metadata

import redis
from django.conf import settings
from django.core.cache import cache
from django.db import connection, transaction
from django.db.migrations.executor import MigrationExecutor
from django.db.models import Count, Max, Min, Q
from django.utils import timezone

logger = logging.getLogger(__name__)

OK, INFO, WARNING, ERROR = 'ok', 'info', 'warning', 'error'
# from best to worst; INFO (e.g. a queue nobody consumes and nobody uses)
# is shown but doesn't change the overall status
LEVELS = (OK, INFO, WARNING, ERROR)

CACHE_KEY = 'instance-status'

# keep a failing check from bloating the page with a whole traceback
ERROR_MAX_LENGTH = 200

DAY = 24 * 3600

_redis_pool = None


def get_redis():
    """Redis connection for the activity sets. Short timeouts: recording
    activity must never slow a request down noticeably."""
    global _redis_pool
    if _redis_pool is None:
        _redis_pool = redis.ConnectionPool(
            host=settings.REDIS_HOST,
            port=settings.REDIS_PORT,
            db=getattr(settings, 'REDIS_DB', 1),
            socket_timeout=1,
            socket_connect_timeout=1,
        )
    return redis.Redis(connection_pool=_redis_pool)


def conf(key):
    return settings.INSTANCE_STATUS[key]


def active_users_key():
    return conf('redis_prefix') + 'active-users'


def websockets_key():
    return conf('redis_prefix') + 'websockets'


def worst(*statuses):
    statuses = [s for s in statuses if s in LEVELS and s != INFO] or [OK]
    return max(statuses, key=LEVELS.index)


def short_error(exc):
    return (str(exc) or repr(exc))[:ERROR_MAX_LENGTH]


# --- recording activity -----------------------------------------------------

def record_user_activity(user_pk):
    try:
        get_redis().zadd(active_users_key(), {str(user_pk): time.time()})
    except Exception as e:
        logger.debug('could not record user activity: %s', e)


def record_websocket(user_pk, channel_name, connected):
    member = '%s:%s' % (user_pk, channel_name)
    try:
        if connected:
            get_redis().zadd(websockets_key(), {member: time.time()})
        else:
            get_redis().zrem(websockets_key(), member)
    except Exception as e:
        logger.debug('could not record websocket: %s', e)


# --- sections ---------------------------------------------------------------

def timed_check(check):
    start = time.monotonic()
    try:
        check()
    except Exception as e:
        return {'status': ERROR, 'error': short_error(e), 'ms': None}
    ms = round((time.monotonic() - start) * 1000)
    return {'status': WARNING if ms > conf('slow_check_ms') else OK, 'ms': ms}


def check_elasticsearch():
    from elasticsearch import Elasticsearch
    client = Elasticsearch(hosts=[settings.ELASTICSEARCH_URL], timeout=2, max_retries=0)
    health = client.cluster.health(request_timeout=2)
    if health.get('status') == 'red':
        raise Exception('cluster health is red')


def pending_migrations():
    executor = MigrationExecutor(connection)
    plan = executor.migration_plan(executor.loader.graph.leaf_nodes())
    return ['%s.%s' % (m.app_label, m.name) for m, backwards in plan if not backwards]


def collect_services():
    from escriptorium.views import check_cache, check_celery_broker, check_database

    checks = {
        'database': timed_check(check_database),
        'cache': timed_check(check_cache),
        'celery_broker': timed_check(check_celery_broker),
    }
    if not settings.DISABLE_ELASTICSEARCH:
        checks['elasticsearch'] = timed_check(check_elasticsearch)

    try:
        migrations = pending_migrations()
        checks['migrations'] = {
            'status': ERROR if migrations else OK,
            'pending': migrations[:20],
            'pending_count': len(migrations),
        }
    except Exception as e:
        checks['migrations'] = {'status': ERROR, 'error': short_error(e)}

    return {'status': worst(*(c['status'] for c in checks.values())), 'checks': checks}


def collect_users():
    from users.models import User

    now = time.time()
    r = get_redis()
    # entries older than a day are of no use: trim them here rather than on
    # every request. A page left open for more than a day is dropped too, and
    # so are the pages of a channels server that died without disconnecting.
    r.zremrangebyscore(active_users_key(), '-inf', now - DAY)
    r.zremrangebyscore(websockets_key(), '-inf', now - DAY)

    active = {
        label: r.zcount(active_users_key(), now - seconds, '+inf')
        for label, seconds in (('5m', 300), ('15m', 900), ('1h', 3600), ('24h', DAY))
    }
    pages = r.zrange(websockets_key(), 0, -1)
    page_users = {m.decode().split(':', 1)[0] for m in pages}

    day_ago = timezone.now() - timedelta(days=1)
    week_ago = timezone.now() - timedelta(days=7)
    return {
        'status': OK,
        'active_users': active,
        'open_pages': len(pages),
        'open_pages_users': len(page_users),
        'logins_24h': User.objects.filter(last_login__gte=day_ago).count(),
        'new_accounts_7d': User.objects.filter(date_joined__gte=week_ago).count(),
    }


def queue_for(method):
    """The queue a task goes to by default, from CELERY_TASK_ROUTES.
    Tasks routed per call (intensive-inference) show under their default queue."""
    routes = settings.CELERY_TASK_ROUTES
    if method in routes:
        return routes[method]['queue']
    for pattern, route in routes.items():
        if '*' in pattern and fnmatch.fnmatch(method or '', pattern):
            return route['queue']
    return settings.CELERY_TASK_DEFAULT_QUEUE


def broker_queue_lengths(queue_names):
    """Messages waiting in the broker, per queue: one LLEN per priority list,
    no round trip to the workers."""
    from escriptorium.celery import app

    lengths = {}
    with app.connection_for_read() as conn:
        channel = conn.default_channel
        client = channel.client
        for name in queue_names:
            if hasattr(channel, '_q_for_pri'):
                keys = {channel._q_for_pri(name, pri) for pri in channel.priority_steps}
            else:
                keys = {name}
            lengths[name] = sum(client.llen(key) for key in keys)
    return lengths


def inspect_workers():
    """Workers answering within a second, with their queues and running tasks.
    {} when no worker answers."""
    from escriptorium.celery import app

    inspect = app.control.inspect(timeout=conf('inspect_timeout'))
    queues = inspect.active_queues() or {}
    active = inspect.active() or {}
    return {
        name: {
            'queues': sorted(q['name'] for q in worker_queues),
            'running': len(active.get(name) or []),
        }
        for name, worker_queues in queues.items()
    }


def collect_celery():
    queue_names = [q.name for q in settings.CELERY_TASK_QUEUES]
    waiting = broker_queue_lengths(queue_names)
    workers = inspect_workers()

    queues = {}
    for name in queue_names:
        consumers = [w for w, info in workers.items() if name in info['queues']]
        if consumers:
            status = OK
        elif waiting[name]:
            status = ERROR  # tasks waiting and nobody to run them
        else:
            status = INFO  # no worker, but nothing to do either
        queues[name] = {
            'status': status,
            'waiting': waiting[name],
            'workers': len(consumers),
            'running': sum(workers[w]['running'] for w in consumers),
        }

    statuses = [q['status'] for q in queues.values()]
    if not workers:
        statuses.append(ERROR)
    return {
        'status': worst(*statuses),
        'queues': queues,
        'workers': workers,
        'workers_answering': len(workers),
    }


def age_status(age, warning, error):
    if age is None:
        return OK
    if age >= error:
        return ERROR
    if age >= warning:
        return WARNING
    return OK


def collect_tasks():
    from reporting.models import TaskReport as TR

    now = timezone.now()
    hour_ago, day_ago = now - timedelta(hours=1), now - timedelta(days=1)
    # reports left 'queued' or 'running' by a worker that died never move on:
    # look at the recent ones only, and count the older ones as stale
    window_start = now - timedelta(days=conf('task_window_days'))

    with transaction.atomic():
        if connection.vendor == 'postgresql':
            with connection.cursor() as cursor:
                cursor.execute("SET LOCAL statement_timeout = 5000")

        pending = TR.objects.filter(
            workflow_state__in=(TR.WORKFLOW_STATE_QUEUED, TR.WORKFLOW_STATE_STARTED))
        recent_pending = pending.filter(queued_at__gte=window_start)
        stale = pending.filter(queued_at__lt=window_start).count()

        by_method = list(
            recent_pending.values('method').annotate(
                queued=Count('id', filter=Q(workflow_state=TR.WORKFLOW_STATE_QUEUED)),
                running=Count('id', filter=Q(workflow_state=TR.WORKFLOW_STATE_STARTED)),
                oldest_queued=Min('queued_at', filter=Q(workflow_state=TR.WORKFLOW_STATE_QUEUED)),
                oldest_started=Min('started_at', filter=Q(workflow_state=TR.WORKFLOW_STATE_STARTED)),
            ).order_by('method'))

        done = TR.objects.filter(done_at__gte=day_ago).aggregate(
            finished_1h=Count('id', filter=Q(workflow_state=TR.WORKFLOW_STATE_DONE, done_at__gte=hour_ago)),
            crashed_1h=Count('id', filter=Q(workflow_state=TR.WORKFLOW_STATE_ERROR, done_at__gte=hour_ago)),
            canceled_1h=Count('id', filter=Q(workflow_state=TR.WORKFLOW_STATE_CANCELED, done_at__gte=hour_ago)),
            finished_24h=Count('id', filter=Q(workflow_state=TR.WORKFLOW_STATE_DONE)),
            crashed_24h=Count('id', filter=Q(workflow_state=TR.WORKFLOW_STATE_ERROR)),
            canceled_24h=Count('id', filter=Q(workflow_state=TR.WORKFLOW_STATE_CANCELED)),
            last_done=Max('done_at'),
        )

        last_crashes = list(
            TR.objects.filter(workflow_state=TR.WORKFLOW_STATE_ERROR, done_at__gte=day_ago)
            .order_by('-done_at')
            .values('id', 'label', 'method', 'done_at', 'messages')[:10])

    statuses = []
    methods = []
    for row in by_method:
        queue = queue_for(row['method'])
        queued_age = (now - row['oldest_queued']).total_seconds() if row['oldest_queued'] else None
        running_age = (now - row['oldest_started']).total_seconds() if row['oldest_started'] else None
        running_limit = conf('running_gpu_warning_s') if queue == 'gpu' else conf('running_warning_s')
        status = worst(
            age_status(queued_age, conf('queued_warning_s'), conf('queued_error_s')),
            # a task running too long is suspicious, never an outage by itself
            WARNING if running_age is not None and running_age >= running_limit else OK,
        )
        statuses.append(status)
        methods.append({
            'method': row['method'],
            'queue': queue,
            'status': status,
            'queued': row['queued'],
            'running': row['running'],
            'oldest_queued_s': round(queued_age) if queued_age is not None else None,
            'longest_running_s': round(running_age) if running_age is not None else None,
        })

    ended_1h = done['finished_1h'] + done['crashed_1h']
    crash_rate = done['crashed_1h'] / ended_1h if ended_1h else 0
    if ended_1h >= conf('crash_rate_min_tasks'):
        statuses.append(age_status(crash_rate, conf('crash_rate_warning'), conf('crash_rate_error')))

    for crash in last_crashes:
        lines = [line for line in (crash.pop('messages') or '').splitlines() if line.strip()]
        crash['error'] = lines[-1][:ERROR_MAX_LENGTH] if lines else ''

    return {
        'status': worst(*statuses),
        'pending': methods,
        'queued': sum(m['queued'] for m in methods),
        'running': sum(m['running'] for m in methods),
        'stale': stale,
        'crash_rate_1h': round(crash_rate, 3),
        'last_crashes': last_crashes,
        **done,
    }


def collect_storage():
    usage = shutil.disk_usage(settings.MEDIA_ROOT)
    used_percent = round(usage.used / usage.total * 100, 1) if usage.total else 0
    storage = {
        'media': {
            'status': age_status(used_percent, conf('disk_warning_percent'), conf('disk_error_percent')),
            'total': usage.total,
            'free': usage.free,
            'used_percent': used_percent,
        },
    }
    if connection.vendor == 'postgresql':
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_database_size(current_database())")
            storage['database_size'] = cursor.fetchone()[0]
    return {'status': storage['media']['status'], **storage}


def versions():
    def version_of(package):
        try:
            return metadata.version(package)
        except metadata.PackageNotFoundError:
            return None
    return {
        'escriptorium': settings.VERSION_DATE,
        'kraken': version_of('kraken'),
    }


SECTIONS = {
    'services': collect_services,
    'users': collect_users,
    'celery': collect_celery,
    'tasks': collect_tasks,
    'storage': collect_storage,
}


def collect():
    sections = {}
    for name, collector in SECTIONS.items():
        try:
            sections[name] = collector()
        except Exception as e:
            logger.exception('instance status: %s failed', name)
            sections[name] = {'status': ERROR, 'error': short_error(e)}
    return {
        'status': worst(*(s['status'] for s in sections.values())),
        'collected_at': timezone.now().isoformat(),
        'versions': versions(),
        'sections': sections,
    }


def get_status():
    """The collected status, cached for a few seconds so that several admins
    with the page open (and an external monitor) don't multiply the queries."""
    try:
        status = cache.get(CACHE_KEY)
    except Exception:
        status = None
    if status is None:
        status = collect()
        try:
            cache.set(CACHE_KEY, status, conf('cache_seconds'))
        except Exception:
            pass
    return status
