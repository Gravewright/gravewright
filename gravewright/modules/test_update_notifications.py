"""Notifications reuse verified catalogs and never install available releases."""
import json
import time
from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase, override_settings

from .models import Package
from .packages import ModuleFailure
from . import test_marketplace
from .update_notifications import CACHE_SECONDS, notification


class PackageUpdateNotificationTests(TestCase):
    setUp = test_marketplace.MarketplaceTests.setUp
    release = test_marketplace.MarketplaceTests.release

    def install_row(self, module_id='publisher.test', version='1.0.0', kind='module'):
        return Package.objects.create(
            module_id=module_id, version=version, digest='a' * 64, record={},
            manifest={'name': 'Installed package', **({'system': {}} if kind == 'system' else {})},
        )

    def test_only_newer_compatible_installed_packages_are_reported(self):
        self.install_row()
        rows = [self.release(version=version)[0] for version in ('0.9.0', '1.0.0', '1.2.0', '1.10.0')]
        rows += [self.release(version='9.0.0', sdk='>=9.0.0 <10.0.0')[0],
                 self.release(version='8.0.0', status='revoked')[0],
                 self.release(id='other.package', version='5.0.0')[0]]
        with patch('gravewright.modules.marketplace.download', return_value=json.dumps(rows).encode()) as fetch:
            result = notification()
            self.assertEqual(result['status'], 'available')
            self.assertEqual(result['updates'], [{
                'id': 'publisher.test', 'name': 'Installed package', 'type': 'module',
                'currentVersion': '1.0.0', 'availableVersion': '1.10.0',
            }])
            self.assertEqual(notification(), result)
            fetch.assert_called_once()
        self.assertEqual(Package.objects.get().version, '1.0.0')

    def test_systems_and_type_changes(self):
        self.install_row(kind='system')
        for kind, expected in [('module', 'current'), ('system', 'available')]:
            cache.clear()
            record, _ = self.release(version='2.0.0', type=kind)
            with patch('gravewright.modules.update_notifications.catalog', return_value=[record]):
                result = notification()
                self.assertEqual(result['status'], expected)
                if result['updates']:
                    self.assertEqual(result['updates'][0]['type'], 'system')

    def test_cached_catalog_recompares_installation_and_removal(self):
        row = self.install_row()
        record, _ = self.release(version='2.0.0')
        with patch('gravewright.modules.update_notifications.catalog', return_value=[record]) as catalog:
            self.assertEqual(notification()['status'], 'available')
            row.version = '2.0.0'
            row.save()
            self.assertEqual(notification()['status'], 'current')
            row.delete()
            self.assertEqual(notification()['status'], 'current')
            catalog.assert_called_once()

    def test_failure_is_cached_and_retry_after_expiry(self):
        self.install_row()
        with patch('gravewright.modules.update_notifications.catalog', side_effect=ModuleFailure('unavailable')) as catalog:
            self.assertEqual(notification(), {'status': 'failed', 'updates': []})
            self.assertEqual(notification()['status'], 'failed')
            catalog.assert_called_once()
            with patch('time.time', return_value=time.time() + CACHE_SECONDS + 1):
                self.assertEqual(notification()['status'], 'failed')
            self.assertEqual(catalog.call_count, 2)

    def test_empty_installation_and_missing_marketplace_do_not_fetch(self):
        with patch('gravewright.modules.update_notifications.catalog') as catalog:
            self.assertEqual(notification()['status'], 'current')
            self.install_row()
            with override_settings(GRAVEWRIGHT_MARKETPLACE_URL=''):
                self.assertEqual(notification()['status'], 'unconfigured')
            catalog.assert_not_called()

    def test_simultaneous_check_observes_lease(self):
        self.install_row()
        def discover(engine):
            self.assertEqual(notification(), {'status': 'checking', 'updates': []})
            return []
        with patch('gravewright.modules.update_notifications.catalog', side_effect=discover) as catalog:
            self.assertEqual(notification()['status'], 'current')
            catalog.assert_called_once()

    def test_endpoint_keeps_module_results_when_core_discovery_fails(self):
        self.install_row()
        record, _ = self.release(version='2.0.0')
        with patch('gravewright.administration.views.CoreUpdateService') as core, patch(
                'gravewright.modules.update_notifications.catalog', return_value=[record]):
            core.return_value.notification.return_value = {'status': 'failed', 'available': False}
            result = self.client.post('/api/admin/updates/notification')
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json()['packages']['status'], 'available')
        self.assertEqual(result['Cache-Control'], 'no-store')

    def test_invalid_catalog_cannot_produce_partial_alerts(self):
        self.install_row()
        valid, _ = self.release(version='2.0.0')
        invalid, _ = self.release(version='3.0.0')
        invalid['name'] = 'Changed after signing'
        with patch('gravewright.modules.marketplace.download', return_value=json.dumps([valid, invalid]).encode()) as fetch:
            self.assertEqual(notification(), {'status': 'failed', 'updates': []})
            self.assertEqual(notification()['status'], 'failed')
            fetch.assert_called_once()

    def test_participants_cannot_discover_installed_package_updates(self):
        from gravewright.accounts.models import User

        player = User.objects.create_user(email='player@package-updates.test', name='Player')
        self.client.force_login(player)
        with patch('gravewright.modules.update_notifications.catalog') as catalog:
            response = self.client.post('/api/admin/updates/notification')
            self.assertEqual(response.status_code, 403)
            catalog.assert_not_called()
