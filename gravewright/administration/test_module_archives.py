"""What modules keep at a table follows it through copies, exports and snapshots."""
import hashlib
import json
import tempfile
import uuid
from io import BytesIO
from zipfile import ZipFile

from django.test import Client, TestCase, override_settings

from gravewright.accounts.models import User
from gravewright.accounts.services import AuthError
from gravewright.actors.models import Actor
from gravewright.campaigns.models import Campaign, Membership
from gravewright.maps.models import Scene
from gravewright.modules.models import ModuleCollection, ModuleRecord, ModuleValue, Package

from .archives import export_campaign, import_campaign, options, read_archive
from .models import AuditEvent
from .module_archives import count

SCHEMA = {"read": "owner", "fields": {
    "name": {"type": "string", "required": True}, "actor": {"type": "actor", "required": True}, "scene": {"type": "scene"},
    "boss": {"type": "string"}, "links": {"type": "object"}, "seen": {"type": "timestamp"}},
    "indexes": [{"fields": ["name"], "unique": True}]}


class ModuleArchiveTests(TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        media = override_settings(MEDIA_ROOT=temporary.name)
        media.enable()
        self.addCleanup(media.disable)
        self.user = User.objects.create(email="module-archive@example.test", name="GM", role="owner")
        self.campaign = Campaign.objects.create(owner=self.user, name="Module table")
        Membership.objects.create(campaign=self.campaign, user=self.user, role="gm")
        self.actor = Actor.objects.create(campaign=self.campaign, name="Baron")
        self.scene = Scene.objects.create(campaign=self.campaign, name="Court", width=100, height=100)
        self.value = ModuleValue.objects.create(campaign=self.campaign, module_id="example.ledger", key=f"actor:{self.actor.pk}",
                                                value={"favorite": str(self.actor.pk), "note": "plain"}, revision="1")
        ModuleValue.objects.create(campaign=self.campaign, module_id="example.ledger", user_key=str(self.user.pk), key="mine", value=1, revision="1")
        self.collection = ModuleCollection.objects.create(campaign=self.campaign, module_id="example.ledger", name="factions", schema=SCHEMA, schema_version=3)
        self.gone = str(uuid.uuid4())
        self.boss = self.record(name="Boss", actor=str(self.actor.pk), scene=str(self.scene.pk))
        self.second = self.record(name="Second", actor=self.gone, boss=str(self.boss.pk), links={"to": str(self.actor.pk), "text": "a"}, seen=5)
        self.settle()

    def record(self, **data):
        return ModuleRecord.objects.create(collection=self.collection, owner_id=str(self.user.pk), data=data, size=len(json.dumps(data, separators=(",", ":"))),
                                           version=4, created_at=1000, updated_at=2000)

    def settle(self):
        rows = self.collection.records.all()
        self.collection.records_count, self.collection.bytes_used = len(rows), sum(row.size for row in rows)
        self.collection.save()

    def rows(self, campaign):
        return {row.data["name"]: row for row in ModuleRecord.objects.filter(collection__campaign=campaign)}

    def tamper(self, raw, update):
        with ZipFile(BytesIO(raw)) as original:
            blobs = {name: original.read(name) for name in original.namelist()}
        manifest, content = json.loads(blobs["manifest.json"]), json.loads(blobs["modules.json"])
        update(content)
        blobs["modules.json"] = json.dumps(content).encode()
        manifest["files"]["modules.json"] = {"bytes": len(blobs["modules.json"]), "sha256": hashlib.sha256(blobs["modules.json"]).hexdigest()}
        blobs["manifest.json"] = json.dumps(manifest).encode()
        output = BytesIO()
        with ZipFile(output, "w") as archive:
            for name, blob in blobs.items():
                archive.writestr(name, blob)
        return output.getvalue()

    def test_a_copy_points_at_its_own_documents(self):
        copy = import_campaign(export_campaign(self.campaign), self.user, "Copy")
        actor, scene = Actor.objects.get(campaign=copy), Scene.objects.get(campaign=copy)
        collection, rows = ModuleCollection.objects.get(campaign=copy), self.rows(copy)
        boss, second = rows["Boss"], rows["Second"]
        self.assertEqual((collection.name, collection.schema, collection.schema_version, collection.records_count), ("factions", SCHEMA, 3, 2))
        self.assertEqual(collection.bytes_used, sum(row.size for row in rows.values()))
        self.assertEqual((boss.data["actor"], boss.data["scene"], boss.version, boss.created_at), (str(actor.pk), str(scene.pk), 4, 1000))
        self.assertNotEqual(boss.pk, self.boss.pk)
        self.assertEqual((second.data["boss"], second.data["links"], second.data["seen"]), (str(boss.pk), {"to": str(actor.pk), "text": "a"}, 5))
        # A document that no longer exists points nowhere, and nobody owns a record of another table.
        self.assertNotIn(second.data["actor"], (self.gone, str(actor.pk)))
        self.assertEqual((boss.owner_id, second.owner_id), ("", ""))
        value = ModuleValue.objects.get(campaign=copy)
        self.assertEqual((value.key, value.value), (f"actor:{actor.pk}", {"favorite": str(actor.pk), "note": "plain"}))
        # The source stays intact.
        self.assertEqual(self.rows(self.campaign)["Boss"].data["actor"], str(self.actor.pk))

    def test_a_copy_may_leave_module_data_out(self):
        selected = {key: key != "modules" for key in options()}
        copy = import_campaign(export_campaign(self.campaign, selected), self.user, "Copy")
        self.assertEqual((count(self.campaign), count(copy)), (3, 0))

    def test_a_snapshot_restores_exactly_what_was_there(self):
        raw, boss = export_campaign(self.campaign, snapshot=True), self.boss.pk
        self.boss.delete()
        self.second.data = {"name": "Changed", "actor": self.gone}
        self.second.save()
        self.record(name="Later", actor=self.gone)
        self.value.delete()
        ModuleValue.objects.create(campaign=self.campaign, module_id="example.other", key="later", value=1, revision="1")
        import_campaign(raw, self.user, target=self.campaign)
        rows = self.rows(self.campaign)
        self.assertEqual({name: (row.pk, row.data, row.owner_id, row.version) for name, row in rows.items()},
                         {"Boss": (boss, {"name": "Boss", "actor": str(self.actor.pk), "scene": str(self.scene.pk)}, str(self.user.pk), 4),
                          "Second": (self.second.pk, {"name": "Second", "actor": self.gone, "boss": str(boss),
                                                      "links": {"to": str(self.actor.pk), "text": "a"}, "seen": 5}, str(self.user.pk), 4)})
        self.assertEqual(list(ModuleValue.objects.filter(campaign=self.campaign).order_by("key").values_list("key", "value")),
                         [(self.value.key, self.value.value), ("mine", 1)])

    def test_snapshot_invalidates_old_execution_but_keeps_its_retry_identity(self):
        from django.utils import timezone
        from datetime import timedelta
        from gravewright.modules.models import Operation, Workflow, EventCursor
        raw = export_campaign(self.campaign, snapshot=True)
        receipt = Operation.objects.create(campaign=self.campaign, module_id="example.ledger", request_id=uuid.uuid4(),
            user_id=self.user.pk, payload={"commands": []}, result={})
        workflow = Workflow.objects.create(campaign=self.campaign, module_id="example.ledger", caller_module="example.ledger",
            request_id=uuid.uuid4(), owner_id=self.user.pk, name="action", declaration={}, input={}, state="running",
            lease=uuid.uuid4(), deadline=timezone.now() + timedelta(hours=1))
        cursor = EventCursor.objects.create(campaign=self.campaign, module_id="example.ledger", user_id=self.user.pk,
            query={}, role="gm", position=0, expires_at=timezone.now() + timedelta(days=1))
        import_campaign(raw, self.user, target=self.campaign)
        receipt.refresh_from_db(); workflow.refresh_from_db()
        self.assertTrue(receipt.invalidated)
        self.assertEqual((workflow.state, workflow.lease), ("failed", None))
        self.assertFalse(EventCursor.objects.filter(pk=cursor.pk).exists())

    def test_a_snapshot_without_module_data_clears_it_and_an_older_one_leaves_it(self):
        empty = Campaign.objects.create(owner=self.user, name="Empty table")
        raw = export_campaign(empty, snapshot=True)
        with ZipFile(BytesIO(raw)) as archive:
            self.assertNotIn("modules.json", archive.namelist())
        ModuleValue.objects.create(campaign=empty, module_id="example.ledger", key="later", value=1, revision="1")
        import_campaign(raw, self.user, target=empty)
        self.assertEqual(count(empty), 0)
        # Archives made before module data was kept do not mention it.
        ModuleValue.objects.create(campaign=empty, module_id="example.ledger", key="later", value=1, revision="1")
        older = export_campaign(empty, {"modules": False}, snapshot=True)
        import_campaign(older, self.user, target=empty)
        self.assertEqual(count(empty), 1)

    def test_a_damaged_archive_is_refused_whole(self):
        raw = export_campaign(self.campaign)
        read_archive(self.tamper(raw, lambda content: None))
        def record(content): return content["collections"][0]["records"][0]
        for change in (lambda c: c.update(extra=1), lambda c: c["storage"][0].update(module="../x"), lambda c: c["storage"].append(c["storage"][0]),
                       lambda c: c["storage"][0].update(value="x" * 300_000), lambda c: c["collections"].append(c["collections"][0]),
                       lambda c: c["collections"][0]["schema"]["fields"].update(id={"type": "string"}), lambda c: c["collections"][0].update(schemaVersion=0),
                       lambda c: c["collections"][0]["records"].append(record(c)), lambda c: record(c).update(id="x"), lambda c: record(c).update(version=0),
                       lambda c: record(c)["data"].update(other=1), lambda c: record(c)["data"].update(seen="soon"), lambda c: record(c)["data"].pop("name"),
                       lambda c: record(c)["data"].update(actor="everyone"), lambda c: record(c)["data"].update(name="x" * 33_000)):
            with self.assertRaises(AuthError):
                import_campaign(self.tamper(raw, change), self.user, "Damaged")
        self.assertEqual(Campaign.objects.count(), 1)

    def test_the_owner_sees_and_deletes_what_a_module_keeps(self):
        client = Client()
        client.force_login(self.user)
        rows = client.get("/api/admin/module-data").json()
        self.assertEqual([(row["module"], row["name"], row["installed"], row["records"], row["table"]["name"]) for row in rows],
                         [("example.ledger", "example.ledger", False, 2, "Module table")])
        self.assertEqual(rows[0]["bytes"], self.collection.bytes_used)
        Package.objects.create(module_id="example.ledger", version="1.0.0", digest="0" * 64, manifest={"name": "Ledger"}, record={})
        self.assertEqual(client.get("/api/admin/module-data").json()[0]["name"], "Ledger")
        post = lambda who, data: who.post("/api/admin/module-data/remove", json.dumps(data), content_type="application/json")
        body = {"module": "example.ledger", "table": str(self.campaign.pk)}
        other = Client()
        other.force_login(User.objects.create(email="gm-only@example.test", name="Other", role="participant"))
        self.assertIn(other.get("/api/admin/module-data").status_code, (401, 403))
        self.assertIn(post(other, body).status_code, (401, 403))
        self.assertGreaterEqual(post(client, {"module": "example.ledger"}).status_code, 400)
        self.assertEqual(post(client, {**body, "module": "example.other"}).status_code, 404)
        self.assertEqual(ModuleRecord.objects.count(), 2)
        self.assertEqual(post(client, body).status_code, 200)
        self.assertEqual((ModuleRecord.objects.count(), client.get("/api/admin/module-data").json()), (0, []))
        # Preferences and storage are not records.
        self.assertEqual(ModuleValue.objects.count(), 2)
        self.assertTrue(AuditEvent.objects.filter(action="module.data_remove").exists())
