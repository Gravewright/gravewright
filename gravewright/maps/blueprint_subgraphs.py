"""Compile version-pinned, declarative calls into ordinary native graph nodes.

Snapshots are authored data, not trusted library references. Compilation has no
database lookup or executor registry. The resulting graph and informational
provenance are persisted together; all normal ownership checks, copy/remapping,
control memory and durable continuations therefore see only native primitives.
"""

from copy import deepcopy
import json
from uuid import UUID, NAMESPACE_URL, uuid5

from .services import MapError


MAX_CALLS = 32
MAX_DEPTH = 8
MAX_PORTS = 16
MAX_BYTES = 262144
VALUE_TYPES = ("boolean", "number", "text", "state", "element", "elementset", "light", "lightset", "sound", "soundset")
_RESOURCES = dict(assets=None, lights=None, tracks=None, appearance_assets=None, shaders=None)


def _error():
    raise MapError("Invalid blueprint subgraph.")


def _fields(value, required, optional=()):
    if not isinstance(value, dict) or not set(required) <= value.keys() or value.keys() - set(required) - set(optional):
        _error()


def _bounded(value):
    pending, count = [(value, 0)], 0
    while pending:
        item, depth = pending.pop()
        count += 1
        if depth > 64 or count > 20000:
            _error()
        if isinstance(item, dict):
            pending.extend((entry, depth + 1) for entry in item.values())
        elif isinstance(item, list):
            pending.extend((entry, depth + 1) for entry in item)
    try:
        if len(json.dumps(value, allow_nan=False, ensure_ascii=False).encode("utf-8")) > MAX_BYTES:
            _error()
    except (ValueError, TypeError, RecursionError, OverflowError, UnicodeError):
        _error()


def _uuid(value):
    try:
        if not isinstance(value, str):
            _error()
        return str(UUID(value))
    except (ValueError, TypeError, AttributeError):
        _error()


def _pin(node):
    identifier = _uuid(node["templateId"])
    version = node["templateVersion"]
    if type(version) is not int or not 1 <= version <= 2147483647:
        _error()
    return identifier, version


def clean_instances(raw, graphs):
    """Keep bounded provenance without treating it as an authorization claim.

    Native editing/removal may remove materialized nodes. Drop those entries
    instead of retaining executable hidden source or blocking normal editing.
    """
    from .blueprints import _identifier
    if not isinstance(raw, list) or len(raw) > MAX_CALLS:
        _error()
    result, seen = [], set()
    for row in raw:
        _fields(row, ("event", "id", "templateId", "templateVersion", "nodeIds"))
        event, identifier = row["event"], _identifier(row["id"])
        if not isinstance(event, str) or (event, identifier) in seen:
            _error()
        seen.add((event, identifier))
        pin = _pin(row)
        if not isinstance(row["nodeIds"], list) or len(row["nodeIds"]) > 32:
            _error()
        ids = [_identifier(key) for key in row["nodeIds"]]
        if len(set(ids)) != len(ids):
            _error()
        graph = graphs.get(event, {})
        if not isinstance(graph, dict) or not isinstance(graph.get("nodes", []), list):
            _error()
        available = {_identifier(node.get("id")) if isinstance(node, dict) else _error() for node in graph.get("nodes", [])}
        retained = [key for key in ids if key in available]
        if retained:
            result.append(dict(event=event, id=identifier, templateId=pin[0], templateVersion=pin[1], nodeIds=retained))
    return result


def _definition(raw, values=None, parameters=None):
    try:
        return _resolve(raw, values, parameters)
    except (KeyError, TypeError, AttributeError, IndexError):
        _error()


def _resolve(raw, values=None, parameters=None):
    """Resolve ID-free resources and scalar settings before native validation."""
    from .blueprint_templates import BINDING_TYPES, MAX_BINDINGS, MAX_PARAMETERS, _scalar, _text, _at, parameter_options, resource_slots
    from .blueprints import _identifier
    _fields(raw, ("version", "subgraph", "bindings"))
    if type(raw["version"]) is not int or raw["version"] != 2:
        _error()
    subgraph = raw["subgraph"]
    _fields(subgraph, ("graph", "parameters", "inputs", "outputs"))
    if not isinstance(raw["bindings"], list) or len(raw["bindings"]) > MAX_BINDINGS:
        _error()
    bindings = {}
    for row in raw["bindings"]:
        _fields(row, ("id", "type", "label"))
        key = _identifier(row["id"])
        if key in bindings or row["type"] not in BINDING_TYPES:
            _error()
        _text(row["label"], 120)
        bindings[key] = row
    if values is None:
        values = {key: str(uuid5(NAMESPACE_URL, "gravewright-subgraph-binding:" + key)) for key in bindings}
    if not isinstance(values, dict) or values.keys() != bindings.keys():
        _error()
    resolved = {key: _uuid(value) for key, value in values.items()}
    document = {"graphs": {"subgraph": deepcopy(subgraph["graph"])}}
    used = set()
    for parent, field, kind in resource_slots(document):
        marker = parent[field]
        _fields(marker, ("binding",))
        key = marker["binding"]
        if not isinstance(key, str) or key not in bindings or bindings[key]["type"] != kind:
            _error()
        parent[field] = resolved[key]
        used.add(key)
    if used != bindings.keys():
        _error()
    rows = subgraph["parameters"]
    if not isinstance(rows, list) or len(rows) > MAX_PARAMETERS:
        _error()
    options = {json.dumps(row["path"][2:]): row for row in parameter_options(document)}
    declared, paths = {}, set()
    graph = document["graphs"]["subgraph"]
    for row in rows:
        _fields(row, ("id", "label", "type", "default", "path"))
        key = _identifier(row["id"])
        if key in declared or key in bindings or not isinstance(row["path"], list):
            _error()
        path = json.dumps(row["path"])
        option = options.get(path)
        if option is None or path in paths or row["type"] != option["type"] or not _scalar(row["type"], row["default"]):
            _error()
        if option["default"] != row["default"] or row["type"] != "number" and type(option["default"]) is not type(row["default"]):
            _error()
        _text(row["label"], 120)
        declared[key] = row
        paths.add(path)
    if parameters is None:
        parameters = {}
    if not isinstance(parameters, dict) or parameters.keys() - declared.keys():
        _error()
    for key, row in declared.items():
        value = parameters.get(key, row["default"])
        if not _scalar(row["type"], value):
            _error()
        parent, field = _at(graph, row["path"])
        parent[field] = deepcopy(value)
    return {**deepcopy(subgraph), "graph": graph}


def clean_definition(raw):
    _bounded(raw)
    resolved = _definition(raw)
    Expansion().subgraph(resolved, None, _RESOURCES, (), ())
    return deepcopy(raw)


def resolve_definition(raw, bindings, parameters=None):
    _bounded(raw)
    resolved = _definition(raw, bindings, parameters)
    Expansion().subgraph(resolved, None, _RESOURCES, (), ())
    return resolved


class Expansion:
    def __init__(self):
        self.nodes = 0
        self.calls = 0
        self.instances = []

    def _count(self, call=False):
        from .blueprints import MAX_BLUEPRINT_NODES
        self.nodes += 1
        self.calls += int(call)
        if self.nodes > MAX_BLUEPRINT_NODES or self.calls > MAX_CALLS:
            raise MapError("Blueprint subgraph expansion limit reached.")

    def graph(self, raw, event, resources):
        if (not isinstance(raw, dict) or not isinstance(raw.get("nodes"), list)
                or not any(isinstance(node, dict) and node.get("type") == "invoke" for node in raw["nodes"])):
            if isinstance(raw, dict) and isinstance(raw.get("nodes"), list):
                self.nodes += len(raw["nodes"])
                if self.calls and self.nodes > 128:
                    raise MapError("Blueprint subgraph expansion limit reached.")
            return raw
        _bounded(raw)
        graph, _ = self._graph(raw, event, resources, (), ())
        return graph

    def _graph(self, raw, event, resources, prefix, stack):
        from .blueprints import MAX_GRAPH_NODES, MAX_GRAPH_EDGES, _identifier, _number, _clean_node
        _fields(raw, ("nodes", "edges"))
        if not isinstance(raw["nodes"], list) or not 1 <= len(raw["nodes"]) <= MAX_GRAPH_NODES or not isinstance(raw["edges"], list) or len(raw["edges"]) > MAX_GRAPH_EDGES:
            raise MapError("Blueprint graph limit reached.")
        start, nodes, edges, entries = self.nodes, [], [], {}
        for source in raw["nodes"]:
            if not isinstance(source, dict):
                _error()
            key = _identifier(source.get("id"))
            if key in entries:
                raise MapError("Duplicate blueprint node identifier.")
            if source.get("type") == "invoke":
                _fields(source, ("id", "type", "x", "y", "templateId", "templateVersion", "definition", "bindings", "parameters"))
                for coordinate in ("x", "y"):
                    _number(source[coordinate], 0, 5000, label="node position")
                self._count(call=True)
                pin = _pin(source)
                if pin in stack:
                    raise MapError("Blueprint subgraphs cannot contain a cycle.")
                if len(stack) >= MAX_DEPTH:
                    raise MapError("Blueprint subgraph expansion limit reached.")
                path = (*prefix, key, pin[0], pin[1])
                resolved = _definition(source["definition"], source["bindings"], source["parameters"])
                compiled, inputs, outputs = self.subgraph(resolved, event, resources, path, (*stack, pin))
                entries[key] = {"inputs": inputs, "outputs": outputs}
                nodes.extend(compiled["nodes"])
                edges.extend(compiled["edges"])
                self.instances.append(dict(event=event, id=self._id(prefix, key), templateId=pin[0], templateVersion=pin[1],
                                           nodeIds=[node["id"] for node in compiled["nodes"]]))
            else:
                self._count()
                node = _clean_node(source, event, version=2, **resources)
                if prefix and node["type"] == "event":
                    _error()
                node["id"] = self._id(prefix, key)
                entries[key] = {"node": node}
                nodes.append(node)
            if self.nodes - start > MAX_GRAPH_NODES or len(edges) > MAX_GRAPH_EDGES:
                raise MapError("Blueprint subgraph expansion limit reached.")
        incoming = {key: 0 for key in entries}
        successors = {key: [] for key in entries}
        for edge in raw["edges"]:
            if not isinstance(edge, dict) or edge.get("kind") not in ("data", "execution"):
                _error()
            kind = edge["kind"]
            _fields(edge, ("kind", "from", "to", "output", "input") if kind == "data" else ("kind", "from", "to", "output"), ("input",))
            source, target = entries.get(_identifier(edge["from"])), entries.get(_identifier(edge["to"]))
            if source is None or target is None:
                raise MapError("Blueprint connection references a missing node.")
            incoming[edge["to"]] += 1
            successors[edge["from"]].append(edge["to"])
            origins, produced = self._output(source, edge["output"], kind)
            destinations = self._input(target, edge.get("input", "input"), kind, produced)
            for origin in origins:
                for destination in destinations:
                    edges.append({"from": origin["node"], "output": origin["output"], "to": destination["node"], "kind": kind,
                                  **({"input": destination["input"]} if kind == "data" else {})})
                    if len(edges) > MAX_GRAPH_EDGES:
                        raise MapError("Blueprint subgraph expansion limit reached.")
        pending, visited = [key for key, count in incoming.items() if not count], 0
        while pending:
            key = pending.pop()
            visited += 1
            for target in successors[key]:
                incoming[target] -= 1
                if incoming[target] == 0:
                    pending.append(target)
        if visited != len(entries):
            raise MapError("Blueprint connections cannot contain a cycle.")
        return {"nodes": nodes, "edges": edges}, entries

    @staticmethod
    def _id(prefix, key):
        return "sg_" + uuid5(NAMESPACE_URL, json.dumps([*prefix, key], separators=(",", ":"))).hex if prefix else key

    @staticmethod
    def _input(entry, port, kind, produced=None):
        from .blueprints import PURE_NODE_TYPES, accepts_data_type
        if not isinstance(port, str):
            _error()
        if "node" in entry:
            node = entry["node"]
            if kind == "execution":
                if port != "input" or node["type"] == "event" or node["type"] in PURE_NODE_TYPES:
                    _error()
            elif not accepts_data_type(node, port, produced):
                _error()
            return [{"node": node["id"], "input": port}]
        row = entry["inputs"].get(port)
        if row is None or row["kind"] != kind or kind == "data" and row["type"] != produced:
            _error()
        return row["targets"]

    @staticmethod
    def _output(entry, port, kind):
        from .blueprints import data_outputs, execution_outputs
        if not isinstance(port, str):
            _error()
        if "node" in entry:
            node = entry["node"]
            ports = execution_outputs(node) if kind == "execution" else data_outputs(node)
            if port not in ports:
                _error()
            return [{"node": node["id"], "output": port}], ports[port] if kind == "data" else None
        row = entry["outputs"].get(port)
        if row is None or row["kind"] != kind:
            _error()
        return row["sources"], row.get("type")

    def subgraph(self, definition, event, resources, prefix, stack):
        from .blueprints import _clean_graph, _identifier
        graph, entries = self._graph(definition["graph"], event, resources, prefix, stack)
        graph = _clean_graph(graph, event, version=2, require_event=False, **resources)
        result = []
        bound_inputs = {(edge["to"], edge["input"]) for edge in graph["edges"] if edge["kind"] == "data"}
        for direction in ("inputs", "outputs"):
            rows = definition[direction]
            if not isinstance(rows, list) or len(rows) > MAX_PORTS:
                _error()
            ports = {}
            field = "targets" if direction == "inputs" else "sources"
            endpoint = "input" if direction == "inputs" else "output"
            for row in rows:
                _fields(row, ("id", "kind", field), ("type",))
                key, kind = _identifier(row["id"]), row["kind"]
                if key in ports or kind not in ("execution", "data"):
                    _error()
                if kind == "data" and row.get("type") not in VALUE_TYPES or kind == "execution" and "type" in row:
                    _error()
                locations = row[field]
                if not isinstance(locations, list) or not 1 <= len(locations) <= 32 or kind == "data" and direction == "outputs" and len(locations) != 1:
                    _error()
                mapped = []
                for location in locations:
                    _fields(location, ("node", endpoint))
                    entry = entries.get(_identifier(location["node"]))
                    if entry is None:
                        _error()
                    if direction == "inputs":
                        actual = self._input(entry, location[endpoint], kind, row.get("type"))
                        for target in actual:
                            pair = (target["node"], target["input"])
                            if kind == "data" and pair in bound_inputs:
                                _error()
                            if kind == "data":
                                bound_inputs.add(pair)
                    else:
                        actual, produced = self._output(entry, location[endpoint], kind)
                        if kind == "data" and produced != row["type"]:
                            _error()
                    mapped.extend(actual)
                if len(mapped) > 32 or len({json.dumps(location, sort_keys=True) for location in mapped}) != len(mapped):
                    _error()
                ports[key] = {**deepcopy(row), field: mapped}
            result.append(ports)
        return graph, *result
