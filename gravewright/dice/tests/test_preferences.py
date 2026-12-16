import uuid
from unittest.mock import patch
from django.test import TestCase, override_settings
from gravewright.accounts.models import User
from gravewright.campaigns.models import Campaign, Membership
from gravewright.dice.preferences import FACES, state, update
from gravewright.dice.models import TrayPreference, TrayPreferenceReceipt
from gravewright.maps.services import MapError


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'], ALLOWED_HOSTS=['testserver'])
class TrayPreferenceTests(TestCase):
    def setUp(self):
        self.gm = User.objects.create_user('dice-gm@example.test', 'password', name='GM')
        self.player = User.objects.create_user('dice-player@example.test', 'password', name='Player')
        self.streamer = User.objects.create_user('dice-streamer@example.test', 'password', name='Streamer')
        self.other = User.objects.create_user('dice-other@example.test', 'password', name='Other')
        self.campaign = Campaign.objects.create(owner=self.gm, name='Dice preferences')
        for user, role in ((self.gm, 'gm'), (self.player, 'player'), (self.streamer, 'streamer')):
            Membership.objects.create(campaign=self.campaign, user=user, role=role)
        self.url = f'/api/containers/{self.campaign.pk}/dice-preferences'

    def payload(self, **values):
        return {'faces': ['6', '20'], 'version': 0, 'requestId': str(uuid.uuid4()), **values}

    def test_shared_defaults_persistence_retry_conflict_and_commit_notification(self):
        self.assertEqual(state(self.campaign.pk, self.player.pk), {'faces': list(FACES), 'version': 0})
        command = self.payload()
        with patch('gravewright.realtime.dispatch.send') as send:
            with self.captureOnCommitCallbacks(execute=True):
                result = update(self.campaign.pk, self.gm.pk, command)
                send.assert_not_called()
            send.assert_called_once_with(self.campaign.pk, {'type': 'room.dice_preferences'})
        self.assertEqual(result, {'faces': ['6', '20'], 'version': 1})
        self.assertEqual(state(self.campaign.pk, self.player.pk), result)
        self.assertEqual(update(self.campaign.pk, self.gm.pk, command), result)
        with self.assertRaises(MapError) as caught:
            update(self.campaign.pk, self.gm.pk, self.payload(faces=['4']))
        self.assertEqual(caught.exception.code, 'conflict')
        self.assertEqual(TrayPreferenceReceipt.objects.count(), 1)
        other = Campaign.objects.create(owner=self.gm, name='Independent table')
        Membership.objects.create(campaign=other, user=self.gm, role='gm')
        self.assertEqual(state(other.pk, self.gm.pk)['faces'], list(FACES))

    def test_http_permissions_and_revoked_retry(self):
        self.assertEqual(self.client.get(self.url).status_code, 403)
        for user in (self.player, self.streamer, self.other):
            self.client.force_login(user)
            self.assertEqual(self.client.post(self.url, self.payload(), content_type='application/json').status_code, 403)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.client.force_login(self.gm)
        command = self.payload()
        self.assertEqual(self.client.post(self.url, command, content_type='application/json').status_code, 200)
        Membership.objects.filter(campaign=self.campaign, user=self.gm).update(role='player')
        self.assertEqual(self.client.post(self.url, command, content_type='application/json').status_code, 403)

    def test_invalid_payloads_do_not_write(self):
        self.client.force_login(self.gm)
        for payload in [[], None, {}, self.payload(version=True), self.payload(requestId='invalid'),
                        *(self.payload(faces=faces) for faces in ([], ['20','20'], ['9999'], [True], [6], '20', {}, ['20']*19))]:
            with self.subTest(payload=payload):
                response = self.client.post(self.url, payload, content_type='application/json')
                self.assertEqual(response.status_code, 400)
        self.assertFalse(TrayPreference.objects.exists())
        self.assertFalse(TrayPreferenceReceipt.objects.exists())

    def test_campaign_archives_preserve_palette_without_overwriting_on_merge(self):
        from gravewright.administration.archives import export_campaign, import_campaign, read_archive
        from gravewright.administration.test_clock_archives import ClockArchiveTests
        from gravewright.accounts.services import AuthError
        update(self.campaign.pk, self.gm.pk, self.payload())
        raw = export_campaign(self.campaign, include_files=False)
        payload, _ = read_archive(raw)
        self.assertEqual(payload['diceTrayFaces'], ['6', '20'])
        cloned = import_campaign(raw, self.gm, title='Cloned dice settings')
        self.assertEqual(state(cloned.pk, self.gm.pk)['faces'], ['6', '20'])
        update(self.campaign.pk, self.gm.pk, self.payload(faces=['4'], version=1))
        import_campaign(raw, self.gm, target=self.campaign, merge=True)
        self.assertEqual(state(self.campaign.pk, self.gm.pk)['faces'], ['4'])
        import_campaign(raw, self.gm, target=self.campaign)
        self.assertEqual(state(self.campaign.pk, self.gm.pk), {'faces': ['6', '20'], 'version': 3})
        legacy = ClockArchiveTests.rewrite_archive(raw, lambda data: data.pop('diceTrayFaces'))
        import_campaign(legacy, self.gm, target=self.campaign)
        self.assertEqual(state(self.campaign.pk, self.gm.pk)['faces'], ['6', '20'])
        excluded, _ = read_archive(export_campaign(self.campaign, {'settings': False}, include_files=False))
        self.assertNotIn('diceTrayFaces', excluded)
        malformed = ClockArchiveTests.rewrite_archive(raw, lambda data: data.update(diceTrayFaces=['invalid']))
        with self.assertRaises(AuthError):
            import_campaign(malformed, self.gm, target=self.campaign)
