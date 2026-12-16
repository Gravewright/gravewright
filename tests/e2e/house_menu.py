"""Organized table settings, read-only system and isolated browser validation."""
from io import BytesIO
from concurrent.futures import ThreadPoolExecutor
import json
from zipfile import ZipFile
import map_builder as harness


def select_fixture_system(campaign_id, system):
    from django.db import connections
    from gravewright.campaigns.models import Campaign
    try:
        Campaign.objects.filter(pk=campaign_id).update(system=system)
    finally:
        connections.close_all()


def check_browser(base, seed, output, executable, db_snapshot):
    import django
    django.setup()
    from gravewright.campaigns.models import Campaign
    from gravewright.campaigns.catalog import native_ruleset
    from gravewright.modules.packages import host
    from playwright.sync_api import sync_playwright, expect

    system_id = 'review.settings-system'
    default_system = native_ruleset() or {}
    manifest = {
        'id': system_id, 'version': '1.2.3', 'name': 'Synthetic campaign system with a long display name',
        'description': 'Disposable settings fixture', 'author': 'Tests', 'license': 'MIT',
        'entry': 'main.js', 'sdk': {'requires': '>=1.0.0 <3.0.0', 'tested': '1.0.0'},
        'system': {'actorTypes': [{'id': 'hero', 'label': 'Hero'}]},
    }
    raw = BytesIO()
    with ZipFile(raw, 'w') as archive:
        archive.writestr('manifest.json', json.dumps(manifest))
        archive.writestr('main.js', 'export default {start(){},register(){return []},stop(){}}')
    engine = host()
    engine.install_local(raw.getvalue(), expected_type='system')
    Campaign.objects.filter(pk=seed['campaign']).update(system=system_id)
    state = engine.state(seed['campaign'])
    modules = {row['id']: row['version'] for row in state['modules']}
    engine.configure(seed['campaign'], {**modules, system_id: '1.2.3'}, {}, state['moduleSetRevision'])
    errors, console_errors, cases = [], [], []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(**({'executable_path':str(executable)} if executable else {}))
        try:
            for role in ('gm','player','streamer'):
                context = browser.new_context(viewport={'width':1440,'height':1000})
                context.add_cookies([{**seed['sessions'][role], 'url':base}])
                page = context.new_page()
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.on('console', lambda message, role=role: console_errors.append({'role':role,'text':message.text}) if message.type == 'error' else None)
                for locale in ('en','pt-BR','es') if role=='gm' else ('en',):
                    page.goto(f"{base}/game/{seed['campaign']}")
                    page.wait_for_function('!!window.gravewrightDice')
                    if locale != 'en':
                        harness.change_locale(page, locale, seed['campaign'])
                        page.reload(); page.wait_for_function('!!window.gravewrightDice')
                    page.locator('.game-menubar__logo').click()
                    house=page.locator('.house-menu')
                    tabs=house.locator('[data-house-section]')
                    keys=['table','system','extensions','preferences','interface','interaction',*(['dice'] if role=='gm' else []),'shortcuts']
                    assert tabs.evaluate_all("ns=>ns.map(n=>n.dataset.houseSection)")==keys
                    labels={
                        'en':['Table','System','Extensions','Preferences','Interface','Interaction','Dice tray','Shortcuts'],
                        'pt-BR':['Mesa','Sistema','Extensões','Preferências','Interface','Interação','Bandeja de dados','Atalhos'],
                        'es':['Mesa','Sistema','Extensiones','Preferencias','Interfaz','Interacción','Bandeja de dados','Atajos'],
                    }[locale]
                    expect(tabs).to_have_text(labels if role=='gm' else labels[:6]+labels[7:])
                    house.locator('[data-house-section=table]').focus()
                    page.keyboard.press('ArrowDown')
                    expect(house.locator('[data-house-section=system]')).to_be_focused()
                    expect(house.locator('[data-house-section=system]')).to_have_attribute('aria-selected','true')
                    system=house.locator('[data-table-system]')
                    expect(system).to_be_visible()
                    expect(system.locator('h2')).to_have_text(manifest['name'])
                    expect(system.locator('dd').nth(1)).to_have_text('1.2.3')
                    expect(system.locator('button,input,select')).to_have_count(0)
                    expect(system.locator('.house-menu__system-status')).to_have_text({'en':'Read-only','pt-BR':'Somente leitura','es':'Solo lectura'}[locale])
                    for width in (1440,390,320):
                        page.set_viewport_size({'width':width,'height':844})
                        page.wait_for_function('''()=>{const n=document.querySelector('.house-menu'),r=n.getBoundingClientRect();return r.right<=innerWidth && r.bottom<=innerHeight}''')
                        assert system.evaluate('n=>n.scrollWidth<=n.clientWidth')
                        assert house.evaluate('n=>n.getBoundingClientRect().right<=innerWidth && n.getBoundingClientRect().bottom<=innerHeight'), house.evaluate('n=>({box:n.getBoundingClientRect().toJSON(),width:innerWidth,height:innerHeight,style:n.style.cssText})')
                        page.screenshot(path=str(output/f'system-{role}-{locale}-{width}.png'))
                    house.locator('[data-house-section=extensions]').click()
                    expect(house.locator('[data-package-id="gravewright.translator"]')).to_be_visible()
                    if role=='gm':
                        expect(house.locator('[data-package-id="gravewright.translator"] button')).to_have_text({'en':'Deactivate','pt-BR':'Desativar','es':'Desactivar'}[locale])
                    expect(house.locator('[data-system-id],[data-package-id="review.settings-system"]')).to_have_count(0)
                    if role!='gm':
                        expect(house.locator('[data-table-modules] button')).to_have_count(0)
                    page.screenshot(path=str(output/f'extensions-{role}-{locale}.png'))
                    settings={
                        'preferences':'[data-render-choice], [data-table-conditions]',
                        'interface':'[data-table-language], [data-dock-settings]',
                        'interaction':'[data-table-ping], [data-table-pointers], [data-table-presentations]',
                    }
                    if role=='gm': settings['dice']='[data-dice-settings]'
                    else: expect(house.locator('#house-dice')).to_have_count(0)
                    for width in (320,1440):
                        page.set_viewport_size({'width':width,'height':844})
                        house.locator('[data-frame-action=reset]').click()
                        for key,selector in settings.items():
                            house.locator(f'[data-house-section={key}]').click()
                            panel=house.locator(f'#house-{key}')
                            expect(panel).to_be_visible()
                            expect(house.locator('[role=tabpanel]:visible')).to_have_count(1)
                            for control in panel.locator(selector).all(): expect(control).to_be_visible()
                            assert panel.evaluate('n=>n.scrollWidth<=n.clientWidth')
                            page.screenshot(path=str(output/f'{key}-{role}-{locale}-{width}.png'))
                    house.locator('[data-house-section=shortcuts]').click()
                    expect(house.locator('[data-shortcut-list]')).to_be_visible()
                    page.keyboard.press('Escape'); expect(house).to_be_hidden()
                context.close()
            context=browser.new_context(viewport={'width':390,'height':844})
            context.add_cookies([{**seed['sessions']['gm'],'url':base}])
            page=context.new_page()
            for selected in ('','review.missing-system'):
                with ThreadPoolExecutor(max_workers=1) as pool:
                    pool.submit(select_fixture_system,seed['campaign'],selected).result()
                page.goto(f"{base}/game/{seed['campaign']}")
                page.wait_for_function('!!window.gravewrightDice')
                page.locator('.game-menubar__logo').click()
                page.locator('[data-house-section=system]').click()
                system=page.locator('[data-table-system]')
                expect(system.locator('h2')).to_have_text(selected or default_system.get('title') or 'Ningún sistema seleccionado')
                expect(system.locator('button,input,select')).to_have_count(0)
                page.screenshot(path=str(output/('system-unavailable.png' if selected else 'system-empty.png')))
            context.close()
            cases.append('GM/player/streamer: stable tabs, keyboard navigation, read-only system and extension separation')
            cases.append('English, Portuguese and Spanish with long system names and 1440/390/320px viewports')
            cases.append('Interface, Interaction and GM-only Dice tray have separate tabs; Preferences retains visual controls; Escape closes the menu')
            cases.append('Unavailable systems and legacy default-system campaigns retain a read-only, usable panel')
            assert not errors, errors
            assert not [error for error in console_errors if error['role']!='streamer'], console_errors
            # The existing streamer middleware rejects the runtime's POST ack.
            # Preserve this diagnostic while checking that the menu stays usable.
            assert all('ApiError: stream_read_only' in error['text'] or
                       error['text']=='Failed to load resource: the server responded with a status of 403 (Forbidden)'
                       for error in console_errors), console_errors
        finally:
            try: page.screenshot(path=str(output/'last-state.png'),timeout=2000)
            except Exception: pass
            browser.close()
    return {'passed':True,'cases':cases,'pageErrors':errors,'consoleErrors':console_errors}


if __name__ == '__main__':
    harness.check_browser=check_browser
    harness.main()
