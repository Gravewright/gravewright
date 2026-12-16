"""Django's SQLite backend, reporting who holds the write lock and for how long.

SQLite lets one connection write at a time. With ``transaction_mode`` IMMEDIATE
(config/settings.py) an atomic block takes the write lock when it begins and keeps
it until it commits or rolls back; every other writer, including single statements
outside a transaction such as a presence renewal, waits for it for up to
DATABASE_POOL_TIMEOUT seconds. When a transaction holds the lock, or waited for it,
for GRAVEWRIGHT_DATABASE_SLOW_MS or longer, a ``gravewright.database`` warning names
the realtime operation running it and the project code that opened it, so the
holder behind another operation's wait can be identified. A statement outside a
transaction that takes as long is reported the same way.

Warnings carry timings, statement counts and, for single statements, the SQL verb
and table name; never SQL text, parameters or payloads.
"""

import logging
import os
import re
import sys
from pathlib import Path
from time import monotonic

from django.conf import settings
from django.db.backends.sqlite3 import base
from gravewright.administration.configuration import runtime

logger = logging.getLogger('gravewright.database')

ROOT = Path(__file__).resolve().parents[2]
# Frames of this backend and of the realtime measurement wrapper never name a holder.
_INTERNAL = (str(Path(__file__).resolve()),
             str(ROOT / 'gravewright' / 'realtime' / 'metrics.py'))
_VERB = re.compile(r'\s*(\w+)')
_TABLE = re.compile(r'\b(?:FROM|INTO|UPDATE)\s+["`]?(\w+)', re.IGNORECASE)
SITE_FRAMES = 2


def _project_prefixes():
    prefixes = [str(ROOT) + os.sep]
    modules = getattr(settings, 'GRAVEWRIGHT_MODULES_ROOT', None)
    if modules:
        prefixes.append(str(Path(modules).resolve()) + os.sep)
    return tuple(prefixes)


def site(depth=2):
    """The innermost project frames above the caller, as ``path:line function``.

    Installed dependencies and the standard library are skipped, so the result
    names the service (or module) code that opened the transaction or ran the
    statement. A function decorated with ``@transaction.atomic`` has not started
    when its transaction begins, so it is named by its definition line. Paths
    inside the installation are shown relative to it.
    """
    prefixes = _project_prefixes()

    def project(path):
        return (path.startswith(prefixes) and path not in _INTERNAL
                and f'{os.sep}site-packages{os.sep}' not in path)

    def shown(path, line, name):
        if path.startswith(str(ROOT) + os.sep):
            path = path[len(str(ROOT)) + 1:]
        return f'{path.replace(os.sep, "/")}:{line} {name}'

    found = []
    frame = sys._getframe(depth)
    while frame is not None and len(found) < SITE_FRAMES:
        code = frame.f_code
        if project(code.co_filename):
            found.append(shown(code.co_filename, frame.f_lineno, code.co_name))
        elif code.co_name == 'inner' and code.co_filename.endswith(f'{os.sep}contextlib.py'):
            # contextlib.ContextDecorator, which transaction.atomic uses as a decorator.
            decorated = getattr(frame.f_locals.get('func'), '__code__', None)
            if decorated is not None and project(decorated.co_filename):
                found.append(shown(decorated.co_filename, decorated.co_firstlineno, decorated.co_name))
        frame = frame.f_back
    return ' < '.join(found) or '-'


def operation():
    """The realtime operation (``kind/name``) running in this context, or ``-``."""
    from gravewright.realtime.metrics import operation as current
    return current() or '-'


def trace_suffix():
    from gravewright.realtime.metrics import trace_suffix as current
    return current()


def statement(sql):
    """``VERB`` or ``VERB:table`` of one statement; never its text or parameters."""
    verb = _VERB.match(sql) if isinstance(sql, str) else None
    if verb is None:
        return '-'
    table = _TABLE.search(sql)
    return f'{verb.group(1).upper()}:{table.group(1)}' if table else verb.group(1).upper()


def slow_ms():
    return getattr(runtime, 'GRAVEWRIGHT_DATABASE_SLOW_MS', 250)


class Write:
    """One transaction from the moment it holds the write lock."""

    __slots__ = ('started', 'wait_ms', 'operation', 'site', 'sql_count', 'sql_ms', 'trace')

    def __init__(self, started, wait_ms, operation, site):
        self.started, self.wait_ms = started, wait_ms
        self.operation, self.site = operation, site
        self.trace = trace_suffix()
        self.sql_count, self.sql_ms = 0, 0.0


class DatabaseWrapper(base.DatabaseWrapper):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.write = None
        self.beginning = False
        # Outermost wrapper: it times each statement including inner wrappers.
        self.execute_wrappers.append(self.observe_statement)

    def _start_transaction_under_autocommit(self):
        # BEGIN IMMEDIATE returns once this connection holds the write lock.
        started = monotonic()
        self.beginning = True
        try:
            super()._start_transaction_under_autocommit()
        finally:
            self.beginning = False
        now = monotonic()
        self.write = Write(now, (now - started) * 1000, operation(), site())

    def _commit(self):
        return self.finish('commit', super()._commit)

    def _rollback(self):
        return self.finish('rollback', super()._rollback)

    def finish(self, outcome, end):
        write, self.write = self.write, None
        if write is None:
            return end()
        ending = monotonic()
        try:
            return end()
        finally:
            finished = monotonic()
            held_ms = (finished - write.started) * 1000
            threshold = slow_ms()
            if threshold and (held_ms >= threshold or write.wait_ms >= threshold):
                logger.warning(
                    'Slow database transaction held_ms=%.1f wait_ms=%.1f end_ms=%.1f '
                    'sql_count=%d sql_ms=%.1f outcome=%s operation=%s site=%s%s',
                    held_ms, write.wait_ms, (finished - ending) * 1000, write.sql_count,
                    write.sql_ms, outcome, write.operation, write.site, write.trace)

    def observe_statement(self, execute, sql, params, many, context):
        beginning = self.beginning
        started = monotonic()
        try:
            return execute(sql, params, many, context)
        finally:
            elapsed = (monotonic() - started) * 1000
            # HTTP context propagates into Django's worker thread; its connection
            # owns query timing for both synchronous and asynchronous requests.
            from gravewright.realtime.metrics import http_statement
            http_statement(elapsed)
            if not beginning:
                write = self.write
                if write is not None:
                    write.sql_count += 1
                    write.sql_ms += elapsed
                else:
                    threshold = slow_ms()
                    if threshold and elapsed >= threshold:
                        logger.warning('Slow database statement sql_ms=%.1f statement=%s operation=%s site=%s%s',
                                       elapsed, statement(sql), operation(), site(3), trace_suffix())
