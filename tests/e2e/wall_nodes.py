"""Synthetic tabletop acceptance for straight node editing and direct deletion."""
from io import BytesIO
import json
import map_builder as harness


def check_browser(base, seed, output, executable, db_snapshot):
    from PIL import Image
    from playwright.sync_api import sync_playwright, expect
    errors, cases, deletes = [], [], []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(**({'executable_path': str(executable)} if executable else {}))
        context = browser.new_context(base_url=base, viewport={'width': 1440, 'height': 1000})
        context.add_cookies([{**seed['sessions']['gm'], 'url': base}])
        page = context.new_page()
        page.on('pageerror', lambda error: errors.append(str(error)))
        def sent(raw):
            frame = json.loads(raw)
            payload = frame.get('payload', {})
            data = payload.get('data', {})
            if frame.get('type') == 'maps.command' and data.get('area') == 'wall-selection' and data.get('action') == 'delete':
                deletes.append(data['data']['wall_ids'])
        page.on('websocket', lambda socket: socket.on('framesent', sent))
        page.goto(f'/game/{seed["campaign"]}')
        page.wait_for_function('window.gravewrightMaps?.current?.id')
        csrf = page.request.get('/__gravewright/csrf').json()
        image = Image.new('RGB', (512, 512), '#242b32')
        stream = BytesIO(); image.save(stream, 'PNG'); image.close()
        upload = page.request.post(f'/api/containers/{seed["campaign"]}/scene-upload',
            headers={csrf['header']: csrf['token']}, multipart={
                'map': {'name': 'nodes.png', 'mimeType': 'image/png', 'buffer': stream.getvalue()},
                'name': 'Wall nodes', 'settings': '{}'})
        assert upload.ok, upload.text()
        scene = upload.json()['id']
        page.wait_for_function('id=>window.gravewrightMaps?.current?.id===id', arg=scene)

        def command(area, action, data):
            return page.evaluate("p=>gravewrightRealtime.mapCommand('objects',p)",
                {'mapId': scene, 'area': area, 'action': action, 'data': data})
        def create(kind, x1, y1, x2, y2):
            return command('walls', 'create', dict(kind=kind, x1=x1, y1=y1, x2=x2, y2=y2))['wall']['id']
        def screen(x, y):
            return page.evaluate('''([x,y])=>{const r=document.querySelector('.game-board__surface').getBoundingClientRect(),v=gravewrightMaps.board.viewport();return {x:r.left+v.x+x*v.scale,y:r.top+v.y+y*v.scale}}''', [x,y])
        def drag(a, b, shift=False):
            page.mouse.move(**screen(*a))
            if shift: page.keyboard.down('Shift')
            page.mouse.down(); page.mouse.move(**screen(*b), steps=8); page.mouse.up()
            if shift: page.keyboard.up('Shift')
        def walls(): return page.request.get(f'/api/maps/{scene}/state').json()['walls']
        def geometry(wall_id, coordinates):
            page.wait_for_function('''async ({scene,id,coordinates})=>{
                const s=await(await fetch(`/api/maps/${scene}/state`)).json(), w=s.walls.find(w=>w.id===id);
                return w&&['x1','y1','x2','y2'].every((k,i)=>Math.abs(w[k]-coordinates[i])<.001);
            }''', arg={'scene': scene, 'id': wall_id, 'coordinates': coordinates})
        def ready():
            expect(page.locator('.wall-workspace [data-wall-node][cursor=wait]')).to_have_count(0)
        def absent(wall_id):
            expect(page.locator(f'.wall-workspace [data-wall-id="{wall_id}"]')).to_have_count(0)
            assert all(w['id'] != wall_id for w in walls())
            expect(page.locator('[data-window-key="scene-selection-delete"]')).to_have_count(0)

        a = create('wall', 80, 100, 240, 100)
        b = create('wall', 240, 100, 240, 260)
        door = create('door', 320, 300, 400, 300)
        page.keyboard.press('F6'); page.keyboard.press('v')
        expect(page.locator('.wall-workspace [data-wall-node]')).to_have_count(6)
        before = walls()
        drag((160,100), (180,150))
        assert walls() == before
        expect(page.locator('.selection-workspace [data-selected-object]')).to_have_count(0)
        drag((80,100), (50,140)); geometry(a, [50,140,240,100]); ready()
        drag((50,140), (110,100)); geometry(a, [110,100,240,100]); ready()
        cases.append('Body selects without moving; free endpoint extends and shortens a straight wall')
        drag((240,100), (270,120))
        geometry(a, [110,100,270,120]); geometry(b, [270,120,240,260]); ready()
        cases.append('Joined endpoints move together without moving the opposite ends')
        page.mouse.move(**screen(110,100)); page.mouse.down(); page.mouse.move(**screen(140,140), steps=5)
        page.keyboard.press('Escape'); page.mouse.up()
        geometry(a, [110,100,270,120])
        # A new straight vertex is inserted with a double-click.
        page.mouse.dblclick(**screen(190,110))
        expect(page.locator('.wall-workspace [data-wall-node]')).to_have_count(8); ready()
        assert len(walls()) == 4
        cases.append('Escape cancels a drag; double-click inserts a straight node')
        drag((400,300), (430,330)); geometry(door, [320,300,430,330]); ready()
        page.screenshot(path=str(output/'node-editing.png'))
        page.mouse.click(**screen(375,315)); page.keyboard.press('Delete'); absent(door); ready()
        cases.append('Door endpoint resizes; Delete removes the selected door without confirmation')
        page.mouse.click(**screen(255,190), button='right')
        page.get_by_role('menu', name='Wall actions').get_by_role('button', name='Remove selection', exact=True).click()
        absent(b); ready()
        cases.append('Context menu removes a wall immediately without confirmation')
        remaining = {wall['id'] for wall in walls()}
        def many(count):
            rows = [{'kind': 'door' if i%3 == 0 else 'wall',
                     'x1': 30+(i%40)*10, 'x2': 35+(i%40)*10,
                     'y1': 310+(i//40)*8, 'y2': 310+(i//40)*8} for i in range(count)]
            ids = []
            for start in range(0, count, 500):
                ids.extend(command('wall-selection', 'paste', {'walls': rows[start:start+500]})['walls'])
            expect(page.locator('.wall-workspace [data-wall-id]')).to_have_count(count+len(remaining))
            return ids
        ids = many(785)
        drag((15,295), (440,480))
        expect(page.locator('.wall-workspace [data-wall-selected=true]')).to_have_count(785)
        start = len(deletes)
        page.keyboard.press('Delete')
        expect(page.locator('.wall-workspace [data-wall-id]')).to_have_count(len(remaining)); ready()
        assert {wall['id'] for wall in walls()} == remaining
        assert sorted(map(len, deletes[start:])) == [285,500],deletes[start:]
        assert set(sum(deletes[start:], [])) == set(ids)
        expect(page.locator('[data-window-key="scene-selection-delete"]')).to_have_count(0)
        cases.append('Marquee Delete removes 785 mixed walls/doors in bounded batches and preserves unselected walls')
        ids = many(605)
        page.keyboard.press('Control+a')
        expect(page.locator('.wall-workspace [data-wall-selected=true]')).to_have_count(605+len(remaining))
        start = len(deletes)
        page.mouse.click(**screen(32,310), button='right')
        page.get_by_role('menu', name='Wall actions').get_by_role('button', name='Remove selection', exact=True).click()
        expect(page.locator('.wall-workspace [data-wall-id]')).to_have_count(0); ready()
        assert walls() == []
        assert set(sum(deletes[start:], [])) == set(ids)|remaining
        assert all(len(batch)<=500 for batch in deletes[start:])
        cases.append('Ctrl+A and context Remove selection delete all selected walls/doors without a confirmation')
        page.keyboard.press('w')
        page.locator('[data-preset=normal]').click()
        page.mouse.click(**screen(60,100))
        page.mouse.click(**screen(160,100))
        expect(page.locator('.wall-workspace [data-wall-id]')).to_have_count(1); ready()
        page.mouse.click(**screen(160,200))
        expect(page.locator('.wall-workspace [data-wall-id]')).to_have_count(2); ready()
        completed = walls()
        page.mouse.move(**screen(250,240))
        expect(page.locator('.wall-workspace line[stroke-dasharray]')).to_have_count(1)
        page.mouse.click(**screen(250,240), button='right')
        expect(page.locator('.wall-workspace line[stroke-dasharray]')).to_have_count(0)
        expect(page.get_by_role('menu', name='Wall actions')).to_have_count(0)
        assert walls() == completed
        page.mouse.click(**screen(300,350))
        preview = page.locator('.wall-workspace line[stroke-dasharray]')
        expect(preview).to_have_attribute('x1','300')
        expect(preview).to_have_attribute('y1','350')
        page.mouse.click(**screen(110,100), button='right')
        expect(preview).to_have_count(0)
        expect(page.get_by_role('menu', name='Wall actions')).to_have_count(0)
        assert walls() == completed
        cases.append('Right-click cancels manual continuation on empty space or a wall, preserves completed segments and starts the next chain fresh')
        # Other workspaces must retain their own selection controller.
        light = command('lights', 'create', {'x': 350, 'y': 380})['light']['id']
        page.keyboard.press('F7'); page.keyboard.press('v')
        drag((350,380), (380,410))
        page.wait_for_function('''async ({scene,id})=>{const s=await(await fetch(`/api/maps/${scene}/state`)).json();return s.lights.some(l=>l.id===id&&Math.abs(l.x-380)<.001&&Math.abs(l.y-410)<.001)}''', arg={'scene':scene,'id':light})
        cases.append('Lighting still uses its ordinary object selection and movement')
        context.close(); browser.close()
    assert not errors, errors
    return {'passed': True, 'cases': cases, 'pageErrors': errors}


if __name__ == '__main__':
    harness.check_browser = check_browser
    harness.main()
