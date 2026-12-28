"""Total darkness in two real browsers: what a player receives, sees and remembers."""

import json
from io import BytesIO

from migration_closure import main
from PIL import Image

# Cells of 70 pixels. The hero is in the left room; a door in the wall at x=700 leads to
# the right one, which holds a red chest (890, 455) and a lamp. A crate stands at (525, 595).
SEED = """
from io import BytesIO
from django.core.files.base import ContentFile
from PIL import Image
from gravewright.actors.models import Actor
from gravewright.maps import objects
from gravewright.maps.models import MapAsset, SceneObject, SceneState
from gravewright.pdf_system.schema import normalize
from gravewright.tokens.models import Token
actor=Actor.objects.create(campaign=c,name='Hero',permissions={str(player.pk):'owner'},data=normalize({}))
hero=Token.objects.create(scene=s,actor=actor,grid_x=6,grid_y=6,vision_range=8)
def picture(name,color,x,y):
    out=BytesIO();Image.new('RGB',(60,60),color).save(out,'PNG')
    asset=MapAsset(campaign=c,name=name,width=60,height=60);asset.file.save('a.png',ContentFile(out.getvalue()));asset.save()
    return SceneObject.objects.create(scene=s,kind='images',data=dict(asset_id=str(asset.pk),src=f'/game/map-assets/{asset.pk}',
        x=x,y=y,rotation=0,scale=1,z_index=0,natural_width=60,natural_height=60,layer='map-image-layer'))
def wall(y1,y2,**fields):
    return SceneObject.objects.create(scene=s,kind='walls',data=objects.wall({'x1':700,'x2':700,'y1':y1,'y2':y2,**fields},
        campaign_id=c.pk,scene_id=s.pk))
chest=picture('Mimic.png','#ff2020',890,455);crate=picture('Crate.png','#ff2020',525,595)
wall(0,420);wall(490,2000);door=wall(420,490,kind='door')
lamp=SceneObject.objects.create(scene=s,kind='lights',data=objects.light({'x':1100,'y':455,'bright_radius':1,'dim_radius':2}))
SceneState.objects.update_or_create(scene=s,defaults={'lighting':{'mode':'dynamic','darkness':1,'lights_out':True,
 'remember_exploration':True}})
result.update(hero=str(hero.pk),chest=str(chest.pk),chestFile=chest.data['asset_id'],crate=str(crate.pk),door=str(door.pk),lamp=str(lamp.pk))
"""
CHEST, CRATE = (890, 455), (525, 595)


def check(gm, player, data, output):
    received = []
    player.on("websocket", lambda socket: socket.on("framereceived", lambda frame: received.append(str(frame))))
    player.reload()
    player.on("response", lambda response: received.append(response.text())
              if "/api/containers/" in response.url or response.url.endswith("/state") else None)
    player.wait_for_function("window.gravewrightTokenState?.tokens.length===1")

    def pixel(point):
        with Image.open(BytesIO(player.locator(".game-board canvas").first.screenshot())) as picture:
            return picture.convert("RGB").getpixel(point)

    def until(point, wanted, label):
        for _ in range(50):
            color = pixel(point)
            if wanted(*color):
                return
            player.wait_for_timeout(100)
        player.screenshot(path=str(output / "failed.png"))
        raise AssertionError(f"{label}: {color}")

    red = lambda r, g, b: r > 150 and g < 90
    gray = lambda r, g, b: 5 < r < 130 and max(r, g, b) - min(r, g, b) <= 3
    black = lambda r, g, b: max(r, g, b) < 5

    def objects():
        return player.evaluate("map=>fetch(`/api/maps/${map}/state`).then(response=>response.json())", data["map"])

    def status(path):
        return player.evaluate("path=>fetch(path).then(response=>response.status)", path)

    def move(x, y):
        version = gm.evaluate("id=>window.gravewrightTokenState.tokens.find(token=>token.id===id).version", data["hero"])
        gm.evaluate("data=>gravewrightRealtime.resourceCommand('tokens','move',data)",
                    {"mapId": data["map"], "id": data["hero"], "gridX": x, "gridY": y, "expectedVersion": version})
        gm.wait_for_function("([id,x])=>window.gravewrightTokenState.tokens.find(token=>token.id===id).gridX===x", arg=[data["hero"], x])

    until(CRATE, red, "the crate beside the hero")
    until(CHEST, black, "the chest behind the door")
    everything = json.dumps(received)
    assert data["crate"] in everything, "the traffic was not recorded"
    for name in ("chest", "chestFile", "lamp"):
        assert data[name] not in everything, f"{name} reached the player"
    assert status(f"/game/map-assets/{data['chestFile']}") == 404
    assert next(row for row in objects()["walls"] if row["id"] == data["door"])["kind"] == "door"
    player.screenshot(path=str(output / "dark-closed.png"))
    print("Behind the closed door: absent from the player's traffic", flush=True)

    gm.evaluate(
        "([map,id])=>gravewrightRealtime.mapCommand('objects',{mapId:map,area:'walls',action:'door',data:{wall_id:id,door_state:'open'}})",
        [data["map"], data["door"]])
    until(CHEST, red, "the chest through the open door")
    assert status(f"/game/map-assets/{data['chestFile']}") == 200
    player.screenshot(path=str(output / "dark-open.png"))
    print("The door opens: the chest arrives", flush=True)

    move(2, 10)
    until(CHEST, gray, "the remembered chest")
    state = objects()
    assert data["chest"] not in json.dumps(state), "the chest is still sent out of sight"
    row = next(row for row in state["walls"] if row["id"] == data["door"])
    assert (row["kind"], row["door_state"], row["version"]) == ("wall", "closed", 1), row
    remembered = pixel(CHEST)
    gm.evaluate("([map,id])=>gravewrightRealtime.mapCommand('objects',{mapId:map,area:'images',action:'delete',data:{id}})", [data["map"], data["chest"]])
    player.wait_for_timeout(500)
    assert pixel(CHEST) == remembered, "removing an unseen chest changed the player's board"
    player.screenshot(path=str(output / "dark-remembered.png"))
    print("Out of sight: remembered in gray, its removal unnoticed", flush=True)

    move(6, 6)
    until(CHEST, lambda *color: not red(*color) and not black(*color), "the empty floor")
    move(2, 10)
    until(CHEST, lambda *color: gray(*color) and color != remembered, "the floor without the chest")
    print("Seen again without it: forgotten", flush=True)


if __name__ == "__main__":
    main(check, seed_extra=SEED)
