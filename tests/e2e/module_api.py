"""The module API in a live table: areas, live values, chat cards, map, screen and failures.

A GM, two players and a streamer share one scene. The fixture packages are
installed only in this scenario's disposable database: one module that hands its
`api` to the test, one that fails in setup, one written for the previous API and
one system that replaces the sheet of its heroes.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import traceback
from io import BytesIO

import map_builder as harness
from journals import sample_pdf
from PIL import Image, ImageStat

SETUP = r'''
import json, os, secrets, wave
from pathlib import Path
from copy import deepcopy
from io import BytesIO
from zipfile import ZipFile
from PIL import Image
from django.core.files.base import ContentFile
from django.conf import settings
from django.test import Client
from django.utils import timezone
from gravewright.accounts.models import User
from gravewright.actors.models import Actor
from gravewright.audio.models import Track
from gravewright.campaigns.models import Campaign, Membership, Onboarding
from gravewright.items.models import Item
from gravewright.maps.models import Broadcast, Scene, SceneState, Tile
from gravewright.modules.models import ModuleSet
from gravewright.modules.packages import host
from gravewright.tokens.models import Token
from gravewright.tokens.services import geometry

ICON = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><circle cx="12" cy="12" r="8"/></svg>'
LOOK = """@charset "utf-8"; /* } */
@keyframes fixture-pulse { to { opacity: .9 } }
:scope { background-color: rgb(10, 60, 90); background-image: url(../mark.svg); animation: fixture-pulse 1s; }
:scope:hover { color: rgb(1, 2, 3); }
button, p, strong { text-decoration: underline; }
} body { visibility: hidden; }"""
PACKAGES = {
    'fixture.areas': ('Area fixture', 'export default { name: "Area fixture", setup(api) { window.fx = api; window.fxStarts = (window.fxStarts || 0) + 1; window.fxStops ??= 0; api.onStop(() => { window.fxStops = (window.fxStops || 0) + 1; }); } };', {'database': {'version': 1, 'collections': {
        'zones': {'read': 'everyone', 'fields': {'label': {'type': 'string', 'required': True}, 'radius': {'type': 'number', 'min': 1}, 'token': {'type': 'token'}}},
        'secrets': {'fields': {'text': {'type': 'string', 'required': True}}, 'indexes': [{'fields': ['text'], 'unique': True}]},
        'diaries': {'read': 'owner', 'fields': {'text': {'type': 'string', 'required': True}}}}},
        'content': {'compendiums': ['lore.json']}, 'privateFiles': [{'path': 'art/mark.svg'},
            {'path': 'books/secret.pdf', 'pack': {'compendium': 'lore.json', 'id': 'chapters'}}]}),
    'fixture.broken': ('Broken fixture', 'export default { setup(api) { api.sheet.addButton("Never", () => {}); throw Error("Intentional setup failure"); } };', {}),
    'fixture.previous': ('Previous fixture', 'export default { start() { window.previousStarted = true; }, register() {}, stop() {} };', {}),
    'fixture.system': ('Synthetic system', """export default { setup(api) {
        api.sheet.replace('hero', (root, sheet) => {
          const title = document.createElement('h2'), health = document.createElement('input');
          title.textContent = 'System sheet of ' + sheet.actor.name; health.type = 'number'; health.dataset.health = '';
          health.value = sheet.data.health ?? 0;
          health.onchange = () => sheet.save({ health: Number(health.value) }).catch(error => { root.dataset.error = error.code; });
          root.append(title, health);
          sheet.onChange(() => { health.value = sheet.data.health ?? 0; });
        });
      } };""", {'system': {'actorTypes': [{'id': 'hero', 'label': 'Hero'}, {'id': 'monster', 'label': 'Monster'}],
                           'itemTypes': [{'id': 'gear', 'label': 'Gear'}]}}),
}
campaign = Campaign.objects.get(pk=os.environ['MODULE_API_CAMPAIGN'])
for identifier, (name, code, extra) in PACKAGES.items():
    manifest = {'id': identifier, 'version': '1.0.0', 'name': name, 'description': 'Disposable browser fixture',
                'author': 'Gravewright tests', 'license': 'MIT', 'entry': 'main.js',
                'sdk': {'requires': '>=1.0.0 <2.0.0', 'tested': '1.0.0'}, **extra}
    if identifier == 'fixture.areas':
        manifest['workflows'] = {'action': {'version': 1, 'coordinator': 'gm', 'input': {'type': 'object'},
            'steps': {'choice': {'kind': 'ask', 'schema': {'type': 'boolean'}}, 'roll': {'kind': 'roll'}, 'apply': {'kind': 'commit'}}}}
    archive = BytesIO()
    with ZipFile(archive, 'w') as package:
        package.writestr('manifest.json', json.dumps(manifest))
        package.writestr('main.js', code)
        package.writestr('mark.svg', ICON)
        atlas = Image.new('RGB', (64, 32), '#ff0000'); atlas.paste('#0000ff', (32, 0, 64, 32))
        atlas_file = BytesIO(); atlas.save(atlas_file, 'PNG')
        package.writestr('atlas.png', atlas_file.getvalue())
        package.writestr('clip.webm', Path('tests/fixtures/renderer.webm').read_bytes())
        package.writestr('css/look.css', LOOK)
        if 'privateFiles' in extra:
            package.writestr('lore.json', json.dumps({'name': 'Lore', 'packs': [{'id': 'chapters', 'label': 'Chapters', 'type': 'journal_pack',
                'entries': [{'id': 'prologue', 'name': 'Prologue', 'content': 'The road ends at a gate.'}]}]}))
            package.writestr('art/mark.svg', ICON)
            for name in ('books/open.pdf', 'books/secret.pdf'): package.writestr(name, os.environ['MODULE_API_PDF'].encode())
    host().install_local(archive.getvalue(), expected_type='system' if 'system' in extra else 'module')
campaign.system = 'fixture.system'; campaign.save(update_fields=['system'])
modules = ModuleSet.objects.get(campaign=campaign)
modules.modules = {**modules.modules, 'fixture.system': '1.0.0'}
modules.save(update_fields=['modules'])

result = {'sessions': {}}
player = campaign.memberships.get(role='player').user
other = User.objects.create_user('second@module-api.test', secrets.token_urlsafe(20), name='Second', role='participant')
member = Membership.objects.create(campaign=campaign, user=other, role='player')
Onboarding.objects.create(membership=member, dismissed=True, player_shown_at=timezone.now())
client = Client(); client.force_login(other)
result['sessions']['second'] = {'name': settings.SESSION_COOKIE_NAME, 'value': client.cookies[settings.SESSION_COOKIE_NAME].value}
scene = Broadcast.objects.get(campaign=campaign).scene
hero = Actor.objects.create(campaign=campaign, name='Hero', type='hero', permissions={str(player.pk): 'owner'}, data={'health': 5, 'token': {'size': 1, 'display': {'name': True}}})
monster = Actor.objects.create(campaign=campaign, name='Lurking monster', type='monster', data={'token': {'size': 1, 'display': {'name': True}}})
item = Item.objects.create(campaign=campaign, name='Rope', type='gear', system_id='fixture.system', data={'length': 10}, permissions={str(player.pk): 'owner'})
result.update(scene=str(scene.pk), cell=geometry(scene)[0], hero=str(hero.pk), monster=str(monster.pk), item=str(item.pk), player=str(player.pk), second=str(other.pk),
    heroToken=str(Token.objects.create(scene=scene, actor=hero, grid_x=2, grid_y=2).pk),
    monsterToken=str(Token.objects.create(scene=scene, actor=monster, grid_x=4, grid_y=2, hidden=True).pk))
# Silent PCM exercises the mixer without distributing musical material.
sound = BytesIO()
with wave.open(sound, 'wb') as audio:
    audio.setnchannels(1); audio.setsampwidth(2); audio.setframerate(8000); audio.writeframes(bytes(8000 * 2 * 30))
track = Track(campaign=campaign, name='Silent presentation fixture', kind='effect', content_type='audio/wav', duration=30)
track.file.save('presentation.wav', ContentFile(sound.getvalue()), save=True)
result['presentationTrack'] = str(track.pk)
# A hexagonal scene whose fog leaves only a square around the hero open.
hexes = Scene.objects.create(campaign=campaign, name='Hexes under fog', width=512, height=512,
    settings={**deepcopy(scene.settings), 'gridType': 'hex-vertical', 'gridSize': 60, 'gridOffsetX': 20, 'gridOffsetY': 10, 'initialView': {'x': 0, 'y': 0, 'scale': 1}})
picture = BytesIO(); Image.new('RGB', (512, 512), '#605840').save(picture, 'WEBP')
Tile(scene=hexes, lod=0, x=0, y=0).file.save(f'{hexes.pk}.webp', ContentFile(picture.getvalue()), save=True)
SceneState.objects.create(scene=hexes, lighting={'mode': 'manual', 'darkness': 0, 'lights_out': False},
    fog={'enabled': True, 'baseline': 'hide_all', 'version': 2, 'ops': [{'mode': 'reveal', 'shape': 'square', 'geom': {'center_x_cells': 2.5, 'center_y_cells': 2.5, 'size_cells': 4}}]})
result.update(hexes=str(hexes.pk), hexToken=str(Token.objects.create(scene=hexes, actor=hero, grid_x=2, grid_y=round(3**-.5 + 2 * 3**.5 / 2 - .5, 6)).pk))
print('FIXTURE=' + json.dumps(result))
'''


def prepare(campaign):
    done = subprocess.run([sys.executable, '-B', '-X', 'utf8', 'manage.py', 'shell', '-c', SETUP], cwd=harness.ROOT,
                          env={**os.environ, 'MODULE_API_CAMPAIGN': campaign, 'MODULE_API_PDF': sample_pdf().decode()}, capture_output=True, text=True)
    if done.returncode:
        raise RuntimeError(done.stderr)
    return json.loads(next(line for line in done.stdout.splitlines() if line.startswith('FIXTURE=')).removeprefix('FIXTURE='))


def check_browser(base, seed, output, executable, db_snapshot):
    from playwright.sync_api import expect, sync_playwright
    campaign, data = seed['campaign'], prepare(seed['campaign'])
    sessions = {**seed['sessions'], **data['sessions']}
    errors, cases, console = [], [], {}
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(**({'executable_path': str(executable)} if executable else {}))
        pages = {}
        try:
            def open_table(role, **options):
                context = browser.new_context(viewport={'width': 1440, 'height': 1000}, **options)
                context.add_cookies([{**sessions[role], 'url': base}])
                context.add_init_script('''window.frames_=[];const Native=WebSocket;window.WebSocket=class extends Native{
                  constructor(...args){super(...args);window.sockets_=[...(window.sockets_??[]),this];this.addEventListener('message',event=>window.frames_.push(event.data));}};''')
                page = context.new_page()
                page.set_default_timeout(8000)
                page.on('pageerror', lambda error: errors.append(f'{role}: {error}'))
                page.on('console', lambda line: console.setdefault(role, []).append(line.text) if line.type == 'error' else None)
                page.goto(f'{base}/game/{campaign}')
                ready(page)
                return page

            def ready(page):
                page.wait_for_function('!!window.gravewrightRealtime && !!window.gravewrightMaps?.board?.viewport()')

            for role in ('gm', 'player', 'second', 'streamer'):
                pages[role] = open_table(role)
            gm, player, second, streamer = (pages[name] for name in ('gm', 'player', 'second', 'streamer'))
            gm.evaluate('id=>gravewright.maps.navigate({mapId:id})', data['scene'])
            gm.wait_for_function('id=>gravewrightMaps.current?.id===id', arg=data['scene'])

            def activate(change):
                gm.evaluate('''async ({id,change})=>{const state=await gravewright.modules.state(id);
                  const modules=Object.fromEntries(state.modules.map(row=>[row.id,row.version]));
                  for(const [name,on] of Object.entries(change)) if(on) modules[name]='1.0.0'; else delete modules[name];
                  await gravewright.modules.configure(id,{modules,replacements:{},expectedRevision:state.moduleSetRevision});}''',
                            {'id': campaign, 'change': change})

            def start():
                # A failing module and one for the previous API do not stop the others.
                activate({'fixture.areas': True, 'fixture.broken': True, 'fixture.previous': True})
                for page in pages.values():
                    page.wait_for_function('!!window.fx')
                    assert page.evaluate('fx.version') == '1.0.0'
                    page.evaluate('()=>{window.entered=0;fx.onReady(()=>{entered++;});fx.onReady(()=>{entered+=10;}).remove();}')
                    if page is second:
                        # This player still has the entry window open: the table is not ready behind it.
                        entry = page.locator('.entry-preferences-modal')
                        expect(entry).to_be_visible(); assert page.evaluate('entered') == 0
                        entry.locator('header [data-close]').click()
                    page.wait_for_function('entered===1')
                    assert page.evaluate('window.previousStarted') is None
                assert [pages[r].evaluate('fx.me.role') for r in pages] == ['gm', 'player', 'player', 'streamer']
                for role in pages:
                    assert any('Intentional setup failure' in line for line in console[role]), console
                cases.append('Four members start the module; a failing module and one of the previous API leave it alone')

            def toolbar():
                # Toolbar: the GM's workspace button swaps the bottom bar; players have none.
                for page in pages.values():
                    page.evaluate('''()=>{window.toolChanges=[];fx.toolbar.onChange(tool=>toolChanges.push(tool));
                      window.shout=0;window.bar=fx.toolbar.addButton({label:'Theater',icon:'mark.svg',key:'Shift+Y',tools:[
                        {id:'speak',label:'Speak',icon:'mark.svg'},{id:'cast',label:'Cast'},{id:'clear',label:'Clear all',run:()=>{shout++;}}]});}''')
                button = gm.locator('.game-menubar__layers [data-module="fixture.areas"]')
                expect(button).to_have_count(1)
                for page in (player, second, streamer):
                    expect(page.locator('.game-menubar [data-module="fixture.areas"]')).to_have_count(0)
                button.click()
                group = gm.locator('.game-dock__group[data-module="fixture.areas"]')
                expect(group).to_be_visible()
                assert gm.evaluate('fx.toolbar.tool') == 'speak'
                group.get_by_role('button', name='Cast', exact=True).click()
                gm.wait_for_function("fx.toolbar.tool==='cast'")
                group.get_by_role('button', name='Clear all').click()
                gm.wait_for_function('shout===1')
                assert gm.evaluate('fx.toolbar.tool') == 'cast'
                gm.screenshot(path=str(output / 'toolbar.png'))
                gm.locator('.game-menubar__layers > button').first.click()
                expect(group).to_be_hidden()
                gm.locator('body').press('Shift+Y')
                expect(group).to_be_visible()
                gm.evaluate("bar.update({badge:3,label:'Stage'})")
                expect(button).to_contain_text('Stage'); expect(button).to_contain_text('3')
                gm.evaluate("fx.toolbar.select('game:select')")
                expect(group).to_be_hidden()
                assert gm.evaluate('toolChanges.at(-1)') == 'game:select'
                cases.append('A workspace button swaps the bottom bar for the GM only, by click, shortcut and code')

            def chat():
                # Chat: sections, buttons, commands, cards and their actions.
                for page in pages.values():
                    page.evaluate('''()=>{window.chat={open:0,close:0,messages:[],acts:[],rolls:[],said:[]};
                      fx.chat.onOpen(()=>{chat.open++;}); fx.chat.onClose(()=>{chat.close++;});
                      fx.chat.addButton({label:'Everyone here',icon:'mark.svg',for:'everyone',run(){chat.acts.push('all');}});
                      fx.chat.addButton('GM here',()=>chat.acts.push('gm'));
                      fx.chat.addSection(root=>{root.textContent='Chat section';},{title:'Notes',for:'everyone',position:'top'});
                      fx.chat.onMessage(message=>{chat.messages.push(message.text);});
                      fx.dice.onRoll(message=>{chat.rolls.push(message.roll);});
                      fx.chat.command('shout',({text})=>{chat.said.push(text);});
                      fx.chat.action('accept',({message,data})=>{chat.acts.push([message.id,data]);});}''')
                    if not page.locator('#chat-log').is_visible():
                        page.evaluate('fx.chat.open()')
                    expect(page.locator('#chat-panel .gw-area--top')).to_contain_text('Chat section')
                expect(gm.locator('#chat-panel .gw-area__button')).to_have_count(2)
                expect(player.locator('#chat-panel .gw-area__button')).to_have_text(['Everyone here'])
                expect(streamer.locator('#chat-panel .gw-area__button')).to_have_count(0)
                identifier = gm.evaluate('''async()=>{const saved=await fx.chat.addCard({title:'Ambush',text:'The bushes move.',
                  buttons:[{label:'Accept',action:'accept',data:{dc:12},for:'everyone'},{label:'Settle',action:'accept',for:'gm'}]});return saved.id;}''')
                card = player.locator(f'[data-message-id="{identifier}"]')
                expect(card.locator('.chat-card')).to_contain_text('Ambush')
                expect(card.locator('.gw-area__button')).to_have_text(['Accept'])
                expect(gm.locator(f'[data-message-id="{identifier}"] .gw-area__button')).to_have_count(2)
                expect(streamer.locator(f'[data-message-id="{identifier}"] .gw-area__button')).to_have_count(0)
                card.get_by_role('button', name='Accept').click()
                player.wait_for_function('id=>JSON.stringify(chat.acts.at(-1))===JSON.stringify([id,{dc:12}])', arg=identifier)
                box = player.locator('#chat-panel textarea, #chat-panel [name=text]').first
                box.fill('/shout hello there'); box.press('Enter')
                player.wait_for_function("chat.said[0]==='hello there'")
                assert gm.evaluate('chat.said') == []
                gm.evaluate("gravewrightRealtime.roll({expression:'1d4',label:'Test',visibility:'public'})")
                for page in pages.values():
                    page.wait_for_function('chat.rolls.length===1')
                gm.evaluate("gravewrightRealtime.roll({expression:'1d4',visibility:'gm'})")
                gm.wait_for_function('chat.rolls.length===2')
                gm.screenshot(path=str(output / 'chat-gm.png')); player.screenshot(path=str(output / 'chat-player.png'))
                assert player.evaluate('chat.rolls.length') == 1
                # A removed message ends what modules put in it, on every page.
                for page in pages.values():
                    page.evaluate('()=>{window.gone=[];fx.chat.onMessage(message=>()=>gone.push(message.id));}')
                removed = gm.evaluate("async()=>(await fx.chat.send('Removed soon')).id")
                for page in pages.values():
                    expect(page.locator(f'[data-message-id="{removed}"]')).to_have_count(1)
                gm.evaluate('id=>gravewright.chat.remove(id)', removed)
                for page in pages.values():
                    page.wait_for_function('id=>gone.includes(id)', arg=removed)
                # Another drawing of a result, and back.
                gm.evaluate('''()=>{window.dice=fx.dice.replace((root,message)=>{root.textContent='Total '+message.roll.total;});
                  window.diceButton=fx.dice.addButton('Apply',({roll})=>{chat.acts.push(roll.total);});}''')
                expect(gm.locator('#chat-log .gw-area__replacement')).to_have_count(2)
                expect(gm.locator('#chat-log .gw-area__replacement').first).to_contain_text('Total')
                gm.locator('#chat-log [data-roll-result]').first.get_by_role('button', name='Apply').click()
                gm.wait_for_function("Number.isInteger(chat.acts.at(-1))")
                gm.screenshot(path=str(output / 'dice.png'))
                gm.evaluate('()=>{dice.remove();diceButton.remove();}')
                expect(gm.locator('#chat-log .gw-area__replacement')).to_have_count(0)
                expect(gm.locator('#chat-log [data-roll-result]').first).to_be_visible()
                cases.append('Chat sections, buttons, cards, actions, commands and rolls reach only who may see them')

            def sheets():
                # Sheets: the system draws its heroes; other modules add to them.
                for page in (gm, player):
                    page.evaluate('''()=>{window.sheets=[];
                      fx.sheet.onOpen(sheet=>{sheets.push([sheet.kind,(sheet.actor??sheet.item).name]);sheet.addTab('Powers',root=>{root.textContent='Powers tab';});});
                      fx.sheet.addButton({label:'Bless',icon:'mark.svg',for:'everyone',run({sheet}){window.blessed=sheet.actor?.name??sheet.item.name;}});
                      fx.sheet.addSection((root,sheet)=>{root.textContent='Section of '+(sheet.actor??sheet.item).name;},{title:'Extra',for:'everyone'});}''')
                    page.evaluate('id=>fx.sheet.open(id)', data['hero'])
                    sheet = page.locator('.actor-directory__sheet')
                    expect(sheet.get_by_role('heading', name='System sheet of Hero')).to_be_visible()
                    expect(sheet.locator('.gw-area__section')).to_contain_text('Section of Hero')
                    sheet.get_by_role('button', name='Bless').click()
                    page.wait_for_function("blessed==='Hero'")
                player_sheet, gm_sheet = player.locator('.actor-directory__sheet'), gm.locator('.actor-directory__sheet')
                player_sheet.locator('[data-health]').fill('9'); player_sheet.locator('[data-health]').press('Tab')
                expect(gm_sheet.locator('[data-health]')).to_have_value('9')
                gm.screenshot(path=str(output / 'sheet.png'))
                assert gm_sheet.evaluate('''el=>{const box=el.getBoundingClientRect(),section=el.querySelector('.gw-area__section').getBoundingClientRect();return section.bottom<=box.bottom+1;}''')
                gm_sheet.get_by_role('tab', name='Powers').click()
                expect(gm_sheet.get_by_text('Powers tab')).to_be_visible()
                expect(gm_sheet.locator('[data-health]')).to_be_hidden()
                gm.screenshot(path=str(output / 'sheet-tab.png'))
                gm_sheet.get_by_role('tab', name='Powers').press('ArrowLeft')
                expect(gm_sheet.locator('[data-health]')).to_be_visible()
                # A module may hold a sheet open until its work is saved.
                gm.evaluate('''()=>{window.held=fx.sheet.onOpen(sheet=>{sheet.beforeClose(()=>{if(!window.letGo) throw Error('Unsaved review change');});});}''')
                gm_sheet.locator('[data-window=close]').click()
                expect(gm_sheet.get_by_role('alert').filter(has_text='Unsaved review change')).to_be_visible()
                gm.evaluate('()=>{window.letGo=true;}')
                for page in (gm, player):
                    page.locator('.actor-directory__sheet [data-window=close]').click()
                    expect(page.locator('.actor-directory__sheet')).to_have_count(0)
                gm.evaluate('id=>fx.sheet.open(id)', data['monster'])
                expect(gm_sheet.locator('.gw-area__section')).to_contain_text('Section of Lurking monster')
                expect(gm_sheet.locator('.gw-area__replacement')).to_have_count(0)
                gm.screenshot(path=str(output / 'sheet-native.png'))
                gm_sheet.locator('[data-window=close]').click()
                gm.evaluate('id=>fx.sheet.open({item:id})', data['item'])
                item_sheet = gm.locator('.item-sheet')
                expect(item_sheet.locator('.gw-area__section')).to_contain_text('Section of Rope')
                gm.screenshot(path=str(output / 'sheet-item.png'))
                # A tab or a replacement of an item keeps the title bar and the module buttons.
                item_sheet.get_by_role('tab', name='Powers').click()
                expect(item_sheet.locator('[data-close]')).to_be_visible(); expect(item_sheet.get_by_role('button', name='Bless')).to_be_visible()
                expect(item_sheet.locator('[name=name]')).to_be_hidden()
                item_sheet.locator('[data-close]').click(); expect(item_sheet).to_have_count(0)
                gm.evaluate('''()=>{window.tries=0;window.gear=fx.sheet.replace(['gear'],(root,sheet)=>{if(!tries++)throw Error('Intentional first failure');root.textContent='Drawn '+sheet.item.name;});
                  window.never=fx.sheet.replace(['scroll'],root=>{root.textContent='Wrong type';});}''')
                gm.evaluate('id=>fx.sheet.open({item:id})', data['item'])
                gm.wait_for_function('tries===1')
                expect(item_sheet.locator('[name=name]')).to_be_visible(); expect(item_sheet.locator('.gw-area__replacement')).to_have_count(0)
                item_sheet.locator('[data-close]').click(); expect(item_sheet).to_have_count(0)
                gm.evaluate('id=>fx.sheet.open({item:id})', data['item'])
                expect(item_sheet.locator('.gw-area__replacement')).to_have_text('Drawn Rope')
                expect(item_sheet.locator('[name=name]')).to_be_hidden(); expect(item_sheet.locator('[type=submit]')).to_be_hidden()
                expect(item_sheet.get_by_role('button', name='Bless')).to_be_visible()
                box, inside = item_sheet.bounding_box(), item_sheet.locator('.gw-area__replacement').bounding_box()
                assert inside['y'] >= item_sheet.locator('header').first.bounding_box()['y'] + 20 and inside['y'] + inside['height'] <= box['y'] + box['height'] + 1, (box, inside)
                gm.screenshot(path=str(output / 'sheet-item-replaced.png'))
                gm.evaluate('()=>{gear.remove();never.remove();}')
                expect(item_sheet.locator('[name=name]')).to_be_visible()
                item_sheet.locator('[data-close]').click()
                expect(item_sheet).to_have_count(0)
                # The size a module gives a window, the one its person prefers, and a name changed elsewhere.
                gm.evaluate('''()=>{window.sized=fx.sheet.onOpen(sheet=>{window.sizedSheet=sheet;sheet.size(sheet.kind==='item'?{width:520,height:'content'}:{width:700,height:500});});}''')
                gm.evaluate('id=>fx.sheet.open(id)', data['hero'])
                box = lambda locator: [round(value) for key, value in locator.bounding_box().items() if key in ('width', 'height')]
                expect(gm_sheet).to_have_attribute('data-gw-sized', 'fixed')
                assert box(gm_sheet) == [700, 500], box(gm_sheet)
                assert gm.evaluate("()=>{try{sizedSheet.size({width:5000});return null;}catch(error){return error.code;}}") == 'invalid_data'
                gm.evaluate("()=>{const sheet=document.querySelector('.actor-directory__sheet');sheet.style.width='610px';}")
                assert box(gm_sheet)[0] == 610
                gm.evaluate('''async id=>{const view=await gravewright.actors.sheet(id);
                  await gravewright.actors.saveSheet({actorId:id,name:'Renamed hero',version:view.version,sheetVersion:view.sheetVersion,data:view.data});}''', data['hero'])
                expect(gm_sheet.locator('header strong').first).to_have_text('Renamed hero')
                gm.evaluate('''async id=>{const view=await gravewright.actors.sheet(id);
                  await gravewright.actors.saveSheet({actorId:id,name:'Hero',version:view.version,sheetVersion:view.sheetVersion,data:view.data});}''', data['hero'])
                expect(gm_sheet.locator('header strong').first).to_have_text('Hero')
                gm.evaluate('sized.remove()'); gm_sheet.locator('[data-window=close]').click()
                gm.evaluate('''()=>{window.sized=fx.sheet.replace(['gear'],(root,sheet)=>{sheet.size({width:520,height:'content'});const p=document.createElement('p');p.style.height='150px';p.textContent=sheet.item.name;root.append(p);});}''')
                gm.evaluate('id=>fx.sheet.open({item:id})', data['item'])
                expect(item_sheet.locator('.gw-area__replacement')).to_have_text('Rope')
                assert box(item_sheet)[0] == 520 and 180 < box(item_sheet)[1] < 420, box(item_sheet)
                gm.evaluate('''async id=>{const item=await gravewright.items.get(id);await gravewright.items.update({id,version:item.version,name:'Long rope',data:item.data});}''', data['item'])
                expect(item_sheet.locator('header strong')).to_have_text('Long rope')
                gm.evaluate("()=>{document.querySelector('.item-sheet .gw-area__replacement p').style.height='3000px';}")
                assert box(item_sheet.locator('.gw-area__replacement'))[1] == 680 and box(item_sheet)[1] <= 968, box(item_sheet)
                gm.evaluate('''async id=>{const item=await gravewright.items.get(id);await gravewright.items.update({id,version:item.version,name:'Rope',data:item.data});}''', data['item'])
                item_sheet.locator('[data-close]').click(); gm.evaluate('sized.remove()')
                cases.append('Sheets of heroes, monsters and items open with the system body, buttons, sections and tabs')

            def live():
                # Live values: audiences are applied before delivery and state survives a reload.
                for page in pages.values():
                    page.evaluate('''()=>{window.speech=[];window.scene_=fx.live.value('speech',{audience:'everyone'});scene_.onChange(value=>speech.push(value));
                      window.cast=fx.live.list('cast',{audience:'everyone'});cast.onChange(({items})=>{window.castItems=items;});}''')
                gm.evaluate("scene_.set({text:'Everybody hears this'})")
                for page in pages.values():
                    page.wait_for_function("speech.at(-1)?.text==='Everybody hears this'")
                gm.evaluate("token=>fx.live.value('whisper',{audience:{seesToken:token}}).set({text:'Hidden monster speaks'})", data['monsterToken'])
                gm.evaluate("id=>fx.live.value('note',{audience:{players:[id]}}).set({text:'Only for the second player'})", data['second'])
                gm.evaluate("cast.add({name:'Bard'})"); gm.evaluate("cast.add({name:'Knight'})")
                second.wait_for_function("fx.live.value('note').get()?.text==='Only for the second player'")
                for page in pages.values():
                    page.wait_for_function('castItems?.length===2')
                for role in ('player', 'second', 'streamer'):
                    frames = pages[role].evaluate('frames_.join("\\n")')
                    assert 'Hidden monster speaks' not in frames, role
                    assert ('Only for the second player' in frames) == (role == 'second'), role
                    assert 'Lurking monster' not in frames, role
                refused = player.evaluate("scene_.set({text:'Mine'}).then(()=>null,error=>error.code)")
                assert refused in ('permission_denied', 'forbidden'), refused
                gm.evaluate("scene_.set({text:'Brief'},{expires:900})")
                player.wait_for_function("speech.at(-1)?.text==='Brief'")
                player.wait_for_function('speech.at(-1)===null', timeout=4000)
                gm.evaluate("scene_.set({text:'Still here'})")
                player.wait_for_function("speech.at(-1)?.text==='Still here'")
                cases.append('Live values reach their audience only, in the socket traffic too, and end together')

            def styles():
                # Styles: a file or an object reaches only the item it was given to, everywhere.
                def css(locator, name):
                    return locator.evaluate('(el,name)=>getComputedStyle(el).getPropertyValue(name)', name)
                blue, red, green = 'rgb(10, 60, 90)', 'rgb(200, 0, 0)', 'rgb(0, 120, 0)'
                if not gm.locator('#chat-log').is_visible():
                    gm.evaluate('fx.chat.open()')
                gm.evaluate('''async()=>{window.look=fx.styles.load('css/look.css');await look.ready;
                  window.st={plain:fx.chat.addButton('Untouched',()=>{}),file:fx.chat.addButton('From file',()=>{}).style(look),
                    rules:fx.chat.addButton('From rules',()=>{}).style({backgroundColor:'rgb(200, 0, 0)',hover:{backgroundColor:'rgb(0, 120, 0)'},position:'relative',zIndex:3}),
                    both:fx.chat.addButton('Both',()=>{}).style(look,{backgroundColor:'rgb(200, 0, 0)'}),
                    section:fx.chat.addSection(root=>{root.innerHTML='<p>Inside</p>';},{title:'Styled'}).style(look),
                    bar:fx.toolbar.addButton({label:'Styled tools',tools:[{id:'one',label:'One',style:{backgroundColor:'rgb(200, 0, 0)'}},{id:'two',label:'Two'}]}).style(look),
                    menu:fx.map.addMenu('Styled entry',()=>{}).style({backgroundColor:'rgb(200, 0, 0)'}),
                    pin:fx.map.attach({x:120,y:120},Object.assign(document.createElement('p'),{textContent:'Styled pin'})).style(look),
                    win:fx.screen.window({title:'Styled window',render(root){root.innerHTML='<p>Body</p>';}}).style(look,{borderColor:'rgb(200, 0, 0)'}).open()};}''')
                button = lambda name: gm.locator('#chat-panel .gw-area__button', has_text=name)
                assert css(button('Untouched'), 'background-color') not in (blue, red) and css(gm.locator('body'), 'visibility') == 'visible'
                assert css(button('Untouched'), 'text-decoration-line') == 'none'
                assert css(button('From file'), 'background-color') == blue
                assert '/css/' not in css(button('From file'), 'background-image') and css(button('From file'), 'background-image').endswith('/mark.svg")')
                assert css(button('From file'), 'animation-name') == 'fixture-pulse'
                assert [css(button('From rules'), name) for name in ('background-color', 'z-index')] == [red, '3']
                assert [css(button('Both'), name) for name in ('background-color', 'animation-name')] == [red, 'fixture-pulse']
                button('From rules').hover()
                gm.wait_for_function("color=>getComputedStyle([...document.querySelectorAll('#chat-panel .gw-area__button')].find(el=>el.textContent==='From rules')).backgroundColor===color", arg=green)
                section = gm.locator('#chat-panel .gw-area__section', has_text='Styled')
                assert css(section, 'background-color') == blue and css(section.locator('p'), 'text-decoration-line') == 'underline'
                assert css(gm.get_by_text('Styled pin'), 'background-color') == blue
                window = gm.locator('.gw-module-window')
                assert css(window, 'background-color') == blue and css(window, 'border-top-color') == red
                top = gm.locator('.game-menubar__layer', has_text='Styled tools')
                assert css(top, 'background-color') == blue
                top.click()
                assert css(gm.locator('[data-module-tool=one]'), 'background-color') == red and css(gm.locator('[data-module-tool=two]'), 'background-color') != red
                gm.evaluate("()=>st.bar.update({label:'Styled tools',badge:2})")
                assert css(top, 'background-color') == blue and css(gm.locator('[data-module-tool=one]'), 'background-color') == red
                gm.screenshot(path=str(output / 'styles.png'))
                gm.evaluate("()=>{st.win.close();fx.toolbar.select('game:select');}")
                place = gm.evaluate("()=>{const box=document.querySelector('.game-board__surface').getBoundingClientRect(),p=fx.map.toScreen({x:300,y:100});return {x:box.x+p.x,y:box.y+p.y};}")
                gm.mouse.click(place['x'], place['y'], button='right')
                assert css(gm.get_by_role('menuitem', name='Styled entry'), 'background-color') == red
                gm.keyboard.press('Escape')
                # A hidden button stays hidden whatever its style says, and null gives the table's look back.
                gm.evaluate("()=>{st.plain.style({display:'flex'});st.plain.update({when:()=>false});st.both.style(null);st.rules.style({backgroundColor:null});}")
                expect(button('Untouched')).to_be_hidden()
                assert css(button('Both'), 'background-color') not in (blue, red) and css(button('From rules'), 'background-color') != red
                # A card keeps the name of its file: every reader sees it, also after a reload.
                identifier = gm.evaluate("async()=>(await fx.chat.addCard({title:'Styled card',style:look,buttons:[{label:'Go',action:'go'}]})).id")
                other = gm.evaluate("async()=>(await fx.chat.addCard({title:'Plain card'})).id")
                for page in pages.values():
                    if not page.locator('#chat-log').is_visible():
                        page.evaluate('fx.chat.open()')
                    page.wait_for_function("([id,color])=>getComputedStyle(document.querySelector(`[data-message-id=\"${id}\"]`)).backgroundColor===color", arg=[identifier, blue])
                    assert css(page.locator(f'[data-message-id="{other}"]'), 'background-color') != blue
                player.reload(); ready(player); player.wait_for_function('!!window.fx')
                if not player.locator('#chat-log').is_visible():
                    player.evaluate('fx.chat.open()')
                player.wait_for_function("([id,color])=>getComputedStyle(document.querySelector(`[data-message-id=\"${id}\"]`)).backgroundColor===color", arg=[identifier, blue])
                # A window moved to its own browser window takes its style, and changes reach it there.
                gm.evaluate('st.win.open()')
                with gm.context.expect_page() as popup:
                    gm.locator('.gw-module-window [data-frame-action=detach]').click()
                popup = popup.value
                moved = popup.locator('.gw-module-window')
                assert css(moved, 'background-color') == blue
                gm.evaluate("()=>st.win.style({backgroundColor:'rgb(200, 0, 0)'})")
                assert css(moved, 'background-color') == red
                popup.close()
                gm.evaluate("()=>{st.win.close();for(const one of Object.values(st)) one.remove?.();}")
                assert gm.evaluate("document.querySelectorAll('style[data-gw-rules]').length") <= 2
                for wrong in ("fx.chat.addButton('X',()=>{}).style('css/look.css')", "fx.chat.addCard({title:'x',style:'css/look.css'})"):
                    assert gm.evaluate(f"async()=>{{try{{await {wrong};return null;}}catch(error){{return error.code;}}}}") == 'invalid_data'
                cases.append('Styles reach only their item: buttons, sections, tools, menus, windows, attachments and cards')

            def screen():
                # Screen: windows, forms, questions and the shared stage.
                gm.evaluate('''()=>{window.win=fx.screen.window({title:'Module window',width:360,render(root){
                  root.append(fx.screen.form({fields:[{id:'name',type:'text',label:'Name',required:true},{id:'long',type:'textarea',label:'Text'},{id:'size',type:'range',label:'Size',min:1,max:5,default:2},
                    {id:'on',type:'toggle',label:'Loud'},{id:'kind',type:'select',label:'Kind',options:['a','b']},{id:'who',type:'actor',label:'Actor'},{id:'color',type:'color',label:'Color'}],
                    submit:{label:'Send',run(values){window.sent=values;if(values.name==='bad') throw Error('Rejected name');}}}));},onClose(){window.winClosed=true;}});win.open();}''')
                window = gm.locator('.gw-module-window')
                expect(window).to_be_visible()
                expect(window.locator('header [data-frame-action], header [data-window], header button')).to_have_count(4)
                window.get_by_label('Name').fill('bad'); window.get_by_role('button', name='Send').click()
                expect(window.get_by_role('alert').first).to_have_text('Rejected name')
                gm.screenshot(path=str(output / 'window.png'))
                window.get_by_label('Name').fill('Bard'); window.get_by_label('Actor').select_option(label='Hero')
                window.get_by_role('button', name='Send').click()
                gm.wait_for_function("sent.name==='Bard'")
                sent = gm.evaluate('sent')
                assert sent['size'] == 2 and sent['on'] is False and sent['who'] == data['hero'], sent
                gm.keyboard.press('Escape')
                expect(window).to_have_count(0); gm.wait_for_function('winClosed===true')
                # A window that is busy stays open to every way of closing it, until it is done or forced.
                for kind in ('window', 'modal'):
                    gm.evaluate('''kind=>{window.busy=true;window.asked=0;window.ended=0;
                      window.held=fx.screen[kind]({title:'Busy',render(root){root.append(document.createElement('p'));},
                        canClose(){asked++;return !busy;},onClose(){ended++;}});held.open();}''', kind)
                    held = gm.locator('.gw-module-window')
                    held.locator('header [data-close]').click(); gm.keyboard.press('Escape'); gm.evaluate('held.close()')
                    assert gm.evaluate('[held.isOpen,ended,asked>=3]') == [True, 0, True], kind
                    expect(held).to_be_visible()
                    gm.evaluate('busy=false'); gm.keyboard.press('Escape')
                    expect(held).to_have_count(0); assert gm.evaluate('[held.isOpen,ended]') == [False, 1], kind
                    gm.evaluate("kind=>{busy=true;held=fx.screen[kind]({title:'Busy',render(){},canClose:()=>!busy,onClose(){ended++;}});held.open();held.close(true);}", kind)
                    expect(held).to_have_count(0); assert gm.evaluate('ended') == 2, kind
                    # A save the window waits for: asked once, kept when it fails, closed when it works.
                    gm.evaluate('''kind=>{window.asked=0;window.ended=0;window.left=[];
                      held=fx.screen[kind]({title:'Saving',render(root){root.append(document.createElement('p'));},
                        canClose(){asked++;return new Promise((yes,no)=>{window.saved=yes;window.unsaved=no;});},onClose(){ended++;}});held.open();}''', kind)
                    held.locator('header [data-close]').click(); gm.keyboard.press('Escape'); gm.evaluate('()=>{held.close().then(gone=>left.push(gone));}')
                    assert gm.evaluate('[held.isOpen,asked,left.length]') == [True, 1, 0], kind
                    expect(held.locator('header [data-close]')).to_have_attribute('aria-busy', 'true')
                    gm.evaluate("unsaved(Error('Not saved'))"); gm.wait_for_function('left[0]===false')
                    expect(gm.get_by_text('Not saved')).to_be_visible()
                    assert gm.evaluate('[held.isOpen,ended]') == [True, 0], kind
                    gm.evaluate('()=>{held.close().then(gone=>left.push(gone));saved();}'); gm.wait_for_function('left[1]===true')
                    expect(held).to_have_count(0); assert gm.evaluate('[ended,asked]') == [1, 2], kind
                # Windows and modals leave the map while a module works on it, and come back.
                gm.evaluate('''()=>{window.under=fx.screen.window({title:'Under',render(root){root.append(document.createElement('p'));}});under.open();
                  window.over=fx.screen.modal({title:'Over',render(root){root.append(document.createElement('input'));}});
                  window.first=document.activeElement.localName;
                  window.point=undefined;fx.screen.aside(()=>fx.map.pick('point')).then(value=>{point=value;});}''')
                assert gm.evaluate('first') == 'input'
                expect(gm.locator('.gw-map-pick')).to_be_visible()
                for name in ('Under', 'Over'): expect(gm.locator('.gw-module-window').filter(has_text=name)).not_to_be_visible()
                box = gm.locator('.gw-map-pick').bounding_box()
                gm.mouse.click(box['x'] + box['width'] / 2, box['y'] + box['height'] / 2)
                gm.wait_for_function('Number.isFinite(point?.x)')
                for name in ('Under', 'Over'): expect(gm.locator('.gw-module-window').filter(has_text=name)).to_be_visible()
                assert gm.evaluate("fx.screen.aside(()=>{throw Error('stop');}).catch(error=>error.message)") == 'stop'
                expect(gm.locator('.gw-module-window').filter(has_text='Over')).to_be_visible()
                gm.evaluate('over.close();under.close()'); expect(gm.locator('.gw-module-window')).to_have_count(0)
                gm.evaluate("()=>{window.answer=undefined;fx.screen.confirm({title:'Remove the cast',name:'Bard'}).then(value=>{answer=value;});}")
                expect(gm.locator('.removal-modal')).to_be_visible()
                gm.screenshot(path=str(output / 'confirm.png'))
                gm.keyboard.press('Escape'); gm.wait_for_function('answer===false')
                for page in pages.values():
                    page.evaluate('''()=>{window.stage=fx.screen.stage({source:fx.live.value('stage'),backdrop:'blur',cover:'table',enter:150,exit:150,
                      render(root,value){const p=document.createElement('p');p.style.cssText='font-size:32px;color:#fff';p.textContent=value.text;root.append(p);}});}''')
                gm.evaluate("fx.live.value('stage',{audience:'everyone'}).set({text:'The curtain rises'})")
                for page in pages.values():
                    expect(page.locator('.gw-stage')).to_contain_text('The curtain rises')
                expect(gm.locator('.gw-stage__close')).to_have_count(1)
                expect(player.locator('.gw-stage__close')).to_have_count(0)
                player.wait_for_timeout(300); player.screenshot(path=str(output / 'stage.png'))
                gm.keyboard.press('Escape')
                for page in pages.values():
                    expect(page.locator('.gw-stage')).to_have_count(0)
                cases.append('Windows, forms, the removal question and the shared stage open and close, by keyboard too')

            def map_():
                # Map: picking, points and tokens that move, menus.
                gm.evaluate("()=>{window.picked=undefined;fx.map.pick('point').then(value=>{picked=value;});}")
                expect(gm.locator('.gw-map-pick')).to_be_visible()
                gm.locator('.gw-map-pick').press('ArrowRight'); gm.locator('.gw-map-pick').press('Enter')
                gm.wait_for_function('Number.isFinite(picked?.x)')
                gm.evaluate("()=>{window.picked=undefined;fx.map.pick('token').then(value=>{picked=value;});}")
                gm.locator('.gw-map-pick').press('ArrowRight'); gm.screenshot(path=str(output / 'pick.png')); gm.locator('.gw-map-pick').press('Enter')
                gm.wait_for_function('picked?.id'); assert gm.evaluate('picked.id') in (data['heroToken'], data['monsterToken'])
                gm.evaluate("()=>{window.picked=1;fx.map.pick('point').then(value=>{picked=value;});}")
                gm.keyboard.press('Escape'); gm.wait_for_function('picked===null')
                for page in pages.values():
                    page.evaluate('''({hero,monster})=>{window.moves=[];fx.tokens.onMove(({token})=>moves.push(token.id));
                      const bubble=text=>{const p=document.createElement('div');p.style.cssText='background:#fff;color:#000;padding:8px';p.textContent=text;return p;};
                      fx.tokens.attach(hero,bubble('Hello from the hero'));fx.tokens.attach(monster,bubble('Psst'));
                      fx.map.attach({x:200,y:200},bubble('A place'));}''', {'hero': data['heroToken'], 'monster': data['monsterToken']})
                for page in pages.values():
                    expect(page.get_by_text('Hello from the hero')).to_be_visible()
                    expect(page.get_by_text('A place')).to_be_visible()
                expect(gm.get_by_text('Psst')).to_be_visible()
                for page in (player, second, streamer):
                    expect(page.get_by_text('Psst')).to_be_hidden()
                before = player.get_by_text('Hello from the hero').bounding_box()
                token = gm.evaluate('async id=>(await fx.tokens.list()).find(row=>row.id===id)', data['heroToken'])
                gm.evaluate('({id,version})=>fx.tokens.move({id,version,gridX:5,gridY:5})', {'id': token['id'], 'version': token['version']})
                for page in pages.values():
                    page.wait_for_function('id=>moves.includes(id)', arg=data['heroToken'])
                player.wait_for_timeout(600)
                after = player.get_by_text('Hello from the hero').bounding_box()
                assert after['x'] > before['x'] and after['y'] > before['y'], (before, after)
                player.screenshot(path=str(output / 'map-player.png')); gm.screenshot(path=str(output / 'map-gm.png'))
                gm.evaluate('''()=>{window.menus=[];fx.tokens.addMenu({label:'Make it speak',icon:'mark.svg',run({token}){menus.push(token.id);}});
                  fx.map.addMenu('Mark this place',({point})=>{menus.push(point);});}''')
                place = gm.evaluate("()=>{const box=document.querySelector('.game-board__surface').getBoundingClientRect(),p=fx.map.toScreen({x:300,y:100});return {x:box.x+p.x,y:box.y+p.y};}")
                gm.mouse.click(place['x'], place['y'], button='right')
                entry = gm.get_by_role('menuitem', name='Mark this place')
                expect(entry).to_be_visible(); gm.screenshot(path=str(output / 'menu-map.png')); entry.click()
                gm.wait_for_function('Math.abs(menus[0]?.x-300)<2&&Math.abs(menus[0]?.y-100)<2')
                hero = gm.get_by_role('button', name='Token: Hero', exact=True)
                hero.click(button='right')
                entry = gm.get_by_role('menuitem', name='Make it speak')
                expect(entry).to_be_visible(); gm.screenshot(path=str(output / 'menu-token.png')); entry.click()
                gm.wait_for_function('id=>menus[1]===id', arg=data['heroToken'])
                cases.append('Picking, attachments that follow tokens, and menus work; hidden tokens stay hidden')

            def renderer():
                # Drawing on the map: order around tokens, zoom, drag, fog, scene changes and failures.
                def color(page, x, y, spread=2):
                    # The color at a map point, from the pixels on the screen.
                    page.wait_for_timeout(120)
                    at = page.evaluate("p=>{const box=document.querySelector('.game-board__surface').getBoundingClientRect(),q=fx.map.toScreen(p);return {x:box.x+q.x,y:box.y+q.y};}", {'x': x, 'y': y})
                    shot = Image.open(BytesIO(page.screenshot(clip={'x': at['x'] - spread, 'y': at['y'] - spread, 'width': 2 * spread, 'height': 2 * spread}))).convert('RGB')
                    return tuple(round(value) for value in ImageStat.Stat(shot).mean)

                def near(found, wanted):
                    # The darkness of the scene dims what is drawn, as it does the map.
                    assert all(value > 110 if full else value < 70 for value, full in zip(found, wanted)), (found, wanted)

                drawing = '''({hero,monster})=>{
                  window.drawn=0; window.draw_=()=>{ drawn++;
                    const under=fx.renderer.addLayer({id:'under',position:'belowTokens'}), over=fx.renderer.addLayer({id:'over',position:'aboveTokens'});
                    under.draw({shape:'rect',x:80,y:400,width:60,height:60,anchor:0,fill:'#00FF00'});
                    over.draw({shape:'circle',x:400,y:400,radius:40,fill:'#FF0000'});
                    over.draw({shape:'polygon',points:[{x:300,y:300},{x:360,y:300},{x:330,y:360}],stroke:'#FFFFFF',strokeWidth:4});
                    over.draw({shape:'line',points:[{x:20,y:380},{x:200,y:380}],stroke:'#FFFF00',strokeWidth:6});
                    over.addText({text:'Danger zone',x:250,y:460,size:28,stroke:'#000000'});
                    window.ring=under.draw({shape:'circle',radius:60,fill:'#0000FF'}); ring.attach({token:hero});
                    window.badge=over.addSprite({asset:fx.assets.url('mark.svg'),width:48,height:48}); badge.attach({token:hero},{offset:{x:0,y:-40},scale:'screen'});
                    window.dot=over.draw({shape:'circle',radius:14,fill:'#FF00FF'}); dot.attach({token:hero},{scale:'screen'});
                    window.secret=over.draw({shape:'circle',radius:30,fill:'#00FFFF'}); secret.setFilters([{type:'blur',value:4}]); secret.setMask({shape:'circle',radius:30}); secret.attach({token:monster}); };
                  draw_(); fx.map.onOpen(()=>{ if(!fx.renderer.getLayer('under')) draw_(); }); }'''
                tokens = {'hero': data['heroToken'], 'monster': data['monsterToken']}
                everyone = list(pages.items())
                for _, page in everyone:
                    page.evaluate(drawing, tokens)
                    expect(page.locator('.game-board__overlay canvas')).to_have_count(1)
                place = lambda page, token: page.evaluate("async id=>{const row=(await fx.tokens.list()).find(row=>row.id===id),{grid}=fx.map.scene;return row&&{x:grid.offsetX+(row.gridX+.5)*grid.size,y:grid.offsetY+(row.gridY+.5)*grid.size};}", token)
                hero, monster = place(gm, data['heroToken']), place(gm, data['monsterToken'])
                for role, page in everyone:
                    near(color(page, 110, 430), (0, 255, 0)); near(color(page, 400, 400), (255, 0, 0))
                    # Over the token, and under it only around its edge.
                    near(color(page, hero['x'], hero['y']), (255, 0, 255))
                    page.screenshot(path=str(output / f'renderer-{role}.png'))
                near(color(gm, monster['x'], monster['y']), (0, 255, 255))
                for page in (player, second, streamer):
                    found = color(page, monster['x'], monster['y'])
                    assert not (found[1] > 110 and found[2] > 110 and found[0] < 70), found
                # The wheel zooms: screen sizes stay and map sizes grow.
                box = player.locator('.game-board__surface').bounding_box()
                at = player.evaluate("p=>fx.map.toScreen(p)", hero)
                player.mouse.move(box['x'] + at['x'], box['y'] + at['y']); [player.mouse.wheel(0, -100) for _ in range(5)]
                player.wait_for_function('gravewrightMaps.board.viewport().scale>1.2')
                scale = player.evaluate('gravewrightMaps.board.viewport().scale')
                near(color(player, hero['x'] + 10 / scale, hero['y']), (255, 0, 255))
                found = color(player, hero['x'] + 22 / scale, hero['y'])
                assert not (found[0] > 110 and found[2] > 110 and found[1] < 70), found
                player.screenshot(path=str(output / 'renderer-zoom.png'))
                # A dragged token takes its drawings along before the move is saved.
                if gm.evaluate("fx.toolbar.tool") != 'game:select': gm.evaluate("fx.toolbar.select('game:select')")
                box, at = gm.locator('.game-board__surface').bounding_box(), gm.evaluate("p=>fx.map.toScreen(p)", hero)
                side = -1 if hero['x'] > 256 else 1  # Toward the middle: the edge of the map holds the token.
                start_ = (box['x'] + at['x'], box['y'] + at['y']); far = (start_[0] + 130 * side, start_[1] - 60)
                gm.mouse.move(*start_); gm.mouse.down(); gm.mouse.move(start_[0] + 40 * side, start_[1] - 20, steps=4); gm.mouse.move(*far, steps=6)
                try:
                    gm.wait_for_timeout(300); gm.screenshot(path=str(output / 'renderer-drag.png'))
                    spot = Image.open(BytesIO(gm.screenshot(clip={'x': far[0] - 2, 'y': far[1] - 2, 'width': 4, 'height': 4}))).convert('RGB')
                    near(tuple(ImageStat.Stat(spot).mean), (255, 0, 255))
                finally:
                    gm.mouse.up()
                # Clicks go through what modules draw.
                assert gm.evaluate("()=>getComputedStyle(document.querySelector('.game-board__overlay')).pointerEvents") == 'none'
                # Animations end where they say; reduced motion skips them.
                gm.evaluate("()=>{window.mover=fx.renderer.getLayer('over').draw({shape:'circle',x:100,y:200,radius:20,fill:'#FFFFFF'});window.ended=undefined;mover.animate({to:{x:200},duration:300}).finished.then(state=>{ended=state;});}")
                gm.wait_for_function("ended==='finished'"); near(color(gm, 200, 200), (255, 255, 255))
                gm.emulate_media(reduced_motion='reduce')
                assert gm.evaluate("async()=>{const begun=performance.now(),state=await mover.animate({to:{x:100},duration:60000}).finished;return state==='finished'&&performance.now()-begun<1000;}")
                near(color(gm, 100, 200), (255, 255, 255))
                gm.emulate_media(reduced_motion='no-preference')
                # Refusals carry their reason and draw nothing.
                for call, reason in (("fx.renderer.addLayer({id:'over',position:'aboveMap'})", 'conflict'), ("fx.renderer.getLayer('over').draw({shape:'circle',radius:Infinity,fill:'#fff'})", 'invalid_data'),
                                     ("fx.renderer.getLayer('over').addSprite({asset:'https://example.com/a.png'})", 'invalid_data'), ("for(let i=0;i<600;i++) fx.renderer.getLayer('over').draw({shape:'circle',radius:1,opacity:0,fill:'#fff'})", 'limit')):
                    assert gm.evaluate(f"()=>{{try{{{call};return null;}}catch(error){{return error.code;}}}}") == reason, call
                # Another scene, hexagonal and under manual fog: the old drawings end and are made again.
                gm.evaluate("id=>gravewrightRealtime.mapCommand('activate',{mapId:id})", data['hexes'])
                gm.evaluate('id=>gravewright.maps.navigate({mapId:id})', data['hexes'])
                for role, page in everyone:
                    page.wait_for_function('id=>gravewrightMaps.current?.id===id&&!!gravewrightMaps.board?.viewport()&&drawn===2', arg=data['hexes'])
                    page.evaluate("id=>{ring.attach({token:id});dot.attach({token:id},{scale:'screen'});badge.remove();}", data['hexToken'])
                hexagon = place(gm, data['hexToken'])
                for role, page in everyone:
                    near(color(page, hexagon['x'], hexagon['y']), (255, 0, 255))
                    page.screenshot(path=str(output / f'renderer-hex-{role}.png'))
                # The circle at (400, 400) is outside the open square: only the GM sees through that fog.
                for page in (player, second, streamer):
                    near(color(page, 400, 400), (0, 0, 0))
                assert color(gm, 400, 400)[0] > 60
                # A layer the board cannot draw goes away alone.
                gm.evaluate('''async()=>{const {Container}=await import('/static/gravewright_maps/vendor/pixi.js');const native=Container.prototype.updateLocalTransform;
                  window.repair_=()=>{Container.prototype.updateLocalTransform=native;};
                  Container.prototype.updateLocalTransform=function(){if(this.alpha===.123) throw Error('Intentional drawing failure');return native.call(this);};
                  fx.renderer.addLayer({id:'faulty',position:'belowTokens'}).draw({shape:'circle',x:90,y:90,radius:20,fill:'#fff',opacity:.123});}''')
                gm.wait_for_function("fx.renderer.getLayer('faulty')===null")
                gm.evaluate('()=>repair_()')
                near(color(gm, hexagon['x'], hexagon['y']), (255, 0, 255))
                assert any('could not be drawn' in line for line in console['gm']), console['gm']
                console['gm'][:] = [line for line in console['gm'] if 'could not be drawn' not in line]
                # The canvas over the tokens goes with its last layer.
                gm.evaluate("()=>fx.renderer.getLayer('over').remove()")
                expect(gm.locator('.game-board__overlay')).to_have_count(0)
                gm.evaluate("id=>gravewrightRealtime.mapCommand('activate',{mapId:id})", data['scene'])
                gm.evaluate('id=>gravewright.maps.navigate({mapId:id})', data['scene'])
                for page in pages.values():
                    page.wait_for_function('id=>gravewrightMaps.current?.id===id&&!!gravewrightMaps.board?.viewport()&&drawn===3', arg=data['scene'])
                cases.append('Drawings keep their order around tokens, follow zoom and drag, respect hidden tokens and fog, and end with the scene')

            def database():
                # Records: the GM writes, each member reads what is theirs, and a reload finds them.
                gm.evaluate('''async({hero,monster,owner})=>{const zones=fx.database.collection('zones');
                  for(let index=0;index<7;index++) await zones.insert({label:'Zone '+index,radius:index+1,token:index?hero:monster});
                  await fx.database.collection('secrets').insert({text:'The baron lies'});
                  await fx.database.collection('diaries').insert({text:'Dear diary'},{owner});}''',
                            {'hero': data['heroToken'], 'monster': data['monsterToken'], 'owner': data['player']})
                pagesOf = '''async()=>{const zones=fx.database.collection('zones'),seen=[];let cursor;do{const page=await zones.find({radius:{$gte:2}},{orderBy:[{field:'radius',direction:'desc'}],limit:4,cursor});seen.push(...page.items.map(row=>row.radius));cursor=page.nextCursor;}while(cursor);return seen;}'''
                for role, page in pages.items():
                    assert page.evaluate(pagesOf) == [7, 6, 5, 4, 3, 2], role
                    first = page.evaluate("async()=>(await fx.database.collection('zones').find({radius:1})).items[0]")
                    assert first['token'] == (data['monsterToken'] if role == 'gm' else None), (role, first)
                    assert page.evaluate("()=>fx.database.collection('secrets').count()") == (1 if role == 'gm' else 0), role
                    assert page.evaluate("()=>fx.database.collection('diaries').count()") == (1 if role in ('gm', 'player') else 0), role
                refused = lambda page, work: page.evaluate(f"async()=>{{try{{await {work};return null;}}catch(error){{return error.code;}}}}")
                assert refused(player, "fx.database.collection('zones').insert({label:'Mine'})") == 'permission_denied'
                assert refused(gm, "fx.database.collection('secrets').insert({text:'The baron lies'})") == 'conflict'
                assert refused(gm, "fx.database.collection('zones').insert({label:'Mine',radius:0})") == 'invalid_data'
                assert refused(gm, "fx.database.collection('unknown').find()") == 'not_found'
                changed = gm.evaluate('''async()=>{const zones=fx.database.collection('zones'),row=(await zones.find({radius:3})).items[0];
                  const next=await zones.update(row.id,{label:'Marsh'},{ifVersion:row.version});let code;
                  try{await zones.update(row.id,{label:'Late'},{ifVersion:row.version});}catch(error){code=error.code;}
                  await zones.remove(next.id,{ifVersion:next.version});return [next.label,code,await zones.get(next.id),await zones.count()];}''')
                assert changed == ['Marsh', 'conflict', None, 6], changed
                # Records and drawings together: each member draws the zones they receive.
                for page in pages.values():
                    page.evaluate('''async()=>{const layer=fx.renderer.addLayer({id:'zones',position:'belowTokens'});
                      for(const row of (await fx.database.collection('zones').find()).items) if(row.token) layer.draw({shape:'circle',radius:row.radius*10,stroke:'#FFD700'}).attach({token:row.token});}''')
                gm.screenshot(path=str(output / 'database.png'))
                cases.append('Records keep to their readers, page in order, refuse a stale change and feed the map')

            def execution():
                gm.evaluate('''()=>{window.executor=fx.workflows.register('action',async context=>{
                  const choice=await context.ask('choice',{recipient:context.input.player,prompt:{label:'Synthetic choice'}});
                  const roll=await context.roll('roll','1d1');
                  await context.commit('apply',{commands:[{key:'record',operation:'database.insert',payload:{collection:'zones',data:{label:'Workflow result',radius:1}}}]});
                  return {choice,rolled:!!roll};
                });}''')
                flow = player.evaluate('''player=>fx.workflows.start({provider:'fixture.areas',name:'action',input:{player}})''', data['player'])
                assert not flow['approved']
                for page in (gm, player):
                    page.evaluate('''id=>{window.flowState=null;window.flowWatch=fx.workflows.subscribe(id,state=>{flowState=state;});}''', flow['id'])
                gm.evaluate('flow=>fx.workflows.accept(flow.id,{expectedVersion:flow.version})', flow)
                player.wait_for_function('''flowState?.steps.some(step=>step.id==='choice')''')
                player.evaluate('id=>fx.workflows.respond(id,{stepId:"choice",expectedVersion:1,value:true})', flow['id'])
                gm.wait_for_function('flowState?.state==="completed"')
                assert gm.evaluate('async id=>(await fx.workflows.get(id)).result', flow['id']) == {'choice': True, 'rolled': True}
                assert gm.evaluate('()=>fx.database.collection("zones").count({label:"Workflow result"})') == 1
                assert second.evaluate('''async id=>{try{await fx.workflows.get(id);return null;}catch(error){return error.code;}}''', flow['id']) == 'not_found'
                assert streamer.evaluate('''async()=>{try{await fx.workflows.start({provider:'fixture.areas',name:'action',input:{}});return null;}catch(error){return error.code;}}''') == 'permission_denied'
                gm.evaluate('()=>executor.remove()')
                for page in (gm, player):
                    page.evaluate('()=>flowWatch.remove()')
                player.evaluate('''()=>{window.committed=[];window.eventsReady=fx.events.subscribe({types:['tokens.moved'],sceneId:fx.map.scene.id},page=>committed.push(...page.events));}''')
                player.evaluate('()=>eventsReady.ready')
                gm.evaluate('''async id=>{const row=(await fx.tokens.list()).find(token=>token.id===id);
                  await fx.tokens.move({id,mapId:fx.map.scene.id,gridX:row.gridX+1,gridY:row.gridY,expectedVersion:row.version});}''', data['heroToken'])
                player.wait_for_function('committed.length===1')
                assert player.evaluate('committed[0].resource.id') == data['heroToken']
                player.evaluate('()=>eventsReady.remove()')
                cases.append('Browser workflows obtain player responses and apply once; durable events follow native movement')

            def native_events():
                for page in pages.values():
                    page.evaluate('''async()=>{window.nativeFacts=[];
                      window.nativeWatch=fx.events.subscribe({types:['tokens.changed'],sceneId:fx.map.scene.id},
                        page=>nativeFacts.push(...page.events));await nativeWatch.ready;}''')
                result = gm.evaluate('''async id=>{const token=await fx.tokens.get(id),requestId=crypto.randomUUID();
                  const payload={tokenIds:[id],expectedVersion:token.version,values:{rotation:37}};
                  await fx.tokens.configure(payload,{requestId});await fx.tokens.configure(payload,{requestId});
                  return {requestId,id};}''', data['heroToken'])
                for role, page in pages.items():
                    page.wait_for_function('nativeFacts.length===1')
                    fact = page.evaluate('nativeFacts[0]')
                    assert fact['resource']['id'] == result['id'], (role, fact)
                    assert fact['operationId'] == result['requestId'], (role, fact)
                    assert 'rotation' not in fact['data'] and 'sheet' not in fact['data'], fact
                gm.evaluate('''async id=>{const token=await fx.tokens.get(id);
                  await fx.tokens.configure({tokenIds:[id],expectedVersion:token.version,values:{rotation:53}});
                }''', data['monsterToken'])
                gm.wait_for_function('nativeFacts.length===2')
                for page in (player, second, streamer):
                    page.wait_for_timeout(300)
                    assert page.evaluate('nativeFacts.length') == 1
                for page in pages.values():
                    page.evaluate('nativeWatch.remove()')
                cases.append('Native configuration facts replay once per operation and do not disclose hidden token changes')

            def subgraphs():
                fixture=gm.evaluate('''async()=>{
                  const {defaultBlueprint}=await import('/static/gravewright_maps/builder/blueprint-model.js');
                  const templateId=crypto.randomUUID(),definition={version:2,bindings:[],subgraph:{
                    graph:{nodes:[{id:'message',type:'showMessage',x:0,y:0,text:'Default message',audience:{scope:'players'}}],edges:[]},
                    parameters:[{id:'messageText',label:'Message',type:'text',default:'Default message',path:['nodes',0,'text']}],
                    inputs:[{id:'input',kind:'execution',targets:[{node:'message',input:'input'}]}],
                    outputs:[{id:'next',kind:'execution',sources:[{node:'message',output:'next'}]}]}};
                  const saved=await fx.blueprints.saveTemplate({templateId,expectedVersion:0,name:'Synthetic subgraph',description:'',definition});
                  const blueprint=defaultBlueprint('region');blueprint.graphs['token:configure']={nodes:[
                    {id:'start',type:'event',x:0,y:0,event:'token:configure'},
                    {id:'call',type:'invoke',x:100,y:0,templateId,templateVersion:saved.template.version,
                      definition:saved.template.definition,bindings:{},parameters:{messageText:'Expanded native event'}}],
                    edges:[{from:'start',output:'next',to:'call',input:'input',kind:'execution'}]};
                  const zone=await fx.objects.update({area:'zones',action:'create',data:{region:{name:'Synthetic subgraph'},
                    blueprint,geometry:{shape:'rect',x:20,y:20,width:20,height:20}}});
                  definition.subgraph.graph.nodes[0].text='Changed library message';
                  definition.subgraph.parameters[0].default='Changed library message';
                  await fx.blueprints.saveTemplate({templateId,expectedVersion:saved.template.version,name:'Synthetic subgraph',description:'',definition});
                  const row=(await fx.blueprints.state()).elements.find(entry=>entry.id===zone.id);
                  return {id:zone.id,blueprint:row.blueprint,templateId};}''')
                assert fixture['blueprint']['instances'][0]['templateVersion'] == 1
                graph=fixture['blueprint']['graphs']['token:configure']
                assert all(node['type']!='invoke' for node in graph['nodes'])
                assert any(node.get('text')=='Expanded native event' for node in graph['nodes'])
                gm.evaluate('''async id=>{const row=await fx.tokens.get(id),requestId=crypto.randomUUID();
                  const payload={tokenIds:[id],expectedVersion:row.version,values:{rotation:61}};
                  await fx.tokens.configure(payload,{requestId});await fx.tokens.configure(payload,{requestId});}''',data['heroToken'])
                expect(player.locator('.automation-presentation__messages > p')).to_have_text(['Expanded native event'])
                player.screenshot(path=str(output/'subgraph-native-event.png'))
                gm.evaluate('''async id=>{const {defaultBlueprint}=await import('/static/gravewright_maps/builder/blueprint-model.js');
                  const row=(await fx.blueprints.state()).elements.find(entry=>entry.id===id);
                  await fx.blueprints.save({elementId:id,expectedVersion:row.version,expectedProjectVersion:null,blueprint:defaultBlueprint('region')});}''',fixture['id'])
                for page in pages.values():
                    modal=page.locator('.automation-presentation')
                    if modal.count(): modal.locator('header button').last.click()
                cases.append('Parameterized subgraphs compile to native nodes, preserve pinned instances and run once from native configuration')

            def automation():
                assert 'movement:beforeEnter' in gm.evaluate('async()=>(await fx.blueprints.capabilities()).events.region')
                stopped = gm.evaluate('''async ({tokenId,cell})=>{
                  const {defaultBlueprint,eventGraph,connectNodes}=await import('/static/gravewright_maps/builder/blueprint-model.js');
                  const blueprint=defaultBlueprint('region'),graph=blueprint.graphs['movement:beforeEnter']=eventGraph('movement:beforeEnter');
                  graph.nodes.push({id:'stop',type:'stopMovement',x:400,y:160});connectNodes(graph,'event','next','stop');
                  window.gateBlueprint=blueprint;
                  let row=await fx.tokens.get(tokenId);
                  // Other scenarios may leave the token near the map edge.
                  await fx.tokens.move({id:row.id,gridX:1,gridY:1,expectedVersion:row.version});
                  row=await fx.tokens.get(tokenId);window.beforeGate=row;
                  const gate=await fx.objects.update({area:'zones',action:'create',data:{region:{name:'Synthetic gate'},blueprint,
                    geometry:{shape:'rect',x:(row.gridX+1.5)*cell,y:row.gridY*cell,width:cell,height:cell}}});
                  const result=await fx.tokens.move({id:row.id,gridX:row.gridX+3,gridY:row.gridY,expectedVersion:row.version});
                  const after=await fx.tokens.get(tokenId);
                  await fx.objects.update({area:'zones',action:'update',data:{id:gate.id,expected_version:gate.version,patch:{enabled:false}}});
                  return [result.stopped,after.gridX-row.gridX];
                }''', {'tokenId': data['heroToken'], 'cell': data['cell']})
                assert stopped[0] is True and .999 < stopped[1] < 1, stopped
                for locale in ('en', 'pt-BR', 'es'):
                    messages = {} if locale == 'en' else json.loads((harness.ROOT / f'tests/fixtures/locales/{locale}.json').read_text())
                    gm.evaluate('''async locale=>{
                      window.originalLocale??=window.gravewrightLocale;window.gravewrightLocale=locale;
                      const {createTranslator}=await import('/static/gravewright_modules/i18n.js');
                      const {openBlueprintEditor}=await import('/static/gravewright_maps/builder/blueprint-editor.js');
                      openBlueprintEditor({element:{id:crypto.randomUUID(),name:'Synthetic gate',kind:'region',state:'empty',blueprint:gateBlueprint},
                        initialEvent:'movement:beforeEnter',autosave:false,t:createTranslator().t,onSave:async value=>{window.savedGate=value;}});
                    }''', {'id': locale, 'messages': messages})
                    modal = gm.locator('[data-smart-object-modal]')
                    expect(modal.locator('[data-blueprint-event="movement:beforeEnter"]')).to_contain_text(messages.get('Before area enter', 'Before area enter'))
                    expect(modal.locator('[data-blueprint-event="scene:activate"]')).to_contain_text(messages.get('On scene activation', 'On scene activation'))
                    expect(modal.locator('[data-blueprint-event="token:configure"]')).to_contain_text(messages.get('On token configuration', 'On token configuration'))
                    expect(modal.locator('[data-blueprint-node="stop"]')).to_contain_text(messages.get('Stop movement', 'Stop movement'))
                    modal.locator('[data-blueprint-event="presence:enter"]').click()
                    modal.locator('[data-blueprint-event="movement:beforeEnter"]').click()
                    expect(modal.locator('[data-blueprint-node="stop"]')).to_be_visible()
                    gm.screenshot(path=str(output / f'gate-{locale}.png'))
                    modal.locator('[data-blueprint-close]').click()
                gm.evaluate('()=>{window.gravewrightLocale=window.originalLocale;}')
                payload = {'mapId': data['scene'], 'destinationSceneId': data['hexes'], 'gridX': 5, 'gridY': 5,
                           'formation': 'preserve', 'followUsers': [data['player']]}
                moved = gm.evaluate('''async ({payload,id})=>{const token=await fx.tokens.get(id);window.transferPayload={...payload,tokens:[{id,expectedVersion:token.version}]};
                  window.transferId=crypto.randomUUID();return fx.tokens.transfer(transferPayload,{requestId:transferId});}''', {'payload': payload, 'id': data['heroToken']})
                player.wait_for_function('id=>fx.map.scene?.id===id', arg=data['hexes'])
                assert gm.evaluate('()=>fx.tokens.transfer(transferPayload,{requestId:transferId})') == moved
                assert second.evaluate('fx.map.scene.id') == data['scene']
                gm.evaluate('''async ({source,target,id,player})=>{const token=await fx.tokens.get(id,{mapId:source});
                  await fx.tokens.transfer({mapId:source,destinationSceneId:target,tokens:[{id,expectedVersion:token.version}],
                    gridX:beforeGate.gridX,gridY:beforeGate.gridY,formation:'preserve',followUsers:[player]});}''',
                  {'source': data['hexes'], 'target': data['scene'], 'id': data['heroToken'], 'player': data['player']})
                player.wait_for_function('id=>fx.map.scene?.id===id', arg=data['scene'])
                cases.append('Movement gates stop native moves and edit in three languages; atomic scene transfer replays and restores the player destination')

            def pdf():
                # Private files follow their pack, whatever they are; one reader opens every PDF.
                refused = lambda page, work: page.evaluate(f"async()=>{{try{{await {work};return null;}}catch(error){{return error.code;}}}}")
                secret = "fx.assets.private.url('books/secret.pdf')"
                assert gm.evaluate('()=>fx.assets.private.list()') == ['art/mark.svg', 'books/secret.pdf']
                for role in ('player', 'streamer'):
                    assert pages[role].evaluate('()=>fx.assets.private.list()') == ['art/mark.svg'], role
                    assert pages[role].evaluate("async()=>{const image=new Image();image.src=fx.assets.private.url('art/mark.svg');await image.decode();return image.naturalWidth>0;}"), role
                    assert refused(pages[role], "fx.assets.private.bytes('books/secret.pdf')") == 'not_found', role
                    assert refused(pages[role], "fx.assets.bytes('art/mark.svg')") == 'not_found', role
                    assert refused(pages[role], f"fx.pdf.read({secret})") == 'not_found', role
                    assert refused(pages[role], f"fx.pdf.open({{title:'Secret',source:{secret}}}).ready") == 'not_found', role
                    expect(pages[role].locator('.gw-module-window [role=alert]')).to_have_text('Could not open the PDF.')
                    pages[role].locator('.gw-module-window header [data-close]').click()
                assert refused(gm, "fx.pdf.read('main.js')") == 'invalid_data'
                assert refused(gm, "fx.pdf.read(new Blob(['no']))") == 'invalid_data'
                read = player.evaluate('''async()=>{const pdf=await fx.pdf.read('books/open.pdf'),canvas=await pdf.draw(1,{width:200});
                  const found=[pdf.pages,await pdf.text(1),canvas.style.width];pdf.close();
                  try{await pdf.text(1);}catch(error){found.push(error.code);}return found;}''')
                assert read == [2, 'Chronicle', '200px', 'cancelled'], read
                player.evaluate("()=>{window.turned=[];window.book=fx.pdf.open({title:'Open book',source:'books/open.pdf',page:2,download:true,onPage:page=>turned.push(page),onClose:()=>turned.push('closed')});}")
                window = player.locator('.gw-module-window'); expect(window.locator('canvas')).to_be_visible()
                assert player.evaluate('async()=>{await book.ready;return [book.page,book.pages];}') == [2, 2]
                expect(window.locator('[data-pdf=next]')).to_be_disabled()
                window.get_by_role('spinbutton', name='Page', exact=True).fill('1'); window.get_by_role('spinbutton', name='Page', exact=True).press('Enter')
                expect(window.locator('[data-pdf-count]')).to_have_text('1 / 2')
                window.get_by_role('searchbox', name='Search PDF').fill('archive'); window.get_by_role('button', name='Search PDF').click()
                expect(window.locator('[data-pdf=match]')).to_have_text('1/1'); expect(window.locator('[data-pdf-count]')).to_have_text('2 / 2')
                wide = player.evaluate("()=>{const area=document.querySelector('.gw-module-window .journal-pdf__canvas');return [area.clientWidth-area.querySelector('canvas').offsetWidth,area.scrollWidth-area.clientWidth];}")
                assert abs(wide[0]) <= 1 and wide[1] <= 1, wide
                with player.expect_download() as saved: window.get_by_role('link', name='Download').click()
                assert saved.value.suggested_filename == 'open.pdf'
                player.screenshot(path=str(output / 'pdf.png'))
                window.locator('header [data-close]').click(); expect(window).to_have_count(0)
                assert player.evaluate('turned') == [1, 2, 'closed'], player.evaluate('turned')
                # In an element of the module, which a phone fits too.
                gm.evaluate('''()=>{window.book=fx.screen.window({title:'Shelf',width:700,render(root){root.style.height='500px';window.shelf=fx.pdf.show(root,fx.assets.private.url('books/secret.pdf'));}}).open();}''')
                expect(gm.locator('.gw-module-window canvas')).to_be_visible(); gm.set_viewport_size({'width': 390, 'height': 800})
                gm.wait_for_function("()=>{const area=document.querySelector('.gw-module-window .journal-pdf__canvas');return area.querySelector('canvas').offsetWidth<=area.clientWidth+1;}")
                gm.screenshot(path=str(output / 'pdf-small.png')); gm.set_viewport_size({'width': 1440, 'height': 1000})
                gm.evaluate('()=>{shelf.remove();book.close();}'); expect(gm.locator('.journal-pdf')).to_have_count(0)
                # A button in the compendium panel is where a book is opened.
                gm.evaluate("()=>{fx.compendiums.addButton('Open book',()=>fx.pdf.open({title:'Open book',source:'books/open.pdf'}));fx.compendiums.open();}")
                gm.locator('#compendiums-panel').get_by_role('button', name='Open book').click()
                expect(gm.locator('.gw-module-window canvas')).to_be_visible(); gm.screenshot(path=str(output / 'pdf-compendium.png'))
                gm.locator('.gw-module-window header [data-close]').click(); gm.locator('#compendiums-panel [data-close]').click()
                # The journals of the table use the same reader, with the pages at their own size.
                gm.get_by_role('button', name='Journals', exact=True).click(); gm.get_by_role('button', name='Create journal', exact=True).first.click()
                dialog = gm.get_by_role('dialog', name='Create journal', exact=True)
                dialog.locator('input').fill('Handouts'); dialog.get_by_role('button', name='Create journal', exact=True).click()
                journal = gm.locator('.journal-window'); journal.get_by_role('button', name='New PDF page', exact=True).click()
                journal.locator('.diary-workspace__upload input').set_input_files({'name': 'handout.pdf', 'mimeType': 'application/pdf', 'buffer': sample_pdf()})
                expect(journal.locator('.journal-pdf canvas')).to_be_visible(); assert journal.locator('.journal-pdf canvas').evaluate('canvas=>canvas.style.width') == '300px'
                journal.get_by_role('button', name='Next PDF page', exact=True).click(); expect(journal.locator('[data-pdf-count]')).to_have_text('2 / 2')
                expect(journal.locator('[data-pdf-download]')).to_be_hidden(); gm.screenshot(path=str(output / 'pdf-journal.png'))
                journal.get_by_role('button', name='Zoom in', exact=True).click(); expect(journal.locator('.journal-pdf canvas')).to_have_css('width', '375px')
                expect(journal.locator('.journal-window__save')).to_have_text('Saved')
                stored = gm.request.get(f'{base}/api/containers/{campaign}/journals').text()
                asset = '/game/journal/asset/' + re.search(r'"assetId": ?"([^"]+)"', stored)[1]
                assert gm.evaluate('async source=>{const pdf=await fx.pdf.read(source),pages=pdf.pages;pdf.close();return pages;}', asset) == 2
                journal.locator('header [aria-label^=Close]').click(); expect(journal).to_have_count(0); gm.locator('#journals-panel [data-journal-directory=close]').click()
                cases.append('Private files follow their pack; PDFs open in a window, in an element and by code')

            def owner_page():
                # The installation's owner sees what modules keep and deletes it after the usual question.
                page = browser.new_context(viewport={'width': 1200, 'height': 900})
                page.add_cookies([{**sessions['gm'], 'url': base}])
                page = page.new_page(); page.set_default_timeout(8000)
                page.goto(f'{base}/inside?section=administration')
                row = page.locator('[data-module-data] tbody tr')
                expect(row).to_have_count(1); expect(row).to_contain_text('Area fixture'); expect(row.locator('[data-records]')).to_have_text('8')
                page.locator('[data-module-data]').scroll_into_view_if_needed(); page.screenshot(path=str(output / 'module-data.png'))
                row.get_by_role('button').click()
                question = page.locator('.removal-modal')
                expect(question).to_contain_text('Area fixture'); page.screenshot(path=str(output / 'module-data-question.png'))
                question.get_by_role('button', name='Cancel').click(); expect(row).to_have_count(1)
                page.set_viewport_size({'width': 390, 'height': 800}); page.locator('[data-module-data]').scroll_into_view_if_needed()
                page.screenshot(path=str(output / 'module-data-small.png'))
                row.get_by_role('button').click(); question.get_by_role('button', name='Delete').click()
                expect(row).to_have_count(0); expect(page.locator('[data-module-data-empty]')).to_be_visible()
                assert gm.evaluate("()=>fx.database.collection('zones').count()") == 0
                cases.append('The owner sees the records of each module and deletes them after confirming')

            def panels():
                # Every area takes a button or a section while it is open.
                gm.evaluate('''()=>{window.opened=[];for(const area of ['combat','scenes','actors','items','journals','settings','map']){
                  fx[area].onOpen(()=>opened.push(area));fx[area].addSection(root=>{root.textContent='Section in '+area;},{for:'everyone'});}}''')
                for area in ('combat', 'scenes', 'actors', 'items', 'settings'):
                    gm.evaluate('area=>fx[area].open()', area)
                    expect(gm.get_by_text(f'Section in {area}')).to_be_visible()
                    gm.screenshot(path=str(output / f'area-{area}.png'))
                    if area == 'settings': gm.keyboard.press('Escape')
                expect(gm.get_by_text('Section in map')).to_be_visible()
                for call in ("fx.tokens.replace(()=>{})", "fx.toolbar.onOpen(()=>{})", "fx.settings.addButton('X',()=>{})", "fx.sheet.addButton({label:'X',run(){},colour:1})", "fx.chat.command('roll',()=>{})"):
                    assert gm.evaluate(f"()=>{{try{{{call};return null;}}catch(error){{return error.code;}}}}") in ('unavailable', 'invalid_data', 'conflict'), call
                cases.append('Panels, scenes, combat and settings take sections; wrong calls answer with their reason')

            def layouts():
                # The other table layout and a small screen keep every contribution in reach.
                def mode(value):
                    gm.locator('.game-menubar__logo').click()
                    gm.locator('.house-menu [data-house-section=interface]').click()
                    gm.locator('.house-menu [data-interface-mode-choice]').select_option(value)
                    gm.locator('.house-menu [data-frame-action=close]').click()
                mode('classic')
                gm.locator('[data-classic-panel=chat]').first.click()
                expect(gm.locator('#chat-panel .gw-area__button').first).to_be_visible()
                button = gm.locator('.game-menubar__layers [data-module="fixture.areas"]')
                button.click()
                expect(gm.locator('.game-dock__group[data-module="fixture.areas"]')).to_be_visible()
                gm.screenshot(path=str(output / 'classic.png'))
                gm.evaluate("fx.toolbar.select('game:select')")
                mode('gravewright')
                player.set_viewport_size({'width': 390, 'height': 780})
                player.evaluate("()=>{fx.screen.window({title:'A long module window title for a small screen',width:520,render(root){root.append(fx.screen.form({fields:[{id:'a',type:'text',label:'Name'}],submit:{label:'Send',run(){}}}));}}).open();}")
                small = player.locator('.gw-module-window')
                expect(small).to_be_visible()
                box = small.bounding_box()
                assert box['x'] >= 0 and box['x'] + box['width'] <= 390, box
                player.screenshot(path=str(output / 'small.png'))
                player.keyboard.press('Escape'); expect(small).to_have_count(0)
                player.set_viewport_size({'width': 1440, 'height': 1000})
                cases.append('The classic layout and a small screen show what modules add')

            def reconnect():
                # A reload and a lost connection find the same live state.
                player.reload(); ready(player); player.wait_for_function('!!window.fx')
                player.wait_for_function("fx.live.value('speech').get()?.text==='Still here'&&fx.live.list('cast').items.length===2")
                second.evaluate('sockets_.at(-1).close()')
                gm.evaluate("scene_.set({text:'While you were away'})")
                second.wait_for_function("speech.at(-1)?.text==='While you were away'", timeout=20000)
                # An open sheet reads what changed while the connection was down.
                player.evaluate('id=>fx.sheet.open(id)', data['hero'])
                expect(player.locator('.actor-directory__sheet [data-health]')).to_be_visible()
                player.context.set_offline(True)
                player.evaluate('sockets_.at(-1).close()')
                gm.evaluate('''async id=>{const view=await fx.actors.sheet(id);await fx.actors.saveSheet({actorId:id,name:view.name,version:view.version,sheetVersion:view.sheetVersion,data:{...view.data,health:3}});}''', data['hero'])
                player.wait_for_timeout(500)
                player.context.set_offline(False)
                expect(player.locator('.actor-directory__sheet [data-health]')).to_have_value('3', timeout=30000)
                player.locator('.actor-directory__sheet [data-window=close]').click()
                cases.append('A reload and a dropped connection restore the live state and the open sheets')

            def deactivate():
                # Turning the module off leaves nothing on any screen.
                activate({'fixture.areas': False})
                for page in pages.values():
                    page.wait_for_function('fxStops===1')
                    expect(page.locator('[data-module="fixture.areas"]')).to_have_count(0)
                    expect(page.locator('.gw-map-attached')).to_have_count(0)
                    expect(page.locator('.game-board__overlay')).to_have_count(0)
                expect(gm.get_by_text('Section in')).to_have_count(0)
                assert gm.evaluate("document.querySelectorAll('style[data-gw-rules]').length") == 0
                assert gm.evaluate("()=>{try{fx.chat.addButton('Late',()=>{});return null;}catch(error){return error.code;}}") == 'stale_context'
                gm.screenshot(path=str(output / 'after.png'))
                activate({'fixture.areas': True})
                gm.wait_for_function('fxStarts===2')
                cases.append('Deactivation removes every contribution; activation starts it again')

            def renderer_effects():
                gm.bring_to_front()
                gm.wait_for_function('!!window.fx')
                gm.evaluate('''()=>{
                  window.effectsLayer=fx.renderer.addLayer({id:'effects-test',position:'aboveTokens'});
                  window.masked=effectsLayer.draw({shape:'rect',x:300,y:350,width:100,height:100,anchor:0,fill:'#FFFFFF'});
                  masked.setMask({shape:'rect',x:0,y:0,width:40,height:100});
                  masked.setFilters([{type:'blur',value:8},{type:'tint',color:'#00FF00'}]);
                }''')
                def pixel(x,y):
                    gm.wait_for_timeout(180)
                    at=gm.evaluate('p=>{const box=document.querySelector(".game-board__surface").getBoundingClientRect(),q=fx.map.toScreen(p);return {x:box.x+q.x,y:box.y+q.y};}',{'x':x,'y':y})
                    shot=Image.open(BytesIO(gm.screenshot(clip={'x':at['x']-1,'y':at['y']-1,'width':2,'height':2}))).convert('RGB')
                    return ImageStat.Stat(shot).mean
                inside=pixel(320,400)
                assert inside[1]>110 and inside[0]<70 and inside[2]<70, inside
                clipped=pixel(350,400)
                assert not (clipped[1]>110 and clipped[0]<70 and clipped[2]<70), clipped
                gm.evaluate('masked.setMask(null);masked.setFilters([])')
                assert min(pixel(350,400))>110
                gm.evaluate("masked.setMask({shape:'circle',x:50,y:50,radius:20});masked.setFilters([{type:'brightness',value:0}])")
                assert max(pixel(350,400))<50
                gm.screenshot(path=str(output/'renderer-effects.png'))
                gm.evaluate('effectsLayer.remove()')
                assert gm.evaluate("()=>{try{masked.setMask(null);return null;}catch(e){return e.code;}}")=='stale_context'
                cases.append('Custom masks clip after native GPU filters; removing them restores drawing and disposal releases the handles')

            def synchronized_presentations():
                for page in pages.values():
                    page.wait_for_function('!!window.fx')
                    page.evaluate('''()=>{window.presentationSounds=[];const NativeAudio=window.Audio;
                      window.Audio=function(...args){const audio=new NativeAudio(...args);presentationSounds.push(audio);return audio;};}''')
                gm.bring_to_front()
                identifier=gm.evaluate('''async trackId=>{
                  window.sharedPresentation=await fx.live.play({sceneId:fx.map.scene.id,duration:20000,
                    objects:[{id:'glow',kind:'circle',options:{x:350,y:350,radius:25,fill:'#00FF00'},
                      filters:[{type:'brightness',value:1}],mask:{shape:'circle',radius:20},
                      keyframes:[{at:0,x:320},{at:20000,x:400}]}],
                    sounds:[{trackId,at:0,until:20000,gain:.2}]},
                    {audience:'everyone',preparationMs:1500,onUnready:'start',lateJoin:'seek'});
                  return sharedPresentation.id;
                }''',data['presentationTrack'])
                for page in pages.values():
                    page.wait_for_function('id=>fx.live.presentations().some(row=>row.id===id)',arg=identifier)
                gm.wait_for_function('presentationSounds.some(audio=>audio.currentTime>.2&&!audio.paused)')
                paused=gm.evaluate('sharedPresentation.pause()')
                for page in pages.values():
                    page.wait_for_function('id=>fx.live.presentations().some(row=>row.id===id&&row.state==="paused")',arg=identifier)
                    assert page.evaluate('id=>fx.live.presentations().find(row=>row.id===id).position',identifier)==paused['position']
                gm.wait_for_function('presentationSounds.every(audio=>audio.paused)')
                player.reload(); ready(player)
                player.wait_for_function('id=>window.fx?.live.presentations().some(row=>row.id===id&&row.state==="paused")',arg=identifier)
                resumed=gm.evaluate('sharedPresentation.resume()'); assert resumed['revision']>paused['revision']
                gm.wait_for_function('presentationSounds.some(audio=>!audio.paused)')
                clocks={role:page.evaluate('fx.live.clock()') for role,page in pages.items()}
                assert all(0<=sample['uncertainty']<5000 for sample in clocks.values()),clocks
                (output/'presentation-clocks.json').write_text(json.dumps(clocks,indent=2))
                denied=player.evaluate('''async()=>{try{await fx.live.play({sceneId:fx.map.scene.id,duration:1000,
                  objects:[{id:'x',kind:'circle',options:{radius:4,fill:'#FFFFFF'}}]});return null;}catch(e){return e.code;}}''')
                assert denied=='permission_denied',denied
                await_cancel=gm.evaluate('sharedPresentation.cancel()'); assert await_cancel['state']=='cancelled'
                for page in pages.values():
                    page.wait_for_function('id=>fx.live.presentations().some(row=>row.id===id&&row.state==="cancelled")',arg=identifier)
                assert gm.evaluate('sharedPresentation.finished')=='cancelled'
                gm.wait_for_function('presentationSounds.every(audio=>audio.paused)')
                cases.append('Shared graphics and silent native audio coordinate across four roles, survive reload and obey pause/resume/cancel and GM permissions')

            def renderer_media():
                gm.bring_to_front()
                for page in pages.values():
                    page.wait_for_function('!!window.fx')
                gm.evaluate('''async()=>{
                  window.mediaLayer=fx.renderer.addLayer({id:'media-test',position:'aboveTokens'});
                  window.atlasSource=fx.renderer.load({type:'atlas',url:fx.assets.url('atlas.png'),fps:2,
                    frames:[{x:0,y:0,width:32,height:32},{x:32,y:0,width:32,height:32}],clips:{flash:[0,1]}});
                  window.atlasSprite=mediaLayer.addAnimatedSprite({source:atlasSource,x:350,y:350,width:60,height:60,loop:true,clip:'flash'});
                  window.videoSource=fx.renderer.load({type:'video',url:fx.assets.url('clip.webm')});
                  window.videoSprite=mediaLayer.addVideo({source:videoSource,x:430,y:350,width:60,height:60,loop:true});
                  await Promise.all([atlasSprite.ready,videoSprite.ready]);
                  window.line=fx.renderer.timeline({tracks:[{target:atlasSprite,keyframes:[{at:0,scale:1},{at:500,scale:1.5},{at:1000,scale:1}]}]});
                }''')
                def pixel(x, y):
                    gm.wait_for_timeout(180)
                    at = gm.evaluate('p=>{const box=document.querySelector(".game-board__surface").getBoundingClientRect(),p2=fx.map.toScreen(p);return {x:box.x+p2.x,y:box.y+p2.y};}', {'x': x, 'y': y})
                    image = Image.open(BytesIO(gm.screenshot(clip={'x': at['x'] - 2, 'y': at['y'] - 2, 'width': 4, 'height': 4}))).convert('RGB')
                    return ImageStat.Stat(image).mean
                red = pixel(350, 350); assert red[0] > 110 and red[2] < 70, red
                gm.evaluate('atlasSprite.seek(750)')
                blue = pixel(350, 350); assert blue[2] > 110 and blue[0] < 70, blue
                green = pixel(430, 350); assert green[1] > 110 and green[0] < 70, green
                gm.evaluate('videoSprite.play()'); gm.wait_for_function('videoSprite.position>150')
                gm.evaluate('videoSprite.pause()'); paused = gm.evaluate('videoSprite.position')
                gm.wait_for_timeout(150); assert abs(gm.evaluate('videoSprite.position') - paused) < 10
                gm.evaluate('line.seek(500)'); assert gm.evaluate('line.position') == 500
                gm.evaluate('line.play()'); assert gm.evaluate('line.finished') == 'finished'
                gm.emulate_media(reduced_motion='reduce'); gm.evaluate('videoSprite.play()')
                paused = gm.evaluate('videoSprite.position'); gm.wait_for_timeout(150)
                assert abs(gm.evaluate('videoSprite.position') - paused) < 10
                gm.emulate_media(reduced_motion='no-preference')
                gm.screenshot(path=str(output / 'renderer-media.png'))
                gm.evaluate('mediaLayer.remove();atlasSource.release();videoSource.release()')
                assert gm.evaluate('()=>{try{atlasSprite.pause();return null;}catch(e){return e.code;}}') == 'stale_context'
                cases.append('Managed video and atlas frames render in WebGL; playback, timeline seeking, reduced motion and disposal work')

            def levels():
                for page in pages.values(): page.wait_for_function('!!window.fx')
                scene_id = gm.evaluate('fx.map.scene.id')
                floors = gm.evaluate('''async sceneId=>{
                  let s=await fx.scenes.levels.list({sceneId});
                  s=await fx.scenes.levels.create({sceneId,expectedVersion:s.version,name:'Upper floor',bottom:3,top:6,visibility:'players'});
                  s=await fx.scenes.levels.create({sceneId,expectedVersion:s.version,name:'Secret floor',bottom:6,top:9,visibility:'gm'});
                  return s.levels;
                }''', scene_id)
                upper, secret = (next(row for row in floors if row['name'] == name) for name in ('Upper floor', 'Secret floor'))
                for page in (player, second, streamer):
                    visible = page.evaluate('id=>fx.scenes.levels.list({sceneId:id})', scene_id)
                    assert secret['id'] not in json.dumps(visible)
                gm.locator('[data-scene-levels-open]').click()
                modal = gm.locator('[data-window-key=scene-levels]')
                expect(modal).to_be_visible(); modal.locator('[name=level]').select_option(upper['id'])
                gm.screenshot(path=str(output / 'levels-selector.png')); modal.locator('[type=submit]').click()
                gm.wait_for_function('id=>fx.map.level===id', arg=upper['id'])
                assert gm.evaluate('async()=>(await fx.tokens.list()).length') == 0
                await_script = '''async ({sceneId,levelId,id})=>{
                  const levels=await fx.scenes.levels.list({sceneId});
                  await fx.scenes.levels.select({sceneId,levelId:null});
                  const token=(await fx.tokens.list({sceneId})).find(t=>t.id===id);
                  await fx.scenes.levels.assign({sceneId,levelId,tokens:[{id,expectedVersion:token.version}]});
                  await fx.map.setLevel(levelId);
                }'''
                gm.evaluate(await_script, {'sceneId': scene_id, 'levelId': upper['id'], 'id': data['heroToken']})
                player.wait_for_function('async id=>!(await fx.tokens.list()).some(t=>t.id===id)', arg=data['heroToken'])
                player.evaluate('id=>fx.map.setLevel(id)', upper['id'])
                player.wait_for_function('async id=>(await fx.tokens.list()).some(t=>t.id===id)', arg=data['heroToken'])
                player.reload(); ready(player); player.wait_for_function('id=>window.fx?.map.level===id', arg=upper['id'])
                assert second.evaluate('fx.map.level') is None
                denied = player.evaluate('async levelId=>{try{await fx.map.setLevel(levelId);return null;}catch(e){return e.code;}}', secret['id'])
                assert denied == 'not_found', denied
                surface=gm.evaluate('''async ({observer,target,upper})=>{
                  const token=await fx.tokens.get(observer);
                  await fx.tokens.configure({tokenIds:[observer],expectedVersion:token.version,values:{bodyHeight:1.8,observerHeight:1.6}});
                  await fx.map.setLevel(null);
                  await fx.tokens.setHidden({tokenIds:[target],hidden:false});
                  await fx.map.setLevel(upper);
                  const {width:w,height:h}=fx.map.scene;
                  return fx.objects.update({area:'surfaces',action:'create',data:{kind:'floor',
                    polygon:[[0,0],[w,0],[w,h],[0,h]],bottom:3,top:3.1,
                    openings:[[[10,10],[w-10,10],[w-10,h-10],[10,h-10]]],channels:{vision:'block'}}});
                }''',{'observer':data['heroToken'],'target':data['monsterToken'],'upper':upper['id']})
                player.wait_for_function('async id=>(await fx.tokens.list()).some(row=>row.id===id&&row.crossLevel&&!row.canControl)',arg=data['monsterToken'])
                result=player.evaluate('ids=>fx.visibility.query(ids)',{'observerId':data['heroToken'],'targetId':data['monsterToken']})
                assert result['visible'] and result['algorithm']=='volume-samples-v1',result
                raster=player.evaluate('async()=>(await fx.objects.list()).crossLevelRaster')
                response=player.request.get(base+raster['url']); assert response.ok,response.status
                pixels=Image.open(BytesIO(response.body())).convert('RGBA')
                assert max(pixels.size)<=512 and pixels.getchannel('A').getextrema()[1]>0
                player.wait_for_timeout(500); player.screenshot(path=str(output/'levels-opening.png'))
                # The lower raster must not paint over the controlled token on this floor.
                hero_at=player.evaluate('''async id=>{const token=await fx.tokens.get(id),grid=fx.map.scene.grid,
                  point=fx.map.toScreen({x:grid.offsetX+(token.gridX+.5)*grid.size,y:grid.offsetY+(token.gridY+.5)*grid.size}),
                  box=document.querySelector('.game-board__surface').getBoundingClientRect();return {x:box.x+point.x,y:box.y+point.y};}''',data['heroToken'])
                hero_pixels=Image.open(BytesIO(player.screenshot(clip={'x':hero_at['x']-20,'y':hero_at['y']-20,'width':40,'height':40}))).convert('RGB')
                assert any(r>g*1.15 and g>b*1.15 for r,g,b in hero_pixels.getdata()),'Opening raster covered the selected-floor token'
                spatial_id=gm.evaluate('''async secret=>{
                  window.spatialShow=await fx.live.play({sceneId:fx.map.scene.id,duration:60000,
                    spatial:{planes:[{levelId:null,elevation:0},{levelId:secret,elevation:7}],
                      bounds:{x:180,y:180,width:60,height:60}},
                    objects:[{id:'column',kind:'rect',options:{x:210,y:210,width:60,height:60,fill:'#FF00FF'}}]},
                    {audience:'everyone',preparationMs:100,onUnready:'start'});
                  return spatialShow.id;}''',secret['id'])
                player.bring_to_front()
                player.wait_for_function('id=>fx.live.presentations().some(row=>row.id===id&&row.projection?.visible&&row.state==="playing")',arg=spatial_id)
                assert secret['id'] not in player.evaluate('id=>JSON.stringify(fx.live.presentations().find(row=>row.id===id))',spatial_id)
                point=player.evaluate('''()=>{const at=fx.map.toScreen({x:210,y:210}),box=document.querySelector('.game-board__surface').getBoundingClientRect();
                  return {x:box.x+at.x,y:box.y+at.y};}''')
                def spatial_color():
                    image=Image.open(BytesIO(player.screenshot(clip={'x':point['x']-2,'y':point['y']-2,'width':4,'height':4}))).convert('RGB')
                    return ImageStat.Stat(image).mean
                player.wait_for_timeout(350)
                color=spatial_color(); assert color[0]>150 and color[1]<90 and color[2]>150,color
                player.screenshot(path=str(output/'levels-spatial-open.png'))
                closed=gm.evaluate("surface=>fx.objects.update({area:'surfaces',action:'update',data:{id:surface.id,expectedVersion:surface.version,openings:[]}})",surface['surface'])
                player.wait_for_function('id=>!fx.live.presentations().some(row=>row.id===id&&row.projection?.visible)',arg=spatial_id)
                player.wait_for_timeout(200)
                color=spatial_color(); assert not(color[0]>150 and color[1]<90 and color[2]>150),color
                player.screenshot(path=str(output/'levels-spatial-closed.png'))
                gm.evaluate('spatialShow.cancel()')
                cases.append('Shared spatial effects cross authorized openings, omit private floor identities and disappear when the opening closes')
                player.wait_for_function('async id=>!(await fx.tokens.list()).some(row=>row.id===id)',arg=data['monsterToken'])
                closed_raster=player.evaluate('async()=>(await fx.objects.list()).crossLevelRaster')
                response=player.request.get(base+closed_raster['url']); assert response.ok,response.status
                pixels=Image.open(BytesIO(response.body())).convert('RGBA')
                assert pixels.getchannel('A').getextrema()[1]==0
                player.screenshot(path=str(output/'levels-closed.png'))
                assert player.request.get(base+raster['url']).status==404
                cases.append('Cross-floor volume visibility and server-clipped map pixels disappear when the opening closes; old raster revisions are refused')
                for page in (gm, player): page.evaluate('fx.map.setLevel(null)')
                for locale in ('en', 'pt-BR', 'es'):
                    messages = {} if locale == 'en' else json.loads((harness.ROOT / f'tests/fixtures/locales/{locale}.json').read_text())
                    for width in (1440, 390):
                        gm.set_viewport_size({'width': width, 'height': 1000})
                        gm.evaluate('''async locale=>{
                          window.savedLevelLocale??=window.gravewrightLocale;window.gravewrightLocale=locale;
                          const {openSceneLevels}=await import('/static/gravewright_maps/level-controls.js');
                          await openSceneLevels(gravewrightMaps.current,true,fx.scenes.levels,error=>{throw error;});
                        }''', {'id': locale, 'messages': messages})
                        dialog = gm.locator('[data-window-key=scene-levels]')
                        expect(dialog).to_be_visible()
                        expect(dialog.locator('header strong')).to_have_text(messages.get('Scene levels', 'Scene levels'))
                        assert dialog.evaluate('''node=>{const box=node.getBoundingClientRect();return [...node.querySelectorAll('footer button')].every(button=>{
                          const rect=button.getBoundingClientRect();return rect.left>=box.left&&rect.right<=box.right;});}''')
                        gm.screenshot(path=str(output / f'levels-{locale}-{width}.png'))
                        gm.keyboard.press('Escape'); expect(dialog).to_have_count(0)
                gm.evaluate('window.gravewrightLocale=window.savedLevelLocale')
                gm.set_viewport_size({'width': 1440, 'height': 1000})
                gm.locator('[data-scene-levels-open]').click()
                gm.locator('[data-window-key=scene-levels]').get_by_role('button', name='Create level', exact=True).click()
                editor = gm.locator('[data-window-key=scene-level-editor]')
                editor.locator('[name=name]').fill('New floor')
                editor.locator('[name=bottom]').fill('9'); editor.locator('[name=top]').fill('12')
                editor.locator('[type=submit]').click(); expect(editor).to_have_count(0)
                added = gm.evaluate('async()=> (await fx.scenes.levels.list()).levels.find(level=>level.name==="New floor")')
                gm.locator('[data-scene-levels-open]').click()
                picker = gm.locator('[data-window-key=scene-levels]')
                picker.locator('[name=level]').select_option(added['id'])
                picker.get_by_role('button', name='Edit level', exact=True).click()
                editor.locator('[name=name]').fill('Renamed floor')
                editor.locator('[type=submit]').click(); expect(editor).to_have_count(0)
                assert gm.evaluate('async id=>(await fx.scenes.levels.list()).levels.find(level=>level.id===id).name', added['id']) == 'Renamed floor'
                gm.locator('[data-scene-levels-open]').click()
                picker.locator('[name=level]').select_option(added['id'])
                picker.get_by_role('button', name='Remove level', exact=True).click()
                confirmation = gm.locator('[data-window-key=removal]')
                expect(confirmation).to_be_visible()
                confirmation.locator('[name=destination]').select_option('')
                confirmation.locator('[type=submit]').click(); expect(confirmation).to_have_count(0)
                assert gm.evaluate('async id=>(await fx.scenes.levels.list()).levels.some(level=>level.id===id)', added['id']) is False
                cases.append('Floors persist per member, hide private names and content, and synchronize token assignment through the public SDK and native modal')

            failures = {}
            only = os.environ.get('MODULE_API_SECTIONS', '').split()
            for section in (start, toolbar, chat, sheets, live, styles, screen, map_, renderer, database, execution, native_events, subgraphs, automation, pdf, owner_page, panels, layouts, reconnect, renderer_effects, renderer_media, synchronized_presentations, levels, deactivate):
                if only and section.__name__ not in only: continue
                try:
                    section()
                except Exception as error:
                    line = next(row for row in reversed(traceback.extract_tb(error.__traceback__)) if row.filename == __file__)
                    failures[section.__name__] = f'{line.lineno}: {line.line} -> {str(error)[:900]}'
                    for role, page in pages.items():
                        page.screenshot(path=str(output / f'failed-{section.__name__}-{role}.png'))
            unexpected = {role: [line for line in lines if 'fixture.broken' not in line and 'fixture.previous' not in line]
                          for role, lines in console.items()}
            print(json.dumps({'cases': cases, 'failures': failures, 'errors': errors, 'console': unexpected}, indent=1))
            assert not failures, list(failures)
            assert not errors, errors
        finally:
            browser.close()
    return {'passed': True, 'cases': cases, 'pageErrors': errors}


if __name__ == '__main__':
    harness.check_browser = check_browser
    harness.main()
