"""Journals, folders, clocks, clues, NPCs, boards, per-request change lists and undo."""

import json
from unittest.mock import patch

from asgiref.sync import sync_to_async
from django.test import TestCase, override_settings

from gravewright.actors.models import Actor
from gravewright.assistant import tokens, tools
from gravewright.assistant.cli import Result
from gravewright.assistant.models import AssistantChange
from gravewright.journals.models import BoardEntry, Folder, Journal, Revision
from gravewright.journals.services import member, permissions
from gravewright.table.models import ProgressClock, ProgressClue

from . import CampaignFixture


class JournalToolTests(CampaignFixture, TestCase):
    def test_create_read_and_update_journal_without_losing_pages(self):
        created = self.ok('create_journal', {
            'title': 'Vael lore', 'introduction': '# Vael\n\nA drowned town.',
            'pages': [{'title': 'History', 'text': 'Founded by fishers.'},
                      {'title': 'Secrets', 'text': 'The bell is cursed.', 'gmOnly': True}],
            'gmNotes': 'Run this in session 3.'})['journal']
        row = Journal.objects.get(pk=created['id'])
        self.assertEqual((row.type, row.visibility), ('diary', 'private'))
        self.assertEqual([(p['title'], p['gmOnly']) for p in created['pages']], [('History', False), ('Secrets', True)])
        self.assertEqual(created['introduction'], '# Vael\n\nA drowned town.')
        history_page = created['pages'][0]['id']
        changed = self.ok('update_journal', {
            'journalId': created['id'], 'expectedVersion': created['version'],
            'pages': [{'id': history_page, 'text': 'Founded by fishers in 1203.'}],
            'addPages': [{'title': 'People', 'text': 'Mayor Orsk.'}]})['journal']
        self.assertEqual([p['title'] for p in changed['pages']], ['History', 'Secrets', 'People'])
        self.assertEqual(changed['pages'][0]['text'], 'Founded by fishers in 1203.')
        self.assertEqual(changed['gmNotes'], 'Run this in session 3.')
        self.assertTrue(Revision.objects.filter(journal_id=row.pk, version=created['version']).exists())
        stale = self.tool('update_journal', {'journalId': created['id'], 'expectedVersion': created['version'],
                                             'title': 'Other'})
        self.assertEqual(stale['structuredContent']['error'], 'conflict')
        missing = self.tool('update_journal', {'journalId': created['id'], 'expectedVersion': changed['version'],
                                               'pages': [{'id': 'nope', 'text': 'x'}]})
        self.assertEqual(missing['structuredContent']['error'], 'not_found')
        quest = self.ok('create_quest', {'title': 'Not a journal'})['quest']
        self.assertEqual(self.tool('read_journal', {'journalId': quest['id']})['structuredContent']['error'],
                         'not_found')

    def test_folder_clock_clue_and_npc_start_private(self):
        folder = self.ok('create_folder', {'name': 'Act I'})['folder']
        self.assertTrue(Folder.objects.filter(pk=folder['id'], name='Act I').exists())
        inside = self.ok('create_journal', {'title': 'Inside', 'folderId': folder['id']})['journal']
        self.assertEqual(inside['folderId'], folder['id'])
        clock = self.ok('create_clock', {'name': 'Flood', 'segments': 6, 'value': 1})['clock']
        self.assertEqual(ProgressClock.objects.get(pk=clock['id']).visibility, 'gm')
        self.assertEqual(self.tool('create_clock', {'name': 'Bad', 'segments': 2, 'value': 3})['structuredContent']
                         ['error'], 'invalid_data')
        clue = self.ok('create_clue', {'name': 'Wet footprints', 'content': 'They lead to the lake.'})['clue']
        self.assertEqual(ProgressClue.objects.get(pk=clue['id']).value, 0)
        npc = self.ok('create_npc', {'name': 'Mayor Orsk'})['npc']
        actor = Actor.objects.get(pk=npc['id'])
        self.assertEqual((actor.name, actor.permissions), ('Mayor Orsk', {}))
        self.assertTrue(self.tool('create_npc', {'name': 'X', 'type': 'dragon'})['isError'])
        overview = self.ok('campaign_overview')
        self.assertEqual([t['id'] for t in overview['actorTypes']], ['character'])

    def test_adding_to_a_board_players_see_needs_confirmation(self):
        board = Journal.objects.create(campaign=self.campaign, creator=self.gm, title='Notice board', type='quest_board')
        quest = self.ok('create_quest', {'title': 'Rats'})['quest']
        self.assertEqual(self.ok('campaign_overview')['questBoards'],
                         [{'id': str(board.pk), 'title': 'Notice board', 'playersCanSee': False}])
        self.ok('add_quest_to_board', {'boardId': str(board.pk), 'questId': quest['id']})
        self.assertTrue(BoardEntry.objects.filter(board=board, quest_id=quest['id']).exists())
        board.visibility = 'shared'
        board.save()
        from gravewright.journals.services import set_visibility
        set_visibility(board, member(self.campaign.pk, self.gm.pk), 'shared', force_default=True)
        board.save()
        self.assertTrue(permissions(board, member(self.campaign.pk, self.player.pk))[0])
        second = self.ok('create_quest', {'title': 'Wolves'})['quest']
        refused = self.tool('add_quest_to_board', {'boardId': str(board.pk), 'questId': second['id']})
        self.assertEqual(refused['structuredContent']['error'], 'confirmation_required')
        self.ok('add_quest_to_board', {'boardId': str(board.pk), 'questId': second['id'], 'confirmPlayersSee': True})


class UndoTests(CampaignFixture, TestCase):
    def call(self, name, arguments, token):
        ok, value = tools.call(self.campaign.pk, self.gm.pk, name, arguments, token_id=token.pk)
        self.assertTrue(ok, value)
        return value

    def test_changes_are_listed_per_token_and_undone(self):
        earlier = self.ok('create_quest', {'title': 'Old quest', 'giver': 'Nan'})['quest']
        board = Journal.objects.create(campaign=self.campaign, creator=self.gm, title='Board', type='quest_board')
        run, _ = tokens.issue(self.campaign.pk, self.gm.pk, name='run')
        quest = self.call('create_quest', {'title': 'New quest'}, run)['quest']
        self.call('update_quest', {'questId': quest['id'], 'expectedVersion': quest['version'], 'giver': 'X'}, run)
        self.call('update_quest', {'questId': earlier['id'], 'expectedVersion': earlier['version'], 'giver': 'Orsk'}, run)
        folder = self.call('create_folder', {'name': 'Tmp'}, run)['folder']
        clock = self.call('create_clock', {'name': 'Doom'}, run)['clock']
        npc = self.call('create_npc', {'name': 'Guard'}, run)['npc']
        self.call('add_quest_to_board', {'boardId': str(board.pk), 'questId': earlier['id']}, run)
        listed = tools.changes(run.pk)
        self.assertEqual([(c['kind'], c['action']) for c in listed],
                         [('quest', 'created'), ('quest', 'updated'), ('quest', 'updated'), ('folder', 'created'),
                          ('clock', 'created'), ('actor', 'created'), ('board_entry', 'created')])
        self.assertEqual(listed[0]['open'], 'journal')
        # Each token lists only its own writes: the fixture token made the earlier quest.
        self.assertEqual([(c['title'], c['action']) for c in tools.changes(self.token.pk)], [('Old quest', 'created')])
        self.assertEqual(AssistantChange.objects.filter(token=run).count(), 7)

        done, skipped = tools.undo(self.campaign.pk, self.gm.pk, str(run.pk))
        self.assertEqual(skipped, [])
        self.assertEqual(len(done), 6)
        self.assertFalse(Journal.objects.filter(pk=quest['id']).exists())
        self.assertTrue(Revision.objects.filter(journal_id=quest['id'], reason='delete').exists())
        self.assertEqual(Journal.objects.get(pk=earlier['id']).data['public']['giver'], 'Nan')
        self.assertFalse(Folder.objects.filter(pk=folder['id']).exists())
        self.assertFalse(ProgressClock.objects.filter(pk=clock['id']).exists())
        self.assertFalse(Actor.objects.filter(pk=npc['id']).exists())
        self.assertFalse(BoardEntry.objects.filter(board=board).exists())

    def test_later_edits_are_not_overwritten_and_other_gms_cannot_undo(self):
        earlier = self.ok('create_quest', {'title': 'Old quest'})['quest']
        run, _ = tokens.issue(self.campaign.pk, self.gm.pk, name='run')
        after = self.call('update_quest', {'questId': earlier['id'], 'expectedVersion': earlier['version'],
                                           'giver': 'Orsk'}, run)['quest']
        self.ok('update_quest', {'questId': earlier['id'], 'expectedVersion': after['version'], 'giver': 'GM edit'})
        done, skipped = tools.undo(self.campaign.pk, self.gm.pk, str(run.pk))
        self.assertEqual(done, [])
        self.assertIn('changed after', skipped[0]['reason'])
        self.assertEqual(Journal.objects.get(pk=earlier['id']).data['public']['giver'], 'GM edit')
        from gravewright.accounts.models import User
        from gravewright.campaigns.models import Membership
        other = User.objects.create_user(email='co@example.test', password='a-long-password', name='Co')
        Membership.objects.create(campaign=self.campaign, user=other, role='gm')
        self.assertEqual(tools.undo(self.campaign.pk, other.pk, str(run.pk)), ([], []))


class ChatUndoTests(CampaignFixture, TestCase):
    def setUp(self):
        super().setUp()
        configured = override_settings(GRAVEWRIGHT_ASSISTANT_CLI=('claude',))
        configured.enable()
        self.addCleanup(configured.disable)

    def test_reply_lists_changes_and_undo_button_reverts_them(self):
        async def fake_run(cli_name, prompt, session_id, url, raw, model=''):
            grant = await sync_to_async(tokens.authenticate)(raw)
            await sync_to_async(tools.call)(grant.campaign_id, grant.user_id, 'create_quest',
                                            {'title': 'From chat'}, token_id=grant.token_id)
            return Result('Created it.', 'session')
        self.client.force_login(self.gm)
        url = f'/api/tables/{self.campaign.pk}/assistant'
        with patch('gravewright.assistant.cli.run', fake_run):
            state = self.client.post(url, data=json.dumps({'text': 'Make a quest'}),
                                     content_type='application/json').json()
        reply = state['messages'][-1]
        self.assertEqual([(c['kind'], c['title'], c['open']) for c in reply['changes']],
                         [('quest', 'From chat', 'journal')])
        state = self.client.post(url, data=json.dumps({'undo': reply['run']}), content_type='application/json').json()
        self.assertTrue(state['messages'][-2]['undone'])
        self.assertEqual(state['messages'][-1]['role'], 'undo')
        self.assertEqual(state['messages'][-1]['done'], ['From chat'])
        self.assertFalse(Journal.objects.filter(title='From chat').exists())
        again = self.client.post(url, data=json.dumps({'undo': reply['run']}), content_type='application/json')
        self.assertEqual(again.status_code, 400)
