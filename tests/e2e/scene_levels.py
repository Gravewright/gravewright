"""Scene-directory floor relationships, four map sources and legacy conversion."""
import base64
from io import BytesIO
import json
import os
import subprocess
import sys
import map_builder as harness

SETUP = """
import json, os, uuid
from gravewright.maps.models import Scene, SceneLevel, SceneObject, Broadcast, SceneNavigation
from gravewright.maps import empty_maps, objects
from gravewright.actors.models import Actor
from gravewright.tokens.models import Token
from gravewright.pdf_system.schema import normalize
scene = Scene.objects.get(pk=os.environ['LEVEL_SCENE'])
gm = scene.campaign.memberships.get(role='gm')
player = scene.campaign.memberships.get(role='player').user
Broadcast.objects.filter(campaign=scene.campaign).update(scene=scene)
existing = empty_maps.create(scene.campaign_id, gm.user_id, {'name':'Existing aligned map','width':350,'height':280,
    'color':'#663344','gridSize':35,'gridVisible':True,'activate':False,'visibility':'players','requestId':str(uuid.uuid4())})
SceneNavigation.objects.update_or_create(membership=gm,defaults={'scene':scene})
legacy = SceneLevel.objects.create(scene=scene,name='Old basement',bottom=-3,top=0,visibility='gm')
wall = SceneObject.objects.create(scene=scene,level=legacy,kind='walls',data=objects.wall({'kind':'door','x1':70,'y1':70,'x2':140,'y2':70}))
actor = Actor.objects.create(campaign=scene.campaign,name='Floor hero',data=normalize({}),permissions={str(player.pk):'owner'})
token = Token.objects.create(scene=scene,actor=actor,grid_x=1,grid_y=1)
print('FLOORS='+json.dumps({'existing':existing['id'],'legacy':str(legacy.pk),'wall':str(wall.pk),'token':str(token.pk),'player':str(player.pk)}))
"""


def check_browser(base, seed, output, executable, db_snapshot):
    from PIL import Image
    from playwright.sync_api import sync_playwright, expect
    result = subprocess.run([sys.executable, '-B', 'manage.py', 'shell', '-c', SETUP], cwd=harness.ROOT,
        env={**os.environ, 'LEVEL_SCENE': seed['selectedScene']}, text=True, capture_output=True, check=True)
    ids = json.loads(next(line.removeprefix('FLOORS=') for line in result.stdout.splitlines() if line.startswith('FLOORS=')))
    image = BytesIO(); Image.new('RGB', (140, 140), '#aaccee').save(image, 'PNG')
    uvtt = {'format': .2, 'resolution': {'map_origin': {'x': 0, 'y': 0}, 'map_size': {'x': 2, 'y': 2}, 'pixels_per_grid': 70},
        'line_of_sight': [[{'x':0,'y':0},{'x':2,'y':0}]], 'portals': [], 'lights': [],
        'image':base64.b64encode(image.getvalue()).decode()}
    errors, cases = [], []
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=str(executable))
        try:
            context = browser.new_context(viewport={'width':1440,'height':1000})
            context.add_cookies([{**seed['sessions']['gm'],'url':base}])
            gm = context.new_page(); gm.on('pageerror', lambda e: errors.append(str(e)))
            gm.goto(f"{base}/game/{seed['campaign']}")
            gm.wait_for_function('!!window.gravewrightMaps?.board?.viewport()')
            editor = gm.locator('[data-window-key=scene-floor]')

            def maps():
                return gm.request.get(f"{base}/api/containers/{seed['campaign']}/scenes").json()['maps']

            def directory():
                gm.evaluate('gravewrightMaps.showDirectory()')
                for folder in (seed['parentFolder'],seed['folder']):
                    toggle = gm.locator(f'[data-map-folder="{folder}"] > header > .gw-folder__toggle')
                    if toggle.count() and toggle.get_attribute('aria-expanded') != 'true': toggle.click()
                toggle = gm.locator(f'.game-scene-map:has(> [data-scene-id="{seed["selectedScene"]}"]) > .game-scene-map__toggle')
                if toggle.count() and toggle.get_attribute('aria-expanded') != 'true': toggle.click()

            def menu(identifier, label):
                directory()
                gm.locator(f'.game-directory__scene[data-scene-id="{identifier}"]').click(button='right')
                gm.locator('[role=menu]').get_by_role('menuitem', name=label, exact=True).click()

            def new_floor(source):
                menu(seed['selectedScene'],'Add floor')
                editor.locator('[name=method]').select_option('new')
                editor.locator('[type=submit]').click()
                chooser = gm.locator('.game-scene-create'); expect(chooser).to_be_visible()
                assert chooser.locator('[data-map-create]').count() == 4
                chooser.locator(f'[data-map-create={source}]').click()

            expect(gm.locator('[data-scene-levels-open],[data-level-tool],[data-level-controls],[data-scene-builder-open]')).to_have_count(0)
            before = maps()
            menu(ids['existing'],'Configure as floor')
            editor.locator('[name=parent]').select_option(seed['selectedScene'])
            editor.locator('[name=offsetX]').fill('70')
            editor.locator('[type=submit]').click(); expect(editor).to_have_count(0)
            linked = next(row for row in maps() if row['id']==ids['existing'])
            assert len(maps()) == len(before) and linked['parentId']==seed['selectedScene']
            assert linked['floor'] == {'bottom':3,'top':6,'offsetX':70,'offsetY':0}, linked
            assert (linked['width'],linked['height'],linked['gridSize']) == (350,280,35)
            cases.append('Existing map becomes a floor without copying its raster/grid; separate Scene Levels tool is absent')

            player_context = browser.new_context(viewport={'width':1000,'height':800})
            player_context.add_cookies([{**seed['sessions']['player'],'url':base}]); player = player_context.new_page()
            player.goto(f"{base}/game/{seed['campaign']}"); player.wait_for_function('!!window.gravewrightMaps?.board?.viewport()')
            menu(ids['existing'],'Transfer tokens here')
            editor.locator(f'[name=tokens][value="{ids["token"]}"]').check()
            assert editor.locator('[name=gridX]').input_value() == '0'
            assert editor.locator('[name=gridY]').input_value() == '1'
            editor.locator(f'[name=followers][value="{ids["player"]}"]').check()
            editor.locator('[type=submit]').click(); expect(editor).to_have_count(0)
            player.wait_for_function('id=>gravewrightMaps.current.id===id',arg=ids['existing'])
            token = player.request.get(f"{base}/api/containers/{seed['campaign']}/maps/{ids['existing']}/tokens").json()['tokens'][0]
            assert (token['gridX'],token['gridY'],token['elevation']) == (0,1,3), token
            cases.append('Native transfer respects alignment and follows the selected player')

            new_floor('empty')
            empty = gm.locator('[data-window-key="scene-form:empty"]'); expect(empty).to_be_visible()
            empty.locator('[name=name]').fill('Blank floor')
            empty.locator('[name=width]').fill('210'); empty.locator('[name=height]').fill('140')
            empty.locator('[type=submit]').click(); expect(empty).to_have_count(0)
            gm.wait_for_function('gravewrightMaps.current?.name==="Blank floor" && !!gravewrightMaps.current.floor')
            new_floor('upload')
            upload = gm.locator('[data-window-key="scene-form:upload"]')
            upload.locator('input[type=file]').set_input_files({'name':'Uploaded floor.png','mimeType':'image/png','buffer':image.getvalue()})
            upload.locator('[type=submit]').click(); expect(upload).to_have_count(0)
            gm.wait_for_function('gravewrightMaps.current?.name==="Uploaded floor" && !!gravewrightMaps.current.floor')
            new_floor('uvtt')
            importer = gm.locator('[data-universal-vtt]')
            importer.locator('[data-uvtt-file]').set_input_files({'name':'Imported floor.uvtt','mimeType':'application/json','buffer':json.dumps(uvtt).encode()})
            importer.locator('[data-uvtt-submit]').click()
            gm.wait_for_function('gravewrightMaps.current?.name==="Imported floor" && !!gravewrightMaps.current.floor')
            importer.locator('[data-uvtt-close]').click()
            new_floor('builder')
            gm.wait_for_url(f'**/game/{seed["campaign"]}/map-builder?project=*')
            expect(gm.locator('[data-builder-generate]')).to_be_enabled(timeout=30000)
            gm.locator('[data-builder-generate]').click()
            gm.wait_for_url(f'**/game/{seed["campaign"]}?*',timeout=60000)
            gm.wait_for_function('!!window.gravewrightMaps?.board?.viewport()')
            assert gm.evaluate('gravewrightMaps.current.floor.bottom') == 15
            cases.append('Empty, upload, Universal VTT and Map Builder all create ordinary linked floor maps')

            menu(seed['selectedScene'],'Convert existing levels to maps')
            confirmation = gm.locator('[data-window-key=removal]'); expect(confirmation).to_be_visible()
            confirmation.locator('[type=submit]').click(); expect(confirmation).to_have_count(0)
            converted = next(row for row in maps() if row['name']=='Old basement')
            assert converted['floor']['bottom']==-3 and converted['parentId']==seed['selectedScene']
            state = gm.request.get(f"{base}/api/maps/{converted['id']}/state").json()
            assert state['walls'][0]['id']==ids['wall']
            assert not next(row for row in maps() if row['id']==seed['selectedScene'])['sceneLevels']
            cases.append('Confirmed conversion retains wall identity and exposes the basement as a normal scene')

            for locale in ('en','pt-BR','es'):
                harness.change_locale(gm,locale,seed['campaign']); gm.reload()
                gm.wait_for_function('!!window.gravewrightMaps?.board?.viewport()')
                messages = {} if locale=='en' else json.loads((harness.ROOT/f'tests/fixtures/locales/{locale}.json').read_text())
                for width in (1440,390):
                    gm.set_viewport_size({'width':width,'height':1000})
                    menu(ids['existing'],messages.get('Floor settings','Floor settings'))
                    expect(editor.locator('header strong')).to_have_text(messages.get('Floor settings','Floor settings'))
                    box = editor.bounding_box(); assert box['x']>=0 and box['x']+box['width']<=width+1, box
                    gm.screenshot(path=str(output/f'floor-settings-{locale}-{width}.png'))
                    gm.keyboard.press('Escape'); expect(editor).to_have_count(0)
            cases.append('Floor settings fit desktop and mobile in English, Portuguese and Spanish')
            assert not errors, errors
            return {'passed':True,'cases':cases,'pageErrors':errors}
        finally:
            browser.close()


if __name__ == '__main__':
    harness.check_browser = check_browser
    harness.main()
