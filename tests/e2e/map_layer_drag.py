"""Maps put inside other maps by dragging: in the scene list and onto the board."""

import json

from migration_closure import main
from playwright.sync_api import expect

CELL = 80
SEED = """
from gravewright.maps.models import Folder
s.name='World';s.settings={**s.settings,'gridType':'square','gridSize':80,'gridOffsetX':0,'gridOffsetY':0,'gridColor':'#ffffff','gridOpacity':.5}
s.save()
from gravewright.maps import services as scene_services
for name in ('Forest','Dungeon','Isle'):
    row=Scene.objects.create(campaign=c,name=name,width=700,height=700,visibility='gm',settings={**scene_services.DEFAULTS})
    result[name]=str(row.pk)
result['folder']=str(Folder.objects.create(campaign=c,label='Drafts',color='#996633').pk)
"""


def check(gm, player, data, output):
    for page in (gm, player):
        page.set_default_timeout(5_000)
    frames = []
    player.on("websocket", lambda socket: socket.on("framereceived", lambda frame: frames.append(str(frame))))
    player.reload()
    gm.wait_for_function("window.gravewrightMaps?.board?.viewport()?.scale > 0")
    world, forest, dungeon, isle = data["map"], data["Forest"], data["Dungeon"], data["Isle"]
    gm.evaluate("gravewrightMaps.toggle()")
    row = lambda scene: gm.locator(f"#maps-panel [data-scene-id='{scene}']")
    expect(row(isle)).to_be_visible()

    def parent(scene):
        return gm.evaluate("id=>gravewrightMaps.scenes.find(m=>m.id===id).parentId??null", scene)

    def until_parent(scene, wanted):
        gm.wait_for_function("([id,wanted])=>(gravewrightMaps.scenes.find(m=>m.id===id).parentId??null)===wanted", arg=[scene, wanted])

    def drag(scene, x, y, cue=None, name=None):
        box = row(scene).bounding_box()
        gm.mouse.move(box["x"] + 40, box["y"] + box["height"] / 2)
        gm.mouse.down()
        gm.mouse.move(box["x"] + 52, box["y"] + box["height"] / 2 + 4, steps=3)
        gm.mouse.move(x, y, steps=6)
        gm.mouse.move(x + 1, y, steps=2)
        found = gm.evaluate("[document.querySelector('[data-scene-drop]')?.dataset.sceneDrop??null,document.querySelector('.hex-labels__landing')?.getAttribute('d')||null]")
        if name:
            gm.screenshot(path=str(output / f"layer-drag-{name}.png"))
        gm.mouse.up()
        assert (found[0], bool(found[1])) == {"map": ("map", False), "folder": ("folder", False), "board": (None, True), None: (None, False)}[cue], found
        expect(gm.locator("[data-scene-drop]")).to_have_count(0)

    def onto(scene, other, **kwargs):
        box = row(other).bounding_box()
        drag(scene, box["x"] + box["width"] / 2, box["y"] + box["height"] / 2, **kwargs)

    onto(forest, world, cue="map", name="list")
    until_parent(forest, world)
    expect(row(forest)).to_be_visible()
    onto(dungeon, forest, cue="map")
    until_parent(dungeon, forest)
    expect(row(dungeon)).to_be_visible()
    gm.screenshot(path=str(output / "layer-drag-tree.png"))
    onto(world, dungeon)
    onto(dungeon, forest)
    gm.wait_for_timeout(300)
    assert [parent(scene) for scene in (world, forest, dungeon)] == [None, world, forest]
    print("Scene list: maps go inside others, never inside themselves", flush=True)

    folder = gm.locator("#maps-panel .gw-folder", has_text="Drafts").bounding_box()
    drag(dungeon, folder["x"] + 80, folder["y"] + 12, cue="folder", name="folder")
    until_parent(dungeon, None)
    assert gm.evaluate("id=>gravewrightMaps.scenes.find(m=>m.id===id).groupId", dungeon) == data["folder"]
    if not row(dungeon).is_visible():
        gm.locator("#maps-panel .gw-folder__toggle", has_text="Drafts").click()
    onto(dungeon, world, cue="map")
    until_parent(dungeon, world)
    print("Scene list: a folder takes the map out of the larger one", flush=True)

    def hexes():
        return gm.evaluate("async id=>(await fetch(`/api/maps/${id}/hexes`)).json()", world)

    def until(ready, message):
        for _ in range(50):
            value = hexes()
            if ready(value):
                return value
            gm.wait_for_timeout(100)
        gm.screenshot(path=str(output / "layer-drag-failed.png"))
        raise AssertionError((message, json.dumps(value)[:1500]))

    def cell(column, line):
        view, box = gm.evaluate("gravewrightMaps.board.viewport()"), gm.locator(".game-board canvas").first.bounding_box()
        return (box["x"] + view["x"] + (column + .5) * CELL * view["scale"], box["y"] + view["y"] + (line + .5) * CELL * view["scale"])

    gm.evaluate("""async id=>gravewrightRealtime.mapCommand('hexes',{mapId:id,op:'region-create',name:'Woods',color:'#883333',cells:[[3,5,7],[4,5,7]]})""", world)
    expect(gm.locator("[data-region-label]")).to_have_count(1)
    drag(forest, *cell(6, 3), cue="board", name="region")
    until(lambda v: v["regions"][0]["layerId"] == forest, "region")
    drag(isle, *cell(6, 6), cue="board", name="cell")
    value = until(lambda v: v["places"] and v["places"][0]["points"][0]["sceneId"], "point")
    place = value["places"][0]
    assert (place["q"], place["r"], place["points"][0]["name"], place["points"][0]["sceneId"]) == (6, 6, "Isle", isle), place
    until_parent(isle, world)
    # The region already opens a map, so the cell receives the next one.
    drag(dungeon, *cell(6, 3), cue="board")
    value = until(lambda v: len(v["places"]) == 2, "point inside a region")
    assert value["regions"][0]["layerId"] == forest
    drag(world, *cell(3, 6))
    gm.wait_for_timeout(300)
    assert len(hexes()["places"]) == 2
    gm.screenshot(path=str(output / "layer-drag-board.png"))
    print("Board: a region or a cell receives the map", flush=True)

    player.wait_for_timeout(300)
    received = "\n".join(frames) + player.content()
    assert "maps.layers" in received, "the player's frames were not recorded"
    for secret in ("Dungeon", "Isle", "Woods", "parentId", forest):
        assert secret not in received, secret
    print("Player: nothing reaches the browser", flush=True)


if __name__ == "__main__":
    main(check, seed_extra=SEED)
