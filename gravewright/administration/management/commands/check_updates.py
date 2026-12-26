"""Check for a new release and leave its analysis for the native launcher.

The launcher runs this with or without the VTT running, so both show the
analysis made here, from the same installed packages.
"""

from django.core.management.base import BaseCommand

from gravewright.administration.automatic_updates import impact
from gravewright.administration.updates import CoreUpdateService


class Command(BaseCommand):
    help = 'Check for a new release and what it would do to the installed packages.'

    def handle(self, *args, **options):
        result = CoreUpdateService().check()
        impact(marketplace=True)
        self.stdout.write(result['status'])
