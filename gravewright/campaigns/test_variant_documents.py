"""Visibility switches preserve authoritative documents and independent tokens."""
from copy import deepcopy
from unittest.mock import patch
from uuid import uuid4

from django.test import TestCase, override_settings

from gravewright.accounts.models import User
from gravewright.actors import services as actors
from gravewright.actors.models import Actor
from gravewright.campaigns.models import Campaign, Membership
from gravewright.combat import services as combat
from gravewright.combat.models import Encounter
from gravewright.items import services as items
from gravewright.items.models import Item
from gravewright.journals import services as journals
from gravewright.journals.models import Journal, BoardEntry
from gravewright.maps.models import Scene, Broadcast
from gravewright.maps.services import MapError
from gravewright.modules.models import ModuleSet, ModuleValue, Package
from gravewright.tokens import services as tokens
from gravewright.tokens.models import Token


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class VariantDocumentTests(TestCase):
    def setUp(self):
        self.gm=User.objects.create_user('variant-owner@example.test','test',role='owner')
        self.player=User.objects.create_user('variant-player@example.test','test')
        self.campaign=Campaign.objects.create(owner=self.gm,name='Variants',system='test.variant')
        self.who=Membership.objects.create(campaign=self.campaign,user=self.gm,role='gm')
        self.player_who=Membership.objects.create(campaign=self.campaign,user=self.player,role='player')
        definition={'storageKey':'options','selectionPath':'mode','documentPath':'generation','default':'first','values':['first','second']}
        Package.objects.create(module_id='test.variant',version='1.0.0',digest='0'*64,record={},manifest={
            'id':'test.variant','name':'Synthetic variants','version':'1.0.0','sdk':{'requires':'>=0.0.0'},
            'system':{'actorTypes':[{'id':'character','label':'Character'}],'itemTypes':[{'id':'equipment','label':'Equipment'}],'variants':definition}})
        ModuleSet.objects.create(campaign=self.campaign,modules={'test.variant':'1.0.0'})
        self.selection=ModuleValue.objects.create(campaign=self.campaign,module_id='test.variant',user_key='',key='options',value={'mode':'first'},revision='1')
        self.scene=Scene.objects.create(campaign=self.campaign,name='Scene',width=1000,height=1000)
        Broadcast.objects.create(campaign=self.campaign,scene=self.scene)
        self.documents={}
        for tag in ('first','second','neutral'):
            data={'generation':tag} if tag!='neutral' else {}
            actor=Actor.objects.create(campaign=self.campaign,name=tag,data=deepcopy(data),permissions={'default':'owner'})
            item=Item.objects.create(campaign=self.campaign,name=tag,data=deepcopy(data),permissions={'default':'owner'})
            journal=Journal.objects.create(campaign=self.campaign,title=tag,data=deepcopy(data),visibility='shared')
            token=Token.objects.create(scene=self.scene,actor=actor,linked=True)
            self.documents[tag]=(actor,item,journal,token)

    def select(self,value):
        self.selection.value={'mode':value};self.selection.save()

    def test_directories_and_reads_follow_selection_without_changing_data(self):
        original={model.__name__:list(model.objects.values('id','data')) for model in (Actor,Item,Journal)}
        for selection in ('first','second','first'):
            self.select(selection)
            expected={selection,'neutral'}
            for who in (self.who,self.player_who):
                self.assertEqual({row['name'] for row in actors.state(self.campaign.pk,who.user_id)['actors']},expected)
                self.assertEqual({row['name'] for row in items.state(who)['items']},expected)
                self.assertEqual({row['title'] for row in journals.state(self.campaign.pk,who.user_id)['journals']},expected)
                hidden='second' if selection=='first' else 'first'
                actor,item,journal,token=self.documents[hidden]
                for read in (lambda:actors.get(actor.pk,who),lambda:items.get(item.pk,who),lambda:tokens.get(token.pk,who)):
                    with self.assertRaises(MapError):read()
                with self.assertRaises(journals.JournalError):journals.get(journal.pk,who)
                with self.assertRaises(MapError):actors.sheet(self.campaign.pk,who.user_id,actor.pk)
        self.assertEqual(original,{model.__name__:list(model.objects.values('id','data')) for model in (Actor,Item,Journal)})

    def test_snapshot_variant_is_independent_and_motion_does_not_leak_hidden_tokens(self):
        opposite=self.documents['second'][0]
        snapshot=Token.objects.create(scene=self.scene,actor=opposite,linked=False,snapshot={'generation':'first','token':{'name':'Independent'}})
        hidden=self.documents['second'][3]
        visible=self.documents['first'][3]
        rows=tokens.state(self.campaign.pk,self.gm.pk,self.scene.pk)['tokens']
        self.assertIn(str(snapshot.pk),{row['id'] for row in rows})
        self.assertNotIn(str(hidden.pk),{row['id'] for row in rows})
        self.assertTrue(tokens.control(snapshot,self.player_who))
        sheet=actors.sheet(self.campaign.pk,self.player.pk,opposite.pk,snapshot.pk)
        self.assertEqual(sheet['data']['generation'],'first')
        self.assertTrue(sheet['canOpen']);self.assertTrue(sheet['canEdit'])
        opposite.permissions={'default':'read'};opposite.save(update_fields=['permissions'])
        read_only=actors.sheet(self.campaign.pk,self.player.pk,opposite.pk,snapshot.pk)
        self.assertTrue(read_only['canOpen']);self.assertFalse(read_only['canEdit'])
        positions=[{'id':str(token.pk),'version':token.version,'gridX':1,'gridY':1} for token in (hidden,visible,snapshot)]
        self.assertEqual({row['id'] for row in tokens.motion_for(self.campaign.pk,self.gm.pk,self.scene.pk,positions)},{str(visible.pk),str(snapshot.pk)})
        with self.assertRaises(MapError):tokens.preview(self.campaign.pk,self.gm.pk,self.scene.pk,positions[:1],{})
        self.select('second')
        with self.assertRaises(MapError):actors.sheet(self.campaign.pk,self.gm.pk,opposite.pk,snapshot.pk)
        snapshot.refresh_from_db();self.assertEqual(snapshot.snapshot['generation'],'first')

    def test_hidden_quest_is_not_exposed_by_visible_board(self):
        board=Journal.objects.create(campaign=self.campaign,title='Board',type='quest_board',visibility='shared')
        quest=self.documents['second'][2];quest.type='quest';quest.data.update(status='available');quest.save()
        BoardEntry.objects.create(board=board,quest=quest)
        for who in (self.who,self.player_who):
            view=journals.projection(board,who)
            self.assertEqual(view['board_entries'],[])
            with self.assertRaises(journals.JournalError):journals.get(quest.pk,who)

    def test_journal_editor_preserves_its_variant_metadata(self):
        journal=self.documents['first'][2]
        clean=journals.clean_data({},journal,self.who)
        self.assertEqual(clean['generation'],'first')

    def test_presentation_ticket_cannot_reveal_hidden_variant(self):
        from gravewright.journals import presentations
        journal=self.documents['first'][2]
        ticket=presentations.ticket({'journal_id':str(journal.pk),'campaign_id':str(self.campaign.pk),'issuer':str(self.gm.pk)},self.player.pk)
        self.assertEqual(presentations.resolve(ticket,self.player.pk)[1]['id'],str(journal.pk))
        self.select('second')
        with self.assertRaises(journals.JournalError):presentations.resolve(ticket,self.player.pk)

    def test_native_creation_stamps_only_new_documents(self):
        actor=actors.command(self.campaign.pk,self.gm.pk,'actor.create',{'name':'New actor','type':'character','data':{}},uuid4())
        item=items.command(self.who,'create',{'name':'New item','type':'equipment','data':{}})
        journal=journals.command(self.campaign.pk,self.gm.pk,'create',{'title':'New journal'},uuid4())
        self.assertEqual(Actor.objects.get(pk=actor['id']).data,{'generation':'first'})
        self.assertEqual(Item.objects.get(pk=item['id']).data,{'generation':'first'})
        self.assertEqual(Journal.objects.get(pk=journal['journal_id']).data['generation'],'first')
        for model,pk in ((Actor,actor['id']),(Item,item['id']),(Journal,journal['journal_id'])):
            self.select('second')
            self.assertEqual(model.objects.get(pk=pk).data['generation'],'first')
        self.assertEqual(self.documents['neutral'][0].data,{})

    def test_updates_preserve_existing_tags_and_reject_opposite_explicit_tags(self):
        actor,item,journal,_=self.documents['first']
        def actor_save(data):
            actor.refresh_from_db()
            return actors.save_sheet(self.who,{'actorId':str(actor.pk),'name':actor.name,'version':actor.version,'sheetVersion':actor.sheet_version,'data':data})
        actor_save({'note':'Preserve tag'})
        actor.refresh_from_db();self.assertEqual(actor.data['generation'],'first')
        with self.assertRaises(MapError):actor_save({'generation':'second'})
        items.command(self.who,'update',{'id':str(item.pk),'version':item.version,'data':{'note':'Preserve tag'}})
        item.refresh_from_db();self.assertEqual(item.data['generation'],'first')
        with self.assertRaises(MapError):items.command(self.who,'update',{'id':str(item.pk),'version':item.version,'data':{'generation':'second'}})
        with self.assertRaises(journals.JournalError):journals.clean_data({'generation':'second'},journal,self.who)
        neutral=self.documents['neutral'][1]
        items.command(self.who,'update',{'id':str(neutral.pk),'version':neutral.version,'data':{'note':'Legacy'}})
        neutral.refresh_from_db();self.assertNotIn('generation',neutral.data)

    def test_retries_recheck_visibility_without_reexecuting_mutations(self):
        from gravewright.table import domain
        actor,item,journal,token=self.documents['first']
        jobs=[
            (lambda rid:actors.command(self.campaign.pk,self.gm.pk,'actor.update',{'id':str(actor.pk),'name':'Updated actor','version':actor.version},rid),Actor,actor.pk),
            (lambda rid:domain.command(self.campaign.pk,self.gm.pk,'items','update',{'id':str(item.pk),'name':'Updated item','version':item.version},rid),Item,item.pk),
            (lambda rid:journals.command(self.campaign.pk,self.gm.pk,'update',{'journal_id':str(journal.pk),'title':'Updated journal','data':{},'version':journal.version},rid),Journal,journal.pk),
            (lambda rid:tokens.command(self.campaign.pk,self.gm.pk,'configure',{'mapId':str(self.scene.pk),'tokenIds':[str(token.pk)],'values':{'rotation':20},'expectedVersion':token.version},rid),Token,token.pk),
        ]
        for execute,model,pk in jobs:
            with self.subTest(model=model.__name__):
                self.select('first');rid=uuid4();initial=execute(rid)
                before=model.objects.values().get(pk=pk)
                self.select('second')
                with self.assertRaises((MapError,journals.JournalError)):execute(rid)
                self.assertEqual(model.objects.values().get(pk=pk),before)
                self.select('first');self.assertEqual(execute(rid),initial)
                self.assertEqual(model.objects.values().get(pk=pk),before)

    def test_combat_hides_skips_and_denies_changes_to_other_variant(self):
        first=self.documents['first'][3];second=self.documents['second'][3];neutral=self.documents['neutral'][3]
        rows=[{'tokenId':str(token.pk),'initiative':None,'defeated':False} for token in (first,second,neutral)]
        encounter=Encounter.objects.create(scene=self.scene,combatants=deepcopy(rows),active=True,round=1,turn=0,config={'formula':'1d1'})
        view=combat.state(self.who,str(self.scene.pk))
        self.assertEqual([row['id'] for row in view['combatants']],[str(first.pk),str(neutral.pk)])
        self.assertEqual(view['next_name'],'neutral')
        for action in ('initiative','remove','toggle','set-turn','order-up'):
            with self.assertRaises(MapError):combat.command(self.who,action,{'sceneId':str(self.scene.pk),'version':encounter.version,'tokenId':str(second.pk),'value':10})
        second.conditions=[{'id':'clock','duration':{'type':'rounds','value':3,'remaining':3,'expires':'end'}}];second.save()
        result=combat.command(self.who,'next',{'sceneId':str(self.scene.pk),'version':encounter.version})
        self.assertEqual(result['current_name'],'neutral')
        self.assertTrue(result['combatants'][result['turn']]['is_current'])
        encounter.refresh_from_db()
        combat.command(self.who,'next',{'sceneId':str(self.scene.pk),'version':encounter.version})
        second.refresh_from_db();self.assertEqual(second.conditions[0]['duration']['remaining'],3)
        encounter.refresh_from_db()
        with patch('gravewright.combat.services.roll_initiative',return_value=7) as roll:
            combat.command(self.who,'roll',{'sceneId':str(self.scene.pk),'version':encounter.version,'scope':'all'})
            self.assertEqual(roll.call_count,2)
        encounter.refresh_from_db()
        self.assertIsNone(next(row for row in encounter.combatants if row['tokenId']==str(second.pk))['initiative'])
        self.select('second')
        self.assertIn(str(second.pk),{row['id'] for row in combat.state(self.who,str(self.scene.pk))['combatants']})

    def test_initiative_batch_and_receipts_require_current_variant(self):
        from gravewright.combat.initiative_batch import execute
        from gravewright.chat.models import Message
        first=self.documents['first'][3];second=self.documents['second'][3]
        encounter=Encounter.objects.create(scene=self.scene,active=True,round=1,combatants=[{'tokenId':str(token.pk),'initiative':20 if token==second else None} for token in (first,second)])
        def payload(token):
            return {'sceneId':str(self.scene.pk),'version':encounter.version,'selectFirst':True,'entries':[{
                'tokenId':str(token.pk),'expression':'1d1','source':{
                    'actorVersion':token.actor.version,'sheetVersion':token.actor.sheet_version,'tokenVersion':token.version}}]}
        with self.assertRaises(MapError):execute(self.campaign.pk,self.gm.pk,payload(second),uuid4())
        self.assertEqual(Message.objects.count(),0)
        request=uuid4();original=payload(first)
        result=execute(self.campaign.pk,self.gm.pk,original,request)
        self.assertFalse(result['batch']['replayed'])
        self.assertEqual(result['current_name'],'first')
        before=Encounter.objects.values().get(pk=encounter.pk)
        self.select('second')
        with self.assertRaises(MapError):execute(self.campaign.pk,self.gm.pk,original,request)
        self.assertEqual(Message.objects.count(),1)
        self.assertEqual(Encounter.objects.values().get(pk=encounter.pk),before)
        self.select('first')
        self.assertTrue(execute(self.campaign.pk,self.gm.pk,original,request)['batch']['replayed'])
        self.assertEqual(Message.objects.count(),1)
