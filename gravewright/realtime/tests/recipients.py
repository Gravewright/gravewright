"""Follow what one table member receives, from first projection to reconnection."""

import json
from unittest.mock import AsyncMock

from asgiref.sync import async_to_sync
from django.test import Client

from gravewright.maps import services as maps
from gravewright.maps.services import member
from gravewright.realtime import projections
from gravewright.realtime.consumers import TableConsumer
from gravewright.table import domain


class Recipient:
    """One member's socket: every frame, and the state a browser rebuilds from it."""

    def __init__(self, campaign, user, scene):
        self.campaign, self.user, self.scene = campaign, user, scene
        self.frames = []
        self.states = {}
        self.connect()

    def connect(self):
        self.consumer = TableConsumer()
        self.consumer.emit = AsyncMock()

    def _deliver(self, kind, key, payload):
        self.consumer.emit.reset_mock()
        async_to_sync(self.consumer.emit_projection)(kind, key, payload)
        sent = [call.args[1] for call in self.consumer.emit.await_args_list]
        self.frames += sent
        return sent[0] if sent else None

    def resource(self, name):
        scene_id = str(self.scene.pk)
        state = domain.state(self.campaign.pk, self.user.pk, name, scene_id)
        frame = self._deliver('resources.state', (name, scene_id),
                              {'module': name, 'sceneId': scene_id, 'state': state})
        if frame and 'state' in frame:
            received = frame['state']
            self.states[name] = (projections.apply(self.states[name], received)
                                 if received.get('delta') else received)
        return self.states.get(name)

    def layers(self):
        from gravewright.maps.objects import layer_state
        who = member(self.campaign.pk, self.user.pk)
        state = layer_state(maps.scene(str(self.scene.pk), who), who)
        frame = self._deliver('maps.layers', state['sceneId'], state)
        if frame:
            self.states['layers'] = (projections.apply(self.states['layers'], frame)
                                     if frame.get('delta') else frame)
        return self.states.get('layers')

    def http(self, name):
        client = Client()
        client.force_login(self.user)
        response = client.get(f'/api/containers/{self.campaign.pk}/modules-native/{name}',
                              {'sceneId': str(self.scene.pk)})
        assert response.status_code == 200, response.content
        return response.json()

    def traffic(self):
        return json.dumps(self.frames, default=str)
