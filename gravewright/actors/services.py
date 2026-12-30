"""Actor directory, resource ownership and revision-checked system sheets."""

from copy import deepcopy

from django.db import transaction

from gravewright.campaigns.catalog import get_ruleset
from gravewright.campaigns.models import Campaign, Membership
from gravewright.campaigns.variants import resolve as variant_policy
from gravewright.campaigns.read_scope import scope as read_scope
from gravewright.journals.services import identifier, member
from gravewright.maps.models import Receipt
from gravewright.maps.services import MapError, color, manage, title
from gravewright.campaigns.systems import (
    actor_templates, asset_provider, asset_provider_for, normalize_actor, remove_asset_references,
    resolve_system_id,
)

from .models import Actor, Asset, Folder


def types(system_id, *, campaign_id=None):
    ruleset = get_ruleset(system_id, campaign_id=campaign_id)
    return deepcopy(ruleset.get("actorTypes", [])) if ruleset else []


def actor_type(system_id, value=None, *, campaign_id=None):
    available = types(system_id, campaign_id=campaign_id)
    if value is None and available:
        value = available[0]["id"]
    if not isinstance(value, str) or value not in {t["id"] for t in available}:
        raise MapError("Choose an actor type provided by this campaign's system.")
    return value


def access(actor, who, edit=False, *, variant_checked=False):
    from gravewright.table.ownership import allows
    policy = None if variant_checked else variant_policy(who.campaign)
    if policy and not policy.matches(actor.data):
        return False
    return allows(actor.permissions, who, edit=edit)


def get(value, who, edit=False):
    row = Actor.objects.filter(
        pk=identifier(value), campaign_id=who.campaign_id
    ).first()
    if row is None or not access(row, who, edit):
        raise MapError("Character not found or access denied.", "not_found")
    return row


def _asset_path(provider):
    """Where a sheet names the shared asset it is drawn with, as its system declares."""
    return ((provider or {}).get("template") or {}).get("dataPath")


def _value(data, path):
    for key in path:
        data = data.get(key) if isinstance(data, dict) else None
    return data


def sheet_assets(who, kind):
    """IDs of the campaign's shared assets used by the sheets this member may read.

    A GM's upload without an actor may be a blank sheet or a whole adventure; only
    its use in a readable sheet tells a player that it exists.
    """
    path = _asset_path(asset_provider_for(kind=kind))
    if not path:
        return set()
    from gravewright.table.ownership import allows
    from gravewright.tokens.models import Token
    actors = Actor.objects.filter(campaign_id=who.campaign_id)
    policy = variant_policy(who.campaign)
    if policy:
        actors = policy.filter_queryset(actors)
    used = {pk: value for pk, permissions, value in actors.values_list(
        "pk", "permissions", "data__" + "__".join(path)) if allows(permissions, who)}
    snapshots = Token.objects.filter(scene__campaign_id=who.campaign_id, linked=False, hidden=False).values_list(
        "actor_id", "snapshot__" + "__".join(path))
    return {value for value in (*used.values(), *(value for pk, value in snapshots if pk in used))
            if isinstance(value, str) and value}


def reads_asset(asset, who):
    """Whether this member may read the file through a sheet."""
    if who.role == "gm":
        return True
    if asset.actor_id:
        return access(asset.actor, who)
    return str(asset.pk) in sheet_assets(who, asset.kind)


def shared_assets(who):
    """The campaign's assets without an actor that this member may read."""
    rows = list(Asset.objects.filter(campaign_id=who.campaign_id, actor__isnull=True).order_by("created_at"))
    if who.role == "gm":
        return rows
    used = {kind: sheet_assets(who, kind) for kind in {row.kind for row in rows}}
    return [row for row in rows if str(row.pk) in used[row.kind]]


def _keep_asset(who, clean, old):
    """A player's own sheet must not become the way to open a file they only know by ID."""
    provider = asset_provider(who.campaign.system)
    path = _asset_path(provider)
    if who.role == "gm" or not path:
        return
    chosen = _value(clean, path)
    if chosen and chosen != _value(old, path) and chosen not in sheet_assets(who, provider["kind"]):
        raise MapError("File not found.", "not_found")


def revision(row, expected, field="version"):
    if str(getattr(row, field)) != str(expected):
        raise MapError("This sheet was changed in another window.", "conflict")


def image_url(row, kind):
    asset = max(
        (a for a in row.assets.all() if a.kind == kind),
        key=lambda a: a.created_at,
        default=None,
    )
    return f"/game/actors/asset/{asset.pk}" if asset else None


def project(row, who, *, variant_checked=False):
    """Serialize actor metadata for one member; this does not include sheet data."""
    return dict(
        id=str(row.pk),
        containerId=str(row.campaign_id),
        name=row.name,
        actorType=row.type,
        systemId=resolve_system_id(who.campaign.system),
        folderId=str(row.folder_id) if row.folder_id else None,
        canEdit=access(row, who, True, variant_checked=variant_checked),
        canOpen=access(row, who, variant_checked=variant_checked),
        version=row.version,
        sheetVersion=row.sheet_version,
        portraitUrl=image_url(row, "portrait") if access(row, who, variant_checked=variant_checked) else None,
        tokenUrl=image_url(row, "token") if access(row, who, variant_checked=variant_checked) else None,
        **({"permissions": row.permissions} if who.role == "gm" else {}),
    )


@read_scope()
def state(campaign, user):
    who = member(campaign, user)
    provider = asset_provider(who.campaign.system)
    from gravewright.table.ownership import allows
    queryset = Actor.objects.filter(campaign_id=campaign).defer("data").prefetch_related("assets").order_by("name")
    policy = variant_policy(who.campaign)
    if policy:
        queryset = policy.filter_queryset(queryset)
    visible = [
        a
        for a in queryset
        if allows(a.permissions, who, listing=True)
    ]
    all_folders = {f.pk: f for f in Folder.objects.filter(campaign_id=campaign)}
    allowed = set(all_folders) if who.role == "gm" else set()
    for actor in visible:
        cursor = actor.folder_id
        while cursor in all_folders and cursor not in allowed:
            allowed.add(cursor)
            cursor = all_folders[cursor].parent_id
    templates = actor_templates(who.campaign.system, campaign)
    if templates and who.role != "gm":
        used = sheet_assets(who, provider["kind"]) if provider else set()
        templates = [row for row in templates if row["id"] in used]
    return {
        "actorTypes": types(who.campaign.system, campaign_id=who.campaign_id),
        "actors": [project(a, who, variant_checked=True) for a in visible],
        "folders": [
            dict(
                id=str(f.pk),
                name=f.name,
                label=f.name,
                color=f.color,
                parentId=str(f.parent_id) if f.parent_id else None,
            )
            for f in all_folders.values()
            if f.pk in allowed
        ],
        "templates": templates,
        "templateConfig": deepcopy(provider.get('template')) if provider else None,
        "is_gm": who.role == "gm",
        "systemId": resolve_system_id(who.campaign.system),
        "players": [
            {"id": str(m.user_id), "name": m.user.name}
            for m in Membership.objects.select_related("user").filter(
                campaign_id=campaign, role="player"
            )
        ],
    }


def folder(value, who):
    if not value:
        return None
    found = Folder.objects.filter(
        pk=identifier(value), campaign_id=who.campaign_id
    ).first()
    if not found:
        raise MapError("Folder not found.")
    return found


def sheet(campaign, user, actor_id, token_id=None):
    """Read an authorized actor sheet or an unlinked token's independent snapshot."""
    who = member(campaign, user)
    if token_id:
        from gravewright.tokens.services import control
        from gravewright.tokens.services import get as get_token

        t = get_token(token_id, who)
        if identifier(actor_id) != t.actor_id:
            raise MapError("Token does not belong to this actor.", "not_found")
        if not (control(t, who) or access(t.actor, who, variant_checked=True)):
            raise MapError("Sheet not available.", "forbidden")
        row = t.actor
        data = row.data if t.linked else t.snapshot
        view = project(row, who, variant_checked=True)
        view.update(
            canEdit=control(t, who),
            sheetVersion=row.sheet_version if t.linked else t.sheet_version,
            name=(data.get("token") if isinstance(data.get("token"), dict) else {}).get("name", row.name)
            if not t.linked
            else row.name,
            tokenId=str(t.pk) if not t.linked else None,
        )
    else:
        row = get(actor_id, who)
        data = row.data
        view = project(row, who)
    view["data"] = deepcopy(data)
    return view


def save_sheet(who, data, *, operation_id=None):
    """Validate revisions and system data before updating actor or token sheet data."""
    from gravewright.modules import document_events
    operation_id = operation_id or document_events.current_operation()
    with document_events.operation(operation_id):
        return _save_sheet(who, data, operation_id)


def _save_sheet(who, data, operation_id):
    from gravewright.modules import document_events
    captured = document_events.before(who, 'actors', 'sheet.save', data) if operation_id else None
    token = None
    if data.get("tokenId"):
        from gravewright.tokens.services import control
        from gravewright.tokens.services import get as get_token

        token = get_token(data["tokenId"], who)
        if not control(token, who):
            raise MapError("Sheet is read only.", "forbidden")
        row = token.actor
        if token.linked:
            token = None
    else:
        row = get(data.get("actorId"), who, True)
    target = token or row
    revision(target, data.get("sheetVersion"), "sheet_version")
    old = token.snapshot if token else row.data
    clean = normalize_actor(
        who.campaign.system, data.get("data"), old, who.role == "gm",
        campaign_id=who.campaign_id,
    )
    _keep_asset(who, clean, old)
    policy = variant_policy(who.campaign)
    if policy:
        try:
            clean = policy.prepare(clean, old)
        except ValueError:
            raise MapError("Character not found or access denied.", "not_found") from None
    if token:
        token.snapshot = clean
        token.sheet_version += 1
        token.version += 1
        token.save()
    else:
        revision(row, data.get("version"))
        row.name = title(data.get("name"))
        row.data = clean
        row.version += 1
        row.sheet_version += 1
        row.save()
        from django.db.models import F

        row.tokens.filter(linked=True).update(version=F("version") + 1)
    old_hints = old.get("token") if isinstance(old.get("token"), dict) else {}
    new_hints = clean.get("token") if isinstance(clean.get("token"), dict) else {}
    if old_hints.get("size", 1) != new_hints.get("size", 1):
        from gravewright.maps.regions import rebaseline
        if token:
            scenes = {token.scene_id: token.scene}
        else:
            scenes = {entry.scene_id: entry.scene for entry in row.tokens.filter(linked=True).select_related("scene")}
        for scene in scenes.values():
            rebaseline(scene)
    result = {"sheetVersion": target.sheet_version, "version": row.version}
    document_events.after(who, 'actors', 'sheet.save', data, result, operation_id, captured)
    return result


def _touched(action, data, result):
    """What one committed command changed, or None when it may reach any sheet."""
    if action == "asset.delete":
        return None
    if action != "sheet.save":
        return {"actors": [result.get("id") or data["id"]] if action.startswith("actor.") else []}
    if not data.get("tokenId"):
        return {"actors": [data["actorId"]]}
    from gravewright.tokens.models import Token
    token = Token.objects.get(pk=data["tokenId"])
    return {"actors": [token.actor_id]} if token.linked else {"tokens": [token.pk]}


@transaction.atomic
def command(campaign, user, action, data, request_id):
    """Run one actor mutation under the campaign lock, replaying known request IDs."""
    Campaign.objects.select_for_update().get(pk=campaign)
    who = member(campaign, user)
    from gravewright.journals.services import writable
    writable(who)
    if not isinstance(data, dict):
        raise MapError("Invalid actor command.")
    request_id = identifier(request_id)
    receipt = Receipt.objects.filter(
        campaign_id=campaign, user_id=user, request_id=request_id
    ).first()
    if receipt:
        from gravewright.table.variant_replays import validate
        validate(who, 'actors', data, receipt.result)
        return receipt.result
    result = {}
    if action == "sheet.save":
        result = save_sheet(who, data, operation_id=request_id)
    else:
        manage(who)
        if action == "actor.create":
            clean = normalize_actor(
                who.campaign.system, data.get("data", {}), campaign_id=campaign,
            )
            policy = variant_policy(who.campaign)
            if policy:
                try:
                    clean = policy.prepare(clean, create=True)
                except ValueError:
                    raise MapError("Character not found or access denied.", "not_found") from None
            row = Actor.objects.create(
                campaign_id=campaign,
                name=title(data.get("name")),
                type=actor_type(
                    who.campaign.system,
                    data.get("type", data.get("actorType")),
                    campaign_id=who.campaign_id,
                ),
                folder=folder(data.get("folderId"), who),
                data=clean,
            )
            result = {"id": str(row.pk)}
        elif action in {"actor.update", "actor.delete", "actor.permissions"}:
            row = get(data.get("id"), who, True)
            if action == "actor.delete":
                from gravewright.maps.regions import remove_actor_tokens
                from gravewright.maps.blueprint_delays import automation_request
                with automation_request(request_id):
                    remove_actor_tokens(Actor.objects.filter(pk=row.pk), who)
                row.delete()
            elif action == "actor.permissions":
                from gravewright.table.ownership import validate
                levels = validate(data.get("permissions"), who, error_class=MapError)
                if 'version' in data:
                    revision(row, data['version'])
                row.permissions = levels
                row.version += 1
                row.save()
            else:
                revision(row, data.get("version"))
                if "name" in data:
                    row.name = title(data["name"])
                if "folderId" in data:
                    row.folder = folder(data["folderId"], who)
                row.version += 1
                row.save()
        elif action.startswith("folder."):
            row = (
                folder(data.get("id"), who)
                if action != "folder.create"
                else Folder(campaign_id=campaign)
            )
            if row is None:
                raise MapError("Folder not found.")
            if action == "folder.delete":

                def remove(f):
                    for child in Folder.objects.filter(parent=f).order_by("id"):
                        remove(child)
                    if data.get("recursive"):
                        from gravewright.maps.regions import remove_actor_tokens
                        remove_actor_tokens(Actor.objects.filter(folder=f), who)
                        Actor.objects.filter(folder=f).delete()
                    f.delete()

                from gravewright.maps.blueprint_delays import automation_request
                with automation_request(request_id):
                    remove(row)
            else:
                if "parentId" in data:
                    parent = folder(data["parentId"], who)
                    cursor = parent
                    depth = 0
                    while cursor:
                        if cursor.pk == row.pk or depth >= 2:
                            raise MapError("Invalid folder nesting.")
                        depth += 1
                        cursor = cursor.parent
                    if parent and Folder.objects.filter(parent=row).exists():
                        raise MapError("Move child folders first.")
                    row.parent = parent
                row.name = title(data.get("name", row.name))
                row.color = color(data.get("color", row.color))
                row.save()
        elif action == "asset.delete":
            asset = Asset.objects.filter(
                pk=identifier(data.get("id")), campaign_id=campaign, actor__isnull=True,
            ).first()
            if not asset or not asset_provider_for(kind=asset.kind):
                raise MapError("Asset not found.", "not_found")
            remove_asset_references(who.campaign.system, campaign, asset)
            asset.delete()
        else:
            raise MapError("Unknown actor command.")
    Receipt.objects.create(
        campaign_id=campaign, user_id=user, request_id=request_id, result=result
    )
    from gravewright.realtime.dispatch import changed
    changed(campaign, user, 'actors', action, request_id, result, about=_touched(action, data, result))
    return result
