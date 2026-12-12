"""Install attributed asset packs through a dedicated Map Builder modal."""
from __future__ import annotations

import map_builder_blueprints as harness
from map_builder import builder_manage_assets, MEASURE, change_locale
from map_builder_reference import wait_ready
from map_builder_asset_removal import BuilderReview
from map_builder_dungeons import texture


def check_browser(base, seed, output, executable):
    from playwright.sync_api import expect, sync_playwright
    errors, records = [], []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(**({'executable_path': str(executable)} if executable else {}))
        context = browser.new_context(base_url=base, viewport={'width': 1440, 'height': 900})
        context.add_cookies([{**seed['sessions']['gm'], 'url': base}])
        page = context.new_page()
        page.on('pageerror', lambda error: errors.append(str(error)))
        review = BuilderReview(page, seed['campaign'])
        modal = page.locator('[data-builder-included-modal]')
        trigger = page.locator('[data-builder-included-packs]')

        def open_packs(pack=None):
            builder_manage_assets(page)
            trigger.click()
            expect(modal).to_be_visible()
            if pack:
                modal.locator('[data-builder-included-select]').select_option(pack)
            return modal

        def install():
            modal.locator('[data-builder-included-submit]').click()
            expect(modal.locator('form')).to_have_attribute('aria-busy', 'false', timeout=120000)
            expect(modal.locator('[data-builder-included-submit]')).to_be_disabled()
            expect(modal.locator('[role=alert]')).to_be_hidden()

        def screenshot(filename):
            # Lazy images may be in view before the browser has fetched/decoded
            # them. Assert actual artwork, including the scroll body's clipping.
            visible_images = """() => {
              const modal=document.querySelector('[data-builder-included-modal]');
              const clip=modal.querySelector('.table-form-modal__body').getBoundingClientRect();
              return [...modal.querySelectorAll('[data-builder-included-preview] img,[data-builder-included-detail] img')]
                .filter(image=>{const box=image.getBoundingClientRect();
                  return box.width>0&&box.height>0&&box.bottom>Math.max(0,clip.top)
                    &&box.top<Math.min(innerHeight,clip.bottom)&&box.right>0&&box.left<innerWidth;});
            }"""
            page.wait_for_function("() => { const images=(" + visible_images + ")(); return images.length>0&&images.every(image=>image.complete&&image.naturalWidth>0); }")
            decoded = page.evaluate("async () => { const images=(" + visible_images + ")(); await Promise.all(images.map(image=>image.decode())); "
                                    "await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))); "
                                    "return images.map(image=>({url:image.currentSrc,width:image.naturalWidth,height:image.naturalHeight})); }")
            assert decoded and all(image['width'] > 0 and image['height'] > 0 for image in decoded), decoded
            page.screenshot(path=str(output / filename))

        try:
            page.goto(review.builder); wait_ready(page)
            builder_manage_assets(page)
            imported_button = page.locator('[data-builder-import]')
            expect(trigger).to_have_text('Install included packs')
            imported_box, included_box = imported_button.bounding_box(), trigger.bounding_box()
            assert included_box['y'] >= imported_box['y'] + imported_box['height'], (imported_box, included_box)
            # Ordinary importing remains a file-upload modal with no pack selector.
            imported_button.click()
            ordinary = page.locator('[data-builder-import-modal]')
            expect(ordinary.locator('[data-builder-import-source]')).to_have_count(0)
            ordinary.locator('[data-builder-upload]').set_input_files({
                'name': 'Synthetic manual floor.png', 'mimeType': 'image/png', 'buffer': texture()})
            ordinary.locator('[data-builder-import-role]').select_option('floor')
            ordinary.locator('[data-builder-import-submit]').click()
            expect(ordinary).to_have_count(0)
            assert len(review.save()['document']['assets']) == 1
            records.append({'case': 'separate-button-below-import-and-original-file-upload'})

            packs = page.evaluate("""async () => (await import('/static/gravewright_maps/builder/bundled-assets.js')).bundledAssetPacks""")
            floor_pack = next(pack for pack in packs if pack['id'] == 'scribble-dungeons-floors')
            open_packs(floor_pack['id'])
            source = modal.locator('[data-builder-included-select]')
            expect(modal.locator('[data-builder-upload]')).to_have_count(0)
            expect(modal.locator('[data-builder-included-pack]')).to_contain_text('7 images')
            expect(modal.locator('[data-builder-included-pack]')).to_contain_text('Kenney')
            expect(modal.locator('[data-builder-included-preview] img')).to_have_count(7)
            modal.locator('[data-builder-included-image]').first.click()
            expect(modal.locator('[data-builder-included-detail]')).to_be_visible()
            expect(modal.locator('[data-builder-included-detail] figcaption')).to_contain_text(floor_pack['assets'][0]['name'])
            credits = modal.get_by_role('link', name='View asset credits')
            response = page.request.get(credits.get_attribute('href'))
            assert response.ok and 'CC0-1.0' in response.text()
            assert 'CC BY-SA' in response.text() or 'CC-BY-SA' in response.text()
            screenshot('included-image-inspection.png')
            modal.locator('[data-builder-included-hide-preview]').click()
            screenshot('included-pack-desktop.png')
            # Search spans all included packs; type filters respect mixed entries.
            search = modal.locator('[data-builder-included-search]')
            search.fill('no-such-synthetic-image-742')
            expect(source).to_be_disabled()
            expect(modal.locator('[data-builder-included-submit]')).to_be_disabled()
            expect(modal.locator('[role=status]')).to_contain_text('No matching images.')
            modal.locator('[data-builder-included-filters] summary').click()
            modal.locator('[data-builder-included-clear]').click()
            largest = max(packs, key=lambda pack: len(pack['assets']))
            source.select_option(largest['id'])
            expect(modal.locator('[data-builder-included-image]')).to_have_count(min(24, len(largest['assets'])))
            if len(largest['assets']) > 24:
                modal.locator('[data-builder-included-more]').click()
                expect(modal.locator('[data-builder-included-image]')).to_have_count(min(48, len(largest['assets'])))
            modal.locator('[data-builder-included-collection]').select_option(floor_pack['collection'])
            modal.locator('[data-builder-included-type]').select_option('floor')
            search.fill(floor_pack['assets'][0]['name'])
            expect(source.locator(f'option[value="{floor_pack["id"]}"]')).to_have_count(1)
            expect(modal.locator('[data-builder-included-preview] small')).to_have_text(['Floor'] * modal.locator('[data-builder-included-image]').count())
            modal.locator('[data-builder-included-clear]').click()
            modal.locator('[data-builder-included-filters] summary').click()
            source.select_option(floor_pack['id'])
            records.append({'case': 'catalog-search-collection-type-empty-state-large-previews-and-pagination',
                            'catalogImages': sum(len(pack['assets']) for pack in packs)})
            # A retry reuses successful uploads even after closing and reopening.
            uploaded = []

            def intercept(route):
                uploaded.append(route.request.url)
                if len(uploaded) == 2:
                    route.fulfill(status=400, content_type='application/json', body='{"error":"Synthetic upload interrupted"}')
                else:
                    route.continue_()

            page.route('**/library/upload', intercept)
            modal.locator('[data-builder-included-submit]').click()
            expect(modal.locator('[role=alert]')).to_contain_text('Imported images: 1.')
            expect(modal.locator('[data-builder-included-submit]')).to_have_text('Retry installation')
            expect(modal.locator('[data-builder-included-progress]')).to_have_attribute('value', '1')
            expect(source).to_be_enabled()
            modal.locator('[data-builder-included-cancel]').click()
            open_packs(floor_pack['id']); install()
            page.unroute('**/library/upload', intercept)
            assert len(uploaded) == 8, uploaded  # seven images and one failed attempt
            expect(modal.locator('[role=status]')).to_have_text('Installed 7 images in this project.')
            modal.locator('[data-builder-included-library]').click()
            expect(modal).to_have_count(0)
            expect(page.locator('[data-builder-collection-filter]')).to_have_value(floor_pack['collection'])
            page.locator('[data-builder-search]').fill(floor_pack['assets'][0]['name'] + ' Kenney')
            expect(page.locator('[data-builder-asset-count]')).to_contain_text('matching images')
            expect(page.locator('[data-builder-assets] [data-asset-id]').first).to_be_visible()
            page.locator('[data-builder-search]').fill('')
            project = review.save()
            assert len(project['document']['assets']) == 8
            floors = [asset for asset in project['document']['assets'] if asset.get('collection') == 'Kenney · Scribble Dungeons']
            assert len(floors) == 7 and all(asset['role'] == 'floor' for asset in floors)
            open_packs(floor_pack['id'])
            expect(modal.locator('[data-builder-included-submit]')).to_be_disabled()
            expect(modal.locator('[role=status]')).to_have_text('This pack is already installed in this project.')
            modal.locator('[data-builder-included-cancel]').click()
            library = page.request.get(review.api).json()['assets']
            assert len(library) == 8, library
            records.append({'case': 'pack-partial-failure-reopen-retry-no-duplicates-and-installed-state'})

            # Mixed packs retain the floor/object/door roles declared for each image.
            mixed = min((pack for pack in packs if len({asset.get('role', pack.get('role')) for asset in pack['assets']}) > 1),
                        key=lambda pack: len(pack['assets']))
            open_packs(mixed['id']); install()
            modal.locator('[data-builder-included-cancel]').click()
            project = review.save()
            mixed_assets = [asset for asset in project['document']['assets'] if asset.get('collection') == mixed['collection']]
            expected = {asset['name']: asset.get('role', mixed['role']) for asset in mixed['assets']}
            assert {asset['name']: asset['role'] for asset in mixed_assets} == expected
            page.reload(); wait_ready(page)
            assert review.project(project['id'])['document']['assets'] == project['document']['assets']
            records.append({'case': 'mixed-image-roles-install-save-and-reload', 'pack': mixed['id'], 'images': len(mixed_assets)})

            # Newly curated JPEG surfaces and attributed overhead objects pass
            # through the real uploader and retain their project classification.
            for pack_id in ['polyhaven-textures', 'ambientcg-textures', 'warlock-trunks']:
                selected = next(pack for pack in packs if pack['id'] == pack_id)
                if pack_id == 'warlock-trunks':
                    page.set_viewport_size({'width': 320, 'height': 844})
                open_packs(pack_id)
                expect(modal.locator('[data-builder-included-pack]')).to_contain_text(selected['author'])
                expect(modal.locator('[data-builder-included-pack]')).to_contain_text(selected['license'])
                metrics = modal.evaluate(MEASURE)
                assert not metrics['tiny'] and not metrics['overflow'], (pack_id, metrics)
                screenshot(f'included-{pack_id}.png')
                install()
                modal.locator('[data-builder-included-cancel]').click()
                project = review.save()
                installed = [asset for asset in project['document']['assets'] if asset.get('collection') == selected['collection']]
                assert {asset['name']: asset['role'] for asset in installed} == {
                    asset['name']: asset.get('role', selected['role']) for asset in selected['assets']}
                records.append({'case': 'new-overhead-pack-install-and-save', 'pack': pack_id, 'images': len(installed)})
            page.set_viewport_size({'width': 1440, 'height': 900})
            page.reload(); wait_ready(page)
            assert review.project(project['id'])['document']['assets'] == project['document']['assets']
            open_packs('kenney-pirate-objects')
            screenshot('included-kenney-pirate-objects.png')
            modal.locator('[data-builder-included-cancel]').click()

            sharealike = next(pack for pack in packs if pack['license'].startswith('CC-BY-SA') or pack['license'].startswith('CC BY-SA'))
            for locale in ['en', 'pt-BR', 'es']:
                change_locale(page, locale, seed['campaign'])
                page.reload(); wait_ready(page)
                page.set_viewport_size({'width': 320, 'height': 844})
                expected_title = {'en': 'Install included packs', 'pt-BR': 'Instalar pacotes incluídos', 'es': 'Instalar paquetes incluidos'}[locale]
                expect(trigger).to_have_text(expected_title)
                open_packs(sharealike['id'])
                expect(modal.locator('#builder-included-title')).to_have_text(expected_title)
                expect(modal.locator('[data-builder-included-pack]')).to_contain_text(sharealike['author'])
                expect(modal.locator('[data-builder-included-pack]')).to_contain_text(sharealike['license'])
                expect(modal.locator('[data-builder-included-source]')).to_have_attribute('href', sharealike['source'])
                expect(modal.locator('[data-builder-included-image]').first).to_be_in_viewport()
                translated = {
                    'en': ('Search by image, pack or artist', 'Collection and type filters', 'Inspect image:',
                           'Installation progress', 'Retry installation', 'Installation interrupted. Your installed images are kept.'),
                    'pt-BR': ('Buscar por imagem, pacote ou artista', 'Filtros de coleção e tipo', 'Examinar imagem:',
                              'Progresso da instalação', 'Tentar instalar novamente', 'Instalação interrompida. Suas imagens instaladas foram mantidas.'),
                    'es': ('Buscar por imagen, paquete o artista', 'Filtros de colección y tipo', 'Examinar imagen:',
                           'Progreso de la instalación', 'Reintentar instalación', 'Instalación interrumpida. Tus imágenes instaladas se conservan.'),
                }[locale]
                expect(modal.locator('[data-builder-included-search]')).to_have_attribute('placeholder', translated[0])
                expect(modal.locator('[data-builder-included-filters] summary')).to_have_text(translated[1])
                assert modal.locator('[data-builder-included-image]').first.get_attribute('aria-label').startswith(translated[2])
                expect(modal.locator('[data-builder-included-progress]')).to_have_attribute('aria-label', translated[3])
                metrics = modal.evaluate(MEASURE)
                assert not metrics['tiny'] and not metrics['overflow'], (locale, metrics)
                screenshot(f'included-pack-{locale}-mobile.png')
                def unavailable(route):
                    route.abort('failed')
                page.route('**/library/upload', unavailable)
                modal.locator('[data-builder-included-submit]').click()
                expect(modal.locator('[data-builder-included-submit]')).to_have_text(translated[4])
                expect(modal.locator('[role=status]')).to_have_text(translated[5])
                expect(modal.locator('[role=alert]')).to_be_visible()
                page.unroute('**/library/upload', unavailable)
                modal.locator('[data-builder-included-cancel]').click()
                records.append({'case': f'{locale}-mobile-sharealike-preview-translator-labels-accessibility-and-retry'})
        except Exception:
            page.screenshot(path=str(output / 'failure.png'), full_page=True)
            raise
        finally:
            context.close(); browser.close()
    assert not errors, errors
    return {'passed': True, 'cases': records, 'pageErrors': errors,
            'assets': 'Bundled attributed artwork and one synthetic floor in a disposable campaign.'}


if __name__ == '__main__':
    harness.check_browser = check_browser
    harness.main()
