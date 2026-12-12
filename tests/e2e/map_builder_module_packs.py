"""Install an image-only ZIP, import its art and generate editable scene images."""
from io import BytesIO
import json
from zipfile import ZipFile
from PIL import Image
from playwright.sync_api import expect, sync_playwright
import map_builder_blueprints as harness
from map_builder import builder_manage_assets, builder_category, builder_workspace, change_locale
from map_builder_asset_removal import BuilderReview
from map_builder_reference import wait_ready


def artwork_package():
    manifest = {'id': 'example.builder-art', 'name': 'Synthetic overhead image module',
        'version': '1.0.0', 'sdk': {'requires': '>=1.0.0 <2.0.0', 'tested': '1.0.0'},
        'description': 'Disposable top-down test artwork', 'author': 'Synthetic Test Artist',
        'license': 'CC0-1.0', 'mapBuilder': {'packs': ['packs/garden.json']}}
    pack = {'id': 'garden', 'name': 'Synthetic garden with a long descriptive catalog name',
        'author': 'Synthetic Test Artist with a long credit for responsive layout checks',
        'license': 'CC0-1.0', 'perspective': 'top-down', 'source': 'https://example.test/art',
        'assets': [{'id': role, 'name': role.title(), 'role': role, 'file': f'art/{role}.png',
                    'collection': 'Synthetic garden'} for role in ('floor', 'wall', 'door', 'decoration')]}
    archive = BytesIO()
    with ZipFile(archive, 'w') as out:
        out.writestr('manifest.json', json.dumps(manifest))
        out.writestr('packs/garden.json', json.dumps(pack))
        out.writestr('LICENSE.txt', 'Synthetic test artwork dedicated to the public domain under CC0-1.0.')
        for row in pack['assets']:
            image = BytesIO(); Image.new('RGB', (32, 32), '#62904a').save(image, 'PNG')
            out.writestr(row['file'], image.getvalue())
    return archive.getvalue()


def check_browser(base, seed, output, executable):
    errors, dialogs = [], []
    campaign = seed['campaign']
    with sync_playwright() as pw:
        browser = pw.chromium.launch(**({'executable_path': str(executable)} if executable else {}))
        context = browser.new_context(base_url=base, viewport={'width': 1440, 'height': 900})
        context.add_cookies([{**seed['sessions']['gm'], 'url': base}])
        page = context.new_page()
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.on('dialog', lambda dialog: (dialogs.append(dialog.message), dialog.dismiss()))
        page.goto(f'{base}/game/{campaign}/map-builder'); wait_ready(page)
        csrf = page.request.get('/__gravewright/csrf').json()
        headers = {csrf['header']: csrf['token']}
        archive = artwork_package()
        response = page.request.post('/api/module-packages/install-local', headers=headers,
            multipart={'kind': 'module', 'file': {'name': 'builder-art.zip', 'mimeType': 'application/zip', 'buffer': archive}})
        assert response.ok, response.text()
        state = page.request.get(f'/api/tables/{campaign}/modules').json()
        response = page.request.post(f'/api/tables/{campaign}/modules', headers=headers,
            data={'modules': {'example.builder-art': '1.0.0'}, 'replacements': {}, 'expectedRevision': state['moduleSetRevision']})
        assert response.ok, response.text()
        builder_manage_assets(page)
        page.locator('[data-builder-module-packs]').click()
        modal = page.locator('[data-builder-module-packs-modal]')
        expect(modal.locator('[data-builder-module-pack-select] option')).to_have_count(1)
        expect(modal.locator('[data-builder-module-pack-credit]')).to_contain_text('Synthetic Test Artist')
        page.screenshot(path=str(output/'module-pack-1440.png'))
        modal.locator('[data-builder-module-pack-submit]').click()
        expect(modal.locator('[role=status]')).to_contain_text('Installed 4 images', timeout=30_000)
        modal.locator('[data-builder-module-pack-close]').first.click()
        review = BuilderReview(page, campaign)
        saved = review.save()
        assert {x['role'] for x in saved['document']['assets']} == {'floor', 'wall', 'door', 'decoration'}
        catalog = page.request.get(review.api).json()
        imported = [x for x in catalog['assets'] if x.get('builder', {}).get('pack', {}).get('moduleId') == 'example.builder-art']
        assert len(imported) == 4, imported
        assert all(x['builder']['pack']['license'] == 'CC0-1.0' for x in imported)
        # A second import reuses files and does not duplicate classifications.
        builder_manage_assets(page)
        page.locator('[data-builder-module-packs]').click()
        expect(modal.locator('[data-builder-module-pack-select] option')).to_have_count(1)
        modal.locator('[data-builder-module-pack-submit]').click()
        expect(modal.locator('[role=status]')).to_contain_text('Installed 4 images')
        modal.locator('[data-builder-module-pack-close]').first.click()
        assert len(review.save()['document']['assets']) == 4
        # Imported artwork is independent of subsequent module activation.
        state = page.request.get(f'/api/tables/{campaign}/modules').json()
        response = page.request.post(f'/api/tables/{campaign}/modules', headers=headers,
            data={'modules': {}, 'replacements': {}, 'expectedRevision': state['moduleSetRevision']})
        assert response.ok, response.text()
        builder_manage_assets(page)
        page.locator('[data-builder-module-packs]').click()
        expect(modal.locator('[role=status]')).to_contain_text('No image packs')
        modal.locator('[data-builder-module-pack-close]').first.click()
        for asset in imported:
            assert page.request.get(asset['url']).ok
        builder_category(page, 'decoration')
        decoration = next(x for x in saved['document']['assets'] if x['role'] == 'decoration')
        page.locator(f'[data-asset-id="{decoration["assetId"]}"]').click()
        review.stroke((8, 8), (8, 8))
        expect(page.locator('[data-builder-decorations] [data-object-id]')).to_have_count(1)
        saved = review.save()
        # Generate uses the actual UI and returns the GM to Images.
        page.locator('[data-builder-generate]').click()
        page.wait_for_url(f'**/game/{campaign}?layer=composition', timeout=60_000)
        expect(page.locator('#table-workspace')).to_be_visible()
        assert page.locator('#table-workspace').get_attribute('data-signals').find('composition') >= 0
        # Reactivate to inspect translated pack UI on small screens.
        state = page.request.get(f'/api/tables/{campaign}/modules').json()
        response = page.request.post(f'/api/tables/{campaign}/modules', headers=headers,
            data={'modules': {'example.builder-art': '1.0.0'}, 'replacements': {}, 'expectedRevision': state['moduleSetRevision']})
        assert response.ok, response.text()
        for locale, label in [('pt-BR', 'Instalar pacotes de módulos'), ('es', 'Instalar paquetes de módulos')]:
            change_locale(page, locale, campaign)
            page.goto(f'{base}/game/{campaign}/map-builder?project={saved["id"]}'); wait_ready(page)
            page.set_viewport_size({'width': 320, 'height': 900})
            builder_manage_assets(page)
            page.locator('[data-builder-module-packs]').click()
            expect(modal.locator('[data-builder-module-pack-select] option')).to_have_count(1)
            page.screenshot(path=str(output/f'module-pack-{locale}-320.png'))
            box = modal.bounding_box(); assert box['x'] >= 0 and box['x'] + box['width'] <= 321
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
            modal.locator('[data-builder-module-pack-close]').first.click()
        assert not errors, errors
        assert not dialogs, dialogs
        browser.close()
        return {'cases': ['install-image-only-zip', 'campaign-activation', 'import-four-roles', 'credits',
            'repeat-import', 'disabled-module-keeps-art', 'generate-opens-images', 'localized-mobile'],
            'pageErrors': errors, 'nativeDialogs': dialogs}


if __name__ == '__main__':
    harness.check_browser = check_browser
    harness.main()
