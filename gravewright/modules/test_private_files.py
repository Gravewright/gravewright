"""Private files of a package: what the manifest may declare and who receives each file."""
import io
import json
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.test import Client, TestCase, override_settings

from gravewright.accounts.models import User
from gravewright.campaigns.models import Campaign, Membership
from gravewright.compendiums import catalog
from gravewright.table.models import DocumentAccess

from .models import ModuleSet, Package
from .packages import ModuleFailure, host

BOOK = "example.reader"
PDF = b"%PDF-1.4\nthe book\n%%EOF\n"
ART = b"RIFFpicture"
PACK = {"compendium": "lore.json", "id": "chapters"}
LORE = {"name": "Lore", "packs": [{"id": "chapters", "label": "Chapters", "type": "journal_pack", "entries": [
    {"id": "prologue", "name": "Prologue", "content": "The road ends at a ruined gate."}]}]}


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
                   CHANNEL_LAYERS={"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}})
class PrivateFileTests(TestCase):
    def setUp(self):
        temporary = TemporaryDirectory(prefix="gravewright-private-files-")
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        self.enterContext(override_settings(MEDIA_ROOT=root / "media", GRAVEWRIGHT_MODULES_ROOT=root / "modules",
                                            GRAVEWRIGHT_CONTENT_ROOT=root / "legacy", GRAVEWRIGHT_MARKETPLACE_KEYS_FILE=""))
        catalog._collection_cache.clear()
        self.addCleanup(catalog._collection_cache.clear)
        patcher = patch("gravewright.campaigns.streamer.active", return_value=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.gm, self.player, self.watcher, self.stranger = (
            User.objects.create_user(email=f"{name}-pdf@example.test", name=name, password="password")
            for name in ("gm", "player", "watcher", "stranger"))
        self.campaign = Campaign.objects.create(owner=self.gm, name="Readers", system="another.rules")
        for user, role in ((self.gm, "gm"), (self.player, "player"), (self.watcher, "streamer")):
            Membership.objects.create(campaign=self.campaign, user=user, role=role)

    def package(self, private, version="1.0.0", files=None, **extra):
        manifest = {"id": BOOK, "version": version, "name": "Reader", "description": "Books", "author": "Tests",
                    "license": "Private", "entry": "main.js", "sdk": {"requires": ">=1.0.0 <2.0.0", "tested": "1.0.0"},
                    "content": {"compendiums": ["lore.json"]}, "privateFiles": private, **extra}
        output = io.BytesIO()
        with zipfile.ZipFile(output, "w") as package:
            package.writestr("manifest.json", json.dumps(manifest))
            for name, value in {"main.js": "export default {}", "lore.json": json.dumps(LORE), "art/map.webp": ART,
                                "books/lore.pdf": PDF, "loose.pdf": PDF, **(files or {})}.items():
                package.writestr(name, value)
        host().install_local(output.getvalue(), expected_type="module")

    def activate(self, version="1.0.0"):
        self.package([{"path": "art/map.webp"}, {"path": "books/lore.pdf", "pack": PACK}], version)
        current = ModuleSet.objects.filter(campaign=self.campaign).first()
        self.revision = host().configure(self.campaign.pk, {BOOK: version}, {}, current.revision if current else "0")["moduleSetRevision"]

    def ask(self, user, path=None, **headers):
        client = Client()
        client.force_login(user)
        return client.get(f"/api/tables/{self.campaign.pk}/modules/{BOOK}/private{'/' + path if path else ''}", headers=headers)

    def names(self, user):
        return self.ask(user).json()["value"]

    def grant(self, level):
        rid = next(iter(catalog.available(Membership.objects.get(campaign=self.campaign, user=self.gm))))[0]
        DocumentAccess.objects.update_or_create(campaign=self.campaign, kind="compendiums", resource_id=rid,
                                                defaults={"grants": {"player": level}})

    def test_a_file_follows_the_pack_it_belongs_to(self):
        self.activate()
        self.assertEqual(self.names(self.gm), ["art/map.webp", "books/lore.pdf"])
        for user in (self.player, self.watcher):
            self.assertEqual(self.names(user), ["art/map.webp"])
            self.assertEqual(self.ask(user, "books/lore.pdf").status_code, 404)
            answer = self.ask(user, "art/map.webp")
            self.assertEqual((answer.content, answer["Content-Type"], answer["X-Content-Type-Options"]), (ART, "image/webp", "nosniff"))
        self.grant("read")
        self.assertEqual(self.names(self.player), ["art/map.webp", "books/lore.pdf"])
        answer = self.ask(self.player, "books/lore.pdf")
        self.assertEqual((answer.content, answer["Content-Type"]), (PDF, "application/pdf"))
        self.assertEqual(self.ask(self.player, "books/lore.pdf", **{"If-None-Match": answer["ETag"]}).status_code, 304)
        # A copy the browser kept is not confirmed after the access ends.
        self.grant("none")
        self.assertEqual(self.ask(self.player, "books/lore.pdf", **{"If-None-Match": answer["ETag"]}).status_code, 404)

    def test_only_members_of_a_table_with_the_module_on_read(self):
        self.activate()
        self.assertEqual(self.ask(self.stranger, "art/map.webp").status_code, 403)
        self.assertEqual(self.ask(self.stranger).status_code, 403)
        self.assertEqual(Client().get(f"/api/tables/{self.campaign.pk}/modules/{BOOK}/private").status_code, 401)
        for path in ("absent.pdf", "loose.pdf", "main.js", "lore.json"):
            self.assertEqual(self.ask(self.gm, path).status_code, 404, path)
        self.assertGreaterEqual(self.ask(self.gm, "../art/map.webp").status_code, 400)
        host().configure(self.campaign.pk, {}, {}, self.revision)
        self.assertEqual(self.ask(self.gm, "art/map.webp").status_code, 404)

    def test_private_files_have_no_public_address(self):
        self.activate()
        package = Package.objects.get(module_id=BOOK)
        client = Client()
        client.force_login(self.gm)
        base = f"/api/module-packages/{BOOK}/1.0.0/{package.digest}/"
        for path, status in (("art/map.webp", 404), ("books/lore.pdf", 404), ("loose.pdf", 200), ("main.js", 200)):
            with self.subTest(path=path):
                response = client.get(base + path)
                if response.streaming:
                    self.assertTrue(b"".join(response.streaming_content))
                self.assertEqual(response.status_code, status)

    def test_declarations_are_checked_on_install(self):
        for private in (
            [{"path": "absent.pdf"}], [{"path": "main.js"}], [{"path": "lore.json"}], [{"path": "manifest.json"}], [{"path": "../loose.pdf"}],
            [{"path": "loose.pdf"}, {"path": "loose.pdf"}], [], [{"path": "loose.pdf", "owner": "gm"}],
            [{"path": "loose.pdf", "pack": {"compendium": "other.json", "id": "chapters"}}],
            [{"path": "loose.pdf", "pack": {"compendium": "lore.json", "id": "other"}}],
        ):
            with self.subTest(private=private), self.assertRaises(ModuleFailure) as failure:
                self.package(private)
            self.assertEqual(failure.exception.code, "invalid_data")
        self.assertFalse(Package.objects.filter(module_id=BOOK).exists())
