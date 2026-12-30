"""Typed, bounded calls materialize into native graphs without live template links."""

from copy import deepcopy
from uuid import UUID, uuid4

from django.test import SimpleTestCase, TestCase, override_settings

from gravewright.accounts.models import User
from gravewright.campaigns.models import Campaign, Membership
from gravewright.maps import blueprint_templates as templates
from gravewright.maps.blueprint_subgraphs import clean_definition
from gravewright.maps.blueprints import clean_blueprint, default_blueprint, evaluate_graph
from gravewright.maps.models import BlueprintTemplate, Scene, SceneObject
from gravewright.maps.services import MapError


def uid(number):
    return str(UUID(int=number))


def node(identifier, kind, **fields):
    return dict(id=identifier, type=kind, x=0, y=0, **fields)


def execution(origin, target, output="next", **fields):
    return dict(kind="execution", **{"from": origin, "to": target}, output=output, **fields)


def data(origin, target, output="value", input="value"):
    return dict(kind="data", **{"from": origin, "to": target}, output=output, input=input)


def port(identifier, endpoint, *, kind="execution", type=None, output="next", input="input", direction="inputs"):
    result = {"id": identifier, "kind": kind,
              "targets" if direction == "inputs" else "sources": [{"node": endpoint, **({"input": input} if direction == "inputs" else {"output": output})}]}
    if type is not None:
        result["type"] = type
    return result


def fixture():
    return {"version": 2, "bindings": [], "subgraph": {
        "graph": {"nodes": [node("set", "setVariable", scope="element", name="Result", valueType="number", value=1)], "edges": []},
        "parameters": [{"id": "amount", "label": "Amount", "type": "number", "default": 1, "path": ["nodes", 0, "value"]}],
        "inputs": [port("input", "set"), port("value", "set", kind="data", type="number", input="value")],
        "outputs": [port("next", "set", direction="outputs")]}}


def invoke(identifier="call", definition=None, version=1, template=1, parameters=None, bindings=None):
    return node(identifier, "invoke", templateId=uid(template), templateVersion=version,
                definition=deepcopy(definition if definition is not None else fixture()),
                bindings=bindings or {}, parameters=parameters or {})


def blueprint(*calls, event="interact"):
    result = default_blueprint()
    result["graphs"][event] = {"nodes": [node("event", "event", event=event), *calls],
                               "edges": [execution("event", call["id"]) for call in calls]}
    return result


class SubgraphContractTests(SimpleTestCase):
    def test_materialization_preserves_pins_and_independent_parameters(self):
        raw = blueprint(invoke("first", parameters={"amount": 7}), invoke("second", parameters={"amount": 9}))
        before = deepcopy(raw)
        result = clean_blueprint(raw)
        self.assertEqual(raw, before)
        self.assertEqual([row["type"] for row in result["graphs"]["interact"]["nodes"]], ["event", "setVariable", "setVariable"])
        self.assertEqual([row["value"] for row in evaluate_graph(result, "interact", "closed")["actions"]], [7, 9])
        self.assertEqual(len({row["nodeIds"][0] for row in result["instances"]}), 2)
        self.assertEqual([row["templateVersion"] for row in result["instances"]], [1, 1])
        self.assertEqual(clean_blueprint(result), result)
        raw["graphs"]["interact"]["nodes"][1]["definition"]["subgraph"]["parameters"][0]["default"] = 999
        self.assertEqual(evaluate_graph(result, "interact", "closed")["actions"][0]["value"], 7)

    def test_typed_external_input_and_output_ports_use_native_values(self):
        definition = {"version": 2, "bindings": [], "subgraph": {
            "graph": {"nodes": [node("compare", "compareValue", valueType="number", operator="gte", expected=3)], "edges": []},
            "parameters": [], "inputs": [port("number", "compare", kind="data", type="number", input="value")],
            "outputs": [port("result", "compare", kind="data", type="boolean", output="result", direction="outputs")]}}
        raw = blueprint()
        graph = raw["graphs"]["interact"]
        graph["nodes"] += [node("number", "getVariable", scope="element", name="Number", valueType="number", default=5),
                           invoke(definition=definition), node("check", "condition", state="open"), node("done", "reveal")]
        graph["edges"] = [execution("event", "check"), data("number", "call", input="number"),
                          data("call", "check", output="result", input="test"), execution("check", "done", "true")]
        self.assertEqual([row["type"] for row in evaluate_graph(raw, "interact", "closed")["actions"]], ["reveal"])
        graph["nodes"][1].update(valueType="text", default="5")
        with self.assertRaises(MapError):
            clean_blueprint(raw)

    def test_nested_parameters_and_named_execution_ports_expand_in_order(self):
        nested = invoke("nested", parameters={"amount": 2})
        definition = {"version": 2, "bindings": [], "subgraph": {
            "graph": {"nodes": [nested], "edges": []},
            "parameters": [{"id": "outerAmount", "label": "Amount", "type": "number", "default": 2,
                            "path": ["nodes", 0, "parameters", "amount"]}],
            "inputs": [port("begin", "nested")], "outputs": [port("finished", "nested", direction="outputs")]}}
        raw = blueprint(invoke("outer", definition, template=2, parameters={"outerAmount": 17}), invoke("after", template=3))
        raw["graphs"]["interact"]["edges"] = [execution("event", "outer", input="begin"), execution("outer", "after", "finished")]
        result = clean_blueprint(raw)
        self.assertEqual([row["value"] for row in evaluate_graph(result, "interact", "closed")["actions"]], [17, 1])
        self.assertEqual(len(result["instances"]), 3)

    def test_bindings_are_id_free_typed_and_nested_values_rebind(self):
        inner = fixture()
        inner["subgraph"]["graph"]["nodes"] = [node("set", "light", targetId={"binding": "lamp"}, enabled=True)]
        inner["subgraph"]["parameters"] = []
        inner["subgraph"]["inputs"] = [port("input", "set")]
        inner["bindings"] = [{"id": "lamp", "type": "light", "label": "Lamp"}]
        outer = {"version": 2, "bindings": [{"id": "target", "type": "light", "label": "Target"}], "subgraph": {
            "graph": {"nodes": [invoke("nested", inner, bindings={"lamp": {"binding": "target"}})], "edges": []},
            "parameters": [], "inputs": [port("input", "nested")], "outputs": [port("next", "nested", direction="outputs")]}}
        self.assertEqual(clean_definition(outer), outer)
        raw = blueprint(invoke(definition=outer, template=2, bindings={"target": uid(20)}))
        clean = clean_blueprint(raw, light_ids={uid(20)})
        self.assertEqual(clean["graphs"]["interact"]["nodes"][1]["targetId"], uid(20))
        with self.assertRaises(MapError):
            clean_blueprint(raw, light_ids={uid(21)})
        inner["bindings"][0]["type"] = "element"
        with self.assertRaises(MapError):
            clean_definition(inner)

    def test_recursive_identity_and_disconnected_cycles_are_rejected(self):
        nested = fixture()
        nested["subgraph"].update(graph={"nodes": [invoke("nested")], "edges": []}, parameters=[],
                                   inputs=[port("input", "nested")], outputs=[port("next", "nested", direction="outputs")])
        with self.assertRaisesMessage(MapError, "Blueprint subgraphs cannot contain a cycle."):
            clean_blueprint(blueprint(invoke(definition=nested)))
        raw = blueprint(invoke("first"), invoke("second"))
        raw["graphs"]["interact"]["edges"] += [execution("first", "second"), execution("second", "first")]
        with self.assertRaises(MapError):
            clean_blueprint(raw)

    def test_calls_and_native_nodes_share_per_graph_and_global_expansion_budget(self):
        with self.assertRaisesMessage(MapError, "Blueprint subgraph expansion limit reached."):
            clean_blueprint(blueprint(*[invoke("call" + str(i)) for i in range(16)]))
        raw = default_blueprint()
        for index in range(5):
            event = "signal:budget" + str(index)
            raw["graphs"][event] = blueprint(*[invoke("call" + str(i)) for i in range(7)], event=event)["graphs"][event]
        with self.assertRaisesMessage(MapError, "Blueprint subgraph expansion limit reached."):
            clean_blueprint(raw)
        raw = blueprint(invoke())
        for index in range(4):
            event = "signal:native" + str(index)
            graph = blueprint(event=event)["graphs"][event]
            graph["nodes"] += [node("n" + str(i), "reveal") for i in range(31 if index < 3 else 29)]
            raw["graphs"][event] = graph
        # 128 primitives plus one erased call must still exceed the shared budget.
        with self.assertRaisesMessage(MapError, "Blueprint subgraph expansion limit reached."):
            clean_blueprint(raw)

    def test_empty_unknown_ports_types_paths_and_executors_fail_closed(self):
        changes = [lambda row: row["subgraph"]["inputs"][0].update(kind="callback"),
                   lambda row: row["subgraph"]["outputs"][0]["sources"][0].update(output="missing"),
                   lambda row: row["subgraph"]["parameters"][0].update(path=["nodes", 0, "name"]),
                   lambda row: row["subgraph"]["graph"]["nodes"][0].update(type="python"),
                   lambda row: row["subgraph"]["graph"].update(nodes=[]),
                   lambda row: row["subgraph"]["inputs"][1].update(type="text"),
                   lambda row: row.update(executor="run"),
                   lambda row: row["subgraph"].update(parameters=[None])]
        for change in changes:
            definition = fixture()
            change(definition)
            with self.subTest(definition=definition), self.assertRaises(MapError):
                clean_definition(definition)
        for value in (True, "7", float("nan"), 1000001):
            with self.subTest(value=value), self.assertRaises(MapError):
                clean_blueprint(blueprint(invoke(parameters={"amount": value})))

    def test_delay_continuations_and_once_memory_are_isolated_per_call(self):
        definition = fixture()
        body = definition["subgraph"]
        body["graph"]["nodes"] = [node("once", "once"), node("wait", "delay", seconds=.1), body["graph"]["nodes"][0]]
        body["graph"]["edges"] = [execution("once", "wait", "true"), execution("wait", "set")]
        body["parameters"] = []
        body["inputs"] = [port("input", "once")]
        raw = clean_blueprint(blueprint(invoke("first", definition), invoke("second", definition)))
        first = evaluate_graph(raw, "interact", "closed", memory={})
        second = evaluate_graph(raw, "interact", "closed", memory=first["memory"], continuation=first["delay"]["continuation"])
        final = evaluate_graph(raw, "interact", "closed", memory=second["memory"], continuation=second["delay"]["continuation"])
        self.assertEqual(len(second["actions"]), 1)
        self.assertEqual(len(final["actions"]), 1)
        self.assertEqual(len(final["memory"]["interact"]), 2)
        retriggered = evaluate_graph(raw, "interact", "closed", memory=final["memory"])
        self.assertEqual(retriggered["actions"], [])
        self.assertNotIn("delay", retriggered)

    def test_movement_restrictions_are_checked_after_nested_expansion(self):
        raw = blueprint(invoke())
        raw["kind"], raw["states"] = "region", default_blueprint("region")["states"]
        raw["graphs"]["movement:beforeEnter"] = raw["graphs"].pop("interact")
        raw["graphs"]["movement:beforeEnter"]["nodes"][0]["event"] = "movement:beforeEnter"
        with self.assertRaises(MapError):
            clean_blueprint(raw)

    def test_materialized_metadata_cannot_hide_code_or_fail_after_native_node_removal(self):
        from gravewright.maps.blueprint_delays import semantic_hash
        raw = clean_blueprint(blueprint(invoke()))
        previous_hash = semantic_hash(raw)
        raw["instances"][0]["templateVersion"] = 2
        self.assertEqual(semantic_hash(raw), previous_hash)
        raw["instances"][0]["executor"] = "untrusted"
        with self.assertRaises(MapError):
            clean_blueprint(raw)
        del raw["instances"][0]["executor"]
        raw["graphs"]["interact"]["nodes"] = raw["graphs"]["interact"]["nodes"][:1]
        raw["graphs"]["interact"]["edges"] = []
        self.assertNotIn("instances", clean_blueprint(raw))

    def test_depth_size_duplicate_ports_and_expanded_fanout_are_bounded(self):
        nested = fixture()
        for index in range(9):
            nested = {"version": 2, "bindings": [], "subgraph": {
                "graph": {"nodes": [invoke("child", nested, template=index + 2)], "edges": []}, "parameters": [],
                "inputs": [port("input", "child")], "outputs": [port("next", "child", direction="outputs")]}}
        with self.assertRaisesMessage(MapError, "Blueprint subgraph expansion limit reached."):
            clean_blueprint(blueprint(invoke(definition=nested, template=100)))
        bad = fixture()
        bad["subgraph"]["inputs"].append(deepcopy(bad["subgraph"]["inputs"][0]))
        with self.assertRaises(MapError):
            clean_definition(bad)
        bad = fixture()
        bad["subgraph"]["graph"]["unexpected"] = "x" * 262144
        with self.assertRaises(MapError):
            clean_definition(bad)
        body = fixture()
        body["subgraph"].update(parameters=[], inputs=[port("input", "n0")], outputs=[])
        body["subgraph"]["graph"] = {"nodes": [node("n" + str(i), "reveal") for i in range(16)], "edges": []}
        body["subgraph"]["outputs"] = [{"id": "all", "kind": "execution", "sources": [{"node": "n" + str(i), "output": "next"} for i in range(16)]}]
        raw = blueprint(invoke(definition=body))
        graph = raw["graphs"]["interact"]
        for index in range(5):
            graph["nodes"].append(node("end" + str(index), "reveal"))
            graph["edges"].append(execution("call", "end" + str(index), "all"))
        with self.assertRaisesMessage(MapError, "Blueprint subgraph expansion limit reached."):
            clean_blueprint(raw)


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class SubgraphPersistenceTests(TestCase):
    def setUp(self):
        self.gm = User.objects.create_user("subgraph@example.test", "password-12345", name="GM")
        self.campaign = Campaign.objects.create(owner=self.gm, name="Subgraphs")
        Membership.objects.create(campaign=self.campaign, user=self.gm, role="gm")
        self.scene = Scene.objects.create(campaign=self.campaign, name="Scene", width=560, height=420)

    def test_library_revision_retry_and_replacement_never_change_materialized_instances(self):
        template_id, request_id = uuid4(), uuid4()
        payload = {"request_id": str(request_id), "expected_version": 0, "name": "Set value", "description": "", "definition": fixture()}
        saved = templates.mutate(self.campaign.pk, self.gm.pk, template_id, payload)
        self.assertEqual(saved, templates.mutate(self.campaign.pk, self.gm.pk, template_id, payload))
        self.assertEqual(saved["template"]["kind"], "subgraph")
        call = invoke(definition=saved["template"]["definition"])
        call.update(templateId=str(template_id), templateVersion=saved["template"]["version"])
        materialized = clean_blueprint(blueprint(call))
        revised = fixture()
        revised["subgraph"]["graph"]["nodes"][0]["value"] = revised["subgraph"]["parameters"][0]["default"] = 12
        updated = templates.mutate(self.campaign.pk, self.gm.pk, template_id, {**payload, "request_id": str(uuid4()), "expected_version": 1, "definition": revised})
        self.assertEqual(updated["template"]["version"], 2)
        self.assertEqual(evaluate_graph(materialized, "interact", "closed")["actions"][0]["value"], 1)
        self.assertEqual(materialized["instances"][0]["templateVersion"], 1)
        with self.assertRaises(MapError):
            templates.mutate(self.campaign.pk, self.gm.pk, template_id, {**payload, "request_id": str(uuid4())})

    def test_archive_clone_remaps_materialized_resources_and_snapshot_preserves_pins(self):
        from gravewright.administration.archives import export_campaign, import_campaign
        target = SceneObject.objects.create(scene=self.scene, kind="lights", data={"x": 70, "y": 70, "enabled": True})
        definition = fixture()
        definition["subgraph"]["graph"]["nodes"] = [node("set", "light", targetId={"binding": "lamp"}, enabled=False)]
        definition["subgraph"].update(parameters=[], inputs=[port("input", "set")])
        definition["bindings"] = [{"id": "lamp", "type": "light", "label": "Lamp"}]
        BlueprintTemplate.objects.create(campaign=self.campaign, name="Light", definition=definition)
        event = "signal:copy-" + str(self.campaign.pk)
        materialized = clean_blueprint(blueprint(invoke("call-" + str(self.campaign.pk), definition=definition,
                                                      bindings={"lamp": str(target.pk)}), event=event))
        owner = SceneObject.objects.create(scene=self.scene, kind="walls", data={"kind": "door", "blueprint": materialized})
        archived = export_campaign(self.campaign)
        clone = import_campaign(archived, self.gm, "Clone")
        copied = SceneObject.objects.get(scene__campaign=clone, kind="walls").data["blueprint"]
        cloned_light = SceneObject.objects.get(scene__campaign=clone, kind="lights")
        self.assertEqual(copied["graphs"][event]["nodes"][1]["targetId"], str(cloned_light.pk))
        self.assertEqual(copied["instances"], materialized["instances"])
        self.assertEqual(BlueprintTemplate.objects.get(campaign=clone).definition, definition)
        snapshot = export_campaign(self.campaign, snapshot=True)
        owner.data["blueprint"] = default_blueprint()
        owner.save(update_fields=["data"])
        import_campaign(snapshot, self.gm, target=self.campaign)
        owner.refresh_from_db()
        self.assertEqual(owner.data["blueprint"], materialized)

    def test_bound_foreign_shader_is_rejected_after_materialization(self):
        from gravewright.maps.blueprint_runtime import clean_native_blueprint
        other = Scene.objects.create(campaign=self.campaign, name="Other", width=560, height=420)
        shader = SceneObject.objects.create(scene=other, kind="shaders", data={})
        definition = fixture()
        definition["bindings"] = [{"id": "shader", "type": "shader", "label": "Shader"}]
        definition["subgraph"].update(parameters=[], inputs=[port("input", "set")])
        definition["subgraph"]["graph"]["nodes"] = [node("set", "shaderControl", targetId={"binding": "shader"}, property="enabled", value=False)]
        with self.assertRaises(MapError):
            clean_native_blueprint(blueprint(invoke(definition=definition, bindings={"shader": str(shader.pk)})), self.campaign.pk, self.scene.pk)


class SubgraphRuntimeTests(TestCase):
    from .test_builder_blueprints import BuilderBlueprintTests as _fixtures
    asset, post, save, generate = _fixtures.asset, _fixtures.post, _fixtures.save, _fixtures.generate
    files, generated, command = _fixtures.files, _fixtures.generated, _fixtures.command

    def setUp(self):
        self._fixtures.setUp(self)
        definition = {"version": 2, "bindings": [{"id": "lamp", "label": "Lamp", "type": "light"}], "subgraph": {
            "graph": {"nodes": [node("once", "once"), node("wait", "delay", seconds=.1),
                                 node("light", "light", targetId={"binding": "lamp"}, enabled=True)],
                      "edges": [execution("once", "wait", "true"), execution("wait", "light")]},
            "parameters": [{"id": "enabled", "label": "Enabled", "type": "boolean", "default": True, "path": ["nodes", 2, "enabled"]}],
            "inputs": [port("input", "once")], "outputs": [port("next", "light", direction="outputs")]}}
        self.doc["doors"][0]["blueprint"] = blueprint(
            invoke("first", definition, parameters={"enabled": True}, bindings={"lamp": self.light_id}),
            invoke("second", definition, parameters={"enabled": False}, bindings={"lamp": self.light_id}))

    def test_builder_remaps_materialized_resources_and_worker_resumes_isolated_calls_once(self):
        from datetime import timedelta
        from gravewright.maps.blueprint_delays import process_due_delays
        from gravewright.maps.models import AutomationDelay, MapBuilderProject
        self.generated()
        project = MapBuilderProject.objects.get(pk=self.project_id)
        authored = project.document["doors"][0]["blueprint"]
        native = self.door_object.data["blueprint"]
        self.assertEqual(authored["instances"], native["instances"])
        self.assertEqual({row["targetId"] for row in authored["graphs"]["interact"]["nodes"] if row["type"] == "light"}, {self.light_id})
        self.assertEqual({row["targetId"] for row in native["graphs"]["interact"]["nodes"] if row["type"] == "light"}, {str(self.light_object.pk)})
        request_id = uuid4()
        self.command("closed", request_id=request_id)
        self.command("closed", request_id=request_id)
        first = AutomationDelay.objects.get(status="pending")
        self.assertEqual(process_due_delays(now=first.due_at + timedelta(seconds=1))["completed"], 1)
        self.light_object.refresh_from_db()
        self.assertTrue(self.light_object.data["enabled"])
        second = AutomationDelay.objects.get(status="pending")
        self.assertNotEqual(first.pk, second.pk)
        self.assertEqual(process_due_delays(now=second.due_at + timedelta(seconds=1))["completed"], 1)
        self.light_object.refresh_from_db()
        self.assertFalse(self.light_object.data["enabled"])
        self.door_object.refresh_from_db()
        self.assertEqual(len(self.door_object.data["automationMemory"]["interact"]), 2)
        self.command("closed")
        self.assertFalse(AutomationDelay.objects.filter(status="pending").exists())
