"""Verify document presentations between GM/player sessions in an isolated DnD fixture."""
import argparse
import json
from pathlib import Path
import time

from playwright.sync_api import expect, sync_playwright
from dnd_host_surfaces import open_page, api


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--seed', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    seed = json.loads(args.seed.read_text())
    assert seed['kind'] == 'dnd-isolated-review' and seed['base'].startswith('http://127.0.0.1:')
    args.output.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(args=['--no-sandbox'])
        errors = []
        gm_context, gm = open_page(browser, seed, 'gm', errors)
        player_context, player = open_page(browser, seed, 'player', errors)
        fixtures = api(gm, """
          const actor=await api.actors.create({name:'Presentation character '+args,type:'character',data:{rulesEdition:'2014',level:1,abilities:Object.fromEntries(['str','dex','con','int','wis','cha'].map(k=>[k,{score:10}]))}});
          const item=await api.items.create({name:'Presentation item '+args,type:'equipment',data:{rulesEdition:'2014',description:'Synthetic item'}});
          const journal=await api.journals.create({title:'Presentation journal '+args,journal_type:'diary'});
          return {actor:actor.id,item:item.id,journal:journal.journal_id};
        """, str(time.time_ns()))
        for kind in ('actor', 'item', 'token', 'journal'):
            if kind == 'actor':
                gm.evaluate('id=>window.gravewrightActors.open(id)', fixtures[kind])
                window = gm.locator(f'.actor-directory__sheet[data-actor-id="{fixtures[kind]}"]')
            elif kind == 'item':
                gm.evaluate('id=>window.gravewrightItems.open(id)', fixtures[kind])
                window = gm.locator(f'.item-sheet[data-item-id="{fixtures[kind]}"]')
            elif kind == 'token':
                gm.evaluate('args=>window.gravewrightActors.open(args.actor,{id:args.snapshotToken,mapId:args.scene})', seed)
                window = gm.locator(f'.token-sheet[data-token-id="{seed["snapshotToken"]}"]')
            else:
                gm.evaluate('id=>window.gravewrightJournals.open(id)', fixtures[kind])
                window = gm.locator('.journal-window')
            if kind != 'journal':
                expect(window.locator('.gw5-sheet')).to_be_visible(timeout=30000)
            button = window.locator('[data-action=present]' if kind == 'journal' else '[data-show-players]')
            expect(button).to_have_text('Show Players')
            expect(button).to_be_visible()
            assert button.evaluate('el=>el.scrollWidth<=el.clientWidth'), 'Button text must fit its box'
            window.screenshot(path=str(args.output / f'{kind}-gm.png'))
            button.click()
            dialog = gm.locator('.journal-presentation-modal')
            expect(dialog).to_be_visible()
            dialog.locator('[type=submit]').click()
            expect(dialog).to_have_count(0, timeout=15000)
            shown = player.locator('.journal-window' if kind == 'journal' else '.document-presentation')
            expect(shown).to_be_visible(timeout=30000)
            if kind != 'journal':
                expect(shown.locator('.gw5-sheet')).to_be_visible(timeout=30000)
                expect(shown.locator('[data-show-players]')).to_have_count(0)
                assert shown.locator('input:not([disabled]):not([readonly]),textarea:not([disabled]):not([readonly])').count() == 0
            window.screenshot(path=str(args.output / f'{kind}-gm.png'))
            shown.screenshot(path=str(args.output / f'{kind}-player.png'))
            shown.locator('[data-frame-action=close]').click()
            expect(shown).to_have_count(0)
            window.locator('[data-frame-action=close]').click()
            expect(window).to_have_count(0)
        for kind in ('actor', 'item'):
            denied = api(player, """try {await (args.kind==='actor'?api.actors.sheet(args.id):api.items.get(args.id));return false;}catch {return true;}""", {'kind': kind, 'id': fixtures[kind]})
            assert denied, 'Presentation must not create a permanent permission grant'
        gm.set_viewport_size({'width': 390, 'height': 844})
        for locale in ('en', 'pt-BR', 'es'):
            gm.evaluate('''async locale=>{
              const csrf=await (await fetch('/__gravewright/csrf')).json();
              const response=await fetch('/inside/language',{method:'POST',headers:{Accept:'application/json',[csrf.header]:csrf.token,'Content-Type':'application/x-www-form-urlencoded'},body:new URLSearchParams({locale,next:location.pathname})});
              if(!response.ok)throw Error('Language selection failed');
            }''', locale)
            gm.reload()
            gm.wait_for_function('locale=>window.gravewrightItems&&window.gravewright?.i18n.locale===locale', arg=locale)
            gm.wait_for_selector('[data-onboarding-ready=true]')
            gm.evaluate('id=>window.gravewrightItems.open(id)', fixtures['item'])
            window = gm.locator(f'.item-sheet[data-item-id="{fixtures["item"]}"]')
            expect(window.locator('.gw5-sheet')).to_be_visible(timeout=30000)
            expect(window.locator('[data-show-players]')).to_have_text({'en':'Show Players','pt-BR':'Revelar','es':'Mostrar a los jugadores'}[locale])
            expect(window.locator('[data-show-players]')).to_be_in_viewport()
            window.screenshot(path=str(args.output / f'item-narrow-{locale}.png'))
            window.locator('[data-frame-action=close]').click()
        assert not errors, errors
        (args.output / 'result.json').write_text(json.dumps({'documents': ['actor','item','token','journal'], 'readOnly': True, 'permissionsPreserved': True, 'pageErrors': errors}, indent=2))
        browser.close()


if __name__ == '__main__':
    main()
