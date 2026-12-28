"""A shared PDF is the GM's until a sheet that the player may read is drawn with it."""
from types import SimpleNamespace
import uuid

from django.core.files.base import ContentFile
from django.test import Client, TestCase, override_settings

from gravewright.actors import services
from gravewright.actors.models import Asset
from gravewright.maps.services import MapError
from gravewright.modules.operations import invoke
from gravewright.modules.packages import ModuleFailure
from gravewright.pdf_system.schema import normalize
from gravewright.table import resource_links
from gravewright.table.tests import test_modules as fixtures
from gravewright.tokens.models import Token


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class SharedAssetTests(TestCase):
    base_setup = fixtures.TableModuleTests.setUp

    def setUp(self):
        self.base_setup()
        self.sheet, self.adventure = self.pdf('Blank sheet.pdf'), self.pdf('Adventure.pdf')
        self.use(self.actor, self.sheet)

    def pdf(self, name):
        asset = Asset(campaign=self.campaign, kind='pdf', name=name)
        asset.file.save('synthetic.pdf', ContentFile(b'%PDF-synthetic'))
        asset.save()
        return asset

    def use(self, actor, asset, permissions=None):
        actor.data = normalize({'pdf': {'asset': str(asset.pk)}})
        actor.permissions = {str(self.player.pk): 'owner'} if permissions is None else permissions
        actor.save()

    def known(self, user):
        """What every listing tells, and what every address delivers."""
        client = Client()
        client.force_login(user)
        request = SimpleNamespace(user=user)
        listings = [{row['id'] for row in services.state(self.campaign.pk, user.pk)['templates']},
                    {row['id'] for row in invoke(request, self.campaign.pk, None, 'asset.list', {})['items']},
                    {row['id'] for row in resource_links.catalog(
                        self.campaign.memberships.get(user=user), kinds=['actor-asset'])['resources']}]
        files, downloads = set(), set()
        for asset in (self.sheet, self.adventure):
            response = client.get(f'/game/actors/asset/{asset.pk}')
            if response.status_code == 200:
                self.assertEqual(b''.join(response.streaming_content), b'%PDF-synthetic')
                files.add(str(asset.pk))
            try:
                invoke(request, self.campaign.pk, None, 'asset.download', {'id': str(asset.pk)}).file_to_stream.close()
                downloads.add(str(asset.pk))
            except ModuleFailure:
                pass
        for other in (*listings, files, downloads):
            self.assertEqual(other, listings[0])
        return listings[0]

    def test_a_player_knows_only_the_pdf_of_a_readable_sheet(self):
        self.assertEqual(self.known(self.player), {str(self.sheet.pk)})
        self.assertEqual(self.known(self.gm), {str(self.sheet.pk), str(self.adventure.pk)})

    def test_losing_the_sheet_closes_its_pdf(self):
        self.use(self.actor, self.sheet, {str(self.player.pk): 'limited'})
        self.assertEqual(self.known(self.player), set())

    def test_an_unlinked_token_opens_the_pdf_of_its_own_sheet(self):
        Token.objects.create(scene=self.scene, actor=self.actor, linked=False,
                             snapshot=normalize({'pdf': {'asset': str(self.adventure.pk)}}))
        self.assertEqual(self.known(self.player), {str(self.sheet.pk), str(self.adventure.pk)})

    def test_a_player_cannot_open_a_pdf_by_naming_it_in_their_sheet(self):
        self.actor.refresh_from_db()

        def save(user, asset):
            self.actor.refresh_from_db()
            data = {**self.actor.data, 'pdf': {**self.actor.data['pdf'], 'asset': str(asset.pk)}}
            return services.command(self.campaign.pk, user.pk, 'sheet.save', {
                'actorId': str(self.actor.pk), 'version': self.actor.version, 'name': self.actor.name,
                'sheetVersion': self.actor.sheet_version, 'data': data}, uuid.uuid4())
        with self.assertRaisesMessage(MapError, 'File not found.'):
            save(self.player, self.adventure)
        save(self.player, self.sheet)
        save(self.gm, self.adventure)
        self.assertEqual(self.known(self.player), {str(self.adventure.pk)})
