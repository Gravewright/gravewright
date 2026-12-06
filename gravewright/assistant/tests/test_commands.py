"""The operator command that issues, lists and revokes GM MCP tokens."""

from io import StringIO

from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings

from gravewright.accounts.models import User
from gravewright.assistant import tokens
from gravewright.assistant.models import McpToken
from gravewright.campaigns.models import Membership

from . import CampaignFixture


def run(*args):
    out, err = StringIO(), StringIO()
    call_command('mcp_token', *args, stdout=out, stderr=err)
    return out.getvalue(), err.getvalue()


class TokenCommandTests(CampaignFixture, TestCase):
    def test_create_shows_the_token_once_and_stores_only_a_digest(self):
        out, err = run('create', '--campaign', 'shadows of vael', '--name', 'Claude Code', '--days', '30')
        raw = next(line for line in out.splitlines() if line.startswith(tokens.PREFIX))
        grant = tokens.authenticate(raw)
        self.assertEqual((grant.campaign_id, grant.user_id), (self.campaign.pk, self.gm.pk))
        row = McpToken.objects.get(pk=grant.token_id)
        self.assertEqual(row.name, 'Claude Code')
        self.assertNotIn(raw, (row.digest, row.prefix, row.name))
        self.assertIn('http://127.0.0.1:3000/mcp', out)
        self.assertEqual(err, '')
        listed, _ = run('list')
        self.assertIn(row.prefix, listed)
        self.assertIn('active', listed)
        self.assertNotIn(raw, listed)

    def test_create_warns_when_the_endpoint_is_disabled(self):
        with override_settings(GRAVEWRIGHT_MCP_ENABLED=False):
            _, err = run('create', '--campaign', str(self.campaign.pk))
        self.assertIn('GRAVEWRIGHT_MCP_ENABLED', err)

    def test_only_gms_receive_tokens(self):
        with self.assertRaisesMessage(CommandError, 'not an active GM'):
            run('create', '--campaign', str(self.campaign.pk), '--user', self.player.email)
        co_gm = User.objects.create_user(email='co-gm@example.test', password='a-long-password', name='Co GM')
        Membership.objects.create(campaign=self.campaign, user=co_gm, role='gm')
        with self.assertRaisesMessage(CommandError, '--user'):
            run('create', '--campaign', str(self.campaign.pk))
        out, _ = run('create', '--campaign', str(self.campaign.pk), '--user', 'CO-GM@example.test')
        self.assertIn('co-gm@example.test', out)
        for days in ('0', '366'):
            with self.subTest(days=days), self.assertRaises(CommandError):
                run('create', '--campaign', str(self.campaign.pk), '--user', self.gm.email, '--days', days)
        with self.assertRaisesMessage(CommandError, 'Campaign not found'):
            run('create', '--campaign', 'No such campaign')

    def test_revoke_by_prefix(self):
        run('revoke', self.token.prefix)
        with self.assertRaises(tokens.TokenError):
            tokens.authenticate(self.raw)
        listed, _ = run('list', '--campaign', str(self.campaign.pk))
        self.assertIn('revoked', listed)
        with self.assertRaisesMessage(CommandError, 'No active token'):
            run('revoke', self.token.prefix)
