"""Unseen tokens never leave the server, whichever path a member uses to ask."""
import json
import uuid

from django.test import Client, TestCase

from gravewright.maps.services import MapError
from gravewright.realtime import projections

from . import services
from .test_visibility import SightScene


class SnapshotTests(SightScene, TestCase):
    def setUp(self):
        super().setUp()
        self.wall(3)
        self.unseen = self.enemy(5)
        self.near = self.enemy(2)

    def rows(self, user=None):
        return services.state(self.campaign.pk, (user or self.player).pk, str(self.scene.pk))

    def command(self, action, data, user=None):
        return services.command(self.campaign.pk, (user or self.player).pk, action,
                                {"mapId": str(self.scene.pk), **data}, uuid.uuid4())

    def test_a_token_behind_a_wall_is_absent_from_every_snapshot(self):
        client = Client()
        client.force_login(self.player)
        answers = {
            "state": self.rows(),
            "http": client.get(f"/api/containers/{self.campaign.pk}/maps/{self.scene.pk}/tokens").json(),
            "command": self.command("move", {"id": str(self.token.pk), "gridX": 1, "gridY": 2, "expectedVersion": self.token.version}),
        }
        for name, answer in answers.items():
            with self.subTest(path=name):
                text = json.dumps(answer, default=str)
                self.assertNotIn(str(self.unseen.pk), text)
                self.assertIn(str(self.near.pk), text)
                self.assertIn(str(self.token.pk), text)

    def test_the_game_master_keeps_every_token(self):
        self.assertEqual(len(self.rows(self.gm)["tokens"]), 3)

    def test_asking_for_an_unseen_token_looks_like_asking_for_a_missing_one(self):
        def failure(token_id):
            with self.assertRaises(MapError) as caught:
                self.command("move", {"id": token_id, "gridX": 1, "gridY": 1, "expectedVersion": 1})
            return caught.exception.code, str(caught.exception)
        self.assertEqual(failure(str(self.unseen.pk)), failure(str(uuid.uuid4())))
        self.assertEqual(failure(str(self.near.pk))[0], "forbidden")

    def test_crossing_the_line_of_sight_travels_as_a_removal_and_a_complete_row(self):
        before = json.loads(json.dumps(self.rows(), default=str))
        self.near.grid_x, self.unseen.grid_x = 6, 2
        self.near.save()
        self.unseen.save()
        after = json.loads(json.dumps(self.rows(), default=str))
        frame = projections.delta("tokens.state", before, after)
        self.assertEqual(frame["removes"]["tokens"], [str(self.near.pk)])
        self.assertEqual([row["id"] for row in frame["upserts"]["tokens"]], [str(self.unseen.pk)])
        self.assertEqual(frame["upserts"]["tokens"][0]["gridX"], 2)
        self.assertNotIn(6, [row["gridX"] for row in after["tokens"]])
