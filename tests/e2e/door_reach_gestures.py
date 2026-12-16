"""Player door reach and subtle lock feedback in both table layouts."""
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
actor=Actor.objects.create(campaign_id=member.campaign_id,name='Door traveler',permissions={str(member.user_id):'owner'})
token=Token.objects.create(scene_id=sys.argv[2],actor=actor,grid_x=0,grid_y=6)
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
                context.add_init_script('''
                    const animate = Element.prototype.animate;
                    Element.prototype.animate = function(...args) {
                        const animation = animate.apply(this,args);
                        (window.doorAnimationCalls ||= []).push({tag:this.outerHTML, args});
                        if (window.holdDoorAnimations && this.hasAttribute('data-door-glyph')) {
                            animation.pause();animation.currentTime=64;
                        }
                        return animation;
                    };
                ''')
                page = context.new_page()
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.goto(f"{base}/game/{seed['campaign']}")
                page.wait_for_function('!!window.gravewrightMaps?.board?.viewport()')
                pages[role] = page
            gm, player = pages['gm'], pages['player']
            scene = seed['broadcastScene']
            gm.evaluate("id => dispatchEvent(new CustomEvent('gravewright:open-scene',{detail:{id}}))", scene)
            gm.wait_for_function('id => gravewrightMaps.current?.id === id', arg=scene)
            result = gm.evaluate('''mapId => gravewrightRealtime.mapCommand('objects', {
                mapId,area:'walls',action:'create',data:{kind:'door',x1:210,y1:210,x2:280,y2:210}})''', scene)
            identifier = result['wall']['id']
            doors = {role: page.locator(f'[data-door-id="{identifier}"]') for role, page in pages.items()}

            def move(x, y):
                gm.evaluate('''async a => {
                    const state=await(await fetch(`/api/containers/${a.campaign}/maps/${a.scene}/tokens`)).json();
                    const token=state.tokens.find(t=>t.id===a.token);
                    return gravewrightRealtime.resourceCommand('tokens','move',{
                        mapId:a.scene,id:a.token,gridX:a.x,gridY:a.y,expectedVersion:token.version});
                }''', {'campaign': seed['campaign'], 'scene': scene, 'token': token, 'x': x, 'y': y})

            for mode in ('gravewright', 'classic'):
                for page in pages.values():
                    page.locator('.game-menubar__logo').click()
                    menu = page.locator('.house-menu')
                    menu.locator('[data-house-section=interface]').click()
                    menu.locator('[data-interface-mode-choice]').select_option(mode)
                    menu.locator('[data-frame-action=close]').click()
                move(0, 6)
                doors['player'].click()
                expect(player.locator('.wall-workspace__hint')).to_have_text(
                    'Move a token you control within one cell of the door.')
                expect(doors['player']).to_have_attribute('data-door-state', 'closed')
                refused = player.evaluate('''async a => {
                    try { await gravewrightRealtime.mapCommand('objects',{
                        mapId:a.scene,area:'walls',action:'door',data:{wall_id:a.door,door_state:'open',
                        tokenId:a.token,gridX:3,gridY:3}}); return false; }
                    catch(e){return e.code==='door_out_of_reach';}
                }''', {'scene': scene, 'door': identifier, 'token': token})
                assert refused
                move(3, 4)
                doors['player'].click()
                expect(doors['gm']).to_have_attribute('data-door-state', 'open')
                doors['player'].click()
                expect(doors['gm']).to_have_attribute('data-door-state', 'closed')
                move(0, 6)
                doors['gm'].click()
                expect(doors['player']).to_have_attribute('data-door-state', 'open')
                doors['gm'].click()
                expect(doors['player']).to_have_attribute('data-door-state', 'closed')
                doors['gm'].click(button='right')
                expect(doors['player']).to_have_attribute('data-door-state', 'locked')
                expect(doors['gm']).to_have_attribute('aria-disabled', 'false')
                for role, page in pages.items():
                    page.evaluate('window.holdDoorAnimations=true')
                    doors[role].click(force=role == 'player')
                    motion = doors[role].evaluate('''el => {
                        const glyph=el.querySelector('[data-door-glyph]');
                        const animation=glyph.getAnimations()[0];
                        if(!animation) return null;
                        animation.pause();animation.currentTime=64;
                        return {duration:animation.effect.getTiming().duration,
                            frames:animation.effect.getKeyframes(),position:el.getAttribute('transform')};
                    }''')
                    assert motion and motion['duration'] == 160, {'motion':motion, 'role':role, 'errors':errors, 'node':doors[role].evaluate('el=>el.outerHTML'), 'calls':page.evaluate('window.doorAnimationCalls')}
                    assert all('transform' in frame for frame in motion['frames']), motion
                    expect(doors[role]).to_have_attribute('data-door-state', 'locked')
                    page.screenshot(path=str(output / f'{mode}-{role}-locked.png'))
                    doors[role].evaluate("el=>el.querySelector('[data-door-glyph]').getAnimations().forEach(a=>a.finish())")
                    page.evaluate('window.holdDoorAnimations=false')
                doors['gm'].click(button='right')
                expect(doors['player']).to_have_attribute('data-door-state', 'closed')
                cases.append(f'{mode}: far player denied by gesture and forged request; nearby player succeeds; GM exempt; lock shake')

            doors['gm'].click(button='right')
            expect(doors['player']).to_have_attribute('data-door-state', 'locked')
            player.emulate_media(reduced_motion='reduce')
            player.evaluate('window.holdDoorAnimations=true')
            doors['player'].press('Enter')
            reduced = doors['player'].evaluate('''el => {
                const a=el.querySelector('[data-door-glyph]').getAnimations()[0];
                if(!a)return null;
                a.pause();return a.effect.getKeyframes();
            }''')
            assert reduced and all('opacity' in f and 'transform' not in f for f in reduced), reduced
            doors['player'].evaluate("el=>el.querySelector('[data-door-glyph]').getAnimations().forEach(a=>a.finish())")
            doors['gm'].click(button='right')
            expect(doors['player']).to_have_attribute('data-door-state', 'closed')
            cases.append('Reduced motion uses only opacity, with keyboard activation preserved')

            for locale, text in (
                ('en', 'Move a token you control within one cell of the door.'),
                ('pt-BR', 'Aproxime um token que você controla a até uma célula da porta.'),
                ('es', 'Acerca un token que controles hasta una casilla de la puerta.'),
            ):
                harness.change_locale(player, locale, seed['campaign'])
                player.reload()
                expect(doors['player']).to_be_visible()
                doors['player'].click()
                expect(player.locator('.wall-workspace__hint')).to_have_text(text)
            cases.append('Out-of-reach feedback uses Translator in English, Portuguese and Spanish')
            assert not errors, errors
        finally:
            browser.close()
    return {'passed': True, 'cases': cases, 'pageErrors': errors}


if __name__ == '__main__':
    harness.check_browser = check_browser
    harness.main()
