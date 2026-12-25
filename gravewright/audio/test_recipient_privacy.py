"""Players receive a sound, its source and its track only while they can hear it."""

import uuid
from unittest.mock import patch

from django.test import TestCase, override_settings

from gravewright.maps.models import SceneObject
from gravewright.realtime.tests.recipients import Recipient
from gravewright.table import domain
from gravewright.table.tests import test_modules as fixtures

from .models import Playback, Playlist, Track


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class AudioPrivacyTests(TestCase):
    setUp = fixtures.TableModuleTests.setUp
    command = fixtures.TableModuleTests.command
    state = fixtures.TableModuleTests.state

    def prepare(self):
        self.scene.visibility = 'players'
        self.scene.settings = {'gridSize': 100, 'measureValue': 1}
        self.scene.save(update_fields=['visibility', 'settings'])

    def track(self, name, duration=120):
        return Track.objects.create(campaign=self.campaign, name=name, duration=duration)

    def source(self, sound, **values):
        return SceneObject.objects.create(scene=self.scene, kind='spatialSounds', data={
            'trackId': str(sound.pk), 'x': 50, 'y': 50, 'radius': 2, 'gain': .8, 'enabled': True,
            'occlusion': False, 'falloff': 'linear', 'loop': True, **values})

    def test_source_arrives_in_range_and_is_withdrawn_when_it_becomes_inaudible(self):
        self.prepare()
        sound = self.track('Secret waterfall')
        source = self.source(sound)
        self.token.grid_x = 8
        self.token.save(update_fields=['grid_x'])
        player = Recipient(self.campaign, self.player, self.scene)
        far = player.resource('audio')
        self.assertEqual((far['spatialSounds'], far['tracks']), ([], []))
        player.layers()
        self.assertNotIn(str(sound.pk), player.traffic())
        self.assertNotIn(str(source.pk), player.traffic())

        def hears(expected):
            for state in (player.resource('audio'), player.http('audio')):
                self.assertEqual([row['id'] for row in state['spatialSounds']], [str(source.pk)] if expected else [])
                self.assertEqual([row['src'] for row in state['tracks']],
                                 [f'/game/audio/{sound.pk}'] if expected else [])

        self.token.grid_x = 0
        self.token.save(update_fields=['grid_x'])
        hears(True)
        # The browser starts playback from exactly these values.
        row = player.states['audio']['spatialSounds'][0]
        self.assertEqual((row['trackId'], row['enabled'], row['loop'], row['effectiveGain']),
                         (str(sound.pk), True, True, .8))
        player.connect()
        hears(True)
        self.token.grid_x = 8
        self.token.save(update_fields=['grid_x'])
        hears(False)
        self.assertEqual(player.frames[-1]['state']['removes'],
                         {'tracks': [str(sound.pk)], 'spatialSounds': [str(source.pk)]})
        self.token.grid_x = 0
        self.token.save(update_fields=['grid_x'])
        hears(True)
        source.data['enabled'] = False
        source.save(update_fields=['data'])
        hears(False)
        player.connect()
        player.frames.clear()
        hears(False)
        self.assertNotIn(str(sound.pk), player.traffic())

    def test_stopping_or_finishing_ambience_withdraws_its_track(self):
        self.prepare()
        sound = self.track('Secret effect', duration=2)
        idle = self.track('Prepared ambience')
        base = {'status': 'playing', 'position': 0, 'startedAt': 100, 'loop': False, 'volume': .7, 'playId': 'one'}
        playback = Playback.objects.create(scene=self.scene, data={'ambient': [
            {**base, 'trackId': str(sound.pk), 'privateNote': 'ambush'},
            {**base, 'trackId': str(idle.pk), 'status': 'stopped'},
            {**base, 'trackId': str(idle.pk), 'volume': 0, 'loop': True}]})
        player = Recipient(self.campaign, self.player, self.scene)
        with patch('gravewright.audio.services.time.time', return_value=101):
            state = player.resource('audio')
        self.assertEqual(state['playback'], {'ambient': [{**base, 'trackId': str(sound.pk), 'position': 1, 'startedAt': 101}]})
        self.assertEqual([row['id'] for row in state['tracks']], [str(sound.pk)])
        self.assertNotIn(str(idle.pk), player.traffic())
        self.assertNotIn('ambush', player.traffic())
        with patch('gravewright.audio.services.time.time', return_value=103):
            state = player.resource('audio')
        self.assertEqual((state['playback'], state['tracks']), ({'ambient': []}, []))
        playback.data['ambient'][0].update(status='paused', position=1)
        playback.save(update_fields=['data'])
        # A paused sound keeps its place, so resuming it is seamless.
        self.assertEqual(player.resource('audio')['playback']['ambient'][0]['status'], 'paused')

    def test_composition_reveals_tracks_only_as_they_are_due(self):
        self.prepare()
        sounds = [self.track(name, duration=60) for name in ('Opening', 'Secret finale')]
        playlist = Playlist.objects.create(campaign=self.campaign, name='Secret act', fade=2, tracks=[
            {'soundId': str(row.pk), 'duration': 60, 'gain': .7} for row in sounds])

        def score(action, version, at, **values):
            with patch('gravewright.audio.soundtrack.time.time', return_value=at):
                domain.command(self.campaign.pk, self.gm.pk, 'audio', 'score-' + action, {
                    'sceneId': str(self.scene.pk), 'expectedVersion': version, **values}, uuid.uuid4())

        def read(at):
            with patch('gravewright.audio.services.time.time', return_value=at):
                return player.resource('audio')

        player = Recipient(self.campaign, self.player, self.scene)
        score('start', 0, 100, id=str(playlist.pk), kind='playlist', repeat=False)
        self.assertEqual([row['name'] for row in read(110)['tracks']], ['Opening'])
        self.assertNotIn('Secret finale', player.traffic())
        self.assertNotIn(str(sounds[1].pk), player.traffic())
        # The next track still arrives ahead of time so the browser can preload it.
        state = read(154)
        self.assertEqual({row['name'] for row in state['tracks']}, {'Opening', 'Secret finale'})
        self.assertEqual(len(state['score']['playbacks']), 2)
        score('stop', 1, 155)
        player.connect()
        player.frames.clear()
        state = read(156)
        self.assertEqual((state['tracks'], state['score']['state'], state['score']['playbacks']), ([], 'stopped', []))
        for secret in ('Secret', 'Opening', str(sounds[0].pk)):
            self.assertNotIn(secret, player.traffic())

    def test_gm_keeps_the_complete_transport_and_every_source(self):
        self.prepare()
        sound, far = self.track('Prepared'), self.track('Far')
        ambient = {'trackId': str(sound.pk), 'status': 'stopped', 'position': 0, 'startedAt': 0, 'volume': .5, 'loop': True}
        Playback.objects.create(scene=self.scene, data={'ambient': [ambient]})
        self.source(sound, enabled=False)
        self.source(far, x=900, y=900)
        state = self.state('audio')
        self.assertEqual({row['name'] for row in state['tracks']}, {'Prepared', 'Far'})
        self.assertEqual([row['effectiveGain'] for row in state['spatialSounds']], [0, 0])
        self.assertEqual(state['playback']['ambient'][0]['status'], 'stopped')
        self.assertTrue(state['isGM'])
        self.assertEqual(len(Recipient(self.campaign, self.gm, self.scene).layers()['spatialSounds']), 2)
