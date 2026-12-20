"""Item permissions, directory projections and mutations inside table.domain.

Document types come from the campaign's registered provider. Extension-facing
callers must use public_state/public_command, which recheck membership and
record retries."""

from copy import deepcopy
from gravewright.campaigns.catalog import get_ruleset
from gravewright.campaigns.variants import resolve as variant_policy
from gravewright.campaigns.read_scope import scope as read_scope
from gravewright.table.domain import title, color, manage, identifier, version, document, permissions, MapError
from .models import Item, Folder


def types(system_id, *, campaign_id=None):
    ruleset = get_ruleset(system_id, campaign_id=campaign_id)
    return deepcopy(ruleset.get('itemTypes', [])) if ruleset else []


def access(row, who, edit=False):
    from gravewright.table.ownership import allows
    policy = variant_policy(who.campaign)
    if policy and not policy.matches(row.data):
        return False
    return allows(row.permissions, who, edit=edit)


def get(value, who, edit=False):
    row = Item.objects.filter(pk=identifier(value),campaign_id=who.campaign_id).first()
    if row is None or not access(row,who,edit):
        raise MapError('Item not found.', 'not_found')
    return row


def project(row, who):
    return dict(id=str(row.pk),name=row.name,type=row.type,systemId=row.system_id,folderId=str(row.folder_id) if row.folder_id else None,
                data=deepcopy(row.data) if access(row,who) else {},version=row.version,canEdit=access(row,who,True),canOpen=access(row,who),
                permissions=row.permissions if who.role=='gm' else {})


@read_scope()
def state(who, scene_id=None):
    from gravewright.table.ownership import allows
    queryset=Item.objects.filter(campaign_id=who.campaign_id).order_by('name')
    policy=variant_policy(who.campaign)
    if policy:queryset=policy.filter_queryset(queryset)
    rows=[project(row,who) for row in queryset if allows(row.permissions,who,listing=True)]
    used={row['folderId'] for row in rows}
    folders=list(Folder.objects.filter(campaign_id=who.campaign_id))
    # Include ancestors of visible items, without leaking unrelated private folders.
    for _ in folders:
        for f in folders:
            if str(f.pk) in used and f.parent_id:used.add(str(f.parent_id))
    return dict(types=types(who.campaign.system,campaign_id=who.campaign_id),items=rows,folders=[dict(id=str(f.pk),name=f.name,parentId=str(f.parent_id) if f.parent_id else None,color=f.color) for f in folders if who.role=='gm' or str(f.pk) in used],isGM=who.role=='gm')


def folder(value,who):
    if not value:return None
    row=Folder.objects.filter(pk=identifier(value),campaign_id=who.campaign_id).first()
    if row is None:raise MapError('Folder not found.')
    return row


def command(who,action,p):
    def prepare(raw, previous=None, *, create=False):
        clean=document(raw)
        policy=variant_policy(who.campaign)
        if policy:
            try:clean=policy.prepare(clean,previous,create=create)
            except ValueError:raise MapError('Item not found.', 'not_found') from None
        return clean
    if action.startswith('folder-'):
        manage(who)
        if action=='folder-create':
            row=Folder.objects.create(campaign_id=who.campaign_id,name=title(p.get('name')),parent=folder(p.get('parentId'),who),color=color(p.get('color','#c9a44c')))
        else:
            row=folder(p.get('id'),who)
            if row is None:raise MapError('Folder not found.')
            if action=='folder-delete':row.delete();return {}
            if action!='folder-update':raise MapError('Unknown folder command.')
            parent=folder(p.get('parentId'),who);cursor=parent
            while cursor:
                if cursor.pk==row.pk:raise MapError('Folders cannot contain themselves.')
                cursor=cursor.parent
            row.name=title(p.get('name',row.name));row.parent=parent;row.color=color(p.get('color',row.color));row.save()
        return {'id':str(row.pk)}
    if action=='create':
        # Players may create items they own; filing and sharing stay with the GM.
        if who.role!='gm' and (p.get('folderId') or p.get('permissions')):
            raise MapError('Only the GM can file or share items.', 'forbidden')
        if p.get('type') not in {t['id'] for t in types(who.campaign.system,campaign_id=who.campaign_id)}:
            raise MapError('Enable a system that provides item types to create items.')
        grants=permissions(p.get('permissions',{}),who) if who.role=='gm' else {str(who.user_id):'owner'}
        row=Item.objects.create(campaign_id=who.campaign_id,name=title(p.get('name')),type=title(p.get('type','item'),80),system_id=who.campaign.system,
            data=prepare(p.get('data',{}),create=True),permissions=grants,folder=folder(p.get('folderId'),who))
    else:
        row=get(p.get('id'),who,True);version(row,p)
        if action=='delete':manage(who);row.delete();return {}
        if action=='duplicate':
            manage(who);row.data=prepare(row.data,create=True);row.pk=None;row.name=title(p.get('name',row.name+' copy'));row.version=1
        elif action=='permissions':manage(who);row.permissions=permissions(p.get('permissions'),who);row.version+=1
        elif action=='update':
            row.name=title(p.get('name',row.name));row.data=prepare(p.get('data',row.data),row.data);row.version+=1
            if 'folderId' in p:manage(who);row.folder=folder(p['folderId'],who)
        else:raise MapError('Unknown item command.')
        row.save()
    return {'id':str(row.pk),'item':project(row,who)}


def public_state(campaign_id, user_id, scene_id=None):
    """Authorized extension entry point; raw membership-based helpers stay internal."""
    from gravewright.table.domain import state as read
    return read(campaign_id,user_id,'items',scene_id)


def public_command(campaign_id, user_id, action, data, request_id):
    """Use the shared transaction, permission and idempotency boundary."""
    from gravewright.table.domain import command as execute
    return execute(campaign_id,user_id,'items',action,data,request_id)
