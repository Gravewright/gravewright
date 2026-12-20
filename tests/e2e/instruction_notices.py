"""Native tool use without recurring instructional notices, in three locales."""
import map_builder as harness
from map_builder import builder_tool, change_locale
from map_builder_reference import wait_ready
from playwright.sync_api import expect, sync_playwright


def check_browser(base, seed, output, executable, db_snapshot):
    errors, cases = [], []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(**({'executable_path': str(executable)} if executable else {}))
        context = browser.new_context(viewport={'width': 1440, 'height': 1000})
        context.add_cookies([{**seed['sessions']['gm'], 'url': base}])
        page = context.new_page()
        page.on('pageerror', lambda error: errors.append(str(error)))
        game = f"{base}/game/{seed['campaign']}"
        page.goto(game)
        for locale in ('en', 'pt-BR', 'es'):
            change_locale(page, locale, seed['campaign'])
            page.goto(game)
            page.wait_for_function('!!window.gravewrightMaps?.board?.viewport() && !!window.gravewrightDice')
            expect(page.locator('html')).to_have_attribute('lang', locale)
            page.locator('[data-menubar-shortcut=layer-lighting]').click()
            page.locator('[data-map-visibility]:visible').first.click()
            panel = page.locator('.game-panel--visibility')
            expect(panel).to_be_visible()
            for mode in ('dynamic', 'manual', 'none'):
                panel.locator(f'[data-mode={mode}]').click()
                expect(panel.locator(f'[data-mode={mode}]')).to_have_attribute('aria-pressed', 'true')
                expect(panel.locator('[data-mode-hint],[data-brush-hint],[data-fog-status]')).to_have_count(0)
                expect(panel.locator('[role=alert]')).to_be_hidden()
            page.screenshot(path=str(output / f'visibility-{locale}.png'))
            panel.locator('[data-visibility-action=close]').click()
            page.evaluate('window.gravewrightDice.toggle()')
            tray = page.locator('#dice-tray')
            expect(tray).to_be_visible()
            tray.locator('[data-dice-tab=presets]').click()
            tray.locator('[data-preset=attributes]').click()
            expect(tray.locator('[name=expression]')).to_have_value('4d6dl1')
            expect(tray.locator('.dice-presets__hint,[data-dice-repeat-hint]')).to_have_count(0)
            tray.locator('[data-dice-action=close]').click()
            page.goto(game + '/map-builder')
            wait_ready(page)
            for tool in ('select', 'wall', 'light', 'particle', 'region', 'pan'):
                builder_tool(page, tool)
                expect(page.locator('[data-builder-panel-tool-help],[data-builder-library-help]')).to_have_count(0)
                expect(page.locator('[data-builder-notice]')).to_be_hidden()
            page.screenshot(path=str(output / f'builder-{locale}.png'))
            cases.append(f'{locale}: visibility modes, dice presets and six builder tools without instructional notices')
        assert not errors, errors
        context.close(); browser.close()
    return {'cases': cases, 'pageErrors': errors}


if __name__ == '__main__':
    harness.check_browser = check_browser
    harness.main()
