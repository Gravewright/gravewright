from copy import deepcopy
from uuid import uuid4
from unittest.mock import patch

from django.test import TestCase, override_settings

from gravewright.accounts.models import User
from gravewright.actors.models import Actor
from gravewright.actors import services as actors
from gravewright.campaigns.models import Campaign, Membership
from gravewright.items.models import Item
from gravewright.journals.services import JournalError
from gravewright.maps.models import Scene, Receipt
from gravewright.maps.services import MapError
from gravewright.modules.frontend import invoke
from gravewright.modules.packages import ModuleFailure
from gravewright.tokens.models import Token
from gravewright.table import presentations


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'], TARGETED_HANDOUTS_ENABLED=True)
class DocumentPresentationTests(TestCase):
    def setUp(self):
        self.gm=User.objects.create_user('show-gm@example.test','test',role='owner')
        self.player=User.objects.create_user('show-player@example.test','test')
        self.other=User.objects.create_user('show-other@example.test','test')
        self.campaign=Campaign.objects.create(owner=self.gm,name='Presentations',system='pdf')
        for user,role in [(self.gm,'gm'),(self.player,'player'),(self.other,'player')]:
            Membership.objects.create(campaign=self.campaign,user=user,role=role)
        self.actor=Actor.objects.create(campaign=self.campaign,name='Private character',data={'notes':'Synthetic notes'},permissions={})
        self.item=Item.objects.create(campaign=self.campaign,name='Private item',type='equipment',data={'description':'Synthetic item'},permissions={})

    def event(self,kind='actor',**extra):
        resource=self.actor if kind=='actor' else self.item
        payload={'kind':kind,'id':str(resource.pk),**extra}
        return presentations.present(self.campaign.pk,self.gm.pk,payload,uuid4())['presentation']

    def test_presentations_are_read_only_and_leave_permissions_and_revisions_unchanged(self):
        for kind,row in [('actor',self.actor),('item',self.item)]:
            before=deepcopy(row.__dict__)
            event=self.event(kind)
            value=presentations.resolve(presentations.ticket(event,self.player.pk),self.player.pk,self.campaign.pk)
            self.assertEqual(value['view']['data'],row.data)
            self.assertFalse(value['view']['canEdit'])
            self.assertNotIn('permissions',value['view'])
            row.refresh_from_db()
            for key in ('data','permissions','version'):
                self.assertEqual(getattr(row,key),before[key])
        with self.assertRaises(MapError):actors.sheet(self.campaign.pk,self.player.pk,self.actor.pk)

    def test_authority_recipient_and_campaign_are_rechecked(self):
        event=self.event(targets=[str(self.player.pk)])
        ticket=presentations.ticket(event,self.player.pk)
        with self.assertRaises(JournalError):presentations.resolve(ticket,self.other.pk)
        with self.assertRaises(JournalError):presentations.resolve(ticket,self.player.pk,uuid4())
        with self.assertRaises(JournalError):presentations.resolve(presentations.ticket(event,self.other.pk),self.other.pk)
        Membership.objects.filter(campaign=self.campaign,user=self.gm).update(role='player')
        with self.assertRaises(JournalError):presentations.resolve(ticket,self.player.pk)

    def test_expiration_removal_and_invalid_ticket_are_unavailable(self):
        ticket=presentations.ticket(self.event(),self.player.pk)
        with patch.object(presentations,'TTL',-1), self.assertRaises(JournalError):
            presentations.resolve(ticket,self.player.pk)
        with self.assertRaises(JournalError):presentations.resolve(None,self.player.pk)
        self.actor.delete()
        with self.assertRaises(JournalError):presentations.resolve(ticket,self.player.pk)

    def test_target_validation_and_non_gm_commands(self):
        for targets in ([],[str(uuid4())],[str(self.gm.pk)],'all'):
            with self.assertRaises(JournalError):self.event(targets=targets)
        for user in (self.player,self.other):
            with self.assertRaises(ModuleFailure):invoke(self.campaign.pk,user.pk,'table','present',{'kind':'actor','id':str(self.actor.pk)},uuid4())
        with override_settings(TARGETED_HANDOUTS_ENABLED=False),self.assertRaises(JournalError):
            self.event(targets=[str(self.player.pk)])

    def test_native_api_accepts_current_scene_context(self):
        scene = str(uuid4())
        result = invoke(self.campaign.pk, self.gm.pk, 'table', 'present',
                        {'kind': 'actor', 'id': str(self.actor.pk), 'sceneId': scene, 'mapId': scene}, uuid4())
        self.assertEqual(result['presentation']['id'], str(self.actor.pk))
        self.assertNotIn('sceneId', result['presentation'])

    def test_retry_notifies_once_after_commit_and_does_not_retarget(self):
        payload={'kind':'actor','id':str(self.actor.pk)};rid=uuid4()
        with patch('gravewright.realtime.dispatch.send') as send:
            with self.captureOnCommitCallbacks(execute=True):
                first=presentations.present(self.campaign.pk,self.gm.pk,payload,rid)
                self.assertEqual(presentations.present(self.campaign.pk,self.gm.pk,payload,rid),first)
                send.assert_not_called()
            send.assert_called_once()
        self.assertEqual(Receipt.objects.filter(request_id=rid).count(),1)
        with self.assertRaises(JournalError):presentations.present(self.campaign.pk,self.gm.pk,{**payload,'targets':[str(self.player.pk)]},rid)

    def test_independent_token_shares_its_snapshot(self):
        scene=Scene.objects.create(campaign=self.campaign,name='Synthetic',width=100,height=100)
        token=Token.objects.create(scene=scene,actor=self.actor,linked=False,snapshot={'notes':'Independent synthetic notes'})
        event=self.event(tokenId=str(token.pk))
        view=presentations.resolve(presentations.ticket(event,self.player.pk),self.player.pk)['view']
        self.assertEqual(view['data'],token.snapshot)
        self.assertNotEqual(view['data'],self.actor.data)
        self.assertFalse(view['canEdit'])

    def test_http_read_is_private_and_recipient_bound(self):
        ticket=presentations.ticket(self.event(),self.player.pk)
        url=f'/api/containers/{self.campaign.pk}/document-presentation/{ticket}'
        self.client.force_login(self.player)
        response=self.client.get(url)
        self.assertEqual(response.status_code,200)
        self.assertIn('no-store',response['Cache-Control'])
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(url).status_code,404)
