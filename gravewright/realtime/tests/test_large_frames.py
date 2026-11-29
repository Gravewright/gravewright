"""Messages over Daphne's frame limit arrive in parts; cached directories are not resent."""

import asyncio
import hashlib
import json
from unittest.mock import AsyncMock, patch

from channels.db import database_sync_to_async as db
from django.test import TestCase, TransactionTestCase, override_settings

from gravewright.accounts.models import User
from gravewright.campaigns.models import Campaign, Membership
from gravewright.realtime import consumers, projections
from gravewright.realtime.consumers import TableConsumer
from gravewright.realtime.models import PresenceConnection
from gravewright.realtime.tests import test_sockets as sockets
from gravewright.table import domain

# Daphne's default websocket_max_message_size, which also bounds what clients send.
DAPHNE_LIMIT = 1024 * 1024


def directory(entries, name='Ação "Livro"'):
    """A compendium directory as large as an installed book collection."""
    return {'isGM': True, 'packs': [{'id': 'native:pack', 'name': name, 'shared': False, 'locked': True,
                                     'version': 1, 'systemId': 'system', 'entries': [
                                         {'id': f'{index:08d}-entry', 'name': f'Criatura {index} «ação»',
                                          'kind': 'actor', 'type': 'npc', 'version': 1}
                                         for index in range(entries)]}]}


def joined(texts):
    """The messages a browser handles after joining frame parts (realtime-state.js)."""
    messages, parts = [], {}
    for text in texts:
        message = json.loads(text)
        if message['type'] != 'frame.part':
            messages.append(message)
            continue
        part = message['payload']
        parts.setdefault(part['id'], []).append(part)
        if len(parts[part['id']]) == part['count']:
            assert [row['index'] for row in parts[part['id']]] == list(range(part['count']))
            messages.append(json.loads(''.join(row['data'] for row in parts.pop(part['id']))))
    assert not parts
    return messages


class EmitTests(TestCase):
    def consumer(self):
        consumer = TableConsumer()
        consumer.campaign_id = 'campaign'
        consumer.send = AsyncMock()
        return consumer

    def texts(self, consumer):
        return [call.kwargs['text_data'] for call in consumer.send.await_args_list]

    async def test_small_message_is_one_frame(self):
        consumer = self.consumer()
        self.assertTrue(await consumer.emit('chat.message', {'text': 'olá'}))
        self.assertEqual(self.texts(consumer), [json.dumps({'type': 'chat.message', 'payload': {'text': 'olá'}})])

    async def test_large_message_travels_in_parts_below_the_daphne_limit(self):
        consumer = self.consumer()
        payload = {'module': 'compendiums', 'state': directory(9000)}
        self.assertGreater(len(json.dumps(payload)), DAPHNE_LIMIT)
        self.assertTrue(await consumer.emit('resources.state', payload))
        texts = self.texts(consumer)
        self.assertGreater(len(texts), 1)
        self.assertTrue(all(len(text.encode('utf-8')) < DAPHNE_LIMIT for text in texts))
        self.assertEqual(len({json.loads(text)['payload']['id'] for text in texts}), 1)
        self.assertEqual(joined(texts), [{'type': 'resources.state', 'payload': payload}])

    async def test_parts_of_escaped_text_stay_below_the_daphne_limit(self):
        # Quotes and backslashes double again when a part's slice is escaped.
        consumer = self.consumer()
        payload = {'text': '"\\' * 600_000}
        await consumer.emit('chat.message', payload)
        texts = self.texts(consumer)
        self.assertTrue(all(len(text.encode('utf-8')) < DAPHNE_LIMIT for text in texts))
        self.assertEqual(joined(texts), [{'type': 'chat.message', 'payload': payload}])

    async def test_message_over_the_limit_is_logged_and_not_sent(self):
        consumer = self.consumer()
        with patch.object(consumers, 'MAX_MESSAGE_BYTES', 1000), self.assertLogs(consumers.logger, 'WARNING') as logs:
            self.assertFalse(await consumer.emit('resources.state', {'secret': 'x' * 2000}))
        consumer.send.assert_not_awaited()
        self.assertIn('resources.state', logs.output[0])
        self.assertNotIn('xxxx', logs.output[0])


class CachedDirectoryTests(TestCase):
    """The browser keeps compendium directories; an unchanged one is not sent again."""

    def consumer(self):
        consumer = TableConsumer()
        consumer.campaign_id = 'campaign'
        consumer.emit = AsyncMock(return_value=True)
        return consumer

    def payload(self, state):
        return {'module': 'compendiums', 'sceneId': None, 'state': state}

    def digest(self, payload):
        return hashlib.sha256(projections.canonical(payload).encode()).hexdigest()

    def frames(self, consumer):
        frames = [call.args for call in consumer.emit.await_args_list]
        consumer.emit.reset_mock()
        return frames

    async def test_directory_carries_its_digest_and_is_not_resent_to_its_copy(self):
        consumer = self.consumer()
        first = self.payload(directory(3))
        self.assertTrue(await consumer.emit_projection('resources.state', ('compendiums', None), first))
        self.assertEqual(self.frames(consumer), [('resources.state', {**first, 'digest': self.digest(first)})])
        # Identical projections send nothing, as before.
        await consumer.emit_projection('resources.state', ('compendiums', None), first)
        self.assertEqual(self.frames(consumer), [])
        # A resubscription forgets what was sent, yet the browser still holds that copy.
        consumer.forget_projections('resources.state')
        await consumer.emit_projection('resources.state', ('compendiums', None), first)
        self.assertEqual(self.frames(consumer), [('resources.state', {
            'module': 'compendiums', 'sceneId': None, 'unchanged': True, 'digest': self.digest(first)})])
        # A change is sent whole with its new digest, and becomes the copy.
        changed = self.payload(directory(4))
        await consumer.emit_projection('resources.state', ('compendiums', None), changed)
        self.assertEqual(self.frames(consumer), [('resources.state', {**changed, 'digest': self.digest(changed)})])
        self.assertEqual(consumer.client_copies(), {'compendiums': self.digest(changed)})

    async def test_unsent_directory_keeps_the_previous_copy(self):
        consumer = self.consumer()
        first, changed = self.payload(directory(3)), self.payload(directory(4))
        await consumer.emit_projection('resources.state', ('compendiums', None), first)
        consumer.emit.return_value = False
        self.assertFalse(await consumer.emit_projection('resources.state', ('compendiums', None), changed))
        self.assertNotIn(('resources.state', ('compendiums', None)), consumer.sent_projections)
        self.assertEqual(consumer.client_copies(), {'compendiums': self.digest(first)})

    async def test_other_resources_have_no_digest(self):
        consumer = self.consumer()
        items = {'module': 'items', 'sceneId': None, 'state': {'items': []}}
        await consumer.emit_projection('resources.state', ('items', None), items)
        self.assertEqual(self.frames(consumer), [('resources.state', items)])


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class DirectorySubscriptionTests(TransactionTestCase):
    def setUp(self):
        self.gm = User.objects.create_user('frames-gm@example.test', 'password-12345', name='GM')
        self.campaign = Campaign.objects.create(owner=self.gm, name='Frames')
        self.member = Membership.objects.create(campaign=self.campaign, user=self.gm, role='gm')

    def consumer(self):
        consumer = TableConsumer()
        consumer.campaign_id, consumer.user_id, consumer.member = self.campaign.pk, self.gm.pk, self.member
        consumer.authorized = AsyncMock(return_value=True)
        consumer.send, consumer.close = AsyncMock(), AsyncMock()
        return consumer

    async def sync(self, consumer, module='compendiums', **extra):
        consumer.send.reset_mock()
        payload = {'module': module, 'sceneId': None, **extra}
        await consumer.route('resources.sync', payload, json.dumps({'payload': payload}), 0)
        return joined([call.kwargs['text_data'] for call in consumer.send.await_args_list])

    async def test_resubscription_names_its_copy(self):
        state = directory(9000)
        with patch.object(domain, 'state', return_value=state):
            consumer = await db(self.consumer)()
            [full] = await self.sync(consumer)
            self.assertEqual(full['payload']['state'], state)
            digest = full['payload']['digest']
            # A later socket of the same browser names the copy it kept.
            later = await db(self.consumer)()
            self.assertEqual(await self.sync(later, cached=digest), [{'type': 'resources.state', 'payload': {
                'module': 'compendiums', 'sceneId': None, 'unchanged': True, 'digest': digest}}])
            # A request without a valid copy receives the directory whole.
            for cached in (None, digest.upper(), '../' + digest[3:], 7):
                [frame] = await self.sync(await db(self.consumer)(), cached=cached)
                self.assertEqual(frame['payload']['state'], state)
            # The browser discarded its copy: the same socket must send it again.
            [again] = await self.sync(later)
            self.assertEqual(again['payload']['state'], state)
            # A digest named for an uncached module is ignored.
            items = await db(self.consumer)()
            with patch.object(domain, 'state', return_value={'items': []}):
                [frame] = await self.sync(items, module='items', cached=digest)
            self.assertNotIn('digest', frame['payload'])
            self.assertEqual(items.client_copies(), {})

    async def test_too_large_directory_is_reported_unavailable_and_the_socket_stays_open(self):
        with patch.object(domain, 'state', return_value=directory(9000)), \
                patch.object(consumers, 'MAX_MESSAGE_BYTES', DAPHNE_LIMIT), self.assertLogs(consumers.logger, 'WARNING'):
            consumer = await db(self.consumer)()
            frames = await self.sync(consumer)
        self.assertEqual(frames, [{'type': 'resources.state', 'payload': {
            'module': 'compendiums', 'sceneId': None, 'state': {}, 'unavailable': True, 'code': 'too_large'}}])
        consumer.close.assert_not_awaited()


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'],
                   CHANNEL_LAYERS={'default': {'BACKEND': 'channels.layers.InMemoryChannelLayer'}},
                   GRAVEWRIGHT_HEARTBEAT_SECONDS=.1, GRAVEWRIGHT_PRESENCE_TTL=2,
                   ALLOWED_HOSTS=['testserver'])
class FailedHandlerTests(TransactionTestCase):
    """An unexpected handler failure still releases the socket's lanes, groups and lease."""

    setUp = sockets.SocketTests.setUp
    socket = sockets.SocketTests.socket
    event = sockets.SocketTests.event
    finish = sockets.SocketTests.finish

    async def test_failed_handler_runs_disconnect_cleanup(self):
        socket = self.socket(self.gm)
        self.assertTrue((await socket.connect(timeout=5))[0])
        await self.event(socket, 'chat.history')
        self.assertEqual(await db(PresenceConnection.objects.count)(), 1)
        original = TableConsumer.route

        async def route(consumer, kind, *args):
            if kind == 'api.watch':
                raise RuntimeError('handler failed')
            return await original(consumer, kind, *args)

        with patch.object(TableConsumer, 'route', route):
            await socket.send_json_to({'type': 'api.watch', 'payload': {}})
            with self.assertRaisesRegex(RuntimeError, 'handler failed'):
                for _ in range(100):
                    await socket.receive_output(timeout=3)
        self.sockets.remove(socket)
        self.assertEqual(await db(PresenceConnection.objects.count)(), 0)
        for _ in range(40):
            lanes = [task for task in asyncio.all_tasks()
                     if task.get_name().startswith('gravewright-') and not task.done()]
            if not lanes:
                break
            await asyncio.sleep(.05)
        self.assertEqual(lanes, [])


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'],
                   CHANNEL_LAYERS={'default': {'BACKEND': 'channels.layers.InMemoryChannelLayer'}},
                   GRAVEWRIGHT_HEARTBEAT_SECONDS=.1, GRAVEWRIGHT_PRESENCE_TTL=2,
                   ALLOWED_HOSTS=['testserver'])
class ClientFrameLimitTests(TransactionTestCase):
    """An oversized client frame closes the socket with a code Daphne can send."""

    setUp = sockets.SocketTests.setUp
    socket = sockets.SocketTests.socket
    event = sockets.SocketTests.event
    finish = sockets.SocketTests.finish

    def test_close_codes_are_application_codes(self):
        # Autobahn, Daphne's WebSocket layer, refuses any other code from an application
        # ("invalid close code"), so 1009 raised instead of closing.
        for code in (consumers.TOO_LARGE, consumers.INVALID_FRAME):
            self.assertTrue(3000 <= code <= 4999, code)

    async def closed(self, socket):
        for _ in range(100):
            frame = await socket.receive_output(timeout=3)
            if frame['type'] == 'websocket.close':
                return frame['code']
        self.fail('The socket stayed open')

    async def test_joined_announces_limits_and_oversized_frames_close_with_too_large(self):
        from django.conf import settings
        try:
            for kind, size, limit in (('resources.command', consumers.SMALL_FRAME_BYTES, 'small'),
                                      ('maps.command', settings.WS_MAX_MESSAGE_BYTES, 'message')):
                with self.subTest(kind=kind):
                    socket = self.socket(self.gm)
                    self.assertTrue((await socket.connect(timeout=5))[0])
                    limits = (await self.event(socket, 'table.joined'))['limits']
                    self.assertEqual(limits, {'messageBytes': settings.WS_MAX_MESSAGE_BYTES,
                                              'smallFrameBytes': consumers.SMALL_FRAME_BYTES,
                                              'largeFrameTypes': sorted(consumers.LARGE_FRAME_TYPES)})
                    self.assertEqual(limit == 'message', kind in limits['largeFrameTypes'])
                    payload = {'module': 'clocks', 'action': 'create', 'requestId': 'r', 'data': {'text': 'x' * size}}
                    await socket.send_json_to({'type': kind, 'payload': payload})
                    self.assertEqual(await self.closed(socket), consumers.TOO_LARGE)
                    self.sockets.remove(socket)
        finally:
            await self.finish()
