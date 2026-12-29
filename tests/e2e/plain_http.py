"""A table opened over plain HTTP at an address that is not localhost.

Browsers treat that address as an insecure context and withhold several APIs.
The GM opens a sheet, edits it, rolls and copies text there.
"""
import argparse
import functools
from urllib.parse import urlsplit

from playwright.sync_api import BrowserType, expect

import migration_closure

HOST = 'vtt.test'


def check(gm, player, data, output):
    gm.set_default_timeout(10_000)
    parts = urlsplit(gm.url)
    base = f'http://{HOST}:{parts.port}'
    gm.context.add_cookies([{'name': data['cookie'], 'value': data['gm'], 'url': base}])
    gm.goto(f"{base}/game/{data['campaign']}")
    gm.wait_for_function('window.gravewrightMaps?.board?.viewport()?.scale === 1')
    assert gm.evaluate('window.isSecureContext') is False
    gm.evaluate("""async () => {
      const actor = await window.gravewright.actors.create({name: 'Synthetic hero', type: 'character'});
      await window.gravewrightActors.open(actor.id);
    }""")
    sheet = gm.locator('.actor-directory__sheet')
    expect(sheet).to_be_visible()
    expect(sheet.locator('.actor-sheet__native > *').first).to_be_visible()
    expect(sheet.get_by_text('Character sheet unavailable.')).to_have_count(0)
    gm.screenshot(path=str(output / 'plain-http-sheet.png'))
    roll = gm.evaluate("async()=>{await window.gravewrightRealtime.roll({expression:'1d1',visibility:'public'});return true}")
    assert roll

    # A real click grants the activation that copying requires.
    text = 'ABCD-1234\n  <b>exact</b> & spaced'
    gm.evaluate("""text=>{const field=document.createElement('textarea'),button=document.createElement('button');
      field.id='paste-target';button.id='copy-source';button.textContent='copy';
      for(const el of [field,button])el.style.cssText='position:fixed;z-index:2147483647;left:300px;width:200px;height:60px;top:'+(el===field?100:200)+'px';
      button.onclick=()=>navigator.clipboard.writeText(text).then(()=>{button.dataset.done='yes'},error=>{button.dataset.done=String(error)});
      document.body.append(field,button)}""", text)
    gm.locator('#copy-source').click()
    expect(gm.locator('#copy-source')).to_have_attribute('data-done', 'yes')
    assert gm.evaluate("document.activeElement.id") == 'copy-source'
    gm.locator('#paste-target').focus()
    gm.keyboard.press('Control+V')
    expect(gm.locator('#paste-target')).to_have_value(text)
    print('Plain HTTP: sheet, roll and clipboard passed at', base, flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--browser-executable')
    options = parser.parse_args()
    launch = BrowserType.launch
    # Resolve the name inside the browser, without touching the system's hosts.
    extra = {'args': [f'--host-resolver-rules=MAP {HOST} 127.0.0.1']}
    if options.browser_executable:
        extra['executable_path'] = options.browser_executable
    BrowserType.launch = functools.partialmethod(launch, **extra)
    migration_closure.main(check)
