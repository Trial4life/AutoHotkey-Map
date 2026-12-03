"""Step 05.C33: layout-aware modifier-first patch for the disposable, shared Map preview.

The original legacy builder is kept byte-identical. Every expected insertion
point is checked; incompatible upstream changes fail the preview closed.
This module never touches project sources, keymaps or AHK interpreter calls.
"""


def _one(html: str, before: str, after: str) -> str:
    if html.count(before) != 1:
        raise RuntimeError('C33 shared modifier UI signature changed; refusing preview patch')
    return html.replace(before, after, 1)


def apply_shared_modifier_selection(html: str) -> str:
    # A generic family token is only meaningful when a physical key in the
    # currently selected keyboard actually supplies that modifier. AltGr is
    # independent from Alt even when its valid physical AHK input is RAlt.
    anchor = "function normKey(k){return (k||'').toLowerCase()}"
    helper = '''const GENERIC_MODIFIER_FAMILIES={
  LCtrl:'Ctrl',RCtrl:'Ctrl',LShift:'Shift',RShift:'Shift',
  LAlt:'Alt',RAlt:'Alt',LWin:'Win',RWin:'Win'
};
function modifierFamily(token){return GENERIC_MODIFIER_FAMILIES[token]||null;}
function availableFamilySides(family){
  return [...new Set(layout.filter(item=>item.configurable!==false)
    .map(item=>modifierDefForItem(item,layoutItemInput(item))?.token)
    .filter(token=>modifierFamily(token)===family))];
}
function modifierIsSelected(token){
  return activeModifiers.has(token)||Boolean(modifierFamily(token)&&activeModifiers.has(modifierFamily(token)));
}
function toggleFamilyModifier(token){
  const family=modifierFamily(token),sides=availableFamilySides(family);
  if(!family||!sides.includes(token))return false;
  const wasGeneric=activeModifiers.has(family);
  const wasSpecific=activeModifiers.has(token);
  sides.forEach(side=>activeModifiers.delete(side));
  activeModifiers.delete(family);
  // C33: first click selects GENERIC and highlights all physically available
  // sides; the next click selects the CLICKED physical side; third turns off.
  // Clicking the opposite side from a directional state restarts GENERIC.
  // With one physical key there is no useful directional intermediate step.
  if(!wasGeneric&&!wasSpecific)activeModifiers.add(family);
  else if(wasGeneric&&sides.length>1)activeModifiers.add(token);
  return true;
}

'''
    html = _one(html, anchor, helper + anchor)
    # Keyboard labels describe the hardware intent. AltGr is NOT a valid
    # standalone AHK input key name: preserve RAlt input, use the semantic
    # modifier token AltGr for UI and the <^>! hotkey prefix only.
    html = _one(html,
        """  if(physical==='AltRight'){
    return profileUsesAltGr(KEYBOARD_LAYOUT)
      ? {token:'AltGr',label:'AltGr'}
      : {token:'RAlt',label:'RAlt'};
  }""",
        """  if(physical==='AltRight'){
    const label=String(item?.label||'').replace(/\\s+/g,'').toLowerCase();
    const displayed=String(layoutProp(item,'display_name','displayName')||'').replace(/\\s+/g,'').toLowerCase();
    const input=String(inputValue||'').toLowerCase();
    if(label==='altgr'||displayed==='altgr'||input==='altgr')return {token:'AltGr',label:'AltGr'};
    if(label==='alt'||label==='ralt'||displayed==='alt'||displayed==='ralt')return {token:'RAlt',label:'RAlt'};
    return profileUsesAltGr(KEYBOARD_LAYOUT)
      ? {token:'AltGr',label:'AltGr'}
      : {token:'RAlt',label:'RAlt'};
  }""")
    # Keep a clear distinction in the actual Layer attivo label.
    html = _one(html, "    LShift:'Shift',RShift:'RShift',", "    LShift:'LShift',RShift:'RShift',Shift:'Shift',")
    html = _one(html, "    LCtrl:'LCtrl',RCtrl:'RCtrl',", "    LCtrl:'LCtrl',RCtrl:'RCtrl',Ctrl:'Ctrl',")
    html = _one(html, "    LAlt:'Alt',RAlt:'RAlt',AltGr:'AltGr',", "    LAlt:'LAlt',RAlt:'RAlt',Alt:'Alt',AltGr:'AltGr',")
    html = _one(html, "    LWin:'Win',RWin:'RWin',", "    LWin:'LWin',RWin:'RWin',Win:'Win',")
    # The combo preview must use the same generic token shown by the label.
    html = _one(html, "    LCtrl:'LCtrl', RCtrl:'RCtrl',", "    LCtrl:'LCtrl', RCtrl:'RCtrl', Ctrl:'Ctrl',")
    html = _one(html, "    LShift:'LShift', RShift:'RShift',", "    LShift:'LShift', RShift:'RShift', Shift:'Shift',")
    html = _one(html, "    LAlt:'LAlt', RAlt:'RAlt', AltGr:'AltGr',", "    LAlt:'LAlt', RAlt:'RAlt', Alt:'Alt', AltGr:'AltGr',")
    html = _one(html, "    LWin:'LWin', RWin:'RWin', F24:'F24',", "    LWin:'LWin', RWin:'RWin', Win:'Win', F24:'F24',")
    html = _one(html,
        "    LCtrl:'<^', RCtrl:'>^',\n    LShift:'<+', RShift:'>+',\n    LAlt:'<!', RAlt:'>!', AltGr:'<^>!',",
        "    LCtrl:'<^', RCtrl:'>^', Ctrl:'^',\n    LShift:'<+', RShift:'>+', Shift:'+',\n    LAlt:'<!', RAlt:'>!', Alt:'!', AltGr:'<^>!',")
    html = _one(html, "    LWin:'<#', RWin:'>#'", "    LWin:'<#', RWin:'>#', Win:'#'")
    # Filtering recognizes generic bindings on either side, without treating
    # AltGr as generic Alt. Existing directional filters remain unchanged.
    html = _one(html,
        "    'LShift':new Set(['Shift','LShift']),",
        "    'Shift':new Set(['Shift','LShift','RShift']),\n    'LShift':new Set(['Shift','LShift']),")
    html = _one(html,
        "    'LCtrl':new Set(['Ctrl','LCtrl']),",
        "    'Ctrl':new Set(['Ctrl','LCtrl','RCtrl']),\n    'LCtrl':new Set(['Ctrl','LCtrl']),")
    html = _one(html,
        "    'LWin':new Set(['Win','LWin']),",
        "    'Win':new Set(['Win','LWin','RWin']),\n    'LWin':new Set(['Win','LWin']),")
    html = _one(html,
        "    'LAlt':new Set(['Alt','LAlt']),",
        "    'Alt':new Set(['Alt','LAlt','RAlt']),\n    'LAlt':new Set(['Alt','LAlt']),")
    old = '''  if(allLayersToggle.checked){
    allLayersToggle.checked=false;
    activeModifiers.clear();
    activeModifiers.add(def.token);
  }else if(activeModifiers.has(def.token)){
    activeModifiers.delete(def.token);
  }else{
    activeModifiers.add(def.token);
  }
'''
    new = '''  if(allLayersToggle.checked){
    allLayersToggle.checked=false;
    activeModifiers.clear();
  }
  if(!toggleFamilyModifier(def.token)){
    if(activeModifiers.has(def.token))activeModifiers.delete(def.token);
    else activeModifiers.add(def.token);
  }
'''
    html = _one(html, old, new)
    html = _one(html,
        "const layerSelected=layerDef && !allLayersToggle.checked && activeModifiers.has(layerDef.token);",
        "const layerSelected=layerDef && !allLayersToggle.checked && modifierIsSelected(layerDef.token);")
    old_restore = '''    const valid=new Set(layout.map(item=>modifierDefForItem(item,layoutItemInput(item))?.token).filter(Boolean));
    activeModifiers.clear();
    for(const token of restoredModifiers){
      if(typeof token==='string'&&valid.has(token))activeModifiers.add(token);
    }'''
    new_restore = '''    const valid=new Set(layout.map(item=>modifierDefForItem(item,layoutItemInput(item))?.token).filter(Boolean));
    for(const family of ['Ctrl','Shift','Alt','Win'])if(availableFamilySides(family).length)valid.add(family);
    activeModifiers.clear();
    for(const token of restoredModifiers){
      if(typeof token==='string'&&valid.has(token))activeModifiers.add(token);
    }
    // Never restore simultaneous specific+generic states for one family.
    for(const family of ['Ctrl','Shift','Alt','Win']){
      if(activeModifiers.has(family))availableFamilySides(family).forEach(side=>activeModifiers.delete(side));
    }'''
    html = _one(html, old_restore, new_restore)
    return html

