import base64
import hashlib
import io
import json
import tempfile
import threading
import time
import zipfile
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from django.db import connections, transaction
from django.test import TestCase, TransactionTestCase, override_settings

from gravewright.accounts.models import User
from gravewright.campaigns.models import Campaign, Membership

from .models import Package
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
            archive.writestr("main.js", "export default {setup(){}}")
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

    def test_a_module_may_take_over_only_replaceable_areas(self):
        revision = self.activate()['moduleSetRevision']
        for area in ('tokens', 'toolbar', 'map', 'actor.sheet', 'unknown'):
            with self.assertRaises(ModuleFailure):
                self.host.configure(self.campaign.pk, {'example.test': '1.0.0'}, {area: 'example.test'}, revision)
        with self.assertRaises(ModuleFailure):
            self.host.configure(self.campaign.pk, {'example.test': '1.0.0'}, {'sheet': 'example.other'}, revision)
        selected = self.host.configure(self.campaign.pk, {'example.test': '1.0.0'}, {'sheet': 'example.test'}, revision)
        self.assertEqual(selected['replacements'], {'sheet': 'example.test'})

    def test_an_incompatible_selection_never_blocks_the_other_choices(self):
        state = self.activate()
        row = Package.objects.get()
        row.manifest['sdk']['requires'] = '>=1.4.0 <2.0.0'
        row.save()
        kept = self.host.configure(self.campaign.pk, {'example.test': '1.0.0'}, {}, state['moduleSetRevision'])
        self.assertEqual(kept['modules'][0]['incompatible'], '>=1.4.0 <2.0.0')
        with self.assertRaises(ModuleFailure):
            self.host.check(self.campaign.pk, 'example.test', kept['moduleSetRevision'])
        off = self.host.configure(self.campaign.pk, {}, {}, kept['moduleSetRevision'])
        with self.assertRaises(ModuleFailure):
            self.host.configure(self.campaign.pk, {'example.test': '1.0.0'}, {}, off['moduleSetRevision'])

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
                "moduleSetRevision": state["moduleSetRevision"],
            },
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 403)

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
        identity = {"moduleSetRevision": state["moduleSetRevision"]}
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
