"""Campaign tools: complete quests through native journal commands."""

from unittest.mock import patch

from django.test import TestCase

from gravewright.accounts.models import UserPreference
from gravewright.assistant import tools
from gravewright.journals.models import Folder, Journal
from gravewright.journals.services import member, permissions

from . import CampaignFixture

QUEST = {
    'title': 'The Drowned Bell',
    'summary': 'Silence the bell that rings beneath the lake.',
    'description': '# The bell\n\nIt rings at midnight.\n\nVillagers say **no one** returns.\n\n'
                   '- Find the diver\n- Recover the *clapper*',
    'location': 'Lake Vael',
    'giver': 'Mayor Orsk',
    'tags': ['undead', 'lake', 'undead'],
    'objectives': [{'text': 'Find the missing diver'}, {'text': 'Destroy the bell', 'optional': True},
                   {'text': 'Learn who cast it', 'visibleToPlayers': False}],
    'rewards': [{'text': '300 gold'}, {'text': 'The mayor owes a favour', 'visibleToPlayers': False}],
    'gmNotes': 'The mayor drowned the diver.',
    'gmSecrets': 'The bell holds a bound spirit.',
}


class QuestToolTests(CampaignFixture, TestCase):
    def create(self, **changes):
        return self.ok('create_quest', {**QUEST, **changes})['quest']

    def test_create_quest_writes_a_complete_private_quest_and_notifies_the_table(self):
        # The patch must outlive the commit callbacks, which run when capture exits.
        with patch('gravewright.realtime.dispatch.send') as send, \
                self.captureOnCommitCallbacks(execute=True):
            quest = self.create()
        row = Journal.objects.get(pk=quest['id'])
        self.assertEqual((row.type, row.title, row.visibility), ('quest', 'The Drowned Bell', 'private'))
        data = row.data
        self.assertEqual(data['status'], 'available')
        self.assertEqual(data['public']['giver'], 'Mayor Orsk')
        self.assertEqual(data['tags'], ['undead', 'lake'])
        self.assertEqual([(item['text'], item['optional'], item['visibleToPlayers'], item['completed'])
                          for item in data['objectives']],
                         [('Find the missing diver', False, True, False), ('Destroy the bell', True, True, False),
                          ('Learn who cast it', False, False, False)])
        self.assertEqual([(item['text'], item['visibleToPlayers']) for item in data['rewards']],
                         [('300 gold', True), ('The mayor owes a favour', False)])
        blocks = data['public']['description']['doc']['content']
        self.assertEqual([block['type'] for block in blocks], ['heading', 'paragraph', 'paragraph', 'bulletList'])
        self.assertEqual(blocks[2]['content'][1], {'type': 'text', 'text': 'no one', 'marks': [{'type': 'bold'}]})
        self.assertEqual(quest['description'], QUEST['description'])
        self.assertEqual(quest['gmSecrets'], 'The bell holds a bound spirit.')
        events = [call.args[1] for call in send.call_args_list]
        self.assertTrue(any(event['type'] == 'room.changes' and event['resource'] == 'journals' for event in events))
        # Players do not see the new quest until the GM shares it.
        self.assertEqual(permissions(row, member(self.campaign.pk, self.player.pk)), (False, False))

    def test_player_projection_hides_gm_only_content_after_sharing(self):
        from gravewright.journals.services import projection
        row = Journal.objects.get(pk=self.create()['id'])
        row.visibility = 'shared'
        view = projection(row, member(self.campaign.pk, self.player.pk))['quest']
        self.assertNotIn('gm', view)
        self.assertEqual([item['text'] for item in view['display_rewards']], ['300 gold'])

    def test_retrying_with_the_same_request_id_creates_one_quest(self):
        rid = self.new_request_id()
        first = self.create(requestId=rid)
        second = self.create(requestId=rid)
        self.assertEqual(first['id'], second['id'])
        self.assertEqual(Journal.objects.filter(type='quest').count(), 1)

    def test_rejected_content_leaves_no_empty_quest(self):
        with patch('gravewright.assistant.tools.quest_data', return_value={'sections': 'invalid'}):
            result = self.tool('create_quest', QUEST)
        self.assertTrue(result['isError'])
        self.assertFalse(Journal.objects.exists())

    def test_folder_and_blank_title(self):
        folder = Folder.objects.create(campaign=self.campaign, creator=self.gm, name='Quests')
        quest = self.create(folderId=str(folder.pk))
        self.assertEqual(quest['folderId'], str(folder.pk))
        self.assertTrue(self.tool('create_quest', {'title': '   '})['isError'])
        missing = self.tool('create_quest', {'title': 'Lost', 'folderId': self.new_request_id()})
        self.assertTrue(missing['isError'])

    def test_update_quest_merges_fields_and_keeps_existing_items(self):
        quest = self.create()
        diver, bell, _ = quest['objectives']
        changed = self.ok('update_quest', {
            'questId': quest['id'], 'expectedVersion': quest['version'],
            'objectives': [{'id': diver['id'], 'completed': True, 'text': diver['text']}],
        })['quest']
        self.assertTrue(changed['objectives'][0]['completed'])
        changed = self.ok('update_quest', {
            'questId': quest['id'], 'expectedVersion': changed['version'], 'status': 'active',
            'objectives': [{'id': diver['id'], 'text': 'Find the diver alive'}, {'text': 'Warn the village'}],
            'rewards': [*changed['rewards'], {'text': 'A silver bell'}],
        })['quest']
        self.assertEqual([(item['text'], item['completed']) for item in changed['objectives']],
                         [('Find the diver alive', True), ('Warn the village', False)])
        self.assertEqual(changed['objectives'][0]['id'], diver['id'])
        self.assertNotIn(bell['id'], [item['id'] for item in changed['objectives']])
        self.assertEqual([item['text'] for item in changed['rewards']],
                         ['300 gold', 'The mayor owes a favour', 'A silver bell'])
        self.assertEqual(changed['status'], 'active')
        self.assertEqual(changed['description'], QUEST['description'])
        self.assertEqual(changed['gmNotes'], QUEST['gmNotes'])

    def test_update_quest_requires_the_current_version_but_replays_retries(self):
        quest = self.create()
        rid = self.new_request_id()
        update = {'questId': quest['id'], 'expectedVersion': quest['version'], 'giver': 'Old Nan',
                  'requestId': rid}
        first = self.ok('update_quest', update)['quest']
        self.assertEqual(self.ok('update_quest', update)['quest']['version'], first['version'])
        stale = self.tool('update_quest', {**update, 'requestId': self.new_request_id()})
        self.assertTrue(stale['isError'])
        self.assertEqual(stale['structuredContent']['error'], 'conflict')
        self.assertIn('Read it again', stale['structuredContent']['message'])
        self.assertEqual(Journal.objects.get(pk=quest['id']).data['public']['giver'], 'Old Nan')

    def test_every_update_keeps_the_replaced_version_restorable(self):
        from gravewright.journals.models import Revision
        quest = self.create()
        first = self.ok('update_quest', {'questId': quest['id'], 'expectedVersion': quest['version'],
                                         'giver': 'Old Nan'})['quest']
        self.ok('update_quest', {'questId': quest['id'], 'expectedVersion': first['version'], 'giver': 'Nobody'})
        kept = Revision.objects.filter(journal_id=quest['id'], reason='update').order_by('-version')
        self.assertEqual([row.version for row in kept[:2]], [first['version'], quest['version']])
        self.assertEqual(kept[0].data['public']['giver'], 'Old Nan')

    def test_read_quest_and_media_warning(self):
        quest = self.create()
        read = self.ok('read_quest', {'questId': quest['id']})['quest']
        self.assertEqual(read, quest)
        self.assertEqual(read['richTextWithMedia'], [])
        row = Journal.objects.get(pk=quest['id'])
        row.data['public']['description']['doc']['content'].append({
            'type': 'gwImage', 'attrs': {'assetId': 'abc', 'src': '/game/journal/asset/abc', 'alt': 'Bell'}})
        row.save()
        self.assertEqual(self.ok('read_quest', {'questId': quest['id']})['quest']['richTextWithMedia'],
                         ['description'])
        diary = Journal.objects.create(campaign=self.campaign, title='Diary', type='diary')
        self.assertEqual(self.tool('read_quest', {'questId': str(diary.pk)})['structuredContent']['error'],
                         'not_found')

    def test_overview_and_search(self):
        Folder.objects.create(campaign=self.campaign, creator=self.gm, name='Act I')
        quest = self.create()
        UserPreference.objects.create(user=self.gm, locale='pt-BR')
        overview = self.ok('campaign_overview')
        self.assertEqual(overview['gmLanguage'], 'pt-BR')
        self.assertEqual(overview['campaign']['name'], 'Shadows of Vael')
        self.assertEqual([folder['name'] for folder in overview['journalFolders']], ['Act I'])
        self.assertEqual(overview['quests'], [{'id': quest['id'], 'title': 'The Drowned Bell',
                                               'status': 'available', 'version': quest['version']}])
        found = self.ok('search_documents', {'query': 'midnight', 'kind': 'quest'})['results']
        self.assertEqual([(row['id'], row['kind']) for row in found], [(quest['id'], 'quest')])

    def test_tools_recheck_the_gm_role(self):
        ok, result = tools.call(self.campaign.pk, self.player.pk, 'create_quest', {'title': 'Player quest'})
        self.assertFalse(ok)
        self.assertEqual(result['error'], 'permission_denied')
        self.assertFalse(Journal.objects.exists())
