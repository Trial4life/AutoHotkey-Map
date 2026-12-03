"""C52: correct native hotkey notation for source-owned extra modifiers.

Only the disposable shared preview is patched. The original legacy builder is
never edited. F-key layer selection must not propose an impossible `F19 & A`
when the virtual bridge is sending native Ctrl/Win/AltGr key-down events.
"""

def patch_c52(html: str) -> str:
    old = """  const special=mods.filter(m=>customTokens.has(m));
  const regular=mods.filter(m=>!customTokens.has(m));"""
    new = """  const extraNative=new Map((DATA.keymap_editor?.standard_extra_owned||[])
    .map(x=>[x.trigger,{Shift:'+',Ctrl:'^',Win:'#',Alt:'!',AltGr:'<^>!',ShiftAltGr:'+<^>!'}[x.kind]]));
  const special=mods.filter(m=>customTokens.has(m)&&!extraNative.has(m));
  const regular=mods.filter(m=>!customTokens.has(m)||extraNative.has(m));"""
    if html.count(old)!=1:raise RuntimeError('C52 native modifier combo signature changed')
    html=html.replace(old,new,1)
    old="  let prefix=regular.map(m=>symbols[m]||'').join('');"
    new="  let prefix=regular.map(m=>extraNative.get(m)||symbols[m]||'').join('');"
    if html.count(old)!=1:raise RuntimeError('C52 native modifier prefix signature changed')
    html=html.replace(old,new,1)
    old="  return [...activeModifiers].map(t=>labels[t]||t).join(' + ');"
    new="""  const extras=new Map((DATA.keymap_editor?.standard_extra_owned||[])
    .map(x=>[x.trigger,x.kind==='ShiftAltGr'?'Shift + AltGr':x.kind]));
  return [...activeModifiers].map(t=>extras.has(t)?extras.get(t)+' ('+t+')':labels[t]||t).join(' + ');"""
    if html.count(old)!=1:raise RuntimeError('C52 layer label signature changed')
    html=html.replace(old,new,1)
    # Native modifier hotkeys should be found in the same selected layer,
    # although their actual AHK source uses ^/#/<^>! rather than Fxx & ... .
    before="""  const entryMods=(e.modifiers||[]).map(normalizeModifierToken);
  const selectors=[...activeModifiers];"""
    after="""  const entryMods=(e.modifiers||[]).map(normalizeModifierToken);
  const nativeByTrigger=new Map((DATA.keymap_editor?.standard_extra_owned||[])
    .map(x=>[x.trigger,x.kind]));
  const selectors=[...activeModifiers].flatMap(token=>{
    const kind=nativeByTrigger.get(token);
    return kind==='ShiftAltGr'?['Shift','AltGr']:[kind||token];
  });"""
    if html.count(before)!=1:raise RuntimeError('C52 native active-hotkeys signature changed')
    html=html.replace(before,after,1)
    before="  return [...activeModifiers].map(t=>labels[t]||t).concat([keyDisplayName(key)]);"
    after="""  const extras=new Map((DATA.keymap_editor?.standard_extra_owned||[])
    .map(x=>[x.trigger,x.kind==='ShiftAltGr'?'Shift + AltGr':x.kind]));
  return [...activeModifiers].map(t=>extras.has(t)?extras.get(t)+' ('+t+')':labels[t]||t)
    .concat([keyDisplayName(key)]);"""
    if html.count(before)!=1:raise RuntimeError('C52 native combo-label signature changed')
    html=html.replace(before,after,1)
    return html
