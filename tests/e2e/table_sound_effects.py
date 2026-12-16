"""Verify local sound files, live dice/door cues and device mixing on disposable tables."""
import map_builder as harness


def check_browser(base, seed, output, executable, db_snapshot):
    from scripts.runtime_storage import configure_runtime_storage
    # Keep Chromium's Unix socket paths short and isolated inside the installation.
    configure_runtime_storage(harness.ROOT, output / 't')
    from playwright.sync_api import sync_playwright, expect

    cases, errors = [], []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(**({'executable_path': str(executable)} if executable else {}))
        pages = {}
        try:
            for role in ('gm', 'player'):
                context = browser.new_context(viewport={'width': 1440, 'height': 1000})
                context.add_cookies([{**seed['sessions'][role], 'url': base}])
                context.add_init_script('''
                    localStorage.setItem('gravewright.audio.muted', 'true');
                    window.soundCalls = []; window.soundStarted = [];
                    const play = HTMLMediaElement.prototype.play;
                    HTMLMediaElement.prototype.play = function() {
                        if (this.src.includes('/gravewright_table/sounds/')) {
                            const name = this.src.split('/').pop();
                            soundCalls.push({name, volume:this.volume});
                            this.addEventListener('playing', () => soundStarted.push(name), {once:true});
                        }
                        return play.call(this);
                    };
                ''')
                page = context.new_page()
                page.on('pageerror', lambda e: errors.append(str(e)))
                page.on('console', lambda m: errors.append(m.text) if 'Table sound playback failed:' in m.text else None)
                page.goto(f"{base}/game/{seed['campaign']}")
                page.wait_for_function('!!window.gravewrightMaps?.board?.viewport() && !!window.gravewrightTableMedia')
                page.locator('[data-menubar-audio-toggle]').click()
                expect(page.locator('.individual-audio__toggle[aria-pressed]')).to_have_attribute('aria-pressed', 'true')
                page.locator('[data-menubar-audio-toggle]').click()
                pages[role] = page
            gm, player = pages['gm'], pages['player']
            scene = seed['broadcastScene']
            gm.evaluate("id => window.dispatchEvent(new CustomEvent('gravewright:open-scene',{detail:{id}}))", scene)
            gm.wait_for_function('id => gravewrightMaps.current?.id === id', arg=scene)

            durations = gm.evaluate('''async () => {
                const context = new AudioContext(); const result = {};
                try {
                    for (const name of ['dice-roll','door-open','door-close','door-locked']) {
                        const response = await fetch(`/static/gravewright_table/sounds/${name}.mp3`);
                        if (!response.ok) throw new Error(name + ': ' + response.status);
                        const buffer = await context.decodeAudioData(await response.arrayBuffer());
                        result[name] = buffer.duration;
                    }
                    return result;
                } finally { await context.close(); }
            }''')
            assert all(0 < duration <= 2 for duration in durations.values()), durations
            cases.append('All four bundled MP3 files load and decode to less than two seconds')

            result = gm.evaluate('''mapId => gravewrightRealtime.mapCommand('objects', {
                mapId, area:'walls',action:'create',data:{kind:'door',
                    x1:210,y1:210,x2:280,y2:210,door_state:'locked'}})''', scene)
            identifier = result['wall']['id']
            doors = {role: page.locator(f'[data-door-id="{identifier}"]') for role, page in pages.items()}
            for door in doors.values():
                expect(door).to_have_attribute('data-door-state', 'locked')

            def clear():
                for page in pages.values():
                    page.evaluate('soundCalls.length = 0; soundStarted.length = 0')

            def sounds(page):
                return page.evaluate('soundCalls.map(s => s.name)')

            def wait_sound(page, name):
                page.wait_for_function('name => soundCalls.some(s => s.name === name)', arg=name)

            for mode in ('gravewright', 'classic'):
                gm.locator('.game-menubar__logo').click()
                menu = gm.locator('.house-menu')
                menu.locator('[data-house-section=interface]').click()
                menu.locator('[data-interface-mode-choice]').select_option(mode)
                menu.locator('[data-frame-action=close]').click()
                clear()
                doors['gm'].click()
                wait_sound(gm, 'door-locked.mp3')
                expect(doors['gm']).to_have_attribute('data-door-state', 'locked')
                assert sounds(player) == [], sounds(player)
                doors['gm'].click(button='right')
                expect(doors['gm']).to_have_attribute('data-door-state', 'closed')
                assert sounds(gm) == ['door-locked.mp3'], sounds(gm)
                clear()
                doors['gm'].click()
                for page in pages.values():
                    wait_sound(page, 'door-open.mp3')
                gm.wait_for_function("soundStarted.includes('door-open.mp3')")
                doors['gm'].click()
                for page in pages.values():
                    wait_sound(page, 'door-close.mp3')
                    assert sounds(page) == ['door-open.mp3', 'door-close.mp3'], sounds(page)
                doors['gm'].click(button='right')
                for door in doors.values():
                    expect(door).to_have_attribute('data-door-state', 'locked')
                clear()
                # A disabled door gesture still provides local locked-door feedback.
                doors['player'].click(force=True)
                wait_sound(player, 'door-locked.mp3')
                assert sounds(gm) == [], sounds(gm)
                expect(doors['player']).to_have_attribute('data-door-state', 'locked')
                cases.append(f'{mode}: shared open/close, local locked attempts for GM/player, silent lock/unlock')

            clear()
            request = gm.evaluate('crypto.randomUUID()')
            roll = gm.evaluate('''requestId => gravewrightRealtime.roll(
                {expression:'1d20',visibility:'public'}, {requestId})''', request)
            for page in pages.values():
                wait_sound(page, 'dice-roll.mp3')
            gm.evaluate('''requestId => gravewrightRealtime.roll(
                {expression:'1d20',visibility:'public'}, {requestId})''', request)
            gm.wait_for_timeout(300)
            assert all(sounds(page) == ['dice-roll.mp3'] for page in pages.values())
            gm.wait_for_function("soundStarted.includes('dice-roll.mp3')")
            cases.append('Public roll plays once for both recipients, even after retrying the same request')
            clear()
            gm.evaluate("gravewrightRealtime.roll({expression:'1d6',visibility:'gm'})")
            wait_sound(gm, 'dice-roll.mp3')
            player.wait_for_timeout(300)
            assert sounds(player) == [], sounds(player)
            cases.append('Private GM roll does not produce sound on the player device')

            clear()
            gm.locator('[data-menubar-audio-toggle]').click()
            gm.locator('.individual-audio__volume').evaluate("el => {el.value='50';el.dispatchEvent(new Event('input',{bubbles:true}));}")
            gm.locator('.individual-audio__toggle[aria-expanded]').click()
            # The channel sliders appear in the same order as the existing mixer.
            gm.locator('.individual-audio__mixer input[type=range]').nth(2).evaluate("el => {el.value='0.4';el.dispatchEvent(new Event('input',{bubbles:true}));}")
            gm.evaluate("gravewrightRealtime.roll({expression:'1d6',visibility:'gm'})")
            wait_sound(gm, 'dice-roll.mp3')
            assert abs(gm.evaluate('soundCalls[0].volume') - 0.2) < 0.001
            gm.locator('.individual-audio__toggle[aria-pressed]').click()
            clear()
            gm.evaluate("gravewrightRealtime.roll({expression:'1d6',visibility:'gm'})")
            gm.wait_for_timeout(300)
            assert sounds(gm) == []
            cases.append('The device master/Effects sliders multiply gain and mute suppresses playback')

            gm.reload()
            gm.wait_for_function('!!window.gravewrightMaps?.board?.viewport()')
            gm.locator('[data-menubar-audio-toggle]').click()
            expect(gm.locator('.individual-audio__toggle[aria-pressed]')).to_have_attribute('aria-pressed', 'true')
            expect(gm.locator('.individual-audio__volume')).to_have_value('50')
            gm.wait_for_timeout(300)
            assert sounds(gm) == [], sounds(gm)
            cases.append('Reloading chat history and the existing door state does not replay sounds')
            gm.evaluate("gravewrightRealtime.roll({expression:'1d6',visibility:'gm'})")
            wait_sound(gm, 'dice-roll.mp3')
            gm.wait_for_function("soundStarted.includes('dice-roll.mp3')")
            assert abs(gm.evaluate('soundCalls[0].volume') - 0.2) < 0.001
            cases.append('Entering and reloading starts enabled despite stored mute, preserving positive volume and mixer levels')
            gm.locator('.individual-audio__volume').evaluate("el => {el.value='0';el.dispatchEvent(new Event('input',{bubbles:true}));}")
            gm.reload()
            gm.wait_for_function('!!window.gravewrightMaps?.board?.viewport() && !!window.gravewrightTableMedia')
            gm.locator('[data-menubar-audio-toggle]').click()
            expect(gm.locator('.individual-audio__volume')).to_have_value('100')
            expect(gm.locator('.individual-audio__toggle[aria-pressed]')).to_have_attribute('aria-pressed', 'true')
            cases.append('A previously zero master volume starts audible on the next visit')
            assert not errors, errors
        finally:
            browser.close()
    return {'passed': True, 'cases': cases, 'durations': durations, 'pageErrors': errors}


if __name__ == '__main__':
    harness.check_browser = check_browser
    harness.main()
