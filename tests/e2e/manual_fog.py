"""The GM's manual fog in two real browsers: map pixels, tokens and the turn order."""

import json
from io import BytesIO

from migration_closure import main
from PIL import Image
from playwright.sync_api import expect

# Cells of 70 pixels: the foe stands under the brush at (735, 455), the hero far from it.
SEED = """
from gravewright.actors.models import Actor
from gravewright.combat.models import Encounter
from gravewright.maps.models import SceneState
from gravewright.pdf_system.schema import normalize
from gravewright.tokens.models import Token
def piece(name, x, y, **permissions):
    actor=Actor.objects.create(campaign=c,name=name,permissions=permissions,data=normalize({'token':{'size':1,'display':{'name':True}}}))
    return Token.objects.create(scene=s,actor=actor,grid_x=x,grid_y=y)
hero=piece('Hero',5,4,**{str(player.pk):'owner'});foe=piece('Lurker',10,6);last=piece('Sentry',5,8)
Encounter.objects.create(scene=s,active=True,round=1,combatants=[
 {'tokenId':str(token.pk),'initiative':20-index,'hidden':False} for index,token in enumerate((hero,foe,last))])
square=lambda x,y,size:{'mode':'reveal','shape':'square','geom':{'center_x_cells':x,'center_y_cells':y,'size_cells':size}}
SceneState.objects.update_or_create(scene=s,defaults={'lighting':{'mode':'manual','darkness':0,'lights_out':False},
 'fog':{'enabled':True,'baseline':'hide_all','version':2,'ops':[square(5.5,4.5,3),square(5.5,8.5,3)]}})
result.update(hero=str(hero.pk),foe=str(foe.pk))
"""
FOE = (735, 455)


def check(gm, player, data, output):
    received, tiles = [], []
    player.on("request", lambda request: tiles.append(request.url) if "/tiles/" in request.url else None)
    player.on("response", lambda response: received.append(response.text())
              if "/api/containers/" in response.url or response.url.endswith("/state") else None)
    player.on("websocket", lambda socket: socket.on("framereceived", lambda frame: received.append(str(frame))))
    player.reload()
    player.wait_for_function("window.gravewrightTokenState?.tokens.length===2")
    for page in (gm, player):
        page.locator('[data-panel="combat"]').click()
    opacity = lambda name: float(gm.locator("#combat-panel .gw-combat-combatant", has_text=name).evaluate(
        "row=>getComputedStyle(row).opacity"))

    def order(page, *expected):
        expect(page.locator("#combat-panel .gw-combat-combatant__name")).to_have_text(list(expected))

    def pixel(page, point):
        with Image.open(BytesIO(page.locator(".game-board canvas").first.screenshot())) as picture:
            return max(picture.convert("RGB").getpixel(point))

    def until(page, point, shown):
        for _ in range(50):
            if (pixel(page, point) > 20) == shown:
                return
            page.wait_for_timeout(100)
        raise AssertionError(f"{point} should be {'shown' if shown else 'covered'}")

    order(gm, "Hero", "Lurker", "Sentry")
    order(player, "Hero", "Sentry")
    assert opacity("Lurker") < .5 < opacity("Hero"), "the GM's mark is missing"
    until(player, FOE, False)
    until(gm, FOE, True)
    everything = json.dumps(received)
    assert data["hero"] in everything, "the traffic was not recorded"
    assert data["foe"] not in everything and "Lurker" not in everything, "the covered token reached the player"
    gm.screenshot(path=str(output / "fog-gm.png"))
    player.screenshot(path=str(output / "fog-player.png"))
    print("Covered: absent from the player's traffic, dimmed for the GM", flush=True)

    # The player's own copy of a covered tile has no picture, whatever the browser paints over it.
    extrema = player.evaluate("""async map => {
        const blob = await (await fetch(`/api/maps/${map}/tiles/0/7/7.webp`)).blob();
        const image = await createImageBitmap(blob), canvas = new OffscreenCanvas(image.width, image.height);
        const context = canvas.getContext('2d'); context.drawImage(image, 0, 0);
        return Math.max(...context.getImageData(0, 0, 8, 8).data.filter((_, index) => index % 4 < 3));
    }""", data["map"])
    assert extrema == 0, extrema

    gm.locator("[data-map-visibility]:visible").click()
    panel = gm.locator(".game-panel--visibility")
    panel.locator('[data-shape="circle"]').click()
    tiles.clear()
    gm.mouse.move(*FOE)
    gm.mouse.down()
    gm.mouse.up()
    order(player, "Hero", "Lurker", "Sentry")
    player.wait_for_function("id=>window.gravewrightTokenState.tokens.some(token=>token.id===id)", arg=data["foe"])
    until(player, FOE, True)
    gm.wait_for_function("""()=>[...document.querySelectorAll('#combat-panel .gw-combat-combatant')]
        .every(row=>!row.classList.contains('is-under-fog'))""")
    renewed = {url.split("/tiles/")[1].split("?")[0] for url in tiles}
    assert 0 < len(renewed) <= 4, f"one stroke renewed {sorted(renewed)}"
    player.screenshot(path=str(output / "fog-player-revealed.png"))
    print("Revealed: listed in its place, map renewed in", len(renewed), "tile(s)", flush=True)

    panel.locator('[data-brush="hide"]').click()
    gm.mouse.move(*FOE)
    gm.mouse.down()
    gm.mouse.up()
    order(player, "Hero", "Sentry")
    player.wait_for_function("id=>!window.gravewrightTokenState.tokens.some(token=>token.id===id)", arg=data["foe"])
    until(player, FOE, False)  # The GM still points there, unseen.
    gm.wait_for_function("document.querySelectorAll('#combat-panel .is-under-fog').length===1")
    print("Covered again: gone for the player, dimmed for the GM", flush=True)


if __name__ == "__main__":
    main(check, seed_extra=SEED)
