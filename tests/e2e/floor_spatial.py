"""Aligned floor maps: opening pixels, private content and native automatic stairs."""
from io import BytesIO
import json
import os
import subprocess
import sys

import map_builder as harness


SETUP = """
import json, os, uuid
from gravewright.maps.models import Scene, Broadcast, SceneNavigation, SceneAssignment
from gravewright.maps import empty_maps, services
from gravewright.actors.models import Actor
from gravewright.combat.models import Encounter
from gravewright.tokens.models import Token
from gravewright.pdf_system.schema import normalize
existing = Scene.objects.get(pk=os.environ['FLOOR_SOURCE'])
gm = existing.campaign.memberships.get(role='gm')
player = existing.campaign.memberships.get(role='player')
def make(name, width, height, color, cell):
    value = empty_maps.create(existing.campaign_id, gm.user_id, {
        'name':name,'width':width,'height':height,'color':color,'gridSize':cell,
        'gridVisible':False,'activate':False,'visibility':'players','measureValue':1,
        'measureUnit':'m','requestId':str(uuid.uuid4())})
    return Scene.objects.get(pk=value['id'])
base = make('Spatial base',840,630,'#226688',70)
upper = make('Spatial upper',420,315,'#663344',35)
services.command(existing.campaign_id,gm.user_id,'floor',{
    'mapId':str(upper.pk),'parentId':str(base.pk),'expectedVersion':upper.version,
    'floor':{'bottom':3,'top':6,'offsetX':70,'offsetY':0}},uuid.uuid4())
hero = Actor.objects.create(campaign=existing.campaign,name='Stair explorer',data=normalize({}),
                            permissions={str(player.user_id):'owner'})
other = Actor.objects.create(campaign=existing.campaign,name='Visible downstairs',data=normalize({}),
                             permissions={'default':'read'})
observer = Token.objects.create(scene=upper,actor=hero,grid_x=4,grid_y=4,elevation=3,
                                body_height=1.8,observer_height=1.6)
target = Token.objects.create(scene=base,actor=other,grid_x=5,grid_y=4,
                              body_height=1.8,observer_height=1.6)
tracker = Encounter.objects.create(scene=base,active=True,round=3,turn=0,version=1,
    combatants=[{'tokenId':str(observer.pk),'initiative':15},{'tokenId':str(target.pk),'initiative':5}])
Broadcast.objects.update_or_create(campaign=existing.campaign,defaults={'scene':base})
SceneAssignment.objects.update_or_create(membership=player,defaults={'scene':upper})
SceneNavigation.objects.update_or_create(membership=gm,defaults={'scene':upper})
print('SPATIAL='+json.dumps({'base':str(base.pk),'upper':str(upper.pk),'observer':str(observer.pk),
    'target':str(target.pk),'tracker':str(tracker.pk)}))
"""


def check_browser(base, seed, output, executable, db_snapshot):
    from PIL import Image
    from playwright.sync_api import sync_playwright, expect
    result = subprocess.run([sys.executable, '-B', 'manage.py', 'shell', '-c', SETUP],
        cwd=harness.ROOT, env={**os.environ, 'FLOOR_SOURCE':seed['selectedScene']},
        text=True, capture_output=True, check=True)
    ids = json.loads(next(line.removeprefix('SPATIAL=') for line in result.stdout.splitlines()
                         if line.startswith('SPATIAL=')))
    errors, cases = [], []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=str(executable))
        try:
            pages = {}
            for role in ('gm', 'player'):
                context = browser.new_context(base_url=base, viewport={'width':1440,'height':1000})
                context.add_cookies([{**seed['sessions'][role], 'url':base}])
                page = context.new_page()
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.goto(f"/game/{seed['campaign']}")
                page.wait_for_function('id=>gravewrightMaps.current?.id===id && !!gravewrightMaps.board?.viewport()',arg=ids['upper'])
                pages[role] = page
            gm, player = pages['gm'], pages['player']

            def api(page, domain, method, scene, payload=None):
                if domain == 'objects':
                    domain, method = 'maps', {'update':'updateObjects', 'list':'layers'}[method]
                return page.evaluate('''({table,scene,domain,method,payload})=>
                    gravewright.forTable(table,{sceneId:scene})[domain][method](payload)''',
                    {'table':seed['campaign'],'scene':scene,'domain':domain,'method':method,'payload':payload or {}})

            def token(scene):
                response = gm.request.get(f"/api/containers/{seed['campaign']}/maps/{scene}/tokens")
                assert response.ok, response.status
                return next(row for row in response.json()['tokens'] if row['id']==ids['observer'])

            def move(scene, x, y):
                row = token(scene)
                return api(player,'tokens','move',scene,{'mapId':scene,'id':ids['observer'],
                    'expectedVersion':row['version'],'gridX':x,'gridY':y,'path':[]})

            def menu(label):
                gm.evaluate('gravewrightMaps.showDirectory()')
                toggle = gm.locator(f'.game-scene-map:has(> [data-scene-id="{ids["base"]}"]) > .game-scene-map__toggle')
                if toggle.count() and toggle.get_attribute('aria-expanded') != 'true': toggle.click()
                gm.locator(f'.game-directory__scene[data-scene-id="{ids["upper"]}"]').click(button='right')
                gm.locator('[role=menu]').get_by_role('menuitem',name=label,exact=True).click()

            menu('Floor openings')
            manager = gm.locator('[data-window-key=floor-openings]'); expect(manager).to_be_visible()
            manager.get_by_role('button',name='Create floor surface',exact=True).click()
            editor = gm.locator('[data-window-key=floor-surface-editor]'); expect(editor).to_be_visible()
            editor.locator('[name=name]').fill('View downstairs')
            editor.locator('[name=top]').fill('3.1')
            editor.get_by_role('button',name='Add opening',exact=True).click()
            for name, value in {'opening0X':105,'opening0Y':70,'opening0Width':175,'opening0Height':175}.items():
                editor.locator(f'[name={name}]').fill(str(value))
            expect(editor.locator('.floor-geometry-opening')).to_have_attribute('points','105,70 280,70 280,245 105,245')
            editor.locator('[type=submit]').click(); expect(editor).to_have_count(0)
            gm.keyboard.press('Escape'); expect(manager).to_have_count(0)
            surface = api(gm,'objects','list',ids['upper'])['surfaces'][0]
            player.wait_for_function('id=>gravewrightTokenState.tokens.some(t=>t.id===id&&t.crossLevel&&!t.canControl)',arg=ids['target'])
            projected = player.evaluate('id=>gravewrightTokenState.tokens.find(t=>t.id===id)',ids['target'])
            assert abs(projected['gridX']-4)<1e-8 and abs(projected['gridY']-4)<1e-8, projected
            answer = api(player,'visibility','query',ids['upper'],{'observerId':ids['observer'],'targetId':ids['target']})
            assert answer['visible'], answer
            raster = api(player,'objects','list',ids['upper'])['crossLevelRaster']
            response = player.request.get(raster['url']); assert response.ok, response.status
            image = Image.open(BytesIO(response.body())).convert('RGBA')
            assert max(image.size)<=512 and image.getchannel('A').getextrema()[1]>0
            player.wait_for_timeout(500)
            rendered = Image.open(BytesIO(player.locator('.game-board canvas').first.screenshot())).convert('RGB')
            import numpy
            pixels = numpy.asarray(rendered).astype(int)
            assert numpy.count_nonzero(numpy.abs(pixels - [34,102,136]).sum(axis=2)<12)>30
            player.screenshot(path=str(output/'floor-opening-visible.png'))
            cases.append('Aligned maps project authorized token volumes and clipped lower-map pixels on the real board')

            def publish_base(visibility):
                state = api(gm,'maps','state',ids['upper'])
                base_map = next(row for row in state['maps'] if row['id']==ids['base'])
                api(gm,'maps','update',ids['base'],{'version':base_map['version'],'settings':{'visibility':visibility}})

            publish_base('gm')
            player.wait_for_function('id=>!gravewrightTokenState.tokens.some(t=>t.id===id)',arg=ids['target'])
            assert player.request.get(raster['url']).status==404
            hidden = api(player,'objects','list',ids['upper'])['crossLevelRaster']
            assert hidden is None, hidden
            publish_base('players')
            player.wait_for_function('id=>gravewrightTokenState.tokens.some(t=>t.id===id&&t.crossLevel)',arg=ids['target'])
            raster = api(player,'objects','list',ids['upper'])['crossLevelRaster']
            cases.append('Revoking access to the lower map withdraws tokens and artwork from the connected player')

            surface = api(gm,'objects','update',ids['upper'],{'area':'surfaces','action':'update','data':{
                'id':surface['id'],'expectedVersion':surface['version'],'openings':[]}})['surface']
            player.wait_for_function('id=>!gravewrightTokenState.tokens.some(t=>t.id===id)',arg=ids['target'])
            closed = api(player,'objects','list',ids['upper'])['crossLevelRaster']
            if closed:
                response = player.request.get(closed['url']); assert response.ok
                assert Image.open(BytesIO(response.body())).getchannel('A').getextrema()[1]==0
            assert player.request.get(raster['url']).status==404
            player.screenshot(path=str(output/'floor-opening-closed.png'))
            cases.append('Closing an opening withdraws cross-map tokens and pixels and rejects stale raster URLs')

            menu('Stairs')
            manager = gm.locator('[data-window-key=floor-stairs]'); expect(manager).to_be_visible()
            manager.get_by_role('button',name='Create stairs',exact=True).click()
            editor = gm.locator('[data-window-key=floor-stairs-editor]'); expect(editor).to_be_visible()
            editor.locator('[name=name]').fill('Main stairs')
            editor.locator('[name=destinationSceneId]').select_option(ids['base'])
            for name, value in {'sourceX':70,'sourceY':70,'sourceWidth':70,'sourceHeight':70,
                                'destinationX':420,'destinationY':280,'destinationWidth':140,'destinationHeight':140}.items():
                editor.locator(f'[name={name}]').fill(str(value))
            editor.locator('[name=bidirectional]').check()
            editor.locator('[name=followController]').check()
            editor.locator('[type=submit]').click(); expect(editor).to_have_count(0)
            gm.keyboard.press('Escape')
            before = api(player,'combat','state',ids['upper'])
            move(ids['upper'],2,2)
            player.wait_for_function('id=>gravewrightMaps.current?.id===id',arg=ids['base'])
            after = api(player,'combat','state',ids['base'])
            assert (after['encounterId'],after['round'],after['version']) == (before['encounterId'],before['round'],before['version'])
            player.wait_for_timeout(350)
            assert player.evaluate('gravewrightMaps.current.id')==ids['base']
            move(ids['base'],8,4)
            move(ids['base'],6,4)
            player.wait_for_function('id=>gravewrightMaps.current?.id===id',arg=ids['upper'])
            assert token(ids['upper'])['elevation']==3
            cases.append('Native stairs transfer a player-owned token in both directions, follow its controller and preserve combat without arrival loops')

            for locale in ('en','pt-BR','es'):
                harness.change_locale(gm,locale,seed['campaign']); gm.reload()
                gm.wait_for_function('!!gravewrightMaps.board?.viewport()')
                messages = {} if locale=='en' else json.loads((harness.ROOT/f'tests/fixtures/locales/{locale}.json').read_text())
                for width in (1440,390):
                    gm.set_viewport_size({'width':width,'height':1000})
                    for label, key in (('Floor openings','floor-openings'),('Stairs','floor-stairs')):
                        menu(messages.get(label,label))
                        modal = gm.locator(f'[data-window-key={key}]'); expect(modal).to_be_visible()
                        box = modal.bounding_box(); assert box['x']>=0 and box['x']+box['width']<=width+1, box
                        gm.screenshot(path=str(output/f'{key}-{locale}-{width}.png'))
                        if key=='floor-openings':
                            modal.locator(f'[data-surface-id="{surface["id"]}"]').get_by_role('button',name=messages.get('Edit','Edit'),exact=True).click()
                            editor_key = 'floor-surface-editor'
                        else:
                            modal.get_by_role('button',name=messages.get('Create stairs','Create stairs'),exact=True).click()
                            editor_key = 'floor-stairs-editor'
                        editor = gm.locator(f'[data-window-key={editor_key}]'); expect(editor).to_be_visible()
                        box = editor.bounding_box(); assert box['x']>=0 and box['x']+box['width']<=width+1, box
                        gm.screenshot(path=str(output/f'{editor_key}-{locale}-{width}.png'))
                        gm.keyboard.press('Escape'); expect(editor).to_have_count(0)
                        gm.keyboard.press('Escape'); expect(modal).to_have_count(0)
            cases.append('Opening and stair managers fit desktop and mobile in English, Portuguese and Spanish')
            harness.change_locale(gm,'en',seed['campaign']); gm.reload()
            gm.wait_for_function('!!gravewrightMaps.board?.viewport()')
            landing = next(row for row in api(gm,'objects','list',ids['base'])['zones'] if row.get('region'))
            api(gm,'objects','update',ids['base'],{'area':'zones','action':'delete','data':{
                'zone_id':landing['id'],'expected_version':landing['version']}})
            source = next(row for row in api(gm,'objects','list',ids['upper'])['zones'] if row.get('region'))
            menu('Stairs')
            manager = gm.locator('[data-window-key=floor-stairs]')
            manager.locator(f'[data-stair-region-id="{source["id"]}"]').get_by_role('button',name='Edit',exact=True).click()
            editor = gm.locator('[data-window-key=floor-stairs-editor]')
            expect(editor.locator('[name=destinationRegionId]')).to_have_value(landing['id'])
            editor.locator('[name=name]').fill('Disabled stairs')
            editor.locator('[name=enabled]').uncheck()
            editor.locator('[type=submit]').click(); expect(editor).to_have_count(0)
            saved = next(row for row in api(gm,'objects','list',ids['upper'])['zones'] if row['id']==source['id'])
            assert not saved['enabled'] and saved['region']['name']=='Disabled stairs'
            assert saved['region']['transition']['destinationRegionId']==landing['id']
            cases.append('A deleted landing remains identifiable and its source can be renamed and disabled in the real editor')
            assert not errors, errors
            return {'passed':True,'cases':cases,'pageErrors':errors}
        finally:
            browser.close()


if __name__ == '__main__':
    harness.check_browser = check_browser
    harness.main()
