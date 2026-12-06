"""Chromium smoke of generated Map; optional dependency, no native AHK.

Uses actual rendered HTML in standalone pages and a live local shell.
Native Windows execution is a separate gate.
"""
import json
import os
from pathlib import Path
import time
import unittest
from playwright.sync_api import sync_playwright, expect
from contracts import (ROOT, disposable, project, add_layouts, preview,
                       rem, remap_request, simulated_ahk, files,
                       choose_active_device, v2_hardware_manage, live_shell,
                       assert_remap_commit)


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
    def test_live_native_remap_bridge(self):
        """Real shell, sandboxed preview, HTTP handler and source transaction."""
        with sync_playwright() as pw:
            options = {'headless': True}
            if os.environ.get('AHKMAP_CHROMIUM'):
                options['executable_path'] = os.environ['AHKMAP_CHROMIUM']
            browser = pw.chromium.launch(**options)
            try:
                for family in ('v1', 'v2'):
                    with self.subTest(family=family), live_shell(family) as fixture:
                        pid, root, other_id, other_root, _, url = fixture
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
                            print(f'Live native remap bridge {family}: valid UI write, reload, stale ACK, sender/app/id/inert guards and opaque origin PASS', flush=True)
                        finally:
                            page.close()
            finally:
                browser.close()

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
                            self.assertEqual(errors, [])
                        finally:
                            page.close()
                        self.assertEqual(files(root), before)
                        print(f'Mouse configurator draft lifecycle {family}: PASS', flush=True)
            finally:
                browser.close()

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


if __name__ == '__main__':
    unittest.main(verbosity=2)
