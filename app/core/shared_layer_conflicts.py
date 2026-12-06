"""10D-C2: shared picker and virtual-input localization; original builder intact."""
def patch_layer_conflicts(page):
    def one(old,new):
        nonlocal page
        n=page.count(old)
        if n!=1:raise RuntimeError(f'Layer ownership overlay anchor changed ({n}): {old[:100]}')
        page=page.replace(old,new,1)
    one('title="Questi tasti sono usati come prefissi nei file AHK ma non hanno un binding dinamico in KeymapsData."',
        'title="Questi tasti sono usati come prefissi di hotkey personalizzate, ma non hanno un layer associato." data-i18n-title="ui.layer.explicit_only_hint"')
    one(".find(x=>x.physical===pid)||null;", ".find(x=>x.physical===pid&&x.source===String(item?.input||'')&&item?.configurable!==false)||null;")
    one("    found.set(pid,input);", """    const aliases=DATA.keymap_editor?.virtual_inputs||[];
    const own=virtualInputForItem(item);
    if(own){
      if(own.source==='Pause'||aliases.filter(a=>a.target===input).length!==1||
         layout.some(k=>k.configurable!==false&&k.input===input)||
         layout.filter(k=>k.configurable!==false&&k.input===own.source).length!==1)continue;
    }else if(aliases.some(a=>a.target===input||a.physical===pid||a.source===input))continue;
    found.set(pid,input);""")
    one("""  for(const e of DATA.entries||[]){
    if(e.kind!=='hotkey'||e.generated_from)continue;
    const match=/^[*$~]?([A-Za-z0-9]+)\\s*&\\s*\\S+/i.exec(String(e.raw||''));
    if(match)taken.add(match[1]);
  }
  return taken;""", """  const row=layerPickerTargetRow;
  const newCustom=!DATA.v2_index&&layerPickerMode==='create';
  const newNative=!DATA.v2_index&&layerPickerMode==='trigger'&&row&&!row.dataset.trigger&&
    ['ShiftMap','CtrlMap','AltMap','WinMap','AltGrMap','ShiftAltGrMap'].includes(row.querySelector('[data-role="map"]')?.value);
  const aliases=DATA.keymap_editor?.virtual_inputs||[];
  for(const e of DATA.entries||[]){
    if(e.kind!=='hotkey'||e.generated_from)continue;
    const raw=String(e.raw||'');
    for(const match of raw.matchAll(/(?:^|[^A-Za-z0-9_])(F(?:1[3-9]|2[0-4]))(?![A-Za-z0-9_])/gi)){
      const key=match[1].toUpperCase();
      const parsed=/^[~*$]*(F(?:1[3-9]|2[0-4]))\\s*&\\s*([^\\s:]+)$/i.exec(raw);
      const prefix=parsed&&parsed[1].toUpperCase()===key;
      // Prefix usage is not ownership of a layer. An empty custom map can
      // coexist with explicit chords; its writer derives per-layer reservations.
      // Native creation accepts the same bounded simple chords as retargeting.
      // Backend still checks actual scope, source identity and output collision.
      const nativeSuffix=parsed&&/^(?:[A-Za-z0-9]|Home|End|Enter|Space|Tab|Backspace|Esc|Up|Down|Left|Right|PgUp|PgDn|Insert|Delete|Numpad(?:[0-9]|Enter|Add|Sub|Mult|Div|Dot))$/i.test(parsed[2]);
      if(prefix&&(newCustom||(newNative&&nativeSuffix)))continue;
      taken.add(key);
    }
  }
  return taken;""")
    one("matches.length===1&&v.source===matches[0].input", "matches.some(k=>k.physical_id===physical&&v.source===k.input)")
    one("const direct=matches.length===1&&matches[0].physical_id===physical&&aliases.length===0&&", "const direct=matches.some(k=>k.physical_id===physical)&&aliases.length===0&&")
    one("matches.length!==1||matches[0].physical_id!==physical||", "matches.filter(k=>k.physical_id===physical).length!==1||")
    one("!/^F(?:1[3-9]|2[0-4])$/.test(trigger)||matches.length!==1", "!/^F(?:1[3-9]|2[0-4])$/.test(trigger)||matches.filter(k=>k.physical_id===physical).length!==1")
    one("const direct=matches.length===1&&aliases.length===0&&", "const direct=matches.some(k=>k.physical_id===physical)&&alias.length===0&&")
    one("if(direct.length!==1||direct[0].physical_id!==physical){", "if(direct.filter(k=>k.physical_id===physical).length!==1){")
    one("`${item.label||item.input} · tasto fisico ${item.physical_id} · input originale ${item.input}`", "t('ui.virtual_input.subtitle',{label:item.label||item.input,physical:item.physical_id,source:item.input})")
    one('Attenzione:</strong> questa riassegnazione è eseguita da AutoHotkey, non dal firmware. Il tasto originale perde la sua funzione normale (anche con altri modificatori). La compatibilità delle combinazioni deve essere verificata su Windows.', 'Attenzione:</strong> <span data-i18n="ui.virtual_input.full_warning">questa riassegnazione è eseguita da AutoHotkey, non dal firmware. Il tasto originale perde la sua funzione normale (anche con altri modificatori). La compatibilità delle combinazioni deve essere verificata su Windows.</span>')
    one("const unavailable=target!==previous?.target&&(occupied.has(target)||mouseInputs.includes(target));", """const aliases=DATA.keymap_editor?.virtual_inputs||[];
    const shareable=c11ShareableTarget(target);
    const otherAlias=aliases.some(a=>a.physical!==item.physical_id&&a.target===target);
    const mixed=shareable&&(DATA.keymap_editor?.mixed_direct_targets||[]).includes(target);
    const direct=layout.some(k=>k.physical_id!==item.physical_id&&k.input===target);
    let reason='';
    if(target!==previous?.target){
      if(target===item.input||aliases.some(a=>a.source===target))reason='ui.virtual_input.target_chain';
      else if(mouseInputs.includes(target))reason='ui.virtual_input.target_mouse';
      else if(direct&&!mixed)reason='ui.virtual_input.target_direct';
      else if(otherAlias&&!shareable){
        const bound=(DATA.keymap_editor?.custom_bindings||[]).some(b=>b.trigger===target);
        reason=DATA.v2_index?'ui.virtual_input.target_v2':bound?'ui.virtual_input.target_layer':'ui.virtual_input.target_alias';
      }else if(occupied.has(target)&&!(shareable&&otherAlias)&&!(mixed&&direct))reason='ui.layer.in_use_suffix';
    }
    const unavailable=Boolean(reason);""")
    one("option.disabled=unavailable;option.textContent=target+(unavailable?t('ui.layer.in_use_suffix'):'');select.appendChild(option);",
        "option.disabled=unavailable;option.textContent=target+(unavailable?t(reason):(shareable&&otherAlias||mixed&&direct)&&target!==previous?.target?t('ui.virtual_input.target_shared'):'');select.appendChild(option);")
    one("const free=Boolean(alias&&!used.has(alias.target));", """const manual=alias&&(DATA.entries||[]).some(e=>e.kind==='hotkey'&&!e.generated_from&&
        !/MapV2(?:VirtualInputs|CustomLayers|Modifiers|CustomBlock|CustomOutputs)\\.ahk$/i.test(String(e.file||''))&&
        new RegExp('(?:^|[^A-Za-z0-9_])'+alias.target+'(?![A-Za-z0-9_])','i').test(String(e.raw||'')));
      const free=Boolean(alias&&!used.has(alias.target)&&(!manual||alias.target===ignoreTrigger));""")
    # Every locale provides the specific diagnostics. Unknown backend errors stay visible.
    one("function c42VirtualRecover(message,mayRetry){", """function c42VirtualRecover(message,mayRetry){
    const diagnostic=String(message||'');
    if(diagnostic.startsWith('Source key already participates in a manual hotkey'))message=t('ui.virtual_input.source_manual')+(diagnostic.includes(': ')?' ('+diagnostic.split(': ')[1]+')':'');
    else if(diagnostic==='Remove shared direct aliases before changing the named layer type')message=t('ui.layer.c42_bound');
    else if(diagnostic==='Virtual target requires unsupported physical-state, contextual or dynamic hotkey semantics'||diagnostic==='Physical alias with custom outputs or blocker requires conflict review')message=t('ui.virtual_input.bridge_limit');
    else if(diagnostic==='Virtual target has an independent standalone hotkey; manual review required')message=t('ui.virtual_input.standalone_limit');
    else if(diagnostic.startsWith('Virtual target is used by an explicit held combination'))message=t('ui.virtual_input.bridge_limit');
    else if(diagnostic==='An explicit AHK hotkey already owns this output')message=t('ui.layer.projection_output_conflict');
    else if(diagnostic==='Reserve explicit hotkey suffixes before enabling the layer blocker')message=t('ui.layer.projection_block_conflict');
    else if(diagnostic==='Source key is already used by a managed output'||diagnostic==='Virtual source already used by a layer')message=t('ui.virtual_input.source_managed');
    else if(diagnostic==='An explicit hotkey depends on the previous virtual F key')message=t('ui.virtual_input.previous_manual');
    else if(diagnostic==='Virtual F key is used by a layer; remove the layer first')message=t('ui.layer.c42_bound');
    else if(/already (?:in use|assigned|belongs|used)|already has a physical key|occupied by mouse input/.test(diagnostic))message=t('ui.virtual_input.target_occupied');""")
    one("if((direct&&!DATA.keymap_editor?.direct_runtime_ready)||(kind==='Alt'&&!DATA.keymap_editor?.alt_runtime_ready)){", "if(!((DATA.keymap_editor?.standard_projections||[]).some(x=>x.trigger===oldTrigger))&&((direct&&!DATA.keymap_editor?.direct_runtime_ready)||(kind==='Alt'&&!DATA.keymap_editor?.alt_runtime_ready))){")
    return page
