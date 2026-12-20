"""Exercise native token menus and compendium browsing on a disposable DnD fixture.

Use the explicit seed from the system package's review_server.py. This scenario
creates its own synthetic documents and tokens so concurrent sheet scenarios do
not share mutable actors. It never connects to a production database.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import time

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
MEASURE = """root=>{
 const box=root.getBoundingClientRect(),tiny=[];
 for(const el of [root,...root.querySelectorAll('*')]){
  if(!el.checkVisibility({checkVisibilityCSS:true})||el.closest('[hidden],svg')||el.matches('option'))continue;
  const text=[...el.childNodes].some(n=>n.nodeType===3&&n.textContent.trim());
  if((text||el.matches('input,select,textarea'))&&parseFloat(getComputedStyle(el).fontSize)<12)tiny.push(el.tagName);
 }
 return {x:box.x,y:box.y,width:box.width,height:box.height,tiny};
}"""


def api(page, code, value=None):
    return page.evaluate('async args=>{const api=window.gravewright;' + code + '}', value)


def open_page(browser, seed, role, errors, width=1440, height=1000):
    context = browser.new_context(viewport={'width': width, 'height': height})
    context.add_cookies([{**seed['sessions'][role], 'url': seed['base']}])
    page = context.new_page()
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.goto(seed['base'] + '/game/' + seed['campaign'])
    page.wait_for_function('!!window.gravewright && !!window.gravewrightActors')
    page.wait_for_selector('[data-onboarding-ready=true]')
    preference = page.locator('.entry-preferences-modal')
    if preference.count():
        preference.get_by_role('button', name='Cancel', exact=True).click()
    return context, page


def actor_fixture(page, seed):
    return api(page, """
      const actor=await api.actors.create({name:'Host surfaces '+args.suffix,type:'character',data:{
        rulesEdition:'2014',level:1,acMode:'manual',acModeExplicit:true,ac:13,
        bars:{bar_1:{value:20,max:20},bar_2:{value:0,max:0}},conditions:[],effects:[],inventory:[],
        abilities:Object.fromEntries(['str','dex','con','int','wis','cha'].map(key=>[key,{score:10}]))}});
      const view=await api.actors.sheet(actor.id);
      await api.actors.setPermissions({id:actor.id,version:view.version,
        permissions:{[args.player]:'owner',[args.reader]:'read'}});
      const state=await api.tokens.state({mapId:args.scene});
      const occupied=(x,y)=>state.tokens.some(token=>token.gridX===x&&token.gridY===y);
      const positions=Array.from({length:60},(_,index)=>({x:1+index%10,y:1+Math.floor(index/10)}));
      const position=positions.find(({x,y})=>!occupied(x,y)&&!occupied(x+1,y+1));
      if(!position)throw new Error('Synthetic scene has no free test positions.');
      const placed=await api.tokens.place({mapId:args.scene,actorId:actor.id,gridX:position.x,gridY:position.y});
      const linked=placed.createdIds[0];
      const duplicate=await api.tokens.duplicate({mapId:args.scene,tokenIds:[linked]});
      return {actor:actor.id,linked,snapshot:duplicate.createdIds[0]};
    """, {'suffix': str(time.time_ns()), 'scene': seed['scene'], **seed['users']})


def right_click_token(page, token_id):
    page.wait_for_function("id=>window.gravewrightTokenState?.tokens.some(t=>t.id===id)", arg=token_id)
    point = page.evaluate("""id=>{
      const token=window.gravewrightTokenState.tokens.find(t=>t.id===id),map=window.gravewrightMaps.current;
      const viewport=window.gravewrightMaps.board.viewport(),rect=document.querySelector('.game-board__surface').getBoundingClientRect();
      const scale=map.imageScale??1,cell=map.gridSize*scale;
      return {x:rect.left+viewport.x+((map.gridOffsetX||0)*scale+(token.gridX+token.cells/2)*cell)*viewport.scale,
        y:rect.top+viewport.y+((map.gridOffsetY||0)*scale+(token.gridY+(token.heightCells??token.cells)/2)*cell)*viewport.scale};
    }""", token_id)
    assert 0 <= point['x'] < page.viewport_size['width'], point
    assert 0 <= point['y'] < page.viewport_size['height'], point
    page.mouse.click(point['x'], point['y'], button='right')


def read_sheet(page, actor_id, token_id=None):
    return api(page, 'return await api.actors.sheet(args.actor,args.token?{tokenId:args.token}:{});', {'actor': actor_id, 'token': token_id})


def token_scenario(browser, page, seed, output, errors):
    target = actor_fixture(page, seed)
    before_actor = read_sheet(page, target['actor'])
    before_linked = read_sheet(page, target['actor'], target['linked'])
    before_snapshot = read_sheet(page, target['actor'], target['snapshot'])
    assert before_linked.get('tokenId') is None
    assert before_snapshot['tokenId'] == target['snapshot']
    right_click_token(page, target['snapshot'])
    menu = page.locator('.directory-context-menu')
    expect(menu).to_be_visible()
    expect(menu.get_by_role('menuitem', name='Open character sheet', exact=True)).to_be_visible()
    expect(menu.get_by_role('menuitem', name='Configure', exact=True)).to_be_visible()
    conditions = menu.get_by_role('menuitem', name='Conditions', exact=True)
    expect(conditions).to_have_count(1)
    expect(menu.get_by_role('menuitem', name='Effects and conditions', exact=True)).to_have_count(0)
    menu.screenshot(path=str(output / 'token-menu.png'))
    conditions.click()
    expect(menu).to_have_count(0)
    effects = page.locator('.token-editor')
    expect(effects).to_be_visible()
    expect(effects).to_have_count(1)
    expect(page.locator('.gw5-effect-presets-modal')).to_have_count(0)
    extension = effects.locator('[data-token-conditions-surface]')
    expect(extension.locator('.gw5-effect-presets')).to_be_visible(timeout=20000)
    expect(effects.locator('input[name=label]')).to_be_visible()
    expect(effects.locator('textarea[name=description]')).to_be_visible()
    expect(effects.locator('select[name=visibility]')).to_be_visible()
    expect(effects.locator('select[name=visibility] option[value=gm]')).to_have_js_property('disabled', False)
    projection = extension.evaluate("""async el=>{
      const {tokenConditionsContext}=await import('/static/gravewright_tokens/conditions-surface.js');
      return tokenConditionsContext(el);
    }""")
    assert projection['tokenId'] == target['snapshot'] and projection['token']['linkMode'] == 'snapshot'
    assert set(projection['token']) == {'id', 'actorId', 'actorType', 'name', 'linkMode', 'version', 'canControl', 'canOpenSheet'}
    expect(effects.locator('[data-gw5-preset-condition=poisoned]')).to_be_enabled(timeout=20000)
    effects.locator('[data-gw5-preset-condition=poisoned]').check()
    expect(effects.locator('[data-gw5-preset-condition=poisoned]')).to_be_enabled(timeout=20000)
    effects.locator('[data-gw5-effect-preset=shield]').click()
    expect(effects.locator('[data-gw5-effect-preset=shield]')).to_have_attribute('aria-pressed', 'true', timeout=20000)
    expect(effects.locator('[data-gw5-effect-preset=shield]')).to_be_enabled(timeout=20000)
    changed = read_sheet(page, target['actor'], target['snapshot'])
    assert 'poisoned' in changed['data']['conditions']
    assert changed['data']['effective_ac'] == 18
    assert read_sheet(page, target['actor']) == before_actor
    assert read_sheet(page, target['actor'], target['linked']) == before_linked
    for width, height in ((1440, 1000), (390, 844)):
        page.set_viewport_size({'width': width, 'height': height})
        metric = effects.evaluate(MEASURE)
        assert metric['x'] >= 0 and metric['y'] >= 0 and metric['width'] <= width and metric['height'] <= height, metric
        assert not metric['tiny'], metric
        effects.screenshot(path=str(output / f'token-effects-{width}.png'))
    page.keyboard.press('Escape')
    expect(effects).to_have_count(0)
    expect(page.locator('[data-token-conditions-surface]')).to_have_count(0)
    page.set_viewport_size({'width': 1440, 'height': 1000})
    player_context, player = open_page(browser, seed, 'player', errors)
    right_click_token(player, target['snapshot'])
    player_menu = player.locator('.directory-context-menu')
    expect(player_menu.get_by_role('menuitem', name='Conditions', exact=True)).to_have_count(1)
    expect(player_menu.get_by_role('menuitem', name='Effects and conditions', exact=True)).to_have_count(0)
    player_menu.get_by_role('menuitem', name='Conditions', exact=True).click()
    player_effects = player.locator('.token-editor')
    expect(player_effects.locator('input[name=label]')).to_be_visible()
    expect(player_effects.locator('textarea[name=description]')).to_be_visible()
    expect(player_effects.locator('select[name=visibility]')).to_be_visible()
    expect(player_effects.locator('select[name=visibility]')).to_have_value('everyone')
    expect(player_effects.locator('select[name=visibility] option[value=gm]')).to_have_js_property('disabled', True)
    expect(player.locator('.gw5-effect-presets-modal')).to_have_count(0)
    expect(player_effects.locator('[data-gw5-preset-condition=prone]')).to_be_enabled(timeout=20000)
    expect(player_effects.locator('[data-gw5-effect-preset=bless]')).to_be_disabled()
    player_effects.locator('[data-gw5-preset-condition=prone]').check()
    expect(player_effects.locator('[data-gw5-preset-condition=prone]')).to_be_enabled(timeout=20000)
    assert 'prone' in read_sheet(page, target['actor'], target['snapshot'])['data']['conditions']
    previous = read_sheet(page, target['actor'], target['snapshot'])
    denied = api(player, """
      const view=await api.actors.sheet(args.actor,{tokenId:args.snapshot});
      try{await api.actors.saveSheet({actorId:args.actor,tokenId:args.snapshot,name:view.name,version:view.version,
        sheetVersion:view.sheetVersion,data:{...view.data,effects:[]}});return {rejected:false};}
      catch(error){return {rejected:true,code:error.code};}
    """, target)
    assert denied['rejected']
    assert read_sheet(page, target['actor'], target['snapshot']) == previous
    player_effects.screenshot(path=str(output / 'token-effects-player.png'))
    player_context.close()
    reader_context, reader = open_page(browser, seed, 'reader', errors)
    right_click_token(reader, target['snapshot'])
    expect(reader.locator('.directory-context-menu').get_by_role('menuitem', name='Conditions', exact=True)).to_have_count(0)
    expect(reader.locator('[data-token-conditions-surface]')).to_have_count(0)
    denied = api(reader, """
      const view=await api.actors.sheet(args.actor,{tokenId:args.snapshot});
      try{await api.actors.saveSheet({actorId:args.actor,tokenId:args.snapshot,name:view.name,version:view.version,
        sheetVersion:view.sheetVersion,data:{...view.data,conditions:['blinded']}});return {rejected:false};}
      catch(error){return {rejected:true,code:error.code};}
    """, target)
    assert denied['rejected']
    assert read_sheet(page, target['actor'], target['snapshot']) == previous
    reader_context.close()
    return {'singleNativeConditionsEntry': True, 'presetsInlineInNativeWindow': True,
            'nativeGmFormPreserved': True, 'nativePlayerVisibilityRestricted': True,
            'snapshotIsolated': True, 'playerEffectWriteRejected': True, 'readerWriteRejected': True}


def compendium_scenario(page, seed, output):
    reads = []
    def record(request):
        if request.method != 'POST':
            return
        try:
            value = request.post_data_json
        except Exception:
            return
        if isinstance(value, dict) and value.get('domain') == 'compendiums' and value.get('method') == 'read':
            reads.append(value)
    page.on('request', record)
    page.locator('[data-dock-menu-toggle]').click()
    page.locator('[data-native-directory-toggle=content]').click()
    panel = page.locator('#compendiums-panel')
    expect(panel).to_be_visible()
    expect(panel.locator('.gw-compendiums__entry').first).to_be_attached(timeout=20000)
    count = sum(len(pack['entries']) for pack in api(page, 'return await api.compendiums.state();')['packs'])
    assert count > 50
    expect(panel.locator('.gw-compendiums__entry')).to_have_count(count)
    expect(panel.locator('.gw-compendiums__pagination')).to_have_count(0)
    search = panel.locator('input[type=search]')
    search.fill('No synthetic matching catalog entry')
    expect(panel.locator('.gw-compendiums__entry')).to_have_count(0)
    search.fill('')
    assert not reads, 'Opening and filtering must use index metadata only.'
    lazy_reads = len(reads)
    synthetic = api(page, r"""
      const pack=await api.compendiums.create({name:'Synthetic host preview '+args.suffix});
      const long=await api.items.create({name:'Synthetic long preview — concentração, opções e descrição',type:'equipment',data:{rulesEdition:'2014',quantity:2,weight:3,
        description:'# Synthetic heading\n\n**Readable emphasis** and `1d4` notation.\n\n- First choice\n- Second choice\n\n'+
          Array.from({length:80},(_,i)=>'## Section '+(i+1)+'\n\nA synthetic paragraph for scrolling and narrow-screen reading. No campaign or book content.').join('\n\n')}});
      const empty=await api.items.create({name:'Synthetic empty preview',type:'equipment',data:{rulesEdition:'2014',description:''}});
      const entry=await api.compendiums.add({packId:pack.id,kind:'item',resourceId:long.id});
      const emptyEntry=await api.compendiums.add({packId:pack.id,kind:'item',resourceId:empty.id});
      return {pack:pack.id,entry:entry.id,empty:emptyEntry.id};
    """, {'suffix': str(time.time_ns())})
    page.wait_for_function("id=>[...document.querySelectorAll('.gw-compendiums__filters select option')].some(o=>o.value===id)", arg=synthetic['pack'])
    panel.locator('.gw-compendiums__filters select').nth(1).select_option(synthetic['pack'])
    expect(panel.locator('.gw-compendiums__entry')).to_have_count(2)
    trigger = panel.locator(f'[data-compendium-entry="{synthetic["entry"]}"] .gw-compendiums__name')
    trigger.click()
    preview = page.locator('.gw-compendium-preview')
    expect(preview.locator('.gw-compendium-preview__text')).to_be_visible(timeout=20000)
    assert len(reads) == lazy_reads + 1
    expect(preview.get_by_role('heading', name='Synthetic heading', exact=True)).to_be_visible()
    expect(preview.locator('strong').filter(has_text='Readable emphasis')).to_have_count(1)
    expect(preview.locator('ul li')).to_have_count(2)
    assert 'rulesEdition' not in preview.inner_text()
    measures = []
    for width, height in ((1440, 1000), (390, 844), (320, 700)):
        page.set_viewport_size({'width': width, 'height': height})
        metric = preview.evaluate(MEASURE)
        assert metric['x'] >= 0 and metric['y'] >= 0 and metric['width'] <= width and metric['height'] <= height, metric
        assert not metric['tiny'], metric
        assert preview.locator('.table-modal-body').evaluate('el=>el.scrollHeight>el.clientHeight')
        measures.append({'viewport': width, **metric})
        preview.screenshot(path=str(output / f'compendium-preview-{width}.png'))
    page.keyboard.press('Escape')
    expect(preview).to_have_count(0)
    expect(trigger).to_be_focused()
    page.set_viewport_size({'width': 1440, 'height': 1000})
    panel.locator(f'[data-compendium-entry="{synthetic["empty"]}"] .gw-compendiums__name').click()
    expect(page.locator('.gw-compendium-preview').get_by_text('No description.', exact=True)).to_be_visible(timeout=20000)
    page.locator('.gw-compendium-preview').screenshot(path=str(output / 'compendium-empty.png'))
    page.keyboard.press('Escape')
    before = api(page, 'return (await api.items.state()).items.length;')
    trigger.click()
    expect(page.locator('.gw-compendium-preview').get_by_role('button', name='Import', exact=True)).to_be_enabled(timeout=20000)
    page.locator('.gw-compendium-preview').get_by_role('button', name='Import', exact=True).click()
    expect(page.locator('.gw-compendium-preview')).to_have_count(0, timeout=20000)
    assert api(page, 'return (await api.items.state()).items.length;') == before + 1
    panel.screenshot(path=str(output / 'compendium-index.png'))
    panel.locator('[data-close]').click()
    page.remove_listener('request', record)
    return {'maximumRenderedRows': count, 'indexBodyReads': lazy_reads, 'longPreview': measures, 'nativeImport': True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seed', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--only', choices=('all', 'compendium', 'tokens'), default='all')
    args = parser.parse_args()
    seed = json.loads(args.seed.read_text(encoding='utf-8'))
    assert seed.get('kind') == 'dnd-isolated-review'
    fixture = Path(seed['fixture']).resolve()
    assert fixture.is_relative_to(ROOT / 'data') and (fixture / 'review.sqlite3').is_file()
    assert seed['base'].startswith('http://127.0.0.1:')
    args.output.mkdir(parents=True, exist_ok=True)
    report, errors = {}, []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(args=['--no-sandbox'])
        context, page = open_page(browser, seed, 'gm', errors)
        try:
            if args.only in ('all', 'compendium'):
                report['compendium'] = compendium_scenario(page, seed, args.output)
            if args.only in ('all', 'tokens'):
                report['tokens'] = token_scenario(browser, page, seed, args.output, errors)
            assert not errors, errors
            report['browserErrors'] = errors
            (args.output / 'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
            print(json.dumps({'result': 'passed', 'report': str(args.output / 'report.json')}))
        except Exception:
            print(json.dumps({'browserErrors': errors}))
            page.screenshot(path=str(args.output / 'failure.png'), full_page=True)
            raise
        finally:
            context.close()
            browser.close()


if __name__ == '__main__':
    main()
