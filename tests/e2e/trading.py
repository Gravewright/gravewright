"""A player buys and sells: money, item and sheet change together. `--by-hand` uses a system without trade rules."""

import json
import sys

from merchants import MANIFEST
from migration_closure import main
from playwright.sync_api import expect

RULES = {"currency": "gp", "actorTypes": ["hero"],
         "coins": [{"path": "purse.gp", "value": 100}, {"path": "purse.sp", "value": 10}, {"path": "purse.cp", "value": 1}],
         "price": {"path": "cost", "units": {"gp": 100, "sp": 10, "cp": 1}}, "lot": "bundle",
         "items": [{"path": "gear", "types": ["weapon", "potion", "relic", "gear"]}],
         "entry": {"id": "$id", "source": "$source", "name": "$name", "type": "$type", "data": "$data", "quantity": "$quantity", "equipped": False}}
BY_HAND = "--by-hand" in sys.argv
if BY_HAND:
    sys.argv.remove("--by-hand")
SYSTEM = {**MANIFEST, "system": {**MANIFEST["system"], **({} if BY_HAND else {"trade": RULES})}}
SEED = """
from io import BytesIO as Buffer
from zipfile import ZipFile
from gravewright.modules.models import ModuleSet, Package
from gravewright.modules.packages import host
from gravewright.actors.models import Actor
from gravewright.items.models import Item
from gravewright.trade.models import Stock, StockEntry
archive=Buffer()
with ZipFile(archive,'w') as files:
    files.writestr('manifest.json',%r);files.writestr('main.js','export default {start(){},stop(){},register(){}};')
host().install_local(archive.getvalue(),expected_type='system')
c.system='fixture.wares';c.save()
ModuleSet.objects.update_or_create(campaign=c,defaults={'modules':{'fixture.wares':'1.0.0'}})
hero=Actor.objects.create(campaign=c,name='Aria of the Long Road',type='hero',permissions={str(player.pk):'owner'},data={'purse':{'gp':60},
    'gear':[{'id':'crown','name':'Royal crown','type':'relic','data':{'cost':'1,000 gp'},'quantity':1},
            {'id':'gem','name':'Ruby','type':'gear','data':{'cost':'25 gp'},'quantity':3},
            {'id':'junk','name':'Old map','type':'gear','data':{},'quantity':1}]})
Actor.objects.create(campaign=c,name='Secret villain',type='hero',data={'purse':{'gp':1}})
shop=Stock.objects.create(campaign=c,name='Mira',money=10000,currency='gp',open=True)
for name,kind,price,quantity,data in (('Long sword','weapon',1500,2,{'cost':'15 gp'}),('Arrows','gear',100,None,{'cost':'1 gp','bundle':20}),('Plate armor','gear',150000,1,{'cost':'1500 gp'})):
    StockEntry.objects.create(stock=shop,name=name,type=kind,system_id=c.system,price=price,quantity=quantity,data=data)
StockEntry.objects.create(stock=shop,name='Cursed idol',type='relic',system_id=c.system,price=900,hidden=True,data={})
result.update(hero=str(hero.pk),shop=str(shop.pk))
""" % json.dumps(SYSTEM)


def check(gm, player, data, output):
    errors, heard = [], []
    for page in (gm, player):
        page.set_default_timeout(6_000)
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("console", lambda message: errors.append(message.text) if message.type == "error" else None)

    def relay(route):
        reply = route.fetch()
        heard.append(reply.body().decode(errors="replace"))
        route.fulfill(response=reply)
    player.route("**/api/**", relay)
    player.reload()
    player.wait_for_function("window.gravewrightRealtime && window.gravewrightStocks")
    api = """async([method,payload])=>{const s=await import('/static/gravewright_modules/frontend-api.js');
        const api=s.gravewright.forTable(document.querySelector('#table-workspace').dataset.tableId);return method==='sheet'?api.actors.sheet(payload.id):api.trade.state();}"""
    sheet = lambda: gm.evaluate(api, ["sheet", {"id": data["hero"]}])["data"]
    stock = lambda: gm.evaluate(api, ["state", {}])["stocks"][0]
    for page in (gm, player):
        page.locator("[data-dock-menu-toggle]").click()
        page.locator("[data-merchants-open]").click()
    gm.locator(".trade-merchant").click()
    seen = player.locator(".trade-window")
    # What is for sale and what the character can sell stand side by side.
    buying, selling = seen.locator("[data-side=buy]"), seen.locator("[data-side=sell]")
    row = lambda name: buying.locator(".trade-entry", has_text=name)
    own = lambda name: selling.locator(".trade-entry", has_text=name)
    purse, note = seen.locator(".trade-who__money"), seen.locator(".trade-note")
    if BY_HAND:
        before = sheet()
        expect(purse).to_be_hidden()
        row("Long sword").get_by_role("button", name="Buy").click()
        expect(note).to_have_text("Bought 1 × Long sword for 15 gp.")
        expect(seen.locator(".trade-shop__money")).to_have_text("115 gp")
        form = seen.locator(".trade-sale")
        form.locator("[data-field=name]").fill("long sword")
        expect(form.locator("[data-field=price]")).to_have_value("15")
        expect(form.locator("[data-field=price]")).to_have_attribute("readonly", "")
        form.locator("[data-field=name]").fill("Royal crown")
        form.locator("[data-field=price]").fill("1000")
        expect(form.get_by_role("button", name="Sell")).to_be_disabled()
        form.locator("[data-field=price]").fill("30")
        form.locator("[data-field=count]").fill("2")
        expect(form.locator(".trade-entry__price")).to_have_text("30 gp")
        player.screenshot(path=str(output / "trade-by-hand.png"))
        form.get_by_role("button", name="Sell").click()
        expect(note).to_have_text("Sold 2 × Royal crown for 30 gp.")
        expect(seen.locator(".trade-shop__money")).to_have_text("85 gp")
        expect(gm.locator("[data-side=buy] .trade-entry", has_text="Royal crown").locator("[data-field=quantity]")).to_have_value("2")
        expect(gm.locator("#chat-log .chat-trade").last).to_contain_text("Aria of the Long Road")
        assert sheet() == before
        assert not errors, errors
        print("Without system rules: sold by name, sheet untouched", flush=True)
        return

    expect(purse).to_have_text("60 gp")
    expect(seen.get_by_label("Character").locator("option")).to_have_text(["Aria of the Long Road"])
    expect(buying.locator(".trade-entry")).to_have_count(3)
    left, right = buying.bounding_box(), selling.bounding_box()
    assert left["x"] + left["width"] <= right["x"] and abs(left["y"] - right["y"]) < 1, (left, right)
    expect(row("Plate armor").get_by_role("button", name="Buy")).to_be_disabled()
    row("Long sword").get_by_label("Quantity").fill("2")
    expect(row("Long sword").locator(".trade-entry__price")).to_have_text("30 gp")
    player.screenshot(path=str(output / "trade-buy.png"))
    row("Long sword").get_by_role("button", name="Buy").click()
    expect(note).to_have_text("Bought 2 × Long sword for 30 gp.")
    expect(purse).to_have_text("30 gp")
    expect(row("Long sword")).to_contain_text("Sold out")
    expect(gm.locator("[data-side=buy] .trade-entry", has_text="Long sword").locator("[data-field=quantity]")).to_have_value("0")
    expect(gm.locator(".trade-window [data-field=money]")).to_have_value("130")
    # A double click is one purchase.
    row("Arrows").get_by_role("button", name="Buy").dblclick()
    expect(purse).to_have_text("29 gp")
    player.wait_for_timeout(400)
    owned = {item["name"]: item["quantity"] for item in sheet()["gear"]}
    assert (owned["Long sword"], owned["Arrows"], sheet()["purse"]) == (2, 20, {"gp": 29}), sheet()
    print("Player: bought, paid and received", flush=True)

    expect(selling.locator(".trade-entry")).to_have_count(5)
    expect(own("Royal crown").get_by_role("button", name="Sell")).to_be_disabled()
    expect(own("Royal crown").locator(".trade-entry__price")).to_have_class("trade-entry__price is-short")
    expect(own("Old map")).to_contain_text("No price")
    own("Ruby").get_by_label("Quantity").fill("3")
    expect(own("Ruby").locator(".trade-entry__price")).to_have_text("37.5 gp")
    player.screenshot(path=str(output / "trade-sell.png"))
    own("Ruby").get_by_role("button", name="Sell").click()
    expect(note).to_have_text("Sold 3 × Ruby for 37.5 gp.")
    expect(own("Ruby")).to_have_count(0)
    expect(purse).to_have_text("66.5 gp")
    assert sheet()["purse"] == {"gp": 66, "sp": 5}, sheet()["purse"]
    expect(gm.locator("[data-side=buy] .trade-entry", has_text="Ruby").locator("[data-field=quantity]")).to_have_value("3")
    assert stock()["money"] == 13_100 - 3_750
    for page in (gm, player):
        expect(page.locator("#chat-log .chat-trade")).to_have_count(3)
    expect(player.locator("#chat-log .chat-trade").last).to_contain_text("Sale")
    player.get_by_role("button", name="Chat", exact=True).click()
    player.wait_for_timeout(300)
    player.screenshot(path=str(output / "trade-chat.png"))
    player.get_by_role("button", name="Chat", exact=True).click()
    print("Player: sold, was paid and the item is on display", flush=True)

    # The GM changes the price while the player looks at it: the row follows, and an old price is refused.
    field = gm.locator("[data-side=buy] .trade-entry", has_text="Ruby").locator("[data-field=price]")
    field.fill("30")
    field.press("Enter")
    expect(row("Ruby").locator(".trade-entry__price")).to_have_text("30 gp")
    refused = player.evaluate("""async([shop,actor])=>{const s=await import('/static/gravewright_modules/frontend-api.js');
        const api=s.gravewright.forTable(document.querySelector('#table-workspace').dataset.tableId),stock=await api.trade.get(shop),entry=stock.entries.find(e=>e.name==='Ruby');
        try{await api.trade.buy({id:shop,entryId:entry.id,actorId:actor,quantity:1,price:1})}catch(error){return error.code}}""", [data["shop"], data["hero"]])
    assert refused == "conflict", refused
    # Money changed on the sheet reaches the shop.
    gm.evaluate("""async id=>{const s=await import('/static/gravewright_modules/frontend-api.js');const api=s.gravewright.forTable(document.querySelector('#table-workspace').dataset.tableId);
        const sheet=await api.actors.sheet(id);sheet.data.purse={gp:2000};await api.actors.saveSheet({actorId:id,name:sheet.name,version:sheet.version,sheetVersion:sheet.sheetVersion,data:sheet.data})}""", data["hero"])
    expect(purse).to_have_text("2,000 gp")
    expect(row("Plate armor").get_by_role("button", name="Buy")).to_be_enabled()
    player.set_viewport_size({"width": 420, "height": 800})
    player.wait_for_timeout(200)
    player.screenshot(path=str(output / "trade-narrow.png"))
    assert seen.evaluate("e=>e.querySelector('.trade-window__view').scrollWidth<=e.clientWidth")
    player.set_viewport_size({"width": 1440, "height": 1000})
    text = "".join(heard)
    for secret in ("Cursed idol", "Secret villain"):
        assert secret not in text, secret
    errors[:] = [error for error in errors if "409" not in error]
    assert not errors, errors
    print("Prices and money follow the table; nothing hidden was sent", flush=True)


if __name__ == "__main__":
    main(check, seed_extra=SEED)
