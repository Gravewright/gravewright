import base64
import hashlib
import io
import json
import tempfile
import threading
import time
import zipfile
from pathlib import Path

from datetime import timedelta

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from django.db import connection, connections, transaction
from django.test import TestCase, TransactionTestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from gravewright.accounts.models import User
from gravewright.campaigns.models import Campaign, Membership

from .models import ContextLease, Package
from .packages import ModuleFailure, ModulePackages, canonical


class ModuleTests(TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.key = Ed25519PrivateKey.generate()
        keys = {
            "test": base64.b64encode(self.key.public_key().public_bytes_raw()).decode()
        }
        keyfile = Path(self.temp.name) / "keys.json"
        keyfile.write_text(json.dumps(keys))
        setting = override_settings(
            MEDIA_ROOT=self.temp.name, GRAVEWRIGHT_MARKETPLACE_KEYS_FILE=str(keyfile)
        )
        setting.enable()
        self.addCleanup(setting.disable)
        self.host = ModulePackages(Path(self.temp.name) / "modules", keys)
        self.user = User.objects.create_user(
            email="owner@modules.test",
            name="Owner",
            password="test-password-123",
            role="owner",
        )
        self.campaign = Campaign.objects.create(owner=self.user, name="Modules")
        Membership.objects.create(campaign=self.campaign, user=self.user, role="gm")
        self.client.force_login(self.user)

    def package(self, files=None):
        manifest = {
            "id": "example.test",
            "version": "1.0.0",
            "name": "Test",
            "description": "Test module",
            "author": "Test",
            "license": "MIT",
            "sdk": {"requires": ">=1.0.0 <2.0.0", "tested": "1.0.0"},
            "entry": "main.js",
        }
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as archive:
            archive.writestr("manifest.json", json.dumps(manifest))
            archive.writestr("main.js", "export default {start(){},stop(){}}")
            for name, raw in (files or {}).items():
                archive.writestr(name, raw)
        raw = out.getvalue()
        record = {
            "id": manifest["id"],
            "version": "1.0.0",
            "sdk": manifest["sdk"]["requires"],
            "download": "https://example.test/module.zip",
            "sha256": hashlib.sha256(raw).hexdigest(),
            "keyId": "test",
        }
        record["signature"] = base64.b64encode(
            self.key.sign(canonical(record))
        ).decode()
        return record, raw

    def activate(self):
        record, raw = self.package()
        self.host.install(record, raw)
        return self.host.configure(self.campaign.pk, {"example.test": "1.0.0"}, {}, "0")

    def test_dice_result_surface_selection_and_context(self):
        state = self.activate()
        selected = self.host.configure(self.campaign.pk, {'example.test': '1.0.0'},
                                       {'dice.result': 'example.test'}, state['moduleSetRevision'])
        self.assertEqual(selected['replacements'], {'dice.result': 'example.test'})
        from gravewright.dice.engine import evaluate
        context = {'mountId': 'mount', 'tableId': str(self.campaign.pk),
                   'moduleSetRevision': selected['moduleSetRevision'], 'role': 'player',
                   'messageId': '1', 'sceneId': None, 'author': {'id': str(self.user.pk), 'name': 'Owner'},
                   'visibility': 'public', 'createdAt': 1, 'label': 'Attack', 'displayLabel': 'Attack',
                   'roll': {'expression': '4d6dl1', 'result': evaluate('4d6dl1')}}
        self.host.contracts.validate('schemas/dice.result.context.json', context)
        with self.assertRaises(ModuleFailure):
            self.host.contracts.validate('schemas/dice.result.context.json', {**context, 'roll': {'expression': '1d4'}})

    def test_token_conditions_is_augment_only_and_context_rejects_sheet_data(self):
        state = self.activate()
        with self.assertRaises(ModuleFailure):
            self.host.configure(self.campaign.pk, {'example.test': '1.0.0'},
                                {'token.conditions': 'example.test'}, state['moduleSetRevision'])
        context = {'mountId': 'mount', 'tableId': str(self.campaign.pk),
                   'moduleSetRevision': state['moduleSetRevision'], 'role': 'streamer',
                   'sceneId': 'scene', 'tokenId': 'token', 'actorId': 'actor',
                   'actorType': 'character', 'systemId': 'example.system', 'canEdit': False,
                   'token': {'id': 'token', 'actorId': 'actor', 'actorType': 'character',
                             'name': '', 'linkMode': 'snapshot', 'version': 1,
                             'canControl': False, 'canOpenSheet': False}}
        self.host.contracts.validate('schemas/token.conditions.context.json', context)
        self.host.contracts.validate('schemas/token.conditions.context.json', {
            **context, 'actorId': None, 'token': {**context['token'], 'actorId': None}})
        for extra in ({'data': {'private': True}}, {'snapshot': {'private': True}}):
            with self.assertRaises(ModuleFailure):
                self.host.contracts.validate('schemas/token.conditions.context.json',
                                             {**context, 'token': {**context['token'], **extra}})

    def test_signature_digest_and_zip_traversal(self):
        record, raw = self.package()
        with self.assertRaises(ModuleFailure):
            self.host.install(record, raw + b"changed")
        record["signature"] = base64.b64encode(b"x" * 64).decode()
        with self.assertRaises(ModuleFailure):
            self.host.install(record, raw)
        record, raw = self.package({"../escape.js": "bad"})
        with self.assertRaises(ModuleFailure):
            self.host.install(record, raw)
        self.assertEqual(Package.objects.count(), 0)

    def test_activation_rechecks_bytes_and_revision(self):
        state = self.activate()
        with self.assertRaises(ModuleFailure):
            self.host.configure(self.campaign.pk, {}, {}, "0")
        row = Package.objects.get()
        path = (
            self.host.directory
            / "packages"
            / row.module_id
            / row.version
            / row.digest
            / "main.js"
        )
        path.write_text("changed")
        with self.assertRaises(ModuleFailure):
            self.host.configure(
                self.campaign.pk,
                {"example.test": "1.0.0"},
                {},
                state["moduleSetRevision"],
            )

    def test_operator_storage_alias_allows_activation_but_never_package_symlinks(self):
        storage = Path(self.temp.name) / "real-storage"
        storage.mkdir()
        alias = Path(self.temp.name) / "operator-alias"
        try:
            alias.symlink_to(storage, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("Directory symlink creation unavailable on this host.")
        host = ModulePackages(alias / "modules", self.host.keys)
        record, raw = self.package()
        host.install(record, raw)
        state = host.configure(self.campaign.pk, {"example.test": "1.0.0"}, {}, "0")
        self.assertEqual(state["modules"][0]["id"], "example.test")
        row = Package.objects.get()
        path = host.directory / "packages" / row.module_id / row.version / row.digest / "main.js"
        expected = path.read_bytes()
        self.assertEqual(host.verify_installed(row, "main.js"), expected)

        # An identical byte stream still cannot be substituted through a link
        # inside the package, even though the operator's storage alias is valid.
        outside = storage / "outside.js"
        outside.write_bytes(expected)
        path.unlink()
        path.symlink_to(outside)
        with self.assertRaises(ModuleFailure):
            host.verify_installed(row, "main.js")
        with self.assertRaises(ModuleFailure):
            host.configure(self.campaign.pk, {"example.test": "1.0.0"}, {}, state["moduleSetRevision"])

    def test_revision_checked_storage_and_revocation(self):
        state = self.activate()
        rev = state["moduleSetRevision"]
        value = self.host.storage(
            self.campaign.pk, "example.test", "", rev, "set", "key", {"a": 1}
        )
        with self.assertRaises(ModuleFailure):
            self.host.storage(
                self.campaign.pk, "example.test", "", rev, "set", "key", {"a": 2}
            )
        self.assertEqual(
            self.host.storage(self.campaign.pk, "example.test", "", rev, "get", "key"),
            value,
        )
        record, _ = self.package()
        record["status"] = "revoked"
        record["signature"] = base64.b64encode(
            self.key.sign(canonical(record))
        ).decode()
        self.host.revoke(record)
        self.assertEqual(self.host.state(self.campaign.pk)["modules"], [])
        with self.assertRaises(ModuleFailure):
            self.host.storage(self.campaign.pk, "example.test", "", rev, "get", "key")

    def test_sdk_calls_and_closed_context(self):
        state = self.activate()
        base = f"/api/tables/{self.campaign.pk}/modules/example.test"
        identity = {
            "mountId": "test-mount",
            "moduleSetRevision": state["moduleSetRevision"],
        }
        response = self.client.post(
            base + "/context",
            {"action": "open", **identity},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200, response.content)
        response = self.client.post(
            base + "/call",
            {**identity, "name": "actor.create", "payload": {"name": "SDK Hero"}},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200, response.content)
        actor = response.json()["value"]
        response = self.client.post(
            base + "/call",
            {
                **identity,
                "name": "actor.update",
                "payload": {
                    "id": actor["id"],
                    "expectedRevision": actor["revision"],
                    "changes": {"name": "Updated"},
                },
            },
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["value"]["name"], "Updated")
        self.client.post(
            base + "/context",
            {"action": "close", "mountId": "test-mount"},
            content_type="application/json",
        )
        response = self.client.post(
            base + "/call",
            {**identity, "name": "actor.list", "payload": {}},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 409)

    def test_calls_extend_the_lease_only_in_its_second_half(self):
        state = self.activate()
        base = f"/api/tables/{self.campaign.pk}/modules/example.test"
        identity = {"mountId": "lease-mount", "moduleSetRevision": state["moduleSetRevision"]}
        self.client.post(base + "/context", {"action": "open", **identity},
                         content_type="application/json")
        lease = ContextLease.objects.get(mount="lease-mount")
        opened = lease.expires_at

        def call():
            with CaptureQueriesContext(connection) as queries:
                response = self.client.post(
                    base + "/call", {**identity, "name": "actor.list", "payload": {}},
                    content_type="application/json")
            writes = [q["sql"] for q in queries.captured_queries
                      if q["sql"].startswith("UPDATE") and ContextLease._meta.db_table in q["sql"]]
            return response, writes

        response, writes = call()
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(writes, [])
        lease.refresh_from_db()
        self.assertEqual(lease.expires_at, opened)

        ContextLease.objects.filter(pk=lease.pk).update(expires_at=timezone.now() + timedelta(minutes=10))
        before = timezone.now()
        response, writes = call()
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(len(writes), 1)
        lease.refresh_from_db()
        self.assertGreaterEqual(lease.expires_at, before + timedelta(minutes=30))

        ContextLease.objects.filter(pk=lease.pk).update(expires_at=timezone.now() - timedelta(seconds=1))
        response, writes = call()
        self.assertEqual(response.status_code, 409)
        self.assertEqual(writes, [])

    def test_player_cannot_configure_or_write_table_storage(self):
        state = self.activate()
        player = User.objects.create_user(
            email="player@modules.test", name="Player", password="test-password-123"
        )
        Membership.objects.create(campaign=self.campaign, user=player, role="player")
        self.client.force_login(player)
        base = f"/api/tables/{self.campaign.pk}/modules"
        self.assertEqual(
            self.client.post(
                base,
                {
                    "modules": {},
                    "replacements": {},
                    "expectedRevision": state["moduleSetRevision"],
                },
                content_type="application/json",
            ).status_code,
            403,
        )
        self.assertEqual(self.client.get("/api/marketplace").status_code, 403)
        response = self.client.post(
            base + "/example.test/storage",
            {
                "scope": "table",
                "action": "set",
                "key": "key",
                "value": 1,
                "mountId": "test",
                "moduleSetRevision": state["moduleSetRevision"],
            },
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 403)

    def test_sdk_upload_and_player_wall_validation(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        from gravewright.actors.models import Actor
        from gravewright.maps.models import Broadcast, Scene, SceneObject
        from gravewright.pdf_system.schema import normalize
        from gravewright.tokens.models import Token

        state = self.activate()
        base = f"/api/tables/{self.campaign.pk}/modules/example.test"
        identity = {
            "mountId": "upload",
            "moduleSetRevision": state["moduleSetRevision"],
        }
        self.client.post(
            base + "/context",
            {"action": "open", **identity},
            content_type="application/json",
        )
        response = self.client.post(
            base + "/call",
            {
                "metadata": json.dumps(
                    {**identity, "name": "asset.upload", "payload": {}}
                ),
                "file": SimpleUploadedFile(
                    "sheet.pdf", b"%PDF-1.7\n", content_type="application/pdf"
                ),
            },
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["value"]["contentType"], "application/pdf")
        player = User.objects.create_user(
            email="mover@modules.test", name="Mover", password="test-password-123"
        )
        Membership.objects.create(campaign=self.campaign, user=player)
        scene = Scene.objects.create(
            campaign=self.campaign, name="Room", width=700, height=700
        )
        Broadcast.objects.create(campaign=self.campaign, scene=scene)
        actor = Actor.objects.create(
            campaign=self.campaign,
            name="Hero",
            data=normalize({}),
            permissions={str(player.pk): "owner"},
        )
        token = Token.objects.create(scene=scene, actor=actor, grid_x=1, grid_y=1)
        SceneObject.objects.create(
            scene=scene,
            kind="walls",
            data={
                "kind": "wall",
                "x1": 140,
                "y1": 0,
                "x2": 140,
                "y2": 700,
                "movement_behavior": "block",
            },
        )
        self.client.force_login(player)
        identity = {
            "mountId": "move",
            "moduleSetRevision": state["moduleSetRevision"],
            "sceneId": str(scene.pk),
        }
        self.client.post(
            base + "/context",
            {"action": "open", **identity},
            content_type="application/json",
        )
        response = self.client.post(
            base + "/call",
            {**identity, "name": "token.read", "payload": {"id": str(token.pk)}},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200, response.content)
        revision = response.json()["value"]["revision"]
        self.assertEqual(response.json()["value"]["actorId"], str(actor.pk))
        # A masked token is readable without telling which actor it is.
        masked = Token.objects.create(scene=scene, grid_x=0, grid_y=0, actor=Actor.objects.create(
            campaign=self.campaign, name="Masked", data={"token": {"display": {"name": False}}}))
        masked_response = self.client.post(
            base + "/call",
            {**identity, "name": "token.read", "payload": {"id": str(masked.pk)}},
            content_type="application/json",
        )
        self.assertEqual(masked_response.status_code, 200, masked_response.content)
        self.assertIsNone(masked_response.json()["value"]["actorId"])
        response = self.client.post(
            base + "/call",
            {
                **identity,
                "name": "token.move",
                "payload": {
                    "id": str(token.pk),
                    "expectedRevision": revision,
                    "position": {"x": 245, "y": 105},
                },
            },
            content_type="application/json",
        )
        self.assertNotEqual(response.status_code, 200)
        token.refresh_from_db()
        self.assertEqual(token.grid_x, 1)

    def test_marketplace_install_endpoint_verifies_catalog_and_package(self):
        from unittest.mock import patch

        record, raw = self.package()
        with override_settings(
            GRAVEWRIGHT_MARKETPLACE_URL="https://example.test/catalog.json"
        ):
            with patch(
                "gravewright.modules.views.download",
                side_effect=lambda url, limit: (
                    json.dumps([record]).encode()
                    if url.endswith("catalog.json")
                    else raw
                ),
            ):
                response = self.client.post(
                    "/api/marketplace/install",
                    {"id": record["id"], "version": record["version"]},
                    content_type="application/json",
                )
                self.assertEqual(response.status_code, 200, response.content)
                self.assertEqual(Package.objects.get().digest, record["sha256"])


class ModuleStorageWriteLockTests(TransactionTestCase):
    """Storage reads must not take SQLite's write lock (IMMEDIATE transactions)."""

    setUp = ModuleTests.setUp
    package = ModuleTests.package
    activate = ModuleTests.activate

    def post(self, path, body):
        return self.client.post(path, body, content_type="application/json")

    def test_storage_reads_answer_while_another_writer_holds_the_lock(self):
        state = self.activate()
        base = f"/api/tables/{self.campaign.pk}/modules/example.test"
        identity = {"mountId": "lock-mount", "moduleSetRevision": state["moduleSetRevision"]}
        self.assertEqual(self.post(base + "/context", {"action": "open", **identity}).status_code, 200)
        stored = self.post(base + "/storage", {"scope": "user", "action": "set", "key": "tracker",
                                               "value": {"round": 1}, **identity}).json()["value"]
        holding, release = threading.Event(), threading.Event()

        def hold_the_write_lock():
            try:
                with transaction.atomic():
                    Campaign.objects.filter(pk=self.campaign.pk).update(name="Held")
                    holding.set()
                    release.wait(10)
            finally:
                connections.close_all()

        holder = threading.Thread(target=hold_the_write_lock)
        holder.start()
        self.assertTrue(holding.wait(5))
        # Bounds a regression to a short wait instead of the 30-second lock timeout.
        threading.Timer(3, release.set).start()
        try:
            started = time.monotonic()
            read = self.post(base + "/storage", {"scope": "user", "action": "get", "key": "tracker", **identity})
            listed = self.post(base + "/storage", {"scope": "user", "action": "list", "key": "", **identity})
            reading = time.monotonic() - started
            self.assertEqual(read.status_code, 200, read.content)
            self.assertEqual(read.json()["value"], stored)
            self.assertEqual(listed.json()["value"], [{"key": "tracker", "revision": stored["revision"]}])
            self.assertLess(reading, 1.5, "storage reads waited for the write lock")
            threading.Timer(.5, release.set).start()
            started = time.monotonic()
            written = self.post(base + "/storage", {"scope": "user", "action": "set", "key": "tracker",
                                                    "value": {"round": 2}, "expectedRevision": stored["revision"],
                                                    **identity})
            self.assertEqual(written.status_code, 200, written.content)
            self.assertGreaterEqual(time.monotonic() - started, .4, "writes still take the write lock")
        finally:
            release.set()
            holder.join(10)
