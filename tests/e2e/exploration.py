"""The party explores a map in two real browsers: what the player receives, sees and reads."""

import json
import sys
from io import BytesIO

from migration_closure import main
from PIL import Image
from playwright.sync_api import expect

CELL, ROW, LEFT, TOP = 80, 3**.5 / 2, 40, 20
KIND = next((kind for flag, kind in (("--square", "square"), ("--horizontal", "hex-horizontal")) if flag in sys.argv), "hex-vertical")
# Along a line of cells beside the panel: the hero starts on the first and walks to the third.
LINE = [(6, r) for r in range(1, 7)] if KIND == "square" else [(q, 6 - q // 2) for q in range(6, 12)] if KIND == "hex-horizontal" else [(5 + q, 3) for q in range(6)]


def center(q, r):
    """Center of a cell, in cells."""
    if KIND == "square":
        return q + .5, r + .5
    if KIND == "hex-vertical":
        return q + r / 2 + .5, 3**-.5 + r * ROW
    return 3**-.5 + q * ROW, r + q / 2 + .5


HERO, CHEST, FOE = LINE[0], LINE[2], LINE[4]
SEED = f"""
from gravewright.actors.models import Actor
from gravewright.maps.models import SceneObject
from gravewright.pdf_system.schema import normalize
from gravewright.tokens.models import Token
s.name='World';s.settings={{**s.settings,'gridType':'{KIND}','gridSize':80,'gridOffsetX':40,'gridOffsetY':20,'gridColor':'#ffffff','gridOpacity':.5}}
s.save()
def piece(name, at, **permissions):
    actor=Actor.objects.create(campaign=c,name=name,permissions=permissions,data=normalize({{'token':{{'size':1,'display':{{'name':True}}}}}}))
    return Token.objects.create(scene=s,actor=actor,grid_x=at[0]-.5,grid_y=at[1]-.5)
hero=piece('Hero',{center(*HERO)},**{{str(player.pk):'owner'}});foe=piece('Lurker',{center(*FOE)})
result.update(hero=str(hero.pk),foe=str(foe.pk))
"""


def check(gm, player, data, output):
    for page in (gm, player):
        page.set_default_timeout(6_000)
        page.set_viewport_size({"width": 1440, "height": 1000})
    received = []
    player.on("websocket", lambda socket: socket.on("framereceived", lambda frame: received.append(str(frame))))
    player.reload()
    for page in (gm, player):
        page.wait_for_function("window.gravewrightMaps?.board?.viewport()?.scale > 0")
    player.on("response", lambda response: received.append(response.text())
              if "/api/containers/" in response.url or response.url.endswith("/state") else None)

    def screen(page, cell):
        x, y = center(*cell)
        view, box = page.evaluate("gravewrightMaps.board.viewport()"), page.locator(".game-board canvas").first.bounding_box()
        return (box["x"] + view["x"] + (LEFT + x * CELL) * view["scale"], box["y"] + view["y"] + (TOP + y * CELL) * view["scale"])

    def light(page, cell):
        """The brightest part of a small area beside the middle of a cell, away from grid lines and tokens."""
        x, y = screen(page, cell)
        with Image.open(BytesIO(page.screenshot(clip={"x": x + 3, "y": y + 3, "width": 6, "height": 6}))) as picture:
            return max(high for _, high in picture.convert("RGB").getextrema())

    def fail(message):
        for name, page in (("gm", gm), ("player", player)):
            page.screenshot(path=str(output / f"exploration-{KIND}-{name}-failed.png"))
        raise AssertionError(message)

    def until(ready, message):
        for _ in range(60):
            if ready():
                return
            gm.wait_for_timeout(100)
        fail(message)

    def exploration():
        return player.evaluate("async id=>(await (await fetch(`/api/maps/${id}/state`)).json()).exploration", data["map"])

    def cells(runs):
        return {(q, r) for r, first, last in runs for q in range(first, last + 1)}

    def drag(page, start, end):
        page.mouse.move(*screen(page, start))
        page.mouse.down()
        page.mouse.move(*screen(page, end), steps=8)
        page.mouse.up()

    until(lambda: player.evaluate("window.gravewrightTokenState?.tokens.length") == 2, "both tokens before exploring")
    gm.locator("[data-hex-tool=explore]").click()
    panel = gm.locator(".game-panel--hexes")
    panel.locator("[name=enabled]").check()
    expect(panel.locator("[name=sight]")).to_have_value("1")
    until(lambda: player.evaluate("window.gravewrightTokenState?.tokens.length") == 1, "the foe left the player's board")
    del received[:]

    # Unknown is black, sighted is dim, explored is whole.
    until(lambda: light(player, LINE[3]) == 0 and light(player, LINE[1]) > 10, "unknown and sighted cells")
    assert light(gm, LINE[3]) > 0, "the GM lost the map"
    assert cells(exploration()["explored"]) == {HERO}, exploration()
    player.screenshot(path=str(output / f"exploration-{KIND}-start.png"))
    print("Start: only the cells around the hero", flush=True)

    # The GM prepares names; the player learns only the shown and explored ones.
    run = """(data)=>window.gravewrightRealtime.mapCommand('hexes',{...data,mapId:gravewrightMaps.current.id})"""
    gm.evaluate(run, {"op": "place-save", "q": CHEST[0], "r": CHEST[1], "version": 0, "name": "Old well", "notes": "Trapdoor below",
                      "shown": True, "points": [{"name": "Rope", "shown": True}, {"name": "Hidden shaft"}]})
    gm.wait_for_timeout(400)
    assert "Old well" not in json.dumps(received), "an unknown name reached the player"
    before = light(player, LINE[1])
    drag(player, HERO, CHEST)
    until(lambda: {HERO, LINE[1], CHEST} <= cells(exploration()["explored"]), "walking explores")
    assert LINE[3] in cells(exploration()["sighted"]) and FOE not in cells(exploration()["sighted"])
    until(lambda: light(player, LINE[1]) > before, "an explored cell is brighter than a sighted one")
    until(lambda: light(player, LINE[3]) > 10 and light(player, LINE[5]) == 0, "the next cell is sighted")
    expect(player.locator(".hex-place text")).to_have_text(["Old well", "Rope"])
    player.screenshot(path=str(output / f"exploration-{KIND}-walked.png"))
    traffic = json.dumps(received)
    for secret in ("Lurker", data["foe"], "Hidden shaft", "Trapdoor"):
        assert secret not in traffic, f"{secret} reached the player"
    print("Walk: the way is explored, the next cell sighted, the names read", flush=True)

    # The GM corrects by hand.
    panel.locator("[data-mark=explored]").click()
    x, y = screen(gm, FOE)
    gm.mouse.click(x, y)
    until(lambda: player.evaluate("window.gravewrightTokenState?.tokens.length") == 2, "the foe appears on an explored cell")
    gm.screenshot(path=str(output / f"exploration-{KIND}-gm.png"))
    panel.locator("[data-mark=unknown]").click()
    gm.mouse.click(x, y)
    until(lambda: player.evaluate("window.gravewrightTokenState?.tokens.length") == 1 and light(player, FOE) == 0, "the foe is covered again")
    panel.locator("[data-whole=explored]").click()
    panel.locator("[data-whole=explored]").click()
    until(lambda: light(player, LINE[5]) > 10, "the whole map")
    panel.locator("[data-whole=unknown]").click()
    panel.locator("[data-whole=unknown]").click()
    until(lambda: player.evaluate("window.gravewrightTokenState?.tokens.length") == 0 and light(player, HERO) == 0, "nothing is known")
    panel.locator("[name=enabled]").uncheck()
    until(lambda: player.evaluate("window.gravewrightTokenState?.tokens.length") == 2 and light(player, LINE[5]) > 10, "the map without exploration")
    print("GM: brush, whole map and turning it off", flush=True)


if __name__ == "__main__":
    main(check, seed_extra=SEED)
