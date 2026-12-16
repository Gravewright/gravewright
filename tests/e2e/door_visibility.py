"""Door handles follow live player sight in both layouts, using isolated data."""
import json
import subprocess
import sys

import map_builder as harness


def check_browser(base, seed, output, executable, db_snapshot):
    from scripts.runtime_storage import configure_runtime_storage
    configure_runtime_storage(harness.ROOT, output / 't')
    from playwright.sync_api import sync_playwright, expect

    token = json.loads(subprocess.check_output([sys.executable, '-c', '''
import django,json,sys
django.setup()
from gravewright.campaigns.models import Membership
from gravewright.actors.models import Actor
from gravewright.tokens.models import Token
member=Membership.objects.get(campaign_id=sys.argv[1],role='player')
actor=Actor.objects.create(campaign_id=member.campaign_id,name='Sight tester',permissions={str(member.user_id):'owner'})
token=Token.objects.create(scene_id=sys.argv[2],actor=actor,grid_x=3,grid_y=4,vision_enabled=False,vision_range=3)
print(json.dumps(str(token.pk)))
''', seed['campaign'], seed['broadcastScene']], text=True))
    cases, errors = [], []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(**({'executable_path': str(executable)} if executable else {}))
        try:
            pages = {}
            for role in ('gm', 'player'):
                context = browser.new_context(viewport={'width': 1440, 'height': 1000})
                context.add_cookies([{**seed['sessions'][role], 'url': base}])
                page = context.new_page()
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.goto(f"{base}/game/{seed['campaign']}")
                page.wait_for_function('!!window.gravewrightMaps?.board?.viewport()')
                pages[role] = page
            gm, player = pages['gm'], pages['player']
            scene = seed['broadcastScene']
            gm.evaluate("id => dispatchEvent(new CustomEvent('gravewright:open-scene',{detail:{id}}))", scene)
            gm.wait_for_function('id => gravewrightMaps.current?.id === id', arg=scene)

            def command(area, action, data):
                return gm.evaluate("a => gravewrightRealtime.mapCommand('objects',a)",
                                   {'mapId': scene, 'area': area, 'action': action, 'data': data})

            def vision(enabled, radius=3):
                return gm.evaluate("a => gravewrightRealtime.resourceCommand('tokens','vision',a)",
                                   {'mapId': scene, 'tokenIds': [token], 'enabled': enabled, 'range': radius})

            def move(x, y):
                gm.evaluate('''async a => {
                    const state=await(await fetch(`/api/containers/${a.campaign}/maps/${a.scene}/tokens`)).json();
                    const token=state.tokens.find(t=>t.id===a.token);
                    return gravewrightRealtime.resourceCommand('tokens','move',{
                        mapId:a.scene,id:a.token,gridX:a.x,gridY:a.y,expectedVersion:token.version});
                }''', {'campaign': seed['campaign'], 'scene': scene, 'token': token, 'x': x, 'y': y})

            command('lighting', 'update', {'mode': 'dynamic', 'darkness': 1, 'lights_out': True})
            door = command('walls', 'create', {'kind': 'door', 'x1': 210, 'y1': 210, 'x2': 280, 'y2': 210})['wall']['id']
            handle = player.locator(f'[data-door-id="{door}"]')
            for mode in ('gravewright', 'classic'):
                player.locator('.game-menubar__logo').click()
                menu = player.locator('.house-menu')
                menu.locator('[data-house-section=interface]').click()
                menu.locator('[data-interface-mode-choice]').select_option(mode)
                menu.locator('[data-frame-action=close]').click()
                expect(gm.locator(f'[data-door-id="{door}"]')).to_be_visible()
                expect(handle).to_have_count(0)
                player.screenshot(path=str(output / f'{mode}-no-vision.png'))
                vision(True)
                expect(handle).to_be_visible()
                handle.click()
                expect(handle).to_have_attribute('data-door-state', 'open')
                handle.click()
                expect(handle).to_have_attribute('data-door-state', 'closed')
                vision(True, 1)
                expect(handle).to_have_count(0)
                vision(True)
                expect(handle).to_be_visible()
                blocker = command('walls', 'create', {'kind': 'wall', 'x1': 0, 'y1': 280, 'x2': 700, 'y2': 280})['wall']['id']
                expect(handle).to_have_count(0)
                command('walls', 'delete', {'wall_id': blocker})
                expect(handle).to_be_visible()
                move(0, 6)
                expect(handle).to_have_count(0)
                move(3, 4)
                expect(handle).to_be_visible()
                player.screenshot(path=str(output / f'{mode}-visible.png'))
                vision(False)
                expect(handle).to_have_count(0)
                cases.append(f'{mode}: darkness, no vision, live enable/disable, movement, range, occlusion, usable visible door, GM exemption')
            assert not errors, errors
        finally:
            browser.close()
    return {'passed': True, 'cases': cases, 'pageErrors': errors}


if __name__ == '__main__':
    harness.check_browser = check_browser
    harness.main()
