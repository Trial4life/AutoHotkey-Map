"""Chromium smoke of generated Map; optional dependency, no native AHK.

Uses actual rendered HTML in standalone pages and a live local shell.
Native Windows execution is a separate gate.
"""
import json
import os
from pathlib import Path
import time
import unittest
from unittest.mock import patch
from playwright.sync_api import sync_playwright, expect
from contracts import (ROOT, disposable, project, add_layouts, preview,
                       rem, remap_request, simulated_ahk, files,
                       choose_active_device, v2_hardware_manage, live_shell,
                       assert_remap_commit, mouse_request, extend_mouse_fixture, assert_restored_project)


def wait_for_js_state(target, predicate, *, arg=None, timeout=20000):
    """Poll a stable document from Python, without page-side string eval.

    Playwright's wait_for_function can use eval under the document CSP.
    Only a false predicate is retried; evaluation errors propagate.
    Callers must synchronize navigation before polling a frame.
    """
    deadline = time.monotonic() + timeout / 1000
    while True:
        if target.evaluate(predicate, arg):
            return
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise AssertionError(f'JavaScript state not reached: {predicate}')
        time.sleep(min(0.05, remaining))


def observe_frame_loads(iframe):
    """Record real iframe load events from its stable parent document."""
    iframe.evaluate("""el => {
        el.__ahkmapTestLoadCount = 0;
        el.addEventListener('load', () => { el.__ahkmapTestLoadCount++; });
    }""")


def frame_load_count(iframe):
    return iframe.evaluate('el => el.__ahkmapTestLoadCount')


def wait_for_frame_load(iframe, previous_count, *, timeout=90000):
    wait_for_js_state(iframe, '(el, previous) => el.__ahkmapTestLoadCount > previous',
                      arg=previous_count, timeout=timeout)
    frame = iframe.element_handle().content_frame()
    if frame is None:
        raise AssertionError('Loaded iframe has no content frame')
    return frame


def mark_preview_document(frame):
    """Mark the old Document, not the iframe element or WindowProxy."""
    frame.evaluate("() => { document.__ahkmapTestBeforeReload = true; }")


def assert_preview_document_replaced(frame):
    if frame.evaluate("() => document.__ahkmapTestBeforeReload === true"):
        raise AssertionError('Previous preview document is still active')


class BrowserContracts(unittest.TestCase):
    def test_english_profile_picker_and_legends(self):
        """Generated Map and template customization for UK and US, no writes."""
        with sync_playwright() as pw:
            options={'headless':True}
            if os.environ.get('AHKMAP_CHROMIUM'):options['executable_path']=os.environ['AHKMAP_CHROMIUM']
            browser=pw.chromium.launch(**options)
            try:
                for family in ('v1','v2'):
                    with self.subTest(family=family),disposable(),simulated_ahk():
                        pid,root=project(family);add_layouts(root)
                        p=root/'Hardware/Layouts/Keyboards/Laptop.json'
                        model=json.loads(p.read_text('utf-8'));model['input_profile']='windows-uk';p.write_text(json.dumps(model),'utf-8')
                        html,data,_,_=preview(pid);before=files(root)
                        page=browser.new_page(viewport={'width':1360,'height':1000});errors=[]
                        page.on('pageerror',lambda error:errors.append(str(error)))
                        try:
                            page.set_content(html,wait_until='load')
                            legends=page.evaluate("""()=>Object.fromEntries(['Backquote','Digit2','Digit3','Digit4','Quote','Backslash','IntlBackslash','KeyA','KeyE','KeyI','KeyO','KeyU'].map(id=>{
                                const item=KEYBOARD_LAYOUT.keys.find(k=>k.physical_id===id),g=document.createElementNS(NS,'g');
                                renderPickerLegends(g,item,60,60,false,KEYBOARD_LAYOUT);
                                return [id,[...g.querySelectorAll('.legendChar')].map(e=>e.textContent).sort()];
                            }))""")
                            for key,glyphs in legends.items():
                                expected=dict(data['input_profile']['keys'][key])
                                # Native letters intentionally render one uppercase legend.
                                if key in data['input_profile']['hide_native_altgr_legends']:
                                    for field in ('base','altgr','shift_altgr'):expected.pop(field)
                                self.assertEqual(glyphs,sorted(expected.values()),key)
                            # All three keycap renderers use the display-only policy.
                            # Native editor values and explicit overrides remain available.
                            page.evaluate("""()=>{
                                const vowel=KEYBOARD_LAYOUT.keys.find(k=>k.physical_id==='KeyA');
                                const group=()=>document.createElementNS(NS,'g');
                                const glyphs=g=>[...g.querySelectorAll('.legendChar,.out')].map(e=>e.firstChild?.textContent);
                                const eq=(actual,want)=>{if(JSON.stringify(actual)!==JSON.stringify(want))throw Error(JSON.stringify({actual,want}));};
                                eq(profileNativeForItem(vowel).altgr,'á');
                                eq(profileNativeForItem(vowel).shift_altgr,'Á');
                                let g=group();renderPreviewCorners(g,vowel,60,60,false);eq(glyphs(g),['A']);
                                g=group();renderPickerLegends(g,vowel,60,60,true,KEYBOARD_LAYOUT);eq(glyphs(g),['A']);
                                const custom={...KEYBOARD_LAYOUT,input_profile_mode:'custom',input_overrides:{KeyA:{altgr:'á',shift_altgr:'Ω'}}};
                                eq(profileKeycapNativeForItem(vowel,custom).altgr,'á');
                                eq(profileKeycapNativeForItem(vowel,custom).shift_altgr,'Ω');
                                const saved=keyboardEditorState;
                                try{keyboardEditorState=KEYBOARD_LAYOUT;g=group();renderEditorProfileLegends(g,vowel,60,60);eq(glyphs(g),['A']);
                                keyboardEditorState=custom;g=group();renderEditorProfileLegends(g,vowel,60,60);eq(glyphs(g),['A','Ω','á']);}
                                finally{keyboardEditorState=saved;}
                                const map=DATA.keymap_editor.layers.AltGr,key=previewOutputKey(vowel);
                                if(!map||!key)throw Error('Missing output identity');
                                const outputs=DATA.keymap_editor.outputs,old=outputs[map];
                                try{outputs[map]={...old,[key]:'æ'};g=group();renderPreviewCorners(g,vowel,60,60,false);eq(glyphs(g),['A','æ']);}
                                finally{if(old===undefined)delete outputs[map];else outputs[map]=old;}
                                const other={...KEYBOARD_LAYOUT,input_profile:'windows-it'};
                                eq(profileKeycapNativeForItem(vowel,other),profileNativeForItem(vowel,other));
                            }""")
                            self.assertEqual(page.evaluate("outputEditorKeyForItem(KEYBOARD_LAYOUT.keys.find(k=>k.physical_id==='IntlBackslash')).toLowerCase()"),'sc056')
                            self.assertEqual(page.evaluate("ahkKeyName('#')"),'sc02b')
                            page.evaluate('openKeyboardConfigurator();openLayoutTemplateModal()')
                            expect(page.locator('#layoutTemplateProfile option[value="windows-uk"]')).to_have_text('English (en-GB)')
                            expect(page.locator('#layoutTemplateProfile option[value="windows-us"]')).to_have_text('English (en-US)')
                            page.locator('#layoutTemplateSelect').select_option('104-ANSI-fullsize')
                            page.locator('#layoutTemplateProfile').select_option('windows-uk')
                            page.locator('#layoutTemplateCustomize').click()
                            self.assertEqual(page.evaluate("keyboardEditorState.input_profile"),'windows-uk')
                            self.assertTrue(page.evaluate("keyboardEditorState.keys.find(k=>k.physical_id==='AltRight').alt_gr"))
                            self.assertFalse(page.evaluate("keyboardEditorState.keys.some(k=>k.physical_id==='IntlBackslash')"))
                            self.assertEqual(errors,[])
                        finally:page.close()
                        self.assertEqual(files(root),before)
                        print(f'English profile picker, UK legends and ANSI customization {family}: PASS',flush=True)
            finally:browser.close()

    def test_live_tray_menu_settings(self):
        import project_settings
        import project_tray as tray
        with sync_playwright() as pw:
            options={'headless':True}
            if os.environ.get('AHKMAP_CHROMIUM'):
                options['executable_path']=os.environ['AHKMAP_CHROMIUM']
            browser=pw.chromium.launch(**options)
            try:
                for family in ('v1','v2'):
                    with self.subTest(family=family), live_shell(family) as fixture, patch.object(project_settings,'validate_stage'):
                        _,root,_,other,_,url=fixture
                        main=root/'AHK/Main.ahk'
                        initial=main.read_bytes()
                        other_before=files(other)
                        page=browser.new_page(viewport={'width':1360,'height':1000})
                        try:
                            page.goto(url)
                            expect(page.locator('#project-settings')).to_be_visible(timeout=30000)
                            page.locator('#new-project').click()
                            expect(page.locator('#create-tray-open')).to_be_checked()
                            page.keyboard.press('Escape')
                            expect(page.locator('#wizard')).to_be_hidden()
                            for enable in (False,True):
                                page.locator('#project-settings').click()
                                toggle=page.locator('#edit-tray-open')
                                expect(toggle).to_be_visible()
                                self.assertEqual(toggle.is_checked(),not enable)
                                toggle.set_checked(enable)
                                page.locator('#rename-form button[type=submit]').click()
                                expect(page.locator('#rename-dialog')).to_be_hidden(timeout=30000)
                                self.assertEqual(tray.menu_enabled(main.read_bytes(),family),enable)
                            self.assertEqual(main.read_bytes(),initial)
                            self.assertEqual(files(other),other_before)
                        finally:
                            page.close()
            finally:
                browser.close()

    def test_live_explicit_library_upload(self):
        from contracts import commented_library
        from core import v2_include_operations as v2
        with sync_playwright() as pw:
            options={'headless':True}
            if os.environ.get('AHKMAP_CHROMIUM'):options['executable_path']=os.environ['AHKMAP_CHROMIUM']
            browser=pw.chromium.launch(**options)
            try:
                for family in ('v1','v2'):
                    with self.subTest(family=family),live_shell(family) as fixture,patch.object(v2,'validate_v2_staged_main',return_value=None):
                        pid,root,_,other_root,_,url=fixture;other_before=files(other_root)
                        page=browser.new_page(viewport={'width':1360,'height':1000})
                        try:
                            page.goto(url);expect(page.locator('#manage-includes')).to_be_visible(timeout=30000)
                            page.locator('#manage-includes').click()
                            expect(page.locator('#include-dialog')).to_be_visible()
                            def pick(name,raw):
                                page.locator('#include-files').set_input_files({'name':name,'mimeType':'text/plain','buffer':raw})
                                page.locator('#include-uploads select').select_option('LibExplicit')
                            before=files(root);raw=commented_library(family)
                            pick('Bad.ahk',raw+b'\n#p::Return\n')
                            expect(page.locator('.include-note-error')).to_be_visible()
                            page.locator('#include-confirm').check();expect(page.locator('#include-save')).to_be_disabled()
                            self.assertEqual(files(root),before)
                            page.locator('#include-clear').click()
                            pick('Example.ahk',raw)
                            expect(page.locator('.include-note-error')).to_have_count(0)
                            page.locator('#include-confirm').check();expect(page.locator('#include-save')).to_be_enabled(timeout=30000)
                            expect(page.locator('#include-lines')).to_contain_text('AHK/Lib/Example.ahk')
                            page.locator('#include-save').click();expect(page.locator('#include-dialog')).not_to_be_visible(timeout=90000)
                            self.assertEqual((root/'AHK/Lib/Example.ahk').read_bytes(),raw)
                            self.assertEqual(files(other_root),other_before)
                        finally:page.close()
            finally:browser.close()

    def test_command_presets(self):
        """Preview, reject and adopt an action without writing the project."""
        from contracts import seed_body_edits, named_hotkey_entry
        with sync_playwright() as pw:
            options = {'headless': True}
            if os.environ.get('AHKMAP_CHROMIUM'):
                options['executable_path'] = os.environ['AHKMAP_CHROMIUM']
            browser = pw.chromium.launch(**options)
            try:
                for family in ('v1', 'v2'):
                    with self.subTest(family=family), disposable(), simulated_ahk():
                        pid, root = project(family)
                        add_layouts(root)
                        seed_body_edits(root, family)
                        html, data, _, _ = preview(pid)
                        before = files(root)
                        page = browser.new_page(viewport={'width': 1100, 'height': 820})
                        errors = []
                        page.on('pageerror', lambda e: errors.append(str(e)))
                        try:
                            page.set_content(html, wait_until='load')
                            page.evaluate("""() => {
                                window.requests = [];
                                window.__AHKMAP_PREVIEW_ACTION__ = (a,p) => requests.push(p);
                                setGeneralSettings({language:'it-IT'});
                                openAddHotkeyModal(null);
                            }""")
                            tab = page.locator('#hotkeyPresetMode')
                            use = page.locator('#presetUse')
                            actions = page.locator('#presetAction')
                            value = page.locator('#presetInput')
                            text = page.locator('#presetText')
                            output = page.locator('#presetPreview')
                            code = page.locator('#addHotkeyCode')
                            close = page.locator('#addHotkeyCancel')
                            def check_parameter_label():
                                label = page.locator('#presetParam')
                                field = page.locator('#' + label.get_attribute('for'))
                                bounds = label.bounding_box()
                                column = label.locator('..').bounding_box()
                                x = column['x'] + column['width'] - 18
                                self.assertLess(bounds['x'] + bounds['width'], x)
                                page.mouse.click(x, bounds['y'] + bounds['height'] / 2)
                                expect(field).not_to_be_focused()
                                label.click()
                                expect(field).to_be_focused()

                            tab.click()
                            expect(page.locator('#presetPanel')).to_be_focused()
                            expect(actions).not_to_be_focused()
                            page.keyboard.press('Tab')
                            expect(actions).to_be_focused()
                            check_parameter_label()
                            menu = page.locator('#presetList')
                            self.assertTrue(actions.evaluate('el => el.selectionStart === el.selectionEnd'))
                            page.locator('#presetActionLabel').click()
                            expect(menu).to_be_hidden()
                            button = page.locator('#presetFilterButton')
                            filters = page.locator('#presetFilters')
                            clear = page.locator('#presetFilterClear')
                            apply_filters = page.locator('#presetFilterApply')
                            button.click()
                            expect(clear).to_be_disabled()
                            filters.locator('[value="input"]').check()
                            filters.locator('[value="open"]').check()
                            expect(clear).to_be_enabled()
                            apply_filters.click()
                            expect(button).to_have_attribute('aria-pressed', 'true')
                            expect(menu.locator('[role=option]')).to_have_count(6)
                            actions.fill('Sleep')
                            expect(menu.locator('[role=status]')).to_be_visible()
                            actions.press('Escape')
                            expect(actions).to_have_value('Mostra messaggio')
                            button.click()
                            filters.locator('[value="input"]').uncheck()
                            page.locator('#presetFilterCancel').click()
                            button.click()
                            expect(filters.locator('input:checked')).to_have_count(2)
                            clear.click()
                            expect(filters).to_be_hidden()
                            expect(button).to_have_attribute('aria-pressed', 'false')
                            expect(menu).to_be_hidden()
                            expect(actions).to_have_value('Mostra messaggio')
                            button.click()
                            expect(clear).to_be_disabled()
                            expect(filters.locator('input:checked')).to_have_count(0)
                            page.locator('#presetFilterCancel').click()
                            actions.click()
                            expect(menu.locator('[role=option]')).to_have_count(11)
                            expect(menu.locator('.highlight')).to_have_count(0)
                            expect(menu.locator('[aria-selected=true] small')).to_have_css('font-weight', '400')
                            menu.locator('[data-action="text"]').hover()
                            expect(menu.locator('.highlight')).to_have_count(1)
                            page.locator('#presetActionLabel').hover()
                            expect(menu.locator('.highlight')).to_have_count(0)
                            actions.press('ArrowDown')
                            expect(menu.locator('.highlight')).to_have_count(1)
                            actions.press('Escape')
                            # Exercise overflow without shipping extra actions.
                            page.evaluate("""() => {
                                const items=commandPresets.catalog;
                                for(let i=0;i<5;i++)items.push({...items[0],id:'overflow'+i});
                            }""")
                            actions.click()
                            expect(menu.locator('[role=option]')).to_have_count(16)
                            self.assertTrue(menu.evaluate("""list => {
                                const box=list.getBoundingClientRect();
                                const modal=document.querySelector('#addHotkeyModal > .modalBox').getBoundingClientRect();
                                return list.scrollHeight>list.clientHeight &&
                                    box.top>=modal.top-1 && box.bottom<=modal.bottom+1 &&
                                    box.bottom<=list.children[9].getBoundingClientRect().bottom;
                            }"""))
                            actions.press('ArrowUp')
                            expect(menu.locator('.highlight')).to_have_attribute('data-action','overflow4')
                            actions.press('Escape')
                            page.evaluate('() => {commandPresets.catalog.length=11;}')
                            actions.click()
                            expect(menu.locator('[role=option]')).to_have_count(11)
                            expect(menu.locator('svg path')).to_have_count(11)
                            expect(menu.locator('svg').first).to_be_visible()
                            expect(menu.locator('[role=option]').last).to_have_attribute('data-action','helper')
                            expect(menu.locator('[data-action="map"] small')).to_have_text('AutoHotkey Map')
                            menu.locator('[data-action="map"]').click()
                            expect(value).to_have_value('')
                            expect(use).to_be_enabled()
                            expect(output).to_contain_text('A_ScriptDir')
                            expect(page.locator('#presetBrowse')).to_be_visible()
                            value.fill('..')
                            expect(use).to_be_disabled()
                            value.fill(r'C:\Demo Map')
                            expect(output).to_contain_text(r'C:\Demo Map')
                            actions.click()
                            menu.locator('[data-action="restart"]').click()
                            expect(page.locator('#presetTools')).to_be_hidden()
                            expect(page.locator('#presetHint')).to_be_visible()
                            expect(use).to_be_enabled()
                            for token in ('A_ThisHotkey','KeyWait','GetCurrentProcessId','--expected-pid','--notify-restart'):
                                expect(output).to_contain_text(token)
                            actions.click()
                            menu.locator('[data-action="helper"]').click()
                            expect(use).to_be_enabled()
                            expect(output).to_contain_text('helper_window.pyw')
                            expect(output).to_contain_text('GetForegroundWindow')
                            pin = page.locator('#presetField_pin')
                            follow = page.locator('#presetField_follow')
                            on_blur = page.locator('#presetField_close')
                            expect(pin).not_to_be_checked()
                            expect(follow).to_be_enabled()
                            follow.uncheck()
                            follow.check()
                            rows = page.locator('#presetField_rows')
                            expect(rows).to_have_attribute('type','range')
                            count = page.locator('#presetExtra .presetCount output')
                            expect(count).to_have_text('7')
                            rows.press('Home')
                            rows.press('ArrowDown')
                            expect(count).to_have_text('3')
                            rows.press('ArrowRight')
                            expect(count).to_have_text('4')
                            expect(output).to_contain_text('. " " . 4')
                            rows.press('End')
                            rows.press('ArrowUp')
                            expect(count).to_have_text('20')
                            expect(rows).to_have_value('20')
                            expect(on_blur).to_be_checked()
                            page.locator('#presetField_tab').select_option('global')
                            position = page.locator('#presetField_position')
                            position.click()
                            grid = page.locator('#presetPositions')
                            expect(grid.locator('button')).to_have_count(10)
                            grid.locator('button[value=top_left]').click()
                            expect(output).to_contain_text('"top_left"')
                            position.click()
                            grid.locator('button[value=right]').click()
                            expect(grid).to_be_hidden()
                            pin.check()
                            expect(on_blur).to_be_enabled()
                            on_blur.uncheck()
                            on_blur.check()
                            follow.uncheck()
                            expect(output).to_contain_text('"global" . " " . "right" . " " . "on" . " " . "on" . " " . "off" . " " . 20')
                            self.assertNotIn('{{', output.text_content())
                            actions.click()
                            menu.locator('[data-action="message"]').click()
                            actions.click()
                            actions.fill('Apri')
                            expect(menu.locator('[role=option]')).to_have_count(5)
                            actions.fill('no-such-action')
                            expect(menu.locator('[role=status]')).to_be_visible()
                            actions.press('Escape')
                            expect(menu).to_be_hidden()
                            expect(actions).to_have_value('Mostra messaggio')
                            actions.click()
                            actions.fill('Sleep')
                            actions.press('Enter')
                            expect(actions).to_have_value('Attendi')
                            expect(value).to_have_value('500')
                            actions.click()
                            menu.locator('[data-action="message"]').click()
                            expect(text).to_be_visible()
                            expect(use).to_have_text('Usa nell’editor')
                            expect(use).to_be_disabled()
                            sample = 'café "50%", ` ; ^+ <b>\nnext'
                            text.fill(sample)
                            expect(page.locator('#copyHotkeySnippet')).to_be_disabled()
                            self.assertEqual(output.locator('b').count(), 0)
                            self.assertIn('`nnext', output.text_content())
                            self.assertIn('`` `; ^+', output.text_content())
                            use.click()
                            expect(code).to_be_focused()
                            self.assertTrue(code.input_value().startswith('MsgBox, % ' if family=='v1' else 'MsgBox('))
                            expect(page.locator('#saveHotkeyEditor')).to_be_disabled()
                            close.click()
                            rel = 'AHK/Hotkeys/BodyTrial.ahk'
                            entry = named_hotkey_entry(data, rel, '^a')
                            page.evaluate("e=>openEditHotkeyModal(e)", entry)
                            page.locator('#hotkeyFullView').click()
                            original = code.input_value()
                            tab.click()
                            expect(text).to_have_value('')
                            for action, bad, good in (
                                ('app', 'test.exe /q', r'C:\Some App\test.exe'),
                                ('folder', '..', r'C:\Some App'),
                                ('file', 'relative.txt', r'C:\Some App\a.txt'),
                                ('web', 'javascript:1', 'https://example.org'),
                                ('text', '', sample), ('keys', ' ', '^c{Tab}'),
                                ('wait', '3600001', '250'),
                            ):
                                actions.click()
                                menu.locator(f'[data-action="{action}"]').click()
                                expect(menu).to_be_hidden()
                                check_parameter_label()
                                if action in ('app','folder','file'):
                                    expect(page.locator('#presetBrowse')).to_be_visible()
                                if action=='keys':
                                    picker = page.locator('#sendPicker')
                                    draft = page.locator('#sendDraft')
                                    apply = page.locator('#sendApply')
                                    keyboard = page.locator('#sendKeyboardTab')
                                    mouse = page.locator('#sendMouseTab')
                                    # Exercise the actual role flag, independent of the printed label.
                                    page.evaluate("""() => {
                                        const alt=KEYBOARD_LAYOUT.keys.find(k=>k.input==='RAlt');
                                        alt.alt_gr=true;
                                        const f=KEYBOARD_LAYOUT.keys.find(k=>k.input==='F1');
                                        f.secondary_label='Aux';
                                        DATA.native_remap_state.active_rows.push({
                                            physical:f.physical_id,source:'F1',target:'F19',native_target:'F19'});
                                        const btn=DATA.mouse_layout.controls.find(k=>k.input==='RButton');
                                        btn.secondary_label='Test';
                                        DATA.native_remap_state.mouse.active_rows.push({
                                            physical:btn.id,source:'RButton',target:'F20',native_target:'F20'});
                                    }""")
                                    page.locator('#sendKeyboard').click()
                                    expect(page.locator('#sendGrid [data-send="{F19}"] .secondaryLabel')).to_have_text('Aux')
                                    expect(page.locator('#sendGrid [data-send="{F19}"] .ahkmapVirtualIndicator')).to_be_visible()
                                    page.locator('#sendGrid [data-send="^!"]').first.click()
                                    expect(draft).to_have_value('^!')
                                    mouse.click()
                                    expect(page.locator('#sendGrid [data-send="{F20}"] .secondaryLabel')).to_have_text('Test')
                                    expect(page.locator('#sendGrid [data-send="{F20}"] .mouseNativeRemapBadge')).to_be_visible()
                                    page.locator('#sendCancel').click()
                                    page.evaluate("""() => {
                                        KEYBOARD_LAYOUT.keys.find(k=>k.input==='RAlt').alt_gr=false;
                                        DATA.native_remap_state.active_rows.pop();
                                        DATA.native_remap_state.mouse.active_rows.pop();
                                    }""")
                                    page.locator('#sendKeyboard').click()
                                    expect(page.locator('#sendGrid [data-send="^!"]')).to_have_count(0)
                                    page.locator('#sendCancel').click()
                                    value.fill('ab')
                                    value.evaluate('el=>el.setSelectionRange(1,1)')
                                    initial_preview = output.text_content()
                                    page.locator('#sendKeyboard').click()
                                    expect(keyboard).to_have_attribute('aria-pressed', 'true')
                                    page.locator('#sendGrid [data-send="{Tab}"]').click()
                                    expect(draft).to_have_value('a{Tab}b')
                                    mouse.click()
                                    page.locator('#sendGrid [data-send="{LButton}"]').click()
                                    expect(draft).to_have_value('a{Tab}{LButton}b')
                                    expect(value).to_have_value('ab')
                                    self.assertEqual(output.text_content(), initial_preview)
                                    keyboard.click()
                                    expect(draft).to_have_value('a{Tab}{LButton}b')
                                    apply.click()
                                    expect(picker).to_be_hidden()
                                    expect(value).to_be_focused()
                                    expect(value).to_have_value('a{Tab}{LButton}b')
                                    for cancel in ('button', 'escape', 'outside'):
                                        value.evaluate('el=>el.setSelectionRange(1,el.value.length-1)')
                                        page.locator('#sendMouse').click()
                                        expect(mouse).to_have_attribute('aria-pressed', 'true')
                                        page.locator('#sendGrid [data-send="{MButton}"]').click()
                                        expect(draft).to_have_value('a{MButton}b')
                                        draft.fill(' ')
                                        expect(apply).to_be_disabled()
                                        if cancel=='button':
                                            page.locator('#sendCancel').click()
                                        elif cancel=='escape':
                                            page.keyboard.press('Escape')
                                        else:
                                            page.mouse.click(3,3)
                                        expect(picker).to_be_hidden()
                                        expect(value).to_be_visible()
                                        expect(value).to_have_value('a{Tab}{LButton}b')
                                if action=='text':
                                    text.fill(sample)
                                    self.assertIn('`` `; ^+', output.text_content())
                                field = text if action == 'text' else value
                                field.fill(bad)
                                expect(use).to_be_disabled()
                                field.fill(good)
                                expect(use).to_be_enabled()
                                self.assertEqual(output.text_content().count('^a::'), 1)
                            expected = output.text_content()
                            self.assertIn('Sleep, 250' if family=='v1' else 'Sleep(250)', expected)
                            expect(page.locator('#saveHotkeyEditor')).to_be_disabled()
                            value.press('Control+Enter')
                            use.click()
                            expect(page.locator('#presetCancel')).to_be_focused()
                            page.locator('#presetCancel').click()
                            page.locator('#hotkeyCodeMode').click()
                            self.assertEqual(code.input_value(), original)
                            tab.click()
                            use.click()
                            page.locator('#presetAccept').click()
                            self.assertEqual(code.input_value(), expected)
                            expect(page.locator('#addHotkeyFile')).to_have_value(rel)
                            expect(page.locator('#addHotkeyName')).to_have_value('Body café')
                            self.assertTrue(page.evaluate("""() =>
                                !!commandPresets.generate('missing',{value:'x'},true).error &&
                                !!commandPresets.generate('text',{value:'x'},'v1').error"""))
                            close.click()
                            self.assertEqual(page.evaluate('window.requests'), [])
                            self.assertEqual(files(root), before)
                            self.assertEqual(errors, [])
                        finally:
                            page.close()
            finally:
                browser.close()

    def test_key_detail_actions(self):
        """Keep creation in the header. Physical actions belong to single keys."""
        from contracts import seed_body_edits
        with sync_playwright() as pw:
            options = {'headless': True}
            if os.environ.get('AHKMAP_CHROMIUM'):
                options['executable_path'] = os.environ['AHKMAP_CHROMIUM']
            browser = pw.chromium.launch(**options)
            try:
                for family in ('v1', 'v2'):
                    with self.subTest(family=family), disposable(), simulated_ahk():
                        pid, root = project(family)
                        add_layouts(root)
                        seed_body_edits(root, family)
                        html, _, _, _ = preview(pid)
                        before = files(root)
                        page = browser.new_page(viewport={'width': 1911, 'height': 898})
                        errors = []
                        page.on('pageerror', lambda error: errors.append(str(error)))
                        try:
                            page.set_content(html, wait_until='load')
                            detail = page.locator('#detail')
                            header = detail.locator('.detailHeader')
                            add = header.locator('#addHotkeyCurrentButton')
                            caps = header.locator('.detailKeycap')

                            def select(key, mods, device='keyboard', all_layers=False):
                                page.evaluate("""([device,key,mods,all])=>{
                                    setMapTab(device);
                                    contextSel.value='*';
                                    activeModifiers.clear();
                                    mods.forEach(m=>activeModifiers.add(m));
                                    selectedKey=key;
                                    allLayersToggle.checked=all;
                                    rerender();
                                }""", [device, key, mods, all_layers])

                            select('p', [])
                            expect(add).to_be_enabled()
                            expect(header.locator('#detailCreateLayer')).to_be_visible()
                            expect(detail.locator('.addHotkeyBox')).to_have_count(0)
                            self.assertTrue(add.evaluate("""button=>{
                                const prev=button.closest('.detailHeaderButtons').querySelector('#detailCreateLayer');
                                const a=button.getBoundingClientRect(), b=prev.getBoundingClientRect();
                                const k=button.closest('.detailHeader').querySelector('.detailKeycap').getBoundingClientRect();
                                const icons=[...button.closest('.detailHeaderButtons').querySelectorAll('.detailPhysicalActions button')];
                                return button.classList.contains('secondaryButton') && a.right<b.left && Math.abs((a.top+a.bottom-k.top-k.bottom)/2)<1 &&
                                    icons.every(el=>{const style=getComputedStyle(el);return style.borderTopWidth==='0px' && style.backgroundColor==='rgba(0, 0, 0, 0)';}) &&
                                    icons.every(el=>{const r=el.getBoundingClientRect();return Math.abs(r.width-34)<1 && Math.abs(r.height-34)<1 && Math.abs((r.top+r.bottom-k.top-k.bottom)/2)<1 && el.hasAttribute('aria-label') && el.hasAttribute('title');});
                            }"""))
                            for device, key in [('keyboard','p'), ('mouse','MButton')]:
                                select(key, ['Ctrl'], device)
                                expect(caps).to_have_count(2)
                                expect(caps.first).to_have_attribute('aria-label','Ctrl')
                                expect(caps.last).to_have_attribute('aria-label',key)
                                expect(header.locator('button')).to_have_count(1)
                                expect(detail.locator('.addHotkeyBox')).to_have_count(0)
                                expect(add).to_be_enabled()
                                add.click()
                                expect(page.locator('#addHotkeyModal')).to_be_visible()
                                self.assertEqual(page.locator('#hotkeyTrigger').input_value().lower(), '^'+key.lower())
                                page.locator('#addHotkeyCancel').click()
                            select('p', ['Shift','Ctrl'])
                            expect(caps).to_have_count(3)
                            expect(header.locator('.detailModifierPlus')).to_have_count(2)
                            select('a', ['Ctrl'])
                            expect(header.locator('button')).to_have_count(0)
                            select('p', ['Ctrl'], all_layers=True)
                            expect(caps).to_have_count(1)
                            expect(add).to_have_count(0)
                            select('p', [])
                            expect(header.locator('#detailCreateLayer')).to_be_visible()
                            expect(add).to_be_enabled()
                            select(None, [])
                            expect(detail.locator('.addHotkeyBox [data-independent]')).to_be_visible()
                            self.assertEqual(errors, [])
                            self.assertEqual(files(root), before)
                        finally:
                            page.close()
            finally:
                browser.close()

    def test_hotkey_without_selection(self):
        """An independent draft never inherits a filter or mutates the map."""
        import base64, gzip
        from contracts import seed_body_edits
        with sync_playwright() as pw:
            options = {'headless': True}
            if os.environ.get('AHKMAP_CHROMIUM'):
                options['executable_path'] = os.environ['AHKMAP_CHROMIUM']
            browser = pw.chromium.launch(**options)
            try:
                for family in ('v1', 'v2'):
                    with self.subTest(family=family), disposable(), simulated_ahk():
                        pid, root = project(family)
                        add_layouts(root)
                        seed_body_edits(root, family)
                        html, _, _, _ = preview(pid)
                        before = files(root)
                        page = browser.new_page(viewport={'width': 1200, 'height': 850})
                        errors = []
                        page.on('pageerror', lambda error: errors.append(str(error)))
                        try:
                            page.set_content(html, wait_until='load')
                            page.evaluate("""()=>{
                                window.requests=[];
                                window.__AHKMAP_PREVIEW_ACTION__=(action,p)=>requests.push(p);
                                setMapTab('keyboard');selectedKey=null;activeModifiers.clear();
                                contextSel.value='*';allLayersToggle.checked=false;rerender();
                            }""")
                            add = page.locator('#detail #addHotkeyCurrentButton[data-independent]')
                            expect(add).to_have_count(1)
                            page.evaluate("setGeneralSettings({language:'it-IT'})")
                            expect(add).to_have_text('+ Aggiungi hotkey')
                            page.evaluate("()=>{activeModifiers.add('Ctrl');allLayersToggle.checked=true;rerender()}")
                            expect(add).to_be_enabled()
                            add.click()
                            field = page.locator('#addHotkeyCode')
                            change = page.locator('#hotkeyChange')
                            full = page.locator('#hotkeyFullView')
                            save = page.locator('#saveHotkeyEditor')
                            trigger = page.locator('#hotkeyTrigger')
                            confirm = page.locator('#hotkeyKeyApply')
                            expect(full).to_be_enabled()
                            full.click()
                            expect(field).to_have_value('')
                            expect(save).to_be_disabled()
                            expect(page.locator('#copyHotkeySnippet')).to_be_disabled()
                            manual = 'F21::' + ('MsgBox, Trial' if family=='v1' else 'MsgBox("Trial")')
                            field.fill(manual)
                            page.locator('#hotkeyBodyView').click()
                            expect(trigger).to_have_value('F21')
                            page.locator('#addHotkeyCancel').click()
                            add.click()
                            expect(field).to_have_value('')
                            expect(change).to_be_enabled()
                            expect(change).to_have_css('border-top-style', 'dashed')
                            for prop in ('opacity', 'color', 'backgroundColor', 'borderTopColor'):
                                self.assertEqual(save.evaluate('(el,k)=>getComputedStyle(el)[k]', prop),
                                    page.locator('#copyHotkeySnippet').evaluate('(el,k)=>getComputedStyle(el)[k]', prop))
                            change.click()
                            trigger.fill('F22')
                            confirm.click()
                            expect(change).to_have_css('border-top-style', 'solid')
                            full.click()
                            expected = 'F22::'+('' if family=='v1' else '{')+'\n    \n'+('return' if family=='v1' else '}')
                            self.assertEqual(field.input_value(), expected)
                            self.assertEqual(field.evaluate('e=>e.selectionStart'), expected.rindex('\n'))
                            page.locator('#hotkeyBodyView').click()
                            page.locator('#addHotkeyCancel').click()
                            add.click()
                            expect(trigger).to_have_value('')
                            expect(page.locator('#addHotkeyContext')).to_have_value('Global')
                            first = 'MsgBox, Trial' if family=='v1' else 'MsgBox("Trial")'
                            field.fill(first)
                            expect(save).to_be_disabled()
                            expect(full).to_be_enabled()
                            expect(page.locator('#copyHotkeySnippet')).to_be_disabled()
                            field.press('Control+Enter')
                            change.click()
                            expect(confirm).to_be_disabled()
                            page.locator('#hotkeyKey [data-target="j"]').click()
                            page.keyboard.press('Escape')
                            expect(change).to_be_focused()
                            expect(trigger).to_have_value('')
                            expect(field).to_have_value(first)
                            expect(save).to_be_disabled()
                            self.assertEqual(page.evaluate('requests.length'), 0)
                            change.click()
                            page.locator('#hotkeyMouse').click()
                            page.locator('#hotkeyKey [data-target="MButton"]').click()
                            confirm.click()
                            expect(trigger).to_have_value('MButton')
                            expect(save).to_be_enabled()
                            full.click()
                            expected = 'MButton::'+('' if family=='v1' else '{')+'\n    '+first+'\n'+('return' if family=='v1' else '}')
                            self.assertEqual(field.input_value(), expected)
                            page.locator('#addHotkeyCancel').click()
                            self.assertTrue(page.evaluate("selectedKey===null&&activeModifiers.has('Ctrl')&&allLayersToggle.checked"))
                            add.click()
                            expect(field).to_have_value('')
                            field.fill(first)
                            change.click()
                            trigger.fill('MButton')
                            confirm.click()
                            expect(change).to_be_hidden()
                            expect(field).to_be_focused()
                            self.assertEqual(field.input_value(), expected)
                            save.click()
                            wait_for_js_state(page, '()=>requests.length===1')
                            req = page.evaluate('requests[0]')
                            self.assertEqual(req['op'], 'add')
                            if family=='v1':
                                payload = req['payload']
                                code = gzip.decompress(base64.urlsafe_b64decode(payload+'='*(-len(payload)%4))).decode()
                            else:
                                code = req['code']
                            self.assertEqual(code, expected)
                            self.assertEqual(errors, [])
                            self.assertEqual(files(root), before)
                        finally:
                            page.close()
            finally:
                browser.close()

    def test_hotkey_body_views(self):
        """One editable draft across views, supported scopes and refusal paths."""
        import base64, gzip
        from contracts import seed_body_edits, named_hotkey_entry
        with sync_playwright() as pw:
            options = {'headless': True}
            if os.environ.get('AHKMAP_CHROMIUM'):
                options['executable_path'] = os.environ['AHKMAP_CHROMIUM']
            browser = pw.chromium.launch(**options)
            try:
                for family in ('v1', 'v2'):
                    with self.subTest(family=family), disposable(), simulated_ahk():
                        pid, root = project(family)
                        add_layouts(root)
                        cases = seed_body_edits(root, family)
                        html, data, _, _ = preview(pid)
                        before = files(root)
                        page = browser.new_page(viewport={'width': 1100, 'height': 820})
                        errors = []
                        page.on('pageerror', lambda e: errors.append(str(e)))
                        try:
                            page.set_content(html, wait_until='load')
                            page.evaluate("""() => {
                                window.draftRequests=[];
                                addEventListener('message',e=>{
                                    if(['hotkey-write','v2-file-hotkey-write'].includes(e.data?.action))
                                        draftRequests.push(e.data);
                                });
                            }""")
                            field = page.locator('#addHotkeyCode')
                            trigger = page.locator('#hotkeyTrigger')
                            body = page.locator('#hotkeyBodyView')
                            full = page.locator('#hotkeyFullView')
                            save = page.locator('#saveHotkeyEditor')
                            close = page.locator('#addHotkeyCancel')
                            change = page.locator('#hotkeyChange')
                            chooser = page.locator('#hotkeyChooser')
                            key = page.locator('#hotkeyKey')
                            confirm = page.locator('#hotkeyKeyApply')
                            modal = page.locator('#addHotkeyModal > .modalBox')

                            def set_code(value):
                                change.click()
                                expect(trigger).to_be_visible()
                                trigger.fill(value)
                                confirm.click()
                                expect(change).to_be_focused()

                            def geometry():
                                return [item.evaluate('e=>[e.getBoundingClientRect().top,e.offsetHeight]')
                                        for item in (modal, field, full)]

                            for rel, scoped in cases:
                                entry = named_hotkey_entry(data, rel, '^a')
                                page.evaluate("e=>{selectedKey='z';openEditHotkeyModal(e)}", entry)
                                expect(trigger).to_have_value('^a')
                                expect(page.locator('#addHotkeyName')).to_have_value('Body café')
                                expect(page.locator('#addHotkeyFile')).to_have_value(rel)
                                expect(page.locator('#addHotkeyFile')).to_be_disabled()
                                expect(page.locator('#addHotkeyContext')).to_be_disabled()
                                original = field.input_value()
                                self.assertEqual(original, '; Keep this comment\n\n'+('MsgBox, OK' if family=='v1' else 'MsgBox("}")'))
                                expect(change).to_be_visible()
                                expect(trigger).to_be_hidden()
                                expect(page.locator('#addHotkeyCodeHint')).to_be_hidden()
                                expect(page.locator('#hotkeyAlert')).to_be_hidden()
                                bounds = geometry()
                                change.click()
                                expect(page.locator('#hotkeyKeyboard')).to_be_focused()
                                key.locator('[data-target=b]').click()
                                expect(trigger).to_have_value('^b')
                                expect(save).to_be_disabled()
                                page.keyboard.press('Escape')
                                expect(chooser).to_be_hidden()
                                expect(change).to_be_focused()
                                expect(trigger).to_have_value('^a')
                                change.click()
                                expect(trigger).to_be_visible()
                                trigger.fill('+')
                                expect(confirm).to_be_enabled()
                                page.mouse.click(2, 2)
                                expect(chooser).to_be_hidden()
                                expect(trigger).to_have_value('^a')
                                change.click()
                                ctrl = key.locator('[data-target=LCtrl]')
                                expect(ctrl.locator('.shape')).to_have_css('fill', 'rgb(73, 41, 44)')
                                expect(ctrl.locator('text').first).to_have_css('fill', 'rgb(226, 175, 175)')
                                page.locator('#hotkeyModifiers .prefix').click()
                                page.mouse.move(2, 2)
                                expect(page.locator('#hotkeyModifiers .remove')).to_have_css('opacity', '0')
                                key.locator('[data-target=LShift]').click()
                                expect(trigger).to_have_value('^+a')
                                key.locator('[data-target=LShift]').click()
                                expect(trigger).to_have_value('^<+a')
                                page.locator('#hotkeyModifiers .hotkeyCap').last.hover()
                                page.locator('#hotkeyModifiers .remove').last.click()
                                expect(trigger).to_have_value('^a')
                                before_swap = chooser.bounding_box()
                                key.locator('[data-target="["]').click()
                                self.assertEqual(before_swap, chooser.bounding_box())
                                expect(trigger).to_have_value('^a')
                                page.locator('#hotkeyReplace').click()
                                expect(trigger).to_have_value('[ & a')
                                page.locator('#hotkeyModifiers .final').click()
                                key.locator('[data-target=j]').click()
                                expect(trigger).to_have_value('[ & j')
                                device_box = chooser.bounding_box()
                                self.assertEqual(key.locator('.incompatible title').count(), 0)
                                page.locator('#hotkeyMouse').click()
                                self.assertEqual(chooser.bounding_box(), device_box)
                                self.assertEqual(key.locator('.incompatible title').count(), 0)
                                key.locator('[data-target=MButton]').click()
                                expect(trigger).to_have_value('[ & MButton')
                                page.locator('#hotkeyKeyboard').click()
                                page.locator('#hotkeyModifiers .hotkeyCap').hover()
                                page.locator('#hotkeyModifiers .remove').click()
                                expect(page.locator('#hotkeyModifiers .final')).to_be_focused()
                                expect(page.locator('#hotkeyModifiers .add')).to_have_attribute('aria-pressed', 'false')
                                key.locator('[data-target="["]').click()
                                expect(trigger).to_have_value('[')
                                expect(page.locator('#hotkeyModifiers > button').first).to_have_text('+')
                                page.locator('#hotkeyModifiers .add').click()
                                expect(key.locator('[data-target=Space]')).to_be_disabled()
                                page.locator('#hotkeyMouse').click()
                                expect(key.locator('[data-target=LButton]')).to_be_disabled()
                                trigger.fill('LButton & j')
                                expect(confirm).to_be_disabled()
                                trigger.fill('[')
                                page.locator('#hotkeyKeyboard').click()
                                page.locator('#hotkeyModifiers .final').click()
                                expect(trigger).to_be_visible()
                                trigger.fill('')
                                expect(confirm).to_be_disabled()
                                trigger.fill('^^b')
                                expect(confirm).to_be_disabled()
                                trigger.press('Control+Enter')
                                expect(chooser).to_be_visible()
                                trigger.fill('<^>!q')
                                key.locator('[data-target=x]').click()
                                expect(trigger).to_have_value('<^>!x')
                                page.locator('#hotkeyModifiers .prefix').click()
                                expect(key.locator('[data-target=LCtrl]')).to_have_attribute('aria-disabled', 'true')
                                page.locator('#hotkeyKeyCancel').click()
                                expect(trigger).to_have_value('^a')
                                change.click()
                                key.locator('[data-target=b]').click()
                                confirm.click()
                                expect(save).to_be_enabled()
                                expect(trigger).to_have_value('^b')
                                expect(page.locator('#hotkeyPrefixes button')).to_have_text('Ctrl')
                                expect(change.locator('kbd')).to_have_text('B')
                                full.click()
                                self.assertEqual(geometry(), bounds)
                                expect(change).to_be_hidden()
                                expect(trigger).to_be_hidden()
                                expect(page.locator('#addHotkeyCodeHint')).to_be_hidden()
                                expect(field).to_be_focused()
                                expect(trigger).to_be_disabled()
                                expect(trigger).to_have_value('')
                                raw = entry['source_code']
                                if family=='v1':
                                    raw = raw.split('\n', 1)[1]
                                expected = raw.replace('^a::', '^b::', 1)
                                self.assertEqual(field.input_value(), expected)
                                field.fill(expected+'\n#Include other.ahk')
                                expect(body).to_be_disabled()
                                self.assertEqual(field.input_value(), expected+'\n#Include other.ahk')
                                field.fill(expected.replace('^b::', '#XButton1::', 1))
                                body.click()
                                expect(trigger).to_have_value('#XButton1')
                                expect(field).to_be_focused()
                                self.assertEqual(field.input_value(), original)
                                field.fill('MsgBox, '+('x'*20000) if family=='v1' else 'MsgBox("'+('中'*8000)+'")')
                                expect(save).to_be_disabled()
                                field.fill(original)
                                set_code('^b')
                                self.assertEqual(geometry(), bounds)
                                if scoped:
                                    field.press('Escape')
                                    expect(page.locator('#addHotkeyModal')).not_to_be_visible()
                                else:
                                    close.click()
                            rel = cases[0][0]
                            for key_name in ('^i','^j','^k','^m'):
                                entry = named_hotkey_entry(data, rel, key_name)
                                page.evaluate('e=>openEditHotkeyModal(e)',entry)
                                expect(trigger).to_have_value(key_name)
                                expect(change).to_be_visible()
                                original = field.input_value()
                                full.click()
                                self.assertEqual(field.input_value(), entry['source_code'])
                                if key_name=='^m':
                                    field.fill(entry['source_code']+'\n'+entry['source_code'])
                                    expect(body).to_be_disabled()
                                    field.fill(entry['source_code'])
                                body.click()
                                self.assertEqual(field.input_value(), original)
                                if family=='v1' and key_name=='^i':
                                    field.fill('MsgBox, First\nMsgBox, Second')
                                    expect(save).to_be_disabled()
                                    full.click()
                                    self.assertEqual(field.input_value(), '^i::MsgBox, First\nMsgBox, Second')
                                    field.fill(entry['source_code'])
                                    body.click()
                                if family=='v1' and key_name=='^j':
                                    field.fill('/*\n^b::\n*/\ndir := A_ScriptDir\nRun, %dir%')
                                    expect(save).to_be_enabled()
                                    full.click()
                                    self.assertEqual(field.input_value(),
                                        '^j::\n\t  /*\n\t  ^b::\n\t  */\n\t  dir := A_ScriptDir\n\t  Run, %dir%\nreturn')
                                    body.click()
                                if family=='v2' and key_name in ('^i','^j','^k'):
                                    expect(page.locator('#hotkeyAlert')).to_be_visible()
                                close.click()
                            page.evaluate("""()=>{setMapTab('keyboard');allLayersToggle.checked=false;
                                activeModifiers.clear();activeModifiers.add('Ctrl');openAddHotkeyModal('a')}""")
                            self.assertEqual(trigger.input_value().lower(), '^a')
                            self.assertEqual(field.input_value(), '')
                            set_code('^b')
                            field.fill('MsgBox, One' if family=='v1' else 'MsgBox("One")')
                            first = field.input_value()
                            field.press('End')
                            field.press('Enter')
                            field.press('Tab')
                            self.assertEqual(field.input_value(), first+'\n    ')
                            field.press_sequentially('Second')
                            field.press('Enter')
                            self.assertEqual(field.input_value(), first+'\n    Second\n    ')
                            field.fill(first)
                            page.evaluate("setGeneralSettings({language:'it-IT'})")
                            expect(body).to_have_text('Corpo')
                            expect(full).to_have_text('Sorgente')
                            bounds = geometry()
                            full.click()
                            self.assertEqual(geometry(), bounds)
                            expect(change).to_be_hidden()
                            self.assertEqual(field.input_value(), '^b::'+('' if family=='v1' else '{')+'\n    '+first+'\n'+('return' if family=='v1' else '}'))
                            close.click()
                            self.assertEqual(page.evaluate('draftRequests.length'), 0)
                            entry = named_hotkey_entry(data, rel, '^a')
                            page.evaluate('e=>openEditHotkeyModal(e)',entry)
                            expect(full).to_have_attribute('aria-pressed','true')
                            expect(change).to_be_hidden()
                            body.click()
                            change.click()
                            key.locator('[data-target=b]').click()
                            confirm.click()
                            expect(change).to_be_enabled()
                            change.press('Control+Enter')
                            wait_for_js_state(page,'()=>draftRequests.length===1')
                            packet = page.evaluate('draftRequests[0]')
                            req = packet['params']
                            self.assertEqual(req['op'], 'edit')
                            self.assertEqual(req['action_name'], 'Body café')
                            self.assertEqual(req['file'], rel)
                            if family=='v1':
                                payload = req['payload']
                                code = gzip.decompress(base64.urlsafe_b64decode(payload+'='*(-len(payload)%4))).decode()
                                self.assertEqual(req['source_hash'], entry['source_hash'])
                                self.assertEqual(code, entry['source_code'].split('\n',1)[1].replace('^a::','^b::',1))
                            else:
                                self.assertEqual(req['old_trigger'], '^a')
                                self.assertEqual(req['source_sha256'], entry['source_file_hash'])
                                self.assertEqual(req['code'], entry['source_code'].replace('^a::','^b::',1))
                            expect(trigger).to_be_disabled()
                            expect(change).to_be_disabled()
                            expect(full).to_be_disabled()
                            page.evaluate("""id=>window.postMessage({app:'AutoHotkeyMap',action:'hotkey-result',
                                request_id:id,ok:false,message:'Rejected draft'},'*')""", req['request_id'])
                            expect(change).to_be_enabled()
                            expect(trigger).to_be_enabled()
                            expect(trigger).to_have_value('^b')
                            expect(page.locator('#addHotkeyStatus')).to_contain_text('Rejected draft')
                            close.click()
                            self.assertEqual(files(root), before)
                            self.assertEqual(errors, [])
                        finally:
                            page.close()
            finally:
                browser.close()

    def test_win_hotkey_modal_payload(self):
        """The actual generated editor sends the native Win-prefixed label."""
        import base64, gzip
        from contracts import seed_named_hotkeys,named_hotkey_entry
        with sync_playwright() as pw:
            options={'headless':True}
            if os.environ.get('AHKMAP_CHROMIUM'):options['executable_path']=os.environ['AHKMAP_CHROMIUM']
            browser=pw.chromium.launch(**options)
            try:
                for family in ('v1','v2'):
                    with self.subTest(family=family),disposable(),simulated_ahk():
                        pid,root=project(family);add_layouts(root);cases=seed_named_hotkeys(root,family)
                        html,data,_,_=preview(pid);before=files(root)
                        for index,(rel,trigger,name) in enumerate(cases):
                            page=browser.new_page(viewport={'width':1360,'height':1000})
                            errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
                            try:
                                page.set_content(html,wait_until='load')
                                entry=named_hotkey_entry(data,rel,trigger)
                                page.evaluate("entry=>{renderDetail([entry],entry.key);window.winRequests=[];addEventListener('message',e=>{if(['hotkey-write','v2-file-hotkey-write'].includes(e.data?.action))winRequests.push(e.data)})}",entry)
                                page.locator('#detail .hotkeyEditButton').click()
                                if page.locator('#hotkeyFullView').is_enabled():
                                    page.locator('#hotkeyFullView').click()
                                field=page.locator('#addHotkeyCode');win='#^p' if index==0 else '#XButton1'
                                field.fill(field.input_value().replace(trigger+'::',win+'::',1))
                                page.locator('#saveHotkeyEditor').click()
                                wait_for_js_state(page,'()=>winRequests.length===1')
                                req=page.evaluate('winRequests[0].params')
                                if family=='v1':
                                    payload=req['payload'];code=gzip.decompress(base64.urlsafe_b64decode(payload+'='*(-len(payload)%4))).decode()
                                else:code=req['code']
                                self.assertIn(win+'::',code);self.assertEqual(req['action_name'],name);self.assertEqual(errors,[])
                            finally:page.close()
                        self.assertEqual(files(root),before)
                        print(f'Win modal payload {family}: PASS',flush=True)
            finally:browser.close()

    def test_live_named_hotkey_bridge(self):
        """Actual shell forwarding, authenticated edit and reload."""
        from contracts import seed_named_hotkeys,named_hotkey_entry
        from core import v2_file_hotkeys
        with sync_playwright() as pw:
            options={'headless':True}
            if os.environ.get('AHKMAP_CHROMIUM'):options['executable_path']=os.environ['AHKMAP_CHROMIUM']
            browser=pw.chromium.launch(**options)
            try:
                for family in ('v1','v2'):
                    with self.subTest(family=family),live_shell(family) as fixture,patch.object(v2_file_hotkeys,'validate_v2_staged_main',return_value=None):
                        pid,root,_,other_root,_,url=fixture
                        cases=seed_named_hotkeys(root,family);other_before=files(other_root)
                        page=browser.new_page(viewport={'width':1360,'height':1000});errors=[]
                        page.set_default_timeout(20000)
                        page.on('pageerror',lambda e:errors.append(str(e)))
                        try:
                            page.goto(url)
                            expect(page.locator('#preview-project')).to_be_visible(timeout=30000)
                            iframe=page.locator('#preview-frame');observe_frame_loads(iframe)
                            def is_preview(r):return r.request.is_navigation_request() and '/project-preview/'+pid in r.url
                            count=frame_load_count(iframe)
                            with page.expect_response(is_preview,timeout=90000):page.locator('#preview-project').click()
                            frame=wait_for_frame_load(iframe,count)
                            expect(page.locator('#map-loading')).not_to_be_visible(timeout=90000)
                            for rel,trigger,name in cases:
                                entry=named_hotkey_entry(frame.evaluate('DATA'),rel,trigger)
                                frame.evaluate('entry=>renderDetail([entry],entry.key)',entry)
                                frame.locator('#detail .hotkeyEditButton').click()
                                expect(frame.locator('#addHotkeyName')).to_have_value(name)
                                code=frame.locator('#addHotkeyCode').input_value()
                                frame.locator('#addHotkeyCode').fill(code.replace('Original','Updated'))
                                mark_preview_document(frame);count=frame_load_count(iframe)
                                with page.expect_response(lambda r:r.request.method=='POST' and r.url.endswith(('/projects/hotkey-write','/projects/v2-file-hotkey-write')),timeout=90000) as saved, page.expect_response(is_preview,timeout=90000):
                                    frame.locator('#saveHotkeyEditor').click()
                                self.assertEqual(saved.value.status,200)
                                self.assertEqual(saved.value.request.post_data_json['action_name'],name)
                                frame=wait_for_frame_load(iframe,count);assert_preview_document_replaced(frame)
                                expect(page.locator('#map-loading')).not_to_be_visible(timeout=90000)
                                updated=named_hotkey_entry(frame.evaluate('DATA'),rel,trigger)
                                self.assertEqual(updated.get('action_name') or updated.get('e3_name'),name)
                                self.assertIn(('; '+name).encode(),(root/rel).read_bytes())
                                self.assertIn(b'Updated',(root/rel).read_bytes())
                            self.assertEqual(errors,[]);self.assertEqual(files(other_root),other_before)
                        finally:page.close()
            finally:browser.close()

    def test_live_native_remap_bridge(self):
        """Real shell, sandboxed preview, HTTP handler and source transaction."""
        from core import v2_file_hotkeys
        with sync_playwright() as pw:
            options = {'headless': True}
            if os.environ.get('AHKMAP_CHROMIUM'):
                options['executable_path'] = os.environ['AHKMAP_CHROMIUM']
            browser = pw.chromium.launch(**options)
            try:
                for family in ('v1', 'v2'):
                    # The v2 file writer imports the validator directly; the
                    # existing simulated_ahk fixture patches only its module.
                    with self.subTest(family=family), live_shell(family) as fixture, patch.object(v2_file_hotkeys, 'validate_v2_staged_main', return_value=None):
                        pid, root, other_id, other_root, _, url = fixture
                        # A real, included and editable static mouse hotkey.
                        hotkey_source=root/'AHK/Hotkeys/DeleteMouse.ahk'
                        hotkey_source.write_bytes(b'MButton::MsgBox, Example\n' if family=='v1' else b'MButton::{\n    MsgBox("Example")\n}\n')
                        main=root/rem.MAIN
                        main.write_bytes(main.read_bytes()+b'\n#Include %A_ScriptDir%\\Hotkeys\\DeleteMouse.ahk\n')
                        other_before = files(other_root)
                        page = browser.new_page(viewport={'width': 1360, 'height': 1000})
                        page.set_default_timeout(20000)
                        writes, errors = [], []
                        endpoint = 'projects/native-remap-write'

                        def is_write(request):
                            return request.method == 'POST' and request.url.endswith('/' + endpoint)

                        def observe(request):
                            if is_write(request):
                                writes.append(request.post_data_json)

                        page.on('request', observe)
                        page.on('pageerror', lambda error: errors.append(str(error)))
                        try:
                            page.goto(url)
                            expect(page.locator('#preview-project')).to_be_visible(timeout=30000)
                            iframe = page.locator('#preview-frame')
                            expect(iframe).to_have_attribute('sandbox', 'allow-scripts')
                            observe_frame_loads(iframe)

                            def is_preview(response):
                                return (response.request.is_navigation_request() and
                                        '/project-preview/' + pid in response.url)

                            def assert_preview_policy(response):
                                self.assertEqual(response.status, 200)
                                policy = response.headers['content-security-policy']
                                self.assertIn('sandbox allow-scripts;', policy)
                                self.assertIn("connect-src 'none'", policy)
                                self.assertNotIn('allow-same-origin', policy)
                                self.assertNotIn("'unsafe-eval'", policy)

                            # A response alone does not establish that the new
                            # document has committed or finished initialization.
                            # Observe the same DOM load event used by the shell,
                            # then reacquire the sandboxed document.
                            previous_loads = frame_load_count(iframe)
                            with page.expect_response(is_preview, timeout=90000) as rendered:
                                page.locator('#preview-project').click()
                            assert_preview_policy(rendered.value)
                            frame = wait_for_frame_load(iframe, previous_loads)
                            expect(page.locator('#map-loading')).not_to_be_visible(timeout=90000)
                            self.assertTrue(frame.evaluate("() => typeof DATA !== 'undefined' && !!DATA.native_remap_state"))
                            self.assertEqual(frame.evaluate('self.origin'), 'null')
                            self.assertTrue(frame.evaluate("""async (url)=>{
                                let denied=false;
                                try{void parent.document.body}catch(e){denied=e.name==='SecurityError'}
                                try{await fetch(url+'status.json');return false}catch(e){return denied}
                            }""", url))
                            request = remap_request(frame.evaluate('DATA'), 'F14')
                            before = files(root)
                            # Genuine postMessage senders, never synthetic MessageEvents.
                            page.evaluate("""()=>{window.bridgeMessages=[];
                                addEventListener('message',e=>{
                                  if(e.data?.test_probe)bridgeMessages.push(e.data.test_probe);
                                });
                            }""")
                            packet = {'app': 'AutoHotkeyMap', 'action': 'native-remap-write',
                                      'params': dict(request, request_id='wrong-source'), 'test_probe': 'wrong-source'}
                            page.evaluate('(packet)=>window.postMessage(packet,"*")', packet)
                            wait_for_js_state(page, "() => bridgeMessages.includes('wrong-source')")
                            for name, changes in (('wrong-app', {'app': 'OtherApp'}),
                                                  ('bad-id', {'params': dict(request, request_id='invalid id')})):
                                probe = dict(packet, **changes, test_probe=name)
                                frame.evaluate('(packet)=>parent.postMessage(packet,"*")', probe)
                                wait_for_js_state(page, '(name) => bridgeMessages.includes(name)', arg=name)
                            # Exercise the guard itself, not the quiet-refresh transition.
                            iframe.evaluate('(el)=>el.inert=true')
                            frame.evaluate('(packet)=>parent.postMessage(packet,"*")', dict(packet, test_probe='inert'))
                            wait_for_js_state(page, "() => bridgeMessages.includes('inert')")
                            iframe.evaluate('(el)=>el.inert=false')
                            self.assertEqual(writes, [])
                            self.assertEqual(files(root), before)

                            frame.evaluate("setMapTab('keyboard');openVirtualInputModal(DATA.keyboard_layout.keys.find(k=>k.physical_id==='End'))")
                            frame.locator('#nativeRemapLayoutOnly').check()
                            frame.locator('#nativeRemapFKeys').select_option('F14')
                            frame.locator('#virtualInputAcknowledged').check()
                            expect(frame.locator('#virtualInputSave')).to_be_enabled()
                            # Native remaps reload their current URL, so src need not
                            # change. A marker on the old Document must disappear.
                            self.assertFalse(frame.evaluate("() => DATA.native_remap_state.rows.some(r => r.target === 'F14')"))
                            mark_preview_document(frame)
                            previous_loads = frame_load_count(iframe)
                            with page.expect_response(lambda r: is_write(r.request), timeout=90000) as saved, \
                                 page.expect_response(is_preview, timeout=90000) as reloaded:
                                frame.locator('#virtualInputSave').click()
                            self.assertEqual(saved.value.status, 200)
                            self.assertTrue(saved.value.json()['ok'])
                            assert_preview_policy(reloaded.value)
                            frame = wait_for_frame_load(iframe, previous_loads)
                            expect(page.locator('#map-loading')).not_to_be_visible(timeout=90000)
                            assert_preview_document_replaced(frame)
                            expect(iframe).to_have_attribute('sandbox', 'allow-scripts')
                            self.assertEqual(frame.evaluate('self.origin'), 'null')
                            self.assertTrue(frame.evaluate("() => typeof DATA !== 'undefined' && DATA.native_remap_state.rows.some(r => r.target === 'F14')"),
                                            'Reloaded preview does not contain the committed F14 remap')
                            self.assertEqual(writes, [dict(request, id=pid)])
                            after = assert_remap_commit(self, root, family, before)
                            self.assertEqual(files(other_root), other_before)

                            frame.evaluate("""()=>{window.bridgeReplies=[];
                                addEventListener('message',e=>{
                                  if(e.source===parent&&e.data?.action==='native-remap-result')bridgeReplies.push(e.data);
                                });
                            }""")
                            stale = {'app': 'AutoHotkeyMap', 'action': 'native-remap-write',
                                     'params': dict(request, request_id='stale-probe', id=other_id)}
                            with page.expect_response(lambda r: is_write(r.request), timeout=90000) as refused:
                                frame.evaluate('(packet)=>parent.postMessage(packet,"*")', stale)
                            self.assertEqual(refused.value.status, 400)
                            self.assertIn('source changed', refused.value.json()['error'].lower())
                            wait_for_js_state(frame, "() => bridgeReplies.some(r => r.request_id === 'stale-probe' && r.ok === false)")
                            self.assertEqual(writes, [dict(request, id=pid)] * 2)
                            self.assertEqual(files(root), after)
                            self.assertEqual(files(other_root), other_before)
                            self.assertEqual(errors, [])
                            activity=json.loads((root/'.map/last_modified.json').read_text('utf-8'))
                            # A keyboard remap left a tab-restoration hint on the
                            # old shell. Deletion in Mouse must not reuse it.
                            frame.evaluate("setMapTab('mouse')")
                            frame.locator('#mouseGrid .mouseName').get_by_text('MButton',exact=True).click()
                            expect(frame.locator('#detail .hotkeyDeleteButton')).to_have_count(1)
                            frame.locator('#detail .hotkeyDeleteButton').click()
                            mark_preview_document(frame);previous_loads=frame_load_count(iframe)
                            def is_delete(response):
                                return response.request.method=='POST' and response.url.endswith(('/projects/hotkey-write','/projects/v2-static-hotkey-write','/projects/v2-file-hotkey-write'))
                            with page.expect_response(is_delete,timeout=90000) as deleted, \
                                 page.expect_response(is_preview,timeout=90000) as reloaded:
                                frame.locator('#hotkeyDeleteConfirm').click()
                            self.assertEqual(deleted.value.status,200);self.assertTrue(deleted.value.json()['ok'])
                            assert_preview_policy(reloaded.value)
                            frame=wait_for_frame_load(iframe,previous_loads);assert_preview_document_replaced(frame)
                            wait_for_js_state(frame,"()=>currentMapTab==='mouse'")
                            self.assertNotIn(b'MButton::',hotkey_source.read_bytes())
                            self.assertFalse(frame.evaluate("()=>DATA.entries.some(e=>e.source?.endsWith('DeleteMouse.ahk')&&e.kind==='hotkey')"))
                            self.assertEqual(files(other_root),other_before)
                            after=files(root);activity=json.loads((root/'.map/last_modified.json').read_text('utf-8'))
                            # Same authenticated bridge with mouse-specific identity.
                            frame.evaluate("setMapTab('mouse')")
                            frame.locator('#mouseGrid .mouseName').filter(has_text='RButton').click()
                            frame.locator('#openVirtualInput').click()
                            frame.locator('#nativeRemapLayoutOnly').check()
                            frame.locator('#nativeRemapFKeys').select_option('F15')
                            frame.locator('#virtualInputAcknowledged').check()
                            mouse_req=mouse_request(frame.evaluate('DATA'),'F15')
                            mark_preview_document(frame);previous_loads=frame_load_count(iframe)
                            with page.expect_response(lambda r:is_write(r.request),timeout=90000) as saved, \
                                 page.expect_response(is_preview,timeout=90000) as reloaded:
                                frame.locator('#virtualInputSave').click()
                            self.assertEqual(saved.value.status,200);self.assertTrue(saved.value.json()['ok'])
                            assert_preview_policy(reloaded.value)
                            frame=wait_for_frame_load(iframe,previous_loads);assert_preview_document_replaced(frame)
                            expect(page.locator('#map-loading')).not_to_be_visible(timeout=90000)
                            self.assertEqual(writes[-1],dict(mouse_req,id=pid))
                            self.assertEqual(rem.parse((root/rem.SOURCE).read_bytes(),family),[
                                dict(physical='End',source='End',target='F14',keyboard_id='Laptop'),
                                dict(device='mouse',physical='rbutton',source='RButton',target='F15',mouse_id='Mouse')])
                            wait_for_js_state(frame,"()=>currentMapTab==='mouse'")
                            expect(frame.locator('#mouseGrid .mouseNativeRemapBadge')).to_have_text('→ F15')
                            frame.locator('#mouseGrid .mouseName').filter(has_text='RButton').click()
                            frame.locator('#openVirtualInput').click()
                            expect(frame.locator('#virtualInputRemove')).to_be_visible()
                            mark_preview_document(frame);previous_loads=frame_load_count(iframe)
                            with page.expect_response(lambda r:is_write(r.request),timeout=90000) as removed, \
                                 page.expect_response(is_preview,timeout=90000) as reloaded:
                                frame.locator('#virtualInputRemove').click()
                            self.assertEqual(removed.value.status,200);self.assertTrue(removed.value.json()['ok'])
                            assert_preview_policy(reloaded.value)
                            frame=wait_for_frame_load(iframe,previous_loads);assert_preview_document_replaced(frame)
                            wait_for_js_state(frame,"()=>currentMapTab==='mouse'")
                            assert_restored_project(self,root,after,activity,pid)
                            self.assertEqual(files(other_root),other_before)
                            self.assertEqual(errors,[])
                            print(f'Live native remap bridge {family}: keyboard and mouse write/reload/restore, stale ACK, sender/app/id/inert guards and opaque origin PASS', flush=True)
                        finally:
                            page.close()
            finally:
                browser.close()

    def _context_picker_v2(self, live):
        """Use a real v2 include region plus a remap appended by its writer.

        In generated-document mode relay the real HTTP result explicitly;
        live mode uses the actual authenticated shell and sandboxed iframe.
        Only OS window enumeration and native AHK validation are simulated.
        """
        from unittest.mock import patch
        from urllib.request import Request, urlopen
        from core import project_context_operations as contexts, v2_include_operations as includes
        apps=[{'exe':'first.exe','name':'First','titles':['First window'],
               'icon':contexts._icon_png(bytes(4096), bytes(4096))},
              {'exe':'second.exe','name':'Second','titles':[], 'icon':'https://invalid.example/icon.png'}]
        with sync_playwright() as pw, live_shell('v2') as fixture, patch.object(contexts,'_enumerate_window_apps',return_value=apps), patch.object(includes,'validate_v2_staged_main',return_value=None):
            pid,root,_,other_root,origin,url=fixture
            inventory=contexts.list_context_apps(pid)
            contexts.create_context(pid,exe='first.exe',name='First',main_hash=inventory['main_hash'],acknowledged=True)
            _,data,_,_=preview(pid)
            rem.write(pid,remap_request(data,'F14'),interpreter=None)
            before=files(root);other_before=files(other_root)
            options={'headless':True}
            if os.environ.get('AHKMAP_CHROMIUM'):options['executable_path']=os.environ['AHKMAP_CHROMIUM']
            browser=pw.chromium.launch(**options)
            try:
                page=browser.new_page(viewport={'width':1360,'height':1000})
                errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
                if live:
                    page.goto(url)
                    expect(page.locator('#preview-project')).to_be_visible(timeout=30000)
                    iframe=page.locator('#preview-frame');observe_frame_loads(iframe)
                    previous=frame_load_count(iframe)
                    with page.expect_response(lambda r:r.request.is_navigation_request() and '/project-preview/'+pid in r.url,timeout=90000) as rendered:
                        page.locator('#preview-project').click()
                    self.assertEqual(rendered.value.status,200)
                    frame=wait_for_frame_load(iframe,previous)
                    expect(page.locator('#map-loading')).not_to_be_visible(timeout=90000)
                    expect(iframe).to_have_attribute('sandbox','allow-scripts')
                else:
                    html,_,_,_=preview(pid)
                    page.set_content(html,wait_until='load');frame=page
                    frame.evaluate("window.contextProbe=[];addEventListener('message',e=>{if(e.data?.action==='context-apps-request')window.contextProbe.push(e.data)})")
                def open_and_check(control):
                    if live:
                        with page.expect_response(lambda r:r.request.method=='POST' and r.url.endswith('/projects/context-apps'),timeout=30000) as listed:
                            control()
                        self.assertEqual(listed.value.status,200)
                        self.assertTrue(listed.value.json()['ok'])
                    else:
                        count=frame.evaluate('window.contextProbe.length');control()
                        wait_for_js_state(frame,'n=>window.contextProbe.length===n+1',arg=count)
                        packet=frame.evaluate('window.contextProbe.at(-1)')
                        request=Request(url+'projects/context-apps',data=json.dumps({'id':pid}).encode(),headers={'Origin':origin,'X-AHKMap-Control':'close','Content-Type':'application/json'})
                        with urlopen(request,timeout=30) as response:
                            result=json.load(response);self.assertTrue(result['ok'])
                        reply=dict(app='AutoHotkeyMap',action='context-apps-result',request_id=packet['request_id'],ok=True,apps=result['project']['apps'],main_hash=result['project']['main_hash'],message='')
                        frame.evaluate('(reply)=>window.postMessage(reply,"*")',reply)
                    expect(frame.locator('#contextModal')).to_be_visible()
                    expect(frame.locator('.contextAppItem[data-exe="first.exe"]')).to_be_visible(timeout=10000)
                    expect(frame.locator('.contextAppItem[data-exe="second.exe"]')).to_be_visible()
                    image=frame.locator('.contextAppItem[data-exe="first.exe"] img')
                    expect(image).to_have_js_property('naturalWidth',32)
                    expect(frame.locator('.contextAppItem[data-exe="second.exe"] img')).to_have_count(0)
                    for item in frame.locator('.contextAppItem').all():
                        delta=item.evaluate("""el=>{
                          const a=el.getBoundingClientRect();
                          const b=el.querySelector('.contextAppIcon').getBoundingClientRect();
                          return Math.abs(a.top+a.height/2-b.top-b.height/2);
                        }""")
                        self.assertLessEqual(delta,1)
                    expect(frame.locator('#refreshContextApps')).to_be_enabled()
                    self.assertEqual(frame.evaluate("contextAppsState.find(a=>a.exe==='first.exe').existing_files"),['AHK/Apps/First.ahk'])
                open_and_check(lambda:frame.locator('#contextSelect').select_option('__new_context__'))
                frame.locator('#contextModalClose').click()
                frame.evaluate("setMapTab('keyboard');activeModifiers.clear();openAddHotkeyModal('p')")
                frame.locator('#addHotkeyFile').select_option('__new__')
                open_and_check(lambda:frame.locator('#addHotkeyNewContext').select_option('__add_context__'))
                frame.locator('.contextAppItem[data-exe="second.exe"]').click()
                frame.locator('#hotkeyContextUseButton').click()
                expect(frame.locator('#contextModal')).to_be_hidden()
                expect(frame.locator('#addHotkeyModal')).to_be_visible()
                expect(frame.locator('#addHotkeyNewContext')).to_have_value('@app:second.exe')
                frame.locator('#addHotkeyCancel').click()
                self.assertEqual(files(root),before);self.assertEqual(files(other_root),other_before)
                self.assertEqual(errors,[])
                print(f'Context picker v2 (live={live}): both entry points PASS',flush=True)
            finally:browser.close()

    def test_context_picker_with_http_inventory(self):
        self._context_picker_v2(live=False)

    def test_live_context_picker_v2(self):
        self._context_picker_v2(live=True)

    def test_mouse_native_remap_controls(self):
        """Generated document: guards, picker, request and persisted badge, not live transport."""
        with sync_playwright() as pw:
            options={'headless':True}
            if os.environ.get('AHKMAP_CHROMIUM'):options['executable_path']=os.environ['AHKMAP_CHROMIUM']
            browser=pw.chromium.launch(**options)
            try:
                for family in ('v1','v2'):
                    with self.subTest(family=family),disposable(),simulated_ahk():
                        pid,root=project(family);add_layouts(root);extend_mouse_fixture(root)
                        html,data,_,_=preview(pid);before=files(root)
                        page=browser.new_page(viewport={'width':1360,'height':1000});errors=[]
                        page.on('pageerror',lambda error:errors.append(str(error)))
                        try:
                            page.set_content(html,wait_until='load')
                            page.evaluate("setGeneralSettings({language:'it-IT'});setMapTab('keyboard')")
                            page.evaluate("openVirtualInputModal(DATA.keyboard_layout.keys.find(k=>k.physical_id==='F1'))")
                            expect(page.locator('#nativeRemapPickCaption')).to_have_text('Pulsanti tastiera')
                            expect(page.locator('label[for="nativeRemapMouseTarget"]')).to_have_text('Pulsanti mouse')
                            page.locator('#nativeRemapMousePick').click()
                            page.locator('#nativeRemapMouseGrid g[data-target="XButton2"]').click()
                            page.locator('#nativeRemapMousePickerConfirm').click()
                            expect(page.locator('#nativeRemapMouseTarget')).to_have_value('XButton2')
                            expect(page.locator('#nativeRemapMouseTargetLabel')).to_have_text('XButton2')
                            page.locator('#nativeRemapFKeys').select_option('F15')
                            expect(page.locator('#nativeRemapMouseTarget')).to_have_value('')
                            expect(page.locator('#nativeRemapMouseTargetLabel')).to_have_text('')
                            # Escape cancels only the visible dialog; drafts in
                            # nested pickers are not committed on cancellation.
                            page.locator('#nativeRemapPick').click()
                            page.keyboard.press('Escape')
                            expect(page.locator('#nativeRemapPickerModal')).to_be_hidden()
                            expect(page.locator('#virtualInputModal')).to_be_visible()
                            expect(page.locator('#nativeRemapFKeys')).to_have_value('F15')
                            page.locator('#nativeRemapMousePick').click()
                            page.locator('#nativeRemapMouseGrid g[data-target="XButton2"]').click()
                            page.keyboard.press('Escape')
                            expect(page.locator('#nativeRemapMousePickerModal')).to_be_hidden()
                            expect(page.locator('#virtualInputModal')).to_be_visible()
                            expect(page.locator('#nativeRemapFKeys')).to_have_value('F15')
                            page.keyboard.press('Escape')
                            expect(page.locator('#virtualInputModal')).to_be_hidden()
                            self.assertIsNone(page.evaluate('virtualInputItem'))
                            self.assertEqual(files(root),before)
                            page.evaluate("setMapTab('mouse')")
                            for loc in sorted((ROOT/'app/localization').glob('*.json')):
                                catalog=json.loads(loc.read_text('utf-8'))
                                page.evaluate('(loc)=>setGeneralSettings({language:loc})',loc.stem)
                                for text,reason in [('LButton','primary'),('Wheel ↑','wheel')]:
                                    page.locator('#mouseGrid .mouseName').get_by_text(text,exact=True).click()
                                    expect(page.locator('#detail button[disabled][title]').and_(page.get_by_role('button',name=catalog['ui.virtual_input.reassign'],exact=True))).to_have_attribute('title',catalog['ui.native_remap.source_disabled.'+reason])
                                    page.locator('#mouseGrid .mouseName').get_by_text(text,exact=True).click()
                            for text in ('RButton','MButton','Back','Forward'):
                                page.locator('#mouseGrid .mouseName').get_by_text(text,exact=True).click()
                                expect(page.locator('#openVirtualInput')).to_be_enabled()
                                page.locator('#mouseGrid .mouseName').get_by_text(text,exact=True).click()
                            page.locator('#mouseGrid .mouseName').get_by_text('RButton',exact=True).click()
                            page.locator('#openVirtualInput').click()
                            expect(page.locator('#nativeRemapMouseTargetRow')).to_be_visible()
                            page.keyboard.press('Escape')
                            expect(page.locator('#virtualInputModal')).to_be_hidden()
                            expect(page.locator('#openVirtualInput')).to_be_enabled()
                            page.locator('#openVirtualInput').click()
                            flag=page.locator('#nativeRemapLayoutOnly');flag.check()
                            expect(page.locator('#nativeRemapMouseTarget option[value="LButton"]')).to_be_disabled()
                            page.locator('#nativeRemapFKeys').select_option('F15')
                            page.locator('#nativeRemapMousePick').click()
                            expect(page.locator('#nativeRemapMouseGrid g[data-target="LButton"]')).to_be_disabled()
                            expect(page.locator('#nativeRemapMouseGrid g[data-target="WheelUp"]')).to_be_disabled()
                            expect(page.locator('#nativeRemapMouseGrid g[data-target="XButton1"] text')).to_have_text('XButton1')
                            grid=page.locator('#nativeRemapMouseGrid')
                            expect(grid.locator('g[data-target="RButton"]')).to_have_attribute('data-status','neutral')
                            expect(grid.locator('g[data-target="MButton"] rect')).to_have_css('fill','rgb(35, 65, 63)')
                            expect(grid.locator('g[data-target="LButton"] rect')).to_have_css('fill','rgb(73, 41, 44)')
                            expect(grid.locator('g[data-target="RButton"] rect')).to_have_css('fill','rgb(28, 41, 53)')
                            expect(page.locator('#nativeRemapMousePickerRoute')).to_be_visible()
                            expect(page.locator('#nativeRemapMousePickerModal input[type=checkbox]')).to_have_count(0)
                            grid.locator('g[data-target="MButton"]').click()
                            expect(grid.locator('g[data-target="MButton"] rect')).to_have_css('fill','rgb(70, 56, 95)')
                            expect(page.locator('#nativeRemapMousePickerRoute .visualLayerChip').last).to_have_text('MButton')
                            page.locator('#nativeRemapMousePickerConfirm').click()
                            self.assertEqual(page.locator('#nativeRemapMouseTargetLabel').evaluate('el=>getComputedStyle(el).fontSize'),page.locator('#nativeRemapTargetLabel').evaluate('el=>getComputedStyle(el).fontSize'))
                            expect(page.locator('#nativeRemapFKeys')).to_have_value('')
                            expect(page.locator('#nativeRemapTargetLabel')).to_have_text('')
                            expect(page.locator('#nativeRemapMouseTarget')).to_have_value('MButton')
                            page.locator('#nativeRemapFKeys').select_option('F15')
                            expect(page.locator('#nativeRemapMouseTarget')).to_have_value('')
                            expect(page.locator('#nativeRemapMouseTargetLabel')).to_have_text('')
                            page.locator('#nativeRemapMouseTarget').select_option('MButton')
                            page.locator('#virtualInputAcknowledged').check()
                            expect(page.locator('#virtualInputSave')).to_be_enabled()
                            page.evaluate("window.testWrites=[];addEventListener('message',e=>{if(e.data?.action==='native-remap-write')testWrites.push(e.data.params)})")
                            page.locator('#virtualInputSave').click()
                            wait_for_js_state(page,'()=>testWrites.length===1')
                            page.keyboard.press('Escape')
                            expect(page.locator('#virtualInputModal')).to_be_visible()
                            self.assertTrue(page.evaluate('virtualInputBusy'))
                            self.assertEqual(page.evaluate('testWrites.length'),1)
                            params=page.evaluate('testWrites[0]');params.pop('request_id')
                            self.assertEqual(params,mouse_request(data,'MButton'))
                            self.assertEqual(files(root),before)
                            rem.write(pid,params,interpreter=Path('mock'))
                            html,after_data,_,_=preview(pid)
                            self.assertEqual(after_data['native_remap_state']['mouse']['active_rows'][0]['native_target'],'MButton')
                            # set_content on the old Window would redeclare classic-script globals.
                            page.close();page=browser.new_page(viewport={'width':1360,'height':1000})
                            page.on('pageerror',lambda error:errors.append(str(error)))
                            page.set_content(html,wait_until='load');page.evaluate("setMapTab('mouse')")
                            expect(page.locator('#mouseGrid .mouseNativeRemapBadge')).to_have_text('→ MButton')
                            page.locator('#mouseGrid .mouseName').get_by_text('RButton',exact=True).click()
                            page.locator('#openVirtualInput').click()
                            expect(page.locator('#nativeRemapMouseTarget')).to_have_value('MButton')
                            expect(page.locator('#virtualInputRemove')).to_be_visible()
                            self.assertEqual(errors,[])
                        finally:page.close()
            finally:browser.close()

    def test_mouse_visual_layer_controls(self):
        from core.visual_layers import write_visual_layer
        with sync_playwright() as pw:
            options={'headless':True}
            if os.environ.get('AHKMAP_CHROMIUM'):options['executable_path']=os.environ['AHKMAP_CHROMIUM']
            browser=pw.chromium.launch(**options)
            try:
                for family in ('v1','v2'):
                    with self.subTest(family=family),disposable(),simulated_ahk():
                        pid,root=project(family);add_layouts(root);extend_mouse_fixture(root)
                        _,data,_,_=preview(pid);rem.write(pid,mouse_request(data,'F13'),interpreter=Path('mock'))
                        html,_,_,_=preview(pid);before=files(root)
                        page=browser.new_page(viewport={'width':1360,'height':1000});errors=[]
                        page.on('pageerror',lambda error:errors.append(str(error)))
                        try:
                            page.set_content(html,wait_until='load')
                            page.evaluate("setGeneralSettings({language:'it-IT'});setMapTab('keyboard');window.layerWrites=[];addEventListener('message',e=>{if(e.data?.action==='visual-layer-write')layerWrites.push(e.data.params)})")
                            klabel=page.locator('#visualLayerSourceLabel');mlabel=page.locator('#visualLayerMouseSourceLabel')
                            # Empty manager form shows both localized prompts.
                            page.locator('#layerManagerButton').click()
                            page.locator('#layerManagerAddTrigger').click()
                            expect(klabel).to_have_text('Seleziona un pulsante tastiera...')
                            expect(mlabel).to_have_text('Seleziona un pulsante mouse...')
                            page.locator('#visualLayerPick').click()
                            page.locator('#visualLayerPickerKeyboard g[data-status="available"][data-input="Y"]').click()
                            expect(klabel).to_have_text('Y');expect(mlabel).to_have_text('')
                            page.locator('#visualLayerMousePick').click()
                            page.locator('#visualLayerPickerMouse g[data-target="RButton"]').click()
                            expect(klabel).to_have_text('');expect(mlabel).to_have_text('RButton')
                            page.locator('#visualLayerPick').click()
                            page.locator('#visualLayerPickerCancel').click()
                            expect(klabel).to_have_text('');expect(mlabel).to_have_text('RButton')
                            page.locator('#visualLayerPick').click()
                            page.locator('#visualLayerPickerKeyboard g[data-status="available"][data-input="Y"]').click()
                            expect(klabel).to_have_text('Y');expect(mlabel).to_have_text('')
                            page.locator('#visualLayerCancel').click()
                            page.locator('#layerManagerClose').click()
                            # A detail-origin form is preselected and must clear
                            # the inactive device label, not show a placeholder.
                            page.evaluate("setMapTab('keyboard');selectedKey='Y';rerender()")
                            page.locator('#detailCreateLayer').click()
                            expect(klabel).to_have_text('Y');expect(mlabel).to_have_text('')
                            page.locator('#visualLayerCancel').click()
                            page.evaluate("setMapTab('mouse')")
                            page.locator('#mouseGrid .mouseName').get_by_text('RButton',exact=True).click()
                            expect(page.locator('#detailCreateLayer')).to_be_enabled()
                            page.locator('#detailCreateLayer').click()
                            expect(klabel).to_have_text('');expect(mlabel).to_have_text('RButton')
                            page.locator('#visualLayerName').fill('Navigation')
                            page.locator('#visualLayerPick').click()
                            expect(page.locator('#visualLayerPickerKeyboard')).to_be_visible()
                            expect(page.locator('#visualLayerPickerMouse')).to_be_hidden()
                            frame=page.locator('#visualLayerPickerModal .newLayerKeyScroll')
                            keyboard_box=frame.bounding_box()
                            expect(page.locator('#visualLayerMouseChoices')).to_have_count(0)
                            page.locator('#visualLayerPickerCancel').click()
                            page.locator('#visualLayerMousePick').click()
                            expect(page.locator('#visualLayerPickerKeyboard')).to_be_hidden()
                            grid=page.locator('#visualLayerPickerMouse')
                            expect(grid).to_be_visible()
                            expect(grid.locator('g[data-target="LButton"]')).to_be_disabled()
                            self.assertEqual(frame.bounding_box(),keyboard_box)
                            self.assertLessEqual(grid.evaluate('s=>s.getScreenCTM().a'),1.001)
                            expect(grid.locator('g[data-target="RButton"] rect')).to_have_css('fill','rgb(70, 56, 95)')
                            grid.locator('g[data-target="RButton"]').click()
                            expect(page.locator('#visualLayerCreateModal')).to_be_visible()
                            page.locator('#visualLayerConfirm').click()
                            wait_for_js_state(page,'()=>layerWrites.length===1')
                            request=page.evaluate('layerWrites[0]');request.pop('request_id')
                            self.assertEqual(request['control_id'],'rbutton');self.assertEqual(request['trigger'],'F13');self.assertIsNone(request['physical_id'])
                            self.assertEqual(files(root),before)
                            state=write_visual_layer(pid,request)
                            page.evaluate('(state)=>visualLayerFinish(state)',state)
                            page.evaluate("setMapTab('mouse');activeModifiers.clear();selectedKey=null;rerender()")
                            page.locator('#mouseGrid .mouseName').get_by_text('RButton',exact=True).click()
                            self.assertTrue(page.evaluate("activeModifiers.has('F13')"))
                            mouse=page.locator('#mouseGrid .mouseKey').filter(has_text='RButton')
                            expect(mouse).to_have_css('background-color','rgb(74, 59, 118)')
                            expect(mouse).to_have_css('border-top-color','rgb(196, 167, 255)')
                            expect(page.locator('#mousePane .legend [data-i18n="ui.modifier_pressed"]')).to_be_visible()
                            expect(page.locator('#mousePane .legend [data-i18n="ui.modifier_released"]')).to_be_visible()
                            mouse.click()
                            expect(mouse).to_have_css('background-color','rgb(38, 50, 74)')
                            mouse.click()
                            self.assertTrue(page.evaluate("activeModifiers.has('F13')"))
                            page.evaluate("setMapTab('keyboard')")
                            self.assertEqual(page.evaluate("currentAhkLhs('p')"),'F13 & p')
                            self.assertEqual(errors,[])
                        finally:page.close()
            finally:browser.close()

    def test_visual_layer_logical_inputs(self):
        """Real generated details, mouse picker, shared sources and reload."""
        from core.visual_layers import write_visual_layer
        with sync_playwright() as pw:
            options={'headless':True}
            if os.environ.get('AHKMAP_CHROMIUM'):options['executable_path']=os.environ['AHKMAP_CHROMIUM']
            browser=pw.chromium.launch(**options)
            try:
                for family in ('v1','v2'):
                    with self.subTest(family=family),disposable(),simulated_ahk():
                        pid,root=project(family);add_layouts(root);extend_mouse_fixture(root)
                        path=root/'Hardware/Layouts/Keyboards/Laptop.json';keys=json.loads(path.read_bytes())
                        keys['keys'].append(dict(id='f18',physical_id='Custom.f18',input='F18',label='F18',x=0,y=8,w=1,h=1))
                        path.write_text(json.dumps(keys),encoding='utf-8')
                        path=root/'Hardware/Layouts/Mice/Mouse.json';mouse=json.loads(path.read_bytes())
                        for i,(ident,src) in enumerate((('f18','F18'),('f18-alt','F18'),('f17','F17'),('tab-alias','Tab'))):
                            mouse['controls'].append(dict(id=ident,input=src,label=ident,x=i*100,y=300,w=90,h=50))
                        path.write_text(json.dumps(mouse),encoding='utf-8')
                        html,_,_,_=preview(pid);before=files(root/'AHK')
                        page=browser.new_page(viewport={'width':1360,'height':1000});errors=[]
                        page.on('pageerror',lambda error:errors.append(str(error)))
                        try:
                            page.set_content(html,wait_until='load')
                            page.evaluate("setMapTab('mouse');window.layerWrites=[];addEventListener('message',e=>{if(e.data?.action==='visual-layer-write')layerWrites.push(e.data.params)})")
                            page.locator('#mouseGrid .mouseName').get_by_text('f18',exact=True).click()
                            expect(page.locator('#detailCreateLayer')).to_be_enabled()
                            page.locator('#detailCreateLayer').click()
                            expect(page.locator('#visualLayerMouseSourceLabel')).to_have_text('F18')
                            page.locator('#visualLayerName').fill('Navigation')
                            page.locator('#visualLayerMousePick').click()
                            grid=page.locator('#visualLayerPickerMouse')
                            for ident in ('f18','f18-alt','f17'):
                                expect(grid.locator(f'g[data-control-id="{ident}"]')).to_have_attribute('data-status','available')
                            for ident in ('lbutton','wheel-up','tab-alias'):
                                expect(grid.locator(f'g[data-control-id="{ident}"]')).to_be_disabled()
                            grid.locator('g[data-control-id="f18-alt"]').click()
                            page.locator('#visualLayerConfirm').click()
                            wait_for_js_state(page,'()=>layerWrites.length===1')
                            req=page.evaluate('layerWrites[0]');req.pop('request_id')
                            self.assertEqual(req['control_id'],'f18-alt');self.assertEqual(req['trigger'],'F18')
                            state=write_visual_layer(pid,req)
                            page.evaluate('(state)=>visualLayerFinish(state)',state)
                            self.assertEqual(page.evaluate("visualLayerItems('F18').length"),3)
                            self.assertTrue(page.evaluate("visualLayerItems('F18').every(item=>visualLayerStatus(item)==='inuse')"))
                            page.evaluate("setMapTab('mouse');activeModifiers.clear();selectedKey=null;rerender()")
                            page.locator('#mouseGrid .mouseName').get_by_text('f18',exact=True).click()
                            self.assertTrue(page.evaluate("activeModifiers.has('F18')"))
                            page.evaluate("setMapTab('keyboard')")
                            self.assertEqual(page.evaluate("currentAhkLhs('p')"),'F18 & p')
                            # Create a second, mouse-only layer and regenerate
                            # from the real metadata, restoring the view state.
                            page.evaluate("setMapTab('mouse');activeModifiers.clear();selectedKey='F17';rerender()")
                            page.locator('#detailCreateLayer').click()
                            page.locator('#visualLayerName').fill('Mouse only')
                            page.locator('#visualLayerConfirm').click()
                            wait_for_js_state(page,'()=>layerWrites.length===2')
                            req=page.evaluate('layerWrites[1]');req.pop('request_id')
                            state=write_visual_layer(pid,req)
                            page.evaluate('(state)=>visualLayerFinish(state)',state)
                            self.assertEqual(page.evaluate("visualLayerItems('F17').length"),1)
                            html,_,_,_=preview(pid)
                            from urllib.parse import quote
                            fresh=browser.new_page(viewport={'width':1360,'height':1000})
                            fresh.on('pageerror',lambda error:errors.append(str(error)))
                            try:
                                state_hash=quote(json.dumps(dict(tab='mouse',modifiers=['F17'],allLayers=False)),safe='')
                                fresh.goto('about:blank#ahkmap-view-state='+state_hash)
                                fresh.set_content(html,wait_until='load')
                                self.assertTrue(fresh.evaluate("activeModifiers.has('F17')"))
                                self.assertEqual(fresh.evaluate("currentMapTab"),'mouse')
                                self.assertEqual(fresh.evaluate("currentAhkLhs('p')"),'F17 & p')
                            finally:fresh.close()
                            self.assertEqual(files(root/'AHK'),before)
                            self.assertEqual(errors,[])
                            print(f'Logical layer UI {family}: shared/duplicate picker, real metadata writes, mouse-only selection reload PASS',flush=True)
                        finally:page.close()
            finally:browser.close()

    def test_mouse_configurator_draft_lifecycle(self):
        """Exercise the extracted editor without submitting a layout write."""
        with sync_playwright() as pw:
            options = {'headless': True}
            if os.environ.get('AHKMAP_CHROMIUM'):
                options['executable_path'] = os.environ['AHKMAP_CHROMIUM']
            browser = pw.chromium.launch(**options)
            try:
                for family in ('v1', 'v2'):
                    with self.subTest(family=family), disposable(), simulated_ahk():
                        pid, root = project(family)
                        add_layouts(root)
                        html, _, _, _ = preview(pid)
                        before = files(root)
                        page = browser.new_page(viewport={'width': 1360, 'height': 1000})
                        errors = []
                        page.on('pageerror', lambda error: errors.append(str(error)))
                        try:
                            page.set_content(html, wait_until='load')
                            # Bypass only the hardware-freshness transport; exercise
                            # the real editor, its controls and shared discard modal.
                            page.evaluate("setMapTab('mouse');openMouseConfigurator()")
                            expect(page.locator('#mouseConfigurator')).to_be_visible()
                            initial = page.evaluate('JSON.stringify(mouseCfgState)')
                            count = page.evaluate('mouseCfgState.controls.length')
                            page.locator('#mouseCfgAdd').click()
                            self.assertEqual(page.evaluate('mouseCfgState.controls.length'), count + 1)
                            edited = page.evaluate('JSON.stringify(mouseCfgState)')
                            self.assertNotEqual(initial, edited)
                            expect(page.locator('#mouseCfgUndo')).to_be_enabled()
                            page.locator('#mouseCfgUndo').click()
                            self.assertEqual(page.evaluate('JSON.stringify(mouseCfgState)'), initial)
                            page.locator('#mouseCfgRedo').click()
                            self.assertEqual(page.evaluate('JSON.stringify(mouseCfgState)'), edited)
                            page.locator('#mouseCfgBack').click()
                            expect(page.locator('#layoutDiscardModal')).to_be_visible()
                            page.locator('#layoutDiscardCancel').click()
                            expect(page.locator('#mouseConfigurator')).to_be_visible()
                            self.assertEqual(page.evaluate('JSON.stringify(mouseCfgState)'), edited)
                            page.locator('#mouseCfgBack').click()
                            page.locator('#layoutDiscardConfirm').click()
                            expect(page.locator('#mouseConfigurator')).to_be_hidden()
                            self.assertIsNone(page.evaluate('mouseCfgState'))
                            page.evaluate('openMouseConfigurator()')
                            self.assertEqual(page.evaluate('JSON.stringify(mouseCfgState)'), initial)
                            # Real configurator duplicate action: identical AHK input, distinct ID.
                            page.evaluate("mouseCfgSelected=new Set(['rbutton']);mouseCfgDraw()")
                            page.locator('#mouseCfgDuplicate').click()
                            self.assertEqual(page.evaluate("mouseCfgState.controls.filter(c=>normKey(c.input)==='rbutton').length"),2)
                            self.assertEqual(page.evaluate('mouseCfgValidate(mouseCfgState)'), '')
                            expect(page.locator('#mouseCfgInputWarning')).to_have_text('')
                            # ID duplication is still invalid (case insensitive).
                            self.assertTrue(page.evaluate("()=>{const d=mouseCfgClone(mouseCfgState);d.controls.at(-1).id='RBUTTON';return !!mouseCfgValidate(d)}"))
                            self.assertEqual(errors, [])
                        finally:
                            page.close()
                        self.assertEqual(files(root), before)
                        print(f'Mouse configurator draft lifecycle {family}: PASS', flush=True)
            finally:
                browser.close()

    def test_native_remap_destination_reasons(self):
        """Both origin tabs share destination policy, including modifier combinations."""
        with sync_playwright() as pw:
            options={'headless':True}
            if os.environ.get('AHKMAP_CHROMIUM'):options['executable_path']=os.environ['AHKMAP_CHROMIUM']
            browser=pw.chromium.launch(**options)
            try:
                for family in ('v1','v2'):
                    with self.subTest(family=family),disposable(),simulated_ahk():
                        pid,root=project(family);add_layouts(root)
                        for file,field in (('Keyboards/Laptop.json','keys'),('Mice/Mouse.json','controls')):
                            path=root/'Hardware/Layouts'/file;layout=json.loads(path.read_bytes())
                            item=dict(id='shared-f18',input='F18',label='F18',x=0,y=220 if field=='controls' else 8,w=70 if field=='controls' else 1,h=60 if field=='controls' else 1)
                            if field=='keys':
                                item['physical_id']='Custom.shared-f18';layout['input_profile']='windows-it'
                            layout[field].append(item)
                            if field=='controls':
                                layout[field].append(dict(id='shared-home',input='Home',label='Home',x=80,y=220,w=70,h=60))
                            else:
                                layout[field].append(dict(id='shared-rbutton',physical_id='Custom.shared-rbutton',input='RButton',label='RButton',x=1,y=8,w=1,h=1))
                            path.write_text(json.dumps(layout),encoding='utf-8')
                        rows=[dict(physical='End',source='End',target='F14',keyboard_id='Desktop'),dict(physical='F24',source='F24',target='Shift+AltGr'),dict(physical='F11',source='F11',target='F14'),dict(physical='F10',source='F10',target='MButton')]
                        (root/rem.SOURCE).write_bytes(rem.render(rows,family))
                        main=root/rem.MAIN;main.write_bytes(main.read_bytes()+b'\n'+rem.INCLUDE.encode()+b'\n')
                        meta=root/'project.json';value=json.loads(meta.read_bytes());value['visual_layers']=[dict(id='00000000-0000-4000-8000-000000000001',name='Navigation',trigger='F14')];meta.write_text(json.dumps(value),encoding='utf-8')
                        html,data,_,_=preview(pid);before=files(root)
                        self.assertCountEqual(data['native_remap_state']['rows'],rows)
                        page=browser.new_page(viewport={'width':1360,'height':1000});errors=[]
                        page.on('pageerror',lambda error:errors.append(str(error)))
                        try:
                            page.set_content(html,wait_until='load')
                            for lang in ('it-IT','en-US'):
                                catalog=json.loads((ROOT/'app/localization'/f'{lang}.json').read_text('utf-8'))
                                page.evaluate('(lang)=>setGeneralSettings({language:lang})',lang)
                                for device in ('keyboard','mouse'):
                                    page.evaluate("device=>{setMapTab(device);openVirtualInputModal((device==='mouse'?DATA.mouse_layout.controls:DATA.keyboard_layout.keys).find(k=>k.id==='shared-f18'))}",device)
                                    for scoped in (False,True):
                                        page.locator('#nativeRemapLayoutOnly').set_checked(scoped)
                                        opts=page.locator('#nativeRemapFKeys')
                                        for key,reason in [('F18','source_key'),('F24','already_remapped')]:
                                            option=opts.locator(f'option[value="{key}"]');expect(option).to_be_disabled();expect(option).to_have_attribute('title',catalog['ui.native_remap.'+reason])
                                        f14=opts.locator('option[value="F14"]')
                                        self.assertIn('Navigation',f14.inner_text())
                                        expect(f14).to_be_enabled();self.assertIsNone(f14.get_attribute('title'))
                                        expect(opts.locator('option[value="F15"]')).to_be_enabled()
                                        self.assertEqual(opts.locator('option[title="'+catalog['ui.native_remap.source_key']+'"]').count(),1)
                                        page.locator('#nativeRemapPick').click()
                                        page.locator('#nativeRemapMulti').uncheck()
                                        grid=page.locator('#nativeRemapKeyboard')
                                        expect(grid.locator('g[data-target="F11"]')).to_have_attribute('aria-disabled','true')
                                        self.assertIn(catalog['ui.native_remap.already_remapped'],grid.locator('g[data-target="F11"] title').text_content())
                                        end=grid.locator('g[data-target="End"]')
                                        if device=='keyboard' and scoped:
                                            expect(end).to_be_enabled()
                                        else:
                                            expect(end).to_have_attribute('aria-disabled','true')
                                            self.assertIn(catalog['ui.native_remap.already_remapped_other_layout'],end.locator('title').text_content())
                                        for key in ('LShift','AltGr','Numpad1','Enter'):
                                            expect(grid.locator(f'g[data-target="{key}"]')).to_be_enabled()
                                        page.locator('#nativeRemapMulti').check()
                                        expect(grid.locator('g[data-target="a"]')).to_have_attribute('aria-disabled','true')
                                        grid.locator('g[data-target="LShift"]').click()
                                        grid.locator('g[data-target="AltGr"]').click()
                                        expect(page.locator('#nativeRemapPickerConfirm')).to_be_enabled()
                                        page.locator('#nativeRemapPickerConfirm').click()
                                        expect(page.locator('#virtualInputTarget')).to_have_value('Shift+AltGr')
                                        page.locator('#nativeRemapMousePick').click()
                                        mousegrid=page.locator('#nativeRemapMouseGrid')
                                        expect(mousegrid.locator('g[data-target="MButton"]')).to_have_attribute('data-status','incompatible')
                                        self.assertIn(catalog['ui.native_remap.destination_in_use'],mousegrid.locator('g[data-target="MButton"] title').text_content())
                                        expect(mousegrid.locator('g[data-target="RButton"]')).to_have_attribute('data-status','available')
                                        page.keyboard.press('Escape')
                                    page.keyboard.press('Escape')
                            # Graphical pickers must also recognize a logical
                            # source when it was opened from the opposite tab.
                            for device in ('keyboard','mouse'):
                                page.evaluate("device=>{setMapTab(device);openVirtualInputModal((device==='mouse'?DATA.mouse_layout.controls:DATA.keyboard_layout.keys).find(k=>k.input==='Home'))}",device)
                                page.locator('#nativeRemapPick').click()
                                grid=page.locator('#nativeRemapKeyboard')
                                expect(grid.locator('g[data-target="Home"]')).to_have_class('newLayerKey neutral')
                                expect(grid.locator('g[data-target="F1"]')).to_be_enabled()
                                expect(grid.locator('g.neutral')).to_have_count(1)
                                page.keyboard.press('Escape');page.keyboard.press('Escape')
                                page.evaluate("device=>{setMapTab(device);openVirtualInputModal((device==='mouse'?DATA.mouse_layout.controls:DATA.keyboard_layout.keys).find(k=>k.input==='RButton'))}",device)
                                page.locator('#nativeRemapMousePick').click()
                                grid=page.locator('#nativeRemapMouseGrid')
                                expect(grid.locator('g[data-target="RButton"]')).to_have_attribute('data-status','neutral')
                                expect(grid.locator('g[data-status="neutral"]')).to_have_count(1)
                                page.keyboard.press('Escape');page.keyboard.press('Escape')
                            self.assertEqual(errors,[])
                        finally:page.close()
                        self.assertEqual(files(root),before)
                        print(f'Native remap destination reasons {family}: both tabs, shared F14 and modifier destination, source and scope reasons, native mouse output guard PASS',flush=True)
            finally:browser.close()

    def test_shared_logical_remap_projection(self):
        """All alias badges and original scope in the real generated UI."""
        with sync_playwright() as pw:
            options={'headless':True}
            if os.environ.get('AHKMAP_CHROMIUM'):options['executable_path']=os.environ['AHKMAP_CHROMIUM']
            browser=pw.chromium.launch(**options)
            try:
                for family in ('v1','v2'):
                    with self.subTest(family=family),disposable(),simulated_ahk():
                        pid,root=project(family);add_layouts(root)
                        for file,field in (('Keyboards/Laptop.json','keys'),('Mice/Mouse.json','controls')):
                            path=root/'Hardware/Layouts'/file;layout=json.loads(path.read_bytes())
                            for i,src in enumerate(('F17','F17','Help','Sleep','InvalidInput')):
                                item=dict(id=f'new{i}',input=src,label=f'New {i}',x=i*80 if field=='controls' else i,y=220 if field=='controls' else 8,w=70 if field=='controls' else 1,h=60 if field=='controls' else 1)
                                if field=='keys':item['physical_id']=f'Custom.new{i}'
                                layout[field].append(item)
                            path.write_text(json.dumps(layout),encoding='utf-8')
                        _,data,_,_=preview(pid)
                        rem.write_mouse(pid,mouse_request(data,'F14','new0'),interpreter=Path('mock'))
                        html,data,_,_=preview(pid);before=files(root)
                        page=browser.new_page(viewport={'width':1360,'height':1000});errors=[]
                        page.on('pageerror',lambda error:errors.append(str(error)))
                        try:
                            page.set_content(html,wait_until='load')
                            page.evaluate("setMapTab('keyboard')")
                            expect(page.locator('#keyboard .ahkmapVirtualIndicator')).to_have_count(2)
                            page.evaluate("openVirtualInputModal(DATA.keyboard_layout.keys.find(k=>k.physical_id==='Custom.new1'))")
                            expect(page.locator('#virtualInputModal')).to_be_visible()
                            expect(page.locator('#nativeRemapLayoutOnly')).to_be_checked()
                            expect(page.locator('#nativeRemapScopeId')).to_have_text('Mouse')
                            expect(page.locator('#nativeRemapFKeys')).to_have_value('F14')
                            page.keyboard.press('Escape')
                            page.evaluate("setMapTab('mouse')")
                            expect(page.locator('#mouseGrid .mouseNativeRemapBadge')).to_have_count(2)
                            for loc in sorted((ROOT/'app/localization').glob('*.json')):
                                catalog=json.loads(loc.read_text('utf-8'))
                                page.evaluate('(loc)=>setGeneralSettings({language:loc})',loc.stem)
                                page.evaluate("renderDetail([],'InvalidInput')")
                                expect(page.locator('#detail button[disabled][title]').and_(page.get_by_role('button',name=catalog['ui.virtual_input.reassign'],exact=True))).to_have_attribute('title',catalog['ui.native_remap.source_disabled.unsupported'])
                            self.assertEqual(errors,[])
                        finally:page.close()
                        self.assertEqual(files(root),before)
                        print(f'Shared logical remap projection {family}: duplicate badges and originating scope PASS',flush=True)
            finally:browser.close()

    def test_named_hotkey_modal_and_detail_labels(self):
        """Actual generated modal, code-only edit payload, and detail label."""
        from contracts import seed_named_hotkeys,named_hotkey_entry
        import base64,gzip
        with sync_playwright() as pw:
            options={'headless':True}
            if os.environ.get('AHKMAP_CHROMIUM'):options['executable_path']=os.environ['AHKMAP_CHROMIUM']
            browser=pw.chromium.launch(**options)
            try:
                for family in ('v1','v2'):
                    with self.subTest(family=family),disposable(),simulated_ahk():
                        pid,root=project(family);add_layouts(root)
                        cases=seed_named_hotkeys(root,family)
                        html,data,_,_=preview(pid);before=files(root)
                        for rel,trigger,name in cases:
                            entry=named_hotkey_entry(data,rel,trigger)
                            self.assertEqual(entry['edit_mode'],'static_block')
                            page=browser.new_page(viewport={'width':1360,'height':1000});errors=[]
                            page.on('pageerror',lambda error:errors.append(str(error)))
                            try:
                                page.set_content(html,wait_until='load')
                                page.evaluate("entry=>{renderDetail([entry],entry.key);window.namedRequests=[];addEventListener('message',e=>{if(['hotkey-write','v2-file-hotkey-write'].includes(e.data?.action))namedRequests.push(e.data)})}",entry)
                                expect(page.locator('#detail .detailEntryMain b')).to_have_text(name)
                                self.assertNotIn('(Macro)',page.locator('#detail .detailEntryMain').inner_text())
                                page.locator('#detail .hotkeyEditButton').click()
                                expect(page.locator('#addHotkeyName')).to_have_value(name)
                                code=page.locator('#addHotkeyCode').input_value()
                                self.assertNotIn('; '+name,code)
                                page.locator('#addHotkeyCode').fill(code.replace('Original','Updated'))
                                page.locator('#saveHotkeyEditor').click()
                                wait_for_js_state(page,'()=>namedRequests.length===1')
                                packet=page.evaluate('namedRequests[0]');req=packet['params']
                                self.assertEqual(req['action_name'],name);self.assertEqual(req['op'],'edit');self.assertEqual(req['file'],rel)
                                if family=='v1':
                                    payload=req['payload'];decoded=gzip.decompress(base64.urlsafe_b64decode(payload+'='*(-len(payload)%4))).decode()
                                    self.assertIn('Updated',decoded);self.assertNotIn('; '+name,decoded)
                                else:self.assertIn('Updated',req['code'])
                                self.assertEqual(page.evaluate("()=>actionDisplay({kind:'hotkey',action:'Macro'})"),'Hotkey')
                                self.assertEqual(page.evaluate("()=>actionDisplay({kind:'hotkey',action:'Run'})"),'Hotkey')
                                self.assertEqual(errors,[])
                            finally:page.close()
                        self.assertEqual(files(root),before)
                        print(f'Named hotkey modal and details {family}: PASS',flush=True)
            finally:browser.close()

    def test_native_remap_legends_and_badge_overflow(self):
        """Keep native corners; hide only the lower-right AltGr under the remap badge."""
        with sync_playwright() as pw:
            options={'headless':True}
            if os.environ.get('AHKMAP_CHROMIUM'):options['executable_path']=os.environ['AHKMAP_CHROMIUM']
            browser=pw.chromium.launch(**options)
            try:
                for family in ('v1','v2'):
                    with self.subTest(family=family),disposable(),simulated_ahk():
                        pid,root=project(family);add_layouts(root)
                        path=root/'Hardware/Layouts/Keyboards/Laptop.json';model=json.loads(path.read_bytes());model['input_profile']='windows-it'
                        for k in model['keys']:
                            if k['physical_id']=='BracketLeft':k['w']=0.75
                        path.write_text(json.dumps(model),encoding='utf-8')
                        rows=[dict(physical='IntlBackslash',source='<',target='F18'),dict(physical='BracketLeft',source='è',target='Shift+AltGr'),dict(physical='KeyE',source='e',target='F19')]
                        source=root/rem.SOURCE;source.write_bytes(rem.render(rows,family))
                        main=root/rem.MAIN;main.write_bytes(main.read_bytes()+b'\n'+rem.INCLUDE.encode()+b'\n')
                        html,data,_,_=preview(pid);before=files(root)
                        self.assertTrue(data['native_remap_state']['writable'])
                        self.assertCountEqual([r['physical'] for r in data['native_remap_state']['active_rows']],['IntlBackslash','BracketLeft','KeyE'])
                        page=browser.new_page(viewport={'width':1500,'height':1000});errors=[]
                        page.on('pageerror',lambda error:errors.append(str(error)))
                        try:
                            page.set_content(html,wait_until='load')
                            page.evaluate("setMapTab('keyboard')")
                            expected={'IntlBackslash':{'base':'<','shift':'>'},'BracketLeft':{'base':'è','shift':'é','shift_altgr':'{'},'KeyE':{'shift':'E'}}
                            def verify(selector):
                                result=page.locator(selector+' g').evaluate_all("""groups=>groups.filter(g=>g.querySelector('.ahkmapVirtualIndicator')).map(g=>{const b=g.querySelector('.ahkmapVirtualIndicator'),shape=g.querySelector('rect');const bounds=el=>{const r=el.getBBox();return {x:r.x,y:r.y,right:r.x+r.width,bottom:r.y+r.height};};return {title:g.querySelector('title')?.textContent,full:b.getAttribute('aria-label'),badge:b.textContent,anchor:b.getAttribute('text-anchor'),x:+b.getAttribute('x'),y:+b.getAttribute('y'),w:+shape.getAttribute('width'),h:+shape.getAttribute('height'),box:bounds(b),legends:[...g.querySelectorAll('.legendChar')].map(n=>({field:n.dataset.nativeLegend,text:n.textContent,x:+n.getAttribute('x'),y:+n.getAttribute('y'),anchor:n.getAttribute('text-anchor'),inlineSize:n.style.fontSize,box:bounds(n)}))};})""")
                                self.assertEqual(len(result),3)
                                for info in result:
                                    glyphs=[x['text'] for x in info['legends']]
                                    matches=[k for k,v in expected.items() if sorted(v.values())==sorted(glyphs)]
                                    self.assertEqual(len(matches),1,('Native legends missing',info['title'],glyphs))
                                    key=matches[0]
                                    self.assertEqual({x['field']:x['text'] for x in info['legends']},expected[key])
                                    # The coordinates and original CSS font must not be changed.
                                    positions={'shift':(8,17,'start'),'base':(8,info['h']-8,'start'),'shift_altgr':(info['w']-8,17,'end')}
                                    for legend in info['legends']:
                                        self.assertEqual((legend['x'],legend['y'],legend['anchor']),positions[legend['field']])
                                        self.assertEqual(legend['inlineSize'],'')
                                    self.assertNotIn('altgr',{x['field'] for x in info['legends']})
                                    self.assertEqual(info['anchor'],'end');self.assertGreater(info['x'],info['w']*.8);self.assertGreater(info['y'],info['h']*.8)
                                    self.assertGreaterEqual(info['box']['x'],-0.5);self.assertLessEqual(info['box']['right'],info['w']+.5)
                                    if key=='BracketLeft':self.assertTrue(info['badge'].endswith('…'));self.assertIn('Shift+AltGr',info['full']);self.assertIn('Shift+AltGr',info['title'])
                                    boxes=[x['box'] for x in info['legends']]+[info['box']]
                                    for i,a in enumerate(boxes):
                                        for b in boxes[i+1:]:
                                            overlap=min(a['right'],b['right'])-max(a['x'],b['x'])>.5 and min(a['bottom'],b['bottom'])-max(a['y'],b['y'])>.5
                                            self.assertFalse(overlap,(key,a,b))
                                self.assertCountEqual([x['full'] for x in result],['→ F18','→ Shift+AltGr','→ F19'])
                            # The underlying profile is unchanged. The ordinary picker still
                            # renders all native corners when there is no assignment badge.
                            normal=page.evaluate(r'''()=>{
                                const item=KEYBOARD_LAYOUT.keys.find(k=>k.physical_id==='BracketLeft');
                                const g=document.createElementNS(NS,'g');
                                renderPickerLegends(g,item,40,44,false,KEYBOARD_LAYOUT);
                                return [...g.querySelectorAll('.legendChar')].map(n=>[n.textContent,+n.getAttribute('x'),+n.getAttribute('y')]);
                            }''')
                            self.assertCountEqual(normal,[['é',8,17],['è',8,36],['{',32,17],['[',32,36]])
                            verify('#keyboard')
                            page.evaluate('openVisualLayerCreate();openVisualLayerPicker()')
                            expect(page.locator('#visualLayerPickerModal')).to_be_visible()
                            verify('#visualLayerPickerKeyboard')
                            page.keyboard.press('Escape')
                            self.assertEqual(errors,[])
                        finally:page.close()
                        self.assertEqual(files(root),before)
                        print(f'Native remap legends and overflow {family}: PASS',flush=True)
            finally:browser.close()

    def test_hotkey_editor_four_space_indentation(self):
        """All new scaffolds and real Tab/Enter events use a shared indent policy."""
        from contracts import seed_named_hotkeys,named_hotkey_entry
        with sync_playwright() as pw:
            options={'headless':True}
            if os.environ.get('AHKMAP_CHROMIUM'):options['executable_path']=os.environ['AHKMAP_CHROMIUM']
            browser=pw.chromium.launch(**options)
            try:
                for family in ('v1','v2'):
                    with self.subTest(family=family),disposable(),simulated_ahk():
                        pid,root=project(family);add_layouts(root)
                        if family=='v1':
                            # V1 combined F-key chords use an existing legacy custom
                            # binding; an arbitrary F16 in activeModifiers is ignored.
                            keymaps=root/'AHK/Features/KeymapsData.ahk'
                            text=keymaps.read_text('utf-8')
                            text=text.replace('    ShiftAltGrMap := {}','    ShiftAltGrMap := {}\n    ; @keymaps-custom-layer: Indent\n    Keymaps_Custom_Indent := {}\n    Keymaps_Custom_Indent["g"] := Chr(9731)')
                            text=text.replace('    Keymaps_LayerBindings := []','    Keymaps_LayerBindings := []\n    Keymaps_LayerBindings.Push({name: "Keymaps_Custom_Indent", map: Keymaps_Custom_Indent, prefix: "F16 & ", layer: "F16"})')
                            keymaps.write_text(text,encoding='utf-8')
                        cases=seed_named_hotkeys(root,family)
                        html,data,_,_=preview(pid);before=files(root)
                        page=browser.new_page(viewport={'width':1360,'height':1000});errors=[]
                        page.on('pageerror',lambda error:errors.append(str(error)))
                        try:
                            page.set_content(html,wait_until='load')
                            editor=page.locator('#addHotkeyCode')
                            for mods in ([],['Shift','F16']):
                                # A held F-key and a normal modifier exercise the conditional scaffold.
                                page.evaluate("mods=>{setMapTab('keyboard');allLayersToggle.checked=false;activeModifiers.clear();mods.forEach(x=>activeModifiers.add(x));openAddHotkeyModal('p')}",mods)
                                expect(page.locator('#addHotkeyModal')).to_be_visible()
                                if page.locator('#hotkeyFullView').is_enabled():
                                    page.locator('#hotkeyFullView').click()
                                code=editor.input_value()
                                self.assertNotIn('\t',code)
                                self.assertEqual(code.count('\n    \n'),1,code)
                                if mods:self.assertTrue(code.startswith('#If ' if family=='v1' else '#HotIf '),code)
                                else:self.assertFalse(code.startswith('#'),code)
                                self.assertIn('\nreturn' if family=='v1' else '\n}',code)
                                # Type in the existing blank body row; Enter continues exactly 4 spaces.
                                pos=code.index('\n    \n')+5
                                editor.focus();editor.evaluate('(e,pos)=>e.setSelectionRange(pos,pos)',pos)
                                editor.press_sequentially('Probe')
                                editor.press('Enter');editor.press_sequentially('Second')
                                self.assertEqual(editor.input_value(),code[:pos]+'Probe\n    Second'+code[pos:])
                                editor.press('Enter');editor.press('Tab');editor.press_sequentially('Nested')
                                self.assertIn('\n    Second\n        Nested\n',editor.input_value())
                                editor.press('Enter');editor.press_sequentially('Next')
                                self.assertIn('\n        Nested\n        Next\n',editor.input_value())
                                self.assertNotIn('\t',editor.input_value())
                                page.locator('#addHotkeyCancel').click()
                            # Opening an existing source is not a migration. Leading tabs and
                            # mixed indentation in user code remain exactly what they were.
                            rel,trigger,name=cases[0];entry=named_hotkey_entry(data,rel,trigger)
                            page.evaluate('entry=>openEditHotkeyModal(entry)',entry)
                            expect(editor).to_be_visible()
                            if page.locator('#hotkeyFullView').is_enabled():
                                page.locator('#hotkeyFullView').click()
                            original=editor.input_value()
                            self.assertIn('Original',original)
                            code=('p::\n\t  Existing\nreturn' if family=='v1' else 'P::{\n\t  Existing\n}')
                            editor.fill(code)
                            pos=code.index('Existing')+len('Existing')
                            editor.evaluate('(e,pos)=>e.setSelectionRange(pos,pos)',pos)
                            editor.press('Enter')
                            self.assertEqual(editor.input_value(),code[:pos]+'\n\t  '+code[pos:])
                            # Tab inserts exactly 4 spaces even in an existing file.
                            editor.press('Tab');self.assertEqual(editor.input_value(),code[:pos]+'\n\t      '+code[pos:])
                            page.locator('#addHotkeyCancel').click()
                            self.assertEqual(errors,[])
                        finally:page.close()
                        self.assertEqual(files(root),before)
                        print(f'Hotkey editor indentation {family}: normal/conditional scaffold, Tab, Enter, legacy prefix PASS',flush=True)
            finally:browser.close()

    def test_layer_disabled_reasons(self):
        """Actual generated details and all localized create-layer reasons."""
        with sync_playwright() as pw:
            options={'headless':True}
            if os.environ.get('AHKMAP_CHROMIUM'):options['executable_path']=os.environ['AHKMAP_CHROMIUM']
            browser=pw.chromium.launch(**options)
            try:
                for family in ('v1','v2'):
                    with self.subTest(family=family),disposable(),simulated_ahk():
                        pid,root=project(family);add_layouts(root);extend_mouse_fixture(root)
                        path=root/'Hardware/Layouts/Mice/Mouse.json';mouse=json.loads(path.read_bytes())
                        mouse['controls'] += [dict(id='f18',input='F18',label='F18',x=0,y=0,w=20,h=20),dict(id='mbutton-alt',input='MButton',label='Duplicate middle',x=0,y=0,w=20,h=20)]
                        path.write_text(json.dumps(mouse),encoding='utf-8')
                        html,_,_,_=preview(pid);before=files(root)
                        page=browser.new_page(viewport={'width':1360,'height':1000});errors=[]
                        page.on('pageerror',lambda error:errors.append(str(error)))
                        try:
                            page.set_content(html,wait_until='load')
                            for loc in sorted((ROOT/'app/localization').glob('*.json')):
                                catalog=json.loads(loc.read_text('utf-8'))
                                page.evaluate('(loc)=>setGeneralSettings({language:loc})',loc.stem)
                                for device,control,reason in [('mouse','LButton','primary'),('mouse','WheelUp','wheel'),('keyboard','Tab','modifier')]:
                                    page.evaluate("([device,control])=>{setMapTab(device);renderDetail([],control)}",[device,control])
                                    button=page.locator('#detailCreateLayer');expected=catalog['ui.layer.create_disabled.'+reason]
                                    expect(button).to_be_disabled();expect(button).to_have_attribute('title',expected)
                                    expect(button.locator('..')).to_have_attribute('title',expected)
                                    expect(button.locator('..')).to_have_attribute('tabindex','0')
                                for reason in ('readonly','incompatible','inuse','pending','not_writable','limit','no_selection'):
                                    result=page.evaluate(r"""reason=>{
                                        const key=DATA.keyboard_layout.keys.find(k=>k.input==='Y');
                                        const state=DATA.visual_layer_state,oldRows=state.rows,oldToken=state.token,oldPending=visualLayerPending;
                                        let item=key;
                                        try{
                                            if(reason==='readonly')item={...key,configurable:false};
                                            if(reason==='incompatible')item={...key,input:'X'.repeat(81)};
                                            if(reason==='inuse')state.rows=[{id:'probe',name:'Probe',trigger:'Y'}];
                                            if(reason==='pending')visualLayerPending={};
                                            if(reason==='not_writable')state.token=null;
                                            if(reason==='limit')state.rows=Array.from({length:256},()=>({}));
                                            if(reason==='no_selection')item=null;
                                            const host=document.createElement('div');host.innerHTML=visualLayerCreateButton(item);
                                            return [visualLayerCreateReason(item),host.querySelector('button').disabled,host.firstElementChild.title];
                                        }finally{state.rows=oldRows;state.token=oldToken;visualLayerPending=oldPending;}
                                    }""",reason)
                                    self.assertEqual(result,[reason,True,catalog['ui.layer.create_disabled.'+reason]])
                                for device,control in [('keyboard','Y'),('mouse','F18'),('mouse','MButton')]:
                                    page.evaluate("([device,control])=>{setMapTab(device);renderDetail([],control)}",[device,control])
                                    expect(page.locator('#detailCreateLayer')).to_be_enabled()
                            self.assertEqual(errors,[])
                        finally:page.close()
                        self.assertEqual(files(root),before)
                        print(f'Layer disabled reasons {family}: all 11 locales PASS',flush=True)
            finally:browser.close()

    def test_keyboard_configurator_draft_lifecycle(self):
        """Exercise the extracted editor without submitting a layout write."""
        with sync_playwright() as pw:
            options = {'headless': True}
            if os.environ.get('AHKMAP_CHROMIUM'):
                options['executable_path'] = os.environ['AHKMAP_CHROMIUM']
            browser = pw.chromium.launch(**options)
            try:
                for family in ('v1', 'v2'):
                    with self.subTest(family=family), disposable(), simulated_ahk():
                        pid, root = project(family)
                        add_layouts(root)
                        html, _, _, _ = preview(pid)
                        before = files(root)
                        page = browser.new_page(viewport={'width': 1360, 'height': 1000})
                        errors = []
                        page.on('pageerror', lambda error: errors.append(str(error)))
                        try:
                            page.set_content(html, wait_until='load')
                            # Bypass only the hardware-freshness transport; exercise
                            # the real editor, its controls and shared discard modal.
                            page.evaluate("setMapTab('keyboard');openKeyboardConfigurator()")
                            expect(page.locator('#layoutConfigurator')).to_be_visible()
                            initial = page.evaluate('JSON.stringify(keyboardEditorState)')
                            count = page.evaluate('keyboardEditorState.keys.length')
                            page.locator('#configuratorAddKey').click()
                            self.assertEqual(page.evaluate('keyboardEditorState.keys.length'), count + 1)
                            edited = page.evaluate('JSON.stringify(keyboardEditorState)')
                            self.assertNotEqual(initial, edited)
                            expect(page.locator('#configuratorUndo')).to_be_enabled()
                            page.locator('#configuratorUndo').click()
                            self.assertEqual(page.evaluate('JSON.stringify(keyboardEditorState)'), initial)
                            page.locator('#configuratorRedo').click()
                            self.assertEqual(page.evaluate('JSON.stringify(keyboardEditorState)'), edited)
                            page.locator('#configuratorBack').click()
                            expect(page.locator('#layoutDiscardModal')).to_be_visible()
                            page.locator('#layoutDiscardCancel').click()
                            expect(page.locator('#layoutConfigurator')).to_be_visible()
                            self.assertEqual(page.evaluate('JSON.stringify(keyboardEditorState)'), edited)
                            page.locator('#configuratorBack').click()
                            page.locator('#layoutDiscardConfirm').click()
                            expect(page.locator('#layoutConfigurator')).to_be_hidden()
                            self.assertIsNone(page.evaluate('keyboardEditorState'))
                            page.evaluate('openKeyboardConfigurator()')
                            self.assertEqual(page.evaluate('JSON.stringify(keyboardEditorState)'), initial)
                            self.assertEqual(errors, [])
                        finally:
                            page.close()
                        self.assertEqual(files(root), before)
                        print(f'Keyboard configurator draft lifecycle {family}: PASS', flush=True)
            finally:
                browser.close()

    def test_context_modal_scroll_lifecycle(self):
        with sync_playwright() as pw:
            options = {'headless': True}
            if os.environ.get('AHKMAP_CHROMIUM'):
                options['executable_path'] = os.environ['AHKMAP_CHROMIUM']
            browser = pw.chromium.launch(**options)
            try:
                for family in ('v1', 'v2'):
                    with self.subTest(family=family), disposable(), simulated_ahk():
                        pid, root = project(family)
                        add_layouts(root)
                        html, _, _, _ = preview(pid)
                        before = files(root)
                        page = browser.new_page(viewport={'width': 900, 'height': 650})
                        errors = []
                        page.on('pageerror', lambda error: errors.append(str(error)))
                        page.set_content(html, wait_until='load')
                        # Isolate the read-only process-list request; this test
                        # does not exercise the shell transport or any writer.
                        page.evaluate("""loadContextApps=()=>{
                            selectedContextApp=null;
                            contextAppsState=[{name:'Synthetic app',exe:'example.exe',existing_files:[]}];
                            renderContextSelection(); renderContextApps();
                        }; document.documentElement.style.overflow='auto'; document.body.style.overflow='scroll'""")
                        overflow = "[document.documentElement.style.overflow, document.body.style.overflow]"
                        modal = page.locator('#contextModal')
                        for close in ('#contextModalClose', '#contextModalCancel', 'Escape'):
                            page.evaluate('openContextModal(); openContextModal()')
                            expect(modal).to_be_visible()
                            self.assertEqual(page.evaluate(overflow), ['hidden', 'hidden'])
                            if close == 'Escape':
                                page.keyboard.press('Escape')
                            else:
                                if close == '#contextModalCancel':
                                    page.locator('.contextAppItem').click()
                                page.locator(close).click(timeout=5000)
                            expect(modal).not_to_be_visible()
                            self.assertEqual(page.evaluate(overflow), ['auto', 'scroll'])
                        page.evaluate('closeContextModal()')
                        self.assertEqual(page.evaluate(overflow), ['auto', 'scroll'])
                        self.assertEqual(errors, [])
                        self.assertEqual(files(root), before)
                        page.close()
            finally:
                browser.close()

    def test_scoped_remap_controls_and_layer_access(self):
        with sync_playwright() as pw:
            options = {'headless': True}
            if os.environ.get('AHKMAP_CHROMIUM'):
                options['executable_path'] = os.environ['AHKMAP_CHROMIUM']
            browser = pw.chromium.launch(**options)
            try:
                for family in ('v1', 'v2'):
                    with self.subTest(family=family), disposable(), simulated_ahk():
                        pid, root = project(family)
                        add_layouts(root)
                        html, data, _, _ = preview(pid)
                        before = files(root)
                        page = browser.new_page(viewport={'width': 1360, 'height': 1000})
                        errors = []
                        page.on('pageerror', lambda error: errors.append(str(error)))
                        page.set_content(html, wait_until='load')
                        page.evaluate("setGeneralSettings({language:'it-IT'});setMapTab('keyboard')")
                        expect(page.locator('#layerManagerButton')).to_be_visible()
                        page.evaluate("setMapTab('mouse')")
                        expect(page.locator('#layerManagerButton')).to_be_visible()
                        page.locator('#layerManagerButton').click()
                        expect(page.locator('#layerManagerModal')).to_be_visible()
                        page.evaluate("document.querySelector('#layerManagerModal .modalClose').click();setMapTab('keyboard')")
                        page.evaluate("openVirtualInputModal(DATA.keyboard_layout.keys.find(k=>k.physical_id==='End'))")
                        flag = page.locator('#nativeRemapLayoutOnly')
                        expect(flag).to_be_visible()
                        expect(flag).not_to_be_checked()
                        flag.check()
                        expect(page.locator('#nativeRemapScopeId')).to_have_text('Laptop')
                        page.locator('#nativeRemapFKeys').select_option('F14')
                        page.locator('#virtualInputAcknowledged').check()
                        expect(page.locator('#virtualInputSave')).to_be_enabled()
                        # Isolate the client-side dispatch, not the live transport.
                        # The capture handler must consume the native action before
                        # the historical private-protocol click handler sees it.
                        page.evaluate("""()=>{window.nativeDispatch=[];window.lateClicks=0;
                            nativeRemapRequest=remove=>nativeDispatch.push(remove);
                            document.getElementById('virtualInputSave').addEventListener('click',()=>lateClicks++);
                        }""")
                        page.locator('#virtualInputSave').click()
                        self.assertEqual(page.evaluate('[nativeDispatch,lateClicks]'), [[False], 0])
                        # A synthetic legacy selection verifies the reset when the
                        # modal is reused; this does not exercise legacy writes.
                        page.evaluate("""()=>{closeVirtualInputModal();
                            DATA.native_remap_state.legacy_physical.push('End');
                            openVirtualInputModal(DATA.keyboard_layout.keys.find(k=>k.physical_id==='End'));
                        }""")
                        expect(page.locator('#nativeRemapControls')).to_be_hidden()
                        expect(page.locator('#virtualInputTarget')).to_be_visible()
                        self.assertEqual(errors, [])
                        page.close()
                        self.assertEqual(files(root), before)
                        rem.write(pid, remap_request(data, 'F14'), interpreter=Path('mock'))
                        html, _, _, _ = preview(pid)
                        after = files(root)
                        page = browser.new_page(viewport={'width': 1360, 'height': 1000})
                        errors = []
                        page.on('pageerror', lambda error: errors.append(str(error)))
                        page.set_content(html, wait_until='load')
                        page.evaluate("setMapTab('keyboard');openVirtualInputModal(DATA.keyboard_layout.keys.find(k=>k.physical_id==='End'))")
                        page.evaluate("""()=>{window.nativeDispatch=[];window.lateClicks=0;
                            nativeRemapRequest=remove=>nativeDispatch.push(remove);
                            document.getElementById('virtualInputRemove').addEventListener('click',()=>lateClicks++);
                        }""")
                        expect(page.locator('#virtualInputRemove')).to_be_visible()
                        page.locator('#virtualInputRemove').click()
                        self.assertEqual(page.evaluate('[nativeDispatch,lateClicks]'), [[True], 0])
                        self.assertEqual(errors, [])
                        page.close()
                        self.assertEqual(files(root), after)
                        select = choose_active_device if family == 'v1' else v2_hardware_manage.select_v2_hardware
                        select(pid, kind='keyboard', layout_id='Desktop', expected_id='Laptop')
                        html, _, _, _ = preview(pid)
                        page = browser.new_page(viewport={'width': 1360, 'height': 1000})
                        errors = []
                        page.on('pageerror', lambda error: errors.append(str(error)))
                        page.set_content(html, wait_until='load')
                        page.evaluate("setGeneralSettings({language:'it-IT'});setMapTab('keyboard')")
                        page.evaluate("openVirtualInputModal(DATA.keyboard_layout.keys.find(k=>k.physical_id==='End'))")
                        fkeys = page.locator('#nativeRemapFKeys')
                        pick = page.locator('#nativeRemapPick')
                        flag = page.locator('#nativeRemapLayoutOnly')
                        expect(fkeys).to_be_disabled()
                        expect(pick).to_be_disabled()
                        for loc in sorted((ROOT / 'app/localization').glob('*.json')):
                            catalog = json.loads(loc.read_text('utf-8'))
                            page.evaluate('(loc)=>{setGeneralSettings({language:loc});nativeRemapScopeRefresh()}', loc.stem)
                            expect(page.locator('#nativeRemapFKeysTip')).to_have_attribute('title', catalog['ui.native_remap.scope_blocked'])
                            expect(page.locator('#nativeRemapPickTip')).to_have_attribute('title', catalog['ui.native_remap.scope_blocked'])
                        flag.check()
                        expect(fkeys).to_be_enabled()
                        expect(pick).to_be_enabled()
                        self.assertEqual(errors, [])
                        page.close()
            finally:
                browser.close()


    def test_ui_scoped_details_and_hardware_drafts(self):
        """UI-01–06/09/10: presentation must not change stored remaps or layouts."""
        with sync_playwright() as pw:
            options = {'headless': True}
            if os.environ.get('AHKMAP_CHROMIUM'):
                options['executable_path'] = os.environ['AHKMAP_CHROMIUM']
            browser = pw.chromium.launch(**options)
            try:
                for family in ('v1', 'v2'):
                    with self.subTest(family=family), disposable(), simulated_ahk():
                        pid, root = project(family)
                        add_layouts(root)
                        extend_mouse_fixture(root)
                        for kind, ident in [('Keyboards','Laptop'),('Mice','Mouse')]:
                            p = root / f'Hardware/Layouts/{kind}/{ident}.json'
                            layout = json.loads(p.read_text('utf-8'))
                            layout['name'] = 'LongDeviceName' * 8
                            p.write_text(json.dumps(layout), encoding='utf-8')
                        # A distinct mouse layout with the same physical button
                        # supplies a real scoped/global conflict, not a fake UI state.
                        other_mouse = json.loads((root/'Hardware/Layouts/Mice/Mouse.json').read_text('utf-8'))
                        other_mouse.update(id='OtherMouse',name='Other mouse')
                        (root/'Hardware/Layouts/Mice/OtherMouse.json').write_text(json.dumps(other_mouse),encoding='utf-8')
                        records = [dict(physical='End',source='End',target='F14',keyboard_id='Laptop'),
                                   dict(physical='Home',source='Home',target='F16'),
                                   dict(physical='rbutton',source='RButton',target='F18',device='mouse',mouse_id='Mouse'),
                                   dict(physical='mbutton',source='MButton',target='F20',device='mouse'),
                                   dict(physical='xbutton1',source='XButton1',target='F21',device='mouse',mouse_id='OtherMouse')]
                        (root / rem.SOURCE).write_bytes(rem.render(records, family))
                        main = root / 'AHK/Main.ahk'
                        main.write_bytes(main.read_bytes() + b'\n' + rem.INCLUDE.encode() + b'\n')
                        html, _, _, _ = preview(pid)
                        before = files(root)
                        page = browser.new_page(viewport={'width':1360,'height':1000})
                        errors = []
                        page.on('pageerror', lambda e: errors.append(str(e)))
                        try:
                            page.set_content(html,wait_until='load')
                            for kind, source, target in [('keyboard','End','F14'),('mouse','RButton','F18')]:
                                page.evaluate("([kind,source])=>{setMapTab(kind);activeModifiers.clear();selectedKey=source;rerender()}",[kind,source])
                                scope = page.locator('#detail .detailRemapScope')
                                expect(scope).to_be_visible()
                                expect(page.locator('#detail .detailKeycaps .detailRemapScope')).to_have_count(0)
                                expect(page.locator('#detail #openVirtualInput')).to_be_enabled()
                                for loc in sorted((ROOT/'app/localization').glob('*.json')):
                                    catalog=json.loads(loc.read_text('utf-8'))
                                    page.evaluate('(loc)=>{setGeneralSettings({language:loc});rerender()}',loc.stem)
                                    expect(scope).to_have_text(catalog['ui.native_remap.'+kind+'_scope_detail'])
                                page.evaluate("setGeneralSettings({language:'it-IT'});rerender()")
                                for width in (1360,480):
                                    page.set_viewport_size({'width':width,'height':1000})
                                    boxes=page.evaluate("""()=>{const r=s=>document.querySelector(s).getBoundingClientRect();return {scope:r('#detail .detailRemapScope').top,actions:r('#detail .detailHeaderButtons').bottom,tiles:r('#detail .detailKeycaps').bottom,actionCenter:(r('#detail .detailHeaderButtons').top+r('#detail .detailHeaderButtons').bottom)/2,tileCenter:(r('#detail .detailKeycaps').top+r('#detail .detailKeycaps').bottom)/2}}""")
                                    self.assertGreaterEqual(boxes['scope']+.5,max(boxes['actions'],boxes['tiles']))
                                    if width == 1360:
                                        self.assertAlmostEqual(boxes['actionCenter'],boxes['tileCenter'],delta=1,
                                                               msg=f'{kind}: scoped actions must align to the center of the tiles')
                                page.set_viewport_size({'width':1360,'height':1000})
                                page.locator('#detail #openVirtualInput').click()
                                expect(page.locator('#nativeRemapLayoutOnly')).to_be_checked()
                                expect(page.locator('#nativeRemapScopeName')).to_have_text('LongDeviceName'*8)
                                expect(page.locator('#nativeRemapScopeId')).to_have_text('Laptop' if kind=='keyboard' else 'Mouse')
                                for loc in sorted((ROOT/'app/localization').glob('*.json')):
                                    catalog=json.loads(loc.read_text('utf-8'))
                                    page.evaluate('(loc)=>setGeneralSettings({language:loc})',loc.stem)
                                    expect(page.locator('label[for="nativeRemapLayoutOnly"] span')).to_have_text(catalog['ui.native_remap.'+('layout_only' if kind=='keyboard' else 'mouse_layout_only')])
                                page.keyboard.press('Escape')
                                global_source='Home' if kind=='keyboard' else 'MButton'
                                page.evaluate('(source)=>{selectedKey=source;rerender()}',global_source)
                                expect(scope).to_have_count(0)
                                expect(page.locator('#detail #openVirtualInput')).to_be_enabled()
                                global_boxes=page.evaluate("""()=>{const r=s=>document.querySelector(s).getBoundingClientRect();return ['#detail .detailHeaderButtons','#detail .detailKeycaps'].map(s=>(r(s).top+r(s).bottom)/2)}""")
                                self.assertAlmostEqual(*global_boxes,delta=1,msg=f'{kind}: global actions must retain center alignment')
                                badge=page.locator('#keyboard .ahkmapVirtualIndicator' if kind=='keyboard' else '#mouseGrid .mouseNativeRemapBadge')
                                self.assertIn('→ '+target,badge.all_text_contents())
                                if kind=='keyboard':
                                    page.evaluate('openKeyboardConfigurator()')
                                    expect(page.locator('#keyboardEditorSvg .ahkmapVirtualIndicator')).to_have_count(0)
                                    self.assertTrue(page.evaluate('JSON.stringify(keyboardEditorState)===JSON.stringify(KEYBOARD_LAYOUT)'))
                                    page.evaluate('reallyCloseKeyboardConfigurator();openKeyboardConfigurator()')
                                    expect(page.locator('#keyboardEditorSvg .ahkmapVirtualIndicator')).to_have_count(0)
                                    page.evaluate('reallyCloseKeyboardConfigurator()')
                                else:
                                    page.evaluate('openMouseConfigurator()')
                                    expect(page.locator('#mouseConfigurator .mouseNativeRemapBadge')).to_have_count(0)
                                    self.assertTrue(page.evaluate('JSON.stringify(mouseCfgState.controls)===JSON.stringify(MOUSE_LAYOUT.controls)'))
                                    page.evaluate('mouseCfgReallyClose();openMouseConfigurator()')
                                    expect(page.locator('#mouseConfigurator .mouseNativeRemapBadge')).to_have_count(0)
                                    page.evaluate('mouseCfgReallyClose()')
                                self.assertIn('→ '+target,badge.all_text_contents())
                            # The other layout owns a scoped remap for Back. The
                            # current layout can create a scoped one, but not a
                            # global one. Both destination controls must agree.
                            page.evaluate("setMapTab('mouse');activeModifiers.clear();selectedKey='XButton1';rerender()")
                            page.locator('#detail #openVirtualInput').click()
                            flag=page.locator('#nativeRemapLayoutOnly')
                            expect(flag).to_be_checked()
                            selects=[page.locator('#nativeRemapFKeys'),page.locator('#nativeRemapMouseTarget')]
                            pickers=[page.locator('#nativeRemapPick'),page.locator('#nativeRemapMousePick')]
                            conflict=page.locator('#nativeRemapScopeConflict')
                            expect(conflict).to_be_hidden()
                            for control in selects+pickers:expect(control).to_be_enabled()
                            flag.uncheck()
                            expect(conflict).to_be_visible()
                            expect(page.locator('#virtualInputSave')).to_be_disabled()
                            for control in selects+pickers:expect(control).to_be_disabled()
                            for prop in ('opacity','color','backgroundColor','cursor'):
                                self.assertEqual(*(control.evaluate('(el,p)=>getComputedStyle(el)[p]',prop) for control in selects),msg=prop)
                            expect(selects[1]).to_have_css('opacity','0.45')
                            self.assertTrue(conflict.evaluate("el=>{const sample=document.createElement('span');sample.style.color='var(--warn)';el.append(sample);const same=getComputedStyle(sample).color===getComputedStyle(el).color;sample.remove();return same;}"))
                            flag.check()
                            expect(conflict).to_be_hidden()
                            for control in selects+pickers:expect(control).to_be_enabled()
                            expect(selects[1]).to_have_css('opacity','1')
                            page.keyboard.press('Escape')
                            self.assertEqual(errors,[])
                            self.assertEqual(files(root),before)
                            print(f'Scoped details and hardware drafts {family}: PASS',flush=True)
                        finally:
                            page.close()
            finally:
                browser.close()

    def test_ui_new_file_category(self):
        """UI-07/08: one authoritative new-file Category; restore existing-file controls."""
        with sync_playwright() as pw:
            options={'headless':True}
            if os.environ.get('AHKMAP_CHROMIUM'):options['executable_path']=os.environ['AHKMAP_CHROMIUM']
            browser=pw.chromium.launch(**options)
            try:
                for family in ('v1','v2'):
                    with self.subTest(family=family),disposable(),simulated_ahk():
                        pid,root=project(family);add_layouts(root)
                        # The default project has no eligible Hotkeys file. Seed
                        # real linked files in both categories, not fake options.
                        for rel in ('Hotkeys/Global.ahk','Apps/Example.ahk'):
                            source=root/'AHK'/rel
                            source.parent.mkdir(parents=True,exist_ok=True)
                            source.write_text('; synthetic\n',encoding='utf-8')
                        main=root/'AHK/Main.ahk'
                        main.write_bytes(main.read_bytes()+b'\n#Include %A_ScriptDir%\\Hotkeys\\Global.ahk\n#Include %A_ScriptDir%\\Apps\\Example.ahk\n')
                        html,_,_,_=preview(pid);before=files(root)
                        page=browser.new_page(viewport={'width':1360,'height':1000});errors=[]
                        page.on('pageerror',lambda e:errors.append(str(e)))
                        try:
                            page.set_content(html,wait_until='load')
                            page.evaluate("setMapTab('keyboard');activeModifiers.clear();openAddHotkeyModal('p')")
                            expect(page.locator('#addHotkeyModal')).to_be_visible()
                            page.locator('#addHotkeyCode').fill('MsgBox, Probe' if family=='v1' else 'MsgBox("Probe")')
                            upper=page.locator('#addHotkeyCategory');file=page.locator('#addHotkeyFile');lower=page.locator('#addHotkeyNewFolder')
                            expect(file).to_have_value('AHK/Hotkeys/Global.ahk')
                            expect(upper).to_be_enabled()
                            file.select_option('__new__')
                            expect(upper).to_be_disabled();expect(page.locator('#addHotkeyContext')).to_be_disabled()
                            expect(upper).to_have_value('Hotkeys');expect(lower).to_have_value('')
                            expect(lower).to_be_enabled()
                            expect(page.locator('#addHotkeyNewContext')).to_have_value('')
                            self.assertEqual(page.evaluate("getComputedStyle(document.getElementById('addHotkeyNewFolder')).color"),page.evaluate("getComputedStyle(document.getElementById('addHotkeyNewContext')).color"))
                            page.locator('#addHotkeyNewContext').select_option('Global')
                            page.locator('#addHotkeyNewName').fill('UIProbe')
                            expect(page.locator('#saveHotkeyEditor')).to_be_disabled()
                            expect(page.locator('#saveHotkeyEditor')).to_be_disabled()
                            for category in ('Apps','Hotkeys'):
                                lower.select_option('AHK/'+category)
                                expect(upper).to_have_value(category);expect(upper).to_be_disabled()
                                page.evaluate("()=>{const el=document.getElementById('addHotkeyCategory');el.value=el.value==='Apps'?'Hotkeys':'Apps';el.dispatchEvent(new Event('change',{bubbles:true}));}")
                                expect(upper).to_have_value(category);expect(lower).to_have_value('AHK/'+category)
                                page.evaluate('setHotkeyEditorBusy(true);setHotkeyEditorBusy(false)')
                                expect(upper).to_be_disabled();expect(upper).to_have_value(category)
                                page.evaluate("setGeneralSettings({language:'it-IT'})")
                                expect(upper).to_be_disabled();expect(upper).to_have_value(category)
                            page.locator('#addHotkeyNewContext').select_option('Global')
                            page.locator('#addHotkeyNewName').fill('UIProbe')
                            expect(page.locator('#saveHotkeyEditor')).to_be_enabled()
                            existing=page.evaluate("[...document.getElementById('addHotkeyFile').options].find(o=>o.value.endsWith('.ahk'))?.value")
                            self.assertTrue(existing)
                            file.select_option(existing)
                            expect(upper).to_be_enabled();expect(upper).to_have_value(existing.split('/')[1])
                            expect(page.locator('#addHotkeyContext')).to_be_enabled()
                            # Enter + New from Apps: retain the browse category,
                            # but require an explicit destination choice.
                            upper.select_option('Apps')
                            file.select_option('AHK/Apps/Example.ahk')
                            file.select_option('__new__');expect(upper).to_be_disabled()
                            expect(upper).to_have_value('Apps');expect(lower).to_have_value('')
                            expect(file.locator('option[value="AHK/Hotkeys/Global.ahk"]')).to_have_count(0)
                            expect(file.locator('option[value="AHK/Apps/Example.ahk"]')).to_have_count(1)
                            lower.select_option('AHK/Hotkeys');expect(upper).to_have_value('Hotkeys')
                            lower.select_option('AHK/Apps');expect(upper).to_have_value('Apps')
                            page.locator('#addHotkeyCancel').click()
                            expect(page.locator('#addHotkeyModal')).to_be_hidden()
                            self.assertEqual(files(root),before);self.assertEqual(errors,[])
                            # An empty Apps category automatically enters + New.
                            (root/'AHK/Apps/Example.ahk').unlink()
                            main.write_bytes(main.read_bytes().replace(b'#Include %A_ScriptDir%\\Apps\\Example.ahk\n',b''))
                            empty_html,_,_,_=preview(pid)
                            fresh=browser.new_page(viewport={'width':1360,'height':1000})
                            try:
                                fresh.set_content(empty_html,wait_until='load')
                                fresh.evaluate("setMapTab('keyboard');activeModifiers.clear();openAddHotkeyModal('p')")
                                fresh.locator('#addHotkeyCategory').select_option('Apps')
                                expect(fresh.locator('#addHotkeyFile')).to_have_value('__new__')
                                expect(fresh.locator('#addHotkeyCategory')).to_have_value('Apps')
                                expect(fresh.locator('#addHotkeyCategory')).to_be_disabled()
                                expect(fresh.locator('#addHotkeyNewFolder')).to_have_value('')
                                expect(fresh.locator('#addHotkeyNewFolder')).to_be_enabled()
                                expect(fresh.locator('#addHotkeyNewContext')).to_have_value('')
                                expect(fresh.locator('#saveHotkeyEditor')).to_be_disabled()
                                fresh.locator('#addHotkeyNewFolder').select_option('AHK/Hotkeys')
                                expect(fresh.locator('#addHotkeyCategory')).to_have_value('Hotkeys')
                                fresh.locator('#addHotkeyFile').select_option('AHK/Hotkeys/Global.ahk')
                                expect(fresh.locator('#addHotkeyCategory')).to_be_enabled()
                            finally:fresh.close()
                            print(f'New-file Category {family}: PASS',flush=True)
                        finally:page.close()
            finally:browser.close()


if __name__ == '__main__':
    unittest.main(verbosity=2)
