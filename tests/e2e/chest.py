"""A chest on the map: closed it tells nothing; open, players take items, take money and split it. `--by-hand` has no trade rules."""

import json

from migration_closure import main
from playwright.sync_api import expect
from trading import BY_HAND, SEED as WARES

SEED = WARES + """
from gravewright.maps.models import SceneState
SceneState.objects.update_or_create(scene=s,defaults={'lighting':{'mode':'manual','darkness':0,'lights_out':False}})
chest=Stock.objects.create(campaign=c,kind='chest',name='Coffer of the Drowned King',description='SECRET_TEXT',money=10000,currency='gp')
for name,kind,quantity,hidden in (('Silver spear','weapon',1,False),('Healing draught','potion',3,False),('Cracked crown','relic',1,True)):
    StockEntry.objects.create(stock=chest,name=name,type=kind,system_id=c.system,price=77700,quantity=quantity,hidden=hidden,data={})
result['chest']=str(chest.pk)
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
    sheet = lambda: gm.evaluate("""async id=>{const s=await import('/static/gravewright_modules/frontend-api.js');
        return s.gravewright.forTable(document.querySelector('#table-workspace').dataset.tableId).actors.sheet(id)}""", data["hero"])["data"]
    pin, seen = gm.locator(".stock-pin"), player.locator(".stock-pin")
    editor, view = gm.locator(".trade-window"), player.locator(".trade-window")
    before = sheet()

    gm.locator("[data-dock-menu-toggle]").click()
    expect(gm.locator("[data-merchants-open]")).to_be_visible()
    gm.screenshot(path=str(output / "chest-menu.png"))
    gm.locator("[data-chests-open]").click()
    expect(editor.locator(".trade-merchant")).to_have_count(1)
    editor.locator(".trade-merchant").click()
    expect(editor.locator("[data-field=rate], [data-field=price]")).to_have_count(0)
    editor.get_by_role("button", name="Place on map").click()
    expect(pin).to_have_class("stock-pin is-closed")
    player.wait_for_timeout(400)
    expect(seen).to_have_count(0)
    editor.get_by_label("Visible while closed").check()
    expect(seen).to_have_count(1)
    expect(pin).to_have_class("stock-pin")
    player.mouse.move(5, 5)
    seen.dblclick()
    expect(view.get_by_role("heading", name="Coffer of the Drowned King")).to_be_visible()
    expect(view.locator(".trade-entries")).to_have_text("Closed chest")
    player.screenshot(path=str(output / "chest-closed.png"))
    text = "".join(heard)
    for secret in ("SECRET_TEXT", "Silver spear", "Healing draught", "Cracked crown", "77700"):
        assert secret not in text, secret
    print("Closed: the player sees the chest and nothing of what it holds", flush=True)

    editor.get_by_label("Open to players").check()
    row = lambda name: view.locator(".trade-entry", has_text=name)
    expect(view.locator(".trade-entry")).to_have_count(2)
    gm.screenshot(path=str(output / "chest-editor.png"))
    player.screenshot(path=str(output / "chest-open.png"))
    row("Silver spear").get_by_role("button", name="Take").dblclick()
    expect(view.locator(".trade-note")).to_have_text("Took 1 × Silver spear.")
    expect(row("Silver spear")).to_have_count(0)
    row("Healing draught").get_by_label("Quantity").fill("4")
    expect(row("Healing draught").get_by_role("button", name="Take")).to_be_disabled()
    row("Healing draught").get_by_label("Quantity").fill("2")
    row("Healing draught").get_by_role("button", name="Take").click()
    expect(row("Healing draught")).to_contain_text("×1")
    coins = view.locator(".trade-coins")
    expect(coins.locator("[data-field=amount]")).to_have_value("100")
    coins.locator("[data-field=amount]").fill("40")
    coins.get_by_role("button", name="Take").click()
    expect(view.locator(".trade-shop__money")).to_have_text("60 gp")
    expect(coins.locator("[data-field=amount]")).to_have_value("60")
    coins.locator("[data-action=split]").click()
    expect(view.locator(".trade-note")).to_have_text("Split among 1: 60 gp each.")
    expect(coins).to_be_hidden()
    row("Healing draught").get_by_role("button", name="Take").click()
    expect(view.locator(".trade-entries")).to_have_text("Nothing here.")
    expect(seen).to_have_class("stock-pin is-empty")
    expect(pin).to_have_class("stock-pin")
    after = sheet()
    if BY_HAND:
        assert after == before
    else:
        owned = {item["name"]: item["quantity"] for item in after["gear"]}
        assert (owned["Silver spear"], owned["Healing draught"], after["purse"]) == (1, 3, {"gp": 160}), after
    assert "Cracked crown" not in "".join(heard) and "77700" not in "".join(heard)
    print("Open: items and money taken once, the rest split; still nothing about the hidden item", flush=True)

    crown = editor.locator(".trade-entry", has_text="Cracked crown")
    crown.get_by_role("button", name="Show to players").click()
    expect(row("Cracked crown")).to_be_visible()
    expect(seen).to_have_class("stock-pin")
    player.keyboard.press("Escape")
    player.get_by_role("button", name="Chat", exact=True).click()
    expect(player.locator("#chat-log .chat-trade")).to_have_count(5)
    player.wait_for_timeout(300)
    player.screenshot(path=str(output / "chest-chat.png"))

    # Made from nothing, filled with a sale-ready item, then closed again.
    editor.get_by_role("button", name="Treasure").first.click()
    editor.get_by_role("button", name="New chest").click()
    gm.locator(".table-form-modal [name=name]").fill("Sack")
    gm.locator(".table-form-modal [type=submit]").click()
    expect(editor.get_by_label("Name", exact=True)).to_have_value("Sack")
    gm.keyboard.press("Escape")
    pin.click(button="right")
    options = gm.locator(".table-form-modal")
    gm.screenshot(path=str(output / "chest-pin.png"))
    options.get_by_label("Visible while closed").uncheck()
    options.get_by_label("Open to players").uncheck()
    options.locator("[type=submit]").click()
    expect(seen).to_have_count(0)
    assert not errors, errors
    print("GM: shows the hidden item, makes a new chest and closes the first", flush=True)


if __name__ == "__main__":
    main(check, seed_extra=SEED)
