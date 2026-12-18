import uuid
from copy import deepcopy

from channels.db import database_sync_to_async as db
from django.test import TransactionTestCase, override_settings

from gravewright.actors import services as actors
from gravewright.actors.models import Actor
from gravewright.journals.services import JournalError
from gravewright.maps.models import Broadcast, Scene, SceneObject
from gravewright.maps.services import DEFAULTS, MapError
from gravewright.pdf_system.schema import normalize
from gravewright.realtime.tests import test_sockets as fixtures

from . import services
from .models import Token


@override_settings(
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
    CHANNEL_LAYERS={"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}},
    ALLOWED_HOSTS=["testserver"],
    GRAVEWRIGHT_HEARTBEAT_SECONDS=0.1,
)
class TokenTests(TransactionTestCase):
    socket = fixtures.SocketTests.socket
    event = fixtures.SocketTests.event
    finish = fixtures.SocketTests.finish

    def setUp(self):
        fixtures.SocketTests.setUp(self)
        self.map = Scene.objects.create(
            campaign=self.campaign,
            name="Map",
            width=1400,
            height=1000,
            settings=DEFAULTS,
        )
        Broadcast.objects.create(campaign=self.campaign, scene=self.map)
        self.actor = Actor.objects.create(
            campaign=self.campaign,
            name="Hero",
            data=normalize({}),
            permissions={str(self.player.pk): "owner"},
        )

    def cmd(self, action, data, user=None, rid=None):
        return services.command(
            self.campaign.pk,
            (user or self.gm).pk,
            action,
            {"mapId": str(self.map.pk), **data},
            rid or uuid.uuid4(),
        )

    def place(self):
        self.cmd("place", {"actorId": str(self.actor.pk), "gridX": 1, "gridY": 1})
        return Token.objects.latest("created_at")

    def test_appearance_visibility_is_filtered_for_each_recipient(self):
        from gravewright.campaigns.models import Membership
        Membership.objects.create(campaign=self.campaign, user=self.outsider)
        self.actor.data['bars'] = {'bar_1': {'value': 7, 'max': 10}, 'bar_2': {'value': 3, 'max': 5}}
        self.actor.save()
        token = self.place()
        result = self.cmd('configure', {'tokenIds': [str(token.pk)], 'expectedVersion': token.version,
            'values': {'appearance': {'nameDisplay': 'always', 'showTurnIndicator': False,
                'bars': {'bar_1': {'visibility': 'owner', 'color': '#123456'},
                         'bar_2': {'visibility': 'gm', 'color': '#abcdef'}}}}})
        self.assertEqual(set(result['tokens'][0]['bars']), {'bar_1', 'bar_2'})
        owner = services.state(self.campaign.pk, self.player.pk, self.map.pk)['tokens'][0]
        other = services.state(self.campaign.pk, self.outsider.pk, self.map.pk)['tokens'][0]
        self.assertEqual(set(owner['bars']), {'bar_1'})
        self.assertEqual(owner['bars']['bar_1']['color'], '#123456')
        self.assertEqual(other['bars'], {})
        self.assertNotIn('appearance', owner)
        self.assertEqual(other['nameDisplay'], 'always')
        self.assertFalse(other['showTurnIndicator'])
        token.refresh_from_db()
        self.cmd('configure', {'tokenIds': [str(token.pk)], 'expectedVersion': token.version,
            'values': {'appearance': {'bars': {'bar_1': {'visibility': 'everyone'}}}}})
        other = services.state(self.campaign.pk, self.outsider.pk, self.map.pk)['tokens'][0]
        self.assertEqual(set(other['bars']), {'bar_1'})
        self.assertEqual(other['bars']['bar_1']['color'], '#123456')

    def test_appearance_rejects_invalid_values_unauthorized_writes_and_conflicts(self):
        token = self.place()
        for value in ({'nameDisplay': 'unknown'}, {'showTurnIndicator': 1}, {'bars': []},
                      {'bars': {'bar_3': {}}}, {'bars': {'bar_1': {'visibility': 'all'}}},
                      {'bars': {'bar_1': {'color': 'red'}}}, {'extra': True}):
            with self.subTest(value=value), self.assertRaises(MapError):
                self.cmd('configure', {'tokenIds': [str(token.pk)], 'expectedVersion': token.version,
                    'values': {'appearance': value}})
            token.refresh_from_db()
            self.assertEqual(token.appearance, {})
        payload = {'tokenIds': [str(token.pk)], 'expectedVersion': token.version,
                   'values': {'appearance': {'nameDisplay': 'hover'}}}
        with self.assertRaises((MapError, JournalError)):
            self.cmd('configure', payload, self.player)
        self.cmd('configure', payload)
        with self.assertRaises(MapError):
            self.cmd('configure', payload)

    def test_appearance_survives_duplication_and_legacy_bar_visibility(self):
        self.actor.data['token']['display']['bar_1'] = False
        self.actor.save()
        token = self.place()
        row = self.cmd('configure', {'tokenIds': [str(token.pk)], 'expectedVersion': token.version,
            'values': {'appearance': {'nameDisplay': 'selected'}}})['tokens'][0]
        self.assertEqual(row['appearance']['bars']['bar_1']['visibility'], 'owner')
        copy = self.cmd('duplicate', {'tokenIds': [str(token.pk)]})['createdIds'][0]
        duplicate = Token.objects.get(pk=copy)
        self.assertEqual(duplicate.appearance['nameDisplay'], 'selected')
        self.assertEqual(duplicate.appearance['bars']['bar_1']['visibility'], 'owner')

    def test_link_promotion_snapshot_and_sheet_revisions(self):
        one = self.place()
        self.assertTrue(one.linked)
        two = self.place()
        one.refresh_from_db()
        self.assertFalse(one.linked)
        self.assertFalse(two.linked)
        view = actors.sheet(self.campaign.pk, self.player.pk, self.actor.pk, two.pk)
        data = deepcopy(view["data"])
        data["bars"]["bar_1"] = {"value": 7, "max": 10}
        actors.command(
            self.campaign.pk,
            self.player.pk,
            "sheet.save",
            {
                "actorId": str(self.actor.pk),
                "tokenId": str(two.pk),
                "data": data,
                "name": "Hero",
                "version": view["version"],
                "sheetVersion": view["sheetVersion"],
            },
            uuid.uuid4(),
        )
        two.refresh_from_db()
        one.refresh_from_db()
        self.actor.refresh_from_db()
        self.assertEqual(two.snapshot["bars"]["bar_1"]["value"], 7)
        self.assertEqual(one.snapshot["bars"]["bar_1"]["value"], 0)
        self.assertEqual(self.actor.data["bars"]["bar_1"]["value"], 0)
        with self.assertRaises(MapError):
            actors.command(
                self.campaign.pk,
                self.player.pk,
                "sheet.save",
                {"tokenId": str(two.pk), "data": data, "sheetVersion": 1},
                uuid.uuid4(),
            )
        data["token"]["size"] = 3
        with self.assertRaises(MapError):
            actors.command(
                self.campaign.pk,
                self.player.pk,
                "sheet.save",
                {"tokenId": str(two.pk), "data": data, "sheetVersion": 2},
                uuid.uuid4(),
            )

    def test_control_collision_path_elevation_and_scope(self):
        t = self.place()
        SceneObject.objects.create(
            scene=self.map,
            kind="walls",
            data={
                "x1": 210,
                "y1": 0,
                "x2": 210,
                "y2": 500,
                "kind": "wall",
                "door_state": "closed",
                "movement_behavior": "block",
            },
        )
        value = {"id": str(t.pk), "gridX": 5, "gridY": 1, "expectedVersion": t.version}
        with self.assertRaises(MapError):
            self.cmd("move", value, self.player)
        self.cmd(
            "move",
            {**value, "path": [{"gridX": 1, "gridY": 8}, {"gridX": 5, "gridY": 8}]},
            self.player,
        )
        t.refresh_from_db()
        self.assertEqual(t.grid_x, 5)
        with self.assertRaises(MapError):
            self.cmd("move", value, self.player)
        value.update(expectedVersion=t.version, gridX=1)
        self.cmd("move", value)  # GM crosses walls.
        t.refresh_from_db()
        self.cmd(
            "configure",
            {
                "tokenIds": [str(t.pk)],
                "expectedVersion": t.version,
                "values": {"locked": True},
            },
        )
        t.refresh_from_db()
        with self.assertRaises(MapError):
            self.cmd("move", {**value, "expectedVersion": t.version})
        with self.assertRaises(JournalError):
            services.state(self.campaign.pk, self.outsider.pk, self.map.pk)
        with self.assertRaises(MapError):
            self.cmd(
                "place",
                {"actorId": str(self.actor.pk), "gridX": float("nan"), "gridY": 0},
            )

    def test_gm_collision_option_applies_to_commands_and_drag_previews(self):
        from gravewright.maps.models import SceneState
        token = self.place()
        wall = SceneObject.objects.create(scene=self.map, kind="walls", data={
            "x1": 210, "x2": 210, "y1": 0, "y2": 500, "kind": "door",
            "door_state": "closed", "movement_behavior": "block",
        })
        env = SceneState.objects.create(scene=self.map, lighting={
            "mode": "dynamic", "restrict_gm_movement": True,
        })
        value = {"id": str(token.pk), "gridX": 5, "gridY": 1, "expectedVersion": token.version}
        for user in (self.gm, self.player):
            with self.assertRaisesMessage(MapError, "Movement blocked by a wall."):
                self.cmd("move", value, user)
            with self.assertRaisesMessage(MapError, "Movement blocked by a wall."):
                services.preview(self.campaign.pk, user.pk, self.map.pk, [value], {})
        token.refresh_from_db()
        self.assertEqual(token.grid_x, 1)
        # Routes around walls and open doors remain usable while testing as GM.
        route = {**value, "path": [[1, 8], [5, 8]]}
        self.assertEqual(services.preview(self.campaign.pk, self.gm.pk, self.map.pk, [route], {})[0]["gridX"], 5)
        wall.data["door_state"] = "open"
        wall.save()
        self.cmd("move", value)
        token.refresh_from_db()
        wall.data["door_state"] = "closed"
        wall.save()
        value.update(gridX=1, expectedVersion=token.version)
        for mode, enabled in (("dynamic", False), ("manual", True), ("none", True)):
            env.lighting.update(mode=mode, restrict_gm_movement=enabled)
            env.save()
            self.assertEqual(services.preview(self.campaign.pk, self.gm.pk, self.map.pk, [value], {})[0]["gridX"], 1)
            with self.assertRaisesMessage(MapError, "Movement blocked by a wall."):
                services.preview(self.campaign.pk, self.player.pk, self.map.pk, [value], {})
        self.cmd("move", value)

    def test_hidden_conditions_bars_and_vision_are_recipient_specific(self):
        t = self.place()
        self.cmd(
            "condition-add",
            {
                "tokenIds": [str(t.pk)],
                "label": "Secret",
                "kind": "negative",
                "visibility": "gm",
            },
        )
        t.refresh_from_db()
        who = services.member(self.campaign.pk, self.player.pk)
        self.assertEqual(services.project(t, who)["conditions"], [])
        self.assertEqual(len(services.vision(self.map, who)), 1)
        self.cmd("hidden", {"tokenIds": [str(t.pk)], "hidden": True})
        gm_tokens = services.state(self.campaign.pk, self.gm.pk, self.map.pk)["tokens"]
        self.assertEqual(next(row for row in gm_tokens if row['id'] == str(t.pk))['layer'], 'gm')
        self.assertEqual(
            services.state(self.campaign.pk, self.player.pk, self.map.pk)["tokens"], []
        )
        self.assertEqual(services.vision(self.map, who), [])
        with self.assertRaises(MapError):
            actors.sheet(self.campaign.pk, self.player.pk, self.actor.pk, t.pk)
        self.map.visibility = "gm"
        self.map.save()
        with self.assertRaises(MapError):
            services.state(self.campaign.pk, self.player.pk, self.map.pk)

    def test_condition_controls_require_ownership_and_preserve_gm_conditions(self):
        token = self.place()
        payload = {'tokenIds': [str(token.pk)], 'label': 'Poisoned',
                   'description': 'Disadvantage on checks.', 'kind': 'negative', 'visibility': 'everyone'}
        self.cmd('condition-add', payload, user=self.player)
        token.refresh_from_db()
        self.assertEqual(token.conditions[0]['description'], payload['description'])
        condition = token.conditions[0]['condition_id']
        self.cmd('condition-remove', {'tokenIds': [str(token.pk)], 'conditionId': condition}, user=self.player)
        token.refresh_from_db()
        self.assertEqual(token.conditions, [])
        for description in (None, 'x' * 4001):
            with self.assertRaises(MapError):
                self.cmd('condition-add', {**payload, 'description': description}, user=self.player)
        with self.assertRaises(MapError):
            self.cmd('condition-add', {**payload, 'visibility': 'gm'}, user=self.player)
        self.cmd('condition-add', {**payload, 'visibility': 'gm'})
        token.refresh_from_db()
        secret = token.conditions[0]['condition_id']
        with self.assertRaises(MapError):
            self.cmd('condition-remove', {'tokenIds': [str(token.pk)], 'conditionId': secret}, user=self.player)
        self.actor.permissions = {'default': 'read'}
        self.actor.save()
        with self.assertRaises(MapError):
            self.cmd('condition-add', payload, user=self.player)
        token.refresh_from_db()
        self.assertEqual([c['condition_id'] for c in token.conditions], [secret])

    def test_idempotent_move_duplicate_and_remove_preserve_actor(self):
        t = self.place()
        rid = uuid.uuid4()
        p = {"id": str(t.pk), "gridX": 2, "gridY": 2, "expectedVersion": 1}
        first = self.cmd("move", p, rid=rid)
        second = self.cmd("move", p, rid=rid)
        self.assertEqual(first, second)
        t.refresh_from_db()
        self.assertEqual(t.version, 2)
        copied = self.cmd("duplicate", {"tokenIds": [str(t.pk)]})["createdIds"]
        self.assertEqual(len(copied), 1)
        copy = Token.objects.get(pk=copied[0])
        self.assertFalse(copy.linked)
        self.cmd("remove", {"tokenIds": [str(t.pk), str(copy.pk)]})
        self.assertEqual(Token.objects.count(), 0)
        self.assertTrue(Actor.objects.filter(pk=self.actor.pk).exists())

    async def test_socket_motion_authorization_and_non_persistence(self):
        t = await db(self.place)()
        gm, player = self.socket(self.gm), self.socket(self.player)
        try:
            for s in (gm, player):
                self.assertTrue((await s.connect())[0])
                await self.event(s, "table.joined")
                await s.send_json_to(
                    {"type": "tokens.sync", "payload": {"mapId": str(self.map.pk)}}
                )
                await self.event(s, "tokens.state")
            packet = {
                "mapId": str(self.map.pk),
                "stream": str(uuid.uuid4()),
                "phase": "update",
                "positions": [
                    {
                        "id": str(t.pk),
                        "version": 1,
                        "gridX": 2,
                        "gridY": 2,
                        "path": [[1, 1], [2, 2]],
                    }
                ],
            }
            await player.send_json_to({"type": "token.drag", "payload": packet})
            received = await self.event(gm, "token.drag")
            self.assertEqual(received["positions"][0]["gridX"], 2)
            await db(t.refresh_from_db)()
            self.assertEqual(t.grid_x, 1)
            self.assertEqual(t.version, 1)
            await player.send_json_to(
                {"type": "token.drag", "payload": {**packet, "phase": "cancel"}}
            )
            self.assertEqual((await self.event(gm, "token.drag"))["phase"], "cancel")
            await player.send_json_to(
                {
                    "type": "tokens.command",
                    "payload": {
                        "requestId": str(uuid.uuid4()),
                        "action": "hidden",
                        "data": {
                            "mapId": str(self.map.pk),
                            "tokenIds": [str(t.pk)],
                            "hidden": True,
                        },
                    },
                }
            )
            self.assertEqual(
                (await self.event(player, "tokens.error"))["code"], "forbidden"
            )
        finally:
            await self.finish()
