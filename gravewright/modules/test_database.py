"""Module collections: what they accept, who reads them and what they refuse."""
import json
import uuid
from copy import deepcopy
from datetime import timedelta
from unittest.mock import patch

from django.test import Client, SimpleTestCase, TestCase
from django.utils import timezone

from gravewright.accounts.models import User
from gravewright.actors.models import Actor
from gravewright.campaigns.models import Campaign, Membership, StreamerLink
from gravewright.maps.models import Scene
from gravewright.tokens.test_visibility import SightScene

from . import database
from .models import ModuleCollection, ModuleRecord, Package
from .packages import CONTRACT, Contracts, ModuleFailure
from .test_live import activate

MODULE = "example.ledger"
LIMITS = CONTRACT["modules"]["limits"]
DECLARED = {"version": 1, "collections": {
    "factions": {"fields": {
        "name": {"type": "string", "required": True, "maxLength": 20}, "value": {"type": "number", "min": -100, "max": 100},
        "open": {"type": "boolean"}, "notes": {"type": "object"}, "tags": {"type": "array"},
        "since": {"type": "timestamp"}, "actor": {"type": "actor"}},
        "indexes": [{"fields": ["name", "actor"], "unique": True}]},
    "zones": {"read": "everyone", "fields": {
        "label": {"type": "string"}, "actor": {"type": "actor"}, "token": {"type": "token"}, "scene": {"type": "scene"},
        "item": {"type": "item"}, "journal": {"type": "journal"}}},
    "diaries": {"read": "owner", "fields": {"text": {"type": "string", "required": True}}}}}


class DatabaseCase(SightScene, TestCase):
    """The scene of the live tests: a hero of the player, an enemy they see and one they do not."""

    def setUp(self):
        super().setUp()
        self.scene.visibility = "players"
        self.scene.save()
        self.wall(3)
        self.far, self.near = self.enemy(5), self.enemy(2)
        self.other = self.join("other", "player")
        self.watcher = self.join("watcher", "streamer")
        for patcher in (patch.object(database, "pace", database.Pace(100000)),
                        patch("gravewright.campaigns.streamer.active", return_value=True)):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.declare(DECLARED)

    def declare(self, declared, *modules):
        self.revision = activate(self.campaign, MODULE, *modules)
        for row in Package.objects.all():
            row.manifest = {**row.manifest, "database": declared}
            row.save()

    def join(self, name, role):
        user = User.objects.create_user(email=f"{name}-database@example.test", password="a-long-password", name=name)
        Membership.objects.create(campaign=self.campaign, user=user, role=role)
        return user

    def post(self, action, collection="factions", user=None, module=MODULE, campaign=None, revision=None, **data):
        client = Client()
        client.force_login(user or self.gm)
        path = f"/api/tables/{(campaign or self.campaign).pk}/modules/{module}/database"
        body = json.dumps({"action": action, "collection": collection, "moduleSetRevision": revision or self.revision, **data})
        if action in ("get", "find", "count"):
            return client.get(path, {"question": body})
        return client.post(path, body, content_type="application/json")

    def do(self, action, collection="factions", user=None, **data):
        response = self.post(action, collection, user, **data)
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()["value"]

    def refused(self, code, action, collection="factions", user=None, **data):
        response = self.post(action, collection, user, **data)
        self.assertGreaterEqual(response.status_code, 400, response.content)
        self.assertEqual(response.json()["error"], code, response.content)
        return response.json()

    def names(self, **query):
        return [row["name"] for row in self.do("find", **query)["items"]]


class RecordTests(DatabaseCase):
    def test_a_record_is_written_read_changed_and_removed(self):
        made = self.do("insert", data={"name": "Guild", "value": 25, "actor": str(self.near.actor_id)})
        self.assertEqual((made["name"], made["value"], made["open"], made["version"]), ("Guild", 25, None, 1))
        self.assertEqual(self.do("get", id=made["id"]), made)
        changed = self.do("update", id=made["id"], patch={"value": 35, "actor": None}, ifVersion=1)
        self.assertEqual((changed["value"], changed["actor"], changed["name"], changed["version"]), (35, None, "Guild", 2))
        self.assertEqual(self.do("count"), 1)
        self.refused("conflict", "update", id=made["id"], patch={"value": 1}, ifVersion=1)
        self.refused("conflict", "remove", id=made["id"], ifVersion=1)
        self.refused("invalid_data", "remove", id=made["id"])
        self.assertIsNone(self.do("remove", id=made["id"], ifVersion=2))
        self.assertIsNone(self.do("get", id=made["id"]))
        self.refused("not_found", "update", id=made["id"], patch={}, ifVersion=2)
        row = ModuleCollection.objects.get()
        self.assertEqual((row.records_count, row.bytes_used), (0, 0))

    def test_values_follow_the_declaration(self):
        for data in (None, [], {}, {"name": None}, {"name": 5}, {"name": "x" * 21}, {"name": "a", "value": 101}, {"name": "a", "value": True},
                     {"name": "a", "open": 1}, {"name": "a", "notes": []}, {"name": "a", "tags": {}}, {"name": "a", "since": 1.5},
                     {"name": "a", "since": -1}, {"name": "a", "actor": "hero"}, {"name": "a", "other": 1}, {"name": "a", "id": str(uuid.uuid4())},
                     {"name": "a", "ownerId": str(self.gm.pk)}, {"name": "a\x00"}):
            self.refused("invalid_data", "insert", data=data)
        self.refused("not_found", "insert", data={"name": "a", "actor": str(uuid.uuid4())})
        elsewhere = Campaign.objects.create(name="Elsewhere", owner=self.gm)
        self.refused("not_found", "insert", data={"name": "a", "actor": str(Actor.objects.create(campaign=elsewhere, name="x").pk)})
        self.refused("not_found", "insert", "undeclared", data={"name": "a"})
        self.refused("invalid_data", "insert", data={"name": "a"}, owner=str(self.player.pk))
        self.refused("invalid_data", "drop")
        self.refused("stale_context", "find", revision="old")
        self.assertFalse(ModuleRecord.objects.exists())

    def test_a_document_that_is_gone_does_not_lock_its_record(self):
        actor = Actor.objects.create(campaign=self.campaign, name="Brief")
        made = self.do("insert", data={"name": "a", "actor": str(actor.pk)})
        actor.delete()
        self.assertEqual(self.do("update", id=made["id"], patch={"value": 1}, ifVersion=1)["value"], 1)

    def test_unique_fields_do_not_repeat(self):
        actor, other = str(self.near.actor_id), str(self.far.actor_id)
        first = self.do("insert", data={"name": "Guild", "actor": actor})
        self.refused("conflict", "insert", data={"name": "Guild", "actor": actor})
        second = self.do("insert", data={"name": "Guild", "actor": other})
        self.refused("conflict", "update", id=second["id"], patch={"actor": actor}, ifVersion=1)
        self.do("update", id=first["id"], patch={"value": 3}, ifVersion=1)
        # An empty field never repeats another.
        self.do("insert", data={"name": "Guild"})
        self.do("insert", data={"name": "Guild"})
        self.assertEqual(self.do("count"), 4)

    def test_limits_refuse_the_write_and_keep_what_was_there(self):
        self.refused("limit", "insert", data={"name": "big", "notes": {"x": "y" * LIMITS["databaseRecordBytes"]}})
        self.do("insert", data={"name": "one"})
        with patch.dict(database.LIMITS, databaseRecords=1):
            self.refused("limit", "insert", data={"name": "two"})
        used = ModuleCollection.objects.get().bytes_used
        with patch.dict(database.LIMITS, databaseTotalBytes=used + 10):
            self.refused("limit", "insert", "zones", data={"label": "a long enough label"})
            made = self.do("find")["items"][0]
            self.refused("limit", "update", id=made["id"], patch={"tags": ["x" * 40]}, ifVersion=1)
            self.do("remove", id=made["id"], ifVersion=1)
        with patch.object(database, "pace", database.Pace(1)):
            self.do("insert", data={"name": "one"})
            self.refused("limit", "insert", data={"name": "two"})
            self.do("find")

    def test_only_the_gm_writes(self):
        made = self.do("insert", "zones", data={"label": "a"})
        for user in (self.player, self.other, self.watcher):
            self.refused("permission_denied", "insert", "zones", user, data={"label": "b"})
            self.refused("permission_denied", "update", "zones", user, id=made["id"], patch={"label": "b"}, ifVersion=1)
            self.refused("permission_denied", "remove", "zones", user, id=made["id"], ifVersion=1)
        stranger = User.objects.create_user(email="stranger@example.test", password="a-long-password", name="Stranger")
        self.assertGreaterEqual(self.post("find", "zones", stranger).status_code, 400)
        self.assertEqual(self.do("get", "zones", id=made["id"])["label"], "a")


class QueryTests(DatabaseCase):
    def fill(self, *rows):
        return [self.do("insert", data=row) for row in rows]

    def test_filters_compare_by_type(self):
        self.fill({"name": "a", "value": 5, "open": True, "since": 1000}, {"name": "b", "value": 10, "open": False},
                  {"name": "c", "value": -3.5, "since": 3000}, {"name": "d"})
        order = [{"field": "name"}]
        for wanted, given in (("ab", {"value": {"$gt": 0}}), ("a", {"value": 5}), ("bc", {"value": {"$in": [10, -3.5]}}), ("b", {"open": False}),
                              ("cd", {"name": {"$gt": "b"}}), ("ac", {"since": {"$gte": 1000, "$lte": 3000}}), ("bd", {"since": None}),
                              ("a", {"value": {"$gte": 5}, "open": True}), ("", {"value": {"$in": []}}), ("abcd", {}), ("abcd", {"createdAt": {"$gt": 0}}),
                              ("abcd", {"version": 1})):
            self.assertEqual("".join(self.names(filter=given, orderBy=order)), wanted, given)
            self.assertEqual(self.do("count", filter=given), len(wanted), given)

    def test_text_is_only_a_value(self):
        self.fill({"name": "a' OR 1=1 --"}, {"name": 'b"}'}, {"name": "true"})
        self.assertEqual(self.names(filter={"name": "a' OR 1=1 --"}), ["a' OR 1=1 --"])
        self.assertEqual(self.names(filter={"name": 'b"}'}), ['b"}'])
        self.assertEqual(self.names(filter={"name": "' OR ''='"}), [])

    def test_wrong_queries_are_refused(self):
        for query in ({"filter": []}, {"filter": {"missing": 1}}, {"filter": {"data__name": 1}}, {"filter": {"notes": 1}}, {"filter": {"value": "5"}},
                      {"filter": {"value": {}}}, {"filter": {"value": {"$ne": 1}}}, {"filter": {"value": {"$in": 5}}}, {"filter": {"value": {"$in": [1] * 101}}},
                      {"filter": {"open": {"$gt": False}}}, {"filter": {"actor": {"$gt": str(uuid.uuid4())}}}, {"filter": {"ownerId": str(uuid.uuid4())}},
                      {"filter": {"value": {"$gt": None}}}, {"orderBy": "name"}, {"orderBy": [{"field": "tags"}]}, {"orderBy": [{"field": "actor"}]},
                      {"orderBy": [{"field": "name", "direction": "up"}]}, {"orderBy": [{"field": "name"}, {"field": "name"}]},
                      {"limit": 0}, {"limit": 101}, {"limit": True}, {"cursor": "x"}, {"cursor": 5}, {"sql": "select 1"}):
            self.refused("invalid_data", "find", **query)

    def test_pages_cover_every_record_once(self):
        self.fill(*({"name": f"n{index:02}", "value": index % 4} if index % 5 else {"name": f"n{index:02}"} for index in range(23)))
        for direction in ("asc", "desc"):
            order, seen, cursor = [{"field": "value", "direction": direction}], [], None
            while True:
                page = self.do("find", orderBy=order, limit=5, **({"cursor": cursor} if cursor else {}))
                seen += page["items"]
                cursor = page["nextCursor"]
                if cursor is None:
                    break
                self.assertEqual(len(page["items"]), 5)
            self.assertEqual(len({row["id"] for row in seen}), 23)
            values = [row["value"] for row in seen]
            known = [value for value in values if value is not None]
            self.assertEqual(known, sorted(known, reverse=direction == "desc"))
            self.assertEqual(values[len(known):], [None] * 5)

    def test_a_cursor_serves_only_its_own_query_and_member(self):
        self.declare({**DECLARED, "collections": {**DECLARED["collections"], "open": {"read": "everyone", "fields": {"name": {"type": "string"}}}}}, "example.other")
        for index in range(3):
            self.do("insert", "open", data={"name": str(index)})
            self.do("insert", "open", data={"name": str(index)}, module="example.other")
        cursor = self.do("find", "open", limit=1)["nextCursor"]
        self.assertEqual(len(self.do("find", "open", limit=1, cursor=cursor)["items"]), 1)
        self.refused("invalid_data", "find", "open", limit=1, cursor=cursor, filter={"name": "1"})
        self.refused("invalid_data", "find", "open", limit=1, cursor=cursor, orderBy=[{"field": "name"}])
        self.refused("invalid_data", "find", "open", user=self.player, limit=1, cursor=cursor)
        self.refused("invalid_data", "find", "open", module="example.other", limit=1, cursor=cursor)
        self.refused("invalid_data", "find", "open", limit=1, cursor=cursor[:-2] + "xx")


    def test_long_texts_order_by_their_start_and_still_page(self):
        self.declare({"version": 1, "collections": {"open": {"read": "everyone", "fields": {"text": {"type": "string"}}}}})
        same = "\u6f22" * 3000
        for end in "bac":
            self.do("insert", "open", data={"text": same + end})
        self.do("insert", "open", data={"text": "z" * 3000})
        seen, cursor = [], None
        while True:
            page = self.do("find", "open", limit=1, orderBy=[{"field": "text"}], **({"cursor": cursor} if cursor else {}))
            seen += page["items"]
            cursor = page["nextCursor"]
            if cursor is None:
                break
            self.assertLess(len(cursor), 1000)
        self.assertEqual(len({row["id"] for row in seen}), 4)
        self.assertEqual(seen[0]["text"][0], "z")
        self.refused("limit", "find", "open", filter={"text": "x" * database.MAX_QUESTION})


class ReaderTests(DatabaseCase):
    def test_a_stream_link_reads_and_cannot_write(self):
        made = self.do("insert", "zones", data={"label": "a"})
        StreamerLink.objects.create(campaign=self.campaign, guest=self.watcher, digest="d" * 64,
                                    expires_at=timezone.now() + timedelta(hours=1))
        self.assertEqual(self.do("count", "zones", self.watcher), 1)
        self.assertEqual(self.do("get", "zones", self.watcher, id=made["id"])["label"], "a")
        self.assertEqual(self.post("insert", "zones", self.watcher, data={"label": "b"}).status_code, 403)

    def test_a_question_never_writes_and_a_change_is_never_a_question(self):
        path = f"/api/tables/{self.campaign.pk}/modules/{MODULE}/database"
        self.client.force_login(self.gm)
        body = {"action": "insert", "collection": "zones", "moduleSetRevision": self.revision, "data": {"label": "a"}}
        self.assertEqual(self.client.get(path, {"question": json.dumps(body)}).status_code, 400)
        body = {"action": "count", "collection": "zones", "moduleSetRevision": self.revision}
        self.assertEqual(self.client.post(path, json.dumps(body), content_type="application/json").status_code, 400)
        for question in ("", "[]", "{", "[" * 6000):
            self.assertEqual(self.client.get(path, {"question": question}).status_code, 400, question[:5])
        self.assertFalse(ModuleRecord.objects.exists())

    def test_a_gm_collection_says_nothing_to_anyone_else(self):
        made = self.do("insert", data={"name": "Secret", "value": 1})
        for user in (self.player, self.watcher):
            self.assertIsNone(self.do("get", user=user, id=made["id"]))
            self.assertIsNone(self.do("get", user=user, id=str(uuid.uuid4())))
            self.assertEqual(self.do("find", user=user), {"items": [], "nextCursor": None})
            self.assertEqual(self.do("count", user=user, filter={"name": "Secret"}), 0)

    def test_an_owner_reads_their_own_records(self):
        mine = self.do("insert", "diaries", data={"text": "mine"}, owner=str(self.player.pk))
        theirs = self.do("insert", "diaries", data={"text": "theirs"}, owner=str(self.other.pk))
        self.do("insert", "diaries", data={"text": "nobody"})
        self.assertEqual(mine["ownerId"], str(self.player.pk))
        page = self.do("find", "diaries", self.player)
        self.assertEqual([row["text"] for row in page["items"]], ["mine"])
        self.assertEqual(self.do("count", "diaries", self.player), 1)
        self.assertIsNone(self.do("get", "diaries", self.player, id=theirs["id"]))
        self.assertEqual(self.do("count", "diaries", self.player, filter={"ownerId": str(self.other.pk)}), 0)
        self.assertEqual(self.do("find", "diaries", self.watcher)["items"], [])
        self.assertEqual(self.do("count", "diaries"), 3)
        self.assertEqual(self.do("count", "diaries", filter={"ownerId": None}), 1)
        given = self.do("update", "diaries", id=theirs["id"], patch={}, ifVersion=1, owner=str(self.player.pk))
        self.assertEqual(given["ownerId"], str(self.player.pk))
        self.assertEqual(self.do("count", "diaries", self.player), 2)
        self.refused("not_found", "insert", "diaries", data={"text": "x"}, owner=str(uuid.uuid4()))

    def test_a_public_record_keeps_the_documents_its_reader_cannot_open(self):
        hidden = Scene.objects.create(campaign=self.campaign, name="Vault", width=100, height=100, visibility="gm")
        hero = str(self.token.actor_id)
        first = self.do("insert", "zones", data={"label": "a", "actor": hero, "token": str(self.near.pk), "scene": str(self.scene.pk)})
        second = self.do("insert", "zones", data={"label": "b", "actor": str(self.far.actor_id), "token": str(self.far.pk), "scene": str(hidden.pk)})
        self.assertEqual(self.do("get", "zones", id=second["id"])["token"], str(self.far.pk))
        rows = {row["label"]: row for row in self.do("find", "zones", self.player)["items"]}
        self.assertEqual([rows["a"][name] for name in ("actor", "token", "scene")], [first[name] for name in ("actor", "token", "scene")])
        self.assertEqual([rows["b"][name] for name in ("actor", "token", "scene")], [None] * 3)
        for secret in (self.far.pk, self.far.actor_id, hidden.pk):
            self.assertNotIn(str(secret), json.dumps(rows))
            self.assertNotIn(str(secret), json.dumps(self.do("get", "zones", self.player, id=second["id"])))
        # Nor can a query tell that the hidden document is there.
        self.assertEqual(self.do("count", "zones", self.player, filter={"token": str(self.near.pk)}), 1)
        self.assertEqual(self.do("count", "zones", self.player, filter={"token": str(self.far.pk)}), 0)
        self.assertEqual(self.do("count", "zones", self.player, filter={"scene": {"$in": [str(hidden.pk), str(self.scene.pk)]}}), 1)
        self.refused("invalid_data", "count", "zones", self.player, filter={"token": None})
        self.assertEqual(self.do("count", "zones", filter={"token": str(self.far.pk)}), 1)


class IdentityTests(DatabaseCase):
    def test_modules_and_tables_keep_apart(self):
        self.declare(DECLARED, "example.other")
        made = self.do("insert", data={"name": "mine"})
        self.assertEqual(self.do("count", module="example.other"), 0)
        self.assertIsNone(self.do("get", module="example.other", id=made["id"]))
        self.refused("not_found", "remove", module="example.other", id=made["id"], ifVersion=1)
        elsewhere = Campaign.objects.create(name="Elsewhere", owner=self.gm)
        Membership.objects.create(campaign=elsewhere, user=self.gm, role="gm")
        revision = activate(elsewhere, MODULE)
        Package.objects.filter(module_id=MODULE).update(manifest={**Package.objects.get(module_id=MODULE).manifest, "database": DECLARED})
        self.assertIsNone(self.do("get", campaign=elsewhere, revision=revision, id=made["id"]))
        self.assertEqual(self.do("count", campaign=elsewhere, revision=revision), 0)

    def test_records_outlive_the_module(self):
        made = self.do("insert", data={"name": "kept"})
        self.revision = activate(self.campaign)
        self.refused("stale_context", "get", id=made["id"])
        Package.objects.all().delete()
        self.declare(DECLARED)
        self.assertEqual(self.do("get", id=made["id"])["name"], "kept")


class DeclarationTests(DatabaseCase):
    def altered(self, change, collection="factions"):
        declared = deepcopy(DECLARED)
        change(declared["collections"][collection])
        return declared

    def test_additions_apply_and_the_rest_leaves_the_records_readable(self):
        made = self.do("insert", data={"name": "Guild", "value": 7})
        self.declare(self.altered(lambda row: (row["fields"].update(motto={"type": "string"}), row["fields"]["name"].update(maxLength=40))))
        changed = self.do("update", id=made["id"], patch={"motto": "Coin first"}, ifVersion=1)
        self.assertEqual((changed["motto"], changed["value"]), ("Coin first", 7))
        for change in (lambda row: row["fields"].pop("value"), lambda row: row["fields"]["value"].update(type="string"),
                       lambda row: row["fields"]["name"].update(maxLength=5), lambda row: row["fields"].update(motto={"type": "string", "required": True}),
                       lambda row: row.update(read="everyone"), lambda row: row["indexes"].append({"fields": ["value"], "unique": True})):
            self.declare(self.altered(change))
            self.assertEqual(self.do("get", id=made["id"])["value"], 7)
            self.assertEqual(self.do("find", user=self.player)["items"], [])
            self.refused("unavailable", "insert", data={"name": "x"})
            self.refused("unavailable", "remove", id=made["id"], ifVersion=2)

    def test_an_empty_collection_takes_any_declaration(self):
        made = self.do("insert", data={"name": "Guild"})
        self.do("remove", id=made["id"], ifVersion=1)
        self.declare(self.altered(lambda row: row["fields"].update(name={"type": "number"})))
        self.assertEqual(self.do("insert", data={"name": 5})["name"], 5)


class ManifestTests(SimpleTestCase):
    def check(self, declared, **manifest):
        value = {"id": "example.ledger", "name": "Ledger", "version": "1.0.0", "description": "", "author": "a", "license": "MIT", "entry": "main.js",
                 "sdk": {"requires": ">=1.0.0 <1.1.0", "tested": "1.0.0"}, "database": declared, **manifest}
        Contracts().validate("schemas/manifest.json", value)
        database.validate_manifest(value)

    def test_declarations_are_checked_when_the_package_is_installed(self):
        self.check(DECLARED)
        fields = {"a": {"type": "string"}}
        for collections in ({}, {"bad name": {"fields": fields}}, {"x": {}}, {"x": {"fields": {}}}, {"x": {"fields": {"a": {"type": "date"}}}},
                            {"x": {"fields": {"id": {"type": "string"}}}}, {"x": {"fields": {"a__b": {"type": "number", "maxLength": 5}}}},
                            {"x": {"fields": {"a": {"type": "number", "min": 5, "max": 1}}}}, {"x": {"fields": {"a": {"type": "string", "min": 1}}}},
                            {"x": {"fields": fields, "write": "everyone"}}, {"x": {"fields": fields, "read": "player"}},
                            {"x": {"fields": fields, "indexes": [{"fields": ["a"]}]}}, {"x": {"fields": fields, "indexes": [{"fields": ["b"], "unique": True}]}},
                            {"x": {"fields": {"a": {"type": "array"}}, "indexes": [{"fields": ["a"], "unique": True}]}},
                            {f"x{index}": {"fields": fields} for index in range(LIMITS["databaseCollections"] + 1)}):
            with self.assertRaises((ModuleFailure, ValueError), msg=str(collections)[:200]):
                self.check({"version": 1, "collections": collections})
        with self.assertRaises((ModuleFailure, ValueError)):
            self.check({"version": 0, "collections": {"x": {"fields": fields}}})
