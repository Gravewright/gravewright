"""Internal maintenance for committed notifications left by interrupted workers."""
from uuid import UUID

from django.core.management.base import BaseCommand, CommandError

from gravewright.realtime.outbox import recover


class Command(BaseCommand):
    help = 'Retry a bounded pass of committed notification delivery.'

    def add_arguments(self, parser):
        parser.add_argument('--campaign', type=UUID)
        parser.add_argument('--limit', type=int, default=50)
        parser.add_argument('--force', action='store_true', help='Retry exhausted or delayed intents, preserving active leases.')

    def handle(self, *args, **options):
        try:
            delivered = recover(options['campaign'], limit=options['limit'], force=options['force'])
        except ValueError as error:
            raise CommandError(str(error)) from error
        self.stdout.write(f'Delivered {delivered} notifications.')
