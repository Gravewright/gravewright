"""A merchant stands on the map: placed and moved by the GM, reached by the player only where they see it."""

from merchants import SEED as WARES
from migration_closure import main
from removals import confirm_removal
from playwright.sync_api import expect

SEED = WARES + """
from gravewright.maps.models import SceneState
from gravewright.trade.models import Stock, StockEntry
SceneState.objects.update_or_create(scene=s,defaults={'lighting':{'mode':'manual','darkness':0,'lights_out':False},
    'fog':{'enabled':True,'baseline':'hide_all','version':2,'ops':[{'mode':'reveal','shape':'square','geom':{'center_x_cells':5,'center_y_cells':5,'size_cells':10}}]}})
shop=Stock.objects.create(campaign=c,name='Mira the Fence',money=10000,currency='gp',image=asset)
StockEntry.objects.create(stock=shop,name='Silk rope',type='gear',system_id=c.system,price=50)
result['shop']=str(shop.pk)
"""


def check(gm, player, data, output):
    errors, heard = [], []
    for page in (gm, player):
        page.set_default_timeout(6_000)
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("console", lambda message: errors.append(message.text) if message.type == "error" else None)
    player.on("websocket", lambda socket: socket.on("framereceived", lambda frame: heard.append(str(frame))))

    def relay(route):
        reply = route.fetch()
        heard.append(reply.body().decode(errors="replace"))
        route.fulfill(response=reply)
    player.route("**/api/**", relay)
    player.reload()
    for page in (gm, player):
        page.wait_for_function("window.gravewrightMaps?.board?.viewport()?.scale > 0 && window.gravewrightStocks")
        page.keyboard.press("Escape")
    middle = gm.evaluate("""()=>{const b=document.querySelector('.game-board__surface').getBoundingClientRect(),v=gravewrightMaps.board.viewport(),m=gravewrightMaps.current;
        return {x:b.x,y:b.y,v,cell:m.gridSize*m.imageScale}}""")
    at = lambda x, y: (middle["x"] + middle["v"]["x"] + x * middle["v"]["scale"], middle["y"] + middle["v"]["y"] + y * middle["v"]["scale"])
    pin, seen = gm.locator(".stock-pin"), player.locator(".stock-pin")
    shop, store = gm.locator(".trade-window"), player.locator(".trade-window")

    # Dragged from the window to a covered place.
    gm.locator("[data-dock-menu-toggle]").click()
    gm.locator("[data-merchants-open]").click()
    card = shop.locator(".trade-merchant")
    expect(card).to_have_attribute("draggable", "true")
    x, y = at(1000, 300)
    gm.evaluate("""([x,y])=>{const t=new DataTransfer(),s=document.querySelector('.game-board__surface');
        document.querySelector('.trade-merchant').dispatchEvent(new DragEvent('dragstart',{bubbles:true,dataTransfer:t}));
        for(const type of ['dragover','drop'])s.dispatchEvent(new DragEvent(type,{bubbles:true,cancelable:true,clientX:x,clientY:y,dataTransfer:t}))}""", [x, y])
    expect(pin).to_have_count(1)
    expect(pin).to_have_class("stock-pin is-closed is-covered")
    gm.keyboard.press("Escape")
    expect(shop).to_have_count(0)
    # Opened from the map; under the fog the player still knows nothing.
    pin.click(button="right")
    options = gm.locator(".table-form-modal")
    options.get_by_label("Size (cells)").fill("1.5")
    options.get_by_label("Open to players").check()
    options.locator("[type=submit]").click()
    expect(options).to_have_count(0)
    expect(pin).to_have_class("stock-pin is-covered")
    gm.wait_for_function("document.querySelector('.stock-pin img')?.naturalWidth>0")
    gm.screenshot(path=str(output / "merchant-map-covered.png"))
    player.wait_for_timeout(500)
    expect(seen).to_have_count(0)
    player.locator("[data-dock-menu-toggle]").click()
    expect(player.locator("[data-merchants-open]")).to_be_hidden()
    text = "".join(heard)
    for secret in ("Mira", "Silk rope", data["shop"], data["image"]):
        assert secret not in text, secret
    print("GM: placed, sized and opened; covered, nothing reached the player", flush=True)

    box, target = pin.bounding_box(), at(400, 500)
    gm.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    gm.mouse.down()
    gm.mouse.move(*target, steps=6)
    gm.mouse.up()
    expect(seen).to_have_count(1)
    expect(pin).to_have_class("stock-pin")
    moved = pin.bounding_box()
    assert abs(moved["x"] + moved["width"] / 2 - target[0]) < 3 and abs(moved["width"] - 1.5 * middle["cell"] * middle["v"]["scale"]) < 2, moved
    expect(player.locator("[data-merchants-open]")).to_be_visible()
    player.keyboard.press("Escape")
    seen.click()
    player.wait_for_timeout(500)
    expect(store).to_have_count(0)
    seen.dblclick()
    expect(store.get_by_role("heading", name="Mira the Fence")).to_be_visible()
    player.wait_for_function("document.querySelector('.stock-pin img')?.naturalWidth>0")
    player.screenshot(path=str(output / "merchant-map-player.png"))
    store.get_by_role("button", name="Buy").last.click()
    expect(store.locator(".trade-note")).to_contain_text("Bought 1 × Silk rope")
    # The figure follows the map.
    before = seen.bounding_box()
    player.mouse.move(1250, 700)
    player.mouse.wheel(0, -400)
    player.wait_for_timeout(500)
    assert seen.bounding_box()["width"] > before["width"] * 1.05, (before, seen.bounding_box())
    print("Player: sees it out of the fog, opens it with two clicks and buys", flush=True)

    # The GM's own double click opens the same window, and the keyboard does too.
    pin.dblclick()
    expect(shop.get_by_label("Name", exact=True)).to_have_value("Mira the Fence")
    gm.keyboard.press("Escape")
    pin.focus()
    gm.keyboard.press("Enter")
    expect(shop).to_be_visible()
    shop.get_by_role("button", name="Place on map").click()
    expect(pin).to_have_count(2)
    gm.keyboard.press("Escape")
    pin.last.focus()
    gm.keyboard.press("Delete")
    confirm_removal(gm)
    expect(pin).to_have_count(1)
    # Covering it again takes the open shop away.
    gm.evaluate("""async()=>{const m=gravewrightMaps.current,s=await(await fetch(`/api/maps/${m.id}/state`)).json(),pin=s.stockPins[0];
        await gravewrightRealtime.mapCommand('objects',{mapId:m.id,area:'stockPins',action:'update',data:{id:pin.id,version:pin.version,x:3000}})}""")
    expect(seen).to_have_count(0)
    expect(store).to_have_count(0)
    expect(player.locator("[data-merchants-open]")).to_be_hidden()
    assert not errors, errors
    print("GM: opens, places another, removes it; covered again, the shop closes", flush=True)


if __name__ == "__main__":
    main(check, seed_extra=SEED)
