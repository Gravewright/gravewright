"""HTTP action mapping and production log routing with opt-in diagnostics."""

import asyncio
import json
import logging
from types import ModuleType, SimpleNamespace
from uuid import uuid4

from asgiref.sync import iscoroutinefunction, sync_to_async
from asgiref.testing import ApplicationCommunicator
from django.core.handlers.asgi import ASGIHandler
from django.db import connection
from django.http import JsonResponse
from django.test import RequestFactory, TestCase, TransactionTestCase, override_settings
from django.urls import path

from config.action_log import ActionLogMiddleware
from config.server_log import ServerMessages
from gravewright.realtime import metrics


class HttpActionLogTests(TestCase):
    @override_settings(GRAVEWRIGHT_ACTION_LOG_ENABLED=True)
    def test_route_status_sql_and_ids_without_url_query_body_or_headers(self):
        campaign_id, user_id = uuid4(), uuid4()
        request = RequestFactory().post('/private-name?secret=PRIVATE', {'message': 'PRIVATE'},
                                        HTTP_AUTHORIZATION='Bearer PRIVATE')
        request.user = SimpleNamespace(pk=user_id)
        request.resolver_match = SimpleNamespace(view_name='gravewright.table.views.command')

        def view(request):
            middleware.process_view(request, view, [], {'campaign_id': campaign_id})
            with connection.cursor() as cursor:
                cursor.execute('SELECT %s', ['PRIVATE'])
            return JsonResponse({'message': 'PRIVATE'}, status=409)

        middleware = ActionLogMiddleware(view)
        with self.assertLogs(metrics.action_logger, 'INFO') as logs:
            self.assertEqual(middleware(request).status_code, 409)
        row = json.loads(logs.records[0].getMessage().removeprefix('Action '))
        self.assertEqual((row['kind'], row['name'], row['status'], row['outcome']),
                         ('http', request.resolver_match.view_name, 409, 'rejected'))
        self.assertEqual((row['table_id'], row['user_id']), (str(campaign_id), str(user_id)))
        self.assertEqual(row['sql_count'], 1)
        self.assertNotIn('PRIVATE', str(logs.output))
        self.assertNotIn('private-name', str(logs.output))
        with override_settings(GRAVEWRIGHT_ACTION_LOG_ENABLED=False), self.assertNoLogs(metrics.action_logger, 'INFO'):
            middleware(request)

    def test_production_filter_keeps_other_info_quiet(self):
        filter = ServerMessages()
        for name, level, allowed in [('gravewright.actions', logging.INFO, True),
                                     ('gravewright', logging.INFO, False),
                                     ('gravewright.database', logging.WARNING, True)]:
            self.assertEqual(filter.filter(logging.LogRecord(name, level, '', 0, 'probe', (), None)), allowed)


@override_settings(GRAVEWRIGHT_REALTIME_SLOW_MS=0)
class AsyncHttpActionLogTests(TransactionTestCase):
    def request(self, count=0):
        request = RequestFactory().get('/private-name?secret=PRIVATE')
        request.user = SimpleNamespace(pk=uuid4())
        request.resolver_match = SimpleNamespace(view_name='synthetic.http')
        request.query_count = count

        async def auser():
            return request.user

        request.auser = auser
        return request

    @override_settings(GRAVEWRIGHT_ACTION_LOG_ENABLED=False)
    async def test_disabled_middleware_keeps_async_response_and_context_untouched(self):
        async def view(request):
            await asyncio.sleep(0)
            self.assertIsNone(metrics._current.get())
            return JsonResponse({'ok': True})

        middleware = ActionLogMiddleware(view)
        self.assertTrue(iscoroutinefunction(middleware))
        with self.assertNoLogs(metrics.action_logger, 'INFO'):
            self.assertEqual((await middleware(self.request())).status_code, 200)
        self.assertIsNone(metrics._current.get())

    @override_settings(GRAVEWRIGHT_ACTION_LOG_ENABLED=True)
    async def test_concurrent_http_queries_keep_separate_counts_and_adapter_does_not_double_count(self):
        def query():
            with connection.cursor() as cursor:
                cursor.execute('SELECT %s', ['PRIVATE'])
                return cursor.fetchone()[0]

        async def view(request):
            middleware.process_view(request, view, [], {})
            # Exercise ordinary Django async ORM's adapter and the realtime
            # adapter under an HTTP context. Each statement is counted once.
            for _ in range(request.query_count):
                self.assertEqual(await sync_to_async(query, thread_sensitive=True)(), 'PRIVATE')
                await asyncio.sleep(0)
            self.assertEqual(await metrics.database_sync_to_async(query)(), 'PRIVATE')
            return JsonResponse({'ok': True}, status=202)

        middleware = ActionLogMiddleware(view)
        self.assertTrue(iscoroutinefunction(middleware))
        first, second = self.request(1), self.request(3)
        with self.assertLogs(metrics.action_logger, 'INFO') as logs:
            responses = await asyncio.gather(middleware(first), middleware(second))
        self.assertEqual([response.status_code for response in responses], [202, 202])
        rows = [json.loads(record.getMessage().removeprefix('Action ')) for record in logs.records]
        self.assertEqual(len(rows), 2)
        self.assertEqual({row['user_id']: row['sql_count'] for row in rows},
                         {str(first.user.pk): 2, str(second.user.pk): 4})
        self.assertEqual(len({row['trace_id'] for row in rows}), 2)
        for row in rows:
            self.assertEqual((row['name'], row['method'], row['status'], row['outcome']),
                             ('synthetic.http', 'GET', 202, 'completed'))
            self.assertGreaterEqual(row['sql_ms'], 0)
        self.assertNotIn('PRIVATE', str(logs.output))
        self.assertNotIn('private-name', str(logs.output))
        self.assertIsNone(metrics._current.get())

    @override_settings(GRAVEWRIGHT_ACTION_LOG_ENABLED=True)
    async def test_async_identity_fallback_resolves_lazy_user_on_worker(self):
        class LazyUser:
            @property
            def pk(self):
                with connection.cursor() as cursor:
                    cursor.execute('SELECT 1')
                return user_id

        async def view(request):
            return JsonResponse({'ok': True})

        user_id = uuid4()
        request = self.request()
        del request.auser
        request.user = LazyUser()
        with self.assertLogs(metrics.action_logger, 'INFO') as logs:
            self.assertEqual((await ActionLogMiddleware(view)(request)).status_code, 200)
        row = json.loads(logs.records[0].getMessage().removeprefix('Action '))
        self.assertEqual((row['user_id'], row['sql_count']), (str(user_id), 1))

    async def test_cancellation_propagates_without_loop_errors_and_restores_context(self):
        loop = asyncio.get_running_loop()
        previous_handler, unexpected = loop.get_exception_handler(), []
        loop.set_exception_handler(lambda _loop, context: unexpected.append(context))
        try:
            for enabled in (False, True):
                with self.subTest(enabled=enabled), override_settings(GRAVEWRIGHT_ACTION_LOG_ENABLED=enabled):
                    started = asyncio.Event()

                    async def view(request):
                        started.set()
                        await asyncio.Future()

                    logging_check = (self.assertLogs(metrics.action_logger, 'INFO') if enabled
                                     else self.assertNoLogs(metrics.action_logger, 'INFO'))
                    with logging_check as logs:
                        task = asyncio.create_task(ActionLogMiddleware(view)(self.request()))
                        await asyncio.wait_for(started.wait(), 2)
                        task.cancel()
                        with self.assertRaises(asyncio.CancelledError):
                            await task
                        await asyncio.sleep(0)
                    if enabled:
                        row = json.loads(logs.records[0].getMessage().removeprefix('Action '))
                        self.assertEqual(row['outcome'], 'cancelled')
                        self.assertNotIn('error_type', row)
                    self.assertIsNone(metrics._current.get())
            self.assertEqual(unexpected, [])
        finally:
            loop.set_exception_handler(previous_handler)

    @override_settings(GRAVEWRIGHT_ACTION_LOG_ENABLED=True)
    async def test_real_async_errors_propagate_and_are_logged_without_their_message(self):
        async def view(request):
            await asyncio.sleep(0)
            raise ValueError('PRIVATE failure')

        with self.assertLogs(metrics.action_logger, 'INFO') as logs:
            with self.assertRaisesRegex(ValueError, 'PRIVATE failure'):
                await ActionLogMiddleware(view)(self.request())
        row = json.loads(logs.records[0].getMessage().removeprefix('Action '))
        self.assertEqual((row['outcome'], row['error_type']), ('failed', 'ValueError'))
        self.assertNotIn('PRIVATE', str(logs.output))
        self.assertIsNone(metrics._current.get())

    async def test_real_asgi_middleware_chain_disconnect_does_not_leak_shielded_future_errors(self):
        async def view(request):
            request.scope['started'].set()
            try:
                await asyncio.Future()
            except asyncio.CancelledError:
                request.scope['cancelled'].set()
                raise

        urls = ModuleType('synthetic_action_log_urls')
        urls.urlpatterns = [path('cancel-probe/', view, name='cancel-probe')]
        loop = asyncio.get_running_loop()
        previous_handler, unexpected = loop.get_exception_handler(), []
        loop.set_exception_handler(lambda _loop, context: unexpected.append(context))
        try:
            for enabled in (False, True):
                with self.subTest(enabled=enabled), override_settings(
                    ROOT_URLCONF=urls, GRAVEWRIGHT_ACTION_LOG_ENABLED=enabled,
                    ALLOWED_HOSTS=['testserver'], NETWORK_ALLOWED_DOMAINS=[],
                ):
                    started, cancelled = asyncio.Event(), asyncio.Event()
                    communicator = ApplicationCommunicator(ASGIHandler(), {
                        'type': 'http', 'asgi': {'version': '3.0'}, 'http_version': '1.1',
                        'method': 'GET', 'path': '/cancel-probe/', 'raw_path': b'/cancel-probe/',
                        'query_string': b'', 'scheme': 'http',
                        'headers': [(b'host', b'testserver')],
                        'client': ('127.0.0.1', 12345), 'server': ('testserver', 80),
                        'started': started, 'cancelled': cancelled,
                    })
                    logging_check = (self.assertLogs(metrics.action_logger, 'INFO') if enabled
                                     else self.assertNoLogs(metrics.action_logger, 'INFO'))
                    with logging_check as logs:
                        await communicator.send_input({'type': 'http.request', 'body': b''})
                        await asyncio.wait_for(started.wait(), 3)
                        await communicator.send_input({'type': 'http.disconnect'})
                        await communicator.wait(timeout=3)
                        await asyncio.sleep(0)
                    self.assertTrue(cancelled.is_set())
                    self.assertTrue(communicator.output_queue.empty())
                    if enabled:
                        row = json.loads(logs.records[0].getMessage().removeprefix('Action '))
                        self.assertEqual((row['name'], row['outcome']), ('cancel-probe', 'cancelled'))
                    self.assertIsNone(metrics._current.get())
            self.assertEqual(unexpected, [])
        finally:
            loop.set_exception_handler(previous_handler)
