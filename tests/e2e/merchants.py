"""A GM stocks a merchant and opens the shop; the player sees only what is on display."""

import json

from migration_closure import main
from playwright.sync_api import expect

MANIFEST = {"id": "fixture.wares", "version": "1.0.0", "name": "Fixture wares", "description": "Disposable system", "author": "Gravewright tests",
            "license": "MIT", "entry": "main.js", "sdk": {"requires": ">=1.0.0 <2.0.0", "tested": "1.4.0"},
            "system": {"actorTypes": [{"id": "hero", "label": "Hero"}],
                       "itemTypes": [{"id": kind, "label": kind.capitalize()} for kind in ("weapon", "potion", "relic", "gear")]}}
SEED = f"""
from io import BytesIO as Buffer
from zipfile import ZipFile
from gravewright.modules.models import ModuleSet
from gravewright.modules.packages import host
archive=Buffer()
with ZipFile(archive,'w') as files:
    files.writestr('manifest.json',{json.dumps(MANIFEST)!r});files.writestr('main.js','export default {{start(){{}},stop(){{}},register(){{}}}};')
host().install_local(archive.getvalue(),expected_type='system')
c.system='fixture.wares';c.save()
ModuleSet.objects.update_or_create(campaign=c,defaults={{'modules':{{'fixture.wares':'1.0.0'}}}})
""" + """
from gravewright.items.models import Item
from gravewright.compendiums.models import Pack, Entry
from gravewright.maps.models import MapAsset
for name, kind in (('Long sword','weapon'),('Healing potion','potion'),('Cursed idol','relic')):
    row=Item.objects.create(campaign=c,name=name,type=kind,system_id=c.system,data={'note':'SECRET_NOTE'},
        permissions={str(player.pk):'read'} if name=='Long sword' else {})
    result[name]=str(row.pk)
pack=Pack.objects.create(campaign=c,name='Road gear')
result['pack']=str(pack.pk)
for name in ('Silk rope','Lantern'):
    entry=Entry.objects.create(pack=pack,name=name,kind='item',data={'name':name,'type':'gear','data':{}})
    result[name]=str(entry.pk)
from PIL import ImageDraw
picture=Image.new('RGB',(320,320),(58,44,36));draw=ImageDraw.Draw(picture)
draw.ellipse((90,50,230,200),fill=(214,170,130));draw.rectangle((50,200,270,320),fill=(120,60,50));draw.polygon((80,90,240,90,160,10),fill=(80,110,70))
buf=BytesIO();picture.save(buf,'PNG')
asset=MapAsset(campaign=c,name='SECRET_FILE_NAME.png',width=320,height=320);asset.file.save('image.png',ContentFile(buf.getvalue()));result['image']=str(asset.pk)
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
    player.wait_for_function("window.gravewrightRealtime && window.gravewrightStocks")
    state = lambda page=gm: page.evaluate("async()=>(await fetch(`/api/containers/${document.querySelector('#table-workspace').dataset.tableId}/modules-native/trade`)).json()")

    def until(ready):
        for _ in range(60):
            shops = state()["stocks"]
            if shops and ready(shops[0]):
                return
            gm.wait_for_timeout(100)
        raise AssertionError(json.dumps(shops))
    menu = lambda page: page.locator("[data-dock-menu-toggle]").click()
    opener = "[data-merchants-open]"

    menu(gm)
    gm.locator(opener).click()
    shop = gm.locator(".trade-window")
    expect(shop).to_be_visible()
    expect(shop.locator("[data-frame-action]")).to_have_count(4)
    shop.get_by_role("button", name="New merchant").click()
    gm.locator(".table-form-modal [name=name]").fill("Mira the Fence")
    gm.locator(".table-form-modal [type=submit]").click()
    expect(shop.get_by_label("Name", exact=True)).to_have_value("Mira the Fence")

    shop.get_by_role("button", name="Change image").click()
    gm.locator(".trade-images__image").click()
    expect(gm.locator(".trade-images")).to_have_count(0)
    expect(shop.locator(".trade-shop__portrait img")).to_be_visible()
    # Fields filled one after another without waiting: every change is kept.
    shop.locator("[data-field=money]").fill("100")
    shop.locator("[data-field=currency]").fill("gp")
    shop.locator("[data-field=rate]").fill("40")
    shop.get_by_label("Description").fill("Buys odd things.\nAsks no questions.")
    shop.locator("[data-field=rate]").press("Enter")
    until(lambda s: (s["money"], s["currency"], s["rate"]) == (10000, "gp", 40) and "Asks" in s["description"])
    print("GM: merchant with image, money, currency and rate", flush=True)

    # A merchant with nothing to sell opens ready to be stocked.
    shop.get_by_label("Search items and compendiums").fill("rope")
    shop.get_by_role("button", name="Add Silk rope").click()
    expect(shop.locator(".trade-entry", has_text="Silk rope")).to_be_visible()
    shop.get_by_label("Search items and compendiums").fill("idol")
    shop.get_by_role("button", name="Add Cursed idol").click()
    expect(shop.locator(".trade-entry")).to_have_count(2)
    gm.screenshot(path=str(output / "merchant-picker.png"))
    shop.get_by_role("button", name="Add items").click()
    # The item directory stays usable beside the shop, and its items can be dropped on it.
    gm.locator("[data-native-directory-toggle=items]").dispatch_event("click")
    for name in ("Long sword", "Healing potion"):
        gm.locator(f"#items-panel [data-item-id='{data[name]}']").drag_to(shop.locator("[data-side=buy] .trade-entries"))
        expect(shop.locator(".trade-entry", has_text=name)).to_be_visible()
    gm.locator("#items-panel [data-close]").click()
    row = lambda name: shop.locator(".trade-entry", has_text=name)
    for name, price, quantity in (("Long sword", "15", "1"), ("Healing potion", "50", "3"), ("Silk rope", "0.5", ""), ("Cursed idol", "900", "1")):
        row(name).locator("[data-field=price]").fill(price)
        row(name).locator("[data-field=quantity]").fill(quantity)
        row(name).locator("[data-field=quantity]").press("Enter")
    row("Cursed idol").get_by_role("button", name="Hide from players").click()
    expect(row("Cursed idol").get_by_role("button", name="Show to players")).to_be_visible()
    wanted = {"Long sword": (1500, 1, False), "Healing potion": (5000, 3, False), "Silk rope": (50, None, False), "Cursed idol": (90000, 1, True)}
    until(lambda s: {e["name"]: (e["price"], e["quantity"], e["hidden"]) for e in s["entries"]} == wanted)
    gm.screenshot(path=str(output / "merchant-gm.png"))
    print("GM: items from the search and by dragging, with price and quantity", flush=True)

    assert state(player) == {"stocks": [], "types": [], "sheets": None, "isGM": False}
    menu(player)
    expect(player.locator(opener)).to_be_hidden()
    heard_closed = "".join(heard)
    assert "Mira" not in heard_closed and "Cursed idol" not in heard_closed
    shop.get_by_label("Open to players").check()
    expect(player.locator(opener)).to_be_visible()
    player.locator(opener).click()
    seen = player.locator(".trade-window")
    expect(seen.get_by_role("heading", name="Mira the Fence")).to_be_visible()
    expect(seen.locator(".trade-shop__money")).to_have_text("100 gp")
    expect(seen.locator(".trade-entry")).to_have_count(3)
    expect(seen.locator(".trade-entry", has_text="Silk rope").locator(".trade-entry__price")).to_have_text("0.5 gp")
    assert seen.locator("[data-side=buy]").locator("[data-field=price]:visible, [data-field=quantity]").count() == 0
    player.wait_for_function("document.querySelector('.trade-shop__portrait img')?.naturalWidth>0")
    player.screenshot(path=str(output / "merchant-player.png"))
    row("Healing potion").locator("[data-field=quantity]").fill("0")
    row("Healing potion").locator("[data-field=quantity]").press("Enter")
    expect(seen.locator(".trade-entry", has_text="Healing potion")).to_contain_text("Sold out")
    seen.get_by_role("button", name="Long sword").click()
    expect(player.locator(f".item-sheet[data-item-id='{data['Long sword']}']")).to_be_visible()
    player.keyboard.press("Escape")
    text = "".join(heard)
    assert "Mira" in text
    for secret in ("Cursed idol", "SECRET_FILE_NAME", data["Cursed idol"]):
        assert secret not in text, secret
    print("Player: only what is on display, updated live", flush=True)

    # A change made elsewhere does not take away what the GM is typing.
    shop.get_by_label("Name", exact=True).fill("Mira the")
    gm.evaluate("""async id=>{const s=await import('/static/gravewright_modules/frontend-api.js');const api=s.gravewright.forTable(document.querySelector('#table-workspace').dataset.tableId);
        const item=await api.items.get(id);await api.items.update({id,version:item.version,name:'Longest sword'})}""", data["Long sword"])
    expect(row("Longest sword")).to_be_visible()
    expect(seen.locator(".trade-entry", has_text="Longest sword")).to_be_visible()
    expect(shop.get_by_label("Name", exact=True)).to_have_value("Mira the")
    shop.get_by_label("Name", exact=True).press("Control+a")
    shop.get_by_label("Name", exact=True).type("Mira")
    shop.get_by_label("Name", exact=True).press("Enter")
    expect(seen.get_by_role("heading", name="Mira", exact=True)).to_be_visible()

    gm.set_viewport_size({"width": 420, "height": 800})
    gm.wait_for_timeout(200)
    gm.screenshot(path=str(output / "merchant-narrow.png"))
    assert shop.evaluate("e=>e.querySelector('.trade-window__view').scrollWidth<=e.clientWidth")
    gm.set_viewport_size({"width": 1440, "height": 1000})
    shop.get_by_label("Open to players").uncheck()
    expect(seen).to_have_count(0)
    expect(player.locator(opener)).to_be_hidden()
    shop.get_by_role("button", name="Merchants").click()
    expect(shop.locator(".trade-merchant")).to_have_count(1)
    gm.screenshot(path=str(output / "merchant-list.png"))
    shop.locator(".trade-merchant").click()
    shop.get_by_role("button", name="Delete merchant").click()
    gm.locator(".table-form-modal [type=submit]").click()
    expect(gm.locator(".table-form-modal")).to_have_count(0)
    expect(shop.locator(".trade-empty")).to_have_text("No merchants.")
    gm.keyboard.press("Escape")
    expect(shop).to_have_count(0)
    assert not errors, errors
    print("Closing, deleting and narrow window", flush=True)


if __name__ == "__main__":
    main(check, seed_extra=SEED)
