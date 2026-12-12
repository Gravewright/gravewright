"""Library preferences, material scale and contextual panels in an isolated VTT."""
from __future__ import annotations

from io import BytesIO
import os
import tempfile

from PIL import Image
from playwright.sync_api import expect, sync_playwright

import map_builder_blueprints as harness
from map_builder import MEASURE, builder_category, builder_options, builder_workspace, change_locale
from map_builder_asset_removal import BuilderReview
from map_builder_reference import synthetic_texture, upload_asset, wait_ready


def check_browser(base, seed, output, executable):
    temporary = output / 'tmp'; temporary.mkdir(exist_ok=True)
    for name in ('TEMP', 'TMP', 'TMPDIR'):
        os.environ[name] = str(temporary)
    tempfile.tempdir = str(temporary)
    errors, dialogs, records = [], [], []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(**({'executable_path': str(executable)} if executable else {}))
        context = browser.new_context(base_url=base, viewport={'width': 1440, 'height': 900})
        context.add_cookies([{**seed['sessions']['gm'], 'url': base}])
        page = context.new_page()
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.on('dialog', lambda dialog: (dialogs.append(dialog.message), dialog.dismiss()))
        root = page.locator('[data-map-builder]')
        review = BuilderReview(page, seed['campaign'])
        collection = page.locator('[data-builder-collection-filter]')
        view = page.locator('[data-builder-library-view]')
        sizes = page.locator('[data-builder-thumbnail-size]')
        preview = page.locator('[data-builder-asset-preview]')
        cards = page.locator('[data-builder-assets] [data-asset-id]')
        long_collection = 'Synthetic canopy collection — descrição longa e conteúdo autoral'

        def card(identifier):
            return page.locator(f'[data-builder-assets] [data-asset-id="{identifier}"]')

        def metadata(identifier, role, name, size='', family=None):
            builder_category(page, role)
            collection.select_option(''); view.select_option('all')
            card(identifier).dblclick()
            modal = page.locator('[data-builder-asset-modal]')
            expect(modal).to_be_visible()
            modal.locator('[data-builder-import-collection]').fill(name)
            modal.locator('[data-builder-import-size]').fill(size)
            if family is not None:
                modal.locator('[data-builder-import-family]').fill(family)
            modal.locator('[data-builder-import-submit]').click()
            expect(modal).to_have_count(0)

        def click_map(x, y):
            builder_workspace(page)
            point = page.locator('[data-builder-canvas]').evaluate('''(svg, p) => {
                const q = new DOMPoint(...p).matrixTransform(svg.getScreenCTM()); return [q.x, q.y];
            }''', [x, y])
            page.mouse.click(*point)

        try:
            page.goto(review.builder); wait_ready(page)
            artwork = BytesIO(); Image.new('RGBA', (96, 48), '#668f44').save(artwork, 'PNG')
            first = upload_asset(page, 'decoration', 'Synthetic overhead shrub with a long authored image name.png', artwork.getvalue())['id']
            second = upload_asset(page, 'decoration', 'Synthetic camp prop.png', harness.artwork('#876a4a'))['id']
            floor = upload_asset(page, 'floor', 'Synthetic moss floor.png', synthetic_texture('floor'))['id']
            metadata(first, 'decoration', long_collection, '4')
            metadata(second, 'decoration', 'Synthetic camp collection', '2')
            metadata(floor, 'floor', long_collection)
            project = review.save()
            first_meta = next(a for a in project['document']['assets'] if a['assetId'] == first)
            assert first_meta['defaultSize'] == 4, first_meta
            assert all(a.get('defaultSize') is None for a in project['document']['assets'] if a['assetId'] == floor)

            # Favoriting is independent from choosing/placing artwork.
            builder_category(page, 'decoration'); collection.select_option(''); view.select_option('all')
            tool = root.get_attribute('data-tool')
            favorite = page.locator(f'[data-builder-favorite="{first}"]')
            favorite.click(); expect(favorite).to_have_attribute('aria-pressed', 'true')
            expect(root).to_have_attribute('data-tool', tool)
            view.select_option('favorites'); expect(cards).to_have_count(1); expect(card(first)).to_be_visible()
            page.locator(f'[data-builder-favorite="{first}"]').click()
            expect(cards).to_have_count(0)
            expect(page.locator('[data-builder-assets-empty]')).to_contain_text('No favorite images')
            view.select_option('all'); page.locator(f'[data-builder-favorite="{first}"]').click()
            records.append({'case': 'favorite-toggle-filter-empty-state'})

            card(first).click()
            expect(builder_options(page, '[data-builder-object-size]')).to_have_value('4')
            expect(page.locator('[data-builder-brush=width]')).to_have_value('4')
            expect(page.locator('[data-builder-brush=height]')).to_have_value('2')
            click_map(10, 10)
            placed = review.save()
            assert len(placed['document']['decorations']) == 1
            assert (placed['document']['decorations'][0]['width'], placed['document']['decorations'][0]['height']) == (4, 2)
            metadata(first, 'decoration', long_collection, '6')
            builder_category(page, 'decoration'); card(first).click(); click_map(20, 10)
            placed = review.save()
            assert [(a['width'], a['height']) for a in placed['document']['decorations']] == [(4, 2), (6, 3)]
            records.append({'case': 'project-default-size-preserves-aspect-and-existing-objects'})

            builder_category(page, 'decoration'); collection.select_option(''); view.select_option('recent')
            expect(card(first)).to_be_visible()
            view.select_option('all'); card(second).click(); click_map(30, 10)
            builder_category(page, 'decoration'); view.select_option('recent')
            expect(cards.first).to_have_attribute('data-asset-id', second)
            records.append({'case': 'recent-successful-choices-ordered-first'})

            # A collection remains selected when its category is changed.
            view.select_option('all'); collection.select_option(long_collection)
            expect(card(first)).to_be_visible(); expect(card(second)).to_have_count(0)
            builder_category(page, 'floor'); expect(collection).to_have_value(long_collection); expect(card(floor)).to_be_visible()
            builder_category(page, 'decoration'); expect(collection).to_have_value(long_collection)
            widths = []
            for size in ('small', 'medium', 'large'):
                sizes.select_option(size)
                widths.append(card(first).bounding_box()['width'])
            assert widths[0] < widths[1] < widths[2], widths
            card(first).hover(); expect(preview).to_be_visible()
            expect(preview).to_contain_text('Synthetic overhead shrub')
            page.screenshot(path=str(output / 'library-hover-1440.png'))
            page.keyboard.press('Escape'); expect(preview).to_be_hidden()
            page.mouse.move(5, 5); card(first).focus(); expect(preview).to_be_visible()
            page.keyboard.press('Escape'); expect(preview).to_be_hidden()
            review.save(); page.reload(); wait_ready(page)
            builder_category(page, 'decoration')
            expect(collection).to_have_value(long_collection)
            expect(sizes).to_have_value('large')
            view.select_option('favorites'); expect(card(first)).to_be_visible(); expect(card(second)).to_have_count(0)
            collection.select_option(''); view.select_option('recent'); expect(cards.first).to_have_attribute('data-asset-id', second)
            records.append({'case': 'thumbnail-sizes-hover-keyboard-preview-and-persisted-preferences', 'widths': widths})

            # Procedural choices must not leak images from other collections.
            page.locator('[data-builder-dungeons]').click()
            modal = page.locator('[data-builder-dungeon-modal]')
            expect(modal).to_be_visible()
            modal.locator('[data-builder-dungeon-collection]').select_option(long_collection)
            values = modal.locator('[data-builder-dungeon-material] option').evaluate_all('nodes => nodes.map(n => n.value)')
            assert floor in values and first in values and second not in values, values
            modal.locator('[data-builder-dungeon-collection]').select_option('Synthetic camp collection')
            values = modal.locator('[data-builder-dungeon-material] option').evaluate_all('nodes => nodes.map(n => n.value)')
            assert second in values and floor not in values and first not in values, values
            modal.locator('[data-builder-dungeon-collection]').select_option(long_collection)
            with page.expect_response(lambda response: response.request.method == 'POST' and response.url.endswith('/library/upload')) as uploaded:
                modal.locator('[data-builder-dungeon-upload="floor"]').set_input_files({
                    'name': 'Synthetic procedural collection floor.png', 'mimeType': 'image/png',
                    'buffer': synthetic_texture('floor'),
                })
            assert uploaded.value.ok, uploaded.value.text()
            procedural_floor = uploaded.value.json()['id']
            expect(modal.locator('[data-builder-dungeon-material="floor"]')).to_have_value(procedural_floor)
            modal.locator('[data-builder-dungeon-cancel]').click()
            after_upload = review.save()
            imported = next(a for a in after_upload['document']['assets'] if a['assetId'] == procedural_floor)
            assert imported['collection'] == long_collection, imported
            assert after_upload['document']['floors'] == placed['document']['floors']
            records.append({'case': 'procedural-collection-no-mismatched-image-fallback'})
            records.append({'case': 'procedural-upload-inherits-selected-collection-without-generating'})

            # Family membership spans collections, but its selected pool and
            # preview must respect the active collection and each member's size.
            metadata(first, 'decoration', long_collection, '6', 'Synthetic varied props')
            metadata(second, 'decoration', 'Synthetic camp collection', '2', 'Synthetic varied props')
            for chosen_collection, identifier, initial_size, expected_size, point in (
                (long_collection, first, 6, (12, 6), (20, 20)),
                ('Synthetic camp collection', second, 2, (4, 1), (5, 22)),
            ):
                builder_category(page, 'decoration'); collection.select_option(chosen_collection)
                family_card = page.locator('[data-family-name="Synthetic varied props"]')
                expect(family_card.locator('.map-builder__family-count')).to_have_text('1')
                expect(family_card.locator('img')).to_have_count(1)
                family_card.click()
                size = builder_options(page, '[data-builder-object-size]')
                expect(size).to_have_value(str(initial_size))
                size.fill(str(initial_size * 2)); size.press('Tab')
                count = len(review.save()['document']['decorations'])
                click_map(*point)
                decorations = review.save()['document']['decorations']
                assert len(decorations) == count + 1, decorations
                added = decorations[-1]
                assert added['assetId'] == identifier and (added['width'], added['height']) == expected_size, added
            records.append({'case': 'family-filtered-preview-and-proportional-member-default-sizes'})

            # Essential and advanced settings share state while panels collapse separately.
            builder_category(page, 'decoration'); collection.select_option(''); view.select_option('all'); card(first).click()
            options = builder_options(page, '[data-builder-object-size]')
            expect(options.locator('xpath=ancestor::*[@data-builder-essential-settings]')).to_be_visible()
            advanced = page.locator('[data-builder-advanced-settings]')
            expect(advanced).to_be_visible()
            assert not advanced.evaluate('el => el.open')
            advanced.locator(':scope > summary').click()
            independent_width = builder_options(page, '[data-builder-brush=width]')
            expect(independent_width.locator('xpath=ancestor::*[@data-builder-advanced-settings]')).to_be_visible()
            independent_width.fill('5'); independent_width.press('Tab')
            advanced.locator(':scope > summary').click(); advanced.locator(':scope > summary').click()
            expect(independent_width).to_have_value('5')
            advanced.locator(':scope > summary').click()
            left = page.locator('[data-builder-options-panel]')
            right = page.locator('#builder-editor-panels')
            library_switch = page.locator('[data-builder-library-switch]')
            page.locator('[data-builder-options-close]').click(); expect(left).to_be_hidden()
            library_switch.click(); expect(right).to_be_hidden(); expect(left).to_be_hidden()
            page.locator('[data-builder-options-toggle]').click(); expect(left).to_be_visible(); expect(right).to_be_hidden()
            library_switch.click(); expect(right).to_be_visible(); expect(left).to_be_visible()
            records.append({'case': 'essential-advanced-and-independent-panel-collapse'})

            # Tab in a field is normal keyboard traversal, only canvas Tab enters map focus.
            search = page.locator('[data-builder-search]'); search.focus(); page.keyboard.press('Tab')
            expect(page.locator('[data-builder-return-editor]')).to_be_hidden()
            canvas = page.locator('[data-builder-viewport]'); canvas.focus(); page.keyboard.press('Tab')
            expect(page.locator('[data-builder-return-editor]')).to_be_visible()
            expect(left).to_be_hidden(); expect(right).to_be_hidden()
            page.screenshot(path=str(output / 'map-only-1440.png'))
            page.keyboard.press('Tab'); expect(page.locator('[data-builder-return-editor]')).to_be_hidden()
            expect(left).to_be_visible(); expect(right).to_be_visible()
            page.locator('[data-builder-map-only]').click(); page.keyboard.press('Escape')
            expect(page.locator('[data-builder-return-editor]')).to_be_hidden()
            records.append({'case': 'map-focus-tab-escape-preserves-panels-and-input-tab'})

            persisted = review.save()
            for locale in ('en', 'pt-BR', 'es'):
                change_locale(page, locale, seed['campaign']); page.reload(); wait_ready(page)
                expect(page.locator('html')).to_have_attribute('lang', locale)
                for width, height in ((1440, 900), (390, 844), (320, 700)):
                    page.set_viewport_size({'width': width, 'height': height})
                    # MatchMedia moves settings between the desktop panel and
                    # mobile drawer on the next frame. Let that transition
                    # finish before helpers decide which visible close to use.
                    page.evaluate('() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))')
                    builder_category(page, 'decoration'); view.select_option('all'); collection.select_option(long_collection)
                    expect(view.locator('option:checked')).to_have_text({'en':'All images', 'pt-BR':'Todas as imagens', 'es':'Todas las imágenes'}[locale])
                    sizes.select_option('medium')
                    expect(card(first)).to_be_visible()
                    metrics = root.evaluate(MEASURE)
                    assert not metrics['tiny'] and not metrics['overflow'], (locale, width, metrics)
                    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), (locale, width)
                    gallery_sizes = {}
                    if width <= 390:
                        for density in ('medium', 'large'):
                            sizes.select_option(density)
                            gallery = card(first).evaluate('''el => {
                                const gallery = el.closest('.map-builder__dock-content');
                                const style = getComputedStyle(gallery);
                                const box = gallery.getBoundingClientRect();
                                const thumb = gallery.querySelector('.map-builder__asset').getBoundingClientRect();
                                return {available: gallery.clientHeight - parseFloat(style.paddingTop) - parseFloat(style.paddingBottom),
                                    thumbnail: thumb.height, visible: Math.min(box.bottom, thumb.bottom) - Math.max(box.top, thumb.top)};
                            }''')
                            assert gallery['available'] >= gallery['thumbnail'] and gallery['visible'] >= gallery['thumbnail'] - 1, (locale, width, density, gallery)
                            gallery_sizes[density] = gallery
                            if width == 320:
                                page.screenshot(path=str(output / f'library-polish-{locale}-{width}-{density}.png'))
                        sizes.select_option('medium')
                    page.screenshot(path=str(output / f'library-polish-{locale}-{width}.png'))
                    card(first).click(); builder_options(page, '[data-builder-object-size]')
                    metrics = root.evaluate(MEASURE)
                    assert not metrics['tiny'] and not metrics['overflow'], (locale, width, metrics)
                    page.screenshot(path=str(output / f'tool-settings-{locale}-{width}.png'))
                    records.append({'case': 'localized-responsive-library-and-settings', 'locale': locale, 'width': width, 'gallery': gallery_sizes})
                page.set_viewport_size({'width': 1440, 'height': 900})
            assert review.project(persisted['id'])['document'] == persisted['document']
            assert not errors, errors
            assert not dialogs, dialogs
            return {'cases': records, 'pageErrors': errors, 'nativeDialogs': dialogs}
        except Exception:
            page.screenshot(path=str(output / 'failure.png'))
            raise
        finally:
            browser.close()


if __name__ == '__main__':
    harness.check_browser = check_browser
    harness.main()
