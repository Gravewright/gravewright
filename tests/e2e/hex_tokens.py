"""Hexagonal scenes in two real browsers: tokens, keys, routes, ruler, walls and the fog brush."""

import json
from io import BytesIO

from migration_closure import main
from PIL import Image
from playwright.sync_api import expect

CELL, ROW, LEFT, TOP = 80, 3**.5 / 2, 40, 20
SEED = """
from gravewright.actors.models import Actor
from gravewright.maps.models import SceneState
from gravewright.pdf_system.schema import normalize
from gravewright.tokens.models import Token
s.settings={**s.settings,'gridType':'hex-vertical','gridSize':80,'gridOffsetX':40,'gridOffsetY':20,'measureValue':6,'measureUnit':'mi',
 'gridColor':'#ffffff','gridOpacity':1}
s.save()
def piece(name,size,x,y,**permissions):
    actor=Actor.objects.create(campaign=c,name=name,permissions=permissions,data=normalize({'token':{'size':size,'display':{'name':True}}}))
    return actor,Token.objects.create(scene=s,actor=actor,grid_x=x,grid_y=y)
R=3**-.5;H=3**.5/2
_,hero=piece('Hero',1,5,round(R+4*H-.5,6),**{str(player.pk):'owner'})
_,ogre=piece('Ogre',2,8.5,round(2*R+4*H-1,6))
late=Actor.objects.create(campaign=c,name='Newcomer',data=normalize({'token':{'size':1}}))
SceneState.objects.update_or_create(scene=s,defaults={'lighting':{'mode':'manual','darkness':0,'lights_out':False},
 'fog':{'enabled':False,'baseline':'reveal_all','version':1,'ops':[]}})
result.update(hero=str(hero.pk),ogre=str(ogre.pk),late=str(late.pk))
"""


def center(column, row):
    """Center of a hexagon by row and place in the row, in cells."""
    return column + .5 + row % 2 / 2, 3**-.5 + row * ROW


def check(gm, player, data, output):
    for page in (gm, player):
        page.set_default_timeout(10_000)

    def state():
        return gm.evaluate("async id=>(await fetch(`/api/maps/${id}/state`)).json()", data["map"])

    def token(page, name):
        return page.evaluate("id=>gravewrightTokenState.tokens.find(t=>t.id===id)", data[name])

    def rests(name, x, y, size=1, pages=(gm, player)):
        for page in pages:
            try:
                page.wait_for_function("""([id,x,y])=>gravewrightTokenState.tokens.some(t=>t.id===id
                    &&Math.abs(t.gridX-x)<1e-3&&Math.abs(t.gridY-y)<1e-3)""", arg=[data[name], x - size / 2, y - size / 2], timeout=5000)
            except Exception as error:
                raise AssertionError((name, "expected", x - size / 2, y - size / 2, token(page, name))) from error
        gm.wait_for_timeout(200)

    def screen(page, x, y):
        view, box = page.evaluate("gravewrightMaps.board.viewport()"), page.locator(".game-board canvas").first.bounding_box()
        return (box["x"] + view["x"] + (LEFT + x * CELL) * view["scale"], box["y"] + view["y"] + (TOP + y * CELL) * view["scale"])

    def drag(page, start, end, key=None):
        page.mouse.move(*screen(page, *start))
        page.mouse.down()
        if key:
            page.keyboard.down(key)
        page.mouse.move(*screen(page, *end), steps=8)
        page.mouse.up()
        if key:
            page.keyboard.up(key)

    gm.wait_for_function("gravewrightTokenState?.tokens.length===2")
    rests("hero", *center(5, 4))

    # The outline under a dragged token is the hexagon where it will rest.
    aim = center(6, 5)
    player.mouse.move(*screen(player, *center(5, 4)))
    player.mouse.down()
    player.mouse.move(*screen(player, aim[0] + .2, aim[1] - .25), steps=8)
    expect(player.locator("polygon.token-workspace__destination")).to_have_count(1)
    player.screenshot(path=str(output / "hex-drag.png"))
    player.mouse.up()
    rests("hero", *aim)
    drag(player, aim, (aim[0] + .3, aim[1] + .2), "Alt")
    rests("hero", aim[0] + .3, aim[1] + .2)
    drag(player, (aim[0] + .3, aim[1] + .2), center(5, 4))
    rests("hero", *center(5, 4))
    corner = (center(9, 4)[0], center(9, 4)[1] + 3**-.5)
    ogre = token(gm, "ogre")
    drag(gm, (ogre["gridX"] + 1, ogre["gridY"] + 1), (corner[0] + 1.1, corner[1] + .15))
    rests("ogre", corner[0] + 1, corner[1], 2)
    print("Dragging: one hexagon, three hexagons for size 2, free with Alt", flush=True)

    player.mouse.click(*screen(player, *center(5, 4)))
    player.wait_for_function("id=>gravewrightTokenSelection.includes(id)", arg=data["hero"])
    for keys, place in ((["ArrowRight"], (6, 4)), (["ArrowDown"], (6, 5)), (["ArrowDown"], (6, 6)), (["ArrowUp"], (6, 5)),
                        (["ArrowLeft"], (5, 5)), (["ArrowLeft", "ArrowUp"], (5, 4)), (["ArrowRight", "ArrowDown"], (5, 5)),
                        (["ArrowLeft", "ArrowDown"], (5, 6)), (["ArrowRight", "ArrowUp"], (5, 5)), (["ArrowUp"], (5, 4))):
        player.evaluate("""keys=>new Promise(resolve=>requestAnimationFrame(()=>{
            for(const type of ['keydown','keyup'])for(const key of keys)dispatchEvent(new KeyboardEvent(type,{key,bubbles:true,cancelable:true}));
            resolve();}))""", keys)
        rests("hero", *center(*place))
    print("Keys: six neighbors, and a straight line up and down", flush=True)

    # A route of two legs, counted in hexagons of 6 miles.
    player.keyboard.down("Control")
    for place in ((8, 4), (8, 7)):
        player.mouse.click(*screen(player, *center(*place)))
    expect(player.locator(".token-workspace__route-distance").first).to_have_text("18 mi")
    expect(player.locator(".token-workspace__route")).to_contain_text("36 mi")
    player.screenshot(path=str(output / "hex-route.png"))
    player.keyboard.up("Control")
    rests("hero", *center(8, 7))
    print("Route: three hexagons and three more", flush=True)

    # Dropping an actor centers it by the size on its sheet.
    x, y = screen(gm, center(3, 6)[0] + .2, center(3, 6)[1] - .2)
    gm.evaluate("""([id,x,y])=>{const transfer=new DataTransfer();transfer.setData('application/x-gravewright-actor',JSON.stringify({actorId:id}));
        document.querySelector('.game-board__surface').dispatchEvent(new DragEvent('drop',{dataTransfer:transfer,clientX:x,clientY:y,bubbles:true,cancelable:true}));}""",
                [data["late"], x, y])
    gm.wait_for_function("gravewrightTokenState.tokens.length===3")
    data["added"] = gm.evaluate("known=>gravewrightTokenState.tokens.find(t=>!known.includes(t.id)).id", [data["hero"], data["ogre"]])
    rests("added", *center(3, 6), pages=(gm,))
    print("Dropped actor: centered in its hexagon", flush=True)

    # The ruler counts hexagons for both members, wherever the line starts inside them.
    gm.get_by_role("button", name="Measure", exact=True).click()
    expect(gm.locator(".measure-panel")).to_be_visible()
    a, b = center(2, 2), center(6, 2)
    drag(gm, (a[0] - .3, a[1] + .1), (b[0] + .2, b[1] - .3))
    for page in (gm, player):
        expect(page.locator(".measurement-workspace text").first).to_have_text("24 mi")
    gm.screenshot(path=str(output / "hex-ruler.png"))
    print("Ruler: four hexagons for the GM and the player", flush=True)

    # Shift takes walls to the corners of the hexagons.
    gm.get_by_role("button", name="Walls", exact=True).click()
    gm.locator("[data-wall-tool=wall]").click()
    gm.locator(".wall-picker [data-preset=normal]").click()
    top, side = (center(2, 8)[0], center(2, 8)[1] - 3**-.5), (center(2, 8)[0] + .5, center(2, 8)[1] - 3**-.5 / 2)
    gm.keyboard.down("Shift")
    gm.mouse.click(*screen(gm, top[0] + .06, top[1] + .05))
    gm.mouse.move(*screen(gm, side[0] - .02, side[1] + .06), steps=3)
    gm.mouse.click(*screen(gm, side[0] - .02, side[1] + .06))
    gm.keyboard.up("Shift")
    walls = []
    for _ in range(50):
        walls = state()["walls"]
        if walls:
            break
        gm.wait_for_timeout(100)
    assert walls, "no wall was drawn"
    for name, expected in (("x1", LEFT + top[0] * CELL), ("y1", TOP + top[1] * CELL), ("x2", LEFT + side[0] * CELL), ("y2", TOP + side[1] * CELL)):
        assert abs(walls[0][name] - expected) < .01, (name, walls[0], expected)
    print("Walls: drawn between two corners", flush=True)

    # The fog brush paints whole hexagons, with no line between neighbors.
    gm.keyboard.press("Escape")
    gm.evaluate("id=>gravewrightRealtime.mapCommand('objects',{mapId:id,area:'fog',action:'enable',data:{initial:'hide_all',expected_version:1}})", data["map"])
    gm.get_by_role("button", name="Lighting", exact=True).click()
    gm.locator("[data-map-visibility]:visible").first.click()
    panel = gm.locator(".game-panel--visibility")
    expect(panel.locator("[data-shape=hex]")).to_have_attribute("aria-pressed", "true")
    size = panel.locator("[name=size]")
    assert (size.get_attribute("max"), size.get_attribute("step"), size.input_value()) == ("21", "2", "3")
    size.evaluate("input=>{input.value='1';input.dispatchEvent(new Event('input',{bubbles:true}));}")
    panel.locator("[data-brush=reveal]").click()
    panel.screenshot(path=str(output / "hex-fog-panel.png"))
    panel.locator("[data-visibility-action=close]").click()
    first, last = center(1, 1), center(4, 1)
    drag(gm, (first[0] + .1, first[1]), (last[0] - .1, last[1] + .1))

    def shades(points):
        with Image.open(BytesIO(player.locator(".game-board canvas").first.screenshot())) as image:
            picture, view = image.convert("RGB"), player.evaluate("gravewrightMaps.board.viewport()")
            return [max(picture.getpixel((round(view["x"] + (LEFT + x * CELL) * view["scale"]), round(view["y"] + (TOP + y * CELL) * view["scale"]))))
                    for x, y in points]
    # Around each shared side, away from the grid line itself.
    joined = [(first[0] + n + .5 + offset, first[1] + h) for n in range(3) for offset in (-.06, .06) for h in (-.15, .15)]
    covered = [center(0, 1), center(5, 1), center(2, 0), center(3, 2), (first[0] - .56, first[1])]
    for _ in range(60):
        if min(shades([center(n, 1) for n in range(1, 5)] + joined)) > 40 and max(shades(covered)) < 20:
            break
        player.wait_for_timeout(100)
    else:
        player.screenshot(path=str(output / "hex-failed.png"))
        raise AssertionError((shades(joined), shades(covered)))
    strokes = state()["fog"]["ops"]
    assert len(strokes) == 4 and all(len(op["geom"]["points_cells"]) == 6 for op in strokes), json.dumps(strokes)[:400]
    gm.screenshot(path=str(output / "hex-fog-gm.png"))
    player.screenshot(path=str(output / "hex-fog-player.png"))
    print("Fog brush: four hexagons revealed, their neighbors covered", flush=True)


if __name__ == "__main__":
    main(check, seed_extra=SEED)
