"""Manual door artwork previews using disposable campaign data and images."""
from __future__ import annotations

import map_builder_blueprints as harness
from map_builder import builder_sidebar, builder_tool, change_locale
from map_builder_asset_removal import BuilderReview
from map_builder_reference import synthetic_texture, wait_ready


def check_browser(base, seed, output, executable):
    from playwright.sync_api import expect, sync_playwright

    cases, errors = [], []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(**({'executable_path': str(executable)} if executable else {}))
        context = browser.new_context(base_url=base, viewport={'width': 1440, 'height': 900})
        context.add_cookies([{**seed['sessions']['gm'], 'url': base}])
        page = context.new_page()
        page.on('pageerror', lambda error: errors.append(str(error)))
        review = BuilderReview(page, seed['campaign'])

        def ratio(preview, expected):
            image = preview.locator('.map-builder__door-artwork-frame img')
            expect(image).to_be_visible()
            box = image.bounding_box()
            assert abs(box['width'] / box['height'] - expected) < .05, box

        try:
            page.goto(review.builder); wait_ready(page)
            page.locator('[data-builder-import]').click()
            modal = page.locator('[data-builder-import-modal]')
            modal.locator('[data-builder-import-role]').select_option('door')
            preview = modal.locator('[data-builder-door-artwork]')
            expect(preview).to_be_visible()
            expect(preview.locator('img:visible')).to_have_count(0)
            modal.locator('[data-builder-upload]').set_input_files({
                'name': 'Synthetic square door.png', 'mimeType': 'image/png', 'buffer': synthetic_texture('door')})
            ratio(preview, 5)
            modal.locator('[data-builder-import-role]').select_option('floor')
            expect(preview).to_be_hidden()
            modal.locator('[data-builder-import-role]').select_option('door')
            ratio(preview, 5)
            with page.expect_response(lambda response: '/library/upload' in response.url) as uploaded:
                modal.locator('[data-builder-import-submit]').click()
            asset = uploaded.value.json()
            expect(modal).to_have_count(0); wait_ready(page)
            cases.append({'case': 'import-empty-state-local-preview-and-role-switch'})

            builder_tool(page, 'door')
            page.locator('[data-builder-brush-material]').select_option(asset['id'])
            review.stroke((5, 5), (7, 5))
            project = review.save()
            door = project['document']['doors'][0]
            builder_sidebar(page, 'layers')
            contents = page.locator('[data-builder-layer-contents]').first
            if not contents.evaluate('el=>el.open'):
                contents.locator('summary').click()
            page.locator(f'[data-builder-layer-object="{door["id"]}"]').click()
            builder_sidebar(page, 'selection')
            preview = page.locator('[data-builder-properties] [data-builder-door-artwork]')
            expected = ((door['x2'] - door['x1']) ** 2 + (door['y2'] - door['y1']) ** 2) ** .5 / door['thickness']
            ratio(preview, expected)
            thickness = page.locator('[data-builder-property=thickness]')
            thickness.fill('0.4'); thickness.dispatch_event('change')
            ratio(preview, expected * door['thickness'] / .4)
            page.screenshot(path=str(output / 'door-properties.png'))
            project = review.save()
            cases.append({'case': 'placed-door-preview-tracks-manual-geometry'})

            for language, word in [('en', 'Original image'), ('pt-BR', 'Imagem original'), ('es', 'Imagen original')]:
                for width in (1440, 320):
                    page.set_viewport_size({'width': width, 'height': 900})
                    change_locale(page, language, seed['campaign'])
                    page.reload(); wait_ready(page)
                    builder_tool(page, 'door')
                    builder_sidebar(page, 'library')
                    page.locator(f'[data-builder-assets] [data-asset-id="{asset["id"]}"]').dblclick()
                    modal = page.locator('[data-builder-asset-modal]')
                    preview = modal.locator('[data-builder-door-artwork]')
                    expect(preview).to_contain_text(word)
                    ratio(preview, 5)
                    assert modal.evaluate('el=>el.scrollWidth<=el.clientWidth+1')
                    assert preview.evaluate('el=>el.scrollWidth<=el.clientWidth+1')
                    page.screenshot(path=str(output / f'door-artwork-{language}-{width}.png'))
                    modal.locator('[data-builder-import-cancel]').click()
                    unchanged = review.project(project['id'])
                    assert unchanged['document'] == project['document']
                    cases.append({'case': 'localized-responsive-preview-keeps-project-unchanged', 'locale': language, 'width': width})
        except Exception:
            page.screenshot(path=str(output / 'failure.png'), full_page=True)
            raise
        finally:
            context.close(); browser.close()
    assert not errors, errors
    return {'passed': True, 'cases': cases, 'pageErrors': errors}


if __name__ == '__main__':
    harness.check_browser = check_browser
    harness.main()
