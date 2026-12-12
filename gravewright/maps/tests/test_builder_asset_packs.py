"""Image modules remain declarative, authenticated and scoped to their campaign."""

import base64
from copy import deepcopy
import hashlib
import io
import json
from pathlib import Path
import stat
from tempfile import TemporaryDirectory
from unittest.mock import patch
import zipfile

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from PIL import Image

from gravewright.accounts.models import User
from gravewright.campaigns.models import Campaign, Membership
from gravewright.journals.services import JournalError
from gravewright.modules.models import ModuleSet, Package
from gravewright.modules.packages import ModuleFailure, ModulePackages, canonical, host
from gravewright.maps import builder_asset_packs as packs
from gravewright.maps.services import MapError


def pack_fixture(*, version="1.0.0"):
    """Original synthetic images and manifest for service/browser fixtures."""
    manifest = {
        "id": "example.builder-art", "version": version, "name": "Synthetic map artwork",
        "description": "Original test fixtures", "author": "Gravewright tests", "license": "CC0-1.0",
        "sdk": {"requires": ">=1.0.0 <2.0.0", "tested": "1.0.0"},
        "mapBuilder": {"packs": ["packs/scenery.json"]},
    }
    catalog = {"id": "scenery", "name": "Top-down scenery", "author": "Gravewright tests",
               "license": "CC0-1.0", "perspective": "top-down",
               "source": "https://example.test/art", "licenseUrl": "https://creativecommons.org/publicdomain/zero/1.0/",
               "assets": []}
    files = {}
    for index, (role, extension, image_format) in enumerate([
        ("floor", "png", "PNG"), ("wall", "jpg", "JPEG"),
        ("door", "webp", "WEBP"), ("decoration", "png", "PNG"),
    ]):
        path = f"images/{role}.{extension}"
        output = io.BytesIO()
        Image.new("RGB", (24 + index, 18 + index), (50 + index * 40, 120, 170)).save(output, image_format)
        files[path] = output.getvalue()
        catalog["assets"].append({"id": role, "name": f"Synthetic {role}", "file": path, "role": role,
                                  "collection": "Synthetic scenery", "family": f"Synthetic {role}"})
    files["packs/scenery.json"] = catalog
    return manifest, files


def pack_archive(manifest=None, files=None):
    """Build a normal, owner-installable ZIP with no JavaScript entry."""
    if manifest is None:
        manifest, files = pack_fixture()
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("manifest.json", json.dumps(manifest))
        for name, value in files.items():
            archive.writestr(name, json.dumps(value) if isinstance(value, dict) else value)
    return output.getvalue()


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class BuilderAssetPackTests(TestCase):
    def setUp(self):
        temporary = TemporaryDirectory(prefix="builder-pack-tests-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.enterContext(override_settings(MEDIA_ROOT=self.root / "media",
            GRAVEWRIGHT_MODULES_ROOT=self.root / "modules", GRAVEWRIGHT_MARKETPLACE_KEYS_FILE=""))
        self.gm = User.objects.create_user(email="pack-gm@example.test", name="GM", password="test", role="owner")
        self.player = User.objects.create_user(email="pack-player@example.test", name="Player", password="test")
        self.campaign = Campaign.objects.create(owner=self.gm, name="Artwork campaign")
        self.other = Campaign.objects.create(owner=self.gm, name="Other campaign")
        for campaign in (self.campaign, self.other):
            Membership.objects.create(campaign=campaign, user=self.gm, role="gm")
        Membership.objects.create(campaign=self.campaign, user=self.player, role="player")

    def install(self, *, version="1.0.0", activate=True):
        manifest, files = pack_fixture(version=version)
        host().install_local(pack_archive(manifest, files), expected_type="module")
        if activate:
            previous = ModuleSet.objects.filter(campaign=self.campaign).first()
            host().configure(self.campaign.pk, {manifest["id"]: version}, {}, previous.revision if previous else "0")
        return Package.objects.get(module_id=manifest["id"], version=version)

    def read(self):
        return packs.read_pack(self.campaign.pk, self.gm.pk, "example.builder-art", "scenery")

    def test_entryless_install_activation_and_authenticated_read_without_writes(self):
        row = self.install()
        state = host().state(self.campaign.pk)
        self.assertNotIn("entry", state["modules"][0])
        with CaptureQueriesContext(connection) as queries:
            catalog = packs.catalog(self.campaign.pk, self.gm.pk)
            result = self.read()
        self.assertTrue(all(query["sql"].lstrip().upper().startswith("SELECT") for query in queries))
        self.assertEqual(catalog, [{key: value for key, value in result.items() if key != "assets"}])
        self.assertEqual(result["digest"], row.digest)
        self.assertEqual(result["assetCount"], 4)
        self.assertEqual({asset["role"] for asset in result["assets"]}, packs.ROLES)
        self.assertEqual(result["author"], "Gravewright tests")
        self.assertEqual(result["perspective"], "top-down")
        for index, asset in enumerate(result["assets"]):
            self.assertEqual((asset["width"], asset["height"]), (24 + index, 18 + index))
            self.assertTrue(asset["path"].is_file())
            self.assertTrue(asset["path"].is_relative_to(self.root))
        self.assertNotIn("path", json.dumps(catalog))

    def test_exact_campaign_selection_permissions_revocation_and_global_flag(self):
        first = self.install(activate=False)
        first.global_enabled = True
        first.save(update_fields=["global_enabled"])
        self.assertEqual(packs.catalog(self.campaign.pk, self.gm.pk), [])
        self.install(version="2.0.0")
        self.assertEqual(self.read()["version"], "2.0.0")
        self.assertEqual(packs.catalog(self.other.pk, self.gm.pk), [])
        with self.assertRaises(MapError):
            packs.read_pack(self.other.pk, self.gm.pk, first.module_id, "scenery")
        with self.assertRaises(MapError):
            packs.catalog(self.campaign.pk, self.player.pk)
        with self.assertRaises(JournalError):
            packs.read_pack(self.other.pk, self.player.pk, first.module_id, "scenery")
        Package.objects.filter(version="2.0.0").update(revoked=True)
        self.assertEqual(packs.catalog(self.campaign.pk, self.gm.pk), [])
        with self.assertRaises(MapError):
            self.read()

    def test_optional_entry_and_existing_compendium_semantics(self):
        manifest, files = pack_fixture()
        manifest["entry"] = "main.js"
        with self.assertRaises(ModuleFailure):
            host().install_local(pack_archive(manifest, files))
        files["main.js"] = "export default {start(){},stop(){}}"
        host().install_local(pack_archive(manifest, files))
        manifest = {key: value for key, value in manifest.items() if key not in {"mapBuilder", "entry"}}
        manifest.update(id="example.book", content={"compendiums": ["journal.json"]})
        journal = {"name": "Journal", "packs": [{"id": "lore", "type": "journal_pack", "label": "Lore",
                    "entries": [{"id": "start", "name": "Start", "content": "Original fixture."}]}]}
        host().install_local(pack_archive(manifest, {"journal.json": journal}))
        self.assertEqual(Package.objects.count(), 2)

    def test_conflicting_package_kinds_and_manifest_pack_bounds(self):
        conflicting = {"system": {"actorTypes": [{"id": "actor", "label": "Actor"}]},
                       "content": {"compendiums": ["journal.json"]},
                       "locales": {"pt-BR": {"name": "Português", "path": "pt.json"}},
                       "django": {"apps": ["example"]}}
        for field, value in conflicting.items():
            with self.subTest(field=field), self.assertRaises(ModuleFailure):
                manifest, files = pack_fixture()
                manifest.update({field: value, "entry": "main.js"})
                host().install_local(pack_archive(manifest, files))
        for paths in ([], ["packs/scenery.json"] * 2, [f"p{i}.json" for i in range(17)],
                      ["../scenery.json"], ["/scenery.json"], ["packs\\scenery.json"], ["https://example.test/pack.json"]):
            with self.subTest(paths=paths), self.assertRaises(ModuleFailure):
                manifest, files = pack_fixture()
                manifest["mapBuilder"]["packs"] = paths
                host().install_local(pack_archive(manifest, files))
        self.assertFalse(Package.objects.exists())

    def test_pack_metadata_roles_ids_credit_urls_and_family_validation(self):
        _, files = pack_fixture()
        original = files["packs/scenery.json"]
        mutations = [lambda p: p.pop("author"), lambda p: p.update(perspective="isometric"),
                     lambda p: p.update(license=""), lambda p: p.update(name="x" * 161),
                     lambda p: p.update(author="Credit\nSpoof"), lambda p: p.update(source="javascript:alert(1)"),
                     lambda p: p.update(licenseUrl="https://user:password@example.test/license"),
                     lambda p: p.update(source="https://example.test:70000/license"),
                     lambda p: p.update(source="https://"), lambda p: p.update(id="../other"),
                     lambda p: p.update(extra=True), lambda p: p.update(assets=[]),
                     lambda p: p.update(assets=p["assets"] * 129),
                     lambda p: p["assets"][0].update(role="script"),
                     lambda p: p["assets"][0].update(file="../image.png"),
                     lambda p: p["assets"][0].update(file="images/image.svg"),
                     lambda p: p["assets"][0].update(file="images/%2e%2e/image.png"),
                     lambda p: p["assets"][0].update(collection="x" * 81),
                     lambda p: p["assets"][0].update(family=p["assets"][1]["family"]),
                     lambda p: p["assets"][0].update(family=" " + p["assets"][1]["family"] + " "),
                     lambda p: p["assets"][0].update(id=p["assets"][1]["id"]),
                     lambda p: p["assets"][0].update(file=p["assets"][1]["file"])]
        for index, mutate in enumerate(mutations):
            with self.subTest(case=index), self.assertRaises(ModuleFailure):
                value = deepcopy(original)
                mutate(value)
                packs.validate_pack(value)

    def test_install_rejects_missing_corrupt_mislabeled_and_animated_images(self):
        for invalid in (None, b"not an image", b"<svg></svg>"):
            with self.subTest(invalid=invalid), self.assertRaises(ModuleFailure):
                manifest, files = pack_fixture()
                if invalid is None:
                    files.pop("images/floor.png")
                else:
                    files["images/floor.png"] = invalid
                host().install_local(pack_archive(manifest, files))
        manifest, files = pack_fixture()
        files["images/floor.png"] = files["images/wall.jpg"]
        with self.assertRaises(ModuleFailure):
            host().install_local(pack_archive(manifest, files))
        output = io.BytesIO()
        Image.new("RGB", (4, 4), "red").save(output, "PNG", save_all=True,
            append_images=[Image.new("RGB", (4, 4), "blue")], duration=100, loop=0)
        files["images/floor.png"] = output.getvalue()
        with self.assertRaises(ModuleFailure):
            host().install_local(pack_archive(manifest, files))
        self.assertFalse(Package.objects.exists())

    def test_image_and_aggregate_pixel_and_byte_limits_apply_on_install_and_read(self):
        for constant, value in (("MAX_IMAGE_BYTES", 20), ("MAX_PACK_BYTES", 20),
                                ("MAX_IMAGE_PIXELS", 20), ("MAX_PACK_PIXELS", 600)):
            with self.subTest(constant=constant), patch.object(packs, constant, value), self.assertRaises(ModuleFailure):
                host().install_local(pack_archive())
        self.install()
        for constant, value in (("MAX_IMAGE_BYTES", 20), ("MAX_PACK_BYTES", 20),
                                ("MAX_IMAGE_PIXELS", 20), ("MAX_PACK_PIXELS", 600)):
            with self.subTest(read=constant), patch.object(packs, constant, value), self.assertRaises(MapError):
                self.read()

    def test_duplicate_pack_ids_and_invalid_json_cannot_install(self):
        manifest, files = pack_fixture()
        manifest["mapBuilder"]["packs"].append("second.json")
        files["second.json"] = deepcopy(files["packs/scenery.json"])
        with self.assertRaises(ModuleFailure):
            host().install_local(pack_archive(manifest, files))
        manifest, files = pack_fixture()
        files["packs/scenery.json"] = b"{invalid"
        with self.assertRaises(ModuleFailure):
            host().install_local(pack_archive(manifest, files))

    def test_archive_symlink_is_rejected_before_extraction(self):
        raw = io.BytesIO(pack_archive())
        with zipfile.ZipFile(raw, "a") as archive:
            entry = zipfile.ZipInfo("images/link.png")
            entry.create_system = 3
            entry.external_attr = (stat.S_IFLNK | 0o777) << 16
            archive.writestr(entry, "../../outside.png")
        with self.assertRaises(ModuleFailure):
            host().install_local(raw.getvalue())
        self.assertFalse(Package.objects.exists())

    def test_changed_extracted_art_catalog_or_archive_is_explicitly_unavailable(self):
        row = self.install()
        base = host().directory / "packages" / row.module_id / row.version / row.digest
        archive = host().directory / "archives" / (row.digest + ".zip")
        for path in (base / "images/floor.png", base / "packs/scenery.json", archive):
            original = path.read_bytes()
            path.write_bytes(original + b"changed")
            try:
                with self.subTest(path=path), self.assertRaisesRegex(MapError, "Reinstall the module"):
                    self.read()
                with self.assertRaisesRegex(MapError, "Reinstall the module"):
                    packs.catalog(self.campaign.pk, self.gm.pk)
            finally:
                path.write_bytes(original)
        self.assertEqual(self.read()["assetCount"], 4)

    def test_extracted_symlink_and_database_manifest_tampering_are_rejected(self):
        row = self.install()
        image = self.read()["assets"][0]["path"]
        original = image.read_bytes()
        outside = self.root / "outside.png"
        outside.write_bytes(original)
        image.unlink()
        try:
            image.symlink_to(outside)
        except (OSError, NotImplementedError):
            image.write_bytes(original)
            self.skipTest("Symlink creation unavailable on this host.")
        with self.assertRaises(MapError):
            self.read()
        image.unlink()
        image.write_bytes(original)
        image.write_bytes(bytes([original[0] ^ 1]) + original[1:])
        with self.assertRaises(MapError):
            self.read()
        image.write_bytes(original)
        row.manifest["author"] = "Tampered attribution"
        row.save(update_fields=["manifest"])
        with self.assertRaises(MapError):
            self.read()

    def test_signed_package_rechecks_current_signing_key_trust(self):
        key = Ed25519PrivateKey.generate()
        keys = {"test": base64.b64encode(key.public_key().public_bytes_raw()).decode()}
        raw = pack_archive()
        record = {"id": "example.builder-art", "version": "1.0.0", "sdk": ">=1.0.0 <2.0.0",
                  "download": "https://example.test/art.zip", "sha256": hashlib.sha256(raw).hexdigest(), "keyId": "test"}
        record["signature"] = base64.b64encode(key.sign(canonical(record))).decode()
        manager = ModulePackages(self.root / "modules", keys)
        manager.install(record, raw)
        manager.configure(self.campaign.pk, {record["id"]: record["version"]}, {}, "0")
        with patch("gravewright.modules.packages.host", return_value=manager):
            self.assertEqual(self.read()["license"], "CC0-1.0")
            manager.keys.clear()
            with self.assertRaises(MapError):
                self.read()
