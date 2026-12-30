"""Shared playback is bounded, recipient-private and safe to retry after commit."""
from copy import deepcopy
import json
import uuid
from unittest.mock import patch

from django.core.files.base import ContentFile
from django.test import Client

from gravewright.audio.models import Track
from gravewright.audio.services import deliverable
from gravewright.campaigns.models import Membership
from gravewright.maps.models import SceneLevel, SceneLevelSelection
from . import presentations
from .models import ModuleSet, Package, Presentation, PresentationReceipt
from .test_live import LiveCase, MODULE


class PresentationTests(LiveCase):
    def setUp(self):
        super().setUp()
        self.body = {"sceneId": str(self.scene.pk), "duration": 5000, "objects": [
            {"id": "beam", "kind": "rect", "options": {"width": 80, "height": 20, "fill": "#00FF00", "x": 100},
             "keyframes": [{"at": 0, "x": 100}, {"at": 5000, "x": 300}]}]}
        self.now = 1000000
        timer = patch.object(presentations, "milliseconds", side_effect=lambda: self.now)
        timer.start(); self.addCleanup(timer.stop)

    def send(self, action, *, user=None, **payload):
        client = Client(); client.force_login(user or self.gm)
        data = {"action": action, "moduleSetRevision": self.revision, **payload}
        url = f"/api/tables/{self.campaign.pk}/modules/{MODULE}/presentations"
        if action in ("clock", "list"):
            return client.get(url, {"question": json.dumps(data)})
        data.setdefault("requestId", str(uuid.uuid4()))
        return client.post(url, json.dumps(data), content_type="application/json")

    def okay(self, action, **payload):
        response = self.send(action, **payload)
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()["value"]

    def play(self, **options):
        return self.okay("play", definition=self.body, options={"audience": "everyone", **options})

    def rows(self, user):
        return self.okay("list", user=user)

    def test_gm_publishes_and_every_audience_is_filtered_before_transport(self):
        item = self.play(audience={"players": [str(self.player.pk)]})
        self.assertEqual(item["startsAt"], self.now + 1000)
        self.assertEqual(len(self.rows(self.player)), 1)
        self.assertEqual(self.rows(self.other), [])
        self.assertEqual(self.rows(self.watcher), [])
        self.assertNotIn("audience", self.rows(self.player)[0])
        self.assertNotIn("preparation", self.rows(self.player)[0])
        self.assertEqual(self.send("play", user=self.player, definition=self.body).status_code, 403)

    def test_streamer_reads_clock_and_state_without_any_write_or_required_ack(self):
        item = self.play()
        self.assertEqual(self.rows(self.watcher)[0]["canAcknowledge"], False)
        self.assertNotIn(str(self.watcher.pk), Presentation.objects.get(pk=item["id"]).expected)
        self.assertEqual(self.okay("clock", user=self.watcher), {"receivedAt": self.now, "sentAt": self.now})
        self.assertEqual(self.send("ready", user=self.watcher, id=item["id"], ready=True).status_code, 403)

    def test_each_floor_keeps_other_floor_descriptions_private(self):
        level = SceneLevel.objects.create(scene=self.scene, name="Upper", bottom=3, top=6, visibility="players")
        self.body["levelId"] = str(level.pk)
        self.play()
        self.assertEqual(self.rows(self.player), [])
        SceneLevelSelection.objects.create(scene=self.scene, membership=Membership.objects.get(user=self.player, campaign=self.campaign), level=level)
        self.assertEqual(len(self.rows(self.player)), 1)
        level.visibility = "gm"; level.save()
        self.assertEqual(self.rows(self.player), [])

    def test_cancel_deadline_is_authoritative_even_without_a_running_coordinator(self):
        item = self.play(onUnready="cancel", preparationMs=500)
        self.okay("ready", id=item["id"], ready=True)
        self.now += 501
        self.assertEqual(self.rows(self.player)[0]["state"], "cancelled")
        self.assertEqual(self.send("ready", user=self.player, id=item["id"], ready=True).status_code, 409)
        self.assertEqual(self.send("resume", id=item["id"], expectedRevision=1).status_code, 409)

    def test_all_required_acks_allow_shared_start_and_default_policy_is_bounded(self):
        inactive = self.join("inactive-gm", "gm")
        inactive.is_active = False; inactive.save(update_fields=["is_active"])
        item = self.play(onUnready="cancel")
        self.assertNotIn(str(inactive.pk), Presentation.objects.get(pk=item["id"]).expected)
        for user in (self.gm, self.player, self.other):
            self.okay("ready", user=user, id=item["id"], ready=True)
        self.now += 1200
        row = self.rows(self.player)[0]
        self.assertTrue(row["prepared"])
        self.assertEqual((row["state"], row["currentPosition"]), ("playing", 200))
        second = self.play()
        self.now += 1100
        self.assertEqual(next(row for row in self.rows(self.player) if row["id"] == second["id"])["state"], "playing")

    def test_lost_play_reply_retries_exact_result_without_duplicate_objects(self):
        request = str(uuid.uuid4())
        first = self.okay("play", definition=self.body, requestId=request)
        self.now += 300
        second = self.okay("play", definition=self.body, requestId=request)
        self.assertEqual(first, second)
        self.assertEqual(Presentation.objects.count(), 1)
        self.assertEqual(PresentationReceipt.objects.count(), 1)
        self.assertEqual(self.send("play", definition={**self.body, "duration": 6000}, requestId=request).status_code, 409)

    def test_pause_resume_cancel_revisions_and_retries_use_the_same_timeline(self):
        item = self.play(); self.now += 1400
        request = str(uuid.uuid4())
        paused = self.okay("pause", id=item["id"], expectedRevision=1, requestId=request)
        self.assertEqual((paused["revision"], paused["position"], paused["state"]), (2, 400, "paused"))
        self.now += 500
        self.assertEqual(self.okay("pause", id=item["id"], expectedRevision=1, requestId=request), paused)
        self.assertEqual(self.send("resume", id=item["id"], expectedRevision=1).status_code, 409)
        resumed = self.okay("resume", id=item["id"], expectedRevision=2)
        self.assertEqual((resumed["position"], resumed["startsAt"]), (400, self.now + 250))
        self.now += 500
        self.assertEqual(self.rows(self.player)[0]["currentPosition"], 650)
        cancelled = self.okay("cancel", id=item["id"], expectedRevision=3)
        self.assertEqual((cancelled["state"], cancelled["revision"]), ("cancelled", 4))
        self.assertEqual(self.send("pause", id=item["id"], expectedRevision=4).status_code, 409)

    def test_two_gms_cannot_overwrite_one_anothers_revision(self):
        second = self.join("second-gm", "gm")
        item = self.play()
        self.okay("pause", id=item["id"], expectedRevision=1)
        self.assertEqual(self.send("cancel", user=second, id=item["id"], expectedRevision=1).status_code, 409)
        self.assertEqual(Presentation.objects.get(pk=item["id"]).state, "paused")

    def test_disabled_or_changed_package_is_not_resumed_or_delivered(self):
        item = self.play()
        selected = ModuleSet.objects.get(campaign=self.campaign)
        selected.modules = {}; selected.save()
        self.assertEqual(presentations.state(self.who), [])
        selected.modules = {MODULE: "2.0.0"}; selected.save()
        self.assertEqual(presentations.active(self.campaign.pk), [])
        self.assertEqual(Presentation.objects.get(pk=item["id"]).revision, 1)

    def test_malformed_unbounded_and_executable_descriptions_leave_no_presentation(self):
        variants = [
            {**self.body, "duration": True}, {**self.body, "duration": 600001},
            {**self.body, "objects": [self.body["objects"][0]] * 65},
            {**self.body, "objects": [{"id": "a", "kind": [], "options": {}}]},
            {**self.body, "objects": [{"id": "a", "kind": "text", "options": {"text": "x"}, "run": "bad()"}]},
            {**self.body, "objects": [{"id": "a", "kind": "rect", "options": {"width": 1, "height": 1, "fill": "#000"}, "filters": [{"type": "blur", "value": 999}]}]},
        ]
        for index, value in enumerate(variants):
            with self.subTest(index=index): self.assertEqual(self.send("play", definition=value).status_code, 429 if index == 2 else 400)
        self.assertEqual(Presentation.objects.count(), 0)

    def test_media_sources_are_own_package_paths_and_never_private_catalogs(self):
        value = {**self.body, "objects": [{"id": "a", "kind": "video", "options": {"width": 20, "height": 20}, "source": {"path": "media/clip.webm"}}]}
        result = self.okay("play", definition=value)
        self.assertIn(f"/api/module-packages/{MODULE}/1.0.0/", result["definition"]["objects"][0]["source"]["url"])
        for path in ("../../secret.webm", "https://example.test/clip.webm"):
            value["objects"][0]["source"]["path"] = path
            self.assertIn(self.send("play", definition=value).status_code, (400, 404))
        package = Package.objects.get(module_id=MODULE)
        package.manifest["privateFiles"] = [{"path": "media/clip.webm"}]; package.save()
        value["objects"][0]["source"]["path"] = "media/clip.webm"
        self.assertEqual(self.send("play", definition=value).status_code, 404)

    def test_audio_file_grant_follows_audience_and_ends_with_presentation(self):
        track = Track.objects.create(campaign=self.campaign, name="Synthetic silence", file=ContentFile(b"\0" * 16, name="test.wav"), content_type="audio/wav", kind="effect")
        self.body["sounds"] = [{"trackId": str(track.pk), "gain": .2}]
        item = self.play(audience={"players": [str(self.player.pk)]})
        self.assertTrue(deliverable(track, self.who))
        other = Membership.objects.get(campaign=self.campaign, user=self.other)
        self.assertFalse(deliverable(track, other))
        self.okay("cancel", id=item["id"], expectedRevision=1)
        self.assertFalse(deliverable(track, self.who))

    def test_retrying_ready_after_losing_audience_does_not_reveal_saved_description(self):
        item = self.play(audience={"players": [str(self.player.pk)]}); request = str(uuid.uuid4())
        self.okay("ready", user=self.player, id=item["id"], ready=True, requestId=request)
        Presentation.objects.filter(pk=item["id"]).update(audience={"kind": "gm"})
        self.assertEqual(self.send("ready", user=self.player, id=item["id"], ready=True, requestId=request).status_code, 404)

    def test_simultaneous_presentation_quota_and_finished_replacement(self):
        for _ in range(4): self.play()
        self.assertEqual(self.send("play", definition=self.body).status_code, 429)
        self.now += 6001
        self.play()
        self.assertEqual(Presentation.objects.count(), 5)

    def test_restored_campaign_keeps_retry_identity_but_does_not_resume_old_effects(self):
        from .execution import invalidate_campaign
        request = str(uuid.uuid4())
        item = self.okay("play", definition=self.body, requestId=request)
        invalidate_campaign(self.campaign)
        self.assertEqual(Presentation.objects.get(pk=item["id"]).state, "cancelled")
        self.assertEqual(self.send("play", definition=self.body, requestId=request).status_code, 409)
        self.assertEqual(Presentation.objects.count(), 1)

    def test_pausing_during_preparation_cannot_resume_before_its_fixed_deadline(self):
        item = self.play(preparationMs=5000)
        self.now += 100
        self.okay("pause", id=item["id"], expectedRevision=1)
        resumed = self.okay("resume", id=item["id"], expectedRevision=2)
        self.assertEqual(resumed["startsAt"], item["prepareUntil"])

    def test_ready_is_once_per_participant_and_original_retry_is_idempotent(self):
        item = self.play(); request = str(uuid.uuid4())
        first = self.okay("ready", user=self.player, id=item["id"], ready=True, requestId=request)
        self.assertEqual(self.okay("ready", user=self.player, id=item["id"], ready=True, requestId=request), first)
        self.assertFalse(self.rows(self.player)[0]["canAcknowledge"])
        self.assertEqual(self.send("ready", user=self.player, id=item["id"], ready=True).status_code, 409)

    def test_retained_finished_effects_do_not_refresh_live_state_on_every_token_move(self):
        self.play()
        self.assertTrue(presentations.follows_board(self.campaign.pk))
        self.now += 6001
        self.assertFalse(presentations.follows_board(self.campaign.pk))
        self.assertEqual(Presentation.objects.count(), 1)

    def test_definition_itself_must_fit_native_timeline_media_video_and_filter_budgets(self):
        tracks = [dict(deepcopy(self.body["objects"][0]), id=f"beam{index}") for index in range(33)]
        filters = [{"id": f"filtered{index}", "kind": "circle", "options": {"radius": 5, "fill": "#000"},
                    "filters": [{"type": "blur", "value": 1}] * 4} for index in range(9)]
        sprites = [{"id": f"image{index}", "kind": "sprite", "options": {}, "source": {"path": "image.png"}} for index in range(17)]
        videos = [{"id": f"video{index}", "kind": "video", "options": {}, "source": {"path": "clip.webm"}} for index in range(5)]
        for objects in (tracks, filters, sprites, videos):
            with self.subTest(kind=objects[0]["id"]):
                self.assertEqual(self.send("play", definition={**self.body, "objects": objects}).status_code, 429)
        self.assertEqual(Presentation.objects.count(), 0)
