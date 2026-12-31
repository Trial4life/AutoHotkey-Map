"""Narrow, asserted preview-only compatibility hooks for the original v1 Map.

The legacy builder remains a byte-for-byte source reference. A rendered preview
gets guarded corrections for unprofiled historical layouts and SVG legends;
this never changes a project's AHK sources or its keyboard JSON.
"""
from __future__ import annotations
import json
from core.v2_output_identity import SCAN_CODES


class PreviewContractError(RuntimeError):
    pass


def _one(html: str, old: str, new: str) -> str:
    if html.count(old) != 1:
        raise PreviewContractError('Legacy keyboard output preview contract changed')
    return html.replace(old, new, 1)


def correct_keyboard_output_preview(html: bytes) -> bytes:
    # The original builder uses Path.write_text(): on Windows its HTML is
    # serialized with CRLF, while our asserted hooks are LF literals. Match
    # the exact same template on both platforms; this is a disposable view.
    was_crlf = b'\r\n' in html
    text = html.decode('utf-8').replace('\r\n', '\n')
    text = _one(text,
'''function isOutputEditableKey(item,layoutObj=KEYBOARD_LAYOUT){
  if(!item||item.configurable===false)return false;
  return isNumpadOutputKey(item)||isStandardCharKey(item,layoutObj);
}''',
'''// Historical project keyboards can predate input profiles. Their explicit
// AHK input is authoritative ONLY for single unambiguous ASCII keys. Never
// infer an OS layout, or silently assign an input profile to the project.
function historicalOutputInput(item,layoutObj=KEYBOARD_LAYOUT){
  if(!item||item.configurable===false||item.character_output===false||layoutObj?.input_profile)return '';
  const physical=String(item.physical_id||'');
  const declared=String(item.input||'');
  if(!/^[A-Za-z][A-Za-z0-9_-]*$/.test(physical)||!/^[a-zA-Z0-9]$/.test(declared))return '';
  const keys=Array.isArray(layoutObj?.keys)?layoutObj.keys:[];
  const same=keys.filter(k=>k.configurable!==false&&
    String(k.input||'').toLowerCase()===declared.toLowerCase());
  if(same.length!==1||same[0]!==item)return '';
  return declared.toLowerCase();
}
function isOutputEditableKey(item,layoutObj=KEYBOARD_LAYOUT){
  if(!item||item.configurable===false||item.character_output===false)return false;
  const physical=String(item.physical_id||'');
  // Preview receives only backend-resolved character positions; special,
  // ambiguous and unknown physical keys never gain write authority.
  const approved=DATA.keymap_editor?.physical_output_keys||{};
  if(DATA.v2_index)return layoutObj===KEYBOARD_LAYOUT&&!!approved[physical];
  return isNumpadOutputKey(item)||
    (layoutObj===KEYBOARD_LAYOUT&&!!approved[physical])||
    !!historicalOutputInput(item,layoutObj);
}''')
    text = _one(text,
'''  if(String(item?.physical_id||'')==='IntlBackslash')return 'vkE2';
  const base=String(profileNativeForItem(item,KEYBOARD_LAYOUT)?.base||'');
  if(base==='.')return 'vkBE';''',
'''  const physical=String(item?.physical_id||'');
  if(physical==='IntlBackslash'&&KEYBOARD_LAYOUT.input_profile!=='windows-uk')return 'vkE2';
  const verified=DATA.keymap_editor?.physical_output_keys?.[physical];
  if(verified)return verified;
  const base=String(profileNativeForItem(item,KEYBOARD_LAYOUT)?.base||historicalOutputInput(item)||'');
  if(base==='.')return 'vkBE';''')
    text = _one(text,
'''  const native=numpad?{base:numpad.base}:profileNativeForItem(item,KEYBOARD_LAYOUT)||{};
  const isNumLockDependent=''','''  const native=numpad?{base:numpad.base}:profileNativeForItem(item,KEYBOARD_LAYOUT)||
    {base:historicalOutputInput(item)};
  const isNumLockDependent=''')
    # KeymapsData, not the filtered-hotkey list, owns the four visual corners.
    # Each mapped output may have multiple graphemes. Preserve the legacy
    # four-layer positions on profiled AND unprofiled historical keyboards.
    text = _one(text,
'''function effectiveLegend(item,layer){
  const input=layoutItemInput(item),nk=normKey(input);
  const value=nativeLegend(item,layer,KEYBOARD_LAYOUT);
  const ahk=DATA.entries.find(e=>e.kind==='hotkey'&&entryMatchesActiveDevice(e)&&normKey(e.key)===nk&&e.layer===layer&&e.context==='Global'&&isSingleCharacterOutput(e));
  return ahk?ahk.output:value;
}
function addCornerLegend(g,text,x,y,anchor='start'){if(!text)return;const t=document.createElementNS(NS,'text');t.setAttribute('class','legendChar');t.setAttribute('x',x);t.setAttribute('y',y);t.setAttribute('text-anchor',anchor);t.textContent=text;g.appendChild(t)}
function namedOutputForSelectedLayer(matches){
  if(allLayersToggle.checked||activeModifiers.size!==1)return null;
  const owned=new Set((DATA.keymap_editor?.named_layers||[]).map(x=>x.map));
  const entry=matches.find(e=>e.kind==='hotkey'&&owned.has(e.generated_from)&&e.output);
  return entry?String(entry.output):null;
}
function renderStandardLegends(g,item,w,h){
  const native=profileNativeForItem(item,KEYBOARD_LAYOUT);
  const base=effectiveLegend(item,'Base'),shift=effectiveLegend(item,'Shift'),altgr=effectiveLegend(item,'AltGr'),shiftAltgr=effectiveLegend(item,'Shift+AltGr');
  addCornerLegend(g,shift,8,17,'start');
  if(!isNormalLetterNative(native))addCornerLegend(g,base,8,h-8,'start');
  addCornerLegend(g,shiftAltgr,w-8,17,'end');
  addCornerLegend(g,altgr,w-8,h-8,'end');
}

function addMappedOutputCorner(g,text,x,y,anchor='start'){
  if(!text)return;
  const t=document.createElementNS(NS,'text');
  t.setAttribute('class','out');
  t.setAttribute('x',String(x));
  t.setAttribute('y',String(y));
  t.setAttribute('text-anchor',anchor);
  t.textContent=text;
  g.appendChild(t);
}
function renderNonProfileCharacterOutputs(g,matches,w,h){
  const byLayer=new Map();
  for(const entry of matches){
    if(!isSingleCharacterOutput(entry))continue;
    const layer=String(entry.layer||'');
    if(!['Base','Shift','AltGr','Shift+AltGr'].includes(layer))continue;
    if(!byLayer.has(layer))byLayer.set(layer,[]);
    const arr=byLayer.get(layer);
    if(!arr.includes(entry.output))arr.push(entry.output);
  }
  const joined=layer=>byLayer.has(layer)?byLayer.get(layer).slice(0,2).join(' · '):'';
  addMappedOutputCorner(g,joined('Shift'),8,17,'start');
  addMappedOutputCorner(g,joined('Base'),8,h-8,'start');
  addMappedOutputCorner(g,joined('Shift+AltGr'),w-8,17,'end');
  addMappedOutputCorner(g,joined('AltGr'),w-8,h-8,'end');
}''',
'''// The ORIGINAL keyboard layout configurator also calls addCornerLegend().
// Keep this shared legacy drawing helper when replacing Map-only output
// rendering; otherwise the first profiled character key aborts the entire
// configurator SVG render (typically after the F-key row).
function addCornerLegend(g,text,x,y,anchor='start'){
  if(!text)return;
  const t=document.createElementNS(NS,'text');
  t.setAttribute('class','legendChar');
  t.setAttribute('x',x);t.setAttribute('y',y);
  t.setAttribute('text-anchor',anchor);
  t.textContent=text;g.appendChild(t);
}
// A rendered keymap shares the source-of-truth of the output editor. AHK
// mappings are project-level; a new or historical keyboard sees the same
// KeymapsData values, resolved through its own physical input identity.
function previewOutputKey(item){
  if(!isOutputEditableKey(item))return '';
  return outputEditorKeyForItem(item);
}
// Numpad positions have their own literal AHK identities; they are not
// language-profile characters. The v2 index stores native names lower-case.
// This is a display lookup only: never grant additional writer authority.
function previewNumpadInput(item){
  if(!item||item.configurable===false||item.character_output===false)return '';
  const key=DATA.keymap_editor?.numpad_native?.[String(item.physical_id||'')]?.ahk;
  return key?(DATA.v2_index?String(key).toLowerCase():String(key)):'';
}
function previewSourceOutput(item,layer){
  const key=previewNumpadInput(item)||previewOutputKey(item),map=DATA.keymap_editor?.layers?.[layer];
  return key&&map?String(DATA.keymap_editor?.outputs?.[map]?.[key]??''):'';
}
function previewHasStandardOutput(item){
  return ['Base','Shift','AltGr','Shift+AltGr'].some(l=>!!previewSourceOutput(item,l));
}
function previewNamedOutputForSelectedLayer(item){
  if(allLayersToggle.checked||activeModifiers.size!==1)return null;
  const token=[...activeModifiers][0];
  const named=new Set((DATA.keymap_editor?.named_layers||[]).map(x=>x.map));
  const bindings=(DATA.keymap_editor?.custom_bindings||[])
    .filter(x=>named.has(x.map)&&x.trigger===token);
  if(bindings.length!==1)return null;
  const key=previewNumpadInput(item)||previewOutputKey(item);
  if(!key)return null;
  const value=DATA.keymap_editor?.outputs?.[bindings[0].map]?.[key];
  return typeof value==='string'&&value?value:null;
}
function previewGraphemes(value){return profileCharacterSegments(value)}
function trimPreviewLegend(node,full,maxWidth){
  node.textContent=full;
  const title=document.createElementNS(NS,'title');title.textContent=full;
  node.appendChild(title);
  // SVG text width is measurable only after its key group is in the document.
  node.dataset.previewMaxWidth=String(maxWidth);
}
function fitPreviewLegend(node){
  const full=node.querySelector('title')?.textContent||'';
  const maxWidth=Number(node.dataset.previewMaxWidth||0);
  if(!full)return;
  const measure=value=>{node.firstChild.textContent=value;return node.getComputedTextLength()};
  if(!(maxWidth>0)||measure(full)<=maxWidth){node.firstChild.textContent=full;return;}
  const chars=previewGraphemes(full);
  let lo=0,hi=chars.length;
  while(lo<hi){const mid=Math.ceil((lo+hi)/2);if(measure(chars.slice(0,mid).join('')+'…')<=maxWidth)lo=mid;else hi=mid-1;}
  // A single ellipsis is preferable to text escaping the neighboring corner.
  node.firstChild.textContent=chars.slice(0,lo).join('')+'…';
}
function previewCorner(g,full,x,y,anchor,maxWidth,isOverride){
  if(!full)return;
  const t=document.createElementNS(NS,'text');
  t.setAttribute('class',isOverride?'out':'legendChar');
  t.setAttribute('x',String(x));t.setAttribute('y',String(y));
  t.setAttribute('text-anchor',anchor);
  t.textContent=full;
  g.appendChild(t);trimPreviewLegend(t,full,maxWidth);
}
function renderPreviewCorners(g,item,w,h,isHistorical){
  const native=profileKeycapNativeForItem(item,KEYBOARD_LAYOUT)||{};
  const layerNative={Base:isHistorical?historicalOutputInput(item):String(native.base||''),
    Shift:isHistorical?'':String(native.shift||''),
    AltGr:isHistorical?'':String(native.altgr||''),
    'Shift+AltGr':isHistorical?'':String(native.shift_altgr||'')};
  const standard=['Base','Shift','AltGr','Shift+AltGr'];
  const displayed=Object.fromEntries(standard.map(l=>[l,previewSourceOutput(item,l)||layerNative[l]]));
  // Legacy letter keys normally omit the native base legend. An actual
  // BaseMap override must NEVER be omitted, even if it is a whole string.
  if(!isHistorical&&isNormalLetterNative(native)&&!previewSourceOutput(item,'Base'))displayed.Base='';
  const halfWidth=Math.max(4,w/2-8);
  previewCorner(g,displayed.Shift,8,17,'start',halfWidth,!!previewSourceOutput(item,'Shift'));
  previewCorner(g,displayed['Shift+AltGr'],w-8,17,'end',halfWidth,!!previewSourceOutput(item,'Shift+AltGr'));
  previewCorner(g,displayed.Base,8,h-8,'start',halfWidth,!!previewSourceOutput(item,'Base'));
  previewCorner(g,displayed.AltGr,w-8,h-8,'end',halfWidth,!!previewSourceOutput(item,'AltGr'));
}
function renderPreviewNumpad(g,item,w,h){
  const shift=previewSourceOutput(item,'Shift'),base=previewSourceOutput(item,'Base');
  const altgr=previewSourceOutput(item,'AltGr'),shiftAltgr=previewSourceOutput(item,'Shift+AltGr');
  const label=String(item.label??item.input??'');
  const halfWidth=Math.max(4,w/2-8);
  // Keep the usual upper-left numeric/operator legend unless Shift occupies
  // that corner. In that case use the native Base position, if available.
  if(!shift)previewCorner(g,label,8,17,'start',halfWidth,false);
  else if(!base)previewCorner(g,label,8,h-8,'start',halfWidth,false);
  else if(label){const hint=document.createElementNS(NS,'title');hint.textContent=label;g.appendChild(hint);}
  previewCorner(g,shift,8,17,'start',halfWidth,true);
  previewCorner(g,shiftAltgr,w-8,17,'end',halfWidth,true);
  previewCorner(g,base,8,h-8,'start',halfWidth,true);
  previewCorner(g,altgr,w-8,h-8,'end',halfWidth,true);
}
function previewNamedGlyph(g,item,w,h){
  const full=previewNamedOutputForSelectedLayer(item);
  if(full===null)return false;
  const t=document.createElementNS(NS,'text');t.setAttribute('class','customLayerGlyph');
  t.setAttribute('x',String(w/2));t.setAttribute('y',String(h/2+5));
  t.setAttribute('text-anchor','middle');t.textContent=full;
  g.appendChild(t);trimPreviewLegend(t,full,Math.max(4,w-16));
  return true;
}''')
    text = _one(text,
'''  layout.forEach(item=>{
    const input=layoutItemInput(item);''',
'''  layout.forEach((item,index)=>{
    const input=layoutItemInput(item);''')
    text = _one(text,
'''    const namedOutputPreview=isStandardCharKey(item)?namedOutputForSelectedLayer(matches):null;''',
'''    const namedOutputPreview=previewNamedOutputForSelectedLayer(item);''')
    text = _one(text,
'''    if(isStandardCharKey(item)){
      const customOutput=namedOutputPreview;
      if(customOutput!==null){
        const t=document.createElementNS(NS,'text');t.setAttribute('class','customLayerGlyph');
        t.setAttribute('x',String(w/2));t.setAttribute('y',String(h/2+5));
        t.setAttribute('text-anchor','middle');
        const max=Math.max(2,Math.floor(w/12));
        t.textContent=customOutput.length>max?customOutput.slice(0,max-1)+'…':customOutput;
        const hint=document.createElementNS(NS,'title');hint.textContent=customOutput;g.appendChild(hint);
        g.appendChild(t);
      }else renderStandardLegends(g,item,w,h);
    } else {''',
'''    if(isStandardCharKey(item)||(historicalOutputInput(item)&&(previewHasStandardOutput(item)||namedOutputPreview!==null))){
      // All editable character keys share one four-corner renderer, regardless
      // of their original layout generation or output string length.
      if(!previewNamedGlyph(g,item,w,h))
        renderPreviewCorners(g,item,w,h,!isStandardCharKey(item));
    } else if(previewNumpadInput(item)&&(previewHasStandardOutput(item)||namedOutputPreview!==null)){
      if(!previewNamedGlyph(g,item,w,h))renderPreviewNumpad(g,item,w,h);
    } else {''')
    text = _one(text,
'''function keyboardMatches(key, entries){const nk=normKey(key);return nk?entries.filter(e=>normKey(e.key)===nk):[]}''',
'''function keyboardMatches(key, entries){
  const nk=normKey(key);
  if(!nk)return [];
  const native=entries.filter(e=>normKey(e.key)===nk);
  const item=layout.find(i=>normKey(layoutItemInput(i))===nk);
  const physicalKey=item?previewOutputKey(item):'';
  // Scan-code assignments refer to the physical key, while the legacy
  // details normally match by the native glyph. Include both without
  // fabricating source records or changing static-hotkey editor targets.
  if(!physicalKey||normKey(physicalKey)===nk)return native;
  const additional=entries.filter(e=>normKey(e.key)===normKey(physicalKey));
  return native.concat(additional);
}''')
    text = _one(text,
'''function entryUsesKey(e,key){
  const nk=normKey(key);
  return normKey(e.key)===nk || (e.held_keys||[]).some(k=>normKey(k)===nk);
}''',
'''function entryUsesKey(e,key){
  const nk=normKey(key);
  const item=keyboardLayoutItem(key);
  const physical=item?previewOutputKey(item):'';
  // The detail list must include the original parser records for SC physical
  // output keys too, not only mappings keyed by a locale-specific glyph.
  return normKey(e.key)===nk || (physical&&normKey(e.key)===normKey(physical)) ||
    (e.held_keys||[]).some(k=>normKey(k)===nk);
}''')
    text = _one(text,
'''    const hasCharacter=realHotkeys.some(e=>isCharacterMapping(e,item));''',
'''    // Scan-code output assignments may not have a logical-character entry
    // in the original hotkey parser: consult the source output dictionary.
    const hasCharacter=realHotkeys.some(e=>isCharacterMapping(e,item))||
      previewHasStandardOutput(item);''')
    text = _one(text,
'''      if(matches.length){
        renderNonProfileCharacterOutputs(labelHost,matches,labelRegion.w,labelRegion.h);
      }''',
'''      // Preserve special firmware/key names. Output editing on this type of
      // key is not enabled, so never invent a source-owned character legend.''')
    text = _one(text,
'''    svg.appendChild(g);
  });
}

// Step 8A:''',
'''    // All four editor output strings may be long. Clip text to THIS physical
    // key's visible bounds, preventing one output from painting its neighbor.
    // SVG shapes (including ISO Enter) retain their original styling/geometry.
    const clipId=`ahkmap-main-key-text-${index}`;
    const defs=document.createElementNS(NS,'defs');
    const clip=document.createElementNS(NS,'clipPath');
    clip.setAttribute('id',clipId);
    const bounds=document.createElementNS(NS,'rect');
    bounds.setAttribute('x','2');bounds.setAttribute('y','2');
    bounds.setAttribute('width',String(Math.max(0,w-4)));
    bounds.setAttribute('height',String(Math.max(0,h-4)));
    clip.appendChild(bounds);defs.appendChild(clip);g.appendChild(defs);
    g.querySelectorAll('text').forEach(label=>label.setAttribute('clip-path',`url(#${clipId})`));
    svg.appendChild(g);
    g.querySelectorAll('text[data-preview-max-width]').forEach(fitPreviewLegend);
  });
}

// Step 8A:''')
    # Small UX corrections are applied to the disposable preview only. Keep
    # the original parser, HTML_TEMPLATE and legacy handlers byte-for-byte.
    text = _one(text,
'''function renderDetail(matches,key){
  const d=document.getElementById('detail');
  const item=keyboardLayoutItem(key)||mouseLayoutItem(key);
  let html=`<div class="detailTitle">${esc(keyDisplayName(key))}</div>`;''',
'''function renderDetail(matches,key){
  const d=document.getElementById('detail');
  const item=keyboardLayoutItem(key)||mouseLayoutItem(key);
  // Source order is not visual priority: show character/keymap outputs first,
  // then user-defined hotkeys/macros. Stable within both groups. Use this same
  // array for edit/delete button indices; do not change the source entries.
  const orderedMatches=[...matches.filter(e=>isCharacterMapping(e,item)),
    ...matches.filter(e=>!isCharacterMapping(e,item))];
  let html=`<div class="detailTitle">${esc(keyDisplayName(key))}</div>`;''')
    text = _one(text,'''  if(matches.length){
    html+=matches.map((e,index)=>{''','''  if(orderedMatches.length){
    html+=orderedMatches.map((e,index)=>{''')
    # Only two edit/delete callbacks live in the detail renderer. Their index
    # must correspond to the sorted list, not the original parser order.
    assert text.count('const entry=matches[index];')==2
    text=text.replace('const entry=matches[index];','const entry=orderedMatches[index];')
    text = _one(text,'''  allLayersToggle.addEventListener('change',()=>{
    if(allLayersToggle.checked)activeModifiers.clear();
    selectedKey=null;
    updateLayerIndicator();
    rerender();
  });''','''  allLayersToggle.addEventListener('change',()=>{
    if(allLayersToggle.checked)activeModifiers.clear();
    // Changing layer visibility is a filter, not a key-selection action.
    // Retain the selected physical key and refresh its details in place.
    updateLayerIndicator();
    rerender();
  });''')
    # A successful writer ACK rebuilds the Map. Preserve just its selected key
    # in the same single-use session state as tab, modifiers and context.
    text = _one(text,'''    sessionStorage.setItem('ahkmap_hotkey_view_all_layers',String(allLayersToggle.checked));''','''    sessionStorage.setItem('ahkmap_hotkey_view_all_layers',String(allLayersToggle.checked));
    sessionStorage.setItem('ahkmap_hotkey_view_selected_key',selectedKey||'');''')
    text = _one(text,'''JSON.stringify({context,tab,modifiers:[...activeModifiers],allLayers:allLayersToggle.checked})''','''JSON.stringify({context,tab,modifiers:[...activeModifiers],allLayers:allLayersToggle.checked,selectedKey:selectedKey||''})''')
    text = _one(text,'''  let restoredContext='',restoredTab='',restoredModifiers=null,restoredAllLayers=null;''','''  let restoredContext='',restoredTab='',restoredModifiers=null,restoredAllLayers=null,restoredSelectedKey='';''')
    text = _one(text,'''    restoredAllLayers=sessionStorage.getItem('ahkmap_hotkey_view_all_layers');
    sessionStorage.removeItem('ahkmap_hotkey_view_context');''','''    restoredAllLayers=sessionStorage.getItem('ahkmap_hotkey_view_all_layers');
    restoredSelectedKey=sessionStorage.getItem('ahkmap_hotkey_view_selected_key')||'';
    sessionStorage.removeItem('ahkmap_hotkey_view_selected_key');
    sessionStorage.removeItem('ahkmap_hotkey_view_context');''')
    text = _one(text,'''      if(restoredAllLayers===null&&typeof previous.allLayers==='boolean')restoredAllLayers=String(previous.allLayers);''','''      if(restoredAllLayers===null&&typeof previous.allLayers==='boolean')restoredAllLayers=String(previous.allLayers);
      if(!restoredSelectedKey&&typeof previous.selectedKey==='string')restoredSelectedKey=previous.selectedKey;''')
    text = _one(text,'''  if(allLayersToggle.checked)activeModifiers.clear();
  updateLayerIndicator();
  renderStats();''','''  if(allLayersToggle.checked)activeModifiers.clear();
  // Restore after a successful editor rebuild only when the same active
  // keyboard/mouse still owns this input; removed devices never resurrect a
  // stale selection. This does not affect startup/F5 session preferences.
  if(restoredSelectedKey.length<=80&&
     (keyboardLayoutItem(restoredSelectedKey)||mouseLayoutItem(restoredSelectedKey)))
    selectedKey=restoredSelectedKey;
  updateLayerIndicator();
  renderStats();''')
    # Keep the normal hotkey reload helper and its sandbox hash fallback.
    for old,new in (
        ("function reloadMapAfterHotkeyChange(){", "function reloadMapAfterHotkeyChange(contextSource=''){"),
        ("sessionStorage.setItem('ahkmap_hotkey_view_context',context);", "sessionStorage.setItem('ahkmap_hotkey_view_context',context);\n    sessionStorage.setItem('ahkmap_hotkey_view_context_source',contextSource);"),
        ("JSON.stringify({context,tab,modifiers:[...activeModifiers],allLayers:allLayersToggle.checked,selectedKey:selectedKey||''})", "JSON.stringify({context,tab,modifiers:[...activeModifiers],allLayers:allLayersToggle.checked,selectedKey:selectedKey||'',contextSource})"),
        ("restoredSelectedKey='';", "restoredSelectedKey='',restoredContextSource='';"),
        ("restoredContext=sessionStorage.getItem('ahkmap_hotkey_view_context')||'';", "restoredContext=sessionStorage.getItem('ahkmap_hotkey_view_context')||'';\n    restoredContextSource=sessionStorage.getItem('ahkmap_hotkey_view_context_source')||'';\n    sessionStorage.removeItem('ahkmap_hotkey_view_context_source');"),
        ("if(!restoredContext)restoredContext=String(previous.context||'');", "if(!restoredContext)restoredContext=String(previous.context||'');\n      if(!restoredContextSource&&typeof previous.contextSource==='string')restoredContextSource=previous.contextSource;"),
        ("  if(restoredContext&&[...contextSel.options].some(o=>o.value===restoredContext))contextSel.value=restoredContext;", """  if(restoredContextSource){
    const scopes=(DATA.hotkey_destination_contexts?.[restoredContextSource]||[])
      .filter(scope=>scope!=='Global'&&scope!=='*'&&[...contextSel.options].some(o=>o.value===scope));
    if(scopes.length===1)restoredContext=scopes[0];
    // Consume the source hint; ordinary refreshes retain only the resolved context.
    if(window.location.hash.startsWith('#ahkmap-view-state=')){
      try{
        const previous=JSON.parse(decodeURIComponent(window.location.hash.slice('#ahkmap-view-state='.length)));
        if(previous.contextSource){delete previous.contextSource;previous.context=restoredContext;
          window.location.hash='ahkmap-view-state='+encodeURIComponent(JSON.stringify(previous));}
      }catch(_){}
    }
  }
  if(restoredContext&&[...contextSel.options].some(o=>o.value===restoredContext))contextSel.value=restoredContext;"""),
    ):
        text = _one(text,old,new)
    # Step 04: use the same source-based separation as the approved Home.
    # The Map retains its device filter for actual hotkeys and system entries;
    # the KeymapsData counter counts nonempty source-owned output assignments
    # across all maps/layers. Generated mapping hotkeys never inflate Hotkeys.
    text = _one(text,
'''  const hot=DATA.entries.filter(e=>e.kind==='hotkey'&&entryMatchesActiveDevice(e));
  const sys=DATA.entries.filter(e=>e.kind==='system'&&entryMatchesActiveDevice(e));
  const conflicts=(DATA.conflicts||[]).filter(entryMatchesActiveDevice);
  document.getElementById('stats').innerHTML=`<div class="stat"><b>${hot.length}</b><span>${t("ui.stats.hotkeys_found")}</span></div><div class="stat"><b>${sys.length}</b><span>${t("ui.stats.native_mappings")}</span></div><div class="stat"><b>${snippetState.length}</b><span>${t("ui.stats.snippets")}</span></div><div class="stat"><b>${DATA.files.length}</b><span>${t("ui.stats.ahk_files")}</span></div><div class="stat"><b>${conflicts.length}</b><span>${t("ui.stats.exact_duplicates")}</span></div>`;''',
'''  const hot=DATA.entries.filter(e=>e.kind==='hotkey'&&!e.generated_from&&(DATA.active_hotkey_sources||[]).includes(String(e.source||'').toLowerCase())&&entryMatchesActiveDevice(e));
  const conflicts=(DATA.conflicts||[]).filter(entryMatchesActiveDevice);
  const outputCount=Object.values(DATA.keymap_editor?.outputs||{}).reduce(
    (total,layer)=>total+Object.values(layer||{}).filter(Boolean).length,0);
  document.getElementById('stats').innerHTML=`<div class="stat"><b>${hot.length}</b><span>${t("ui.stats.custom_hotkeys")}</span></div><div class="stat"><b>${outputCount}</b><span>${t("ui.stats.keymap_outputs")}</span></div><div class="stat"><b>${snippetState.length}</b><span>${t("ui.stats.snippets")}</span></div><div class="stat"><b>${DATA.files.length}</b><span>${t("ui.stats.ahk_files")}</span></div><div class="stat"><b>${conflicts.length}</b><span>${t("ui.stats.exact_duplicates")}</span></div>`;''')
    # R10: use exactly the existing custom key legend color for output glyphs.
    # Map statistics use intrinsic widths; Home keeps its equal-width grid.
    # Output glyphs on blue keys share the existing active legend color too.
    text = _one(text, '.key.active .legendChar{fill:#dcecff}',
        '.key.active .legendChar,.key.active .out,.key.active .customLayerGlyph{fill:#dcecff}')
    text = _one(text, '.key.custom .legendChar{fill:#ffe4c8}',
        '.key.custom .legendChar,.key.custom .out,.key.custom .customLayerGlyph{fill:#ffe4c8}')
    text = _one(text, '</head>', """<style>
/* 09.4-R10 — content-sized Map statistics, wrapping on narrow screens. */
#stats .stat{box-sizing:border-box;flex:0 1 auto;min-width:0;max-width:100%}
#stats .stat span{overflow-wrap:anywhere}
</style></head>""")
    # C5: presentation only. Do not hide the actual legends or source entries.
    text = _one(text, "else if(!firmwareOnly&&hasCharacter)keyClass+=' active';",
        "else if(!firmwareOnly&&hasCharacter&&!document.documentElement.classList.contains('ahkmap-hide-output-highlight'))keyClass+=' active';")
    text = _one(text, "if(!firmwareOnly&&namedOutputPreview!==null){",
        "if(!firmwareOnly&&namedOutputPreview!==null&&!document.documentElement.classList.contains('ahkmap-hide-output-highlight')){")
    text = _one(text, '</head>', '''<style>
html.ahkmap-hide-output-highlight .legend > span:has([data-i18n="ui.character_output"]){display:none}
html.ahkmap-hide-output-highlight #keyboard .key .out,
html.ahkmap-hide-output-highlight #keyboard .key .customLayerGlyph{fill:#d8e3ee}
html.ahkmap-hide-output-highlight #keyboard .key.custom .out,
html.ahkmap-hide-output-highlight #keyboard .key.custom .customLayerGlyph{fill:#ffe4c8}
</style></head>''')
    # C70: v2 custom output blue highlight uses independently parsed canonical
    # layer/output ownership, never v1 named_layers (which are absent in v2).
    # The same original key/glyph renderer and colors are preserved.
    blue_anchor="  const named=new Set((DATA.keymap_editor?.named_layers||[]).map(x=>x.map));"
    text=_one(text,blue_anchor,
        "  if(DATA.v2_index){\n"
        "    const layers=DATA.v2_managed_custom_layers,outputs=DATA.v2_managed_custom_outputs;\n"
        "    if(layers?.writable!==true||outputs?.writable!==true)return null;\n"
        "    const name=layers.bindings?.[token];\n"
        "    const scan="+json.dumps(SCAN_CODES,ensure_ascii=True)+"[String(item?.physical_id||'')];\n"
        "    if(!name)return null;\n"
        "    const key=scan?'sc'+scan.toLowerCase():(item.character_output===true?DATA.keymap_editor?.physical_output_keys?.[String(item.physical_id)]||'':'');\n"
        "    if(!key)return null;\n"
        "    const rows=(outputs.outputs||[]).filter(x=>x.name===name&&x.key===key);\n"
        "    return rows.length===1&&typeof rows[0].value==='string'&&rows[0].value?rows[0].value:null;\n"
        "  }\n"+blue_anchor)
    # The preview hook may replace Map-only functions but must not remove
    # helpers shared with the unmodified legacy keyboard configurator. Fail
    # before sending an unusable partial editor if that contract changes.
    for helper in ('function addCornerLegend(',
                   'function renderEditorProfileLegends(',
                   'function renderKeyboardEditor(',
                   'function profileNativeForItem('):
        if text.count(helper) != 1:
            raise PreviewContractError('Legacy configurator helper contract changed: ' + helper)
    text = patch_detail_ui(text)
    text = patch_detail_ui02(text)
    return (text.replace('\n', '\r\n') if was_crlf else text).encode('utf-8')


def patch_detail_ui(page: str) -> str:
    """C14-UI01: restyle only the already-qualified shared detail renderer.

    Apply after family-specific projections, retaining C14 eligibility predicates,
    sorted entry indices, source links and original modal callbacks.
    """
    start = page.index('function renderDetail(matches,key){')
    end = page.index('function esc(', start)
    detail = page[start:end]
    # The read-only inline hint differs between the original v1/v2 projections.
    actions_v1 = '      const actions=editable\n        ? `<div class="detailEntryActions">\n            <button class="snippetIconButton hotkeyEditButton" data-entry-index="${index}" type="button" title="${t(\'ui.details.edit_hotkey\')}" aria-label="${t(\'ui.details.edit_hotkey\')}">\n              <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L8 18l-4 1 1-4Z"/></svg>\n            </button>\n            <button class="snippetIconButton delete hotkeyDeleteButton" data-entry-index="${index}" type="button" title="${t(\'ui.details.delete_hotkey\')}" aria-label="${t(\'ui.details.delete_hotkey\')}">\n              <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 6h18"/><path d="M8 6V4h8v2"/><path d="M19 6l-1 14H6L5 6"/><path d="M10 11v5M14 11v5"/></svg>\n            </button>\n          </div>`\n        : \'\';\n      const readOnlyHint=(!editable&&e.kind===\'hotkey\'&&e.edit_reason)\n        ? `<div class="hotkeyReadOnlyHint">${esc(e.edit_reason)}</div>`\n        : \'\';\n'
    actions_v2 = '      const actions=editable\n        ? `<div class="detailEntryActions">\n            <button class="snippetIconButton hotkeyEditButton" data-entry-index="${index}" type="button" title="${t(\'ui.details.edit_hotkey\')}" aria-label="${t(\'ui.details.edit_hotkey\')}">\n              <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L8 18l-4 1 1-4Z"/></svg>\n            </button>\n            <button class="snippetIconButton delete hotkeyDeleteButton" data-entry-index="${index}" type="button" title="${t(\'ui.details.delete_hotkey\')}" aria-label="${t(\'ui.details.delete_hotkey\')}">\n              <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 6h18"/><path d="M8 6V4h8v2"/><path d="M19 6l-1 14H6L5 6"/><path d="M10 11v5M14 11v5"/></svg>\n            </button>\n          </div>`\n        : \'\';\n      const readOnlyHint=(!editable&&e.kind===\'hotkey\'&&e.edit_reason)\n        ? `<div class="hotkeyReadOnlyHint">${t(\'ui.v2_static_guarded\')}</div>`\n        : \'\';\n'
    actions = actions_v1 if actions_v1 in detail else actions_v2
    detail = _one(detail, actions, '      const readonlyTitle=esc(t(\'ui.details.complex_readonly\'));\n      const disabled=editable?\'\':\' disabled\';\n      const actions=e.kind===\'hotkey\'\n        ? `<div class="detailEntryActions">\n            <span class="detailActionWrap" ${editable?\'\':`title="${readonlyTitle}"`}><button class="snippetIconButton hotkeyEditButton" data-entry-index="${index}" type="button" title="${editable?esc(t(\'ui.details.edit_hotkey\')):readonlyTitle}" aria-label="${esc(t(\'ui.details.edit_hotkey\'))}"${disabled}>\n              <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L8 18l-4 1 1-4Z"/></svg>\n            </button></span>\n            <span class="detailActionWrap" ${editable?\'\':`title="${readonlyTitle}"`}><button class="snippetIconButton delete hotkeyDeleteButton" data-entry-index="${index}" type="button" title="${editable?esc(t(\'ui.details.delete_hotkey\')):readonlyTitle}" aria-label="${esc(t(\'ui.details.delete_hotkey\'))}"${disabled}>\n              <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 6h18"/><path d="M8 6V4h8v2"/><path d="M19 6l-1 14H6L5 6"/><path d="M10 11v5M14 11v5"/></svg>\n            </button></span>\n          </div>`\n        : \'\';\n')
    for before, after in (
        ('  let html=`<div class="detailTitle">${esc(keyDisplayName(key))}</div>`;', '  const native=item?profileNativeForItem(item,KEYBOARD_LAYOUT):null;\n  const label=item&&isStandardCharKey(item)?(isNormalLetterNative(native)?String(native.shift):String(native.base)):(item?.label||keyDisplayName(key));\n  let html=`<div class="detailHeader"><span class="detailKeycap" role="img" aria-label="${esc(label)}" title="${esc(label)}">${esc(label)}</span>`;'),
        ('  if(item?.configurable===false){\n    html+=', "  if(item?.configurable===false){\n    html+='</div>';\n    html+="),
        ('  if(item&&String(item.input||\'\')!==\'Pause\'&&(canReassignVirtualInput(item)||virtualInputForItem(item))){\n    const alias=virtualInputForItem(item);\n    html+=`<div class="outputEditorAction"><div class="virtualInputDetails" style="${alias?\'\':\'display:none\'}"><span class="chip">${t(\'ui.virtual_input.chip\')}</span><code>${esc(alias?alias.source+\' → \'+alias.target:t(\'ui.virtual_input.inactive\')+\' · \'+String(item.input||\'\'))}</code></div><button class="secondaryButton" id="openVirtualInput" type="button">${alias?t(\'ui.virtual_input.edit_reassignment\'):t(\'ui.virtual_input.reassign\')}</button><div class="outputEditorHint">${t(\'ui.virtual_input.hint\')}</div></div>`;\n  }\n  if(item&&isOutputEditableKey(item)&&DATA.keymap_editor?.file){\n    const mapKey=outputEditorKeyForItem(item);\n    if(mapKey){\n      html+=`<div class="outputEditorAction"><button class="secondaryButton" id="openOutputEditor" type="button">${t(\'ui.details.edit_output\')}</button><div class="outputEditorHint">${isNumpadOutputKey(item)?t(\'ui.details.output_numlock_hint\'):t(\'ui.details.output_hint\')}</div></div>`;\n    }\n  }\n\n', ''),
        ('  if(orderedMatches.length){', '  if(item&&String(item.input||\'\')!==\'Pause\'&&(canReassignVirtualInput(item)||virtualInputForItem(item))){\n    const alias=virtualInputForItem(item);\n    html+=`<button class="secondaryButton" id="openVirtualInput" type="button">${alias?esc(t(\'ui.virtual_input.edit_reassignment\')):esc(t(\'ui.virtual_input.reassign\'))}</button>`;\n  }else{\n    html+=`<button class="secondaryButton" type="button" disabled>${esc(t(\'ui.virtual_input.reassign\'))}</button>`;\n  }\n  html+=`<button class="secondaryButton" id="detailCreateLayer" type="button" ${item&&visualLayerWritable()&&visualLayerStatus(item)===\'available\'?\'\':\'disabled\'}>+ ${esc(t(\'ui.details.create_layer\'))}</button>`;\n  if(item&&isOutputEditableKey(item)&&DATA.keymap_editor?.file){\n    const mapKey=outputEditorKeyForItem(item);\n    if(mapKey){\n      html+=`<button class="secondaryButton" id="openOutputEditor" type="button">${t(\'ui.details.edit_output\')}</button>`;\n    }\n  }\n\n  const priorAlias=item?virtualInputForItem(item):null;\n  if(priorAlias)html+=`<div class="detailAlias"><span class="chip">${esc(t(\'ui.virtual_input.chip\'))}</span> <code>${esc(priorAlias.source+\' → \'+priorAlias.target)}</code></div>`;\n  html+=`</div><div class="detailSubhead">${esc(t(\'ui.details.associated_hotkeys\'))}</div>`;\n\n  if(orderedMatches.length){'),
        ('        ${readOnlyHint}\n', ''),
        ("d.querySelectorAll('.hotkeyEditButton').forEach", "d.querySelectorAll('.hotkeyEditButton:not(:disabled)').forEach"),
        ('      if(entry)openEditHotkeyModal(entry);', '      if(entry&&!button.disabled)openEditHotkeyModal(entry);'),
        ("d.querySelectorAll('.hotkeyDeleteButton').forEach", "d.querySelectorAll('.hotkeyDeleteButton:not(:disabled)').forEach"),
        ('      if(entry)openHotkeyDeleteModal(entry);', '      if(entry&&!button.disabled)openHotkeyDeleteModal(entry);'),
    ):
        detail = _one(detail, before, after)
    page = page[:start] + detail + page[end:]
    return _one(page, '#detail{min-height:48px;', '#detail .detailHeader{display:flex;gap:12px;align-items:center;flex-wrap:wrap;min-height:56px;border-bottom:1px solid var(--line);padding:0 0 12px;margin-bottom:12px}\n#detail .detailKeycap{display:flex;flex:0 0 56px;width:56px;height:56px;box-sizing:border-box;align-items:center;justify-content:center;text-align:center;padding:4px;border:1px solid var(--line);border-radius:7px;background:var(--panel2);color:var(--text);font-size:12px;font-weight:600;line-height:1.2;overflow-wrap:anywhere;user-select:none}\n#detail .detailSubhead{font-size:12px;color:var(--muted);margin:0 0 8px}\n#detail .detailAlias{display:flex;align-items:center;gap:8px;flex-basis:100%;flex-wrap:wrap}\n#detail .detailAlias code{color:#bbdafa;font-size:12px}\n#detail .detailHeader button:disabled,#detail .detailEntryActions button:disabled{opacity:.45;cursor:not-allowed;filter:none}\n#detail .detailActionWrap{display:inline-flex}\n#detail .detailActionWrap[title]{cursor:not-allowed}\n#detail .detailActionWrap[title] button:disabled{pointer-events:none}\n#detail .addHotkeyBox{box-sizing:border-box;width:100%;max-width:365px;flex-direction:column;align-items:flex-start;justify-content:flex-start;gap:8px}\n#detail{min-height:48px;')


def patch_detail_ui02(page: str) -> str:
    # UI02: detail-only modifier projection; use the existing layer filter.
    start=page.index('function renderDetail(matches,key){')
    end=page.index('function esc(s)',start)
    detail=page[start:end]
    detail=_one(detail,'function renderDetail(matches,key){', '''function detailModifierTokens(){
  return allLayersToggle.checked?[]:[...activeModifiers];
}
function detailSingleVisualTrigger(){
  const tokens=detailModifierTokens();
  return tokens.length===1&&(visualLayerForInput(tokens[0])||(DATA.keymap_editor?.custom_bindings||[]).some(b=>normKey(b.trigger)===normKey(tokens[0])))?tokens[0]:null;
}
function detailDirectTriggerEntry(e,trigger){
  return Boolean(trigger)&&normKey(e.key)===normKey(trigger)&&
    !(e.modifiers||[]).length&&!(e.held_keys||[]).length;
}
function detailModifierMatches(){
  const c=contextSel.value, trigger=detailSingleVisualTrigger();
  return DATA.entries.filter(e=>e.kind==='hotkey' && entryMatchesActiveDevice(e) &&
    (detailDirectTriggerEntry(e,trigger)||
      entryMatchesActiveModifiers(e)) &&
    (c==='*'||e.context===c));
}
function detailInputLabel(item,key){
  // Use the Map's actual logical input, not the physical US-layout legend.
  const input=String(key||item?.input||'');
  return input;
}
function detailKeycap(label){
  // Preserve the input verbatim, allowing line breaks at name boundaries.
  const parts=String(label).split(/(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])/);
  return `<span class="detailKeycap" role="img" aria-label="${esc(label)}" title="${esc(label)}"><span class="detailKeycapText">${parts.map(part=>`<span class="detailKeycapPart">${esc(part)}</span>`).join('<wbr>')}</span></span>`;
}
function fitDetailKeycaps(root){
  // Only the typography changes: keep each semantic name segment intact
  // where possible, reducing the font from 12 to at most 10 CSS px.
  const ctx=document.createElement('canvas').getContext('2d');
  if(!ctx)return;
  for(const text of root.querySelectorAll('.detailKeycapText')){
    const cap=text.parentElement,style=getComputedStyle(cap);
    const available=cap.clientWidth-parseFloat(style.paddingLeft)-parseFloat(style.paddingRight);
    const parts=[...text.querySelectorAll('.detailKeycapPart')].map(p=>p.textContent);
    for(let size=12;size>=10;size--){
      ctx.font=`${style.fontWeight} ${size}px ${style.fontFamily}`;
      text.style.fontSize=`${size}px`;
      if(parts.every(part=>ctx.measureText(part).width<=available))break;
    }
  }
}
function renderDetail(matches,key,modifierTokens=[]){''')
    detail=_one(detail,'  const item=keyboardLayoutItem(key)||mouseLayoutItem(key);', '''  const modifierView=modifierTokens.length>0;
  const item=key?(keyboardLayoutItem(key)||mouseLayoutItem(key)):null;''')
    detail=_one(detail, "  const native=item?profileNativeForItem(item,KEYBOARD_LAYOUT):null;\n  const label=item&&isStandardCharKey(item)?(isNormalLetterNative(native)?String(native.shift):String(native.base)):(item?.label||keyDisplayName(key));\n", '')
    detail=_one(detail,'  let html=`<div class="detailHeader"><span class="detailKeycap" role="img" aria-label="${esc(label)}" title="${esc(label)}">${esc(label)}</span>`;', '''  const plus='<svg class="detailModifierPlus" viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12h14M12 5v14"/></svg>';
  // Generic modifiers name a selection, not a specific physical side.
  // R120's neutral 56px source/target tiles, with the original route arrow.
  // Reuse C15's input typography and preserve any other active modifiers.
  const detailAliasRoute=item?virtualInputForItem(item):null;
  const aliasToken=detailAliasRoute?modifierDefForItem(item,key)?.token:null;
  const showAliasRoute=Boolean(detailAliasRoute&&(!modifierView||modifierTokens.some(token=>normKey(token)===normKey(aliasToken))));
  const routeArrow='<svg class="detailRemapArrow" viewBox="0 0 24 24" aria-hidden="true"><path d="M4 12h15m-6-6 6 6-6 6"/></svg>';
  const route=showAliasRoute?`<span class="detailRemapRoute">${detailKeycap(detailAliasRoute.source)}${routeArrow}${detailKeycap(detailAliasRoute.target)}</span>`:'';
  // A modifier-only view may expose a physical source for alias restoration.
  // Only a prefix plus a separate final key represents a combination here.
  const prefixes=modifierView||item?.configurable===false?[]:detailModifierTokens();
  const caps=modifierView?modifierTokens.map(token=>showAliasRoute&&normKey(token)===normKey(aliasToken)?route:detailKeycap(token)).join(plus):[...prefixes.map(detailKeycap),showAliasRoute?route:detailKeycap(detailInputLabel(item,key))].join(plus);
  let html=`<div class="detailHeader"><div class="detailKeycaps">${caps}</div>`;
  html+='<div class="detailHeaderInfo">';''')
    detail=_one(detail,"    html+='</div>';", "    html+='</div></div>';")
    detail=_one(detail,"  if(item&&String(item.input||'')!=='Pause'", "  if(!modifierView||item){\n  html+='<div class=\"detailHeaderButtons\">';\n  if(!modifierView)html+=detailHotkeyAction(key);\n  if(!prefixes.length){\n  html+='<div class=\"detailPhysicalActions\">';\n  if(item&&String(item.input||'')!=='Pause'")
    detail=_one(detail,'  if(priorAlias)html+=', '  if(priorAlias&&!showAliasRoute)html+=')
    detail=_one(detail,'  const priorAlias=item?virtualInputForItem(item):null;', '''  html+='</div>';
  }
  html+='</div>';
  }
  html+='</div>';
  const priorAlias=item?virtualInputForItem(item):null;''')
    detail=_one(detail,"      const actions=e.kind==='hotkey'", "      const sourcePath=v=>String(v||'').replace(/\\\\/g,'/').toLowerCase();\n      const keymapSource=e.visual_output===true||(Boolean(DATA.keymap_editor?.file)&&sourcePath(e.source)===sourcePath(DATA.keymap_editor.file));\n      const actions=e.kind==='hotkey'&&!keymapSource")
    # Keep edit/delete indices in the existing ordered array even when rows
    # are projected into two independent sections. Direct means no modifiers
    # or held-key requirements; Ctrl+trigger remains an other-layer hotkey.
    detail=_one(detail,"    html+=orderedMatches.map((e,index)=>{", "    const renderedRows=orderedMatches.map((e,index)=>{")
    detail=_one(detail,"    }).join('');", """    });
    const directTrigger=modifierView?detailSingleVisualTrigger():null;
    const mainRows=[],directRows=[];
    orderedMatches.forEach((e,index)=>(detailDirectTriggerEntry(e,directTrigger)?directRows:mainRows).push(renderedRows[index]));
    html+=mainRows.length?mainRows.join(''):`<div class="muted" style="margin-top:8px">${t('ui.details.none_current')}</div>`;
    if(directRows.length)html+=`<div class="detailDirectSection"><div class="detailSubhead">${esc(t('ui.details.direct_trigger_hotkeys'))}</div>${directRows.join('')}</div>`;
""")
    # Avoid passing null to the legacy held-role lookup.
    detail=_one(detail,'const heldRole=entryUsesKeyAsHeld(e,key)', 'const heldRole=!modifierView&&entryUsesKeyAsHeld(e,key)')
    detail=detail.replace('d.innerHTML=html;', 'd.innerHTML=html;fitDetailKeycaps(d);')
    page=page[:start]+detail+page[end:]
    page=_one(page,'''  if(selectedKey){
    detailScopeToggleWrap.classList.toggle('hidden',!keyIsConfigurable(selectedKey));
    renderDetail(detailKeyMatches(selectedKey),selectedKey);
  }else{''','''  const modifiers=detailModifierTokens();
  // Keep the existing alias restoration action reachable for a bridged key.
  const selectedItem=selectedKey?keyboardLayoutItem(selectedKey):null;
  const bridged=selectedItem&&virtualInputForItem(selectedItem)&&
    modifiers.includes(modifierDefForItem(selectedItem,selectedKey)?.token);
  if(modifiers.length&&(!selectedKey||bridged)){
    detailScopeToggleWrap.classList.add('hidden');
    renderDetail(detailModifierMatches(),bridged?selectedKey:null,modifiers);
  }else if(selectedKey){
    detailScopeToggleWrap.classList.toggle('hidden',!keyIsConfigurable(selectedKey));
    renderDetail(detailKeyMatches(selectedKey),selectedKey);
  }else{''')
    # In modifier-only detail, the hidden scope checkbox must not change the
    # empty-state meaning; context and selected layer always apply.
    page=_one(page,'    html+=detailAllHotkeysToggle.checked\n      ?', '    html+=!modifierView&&detailAllHotkeysToggle.checked\n      ?')
    # Main Map only: the card background clears selection, not filters or
    # controls. Capture before a key click can rebuild its DOM ancestors.
    page=_one(page,"  allLayersToggle.addEventListener('change',()=>{", """  document.getElementById('keyboardPane').closest('.card').addEventListener('click',event=>{
    if(currentMapTab!=='keyboard'&&currentMapTab!=='mouse')return;
    if(event.target.closest('g.key,.mouseKey,button,a,input,select,textarea,label,[role=button]'))return;
    if(!selectedKey&&!activeModifiers.size)return;
    selectedKey=null;
    activeModifiers.clear();
    updateLayerIndicator();
    rerender();
  },true);
  allLayersToggle.addEventListener('change',()=>{""")
    return _one(page,'</head>', '''<style>
#detail .detailHeader{align-items:center}
#detail .detailDirectSection{border-top:1px solid var(--line);padding-top:12px;margin-top:12px}
#detail .detailKeycaps{display:flex;align-items:center;gap:12px;flex-wrap:wrap;max-width:100%}
#detail .detailRemapRoute{display:flex;align-items:center;gap:10px;flex:none}
#detail .detailRemapArrow{width:22px;height:22px;flex:none;stroke:var(--muted);fill:none;stroke-width:1.7;stroke-linecap:round;stroke-linejoin:round}
#detail .detailModifierPlus{width:22px;height:22px;flex:none;stroke:var(--muted);fill:none;stroke-width:1.7;stroke-linecap:round;stroke-linejoin:round}
#detail .detailHeaderInfo{display:flex;flex-direction:column;justify-content:center;align-items:flex-start;min-height:56px;min-width:0;max-width:100%;gap:4px}
#detail .detailKeycapText{display:block;min-width:0;max-width:100%;overflow-wrap:anywhere;word-break:normal;line-height:1.15}
#detail .detailKeycapPart{display:inline-block;max-width:100%;overflow-wrap:anywhere;vertical-align:top}
#detail .detailHeaderButtons{display:flex;max-width:100%;align-items:center;gap:8px;flex-wrap:wrap}
#detail .addHotkeyBox{width:max-content;max-width:100%;min-width:0}
#detail .addHotkeyText{min-width:0;max-width:100%;overflow-wrap:anywhere}
</style></head>''')
