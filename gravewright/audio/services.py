"""Campaign audio library, scene transport state and listener-specific spatial gain.

Playback is projected against server time. Commands execute through table.domain;
file delivery and upload validation live in table.media and audio.metadata."""

import math
import time
import uuid
from copy import deepcopy
from gravewright.table.domain import manage,identifier,version,title,number,boolean,choice,MapError
from gravewright.maps.services import scene
from gravewright.maps.models import SceneObject
from gravewright.tokens.models import Token
from gravewright.tokens.services import control, geometry, presentation as token_data
from gravewright.maps.levels import elements as level_elements, bind as bind_level
from .models import Track,Playlist,Playback
from .geometry import sound_attenuation
from .transport import project as project_playback


def track(value,who):
    row=Track.objects.filter(pk=identifier(value),campaign_id=who.campaign_id).first()
    if not row:raise MapError('Sound not found.')
    return row


def projection(row):
    return dict(id=str(row.pk),name=row.name,kind=row.kind,src=f'/game/audio/{row.pk}',duration=row.duration,volume=row.volume,loop=row.loop,version=row.version)


def play_effects(target, effects):
    """Apply validated object effects to the existing per-scene transport.

    The owning domain must authorize the trigger and hold the campaign write
    transaction. A sound has one transport voice; retriggering restarts it.
    """
    if not isinstance(effects, list) or not 1 <= len(effects) <= 1024:
        raise MapError('Invalid object sound effects.')
    clean = []
    for effect in effects:
        if not isinstance(effect, dict):
            raise MapError('Invalid object sound effect.')
        clean.append({'trackId': str(identifier(effect.get('trackId'))),
                      'volume': number(effect.get('volume'), 0, 1)})
    tracks = {str(row.pk): row for row in Track.objects.filter(
        campaign_id=target.campaign_id, pk__in={row['trackId'] for row in clean})}
    if set(tracks) != {row['trackId'] for row in clean}:
        raise MapError('An object sound is missing from this campaign.')
    playback, _ = Playback.objects.get_or_create(scene=target)
    data = deepcopy(playback.data)
    ambient = data.setdefault('ambient', [])
    for effect in clean:
        ambient[:] = [row for row in ambient if row.get('trackId') != effect['trackId']]
        ambient.append({**effect, 'status': 'playing', 'position': 0,
                        'startedAt': time.time(), 'playId': uuid.uuid4().hex, 'loop': False})
    if len(ambient) > 256:
        raise MapError('The scene has too many simultaneous sounds.')
    playback.data = data
    playback.version += 1
    playback.save(update_fields=['data', 'version'])
    return playback.version


def control_effects(target, controls):
    """Stop a scene sound or change its volume for validated object actions.

    Only sounds already in the scene transport change; a control for a sound
    that is not playing does nothing. Returns whether the transport changed.
    """
    if not isinstance(controls, list) or not 1 <= len(controls) <= 1024:
        raise MapError('Invalid object sound controls.')
    playback = Playback.objects.filter(scene=target).first()
    if playback is None:
        return False
    data = deepcopy(playback.data)
    changed = False
    for control in controls:
        if not isinstance(control, dict) or control.get('action') not in ('stop', 'volume'):
            raise MapError('Invalid object sound control.')
        track_id = str(identifier(control.get('trackId')))
        for entry in data.get('ambient', []):
            if entry.get('trackId') != track_id:
                continue
            if control['action'] == 'stop' and entry.get('status') != 'stopped':
                entry.update(status='stopped', position=0)
                changed = True
            elif control['action'] == 'volume':
                volume = number(control.get('volume'), 0, 1)
                if entry.get('volume') != volume:
                    entry['volume'] = volume
                    changed = True
    if changed:
        playback.data = data
        playback.version += 1
        playback.save(update_fields=['data', 'version'])
    return changed


# What a listener needs to play a sound. Anything else on the record stays with the GM.
# The calculated gain says how loud a source is; where it stands and how far it reaches do not leave the server.
PLAYER_SOURCE_FIELDS = ('trackId', 'loop', 'enabled')
# Sounds are often named after what they announce, so listeners get one label for all.
PLAYER_SOUND_NAME = 'Sound'
PLAYER_AMBIENT_FIELDS = ('trackId', 'status', 'position', 'startedAt', 'volume', 'loop', 'playId')


def spatial_state(target, who, preview_token_id=None):
    """Project gains without tracing rays that cannot improve the listener's gain.

    Players receive only the sources they can hear at this moment.
    """
    bind_level(target, who)
    cell, ox, oy, _, _ = geometry(target)
    candidates = Token.objects.filter(scene=target, level_id=getattr(target, '_level_id', None)).select_related('actor')
    if who.role == 'gm':
        candidates = candidates.filter(pk=identifier(preview_token_id)) if preview_token_id else candidates.none()
    objects = list(level_elements(target).filter(kind='spatialSounds'))
    listeners = []
    if any(obj.data['enabled'] and obj.data['gain'] > 0 for obj in objects):
        for token in candidates:
            if control(token, who):
                half_size = token_data(token)['token']['size'] / 2
                listeners.append((ox + (token.grid_x + half_size) * cell,
                                  oy + (token.grid_y + half_size) * cell, token.elevation))
    walls = None
    sources = []
    for obj in objects:
        data = deepcopy(obj.data)
        gain = 0
        if data['enabled'] and data['gain'] > 0:
            radius = data['radius'] * cell / max(.0001, target.settings.get('measureValue', 1))
            for x, y, z in listeners:
                distance = math.hypot(x - data['x'], y - data['y'])
                normalized = max(0, min(1, 1 - distance / max(radius, .01)))
                mode = data.get('falloff', 'smooth')
                falloff = ((1 if distance <= radius else 0) if mode == 'constant' else
                           normalized if mode == 'linear' else normalized * normalized * (3 - 2 * normalized))
                # Walls can only reduce this upper bound. It also excludes rays
                # outside the source's range while preserving constant falloff's edge.
                if falloff * data['gain'] <= gain:
                    continue
                acoustic = 1
                if data.get('occlusion'):
                    if walls is None:
                        walls = list(level_elements(target).filter(kind='walls').values_list('data', flat=True))
                    acoustic = sound_attenuation(walls=walls, origin=(data['x'], data['y'], 0), target=(x, y, z))
                gain = max(gain, falloff * acoustic * data['gain'])
        if who.role != 'gm':
            if gain <= 0:
                continue
            data = {key: data[key] for key in PLAYER_SOURCE_FIELDS if key in data}
        sources.append({**data, 'id': str(obj.pk), 'version': obj.version, 'effectiveGain': gain})
    return sources


def player_state(who, scene_id, playback, revision, sources, score, now):
    """Build a listener's state from what is audible, never from the GM's transport.

    Stopped sounds, later tracks of a composition and their catalog entries are
    absent. Each one arrives with its own playback, as it does for a new client.
    """
    ambient = [row for row in playback.get('ambient', []) if row.get('status') != 'stopped' and row.get('volume', 1) > 0]
    if score['state'] == 'stopped':
        score = {key: score[key] for key in ('state', 'version', 'playbacks', 'serverTime')}
    else:
        score = {**score, 'name': PLAYER_SOUND_NAME}
    score['playbacks'] = [{**row, 'name': PLAYER_SOUND_NAME} for row in score['playbacks']]
    ids = {row['asset']['id'] for row in score['playbacks']} | {row['trackId'] for row in [*ambient, *sources]}
    tracks = {str(row.pk): row for row in Track.objects.filter(campaign_id=who.campaign_id, pk__in=ids)}
    ambient = [project_playback({key: row[key] for key in PLAYER_AMBIENT_FIELDS if key in row},
                                tracks[row['trackId']].duration if row['trackId'] in tracks else 0, now)
               for row in ambient]
    # A sound that reached its natural end is stopped, whatever its stored status says.
    ambient = [row for row in ambient if row['status'] != 'stopped']
    heard = {row['asset']['id'] for row in score['playbacks']} | {row['trackId'] for row in [*ambient, *sources]}
    return dict(tracks=[{**projection(row), 'name': PLAYER_SOUND_NAME} for key, row in tracks.items() if key in heard], playlists=[],
                playback={'ambient': ambient}, score=score, spatialSounds=sources, version=revision,
                serverTime=now, isGM=False, sceneId=scene_id)


def state(who,scene_id=None,preview_token_id=None):
    now=time.time();playback={};revision=0;sources=[]
    if scene_id:
        target=scene(scene_id,who);session=Playback.objects.filter(scene=target).first()
        if session:playback=deepcopy(session.data);revision=session.version
        sources=spatial_state(target,who,preview_token_id)
    from .soundtrack import snapshot
    score=snapshot(playback.get('score'),now)
    if who.role!='gm':
        return {**player_state(who,scene_id,playback,revision,sources,score,now),
                'soundscape':soundscape_state(target) if scene_id else None}
    tracks=list(Track.objects.filter(campaign_id=who.campaign_id))
    durations={str(t.pk):t.duration for t in tracks}
    playback['ambient']=[project_playback(p,durations.get(p['trackId'],0),now) for p in playback.get('ambient',[])]
    return dict(tracks=[projection(t) for t in tracks],playlists=[dict(id=str(p.pk),name=p.name,tracks=p.tracks,mode=p.mode,kind=p.kind,fade=p.fade,version=p.version) for p in Playlist.objects.filter(campaign_id=who.campaign_id)],
                soundscape=soundscape_state(target) if scene_id else None,playback=playback,score=score,spatialSounds=sources,version=revision,serverTime=now,isGM=True,sceneId=scene_id)


# A short effect may finish while its file is still being requested.
DELIVERY_GRACE = 10


def deliverable(row, who):
    """Whether this member may download a track now: the GM always, others while it plays.

    Listeners are entitled to the tracks of their own audio state, which already
    includes the next track of a composition and the outgoing side of a fade.
    """
    if who.role == 'gm':
        return True
    from gravewright.modules.presentations import delivers_track
    if delivers_track(row, who):
        return True
    from gravewright.maps.audience import destination
    target = destination(who)
    if target is None:
        return False
    if any(track['id'] == str(row.pk) for track in state(who, str(target.pk))['tracks']):
        return True
    session = Playback.objects.filter(scene=target).first()
    earlier = time.time() - DELIVERY_GRACE
    return any(entry.get('trackId') == str(row.pk) and entry.get('status') == 'playing' and entry.get('volume', 1) > 0
               and project_playback(entry, row.duration, earlier)['status'] == 'playing'
               for entry in (session.data.get('ambient', []) if session else []))


def command(who,action,p):
    manage(who)
    if action in ('track-update','track-delete'):
        row=track(p.get('id'),who);version(row,p)
        if action=='track-delete':
            from django.db import transaction
            from gravewright.maps.builder_services import detach_project_sound
            from gravewright.maps.blueprint_runtime import detach_scene_sound
            detach_project_sound(who.campaign_id, row.pk)
            detach_scene_sound(who.campaign_id, row.pk)
            storage,path=row.file.storage,row.file.name
            SceneObject.objects.filter(scene__campaign_id=who.campaign_id,kind='spatialSounds',data__trackId=str(row.pk)).delete()
            for session in Playback.objects.filter(scene__campaign_id=who.campaign_id):
                data=deepcopy(session.data)
                data['ambient']=[p for p in data.get('ambient',[]) if p['trackId']!=str(row.pk)]
                if any(t['asset']==str(row.pk) for t in data.get('score',{}).get('tracks',[])):data.pop('score',None)
                elif data.get('score',{}).get('previous'):
                    previous=data['score']['previous']
                    previous['rows']=[r for r in previous['rows'] if r['asset']['id']!=str(row.pk)]
                session.data=data;session.version+=1;session.save()
            for playlist in Playlist.objects.filter(campaign_id=who.campaign_id):
                tracks=[t for t in playlist.tracks if t['soundId']!=str(row.pk)]
                if tracks!=playlist.tracks:playlist.tracks=tracks;playlist.version+=1;playlist.save()
            row.delete();transaction.on_commit(lambda:storage.delete(path));return {}
        row.name=title(p.get('name',row.name));row.volume=number(p.get('volume',row.volume),0,1);row.loop=boolean(p.get('loop',row.loop));row.kind=choice(p.get('kind',row.kind),{'music','ambience','effect'});row.loop=False if row.kind=='effect' else row.loop;row.version+=1;row.save();return {}
    if action.startswith('playlist-'):
        if action=='playlist-create':row=Playlist(campaign_id=who.campaign_id)
        else:
            row=Playlist.objects.filter(pk=identifier(p.get('id')),campaign_id=who.campaign_id).first()
            if not row:raise MapError('Playlist not found.')
            version(row,p)
        if action=='playlist-delete':
            from django.db.models import F
            from gravewright.maps.models import Scene
            Scene.objects.filter(soundscape=row).update(sound_version=F('sound_version')+1)
            row.delete();return {}
        if action not in ('playlist-create','playlist-update'):raise MapError('Unknown playlist command.')
        values=p.get('tracks',[])
        if not isinstance(values,list) or len(values)>200:raise MapError('Invalid playlist.')
        row.tracks=[{'soundId':str(track(v.get('soundId'),who).pk),'duration':number(v.get('duration'),1,86400),'gain':number(v.get('gain',1),0,1)} for v in values if isinstance(v,dict)]
        if not row.tracks or len(row.tracks)!=len(values):raise MapError('Invalid playlist tracks.')
        row.kind=choice(p.get('kind','playlist'),{'playlist','preset'});row.fade=number(p.get('fade',2),0,30)
        row.name=title(p.get('name'));row.mode=choice(p.get('mode','sequential'),{'sequential','shuffle','repeat'});row.version+=1;row.save();return {'id':str(row.pk)}
    target=scene(p.get('sceneId'),who)
    if action.startswith('spatial-'):
        if action=='spatial-create':row=SceneObject(scene=target,kind='spatialSounds')
        else:
            row=SceneObject.objects.filter(pk=identifier(p.get('id')),scene=target,kind='spatialSounds').first()
            if not row:raise MapError('Sound source not found.')
            version(row,p)
        if action=='spatial-delete':row.delete();return {}
        if action not in ('spatial-create','spatial-update'):raise MapError('Unknown spatial command.')
        data={**row.data,**p};sound=track(data.get('trackId'),who)
        row.data=dict(falloff=choice(data.get('falloff','smooth'),{'smooth','linear','constant'}),trackId=str(sound.pk),x=number(data.get('x',0)),y=number(data.get('y',0)),radius=number(data.get('radius',25),.01,1e6),gain=number(data.get('gain',.7),0,1),loop=boolean(data.get('loop',True)),enabled=boolean(data.get('enabled',True)),occlusion=boolean(data.get('occlusion',True)))
        row.version+=1;row.save();return {'id':str(row.pk)}
    row,created=Playback.objects.get_or_create(scene=target)
    if action.startswith('score-'):
        from .soundtrack import command as score_command
        return score_command(who,row,action[6:],p)
    if not created:version(row,p)
    data=deepcopy(row.data);data.setdefault('ambient',[])
    if action in ('play','pause','stop','seek','volume'):
        sound=track(p.get('trackId'),who);entry=next((v for v in data['ambient'] if v['trackId']==str(sound.pk)),None)
        if not entry:entry=dict(trackId=str(sound.pk),status='stopped',position=0,startedAt=time.time(),volume=sound.volume,loop=sound.loop);data['ambient'].append(entry)
        if sound.duration<=0 and sound.file:
            from .metadata import inspect
            with sound.file.open('rb') as stream:
                _,_,sound.duration=inspect(stream)
            sound.save(update_fields=['duration'])
        now=time.time()
        entry.update(project_playback(entry,sound.duration,now))
        if action=='play':
            if entry['status']=='stopped':
                entry['position']=0;entry['playId']=uuid.uuid4().hex
            entry['status']='playing'
        elif action=='pause':
            if entry['status']=='playing':entry['status']='paused'
        elif action=='stop':entry['status']='stopped';entry['position']=0
        elif action=='seek':entry['position']=number(p.get('position'),0,sound.duration if sound.duration>0 else 36000)
        entry['volume']=number(p.get('volume',entry['volume']),0,1)
        entry['loop']=boolean(p.get('loop',entry['loop'])) if sound.kind!='effect' else False
    else:raise MapError('Unknown audio command.')
    row.data=data;row.version+=1;row.save();return {'version':row.version}


def soundscape_state(target):
    return dict(id=str(target.pk), soundscape_id=str(target.soundscape_id) if target.soundscape_id else None,
                version=target.sound_version)


def set_soundscape(target, who, payload):
    manage(who)
    expected = payload.get('expected_version', payload.get('version'))
    if type(expected) is not int or expected != target.sound_version:
        raise MapError('The scene soundscape changed. Refresh before editing.', 'conflict')
    value = payload.get('soundscape_id')
    preset = None
    if value is not None:
        preset = Playlist.objects.filter(pk=identifier(value), campaign_id=who.campaign_id, kind='preset').first()
        if preset is None:
            raise MapError('Soundscape not found.', 'not_found')
    target.soundscape = preset
    target.sound_version += 1
    target.save(update_fields=['soundscape', 'sound_version'])
    return soundscape_state(target)


def public_state(campaign_id, user_id, scene_id=None):
    """Authorized extension entry point; raw membership-based helpers stay internal."""
    from gravewright.table.domain import state as read
    return read(campaign_id,user_id,'audio',scene_id)


def public_command(campaign_id, user_id, action, data, request_id):
    """Use the shared transaction, permission and idempotency boundary."""
    from gravewright.table.domain import command as execute
    return execute(campaign_id,user_id,'audio',action,data,request_id)
