"""Create, list and revoke the GM MCP tokens of this installation."""

from uuid import UUID

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from gravewright.assistant import tokens
from gravewright.assistant.models import McpToken
from gravewright.campaigns.models import Campaign, Membership


def find_campaign(reference):
    """Accept a campaign UUID or its exact name, ignoring case."""
    try:
        row = Campaign.objects.filter(pk=UUID(reference)).first()
    except ValueError:
        rows = list(Campaign.objects.filter(name__iexact=reference.strip())[:2])
        if len(rows) > 1:
            raise CommandError('More than one campaign has that name; use its ID from the game address.')
        row = rows[0] if rows else None
    if row is None:
        raise CommandError('Campaign not found. Use its ID (from /game/<id>) or its exact name.')
    return row


def find_gm(campaign, email):
    gms = Membership.objects.filter(campaign=campaign, role=Membership.Role.GM,
                                    user__is_active=True).select_related('user')
    if email:
        gms = gms.filter(user__email__iexact=email.strip())
    rows = list(gms[:2])
    if not rows:
        raise CommandError('That user is not an active GM of the campaign.' if email
                           else 'The campaign has no active GM.')
    if len(rows) > 1:
        raise CommandError('The campaign has more than one GM; choose one with --user <email>.')
    return rows[0].user


def endpoint_url():
    # Remote clients use the HTTPS address players use (tunnel or proxy) with /mcp.
    return f'http://127.0.0.1:{settings.GRAVEWRIGHT_PORT}/mcp'


class Command(BaseCommand):
    help = 'Manage the bearer tokens that let a campaign GM connect an MCP client.'

    def add_arguments(self, parser):
        actions = parser.add_subparsers(dest='action', required=True)
        create = actions.add_parser('create', help='Issue a token for a campaign GM.')
        create.add_argument('--campaign', required=True, help='Campaign ID or exact name.')
        create.add_argument('--user', default='', help='GM email, required when the campaign has several GMs.')
        create.add_argument('--name', default='', help='A label, for example the client that will use it.')
        create.add_argument('--days', type=int, default=tokens.DEFAULT_DAYS,
                            help=f'Days until it expires, 1 to {tokens.MAX_DAYS} (default {tokens.DEFAULT_DAYS}).')
        listing = actions.add_parser('list', help='List tokens without revealing them.')
        listing.add_argument('--campaign', default='', help='Only tokens of this campaign (ID or exact name).')
        revoke = actions.add_parser('revoke', help='Revoke a token by its prefix or ID.')
        revoke.add_argument('reference', help='The prefix shown by "list", or the token ID.')

    def handle(self, *args, **options):
        getattr(self, options['action'])(options)

    def create(self, options):
        campaign = find_campaign(options['campaign'])
        user = find_gm(campaign, options['user'])
        try:
            row, raw = tokens.issue(campaign.pk, user.pk, name=options['name'], days=options['days'])
        except ValueError as error:
            raise CommandError(str(error)) from None
        self.stdout.write(f'MCP token for "{campaign.name}" (GM {user.email}), prefix {row.prefix}, '
                          f'expires {row.expires_at:%Y-%m-%d}:\n')
        self.stdout.write(raw)
        self.stdout.write(f'\nCopy it now: it is not shown again. Endpoint: {endpoint_url()}')
        if not settings.GRAVEWRIGHT_MCP_ENABLED:
            self.stderr.write('GRAVEWRIGHT_MCP_ENABLED is false: set it to true in .env and restart Gravewright '
                              'before connecting a client.')

    def list(self, options):
        rows = McpToken.objects.select_related('campaign', 'user')
        if options['campaign']:
            rows = rows.filter(campaign=find_campaign(options['campaign']))
        now = timezone.now()
        found = False
        for row in rows:
            found = True
            state = ('revoked' if row.revoked_at else 'expired' if row.expires_at <= now else 'active')
            used = f'{row.last_used_at:%Y-%m-%d %H:%M}' if row.last_used_at else 'never'
            self.stdout.write(f'{row.prefix}  {state:<7}  {row.campaign.name}  {row.user.email}  '
                              f'expires {row.expires_at:%Y-%m-%d}  last used {used}  '
                              f'{row.name or "-"}  id {row.pk}')
        if not found:
            self.stdout.write('No MCP tokens.')

    def revoke(self, options):
        try:
            row = tokens.revoke(options['reference'])
        except ValueError as error:
            raise CommandError(str(error)) from None
        self.stdout.write(f'Revoked token {row.prefix} for "{row.campaign.name}".')
