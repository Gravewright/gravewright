from django.conf import settings
"""Campaign-bound journal commands and role-filtered projections."""
from copy import deepcopy
import json
import re
import uuid
from django.db import transaction
from . import types
from gravewright.campaigns.models import Membership, Campaign
from gravewright.campaigns.variants import resolve as variant_policy
from gravewright.campaigns.read_scope import scope as read_scope
from .models import Journal, Folder, Access, Asset, Receipt, BoardEntry
from . import documents, data as shapes


class JournalError(Exception):
    def __init__(self, message, code='invalid_input'):
        self.code = code
        super().__init__(message)


def identifier(value):
    try:
        return uuid.UUID(str(value))
    except (ValueError, TypeError, AttributeError):
        raise JournalError('Invalid document identifier.') from None


def member(campaign_id, user_id):
    """Resolve current active membership, including streamer link validity.

    Projections read together for one member reuse the answer (see
    gravewright.campaigns.read_scope); everywhere else it is resolved anew.
    """
    from gravewright.campaigns.read_scope import reuse
    return reuse(('member', str(campaign_id), str(user_id)), lambda: _member(campaign_id, user_id))


def _member(campaign_id, user_id):
    found = Membership.objects.select_related('user', 'campaign').filter(campaign_id=campaign_id, user_id=user_id, user__is_active=True).first()
    if found is None:
        raise JournalError('You no longer have access to this table.', 'not_a_member')
    if found.role == 'streamer':
        from gravewright.campaigns.streamer import active
        if not active(user_id,campaign_id):raise JournalError('Stream expired.', 'not_a_member')
    return found


def writable(who):
    if who.role == 'streamer':raise JournalError('Streamers have read-only access.', 'forbidden')


def permissions(journal, who):
    policy = variant_policy(who.campaign)
    if policy and not policy.matches(journal.data):
        return False, False
    from gravewright.table.ownership import allows, journal_grants
    grants = journal_grants(journal, who)
    return allows(grants, who), allows(grants, who, edit=True)


def get(journal_id, who, edit=False):
    journal = Journal.objects.prefetch_related('access').filter(pk=identifier(journal_id), campaign_id=who.campaign_id).first()
    policy = variant_policy(who.campaign)
    if journal is not None and policy and not policy.matches(journal.data):
        raise JournalError('Document not found or access denied.', 'not_found')
    if journal is None or not (permissions(journal, who)[int(edit)] or (not edit and types.via_board(journal, who))):
        raise JournalError('Document not found or access denied.', 'not_found')
    return journal


def text(value, limit, label):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise JournalError(f'{label} must contain 1 to {limit} characters.')
    return value.strip()


def folder(value, who, write=False):
    if not value:
        return None
    found = Folder.objects.filter(pk=identifier(value), campaign_id=who.campaign_id).first()
    if not found or (write and who.role != 'gm' and found.creator_id != who.user_id):
        raise JournalError('Folder not found or access denied.')
    return found


def asset_ids(value):
    if isinstance(value, dict):
        for key, child in value.items():
            if key in {'assetId','asset_id'} and child:
                yield str(child)
            elif isinstance(child,(dict,list)):
                yield from asset_ids(child)
    elif isinstance(value,list):
        for child in value:
            yield from asset_ids(child)


def clean_data(raw, journal, who, *, _trusted_links=False):
    """Normalize document data while preserving hidden content and asset ownership."""
    if not isinstance(raw, dict) or len(json.dumps(raw)) > 512_000:
        raise JournalError('The document is too large.')
    policy = variant_policy(who.campaign)
    if policy and not policy.matches(raw):
        raise JournalError('Document not found or access denied.', 'not_found')
    if not isinstance(raw.get('sections', []), list):
        raise JournalError('Invalid document pages.')
    if who.role != 'gm':
        available = set(asset_ids(projection(journal,who)))
        linked = set(asset_ids(journal.data))
        available |= {str(pk) for pk in Asset.objects.filter(journal=journal,uploader_id=who.user_id).values_list('pk',flat=True)} - linked
        if not set(asset_ids(raw)) <= available:
            raise JournalError('A file is not available to this editor.')
    existing = None
    source = raw
    try:
        if journal.type == 'diary':
            existing = shapes.normalize_diary_data(journal.data)
            source = deepcopy(raw)
            if 'chapters' not in source:
                # Old clients send only page categories. Keep independent empty
                # chapters, exposing no hidden chapter name to their adapter.
                from gravewright.table.ownership import page_level
                source['chapters'] = deepcopy(existing['chapters'] if who.role == 'gm' else
                    visible_chapters(existing, [page for page in existing['sections']
                        if page_level(journal, page, who) in {'read', 'owner'}]))
            shapes.validate_diary_structure(source)
        clean = shapes.normalize_data_for(journal.type,source)
        if journal.type == 'diary':
            shapes.validate_diary_structure(clean)
    except (TypeError,ValueError,AttributeError):
        raise JournalError('Invalid document content.') from None
    # Validate submitted atoms before merging server-owned hidden content.
    from . import links
    clean = links.clean(clean, journal, who, trusted=_trusted_links)
    if journal.type == 'diary':
        sections=clean['sections']
        if len(raw.get('sections',[])) > 64 or len({s['id'] for s in sections}) != len(sections):
            raise JournalError('Use up to 64 pages with unique identifiers.')
        # Page files, unlike links, always use authorized local journal assets.
        for section in sections:
            aid=section['assetId']
            section['src']=f'/game/journal/asset/{aid}' if aid else ''
        if who.role != 'gm':
            from gravewright.table.ownership import page_level
            visible_ids = {chapter['id'] for chapter in visible_chapters(existing, [page for page in existing['sections']
                           if page_level(journal, page, who) in {'read', 'owner'}])}
            hidden_ids = {chapter['id'] for chapter in existing['chapters']} - visible_ids
            if any(chapter['id'] in hidden_ids or chapter['parentId'] in hidden_ids for chapter in clean['chapters']):
                raise JournalError('Chapter not found or access denied.')
            clean['gm']=existing['gm']
            clean['content']=preserve_secrets(clean['content'],existing['content'])
            old={s['id']:s for s in existing['sections']}
            for section in sections:
                if section['id'] in old and page_level(journal,old[section['id']],who) != 'owner':
                    if page_level(journal,old[section['id']],who) not in {'read','owner'}:
                        raise JournalError('Page not found or access denied.')
                    stored=deepcopy(old[section['id']])
                    section.clear();section.update(stored)
                section['audience']='public'
                section['content']=preserve_secrets(section['content'],old.get(section['id'],{}).get('content',{}))
            submitted={s['id'] for s in sections}
            clean['sections']=sorted(sections+[s for s in existing['sections'] if s['id'] not in submitted and page_level(journal,s,who) != 'owner'], key=lambda s:s['sortOrder'])
            if len(clean['sections'])>64:
                raise JournalError('This journal already has 64 pages.')
            protected = hidden_ids | {page['chapterId'] for page in existing['sections']
                                      if page_level(journal, page, who) != 'owner' and page['chapterId']}
            previous = {chapter['id']: chapter for chapter in existing['chapters']}
            submitted_chapters = {chapter['id']: chapter for chapter in clean['chapters']}
            effective_chapters = {**previous, **submitted_chapters}
            pending = list(protected)
            while pending:
                identifier = pending.pop()
                if identifier in visible_ids and identifier not in submitted_chapters and 'chapters' in raw:
                    raise JournalError('A chapter with protected pages cannot be removed.')
                chapter = effective_chapters.get(identifier)
                if chapter and chapter['parentId'] and chapter['parentId'] not in protected:
                    protected.add(chapter['parentId']); pending.append(chapter['parentId'])
            clean['chapters'].extend(deepcopy(chapter) for chapter in existing['chapters']
                                     if chapter['id'] in protected and chapter['id'] not in submitted_chapters)
        try:
            shapes.validate_diary_structure(clean)
        except ValueError:
            raise JournalError('Invalid journal chapters.') from None
        chapter_names = {chapter['id']: chapter['name'] for chapter in clean['chapters']}
        for page in clean['sections']:
            page['category'] = chapter_names.get(page['chapterId'], '')
    clean = types.clean_type(raw, clean, journal, who)
    if policy:
        clean = policy.prepare(clean, journal.data)
    # Hidden blocks/pages added back above count toward the portable document
    # limit, but must never be re-authorized as if the player submitted them.
    if sum(1 for _ in links.nodes(clean)) > links.MAX_LINKS:
        raise JournalError('Use up to 512 resource references per document.')
    requested=set(asset_ids(clean))
    allowed={str(pk) for pk in Asset.objects.filter(journal=journal).values_list('pk',flat=True)}
    if not requested <= allowed:
        raise JournalError('A file does not belong to this document.')
    return clean


def set_visibility(journal, who, visibility, *, force_default=False):
    """Keep the journal's visibility and explicit default grant in agreement."""
    if who.role != 'gm':
        raise JournalError('Only the GM can change access.')
    if not isinstance(visibility, str) or visibility not in {'private', 'shared', 'handout'}:
        raise JournalError('Invalid visibility.')
    if force_default or visibility != journal.visibility:
        from gravewright.table.models import DocumentAccess
        explicit = DocumentAccess.objects.filter(campaign_id=who.campaign_id, kind='journals', resource_id=str(journal.pk)).first()
        if explicit:
            explicit.grants['default'] = 'read' if visibility in {'shared', 'handout'} else 'none'
            explicit.save(update_fields=['grants'])
            who._ownership_cache = {}
    journal.visibility = visibility


def preserve_secrets(submitted, stored):
    # A player cannot create GM blocks or erase nested GM blocks they never saw.
    public=documents.filter_doc_for_role(submitted,is_gm=False)
    secrets=[]
    def walk(nodes):
        for node in nodes:
            if node.get('attrs',{}).get('visibility')=='gm':
                secrets.append(deepcopy(node))
            elif isinstance(node.get('content'),list):
                walk(node['content'])
    walk(documents.validate_document(stored)['doc']['content'])
    public['doc']['content'].extend(secrets)
    return public


def visible_chapters(clean, pages, *, page_only=False):
    """Show readable page paths and independent empty branches, without secrets."""
    chapters = {chapter['id']: chapter for chapter in clean['chapters']}
    occupied, visible = set(), {page['chapterId'] for page in pages if page['chapterId']}
    def ancestors(values):
        pending, seen = list(values), set(values)
        while pending:
            chapter = chapters.get(pending.pop())
            if chapter and chapter['parentId'] and chapter['parentId'] not in seen:
                seen.add(chapter['parentId']); pending.append(chapter['parentId'])
        return seen
    if not page_only:
        occupied = ancestors({page['chapterId'] for page in clean['sections'] if page['chapterId']})
        visible |= set(chapters) - occupied
    wanted = ancestors(visible)
    return [deepcopy(chapter) for chapter in clean['chapters'] if chapter['id'] in wanted]


def projection(journal, who, *, _resolve_links=True, _resolver=None):
    """Build recipient-visible content and omit GM-only fields, pages and blocks."""
    policy = variant_policy(who.campaign)
    if policy and not policy.matches(journal.data):
        raise JournalError('Document not found or access denied.', 'not_found')
    gm=who.role=='gm'
    clean=shapes.normalize_data_for(journal.type,journal.data)
    view={'id':str(journal.pk),'type':journal.type,'title':journal.title,
          'folder_id':str(journal.folder_id) if journal.folder_id else None,
          'visibility':journal.visibility,'version':journal.version,'can_edit':permissions(journal,who)[1]}
    if gm:
        from gravewright.table.ownership import journal_grants
        view['permissions']=journal_grants(journal,who)
    if journal.type=='diary':
        view['content_doc']=documents.filter_doc_for_role(clean['content'],is_gm=gm)
        view['cover_image']=clean['cover']
        from gravewright.table.ownership import page_level
        view['sections']=[{**s,'can_edit':page_level(journal,s,who)=='owner','content':documents.filter_doc_for_role(s['content'],is_gm=gm)} for s in clean['sections'] if page_level(journal,s,who) in {'read','owner'}]
        view['editable_sections']=deepcopy(view['sections'])
        if gm: view['diary']={'gm':clean['gm']}
        if (str(journal.pk) == getattr(who, '_presentation_journal_id', None)
                and getattr(who, '_presentation_page_id', None)):
            # Ticket access to one page must not enrich links or assets from
            # other pages before the presentation's outer projection filters.
            page_id = who._presentation_page_id
            view['sections'] = [page for page in view['sections'] if page['id'] == page_id]
            view['editable_sections'] = deepcopy(view['sections'])
            view['content_doc'], view['cover_image'] = {}, {}
        view['chapters'] = deepcopy(clean['chapters']) if gm else visible_chapters(clean, view['sections'],
            page_only=bool(getattr(who, '_presentation_page_id', None)))
    view.update(types.project(journal, who, clean))
    view['listed'] = permissions(journal, who)[0]
    view['can_open'] = view['listed'] or types.via_board(journal, who)
    if _resolve_links:
        from .links import project
        view = project(view, journal, who, _resolver)
    return view


def directory_rows(campaign_id):
    """Resolve board relationships once, reusing the already-authorized projection rows."""
    rows=list(Journal.objects.filter(campaign_id=campaign_id).prefetch_related('access'))
    by_id={row.pk:row for row in rows}
    for row in rows:
        row._directory_board_links=[]
        row._directory_quest_links=[]
    if any(row.type=='quest_board' for row in rows):
        for link in BoardEntry.objects.filter(board__campaign_id=campaign_id,quest__campaign_id=campaign_id).order_by('-pinned','sort_order','id'):
            board,quest=by_id.get(link.board_id),by_id.get(link.quest_id)
            if board and quest and board.type=='quest_board' and quest.type=='quest':
                link.board,link.quest=board,quest
                board._directory_board_links.append(link)
                quest._directory_quest_links.append(link)
    return rows


def state(campaign_id,user_id):
    who=member(campaign_id,user_id)
    return _state(who)


def metadata_state(who):
    """Native authorized directory for resource indexing, without nested links."""
    return _state(who, resolve_links=False)


@read_scope()
def _state(who, *, resolve_links=True):
    campaign_id, user_id = who.campaign_id, who.user_id
    resolver = None
    def get_resolver():
        nonlocal resolver
        from gravewright.table.resource_links import Resolver
        if resolver is None:
            resolver = Resolver(who)
        return resolver
    from gravewright.table.ownership import allows, journal_grants
    journals=[]
    policy=variant_policy(who.campaign)
    rows=[row for row in directory_rows(campaign_id) if not policy or policy.matches(row.data)]
    from gravewright.actors.models import Actor
    from gravewright.actors.services import access as actor_access
    assigned={value for row in rows if row.type == 'quest' for value in shapes.normalize_quest_data(row.data)['assignees']}
    who._quest_actor_cache={str(actor.pk):{'id':str(actor.pk),'name':actor.name} for actor in Actor.objects.filter(
        campaign_id=campaign_id,pk__in=assigned).only('id','name','permissions','data') if actor_access(actor,who)}
    for j in rows:
        if permissions(j,who)[0] or types.via_board(j,who):
            journals.append(projection(j,who,_resolve_links=resolve_links,_resolver=get_resolver))
        elif allows(journal_grants(j,who),who,listing=True):
            journals.append({'id':str(j.pk),'title':j.title,'type':j.type,'folder_id':str(j.folder_id) if j.folder_id else None,'visibility':j.visibility,'version':j.version,'can_edit':False,'can_open':False,'listed':True})
    folders=list(Folder.objects.filter(campaign_id=campaign_id))
    if who.role!='gm':
        visible={j['folder_id'] for j in journals}|{str(f.pk) for f in folders if f.creator_id==user_id}
        while True:
            parents={str(f.parent_id) for f in folders if str(f.pk) in visible and f.parent_id}
            if parents<=visible:break
            visible|=parents
        folders=[f for f in folders if str(f.pk) in visible]
    result={'is_gm':who.role=='gm','journals':journals,'handouts_enabled':True,'targeted_handouts_enabled':settings.TARGETED_HANDOUTS_ENABLED,
            'folders':[{'id':str(f.pk),'name':f.name,'color':f.color,'parent_id':str(f.parent_id) if f.parent_id else None} for f in folders],
            'members':[{'id':str(m.user_id),'name':m.user.name,'role':m.role} for m in Membership.objects.filter(campaign_id=campaign_id).select_related('user')] if who.role=='gm' else []}
    return result


def command(campaign_id,user_id,action,payload,request_id):
    """Authorize and serialize a journal command, then publish only after commit."""
    rid=identifier(request_id)
    if not isinstance(action,str): raise JournalError('Invalid command.')
    if not isinstance(payload,dict): raise JournalError('Invalid command.')
    with transaction.atomic():
        # One campaign lock serializes tree moves, grants and document saves.
        Campaign.objects.select_for_update().get(pk=campaign_id)
        who=member(campaign_id,user_id)
        writable(who)
        receipt=Receipt.objects.filter(campaign_id=campaign_id,user_id=user_id,request_id=rid).first()
        if receipt:
            from gravewright.table.variant_replays import validate
            validate(who, 'journals', payload, receipt.result)
            if receipt.result.get('message_id') and who.role != 'gm':
                raise JournalError('Only the GM can retrieve a table roll.')
            return receipt.result
        from gravewright.modules import document_events
        with document_events.operation(rid):
            captured = document_events.before(who, 'journals', action, payload)
            result=apply(who,action,payload)
            document_events.after(who, 'journals', action, payload, result, rid, captured)
        Receipt.objects.create(campaign_id=campaign_id,user_id=user_id,request_id=rid,result=result)
        from gravewright.realtime.dispatch import changed
        changed(campaign_id,user_id,'journals',action,rid,result)
    return result


def apply(who,action,p):
    gm=who.role=='gm'
    if action == 'present':
        from .presentations import present
        return present(who, p)
    if action=='create':
        kind = p.get('journal_type', 'diary')
        if not isinstance(kind, str) or kind not in shapes.JOURNAL_TYPES: raise JournalError('Invalid document type.')
        initial=shapes.empty_data_for(kind)
        policy=variant_policy(who.campaign)
        if policy:initial=policy.prepare(initial,create=True)
        j=Journal.objects.create(campaign_id=who.campaign_id,creator_id=who.user_id,
            title=text(p.get('title'),120,'Title'),folder=folder(p.get('folder_id'),who,True),type=kind,data=initial)
        if kind == 'quest':
            j.data['status'] = 'available'; j.save(update_fields=['data'])
        Access.objects.create(journal=j,user_id=who.user_id,level='owner')
        return {'journal_id':str(j.pk),'version':j.version}
    if action.startswith('folder-'):
        if action=='folder-create':
            f=Folder.objects.create(campaign_id=who.campaign_id,creator_id=who.user_id,parent=folder(p.get('parent_id'),who,True),name=text(p.get('name'),80,'Folder name'),color=color(p.get('color','#c09a5a')))
        else:
            f=folder(p.get('folder_id'),who,True)
            if f is None:raise JournalError('Folder not found.')
            if action=='folder-update':f.name=text(p.get('name'),80,'Folder name');f.color=color(p.get('color'))
            elif action=='folder-move':
                target=folder(p.get('target_parent_id'),who,True)
                ancestor=target
                while ancestor:
                    if ancestor.pk==f.pk:raise JournalError('A folder cannot contain itself.')
                    ancestor=ancestor.parent
                f.parent=target
            elif action=='folder-delete':
                Folder.objects.filter(parent=f).update(parent=f.parent)
                Journal.objects.filter(folder=f).update(folder=f.parent)
                f.delete();return {}
            else:raise JournalError('Unknown folder command.')
            f.save()
        return {'folder_id':str(f.pk)}
    if action in {'restore-deleted','trash-purge'}:
        if not gm:raise JournalError('Only the GM can manage deleted documents.')
        from . import history
        if action=='trash-purge':
            from .models import Revision
            row=Revision.objects.filter(campaign_id=who.campaign_id,reason='delete',pk=identifier(p.get('revision_id'))).first()
            if row is None:raise JournalError('That document is no longer in the trash.','not_found')
            history.purge(row);return {}
        j=history.restore_deleted(p.get('revision_id'),who)
        return {'journal_id':str(j.pk),'version':j.version,'restored':True}
    j=get(p.get('journal_id'),who,edit=True)
    result = {}
    if action not in {'delete','move','access'}:
        # The transaction discards this snapshot if the command is rejected.
        from . import history
        history.snapshot(j,who)
    if action=='restore-revision':
        if not gm:raise JournalError('Only the GM can restore earlier versions.')
        if type(p.get('version')) is not int or p['version']!=j.version:
            raise JournalError('This journal changed in another window. Review the current version before restoring.', 'conflict')
        history.restore_revision(j,p.get('revision_id'),who)
    elif action=='update':
        if type(p.get('version')) is not int or p['version']!=j.version:
            raise JournalError('This journal changed in another window. Review your draft, then try saving to replace that version.', 'conflict')
        j.title=text(p.get('title'),120,'Title')
        if gm:
            set_visibility(j,who,p.get('visibility',j.visibility))
        j.data=clean_data(p.get('data'),j,who)
        if j.type == 'diary':
            from gravewright.maps.models import SceneObject
            removed, _ = SceneObject.objects.filter(scene__campaign_id=who.campaign_id,
                kind='journalPins', data__journalId=str(j.pk)).exclude(data__pageId='').exclude(
                data__pageId__in=[page['id'] for page in j.data['sections']]).delete()
            if removed:
                result['map_locations_changed'] = True
    elif action=='move':
        if not gm:raise JournalError('Only the GM can move documents.')
        j.folder=folder(p.get('target_folder_id'),who,True)
    elif action=='access':
        if not gm:raise JournalError('Only the GM can change access.')
        target=member(who.campaign_id,identifier(p.get('target_user_id')))
        level=p.get('access_level')
        if level not in {'none','limited','read','owner'}:raise JournalError('Invalid access level.')
        Access.objects.update_or_create(journal=j,user_id=target.user_id,defaults={'level':level})
        from gravewright.table.models import DocumentAccess
        explicit=DocumentAccess.objects.filter(campaign_id=who.campaign_id,kind='journals',resource_id=str(j.pk)).first()
        if explicit:
            explicit.grants[str(target.user_id)]=level;explicit.save(update_fields=['grants'])
            who._ownership_cache={}
    elif action=='delete':
        if not gm:raise JournalError('Only the GM can delete documents.')
        from gravewright.maps.models import SceneObject
        removed, _ = SceneObject.objects.filter(scene__campaign_id=who.campaign_id,
            kind='journalPins', data__journalId=str(j.pk)).delete()
        from . import history
        history.trash(j,who);return {'map_locations_changed': True} if removed else {}
    else:
        result = types.apply(j, who, action, p)
    j.version+=1;j.save()
    return {'journal_id':str(j.pk),'version':j.version, **result}


def color(value):
    if not isinstance(value,str) or not re.fullmatch(r'#[0-9a-fA-F]{6}',value):
        raise JournalError('Invalid folder color.')
    return value
