"""Write-lock diagnostics of the SQLite backend (config.db_sqlite3)."""

import json
import threading
import time
from contextlib import contextmanager

from django.db import connection, connections, transaction
from django.test import SimpleTestCase, TransactionTestCase, override_settings

from config.db_sqlite3.base import statement
from gravewright.realtime import metrics

HOLD_SECONDS = .3


class StatementLabelTests(SimpleTestCase):
    def test_labels_name_the_verb_and_table_but_never_values(self):
        self.assertEqual(statement('UPDATE "presence" SET "expires_at" = %s WHERE "id" = %s'),
                         'UPDATE:presence')
        self.assertEqual(statement('SELECT "a" FROM "tokens" INNER JOIN "scenes" ON 1'), 'SELECT:tokens')
        self.assertEqual(statement('INSERT INTO "receipts" ("value") VALUES (%s)'), 'INSERT:receipts')
        self.assertEqual(statement('DELETE FROM "leases" WHERE "expires_at" <= %s'), 'DELETE:leases')
        self.assertEqual(statement('BEGIN IMMEDIATE'), 'BEGIN')
        self.assertEqual(statement(None), '-')


@override_settings(GRAVEWRIGHT_DATABASE_SLOW_MS=150)
class WriteLockDiagnosticsTests(TransactionTestCase):
    """A real second connection holds SQLite's write lock, as a slow command would."""

    def setUp(self):
        with connection.cursor() as cursor:
            cursor.execute('CREATE TABLE IF NOT EXISTS lock_probe (value TEXT)')
            cursor.execute('DELETE FROM lock_probe')

    @contextmanager
    def holder(self):
        """Hold the write lock on another thread's connection for HOLD_SECONDS."""
        holding, failures = threading.Event(), []

        def hold_the_write_lock():
            try:
                with metrics.handler('command', name='tokens.command'):
                    with transaction.atomic():
                        with connection.cursor() as cursor:
                            cursor.execute('INSERT INTO lock_probe VALUES (%s)', ['holder-value'])
                        holding.set()
                        time.sleep(HOLD_SECONDS)
            except Exception as error:  # noqa: BLE001 - reported by the test thread
                failures.append(error)
                holding.set()
            finally:
                connections.close_all()

        thread = threading.Thread(target=hold_the_write_lock)
        thread.start()
        self.assertTrue(holding.wait(5))
        try:
            yield
        finally:
            thread.join(10)
        self.assertEqual(failures, [])

    def records(self, logs, prefix):
        return [record.getMessage() for record in logs.records if record.getMessage().startswith(prefix)]

    def test_quick_transactions_and_statements_are_not_reported(self):
        with self.assertNoLogs('gravewright.database'), override_settings(GRAVEWRIGHT_DATABASE_SLOW_MS=2000):
            with transaction.atomic(), connection.cursor() as cursor:
                cursor.execute('INSERT INTO lock_probe VALUES (%s)', ['quick'])
            with connection.cursor() as cursor:
                cursor.execute('SELECT COUNT(*) FROM lock_probe')

    @override_settings(GRAVEWRIGHT_ACTION_LOG_ENABLED=True)
    def test_a_waiting_statement_and_the_transaction_holding_the_lock_are_both_named(self):
        with self.assertLogs('gravewright.database', 'WARNING') as logs, \
                self.assertLogs(metrics.action_logger, 'INFO') as actions:
            with self.holder():
                # A presence renewal is a single UPDATE outside a transaction.
                with metrics.handler('presence'), connection.cursor() as cursor:
                    cursor.execute('UPDATE lock_probe SET value = %s', ['waiter-value'])
        waits = self.records(logs, 'Slow database statement')
        self.assertEqual(len(waits), 1, logs.output)
        self.assertIn('statement=UPDATE:lock_probe', waits[0])
        self.assertIn('operation=presence/-', waits[0])
        self.assertIn('site=config/test_db_sqlite3.py:', waits[0])
        held = self.records(logs, 'Slow database transaction')
        self.assertEqual(len(held), 1, logs.output)
        self.assertIn('operation=command/tokens.command', held[0])
        self.assertIn('sql_count=1', held[0])
        self.assertIn('outcome=commit', held[0])
        self.assertIn('hold_the_write_lock', held[0])
        self.assertGreaterEqual(float(held[0].split('held_ms=')[1].split()[0]), HOLD_SECONDS * 1000 * .9)
        for message in logs.output:
            self.assertNotIn('holder-value', message)
            self.assertNotIn('waiter-value', message)
        traces = {json.loads(record.getMessage().removeprefix('Action '))['trace_id']
                  for record in actions.records}
        self.assertEqual(len(traces), 2)
        for message in (waits[0], held[0]):
            self.assertIn(message.split('trace_id=')[1], traces)

    def test_a_transaction_that_waited_for_the_lock_reports_its_wait(self):
        with self.assertLogs('gravewright.database', 'WARNING') as logs:
            with self.holder():
                with transaction.atomic(), connection.cursor() as cursor:
                    cursor.execute('INSERT INTO lock_probe VALUES (%s)', ['second'])
        waited = [message for message in self.records(logs, 'Slow database transaction')
                  if 'test_a_transaction_that_waited' in message]
        self.assertEqual(len(waited), 1, logs.output)
        self.assertGreaterEqual(float(waited[0].split('wait_ms=')[1].split()[0]), 100)
        self.assertIn('operation=-', waited[0])

    def test_a_rollback_also_releases_and_reports_the_lock(self):
        with self.assertLogs('gravewright.database', 'WARNING') as logs:
            with self.assertRaises(RuntimeError), transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute('INSERT INTO lock_probe VALUES (%s)', ['undone'])
                time.sleep(HOLD_SECONDS)
                raise RuntimeError('undo')
        self.assertIn('outcome=rollback', self.records(logs, 'Slow database transaction')[0])
        with connection.cursor() as cursor:
            cursor.execute('SELECT COUNT(*) FROM lock_probe')
            self.assertEqual(cursor.fetchone()[0], 0)
