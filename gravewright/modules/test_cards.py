"""Cards a module publishes stay readable, private to their readers and within limits."""
import json
import uuid

from django.core.files.base import ContentFile
from django.test import Client, TestCase

from gravewright.accounts.models import User
from gravewright.actors.models import Asset
from gravewright.campaigns.models import Membership
from gravewright.chat import services as chat
from gravewright.chat.models import Message
from gravewright.table.tests import test_modules as fixtures

from .test_live import MODULE, activate


class CardTests(TestCase):
    table_setup = fixtures.TableModuleTests.setUp

    def setUp(self):
        self.table_setup()
        self.scene.visibility = "players"
        self.scene.save()
        self.other = User.objects.create_user(email="other-card@example.test", password="a-long-password", name="Other")
        Membership.objects.create(campaign=self.campaign, user=self.other, role="player")
        self.revision = activate(self.campaign, MODULE)

    def post(self, payload, user=None, request_id=None):
        client = Client()
        client.force_login(user or self.gm)
        return client.post(f"/api/tables/{self.campaign.pk}/modules/{MODULE}/card", json.dumps({
            "payload": payload, "requestId": str(request_id or uuid.uuid4()), "moduleSetRevision": self.revision}),
            content_type="application/json")

    def card(self, payload, user=None):
        response = self.post(payload, user)
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()["value"]

    def readers(self):
        return {name for name in ("gm", "player", "other")
                if chat.history(self.campaign.pk, getattr(self, name).pk)}

    def test_a_card_keeps_readable_text_and_its_buttons(self):
        sent = self.card({"title": "Arin", "text": "Run <now>!", "buttons": [
            {"label": "Again", "action": "replay", "data": {"id": 3}}]}, self.player)
        self.assertEqual(sent["text"], "Arin\nRun <now>!")
        self.assertEqual(sent["metadata"]["card"]["buttons"],
                         [{"label": "Again", "action": "replay", "data": {"id": 3}, "for": "everyone"}])
        self.assertIn("Run &lt;now&gt;!", sent["html"])
        self.assertEqual(sent["from"]["name"], "Player")
        self.assertEqual(self.readers(), {"gm", "player", "other"})

    def test_a_card_names_only_a_stylesheet_of_its_own_package(self):
        self.assertIsNone(self.card({"title": "x"})["metadata"]["card"]["style"])
        for style in ("missing.css", "main.js", "../other/look.css", "https://example.test/look.css", {"color": "red"}, ""):
            with self.subTest(style=style):
                self.assertIn(self.post({"title": "x", "style": style}).status_code, (400, 404))
        self.assertEqual(Message.objects.count(), 1)

    def test_an_audience_limits_who_receives_the_card(self):
        self.card({"title": "x", "audience": "gm"})
        self.assertEqual(self.readers(), {"gm"})
        self.card({"title": "x", "audience": {"players": [str(self.player.pk)]}})
        self.assertEqual(self.readers(), {"gm", "player"})
        self.assertEqual(self.post({"title": "x", "audience": {"players": [str(uuid.uuid4())]}}).status_code, 404)

    def test_a_repeated_request_posts_once(self):
        request_id = uuid.uuid4()
        first, second = (self.post({"title": "x"}, request_id=request_id).json()["value"] for _ in range(2))
        self.assertEqual(first["id"], second["id"])
        self.assertEqual(Message.objects.count(), 1)

    def test_a_card_never_offers_a_picture_its_author_cannot_read(self):
        self.actor.permissions = {str(self.player.pk): "owner"}
        self.actor.save()
        Asset.objects.create(campaign=self.campaign, actor=self.actor, kind="portrait", name="hero.png",
                             file=ContentFile(b"picture", name="hero.png"))
        image = {"actor": str(self.actor.pk)}
        self.assertEqual(self.post({"title": "x", "image": image}, self.other).status_code, 404)
        sent = self.card({"title": "x", "image": image, "audience": {"players": [str(self.player.pk)]}})
        self.assertIs(sent["metadata"]["card"]["image"], True)
        self.assertNotIn(str(self.actor.pk), json.dumps(sent))
        for user, status in ((self.gm, 200), (self.player, 200), (self.other, 404)):
            client = Client()
            client.force_login(user)
            response = client.get(f"/api/tables/{self.campaign.pk}/card-images/{sent['id']}")
            if response.streaming:
                self.assertEqual(b"".join(response.streaming_content), b"picture")
            self.assertEqual(response.status_code, status)

    def test_bad_cards_are_refused(self):
        for payload, status in (({}, 400), ({"title": " "}, 400), ({"title": "x", "html": "<b>"}, 400),
                                ({"title": "x" * 121}, 400), ({"title": "x", "image": "../manifest.json"}, 400),
                                ({"title": "x", "image": "https://example.test/x.png"}, 400),
                                ({"title": "x", "buttons": [{"label": "x", "action": "no spaces"}]}, 400),
                                ({"title": "x", "buttons": [{"label": "x", "action": "a"}] * 7}, 429),
                                ({"title": "x", "buttons": [{"label": "x", "action": "a", "data": "x" * 3000}]}, 429)):
            with self.subTest(payload=str(payload)[:60]):
                self.assertEqual(self.post(payload).status_code, status)
        Membership.objects.filter(user=self.other).update(role="streamer")
        self.assertIn(self.post({"title": "x"}, self.other).status_code, (403, 404))
        self.assertEqual(Message.objects.count(), 0)

    def test_cards_share_the_chat_flood_limit(self):
        codes = [self.post({"title": "x"}).status_code for _ in range(21)]
        self.assertEqual(codes, [200] * 20 + [429])
