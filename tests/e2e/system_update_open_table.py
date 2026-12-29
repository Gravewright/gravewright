"""A table's system updated while the table is open: nothing of the previous release stays on screen."""

import base64
import json
from io import BytesIO
from zipfile import ZipFile

import package_update_open_table as module
from migration_closure import main
from playwright.sync_api import expect


def system(version, entries, kind):
    """The module fixture as a system, with one actor type named after the release."""
    output = BytesIO()
    with ZipFile(BytesIO(module.package(version, entries, "fixture.rules", f"Fixture rules {version}"))) as source, ZipFile(output, "w") as files:
        for name in source.namelist():
            data = source.read(name)
            if name == "manifest.json":
                data = json.dumps({**json.loads(data), "system": {"actorTypes": [{"id": "hero", "label": kind}]}})
            files.writestr(name, data)
    return output.getvalue()


SEED = f"""
import base64, uuid
from gravewright.compendiums.models import ContentAccess
from gravewright.modules.models import ModuleSet
from gravewright.modules.packages import host
for raw in ({base64.b64encode(system("1.0.0", ["Oldest town"], "Oldest hero"))!r},{base64.b64encode(system("1.1.0", ["Old harbor"], "Old hero"))!r}):
    host().install_local(base64.b64decode(raw),expected_type='system')
c.system='fixture.rules'
c.save(update_fields=['system'])
ModuleSet.objects.update_or_create(campaign=c,defaults={{'modules':{{'fixture.rules':'1.1.0'}}}})
ContentAccess.objects.create(campaign=c,collection='module:'+str(uuid.uuid5(uuid.NAMESPACE_URL,'fixture.rules/lore.json')),pack='places',role='player',level='read')
"""
INSTALL = module.INSTALL.replace("'kind','module'", "'kind','system'")
SHOWN = """()=>['name','version'].map(part=>document.querySelector(`[data-table-system-${part}]`).textContent)"""


def check(gm, player, data, output):
    errors = []
    for page in (gm, player):
        page.set_default_timeout(8_000)
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("console", lambda message: errors.append(message.text) if message.type == "error" else None)
        page.add_init_script(module.WATCH)
        page.reload()
        page.wait_for_function("window.compendiumState?.packs?.length&&document.querySelector('[data-release]')")
        assert page.evaluate(module.SEEN) == {"packs": ["Places 1.1.0"], "styles": ["1.1.0"], "mounts": ["1.1.0"]}, page.evaluate(module.SEEN)
        assert page.evaluate(SHOWN) == ["Fixture rules 1.1.0", "1.1.0"], page.evaluate(SHOWN)
    status, reply = gm.evaluate(INSTALL, base64.b64encode(system("1.2.0", ["New harbor"], "New hero")).decode())
    assert (status, sorted(reply["replaced"])) == (200, ["1.0.0", "1.1.0"]), (status, reply)
    for page in (gm, player):
        page.wait_for_function("document.querySelector('[data-release]')?.dataset.release==='1.2.0'&&window.compendiumState.packs[0]?.name.endsWith('Places 1.2.0')")
        assert page.evaluate(module.SEEN) == {"packs": ["Places 1.2.0"], "styles": ["1.2.0"], "mounts": ["1.2.0"]}, page.evaluate(module.SEEN)
        assert page.evaluate("window.packageRuns") == ["1.1.0", "1.2.0"]
        assert page.evaluate(SHOWN) == ["Fixture rules 1.2.0", "1.2.0"], page.evaluate(SHOWN)
    # A new sheet offers the document types of the new release.
    gm.locator('[data-dock-entry="panel:actors"]').click()
    gm.locator("#actors-panel").get_by_role("button", name="New character").click()
    expect(gm.locator("select[name=actorType] option")).to_have_text(["New hero"])
    gm.screenshot(path=str(output / "system-after.png"))
    # The library keeps one release of the system.
    versions = gm.evaluate("async()=>(await (await fetch('/api/module-packages')).json()).filter(row=>row.id==='fixture.rules').map(row=>row.version)")
    assert versions == ["1.2.0"], versions
    assert not errors, errors
    print("Open pages show only the new release of the system", flush=True)


if __name__ == "__main__":
    main(check, seed_extra=SEED)
