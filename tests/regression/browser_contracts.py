"""Chromium smoke of generated Map; optional dependency, no native AHK.

Uses the actual rendered HTML in a standalone page. Parent-shell integration
and native Windows execution are separate gates, not claimed by this test.
"""
import json
import os
from pathlib import Path
import unittest
from playwright.sync_api import sync_playwright, expect
from contracts import (ROOT, disposable, project, add_layouts, preview,
                       rem, remap_request, simulated_ahk, files,
                       choose_active_device, v2_hardware_manage)


class BrowserContracts(unittest.TestCase):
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
                        self.assertEqual(errors, [])
                        page.close()
                        self.assertEqual(files(root), before)
                        rem.write(pid, remap_request(data, 'F14'), interpreter=Path('mock'))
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
