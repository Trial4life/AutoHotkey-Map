"""C35: explicit RAlt/Alt Gr role + conditional ISO Enter in shared preview.

Patch only disposable HTML after the preserved historical builder has run.
Historical labels migrate in memory only; explicit flags always win.
"""

def _one(html: str, before: str, after: str) -> str:
    if html.count(before) != 1:
        raise RuntimeError('C35 keyboard flags UI contract changed: ' + before[:90])
    return html.replace(before, after, 1)


def apply_shared_keyboard_role_flags(html: str) -> str:
    html = _one(html,
        "const layout=Array.isArray(KEYBOARD_LAYOUT.keys)?KEYBOARD_LAYOUT.keys:[];",
        """const layout=Array.isArray(KEYBOARD_LAYOUT.keys)?KEYBOARD_LAYOUT.keys:[];
// Pre-C35 layouts: migrate only this in-memory preview data. Never persist
// without the user's explicit layout Save. Stored true/false always wins.
for(const item of layout){
  if(String(item?.input||'').trim().toLowerCase()!=='ralt')continue;
  if(typeof item.alt_gr!=='boolean')
    item.alt_gr=/^alt\\s*gr$/i.test(String(item.label||'').trim()) ||
      /^alt\\s*gr$/i.test(String(item.display_name||'').trim());
}""")
    html = _one(html,
        '          <label class="editorCheckRow"><input id="cfgKeyIsoEnter" type="checkbox"><span data-i18n="ui.iso_enter_shape">Forma ISO Enter</span></label>',
        '''          <label class="editorCheckRow" id="editorAltGrOption" hidden><input id="cfgKeyAltGr" type="checkbox"><span data-i18n="ui.alt_gr_key">Alt Gr</span></label>
          <label class="editorCheckRow" id="editorIsoEnterOption"><input id="cfgKeyIsoEnter" type="checkbox"><span data-i18n="ui.iso_enter_shape">Forma ISO Enter</span></label>''')
    html = _one(html, '.editorCheckRow input[type=checkbox]{', '.editorCheckRow[hidden]{display:none!important}.editorCheckRow input[type=checkbox]{')
    before = '''  const physical=String(item?.physical_id||'');
  const physicalMap={
    ControlLeft:{token:'LCtrl',label:'LCtrl'},
    ControlRight:{token:'RCtrl',label:'RCtrl'},
    ShiftLeft:{token:'LShift',label:'LShift'},
    ShiftRight:{token:'RShift',label:'RShift'},
    AltLeft:{token:'LAlt',label:'LAlt'},
    MetaLeft:{token:'LWin',label:'LWin'},
    MetaRight:{token:'RWin',label:'RWin'}
  };
  if(physical==='AltRight'){
    const label=String(item?.label||'').replace(/\\s+/g,'').toLowerCase();
    const displayed=String(layoutProp(item,'display_name','displayName')||'').replace(/\\s+/g,'').toLowerCase();
    const input=String(inputValue||'').toLowerCase();
    if(label==='altgr'||displayed==='altgr'||input==='altgr')return {token:'AltGr',label:'AltGr'};
    if(label==='alt'||label==='ralt'||displayed==='alt'||displayed==='ralt')return {token:'RAlt',label:'RAlt'};
    return profileUsesAltGr(KEYBOARD_LAYOUT)
      ? {token:'AltGr',label:'AltGr'}
      : {token:'RAlt',label:'RAlt'};
  }
  const input=virtualInputForItem(item)?.target||String(inputValue||'');
  // Custom modifiers are *only* the prefixes currently bound in KeymapsData.
  // In particular F14/F24 cease to be modifiers as soon as their last
  // binding is removed, even if static hotkeys still use their names.
  const dynamic=(DATA.keymap_editor?.custom_bindings||[]).some(x=>x.trigger===input);
  if(dynamic && !physicalMap[physical])return {token:input,label:input};
  return physicalMap[physical]||MODIFIER_KEYS[input]||null;'''
    after = '''  const input=String(inputValue||item?.input||'').trim();
  // AltGr is a logical modifier alias, not a standalone AHK key name.
  // Recognize it without rewriting the layout or its editor draft.
  if(input.toLowerCase()==='altgr')return {token:'AltGr',label:'AltGr'};
  if(input.toLowerCase()==='ralt')return item.alt_gr===true
    ? {token:'AltGr',label:'AltGr'} : {token:'RAlt',label:'RAlt'};
  // AHK input, not key legend, language profile or physical position, owns
  // Ctrl/Shift/Win/ordinary-Alt selection too.
  const aliases={
    lcontrol:'LCtrl',lctrl:'LCtrl',rcontrol:'RCtrl',rctrl:'RCtrl',ctrl:'Ctrl',control:'Ctrl',
    lshift:'LShift',rshift:'RShift',shift:'Shift',
    lalt:'LAlt',alt:'Alt',lwin:'LWin',rwin:'RWin',win:'Win'
  };
  const token=aliases[input.toLowerCase()];
  if(token)return {token,label:token};
  // Explicit KeymapsData trigger identities remain distinct.
  const dynamic=(DATA.keymap_editor?.custom_bindings||[]).some(x=>x.trigger===input);
  if(dynamic)return {token:input,label:input};
  return null;'''
    html = _one(html, before, after)
    html = _one(html,
        "  document.getElementById('cfgKeyIsoEnter').checked=!!key.iso_enter;",
        """  const isRAlt=String(key.input||'').trim().toLowerCase()==='ralt';
  const isEnter=String(key.input||'').trim().toLowerCase()==='enter';
  document.getElementById('editorAltGrOption').hidden=!isRAlt;
  document.getElementById('cfgKeyAltGr').checked=isRAlt&&key.alt_gr===true;
  document.getElementById('editorIsoEnterOption').hidden=!isEnter;
  document.getElementById('cfgKeyIsoEnter').checked=isEnter&&!!key.iso_enter;""")
    html = _one(html,
        "  document.getElementById('editorIsoFields').style.display=key.iso_enter?'grid':'none';",
        "  document.getElementById('editorIsoFields').style.display=isEnter&&key.iso_enter?'grid':'none';")
    html = _one(html,
        'function syncKeyboardEditorInspector(){',
        '''function clearIsoEnterOnInputChange(k){
  if(!k.iso_enter)return;
  // C36: return the ISO Enter to a standard 2.25u by 1u ANSI-style
  // rectangle, not the inherited 1u fallback from the original editor.
  delete k.iso_enter;delete k.top_w;delete k.bottom_w;delete k.stem_w;delete k.stem_offset;
  k.w=2.25;k.h=1;
  delete k._editor_restore_w;delete k._editor_restore_h;
  clampKeyboardEditorKey(k);
}
function syncKeyboardEditorInspector(){''')
    html = _one(html,
        "bindEditorField('cfgKeyInput',el=>mutateSelectedEditorKey(k=>{if(k.configurable!==false)k.input=el.value.trim()}));",
        """bindEditorField('cfgKeyInput',el=>mutateSelectedEditorKey(k=>{
    if(k.configurable===false)return;
    const old=String(k.input||'').trim().toLowerCase();
    k.input=el.value.trim();
    const input=k.input.toLowerCase();
    if(input!=='ralt')delete k.alt_gr;
    else if(old!=='ralt')k.alt_gr=false;
    if(input!=='enter')clearIsoEnterOnInputChange(k);
  }));""")
    html = _one(html,
        "  document.getElementById('cfgKeyConfigurable').addEventListener('change',e=>mutateSelectedEditorKey(k=>{if(e.target.checked)k.configurable=false;else delete k.configurable}));",
        """  document.getElementById('cfgKeyAltGr').addEventListener('change',e=>mutateSelectedEditorKey(k=>{
    if(String(k.input||'').trim().toLowerCase()!=='ralt')return;
    k.alt_gr=Boolean(e.target.checked);
    // C37: a direct role checkbox click deliberately selects the canonical
    // visual legend. The separate label field remains fully editable later.
    k.label=k.alt_gr?'Alt Gr':'Alt';
    keyboardDraftRekey(k);
  }));
  document.getElementById('cfgKeyConfigurable').addEventListener('change',e=>mutateSelectedEditorKey(k=>{if(e.target.checked)k.configurable=false;else delete k.configurable}));""")
    # The historical editor independently handles an explicit uncheck. Patch
    # only that branch in the disposable HTML; keep the builder byte-identical.
    html = _one(html,
        """    }else{
      const restoreW=Number(k._editor_restore_w),restoreH=Number(k._editor_restore_h);
      delete k.iso_enter;delete k.top_w;delete k.bottom_w;delete k.stem_w;delete k.stem_offset;
      k.w=Number.isFinite(restoreW)&&restoreW>0?restoreW:1;
      k.h=Number.isFinite(restoreH)&&restoreH>0?restoreH:1;
      delete k._editor_restore_w;delete k._editor_restore_h;
    }
    clampKeyboardEditorKey(k);""",
        """    }else{
      // C36: a rectangular Enter is always 2.25u x 1u after unchecking.
      delete k.iso_enter;delete k.top_w;delete k.bottom_w;delete k.stem_w;delete k.stem_offset;
      k.w=2.25;k.h=1;
      delete k._editor_restore_w;delete k._editor_restore_h;
    }
    clampKeyboardEditorKey(k);""")
    html = _one(html,
        "if(key.iso_enter){const top=isoEnterTopWidthU(key),bottom=isoEnterBottomWidthU(key);",
        """if(key.alt_gr!==undefined&&(typeof key.alt_gr!=='boolean'||input.toLowerCase()!=='ralt'))return `${id}: ${t('ui.keyboard.alt_gr_requires_ralt')}`;
    if(key.iso_enter&&input.toLowerCase()!=='enter')return `${id}: ${t('ui.keyboard.iso_enter_requires_enter')}`;
    if(key.iso_enter){const top=isoEnterTopWidthU(key),bottom=isoEnterBottomWidthU(key);""")
    return html
