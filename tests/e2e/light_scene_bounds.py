"""Actual light pixels stay inside the map after panning and zooming."""
from io import BytesIO

from PIL import Image, ImageChops
import map_builder as harness


def check_browser(base, seed, output, executable, db_snapshot):
    from scripts.runtime_storage import configure_runtime_storage
    configure_runtime_storage(harness.ROOT, output / 't')
    from playwright.sync_api import sync_playwright

    cases, errors = [], []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(**({'executable_path': str(executable)} if executable else {}))
        try:
            pages = {}
            scene = seed['broadcastScene']
            for role in ('gm', 'player'):
                context = browser.new_context(viewport={'width': 1440, 'height': 1000})
                context.add_cookies([{**seed['sessions'][role], 'url': base}])
                page = context.new_page()
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.goto(f"{base}/game/{seed['campaign']}")
                page.wait_for_function('!!window.gravewrightMaps?.board?.viewport()')
                if role == 'gm':
                    page.evaluate("id => dispatchEvent(new CustomEvent('gravewright:open-scene',{detail:{id}}))", scene)
                page.wait_for_function('id => gravewrightMaps.current?.id === id', arg=scene)
                page.evaluate("window.addEventListener('gravewright:map-layers',e=>window.lightState=e.detail)")
                pages[role] = page

            def command(area, action, data):
                return pages['gm'].evaluate("a => gravewrightRealtime.mapCommand('objects',a)",
                    {'mapId': scene, 'area': area, 'action': action, 'data': data})

            def picture(page):
                page.wait_for_timeout(250)
                return Image.open(BytesIO(page.locator('.game-board canvas').first.screenshot())).convert('RGB')

            command('lighting', 'update', {'mode': 'none', 'darkness': 0, 'lights_out': False})
            for page in pages.values():
                canvas = page.locator('.game-board canvas').first
                bounds = canvas.bounding_box()
                page.mouse.move(bounds['x'] + 200, bounds['y'] + 200)
                page.mouse.down(button='middle')
                page.mouse.move(bounds['x'] + 500, bounds['y'] + 380, steps=10)
                page.mouse.up(button='middle')

            for zoomed in (False, True):
                if zoomed:
                    for page in pages.values():
                        page.mouse.move(550, 400)
                        page.mouse.wheel(0, 250)
                        page.wait_for_timeout(300)
                before = {role: picture(page) for role, page in pages.items()}
                for angle in (360, 90):
                    light = command('lights', 'create', {'x': 256, 'y': 20,
                        'bright_radius': 7, 'dim_radius': 10, 'intensity': 1,
                        'color': '#ff3300', 'angle': angle, 'rotation': 270, 'animation': 'torch'})['light']['id']
                    for role, page in pages.items():
                        page.wait_for_function('id => window.lightState?.lights.some(l=>l.id===id)', arg=light)
                        after = picture(page)
                        view = page.evaluate('gravewrightMaps.board.viewport()')
                        left, top = round(view['x']), round(view['y'])
                        right, bottom = round(view['x'] + 512 * view['scale']), round(view['y'] + 512 * view['scale'])
                        delta = ImageChops.difference(before[role], after)
                        w, h = delta.size
                        for rect in [(0,0,w,top-2), (0,bottom+2,w,h), (0,top,left-2,bottom), (right+2,top,w,bottom)]:
                            assert delta.crop(rect).getbbox() is None, (role, angle, zoomed, rect, 'light escaped scene')
                        if angle == 360:
                            assert delta.crop((left+2,top+2,right-2,bottom-2)).getbbox(), 'light must still brighten map pixels'
                        after.save(output / f'{role}-{angle}-zoom-{zoomed}.png')
                        cases.append(f'{role}: {angle} degree animated light, zoom={zoomed}, no pixels outside map')
                    command('lights', 'delete', {'light_id': light})
                    for page in pages.values():
                        page.wait_for_function('id => window.lightState?.lights.every(l=>l.id!==id)', arg=light)
            assert not errors, errors
        finally:
            browser.close()
    return {'passed': True, 'cases': cases, 'pageErrors': errors}


if __name__ == '__main__':
    harness.check_browser = check_browser
    harness.main()
