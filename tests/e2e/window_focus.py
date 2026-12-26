"""Keyboard focus of shared windows: opening, detaching and bringing them back."""
import os
import subprocess
import sys
import time

import map_builder as harness

SEED = """
import django, sys
django.setup()
from gravewright.actors.models import Actor
from gravewright.campaigns.models import Campaign
from gravewright.journals.models import Journal, Access
campaign = Campaign.objects.get(pk=sys.argv[1])
owner = campaign.owner
Actor.objects.create(campaign=campaign, name='Focus actor', type='character', data={})
journal = Journal.objects.create(campaign=campaign, creator=owner, title='Focus journal', data={})
Access.objects.create(journal=journal, user=owner, level='owner')
"""

FOCUSED = "node => node.contains(node.ownerDocument.activeElement)"


def check_browser(base, seed, output, executable, db_snapshot):
    from playwright.sync_api import expect, sync_playwright
    subprocess.run([sys.executable, '-c', SEED, seed['campaign']], cwd=harness.ROOT,
                   env=os.environ.copy(), check=True)
    errors, cases = [], []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(**({'executable_path': str(executable)} if executable else {}))
        context = browser.new_context(viewport={'width': 1440, 'height': 900})
        context.add_cookies([{**seed['sessions']['gm'], 'url': base}])
        page = context.new_page()
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.goto(f"{base}/game/{seed['campaign']}")
        page.wait_for_function('window.gravewrightMaps?.board?.viewport()?.scale>0')

        def panel(name):
            page.locator(f'.game-dock [data-panel="{name}"]').first.evaluate('node => node.click()')

        def active(control):
            # Headless Chromium gives the system focus to one window at a time, so
            # compare the document's own active element.
            deadline = time.monotonic() + 5
            while not control.evaluate('node => node === node.ownerDocument.activeElement'):
                assert time.monotonic() < deadline, f'Lost the focus: {control}'
                page.wait_for_timeout(50)

        def holds_focus(scope, window, message):
            handle = window.element_handle()
            scope.wait_for_function(FOCUSED, arg=handle, timeout=3000)
            assert handle.evaluate(FOCUSED), message

        def detach(name, window):
            button = window.locator('[data-frame-action=detach]').first
            button.focus()
            with page.expect_popup() as opened:
                page.keyboard.press('Enter')
            popup = opened.value
            active(popup.locator('[data-frame-action=detach]').first)
            popup.keyboard.press('Tab')
            active(popup.locator('[data-frame-action=minimize]').first)
            popup.keyboard.press('Shift+Tab')
            active(popup.locator('[data-frame-action=detach]').first)
            with popup.expect_event('close'):
                # The window goes home between the key press and its release.
                popup.locator('[data-frame-action=detach]').first.evaluate('node => node.click()')
            # A modal starts again at its first control; other windows stay on Detach.
            holds_focus(page, window, f'{name} came back without the focus')
            page.keyboard.press('Tab')
            assert window.evaluate(FOCUSED), f'{name} let the focus out after coming back'
            cases.append(f'{name}: detached and returned with the keyboard')

        def modal(name, window):
            expect(window).to_be_visible()
            holds_focus(page, window, f'{name} opened without the focus')
            for key in ('Tab', 'Tab', 'Shift+Tab'):
                page.keyboard.press(key)
                assert window.evaluate(FOCUSED), f'{name} let the focus out'
            cases.append(f'{name}: opens focused and keeps the focus')

        panel('scenes')
        page.locator('[data-map-panel=create]').click()
        chooser = page.locator('.game-scene-create')
        modal('New scene', chooser)
        detach('New scene', chooser)
        page.keyboard.press('Escape')
        expect(chooser).to_have_count(0)
        panel('scenes')

        panel('actors')
        page.locator('.actor-directory__actor', has_text='Focus actor').first.dblclick()
        sheet = page.locator('.actor-directory__sheet:not([hidden])').last
        expect(sheet).to_be_visible()
        detach('Character sheet', sheet)
        page.keyboard.press('Escape')
        panel('actors')

        panel('journals')
        page.locator('.directory-entry', has_text='Focus journal').first.dblclick()
        journal = page.locator('.journal-window').last
        expect(journal).to_be_visible()
        detach('Journal', journal)
        page.keyboard.press('Escape')
        panel('journals')

        panel('combat')
        detach('Combat', page.locator('#combat-panel'))
        panel('combat')

        page.locator('.game-menubar__settings').click()
        settings = page.locator('.house-menu')
        modal('Settings', settings)
        detach('Settings', settings)
        page.keyboard.press('Escape')

        panel('actors')
        page.locator('.actor-directory__actor', has_text='Focus actor').first.click(button='right')
        page.locator('[role=menuitem]', has_text='Remove').or_(
            page.locator('[role=menuitem]', has_text='Delete')).last.click()
        confirmation = page.locator('.table-form-modal')
        modal('Confirmation', confirmation)
        detach('Confirmation', confirmation)
        page.keyboard.press('Escape')
        expect(confirmation).to_have_count(0)
        browser.close()
    assert not errors, errors
    return {'passed': True, 'cases': cases}


harness.check_browser = check_browser
if __name__ == '__main__':
    harness.main()
