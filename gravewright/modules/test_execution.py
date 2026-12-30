"""Durable SDK contracts: transaction failure, retry, handoff and hidden events."""
import json
import uuid
from copy import deepcopy
from datetime import timedelta

from django.test import Client, TestCase, TransactionTestCase
from django.utils import timezone

from gravewright.accounts.models import User
from gravewright.campaigns.models import Membership
from gravewright.chat.models import Message
from gravewright.tokens import services as tokens
from gravewright.tokens.test_visibility import SightScene
from .models import CommittedEvent, EventCursor, ModuleRecord, Operation, Package, Workflow
from .test_live import activate

MODULE = "example.execution"
DECLARATION = {"version": 1, "coordinator": "gm", "input": {"type": "object"}, "steps": {
    "choose": {"kind": "ask", "schema": {"type": "boolean"}},
    "roll": {"kind": "roll"}, "apply": {"kind": "commit"}, "save": {"kind": "checkpoint"}}}


class ExecutionTests(SightScene, TestCase):
    def setUp(self):
        SightScene.setUp(self)
        self.scene.visibility = "players"
        self.scene.save()
        self.revision = activate(self.campaign, MODULE)
        package = Package.objects.get(module_id=MODULE)
        package.manifest.update(workflows={"action": DECLARATION}, database={"version": 1, "collections": {
            "notes": {"fields": {"text": {"type": "string", "required": True}}}}})
        package.save()
        self.gm2 = User.objects.create_user(email="second-gm@execution.test", password="a-long-password", name="Second")
        Membership.objects.create(campaign=self.campaign, user=self.gm2, role="gm")

    def request(self, surface, action, payload=None, user=None, rid=None, error=None):
        client = Client()
        client.force_login(user or self.gm)
        body = {"action": action, "payload": payload or {}, "moduleSetRevision": self.revision}
        path = f"/api/tables/{self.campaign.pk}/modules/{MODULE}/{surface}"
        if action in {"get", "list", "read"}:
            response = client.get(path, {"question": json.dumps(body)})
        else:
            response = client.post(path, json.dumps({**body, "requestId": str(rid or uuid.uuid4())}), content_type="application/json")
        if error:
            self.assertGreaterEqual(response.status_code, 400, response.content)
            self.assertEqual(response.json()["error"], error)
            return None
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()["value"]

    def batch(self, text="first"):
        return {"commands": [{"key": "record", "operation": "database.insert", "payload": {"collection": "notes", "data": {"text": text}}}]}

    def test_batch_rolls_back_all_domains_and_native_receipts(self):
        before = self.actor.version
        commands = [
            {"key": "sheet", "operation": "actors.saveSheet", "payload": {"actorId": str(self.actor.pk),
                "name": "Changed", "version": before, "sheetVersion": self.actor.sheet_version, "data": self.actor.data}},
            *self.batch()["commands"],
            {"key": "bad", "operation": "database.update", "payload": {"collection": "notes", "id": str(uuid.uuid4()), "ifVersion": 1, "patch": {"text": "x"}}}]
        self.request("operations", "commit", {"commands": commands}, error="not_found")
        self.actor.refresh_from_db()
        self.assertEqual((self.actor.name, self.actor.version), ("Hero", before))
        self.assertFalse(ModuleRecord.objects.exists())
        self.assertFalse(Operation.objects.exists())

    def test_retry_reuses_result_and_different_payload_fails(self):
        rid = uuid.uuid4()
        first = self.request("operations", "commit", self.batch(), rid=rid)
        self.assertEqual(first, self.request("operations", "commit", self.batch(), rid=rid))
        self.request("operations", "commit", self.batch("different"), rid=rid, error="conflict")
        self.assertEqual(ModuleRecord.objects.count(), 1)
        self.request("operations", "get", {"id": str(rid)}, user=self.player, error="permission_denied")
        self.request("operations", "commit", self.batch(), user=self.player, error="permission_denied")

    def test_revert_respects_later_changes_and_its_own_retry(self):
        record = self.request("operations", "commit", self.batch())["results"][0]["value"]
        change = {"commands": [{"key": "update", "operation": "database.update", "payload": {
            "collection": "notes", "id": record["id"], "ifVersion": record["version"], "patch": {"text": "second"}}}]}
        result = self.request("operations", "commit", change)
        self.assertTrue(result["reversible"])
        rid = uuid.uuid4()
        undo = self.request("operations", "revert", {"id": result["id"]}, rid=rid)
        self.assertEqual(ModuleRecord.objects.get().data["text"], "first")
        self.assertEqual(undo, self.request("operations", "revert", {"id": result["id"]}, rid=rid))
        change["commands"][0]["payload"]["ifVersion"] = ModuleRecord.objects.get().version
        latest = self.request("operations", "commit", change)
        row = ModuleRecord.objects.get(); row.version += 1; row.save()
        self.request("operations", "revert", {"id": latest["id"]}, error="conflict")

    def test_reverting_appearance_restores_inherited_defaults(self):
        original = tokens.appearance(self.token, tokens.presentation(self.token)["token"])
        result = self.request("operations", "commit", {"commands": [{"key": "look", "operation": "tokens.configure",
            "payload": {"mapId": str(self.scene.pk), "tokenIds": [str(self.token.pk)], "expectedVersion": self.token.version,
                        "values": {"appearance": {"nameDisplay": "always", "bars": {"bar_1": {"color": "#123456"}}}}}}]})
        self.request("operations", "revert", {"id": result["id"]})
        self.token.refresh_from_db()
        self.assertEqual(tokens.appearance(self.token, tokens.presentation(self.token)["token"]), original)

    def start(self, user=None):
        return self.request("workflows", "start", {"provider": MODULE, "name": "action", "input": {}}, user=user)

    def test_control_retries_recover_a_lost_acceptance_or_completion_response(self):
        row = self.start(self.player)
        rid = uuid.uuid4()
        payload = {"id": row["id"], "expectedVersion": row["version"]}
        accepted = self.request("workflows", "accept", payload, rid=rid)
        self.assertEqual(self.request("workflows", "accept", payload, rid=rid), accepted)
        self.request("workflows", "cancel", payload, rid=rid, error="conflict")
        identity = self.claim(row)
        rid = uuid.uuid4()
        payload = {**identity, "result": {"done": True}}
        result = self.request("workflows", "finish", payload, rid=rid)
        self.assertEqual(self.request("workflows", "finish", payload, rid=rid), result)
        self.request("workflows", "finish", {**payload, "result": False}, rid=rid, error="conflict")
        self.assertEqual(Workflow.objects.get(pk=row["id"]).state, "completed")

    def test_request_identity_does_not_coerce_boolean_and_numeric_inputs(self):
        rid = uuid.uuid4()
        payload = {"provider": MODULE, "name": "action", "input": {"selected": True}}
        self.request("workflows", "start", payload, rid=rid)
        self.request("workflows", "start", {**payload, "input": {"selected": 1}}, rid=rid, error="conflict")

    def claim(self, row, user=None):
        claimed = self.request("workflows", "claim", {"id": row["id"], "lease": str(uuid.uuid4())}, user=user)
        return {key: claimed[key] for key in ("id", "lease", "generation")}

    def test_player_intent_needs_acceptance_and_choices_are_private(self):
        row = self.start(self.player)
        self.assertFalse(row["approved"])
        self.request("workflows", "claim", {"id": row["id"], "lease": str(uuid.uuid4())}, error="stale_context")
        self.request("workflows", "accept", {"id": row["id"], "expectedVersion": row["version"]}, user=self.player, error="permission_denied")
        self.request("workflows", "accept", {"id": row["id"], "expectedVersion": row["version"]})
        lease = self.claim(row)
        prompt = {**lease, "stepId": "choose", "kind": "ask", "data": {"recipient": str(self.player.pk), "prompt": {"label": "Synthetic choice"}}}
        self.assertFalse(self.request("workflows", "step", prompt)["completed"])
        self.request("workflows", "respond", {"id": row["id"], "stepId": "choose", "expectedVersion": 1, "value": "bad"}, user=self.player, error="invalid_data")
        self.request("workflows", "respond", {"id": row["id"], "stepId": "choose", "expectedVersion": 1, "value": True}, user=self.player)
        self.assertTrue(self.request("workflows", "step", prompt)["value"])

    def test_handoff_fences_old_master_and_never_repeats_roll_or_batch(self):
        row = self.start()
        first = self.claim(row)
        rolled = self.request("workflows", "step", {**first, "stepId": "roll", "kind": "roll", "data": {"expression": "1d6"}})
        applied = self.request("workflows", "step", {**first, "stepId": "apply", "kind": "commit", "data": self.batch()})
        self.request("workflows", "claim", {"id": row["id"], "lease": str(uuid.uuid4())}, user=self.gm2, error="conflict")
        Workflow.objects.filter(pk=row["id"]).update(lease_until=timezone.now() - timedelta(seconds=1))
        second = self.claim(row, self.gm2)
        self.assertGreater(second["generation"], first["generation"])
        self.request("workflows", "step", {**first, "stepId": "save", "kind": "checkpoint", "data": {}}, error="stale_context")
        self.assertEqual(rolled, self.request("workflows", "step", {**second, "stepId": "roll", "kind": "roll", "data": {"expression": "1d6"}}, user=self.gm2))
        self.assertEqual(applied, self.request("workflows", "step", {**second, "stepId": "apply", "kind": "commit", "data": self.batch()}, user=self.gm2))
        self.assertEqual(Message.objects.filter(roll__isnull=False).count(), 1)
        self.assertEqual(ModuleRecord.objects.count(), 1)

    def move(self, token=None):
        token = token or self.token
        tokens.command(self.campaign.pk, self.gm.pk, "move", {"mapId": str(self.scene.pk), "id": str(token.pk),
            "expectedVersion": token.version, "gridX": token.grid_x + 1, "gridY": token.grid_y,
            "path": []}, uuid.uuid4())
        token.refresh_from_db()

    def test_event_replay_keeps_transitions_and_opaque_recipient_cursors(self):
        question = {"types": ["tokens.moved"], "sceneId": str(self.scene.pk)}
        baseline = self.request("events", "read", question, user=self.player)
        self.assertIn("tokens", baseline["baseline"])
        self.move(); self.move()
        page = self.request("events", "read", {**question, "cursor": baseline["cursor"]}, user=self.player)
        self.assertEqual(len(page["events"]), 2)
        self.assertNotEqual(page["events"][0]["id"], page["events"][1]["id"])
        self.assertEqual(page["events"], self.request("events", "read", {**question, "cursor": baseline["cursor"]}, user=self.player)["events"])
        self.request("events", "read", {**question, "cursor": baseline["cursor"]}, user=self.gm, error="stale_context")
        EventCursor.objects.filter(pk=baseline["cursor"]).update(expires_at=timezone.now() - timedelta(seconds=1))
        self.request("events", "read", {**question, "cursor": baseline["cursor"]}, user=self.player, error="stale_context")

    def test_secret_move_does_not_change_player_cursor(self):
        secret = self.enemy(5, hidden=True)
        question = {"types": ["tokens.moved"], "sceneId": str(self.scene.pk)}
        baseline = self.request("events", "read", question, user=self.player)
        self.move(secret)
        page = self.request("events", "read", {**question, "cursor": baseline["cursor"]}, user=self.player)
        self.assertEqual(page, {"events": [], "cursor": baseline["cursor"], "hasMore": False})
        self.assertEqual(CommittedEvent.objects.count(), 1)

    def test_two_sheets_commit_together_and_restore_only_at_the_expected_revisions(self):
        from gravewright.actors.models import Actor
        second = Actor.objects.create(campaign=self.campaign, name="Second target", data=deepcopy(self.actor.data))
        commands = [{"key": f"target{index}", "operation": "actors.saveSheet", "payload": {
            "actorId": str(actor.pk), "name": f"Changed {index}", "version": actor.version,
            "sheetVersion": actor.sheet_version, "data": actor.data}} for index, actor in enumerate((self.actor, second))]
        made = self.request("operations", "commit", {"commands": commands})
        self.assertTrue(made["reversible"])
        self.actor.refresh_from_db(); second.refresh_from_db()
        self.assertEqual((self.actor.name, second.name), ("Changed 0", "Changed 1"))
        self.request("operations", "revert", {"id": made["id"]})
        self.actor.refresh_from_db(); second.refresh_from_db()
        self.assertEqual((self.actor.name, second.name), ("Hero", "Second target"))

    def test_expired_choice_never_becomes_approval(self):
        row = self.start()
        lease = self.claim(row)
        payload = {**lease, "stepId": "choose", "kind": "ask", "data": {"recipient": str(self.player.pk), "prompt": {}}}
        self.request("workflows", "step", payload)
        Workflow.objects.get(pk=row["id"]).steps.update(deadline=timezone.now() - timedelta(seconds=1))
        self.request("workflows", "respond", {"id": row["id"], "stepId": "choose", "expectedVersion": 1, "value": True}, user=self.player, error="conflict")
        self.assertEqual(self.request("workflows", "step", payload), {"completed": False, "expired": True})
        self.assertEqual(Workflow.objects.get(pk=row["id"]).state, "failed")

    def test_role_revocation_and_module_deactivation_stop_execution(self):
        row = self.start()
        lease = self.claim(row, self.gm2)
        Membership.objects.filter(campaign=self.campaign, user=self.gm2).update(role="player")
        self.request("workflows", "step", {**lease, "stepId": "apply", "kind": "commit", "data": self.batch()}, user=self.gm2, error="not_found")
        from .models import ModuleSet
        ModuleSet.objects.filter(campaign=self.campaign).update(modules={})
        self.request("workflows", "get", {"id": row["id"]}, error="stale_context")
        self.assertFalse(ModuleRecord.objects.exists())

    def test_committed_event_rolls_back_with_its_native_operation(self):
        from django.db import transaction
        self.request("events", "read", {"sceneId": str(self.scene.pk)})
        with self.assertRaises(RuntimeError), transaction.atomic():
            self.move()
            raise RuntimeError("Synthetic rollback")
        self.assertFalse(CommittedEvent.objects.exists())
        self.token.refresh_from_db()
        self.assertEqual(self.token.grid_x, 1)

    def test_door_and_combat_events_are_native_and_recoverable(self):
        from gravewright.maps import services as maps
        from gravewright.table import domain
        question = {"sceneId": str(self.scene.pk), "types": ["doors.changed", "combat.changed"]}
        baseline = self.request("events", "read", question)
        door = self.wall(3, kind="door")
        maps.command(self.campaign.pk, self.gm.pk, "objects", {"mapId": str(self.scene.pk), "area": "walls", "action": "door",
            "data": {"wall_id": str(door.pk), "door_state": "open", "expected_version": door.version}}, uuid.uuid4())
        domain.command(self.campaign.pk, self.gm.pk, "combat", "add", {"sceneId": str(self.scene.pk), "tokenId": str(self.token.pk)}, uuid.uuid4())
        page = self.request("events", "read", {**question, "cursor": baseline["cursor"]})
        self.assertEqual([event["type"] for event in page["events"]], ["doors.changed", "combat.changed"])


class ConcurrentExecutionTests(TransactionTestCase):
    """Separate connections race against SQLite's real IMMEDIATE write transaction."""
    setUp = ExecutionTests.setUp
    base_setup = SightScene.base_setup
    request = ExecutionTests.request
    batch = ExecutionTests.batch

    def test_two_gms_retry_one_batch_on_separate_connections(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        from django.db import connections
        barrier, rid = Barrier(2), uuid.uuid4()
        def work(user):
            try:
                barrier.wait(timeout=10)
                return self.request("operations", "commit", self.batch(), user=user, rid=rid)
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = [executor.submit(work, user) for user in (self.gm, self.gm2)]
            results = [future.result(timeout=30) for future in futures]
        self.assertEqual(results[0], results[1])
        self.assertEqual(ModuleRecord.objects.count(), 1)
        self.assertEqual(Operation.objects.count(), 1)
