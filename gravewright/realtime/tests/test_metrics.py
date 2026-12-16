"""Regression coverage for realtime observations without user-content logging."""

import asyncio
import json
import os
import uuid
from unittest.mock import patch

from channels.exceptions import StopConsumer

from django.db import connection
from django.test import SimpleTestCase, TransactionTestCase, override_settings

from config.engine import configure
from gravewright.realtime import metrics
from gravewright.administration.test_configuration import IsolatedConfiguration
from gravewright.administration.configuration import save


class MetricsConfigurationTests(SimpleTestCase):
    def test_default_disabled_and_invalid_thresholds(self):
        with patch.dict(os.environ):
            os.environ.pop('GRAVEWRIGHT_REALTIME_SLOW_MS', None)
            os.environ.pop('GRAVEWRIGHT_ACTION_LOG_ENABLED', None)
            self.assertEqual(configure()['GRAVEWRIGHT_REALTIME_SLOW_MS'], 500)
            self.assertIs(configure()['GRAVEWRIGHT_ACTION_LOG_ENABLED'], False)
        for value in ('0', '12'):
            with patch.dict(os.environ, {'GRAVEWRIGHT_REALTIME_SLOW_MS': value}):
                self.assertEqual(configure()['GRAVEWRIGHT_REALTIME_SLOW_MS'], int(value))
        for value in ('-1', 'invalid'):
            with patch.dict(os.environ, {'GRAVEWRIGHT_REALTIME_SLOW_MS': value}):
                with self.assertRaises(ValueError):
                    configure()

    @override_settings(GRAVEWRIGHT_REALTIME_SLOW_MS=10)
    def test_warning_includes_queue_sql_and_wire_cost_without_content(self):
        with patch.object(metrics, 'monotonic', side_effect=[2, 2.025]):
            with self.assertLogs(metrics.logger, 'WARNING') as logs:
                with metrics.handler('private message', arrived_at=1.9) as measured:
                    metrics.frame('á-secret')
                    metrics.database_busy()
        self.assertAlmostEqual(measured.queue_ms, 100)
        self.assertAlmostEqual(measured.handler_ms, 25)
        self.assertEqual((measured.frames, measured.bytes, measured.lock_errors), (1, 9, 1))
        output = ' '.join(logs.output)
        self.assertIn('database busy kind=handler', output)
        self.assertIn('sql_count=0', output)
        self.assertNotIn('private', output)
        self.assertNotIn('secret', output)

    @override_settings(GRAVEWRIGHT_REALTIME_SLOW_MS=0)
    def test_disable_slow_warning_keeps_busy_warning_and_restores_context(self):
        with self.assertLogs(metrics.logger, 'WARNING') as logs:
            with metrics.handler('command'):
                metrics.database_busy()
        self.assertEqual(len(logs.output), 1)
        self.assertIsNone(metrics._current.get())


class MetricsDatabaseTests(TransactionTestCase):
    @override_settings(GRAVEWRIGHT_REALTIME_SLOW_MS=0)
    async def test_queries_cross_thread_boundary_and_concurrent_handlers_stay_separate(self):
        def query():
            with connection.cursor() as cursor:
                cursor.execute('SELECT 1')
                return cursor.fetchone()[0]

        async def operation(count):
            with metrics.handler('command') as measured:
                for _ in range(count):
                    self.assertEqual(await metrics.database_sync_to_async(query)(), 1)
                    await asyncio.sleep(0)
                metrics.frame(b'{}')
            return measured

        first, second = await asyncio.gather(operation(1), operation(3))
        self.assertEqual((first.sql_count, second.sql_count), (1, 3))
        self.assertEqual((first.frames, second.frames), (1, 1))
        self.assertGreaterEqual(first.sql_ms, 0)
        self.assertIsNone(metrics._current.get())


@override_settings(GRAVEWRIGHT_REALTIME_SLOW_MS=0, GRAVEWRIGHT_ACTION_LOG_ENABLED=False)
class DetailedActionTests(IsolatedConfiguration, SimpleTestCase):
    def test_live_toggle_and_untrusted_fields(self):
        with self.assertNoLogs(metrics.action_logger, 'INFO'):
            with metrics.handler('command', name='resources.sync') as measured:
                metrics.command_details({'module': 'audio'})
        self.assertIsNone(measured.trace_id)
        self.assertEqual(measured.details, {})
        save(0, {'GRAVEWRIGHT_ACTION_LOG_ENABLED': True})
        request_id = str(uuid.uuid4())
        with self.assertLogs(metrics.action_logger, 'INFO') as logs:
            with metrics.handler('command', name='resources.sync'):
                metrics.command_details({'module': 'audio', 'requestId': request_id,
                                         'action': 'PRIVATE\nFORGED', 'mapId': 'PRIVATE', 'text': 'PRIVATE'})
        row = json.loads(logs.records[0].getMessage().removeprefix('Action '))
        self.assertEqual((row['module'], row['request_id'], row['action']), ('audio', request_id, 'unknown'))
        self.assertNotIn('PRIVATE', logs.output[0])
        self.assertEqual(row['outcome'], 'completed')
        with self.assertNoLogs(metrics.action_logger, 'INFO'):
            with metrics.handler('command', name='resources.sync'):
                save(1, {'GRAVEWRIGHT_ACTION_LOG_ENABLED': False})
            with metrics.handler('command', name='resources.sync'):
                pass

    @override_settings(GRAVEWRIGHT_ACTION_LOG_ENABLED=True)
    async def test_concurrent_contexts_errors_and_cancellation(self):
        async def run(module):
            with metrics.handler('command', name='resources.sync'):
                metrics.command_details({'module': module})
                await asyncio.sleep(0)
        with self.assertLogs(metrics.action_logger, 'INFO') as logs:
            await asyncio.gather(run('audio'), run('cards'))
            with self.assertRaisesRegex(ValueError, 'PRIVATE'):
                with metrics.handler('command', name='dice.roll'):
                    raise ValueError('PRIVATE')
            with self.assertRaises(asyncio.CancelledError):
                with metrics.handler('command', name='resources.sync'):
                    raise asyncio.CancelledError()
            with self.assertRaises(StopConsumer):
                with metrics.handler('disconnect'):
                    raise StopConsumer()
        rows = [json.loads(r.getMessage().removeprefix('Action ')) for r in logs.records]
        self.assertEqual({r['module'] for r in rows[:2]}, {'audio', 'cards'})
        self.assertEqual(len({r['trace_id'] for r in rows}), 5)
        self.assertEqual([r['outcome'] for r in rows[2:]], ['failed', 'cancelled', 'completed'])
        self.assertEqual(rows[2]['error_type'], 'ValueError')
        self.assertNotIn('PRIVATE', str(logs.output))
        self.assertIsNone(metrics._current.get())

    @override_settings(GRAVEWRIGHT_ACTION_LOG_ENABLED=True)
    def test_dice_summary_never_logs_faces_or_expressions(self):
        from gravewright.dice.engine import evaluate
        with self.assertLogs(metrics.action_logger, 'INFO') as logs:
            with metrics.handler('command', name='dice.roll'):
                with metrics.phase('evaluate'):
                    metrics.dice_summary(evaluate('99d100', 2))
            with metrics.handler('command', name='dice.roll'):
                metrics.dice_summary(evaluate('4dF'))
        rows = [json.loads(r.getMessage().removeprefix('Action ')) for r in logs.records]
        self.assertEqual((rows[0]['dice'], rows[0]['dice_draws'], rows[0]['repeat']), ({'100': 198}, 198, 2))
        self.assertEqual(rows[1]['dice'], {'F': 4})
        self.assertGreaterEqual(rows[0]['evaluate_ms'], 0)
        for private in ('99d100', 'faces', 'expression', 'selection', 'sourceSpan'):
            self.assertNotIn(private, str(logs.output))
