"""The table assistant runs the configured CLI with a temporary campaign token."""

import json
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

from django.test import TestCase, override_settings

from gravewright.assistant import chat, cli
from gravewright.assistant.models import AssistantSession, McpToken

from . import CampaignFixture

FAKE = Path(__file__).with_name('fake_cli.py')


class ChatBase(CampaignFixture):
    """A GM session with the fake CLI in place of claude and codex."""

    def setUp(self):
        super().setUp()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.log = self.folder / 'calls.jsonl'
        async def catalog():
            return [('gpt-test', 'GPT Test')]
        for target, value in (('gravewright.assistant.cli.workdir', lambda: self.folder),
                              ('gravewright.assistant.cli.program', lambda name: [sys.executable, str(FAKE)]),
                              ('gravewright.assistant.cli.codex_models', catalog)):
            patcher = patch(target, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        environment = patch.dict('os.environ', {'FAKE_CLI_LOG': str(self.log), 'FAKE_CLI_MODE': ''})
        environment.start()
        self.addCleanup(environment.stop)
        configured = override_settings(GRAVEWRIGHT_ASSISTANT_CLI=('claude',))
        configured.enable()
        self.addCleanup(configured.disable)
        self.client.force_login(self.gm)
        self.url = f'/api/tables/{self.campaign.pk}/assistant'

    def send(self, body, **extra):
        return self.client.post(self.url, data=json.dumps(body), content_type='application/json',
                                SERVER_PORT='3456', **extra)

    def calls(self):
        return [json.loads(line) for line in self.log.read_text(encoding='utf-8').splitlines()]


class ChatTests(ChatBase, TestCase):
    def test_disabled_without_a_configured_cli(self):
        with override_settings(GRAVEWRIGHT_ASSISTANT_CLI=()):
            self.assertEqual(self.client.get(self.url).status_code, 404)

    def test_only_the_campaign_gm(self):
        self.client.force_login(self.player)
        self.assertEqual(self.send({'text': 'Create a quest'}).status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 401)
        self.assertFalse(self.log.exists())

    def test_claude_run_uses_a_temporary_token_and_resumes_the_conversation(self):
        tokens_before = McpToken.objects.count()
        response = self.send({'text': 'Create a quest called abc'})
        self.assertEqual(response.status_code, 200, response.content)
        messages = response.json()['messages']
        self.assertEqual([(m['role'], m['text']) for m in messages],
                         [('gm', 'Create a quest called abc'), ('assistant', 'Done: Create a quest called abc')])
        first = self.calls()[0]
        self.assertTrue(first['token'].startswith('gwmcp_'))
        self.assertNotIn(first['token'], ' '.join(first['args']))
        self.assertEqual(Path(first['cwd']), self.folder)
        args = first['args']
        self.assertEqual(args[args.index('--tools') + 1], '')
        self.assertIn('--strict-mcp-config', args)
        self.assertNotIn('--resume', args)
        config = json.loads(Path(args[args.index('--mcp-config') + 1]).read_text())
        server = config['mcpServers']['gravewright']
        self.assertEqual(server['url'], 'http://127.0.0.1:3456/mcp')
        self.assertEqual(server['headers']['Authorization'], 'Bearer ${GRAVEWRIGHT_MCP_TOKEN}')
        self.assertEqual(McpToken.objects.count(), tokens_before + 1)
        self.assertFalse(McpToken.objects.filter(revoked_at=None).exclude(pk=self.token.pk).exists())
        self.send({'text': 'Add a reward'})
        second = self.calls()[1]['args']
        self.assertEqual(second[second.index('--resume') + 1], 'claude-session-1')
        self.assertNotEqual(self.calls()[1]['token'], first['token'])

    def test_codex_run(self):
        with override_settings(GRAVEWRIGHT_ASSISTANT_CLI=('codex',)):
            first = self.send({'text': 'Create a quest', 'choice': 'codex:gpt-test'}).json()
            last = first['messages'][-1]
            self.assertEqual((last['role'], last['text']), ('assistant', 'Codex finished the quest.'))
            self.send({'text': 'Make it harder'})
        new, resumed = (call['args'] for call in self.calls())
        self.assertEqual(new[:2], ['exec', '--json'])
        self.assertIn('mcp_servers.gravewright.url="http://127.0.0.1:3456/mcp"', new)
        self.assertIn('mcp_servers.gravewright.bearer_token_env_var="GRAVEWRIGHT_MCP_TOKEN"', new)
        self.assertEqual(new[new.index('-m') + 1], 'gpt-test')
        self.assertTrue(new[-1].startswith(cli.INSTRUCTIONS))
        self.assertEqual(resumed[:3], ['exec', 'resume', 'codex-thread-1'])
        self.assertTrue(resumed[-1].startswith(cli.INSTRUCTIONS))
        self.assertIn('update_map_scene', resumed[-1])
        self.assertIn('GM request:\nMake it harder\n\nNo map selection', resumed[-1])
        for args in (new, resumed):
            # MCP write authorization is separate from shell sandboxing and
            # must also be supplied when continuing an existing conversation.
            overrides = [args[index + 1] for index, value in enumerate(args) if value == '-c']
            self.assertIn('mcp_servers.gravewright.default_tools_approval_mode="approve"', overrides)
            self.assertIn('approval_policy="never"', overrides)
            self.assertIn('sandbox_mode="read-only"', overrides)
            self.assertNotIn('--dangerously-bypass-approvals-and-sandbox', args)
        self.assertEqual(list(self.folder.glob('codex-*.txt')), [])

    def test_switching_cli_starts_a_new_conversation(self):
        self.send({'text': 'First'})
        with override_settings(GRAVEWRIGHT_ASSISTANT_CLI=('codex',)):
            state = self.client.get(self.url).json()
            self.assertEqual(state['messages'], [])
            self.send({'text': 'Second'})
        self.assertEqual(self.calls()[1]['args'][:2], ['exec', '--json'])

    def test_cli_failure_is_shown_without_noise_and_the_token_is_revoked(self):
        with patch.dict('os.environ', {'FAKE_CLI_MODE': 'fail'}):
            state = self.send({'text': 'Create a quest'}).json()
        error = state['messages'][-1]
        self.assertEqual(error['role'], 'error')
        self.assertIn('Not logged in', error['text'])
        self.assertNotIn('WARNING', error['text'])
        self.assertFalse(McpToken.objects.filter(revoked_at=None).exclude(pk=self.token.pk).exists())
        self.assertEqual(AssistantSession.objects.get().session_id, '')

    def test_slow_runs_are_stopped(self):
        with patch.dict('os.environ', {'FAKE_CLI_MODE': 'slow'}), \
                override_settings(GRAVEWRIGHT_ASSISTANT_TIMEOUT_SECONDS=1):
            state = self.send({'text': 'Create a quest'}).json()
        self.assertIn('took too long', state['messages'][-1]['text'])

    def test_missing_cli_is_explained(self):
        with patch('gravewright.assistant.cli.program', side_effect=cli.AssistantError('The claude command was not found.')):
            state = self.send({'text': 'Create a quest'}).json()
        self.assertIn('not found', state['messages'][-1]['text'])

    def test_one_run_at_a_time_reset_and_validation(self):
        chat.RUNNING.add((str(self.campaign.pk), str(self.gm.pk)))
        self.addCleanup(chat.RUNNING.clear)
        self.assertEqual(self.send({'text': 'Again'}).status_code, 409)
        self.assertTrue(self.client.get(self.url).json()['busy'])
        chat.RUNNING.clear()
        for body in ({'text': ''}, {'text': 'x' * 8001}, {'other': 1}):
            self.assertEqual(self.send(body).status_code, 400)
        self.send({'text': 'Hello'})
        state = self.send({'reset': True}).json()
        self.assertEqual(state['messages'], [])
        self.send({'text': 'After reset'})
        self.assertNotIn('--resume', self.calls()[-1]['args'])

    def test_csrf_is_required(self):
        from django.test import Client
        strict = Client(enforce_csrf_checks=True)
        strict.force_login(self.gm)
        response = strict.post(self.url, data='{"text": "x"}', content_type='application/json')
        self.assertEqual(response.status_code, 403)

    def test_only_the_gm_sees_the_dock_button(self):
        page = self.client.get(f'/game/{self.campaign.pk}')
        self.assertContains(page, 'data-open-assistant')
        self.assertContains(page, 'gravewright_assistant/assistant.js')
        self.client.force_login(self.player)
        self.assertNotContains(self.client.get(f'/game/{self.campaign.pk}'), 'data-open-assistant')
        self.client.force_login(self.gm)
        with override_settings(GRAVEWRIGHT_ASSISTANT_CLI=()):
            self.assertNotContains(self.client.get(f'/game/{self.campaign.pk}'), 'data-open-assistant')


class ModelChoiceTests(ChatBase, TestCase):
    def setUp(self):
        super().setUp()
        both = override_settings(GRAVEWRIGHT_ASSISTANT_CLI=('claude', 'codex'))
        both.enable()
        self.addCleanup(both.disable)

    def test_choices_list_both_clis_and_their_models(self):
        state = self.client.get(self.url).json()
        self.assertEqual([choice['id'] for choice in state['choices']],
                         ['claude:', 'claude:opus', 'claude:sonnet', 'claude:haiku', 'claude:fable',
                          'codex:', 'codex:gpt-test'])
        self.assertEqual(state['choice'], 'claude:')

    def test_chosen_model_is_passed_and_kept_within_one_cli(self):
        self.send({'text': 'First', 'choice': 'claude:opus'})
        self.send({'text': 'Second', 'choice': 'claude:sonnet'})
        first, second = (call['args'] for call in self.calls())
        self.assertEqual(first[first.index('--model') + 1], 'opus')
        self.assertEqual(second[second.index('--model') + 1], 'sonnet')
        self.assertEqual(second[second.index('--resume') + 1], 'claude-session-1')
        self.assertEqual(self.client.get(self.url).json()['choice'], 'claude:sonnet')

    def test_switching_cli_starts_over_and_unknown_choices_are_refused(self):
        self.send({'text': 'First', 'choice': 'claude:'})
        state = self.send({'text': 'Second', 'choice': 'codex:'}).json()
        self.assertEqual([m['text'] for m in state['messages']], ['Second', 'Codex finished the quest.'])
        self.assertNotIn('--model', self.calls()[0]['args'])
        self.assertNotIn('-m', self.calls()[1]['args'])
        self.assertEqual(self.send({'text': 'x', 'choice': 'claude:gpt-5'}).status_code, 400)
        self.assertEqual(self.send({'text': 'x', 'choice': 'gemini:'}).status_code, 400)
