"""Hexagonal scenes in two real browsers: creation, both orientations and calibration."""

import math
from io import BytesIO

from migration_closure import main
from PIL import Image
from playwright.sync_api import Error, expect

GROUND, SIZE = (18, 52, 86), 80


def check(gm, player, data, output):
    def picture(page):
        with Image.open(BytesIO(page.locator(".game-board canvas").first.screenshot())) as image:
            return image.convert("RGB")

    def lines(page, points, label):
        """Each map point must be on a line, or off every line, as expected."""
        for _ in range(50):
            try:
                view = page.evaluate("gravewrightMaps.board.viewport()")
                image, wrong = picture(page), []
            except Error:  # The board of the previous scene was still being replaced.
                page.wait_for_timeout(100)
                continue
            for x, y, wanted in points:
                left, top = round(view["x"] + x * view["scale"]), round(view["y"] + y * view["scale"])
                if not (3 <= left < image.width - 3 and 3 <= top < image.height - 3):
                    continue
                near = any(max(abs(a - b) for a, b in zip(image.getpixel((left + i, top + j)), GROUND, strict=True)) > 40
                           for i in range(-1, 2) for j in range(-1, 2))
                if near != wanted:
                    wrong.append((x, y, wanted))
            if not wrong:
                return
            page.wait_for_timeout(100)
        page.screenshot(path=str(output / "hex-failed.png"))
        raise AssertionError(f"{label}: {wrong[:4]}")

    def vertical(size, left=0, top=0):
        """Points of some vertical hexagons: center, middle of the left side and top corner."""
        radius = size / math.sqrt(3)
        points = []
        for row in range(1, 6):
            for column in range(1, 6):
                x, y = left + (column + .5 + row % 2 / 2) * size, top + radius + row * 1.5 * radius
                points += [(x, y, False), (x - size / 2, y, True), (x, y - radius, True), (x, y - radius * .7, False)]
        return points

    turned = lambda points: [(y, x, on) for x, y, on in points]

    gm.evaluate("gravewrightMaps.createScene()")
    gm.locator('[data-map-create="empty"]').click()
    form = gm.get_by_role("dialog", name="Empty map", exact=True)
    expect(form.locator("[name=gridType]")).to_have_value("square")
    form.locator("[name=gridType]").select_option("hex-vertical")
    for name, value in {"name": "Wilderness", "color": "#123456", "width": "1200", "height": "900",
                        "gridSize": str(SIZE), "gridColor": "#ffffff", "gridOpacity": "1"}.items():
        form.locator(f"[name={name}]").fill(value)
    form.screenshot(path=str(output / "hex-form.png"))
    form.get_by_role("button", name="Create map", exact=True).click()
    expect(form).to_have_count(0)
    for page in (gm, player):
        page.wait_for_function("gravewrightMaps.current?.gridType==='hex-vertical' && !!gravewrightMaps.board?.viewport()")
        lines(page, vertical(SIZE), "vertical")
    player.screenshot(path=str(output / "hex-vertical.png"))
    print("Created with vertical hexagons, drawn for the GM and the player", flush=True)

    def settings():
        gm.evaluate("gravewrightMaps.showDirectory()")
        gm.locator(".game-directory__scene").filter(has_text="Wilderness").click(button="right")
        gm.get_by_role("menuitem", name="Edit", exact=True).click()
        dialog = gm.locator(".game-scene-settings")
        expect(dialog.get_by_role("button", name="Save scene", exact=True)).to_be_enabled()
        return dialog

    dialog = settings()
    expect(dialog.locator("[name=gridType]")).to_have_value("hex-vertical")
    dialog.locator("[name=gridType]").select_option("hex-horizontal")
    dialog.screenshot(path=str(output / "hex-settings.png"))
    dialog.get_by_role("button", name="Save scene", exact=True).click()
    for page in (gm, player):
        page.wait_for_function("gravewrightMaps.current?.gridType==='hex-horizontal'")
        lines(page, turned(vertical(SIZE)), "horizontal")
    player.screenshot(path=str(output / "hex-horizontal.png"))
    print("Turned to horizontal hexagons in the scene settings", flush=True)

    # The printed map has vertical hexagons of 64 pixels, starting at (20, 30).
    dialog = settings()
    dialog.locator("[name=gridType]").select_option("hex-vertical")
    dialog.locator("[data-calibrate]").click()
    expect(gm.locator(".grid-calibration")).to_be_visible()
    view, surface = gm.evaluate("gravewrightMaps.board.viewport()"), gm.locator(".game-board__surface").bounding_box()
    radius = 64 / math.sqrt(3)
    for column, row in ((1, 2), (3, 4), (6, 7)):
        left, top = 20 + (column + row % 2 / 2) * 64, 30 + row * 1.5 * radius
        at = lambda x, y: (surface["x"] + view["x"] + x * view["scale"], surface["y"] + view["y"] + y * view["scale"])
        gm.mouse.move(*at(left, top))
        gm.mouse.down()
        gm.mouse.move(*at(left + 64, top + 2 * radius), steps=4)
        gm.mouse.up()
    expect(gm.locator("[data-calibration=apply]")).to_be_enabled()
    gm.screenshot(path=str(output / "hex-calibration.png"))
    gm.locator("[data-calibration=apply]").click()
    assert abs(float(dialog.get_by_label("Grid size", exact=True).input_value()) - 64) < .2
    dialog.get_by_role("button", name="Save scene", exact=True).click()
    for page in (gm, player):
        page.wait_for_function("gravewrightMaps.current?.gridType==='hex-vertical'")
        lines(page, vertical(64, 20, 30), "calibrated")
    player.screenshot(path=str(output / "hex-calibrated.png"))
    print("Calibrated over a printed grid", flush=True)


if __name__ == "__main__":
    main(check)
