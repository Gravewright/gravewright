"""Maps inside maps: a world, one of its continents, a forest there, a dungeon in it.

Every layer is a scene of its own, so it keeps its size, grid, tokens and fog. The
tree only says which map details which; the scene list shows a tree as one map.
"""

from .models import Scene
from .services import MapError

MAX_DEPTH = 8


def parents(campaign_id):
    return dict(Scene.objects.filter(campaign_id=campaign_id).values_list("pk", "parent_id"))


def branch(row, tree=None):
    """The map and everything below it."""
    tree = parents(row.campaign_id) if tree is None else tree
    children = {}
    for pk, parent in tree.items():
        children.setdefault(parent, []).append(pk)
    found, pending = [], [row.pk]
    while pending:
        pk = pending.pop()
        found.append(pk)
        pending.extend(children.get(pk, ()))
    return found


def _depth(pk, tree):
    depth = 0
    while pk is not None:
        depth += 1
        pk = tree.get(pk)
    return depth


def refusal(row, parent):
    """Why ``row`` cannot become a layer of ``parent``, or None."""
    tree = parents(row.campaign_id)
    below = branch(row, tree)
    if parent.pk in below:
        return "A map cannot be a layer of itself."
    height = max(_depth(pk, tree) for pk in below) - _depth(row.pk, tree) + 1
    if _depth(parent.pk, tree) + height > MAX_DEPTH:
        return f"Maps support at most {MAX_DEPTH} layers."
    return None


def place(row, parent):
    """Make the map a layer of another one, or a map of its own again."""
    if parent is not None:
        reason = refusal(row, parent)
        if reason:
            raise MapError(reason)
        if row.folder_id != parent.folder_id:
            _folder(row, parent.folder)
    row.parent = parent
    row.save(update_fields=["parent", "updated_at"])


def destination(value, who):
    """Validate where the scene of a new project goes: a map and, maybe, what opens it there."""
    from gravewright.journals.services import identifier
    if (not isinstance(value, dict) or set(value) - {"parentId", "regionId", "q", "r", "pointId"}
            or any(key in value and type(value[key]) is not int for key in ("q", "r"))):
        raise MapError("Invalid map layer.")
    parent = Scene.objects.filter(campaign_id=who.campaign_id, pk=identifier(value.get("parentId"))).first()
    if parent is None:
        raise MapError("Scene not found or access denied.", "not_found")
    clean = {"parentId": str(parent.pk)}
    if value.get("regionId"):
        clean["regionId"] = str(identifier(value["regionId"]))
    elif value.get("pointId"):
        if "q" not in value or "r" not in value:
            raise MapError("Invalid map layer.")
        clean.update(q=value["q"], r=value["r"], pointId=str(identifier(value["pointId"])))
    return clean


def attach(row, target, who):
    """Put a new scene where its project was meant to go.

    The larger map may have changed since then. A missing region or point leaves a plain
    layer, and a missing map leaves the scene on its own.
    """
    from gravewright.journals.services import JournalError
    try:
        target = destination(target, who)
    except (MapError, JournalError):
        return
    parent = Scene.objects.get(pk=target["parentId"])
    opener = {key: target[key] for key in ("regionId", "q", "r", "pointId") if key in target}
    if opener:
        from .hexcrawl import apply
        try:
            apply(parent, who, {"op": "link", **opener, "sceneId": str(row.pk)})
        except MapError:
            pass
        row.refresh_from_db()
    if row.parent_id is None and not refusal(row, parent):
        place(row, parent)


def move(row, folder):
    """Put a map in a folder with its layers; a layer that leaves its map's folder leaves the map."""
    row.parent = None
    _folder(row, folder)
    row.version += 1
    row.save()


def _folder(row, folder):
    Scene.objects.filter(pk__in=branch(row)).update(folder=folder)
    row.folder = folder


def remove(row):
    """Delete one map; its layers move up to the map that contained it."""
    Scene.objects.filter(parent=row).update(parent=row.parent)
    row.delete()
