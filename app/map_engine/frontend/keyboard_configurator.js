function renderKeyboardEditor(){
  if(!keyboardEditorState)return;
  const svg=document.getElementById('keyboardEditorSvg');
  svg.classList.toggle('marqueeSelecting',keyboardEditorPointer?.mode==='marquee');
  svg.innerHTML='';
  const geometry=keyboardEditorState.geometry||{};
  const unit=Number(geometry.unit_px)||57;
  const gap=Number(geometry.key_gap_px)||5;
  const startX=Number(geometry.start_x_px)||12;
  const startY=Number(geometry.start_y_px)||14;
  if(!keyboardEditorCanvasViewBox){
    const vb=Array.isArray(geometry.view_box)&&geometry.view_box.length===4?geometry.view_box:[0,0,1235,390];
    keyboardEditorCanvasViewBox=[Number(vb[0])||0,Number(vb[1])||0,Math.max(Number(vb[2])||1235,1400),Math.max(Number(vb[3])||390,520)];
  }
  svg.setAttribute('viewBox',keyboardEditorCanvasViewBox.join(' '));

  const defs=document.createElementNS(NS,'defs');
  const minor=document.createElementNS(NS,'pattern');minor.setAttribute('id','editorMinorGrid');minor.setAttribute('x',String(startX));minor.setAttribute('y',String(startY));minor.setAttribute('width',String(unit/4));minor.setAttribute('height',String(unit/4));minor.setAttribute('patternUnits','userSpaceOnUse');
  const minorPath=document.createElementNS(NS,'path');minorPath.setAttribute('d',`M ${unit/4} 0 L 0 0 0 ${unit/4}`);minorPath.setAttribute('fill','none');minorPath.setAttribute('class','editorGridMinor');minor.appendChild(minorPath);
  const major=document.createElementNS(NS,'pattern');major.setAttribute('id','editorMajorGrid');major.setAttribute('x',String(startX));major.setAttribute('y',String(startY));major.setAttribute('width',String(unit));major.setAttribute('height',String(unit));major.setAttribute('patternUnits','userSpaceOnUse');
  const majorPath=document.createElementNS(NS,'path');majorPath.setAttribute('d',`M ${unit} 0 L 0 0 0 ${unit}`);majorPath.setAttribute('fill','none');majorPath.setAttribute('class','editorGridMajor');major.appendChild(majorPath);
  defs.appendChild(minor);defs.appendChild(major);svg.appendChild(defs);
  const bg1=document.createElementNS(NS,'rect');bg1.setAttribute('width','100%');bg1.setAttribute('height','100%');bg1.setAttribute('fill','url(#editorMinorGrid)');svg.appendChild(bg1);
  const bg2=document.createElementNS(NS,'rect');bg2.setAttribute('width','100%');bg2.setAttribute('height','100%');bg2.setAttribute('fill','url(#editorMajorGrid)');svg.appendChild(bg2);

  (keyboardEditorState.keys||[]).forEach((key,index)=>{
    const x=startX+Number(key.x||0)*unit;
    const y=startY+Number(key.y||0)*unit;
    const iso=!!key.iso_enter;
    const visualW=unit*editorKeyWidthU(key)-gap;
    const h=unit*editorKeyHeightU(key)-gap;
    const g=document.createElementNS(NS,'g');
    g.setAttribute('class','editorKey'+(keyboardEditorSelectedIds.has(editorKeyStableId(key))?' selected':'')+(key.configurable===false?' firmwareOnly':''));
    g.setAttribute('transform',`translate(${x},${y})`);
    g.style.cursor='move';
    g.addEventListener('pointerdown',evt=>startKeyboardEditorPointer(evt,index,'drag'));
    if(iso)renderEditorIsoShape(g,key,visualW,h,unit,gap);else{const r=document.createElementNS(NS,'rect');r.setAttribute('rx','6');r.setAttribute('width',visualW);r.setAttribute('height',h);g.appendChild(r)}
    const labelInfo=iso?isoEnterLabelHost(g,key,unit,gap):{host:g,region:{x:0,y:0,w:visualW,h}};
    if(!renderEditorProfileLegends(labelInfo.host,key,labelInfo.region.w,labelInfo.region.h)){
      const labelLineCount=appendEditorWrappedLabel(labelInfo.host,String(key.label??key.input??''),labelInfo.region.w);
      if(key.secondary_label){const st=document.createElementNS(NS,'text');st.setAttribute('class','secondaryLabel');st.setAttribute('x','8');st.setAttribute('y',String(labelLineCount>1?45:35));st.textContent=String(key.secondary_label);labelInfo.host.appendChild(st)}
    }
    if(keyboardEditorSelectedIds.size===1&&keyboardEditorSelectedIds.has(editorKeyStableId(key))&&!iso){
      const handle=document.createElementNS(NS,'circle');handle.setAttribute('class','editorResizeHandle');handle.setAttribute('cx',String(Math.max(8,visualW-4)));handle.setAttribute('cy',String(Math.max(8,h-4)));handle.setAttribute('r','6');handle.addEventListener('pointerdown',evt=>{evt.stopPropagation();startKeyboardEditorPointer(evt,index,'resize')});g.appendChild(handle);
    }
    svg.appendChild(g);
  });
  if(keyboardEditorPointer?.mode==='marquee'){
    const box=marqueeRectFromPoints(keyboardEditorPointer.start,keyboardEditorPointer.current||keyboardEditorPointer.start);
    const r=document.createElementNS(NS,'rect');
    r.setAttribute('class','editorMarquee'+((keyboardEditorPointer.current?.x??keyboardEditorPointer.start.x)<keyboardEditorPointer.start.x?' crossing':''));
    r.setAttribute('x',String(box.x));r.setAttribute('y',String(box.y));r.setAttribute('width',String(box.w));r.setAttribute('height',String(box.h));
    svg.appendChild(r);
  }
  syncKeyboardEditorInspector();
  updateKeyboardEditorControls();
}
function startKeyboardEditorPointer(evt,index,mode){
  if(keyboardEditorBusy)return;
  blurActiveKeyboardEditorField();
  evt.preventDefault();evt.stopPropagation();
  const key=keyboardEditorState.keys[index],id=editorKeyStableId(key);
  const mod=evt.ctrlKey||evt.metaKey,wasSelected=keyboardEditorSelectedIds.has(id);

  if(mode==='resize'){
    setKeyboardEditorSelection([id],id);
  }else if(mod){
    if(!keyboardEditorSelectedIds.has(id)){
      const next=new Set(keyboardEditorSelectedIds);next.add(id);setKeyboardEditorSelection([...next],id);
    }else{
      keyboardEditorSelectedIndex=index;
    }
  }else if(!keyboardEditorSelectedIds.has(id)){
    setKeyboardEditorSelection([id],id);
  }else{
    keyboardEditorSelectedIndex=index;
  }

  const selected=editorSelectedKeys();
  const startKeys=selected.map(deepCloneJson);
  keyboardEditorPointer={
    index,primaryId:id,mode,start:editorSvgPoint(evt),before:deepCloneJson(keyboardEditorState),
    startKeys,changed:false,cloneOnDrag:mode==='drag'&&mod,cloned:false,
    ctrlToggleCandidate:mode==='drag'&&mod&&wasSelected
  };
  renderKeyboardEditor();
}
function moveKeyboardEditorPointer(evt){
  if(!keyboardEditorPointer||keyboardEditorBusy)return;
  const ptr=keyboardEditorPointer;
  const pt=editorSvgPoint(evt);

  if(ptr.mode==='marquee'){
    ptr.current=pt;
    const distance=Math.hypot(pt.x-ptr.start.x,pt.y-ptr.start.y);
    ptr.moved=distance>=3;
    if(ptr.moved){
      const hits=new Set(marqueeHitIds(ptr.start,pt));
      if(ptr.additive)for(const id of ptr.baseSelection)hits.add(id);
      setKeyboardEditorSelection([...hits]);
    }
    renderKeyboardEditor();
    return;
  }

  const unit=Number(keyboardEditorState.geometry?.unit_px)||57,snap=keyboardEditorSnap();
  const distance=Math.hypot(pt.x-ptr.start.x,pt.y-ptr.start.y);

  if(ptr.cloneOnDrag&&!ptr.cloned){
    if(distance<3)return;
    const copies=[];
    for(const source of ptr.startKeys){
      const copy=cloneEditorKeyWithFreshIdentity(source);
      keyboardEditorState.keys.push(copy);
      copies.push(copy);
    }
    setKeyboardEditorSelection(copies.map(editorKeyStableId),copies.find(k=>editorKeyStableId(k).toLowerCase().startsWith(String(ptr.primaryId).toLowerCase()))?.id||copies[0]?.id||'');
    ptr.primaryId=editorKeyStableId(copies[0]||{});
    ptr.startKeys=copies.map(deepCloneJson);
    ptr.cloned=true;
    ptr.changed=true;
  }

  const currentSelected=editorSelectedKeys();
  if(!currentSelected.length)return;
  const dxRaw=roundEditorValue((pt.x-ptr.start.x)/unit,snap),dyRaw=roundEditorValue((pt.y-ptr.start.y)/unit,snap);

  if(ptr.mode==='drag'){
    const primaryStart=ptr.startKeys.find(k=>editorKeyStableId(k)===ptr.primaryId)||ptr.startKeys[0];
    let dx=dxRaw,dy=dyRaw;
    if(primaryStart){
      const ignore=new Set(ptr.startKeys.map(editorKeyStableId));
      const magnetic=smartSnapKeyboardPositionGroup(
        ignore,
        Number(primaryStart.x||0)+dx,
        Number(primaryStart.y||0)+dy,
        editorKeyWidthU(primaryStart),
        editorKeyHeightU(primaryStart)
      );
      dx=magnetic.x-Number(primaryStart.x||0);
      dy=magnetic.y-Number(primaryStart.y||0);
    }
    const clamped=clampKeyboardEditorGroupDelta(ptr.startKeys,dx,dy);dx=clamped.dx;dy=clamped.dy;
    const starts=new Map(ptr.startKeys.map(k=>[editorKeyStableId(k),k]));
    for(const key of currentSelected){
      const origin=starts.get(editorKeyStableId(key));if(!origin)continue;
      key.x=Number(origin.x||0)+dx;key.y=Number(origin.y||0)+dy;
    }
  }else{
    const key=currentSelected[0],origin=ptr.startKeys[0];
    if(key&&!key.iso_enter&&origin){
      key.w=Number(origin.w||1)+dxRaw;
      key.h=Number(origin.h||1)+dyRaw;
      clampKeyboardEditorKey(key);
    }
  }

  ptr.changed=ptr.cloned||JSON.stringify(currentSelected)!==JSON.stringify(ptr.startKeys);
  renderKeyboardEditor();
}
function endKeyboardEditorPointer(evt){
  if(!keyboardEditorPointer)return;
  const ptr=keyboardEditorPointer;keyboardEditorPointer=null;

  if(ptr.mode==='marquee'){
    if(!ptr.moved&&!ptr.additive)setKeyboardEditorSelection([]);
    renderKeyboardEditor();
    return;
  }

  if(ptr.ctrlToggleCandidate&&!ptr.changed&&!ptr.cloned){
    const id=ptr.primaryId;
    const next=new Set(keyboardEditorSelectedIds);
    if(next.has(id))next.delete(id);else next.add(id);
    setKeyboardEditorSelection([...next]);
  }
  if(ptr.changed)pushKeyboardEditorHistory(ptr.before);
  renderKeyboardEditor();
}
function syncKeyboardEditorInspector(){
  if(!keyboardEditorState)return;
  const layoutName=document.getElementById('cfgLayoutName');
  if(document.activeElement!==layoutName)layoutName.value=keyboardEditorState.name||'';
  const profileSelect=document.getElementById('cfgInputProfile');
  if(profileSelect&&document.activeElement!==profileSelect)profileSelect.value=String(keyboardEditorState.input_profile||'');
  syncInputProfileModeUi();
  const selected=editorSelectedKeys(),key=selected.length===1?selected[0]:null;
  renderKeyboardEditorOverview(selected.length===0);
  const empty=document.getElementById('configuratorNoSelection');
  empty.style.display=key?'none':'';
  empty.textContent=selected.length>1
    ? t('ui.configurator.selected_n',{count:selected.length})
    : t('ui.configurator.no_selection');
  document.getElementById('configuratorInspector').classList.toggle('hidden',!key);
  if(!key){document.getElementById('cfgCustomProfileEditor')?.classList.add('hidden');return}
  const nativeProfile=profileNativeForItem(key,keyboardEditorState);
  const profileManaged=!!nativeProfile;
  const profileCustom=isCustomInputProfile(keyboardEditorState);
  const profileBase=profileManaged?String(nativeProfile.base??''):'';
  const values={cfgKeyLabel:(profileManaged?profileBase:(key.label??'')),cfgKeyInput:(profileManaged?profileBase:(key.input??'')),cfgKeySecondary:key.secondary_label??'',cfgKeyX:key.x??0,cfgKeyY:key.y??0,cfgKeyW:(key.iso_enter?isoEnterTopWidthU(key):(key.w??1)),cfgKeyH:(key.iso_enter?ISO_ENTER_H:(key.h??1)),cfgKeyId:key.id??'',cfgKeyPhysicalId:key.physical_id??'',cfgKeyDisplayName:key.display_name??'',cfgKeyFirmwareNote:key.firmware_note??'',cfgIsoTopW:isoEnterTopWidthU(key),cfgIsoBottomW:isoEnterBottomWidthU(key)};
  for(const [id,value] of Object.entries(values)){const el=document.getElementById(id);if(document.activeElement!==el)el.value=value}
  for(const fieldId of ['cfgKeyId','cfgKeyPhysicalId']){
    const el=document.getElementById(fieldId);
    el.disabled=keyboardEditorBusy||!key._editor_draft;
    el.title=key._editor_draft?'':t('ui.draft.saved_locked');
  }
  const labelEl=document.getElementById('cfgKeyLabel');
  const inputEl=document.getElementById('cfgKeyInput');
  labelEl.disabled=profileManaged;
  inputEl.disabled=profileManaged;
  labelEl.title=profileManaged?t('ui.configurator.profile_base_hint'):'';
  inputEl.title=profileManaged?t('ui.configurator.profile_input_hint'):'';
  document.getElementById('cfgKeyLabelLabel').textContent=profileManaged?(profileCustom?t('ui.configurator.custom_base'):t('ui.configurator.profile_base')):t('ui.configurator.label');
  document.getElementById('cfgKeyInputLabel').textContent=profileManaged?(profileCustom?t('ui.configurator.custom_input'):t('ui.configurator.profile_input')):t('ui.configurator.input');
  syncCustomProfileKeyEditor(key);
  const configurable=(key.configurable!==false);
  inputEl.disabled=keyboardEditorBusy||profileManaged||!configurable;
  inputEl.placeholder=configurable?'':t('ui.not_configurable_via_ahk');
  if(!configurable){inputEl.value='';inputEl.title=t('ui.not_configurable_via_ahk');}
  document.getElementById('cfgKeyConfigurable').checked=!configurable;
  const firmwareField=document.getElementById('editorFirmwareNoteField');
  if(firmwareField)firmwareField.style.display=configurable?'none':'';
  document.getElementById('cfgKeyIsoEnter').checked=!!key.iso_enter;
  document.getElementById('cfgKeyW').disabled=!!key.iso_enter;
  document.getElementById('cfgKeyH').disabled=!!key.iso_enter;
  document.getElementById('editorIsoFields').style.display=key.iso_enter?'grid':'none';
}
function mutateKeyboardLayout(mutator){
  if(keyboardEditorBusy||!keyboardEditorState)return;
  const before=deepCloneJson(keyboardEditorState);mutator();
  if(JSON.stringify(before)!==JSON.stringify(keyboardEditorState)){pushKeyboardEditorHistory(before);renderKeyboardEditor()}
}
function mutateSelectedEditorKey(mutator){
  const key=editorSelectedKey();if(!key)return;mutateKeyboardLayout(()=>mutator(key));
}
function addKeyboardEditorKey(){
  mutateKeyboardLayout(()=>{
    const b=keyboardEditorBounds();
    const id=uniqueEditorKeyId('nuovo');
    const key={id,physical_id:editorCustomPhysicalId(id),input:'NewKey',label:'Nuovo',x:0,y:roundEditorValue(b.maxY+0.5,keyboardEditorSnap()),w:1,h:1,_editor_draft:true};
    keyboardEditorState.keys.push(key);setKeyboardEditorSelection([id],id);
  });
}
function duplicateKeyboardEditorKey(){
  const selected=editorSelectedKeys();if(!selected.length)return;
  mutateKeyboardLayout(()=>{
    const copies=selected.map(cloneEditorKeyWithFreshIdentity);
    const delta=clampKeyboardEditorGroupDelta(copies,0.25,0.25);
    for(const copy of copies){
      copy.x=roundEditorValue(Number(copy.x||0)+delta.dx,keyboardEditorSnap());
      copy.y=roundEditorValue(Number(copy.y||0)+delta.dy,keyboardEditorSnap());
      keyboardEditorState.keys.push(copy);
    }
    setKeyboardEditorSelection(copies.map(editorKeyStableId),editorKeyStableId(copies[0]));
  });
}
function deleteKeyboardEditorKey(){
  const ids=new Set(keyboardEditorSelectedIds);if(!ids.size)return;
  mutateKeyboardLayout(()=>{
    keyboardEditorState.keys=keyboardEditorState.keys.filter(k=>!ids.has(editorKeyStableId(k)));
    setKeyboardEditorSelection([]);
  });
}
function copyKeyboardEditorKey(){
  const selected=editorSelectedKeys();if(!selected.length)return;
  keyboardEditorClipboard=selected.map(deepCloneJson);
  setConfiguratorStatus(selected.length===1?`Copiato: ${selected[0].label||selected[0].input||selected[0].id}`:`Copiati ${selected.length} tasti.`);
}
function pasteKeyboardEditorKey(){
  const source=Array.isArray(keyboardEditorClipboard)?keyboardEditorClipboard:(keyboardEditorClipboard?[keyboardEditorClipboard]:[]);
  if(!source.length||keyboardEditorBusy)return;
  mutateKeyboardLayout(()=>{
    const copies=source.map(cloneEditorKeyWithFreshIdentity);
    const step=keyboardEditorSnap();
    const delta=clampKeyboardEditorGroupDelta(copies,step,step);
    for(const copy of copies){
      copy.x=Number(copy.x||0)+delta.dx;copy.y=Number(copy.y||0)+delta.dy;
      keyboardEditorState.keys.push(copy);
    }
    setKeyboardEditorSelection(copies.map(editorKeyStableId),editorKeyStableId(copies[0]));
  });
}
function nudgeKeyboardEditorKey(dx,dy,amount){
  const selected=editorSelectedKeys();if(!selected.length||keyboardEditorBusy)return;
  mutateKeyboardLayout(()=>{
    const primary=selected[0],ignore=new Set(selected.map(editorKeyStableId));
    let moveX=dx*amount,moveY=dy*amount;
    const magnetic=smartSnapKeyboardPositionGroup(ignore,Number(primary.x||0)+moveX,Number(primary.y||0)+moveY,editorKeyWidthU(primary),editorKeyHeightU(primary));
    moveX=magnetic.x-Number(primary.x||0);moveY=magnetic.y-Number(primary.y||0);
    const clamped=clampKeyboardEditorGroupDelta(selected,moveX,moveY);
    for(const key of selected){key.x=Number(key.x||0)+clamped.dx;key.y=Number(key.y||0)+clamped.dy}
  });
}
function openKeyboardShortcutsModal(){const m=document.getElementById('keyboardShortcutsModal');m.classList.add('on');m.setAttribute('aria-hidden','false')}
function closeKeyboardShortcutsModal(){const m=document.getElementById('keyboardShortcutsModal');m.classList.remove('on');m.setAttribute('aria-hidden','true')}
function populateAhkInputSuggestions(){
  const values=['Esc','Tab','CapsLock','Enter','Space','Backspace','Insert','Delete','Home','End','PgUp','PgDn','Up','Down','Left','Right','PrintScreen','ScrollLock','Pause','NumLock','LWin','RWin','Ctrl','LCtrl','RCtrl','Shift','LShift','RShift','Alt','LAlt','RAlt','AltGr','AppsKey','Media_Play_Pause','Volume_Up','Volume_Down','Volume_Mute','WheelUp','WheelDown','WheelLeft','WheelRight','LButton','MButton','RButton','XButton1','XButton2'];
  for(let i=1;i<=24;i++)values.push(`F${i}`);
  for(let i=0;i<=9;i++)values.push(String(i),`Numpad${i}`);
  for(const c of 'ABCDEFGHIJKLMNOPQRSTUVWXYZ')values.push(c);
  const list=document.getElementById('ahkInputSuggestions');list.innerHTML='';
  [...new Set(values)].forEach(v=>{const o=document.createElement('option');o.value=v;list.appendChild(o)});
}
function nativeInputProfileDisplayName(profile){
  // The locale describes the keyboard input profile, NOT the Map UI language.
  // Only canonical language-labeled profiles are normalized; custom names are user data.
  const name=String(profile?.name||profile?.id||'');
  const locale=String(profile?.locale||'').trim();
  if(!/^[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8})*$/.test(locale))return name;
  const hasLocaleLabel=name.toLowerCase().endsWith('('+locale.toLowerCase()+')');
  if(!hasLocaleLabel)return name;
  const nativeTag=locale.split('-')[0].toLowerCase();
  // Preserve custom names (e.g. 'QWERTY (en-US)'): normalize only actual
  // language names in Italian, English or the language's native form.
  const rawName=name.slice(0,-('('+locale+')').length).trim().toLocaleLowerCase();
  const knownNames=new Set(({en:['inglese','english'],it:['italiano','italian']})[nativeTag]||[]);
  try{
    for(const displayLocale of ['it','en',nativeTag]){
      knownNames.add(new Intl.DisplayNames([displayLocale],{type:'language'}).of(nativeTag).toLocaleLowerCase());
    }
  }catch(_){/* Older browsers still recognize the documented baseline names. */}
  if(!knownNames.has(rawName))return name;
  let nativeName='';
  try{
    nativeName=new Intl.DisplayNames([nativeTag],{type:'language'}).of(nativeTag)||'';
  }catch(_){/* Graceful fallback for old browsers. */}
  if(!nativeName||nativeName.toLowerCase()===nativeTag){
    nativeName=({en:'English',it:'Italiano',fr:'Français',es:'Español',de:'Deutsch',
      ja:'日本語',ko:'한국어',pl:'Polski',pt:'Português',ru:'Русский',zh:'中文'})[nativeTag]||nativeTag;
  }
  // Capitalize only scripts with an initial lowercase letter; keep native scripts intact.
  nativeName=nativeName.charAt(0).toLocaleUpperCase(nativeTag)+nativeName.slice(1);
  return nativeName+' ('+locale+')';
}
function inputProfileDisplayName(profileId){
  const profile=inputProfileById(profileId);
  return profile?nativeInputProfileDisplayName(profile):String(profileId||'');
}
function customInputOverrideCount(layoutObj=keyboardEditorState){
  const overrides=layoutObj?.input_overrides;
  return overrides&&typeof overrides==='object'?Object.keys(overrides).length:0;
}
function populateInputProfileSelect(){
  const sel=document.getElementById('cfgInputProfile');
  if(!sel)return;
  sel.innerHTML='';
  const current=keyboardEditorState||KEYBOARD_LAYOUT;
  if(!String(current?.input_profile||'')){
    const legacy=document.createElement('option');
    legacy.value='';
    legacy.textContent=t('ui.profile.legacy_option');
    sel.appendChild(legacy);
  }
  for(const profile of (DATA.input_profile_catalog||[])){
    const opt=document.createElement('option');
    opt.value=String(profile.id||'');
    opt.textContent=nativeInputProfileDisplayName(profile);
    sel.appendChild(opt);
  }
  sel.value=String(current?.input_profile||'');
}
function syncInputProfileModeUi(){
  if(!keyboardEditorState)return;
  const sel=document.getElementById('cfgInputProfile');
  const box=document.getElementById('cfgInputProfileModeBox');
  const title=document.getElementById('cfgInputProfileModeTitle');
  const meta=document.getElementById('cfgInputProfileModeMeta');
  const create=document.getElementById('cfgCreateCustomProfile');
  const reset=document.getElementById('cfgResetCustomProfile');
  const profile=inputProfileForLayout(keyboardEditorState);
  const custom=isCustomInputProfile(keyboardEditorState);

  if(sel){
    if([...sel.options].every(o=>o.value!==String(keyboardEditorState.input_profile||'')))populateInputProfileSelect();
    sel.value=String(keyboardEditorState.input_profile||'');
    sel.disabled=keyboardEditorBusy||custom;
  }
  if(!profile){
    title.textContent=t('ui.profile.no_profile');
    meta.textContent=t('ui.profile.legacy_hint');
    create.classList.add('hidden');
    reset.classList.add('hidden');
    box.classList.remove('hidden');
    return;
  }
  if(custom){
    title.textContent=t('ui.profile.custom');
    const count=customInputOverrideCount(keyboardEditorState);
    meta.textContent=t('ui.profile.mode_base',{name:nativeInputProfileDisplayName(profile),count,label:count===1?t('ui.profile.override_count_one'):t('ui.profile.override_count_many')});
    create.classList.add('hidden');
    reset.classList.remove('hidden');
    reset.disabled=keyboardEditorBusy;
  }else{
    title.textContent=t('ui.profile.standard');
    meta.textContent=nativeInputProfileDisplayName(profile);
    create.classList.remove('hidden');
    reset.classList.add('hidden');
    create.disabled=keyboardEditorBusy;
  }
}
function createCustomInputProfile(){
  if(keyboardEditorBusy||!keyboardEditorState)return;
  const profile=inputProfileForLayout(keyboardEditorState);
  if(!profile){setConfiguratorStatus(t('ui.notice.12bd9b2851'),'error');return}
  mutateKeyboardLayout(()=>{
    keyboardEditorState.input_profile_mode='custom';
    keyboardEditorState.input_overrides={};
  });
  setConfiguratorStatus(t('ui.profile.created',{name:nativeInputProfileDisplayName(profile)}));
}
function openInputProfileResetModal(){
  if(keyboardEditorBusy||!isCustomInputProfile(keyboardEditorState))return;
  const profile=inputProfileForLayout(keyboardEditorState);
  document.getElementById('inputProfileResetBase').textContent=t('ui.profile.reset_base',{name:profile?nativeInputProfileDisplayName(profile):'',count:customInputOverrideCount(keyboardEditorState)});
  const m=document.getElementById('inputProfileResetModal');m.classList.add('on');m.setAttribute('aria-hidden','false');
}
function closeInputProfileResetModal(){
  if(keyboardEditorBusy)return;
  const m=document.getElementById('inputProfileResetModal');m.classList.remove('on');m.setAttribute('aria-hidden','true');
}
function confirmResetCustomInputProfile(){
  if(!isCustomInputProfile(keyboardEditorState)){closeInputProfileResetModal();return}
  mutateKeyboardLayout(()=>{
    delete keyboardEditorState.input_profile_mode;
    delete keyboardEditorState.input_overrides;
  });
  closeInputProfileResetModal();
  populateInputProfileSelect();
  setConfiguratorStatus('Ripristinato il profilo input standard.');
}
function customProfileOverrideForPhysicalId(physicalId,layoutObj=keyboardEditorState){
  const overrides=layoutObj?.input_overrides;
  const value=overrides&&typeof overrides==='object'?overrides[String(physicalId||'')]:null;
  return value&&typeof value==='object'?value:null;
}
function cleanupCustomProfileOverride(physicalId){
  if(!keyboardEditorState?.input_overrides||typeof keyboardEditorState.input_overrides!=='object')return;
  const record=keyboardEditorState.input_overrides[physicalId];
  if(record&&typeof record==='object'&&!Object.keys(record).length)delete keyboardEditorState.input_overrides[physicalId];
}
function setSelectedCustomProfileLayer(layer,value){
  const key=editorSelectedKey();
  if(!key||!isCustomInputProfile(keyboardEditorState))return;
  const physicalId=String(key.physical_id||'');
  if(!physicalId){setConfiguratorStatus(t('ui.notice.d9de27d549'),'error');syncKeyboardEditorInspector();return}
  if(!baseProfileSupportsCharacterKey(key,keyboardEditorState)){
    setConfiguratorStatus(t('ui.notice.9722258f79'),'error');
    syncKeyboardEditorInspector();
    return;
  }
  const base=baseProfileNativeForItem(key,keyboardEditorState)||{};
  const effective=profileNativeForItem(key,keyboardEditorState)||{};
  const raw=String(value??'');

  if(raw&&!isSingleProfileCharacter(raw)){
    setConfiguratorStatus(t('ui.notice.6919332501'),'error');
    syncKeyboardEditorInspector();
    return;
  }
  if(layer==='base'&&!raw){
    setConfiguratorStatus(t('ui.notice.cb65de36a2'),'error');
    syncKeyboardEditorInspector();
    return;
  }
  if(layer!=='base'&&!String(effective.base||base.base||'')){
    setConfiguratorStatus(t('ui.notice.d307b2e935'),'error');
    syncKeyboardEditorInspector();
    return;
  }

  mutateKeyboardLayout(()=>{
    if(!keyboardEditorState.input_overrides||typeof keyboardEditorState.input_overrides!=='object')keyboardEditorState.input_overrides={};
    const current={...(keyboardEditorState.input_overrides[physicalId]||{})};
    const inherited=Object.prototype.hasOwnProperty.call(base,layer)?base[layer]:undefined;

    if(layer==='base'){
      if(raw===String(inherited??''))delete current[layer];
      else current[layer]=raw;
    }else if(raw===''){
      if(inherited===undefined||inherited===null||String(inherited)==='')delete current[layer];
      else current[layer]=null;
    }else if(raw===String(inherited??'')){
      delete current[layer];
    }else{
      current[layer]=raw;
    }

    if(Object.keys(current).length)keyboardEditorState.input_overrides[physicalId]=current;
    else delete keyboardEditorState.input_overrides[physicalId];
  });
}
function resetSelectedCustomProfileKey(){
  const key=editorSelectedKey();
  if(!key||!isCustomInputProfile(keyboardEditorState))return;
  const physicalId=String(key.physical_id||'');
  if(!physicalId)return;
  if(!customProfileOverrideForPhysicalId(physicalId)){setConfiguratorStatus(t('ui.notice.b152104d07'));return}
  mutateKeyboardLayout(()=>{
    if(keyboardEditorState.input_overrides&&typeof keyboardEditorState.input_overrides==='object'){
      delete keyboardEditorState.input_overrides[physicalId];
    }
  });
  setConfiguratorStatus(t('ui.notice.822707dfd2'));
}
function syncCustomProfileKeyEditor(key){
  const box=document.getElementById('cfgCustomProfileEditor');
  if(!box)return;
  const custom=isCustomInputProfile(keyboardEditorState);
  const physicalId=String(key?.physical_id||'');
  const show=!!key&&custom&&!!physicalId&&baseProfileSupportsCharacterKey(key,keyboardEditorState);
  box.classList.toggle('hidden',!show);
  if(!show)return;

  const native=profileNativeForItem(key,keyboardEditorState)||{};
  const values={
    cfgCustomBase:String(native.base??''),
    cfgCustomShift:String(native.shift??''),
    cfgCustomAltGr:String(native.altgr??''),
    cfgCustomShiftAltGr:String(native.shift_altgr??'')
  };
  for(const [id,value] of Object.entries(values)){
    const el=document.getElementById(id);
    if(document.activeElement!==el)el.value=value;
    el.disabled=keyboardEditorBusy;
  }
  document.getElementById('cfgResetCustomKey').disabled=keyboardEditorBusy||!customProfileOverrideForPhysicalId(physicalId);
}