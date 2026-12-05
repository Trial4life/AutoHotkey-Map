
const DATA = __DATA__;
const UI_MESSAGES = __UI_MESSAGES__;


// Step 10A: generic UI preferences are deliberately separate from AHK/project data.
const GENERAL_SETTINGS_STORAGE = 'ahkmap.general.settings.v1';
const CODE_FONTS = {
  'consolas':'Consolas,"Courier New",monospace',
  'courier':'"Courier New",monospace',
  'lucida':'"Lucida Console",Consolas,monospace',
  'cascadia':'"Cascadia Mono",Consolas,monospace',
  'liberation':'"Liberation Mono",Consolas,monospace',
  'source-code-pro':'"Source Code Pro",Consolas,monospace'
};
// Autonyms: each language always appears in its own language, regardless of UI setting.
// Sort the visible labels deterministically, never translate their names from other catalogs.
const UI_LANGUAGES=[
 ['zh-CN','简体中文'],['en-US','English'],['fr-FR','Français'],['de-DE','Deutsch'],
 ['it-IT','Italiano'],['ja-JP','日本語'],['pt-BR','Português (Brasil)'],
 ['ru-RU','Русский'],['es-ES','Español'],['ko-KR','한국어'],['pl-PL','Polski']
].sort((a,b)=>a[1].localeCompare(b[1],'en',{sensitivity:'base'}));
// Upgrade Step 10B/10B.1 preferences in memory; the next settings change persists the new code.
const LEGACY_UI_LANGUAGE_CODES={'en':'en-US','it':'it-IT','es':'es-ES','de':'de-DE','fr':'fr-FR','ja':'ja-JP','ru':'ru-RU','ko':'ko-KR','pl':'pl-PL'};
function normalizeUiLanguage(code){return LEGACY_UI_LANGUAGE_CODES[code]||code;}
const DEFAULT_GENERAL_SETTINGS = {language:'en-US',codeFont:'consolas'};
function readGeneralSettings(){
  try {
    const value=JSON.parse(localStorage.getItem(GENERAL_SETTINGS_STORAGE)||'null');
    if(!value||typeof value!=='object')return {...DEFAULT_GENERAL_SETTINGS};
    return {
      language:UI_LANGUAGES.some(([code])=>code===normalizeUiLanguage(value.language))?normalizeUiLanguage(value.language):'en-US',
      codeFont:value.codeFont==='default'?'consolas':(Object.prototype.hasOwnProperty.call(CODE_FONTS,value.codeFont)?value.codeFont:'consolas')
    };
  } catch (_) {return {...DEFAULT_GENERAL_SETTINGS};}
}
let generalSettings=readGeneralSettings();/* MAP_VARIANT_MANAGED */
try {
 const mapLang=new URLSearchParams(window.location.search).get('lang');
 if(UI_LANGUAGES.some(([code])=>code===mapLang))generalSettings.language=mapLang;
} catch(_) { /* The parent preferences-sync remains the fallback. */ }/* MAP_VARIANT_STANDALONE  MAP_VARIANT_END */
let generalSettingsStorageFailed=false;
function saveGeneralSettings(){
 try {localStorage.setItem(GENERAL_SETTINGS_STORAGE,JSON.stringify(generalSettings));generalSettingsStorageFailed=false;return true;}
 catch (_) {generalSettingsStorageFailed=true;return false;}
}
function t(key,params=null){
 const entry=UI_MESSAGES[key];
 let value=entry ? (entry[generalSettings.language]||entry['en-US']||entry['it-IT']||key) : key;
 if(params)for(const [name,text] of Object.entries(params))value=value.replaceAll('{'+name+'}',String(text));
 if(DATA.hotstrings_base==='AHK/Features/Snippets.ahk')value=value.replaceAll('Hotstrings.ahk','Snippets.ahk');
 return value;
}
function fontIsProbablyInstalled(name){
  // Browsers do not offer a universal, privacy-free authoritative OS font enumeration.
  // Compare several sentinel strings against three generic fonts, without a permission request.
  try {
   const canvas=document.createElement('canvas'),ctx=canvas.getContext('2d');
   if(!ctx)return false;
   const samples=['WWWWWW iiiiii mmmmmm 1234567890','M.W@ iIl1% € Ñø'];
   let differences=0;
   for(const sample of samples){
     for(const fallback of ['monospace','sans-serif','serif']){
       ctx.font='17px '+fallback;
       const standard=ctx.measureText(sample).width;
       ctx.font='17px "'+name+'",'+fallback;
       if(Math.abs(ctx.measureText(sample).width-standard)>0.2)differences++;
     }
   }
   return differences>=2;
  }catch(_){return false;}
}
function updateGeneralSettingsFontChoices(){
 const select=document.getElementById('generalCodeFont');
 const choices=[['consolas','Consolas','Consolas'],['courier','Courier New','Courier New'],
   ['lucida','Lucida Console','Lucida Console'],['source-code-pro','Source Code Pro','Source Code Pro']];
 for(const [key,label] of [['cascadia','Cascadia Mono'],['liberation','Liberation Mono']]){
   if(fontIsProbablyInstalled(label)||generalSettings.codeFont===key)choices.push([key,label,label]);
 }
 choices.sort((a,b)=>a[1].localeCompare(b[1],'en',{sensitivity:'base'}));
 select.replaceChildren();
 for(const [value,it,en] of choices){
   const option=document.createElement('option');option.value=value;
   option.textContent=generalSettings.language==='en-US'?en:it;
   select.append(option);
 }
 select.value=generalSettings.codeFont;
}
function updateGeneralSettingsLanguageChoices(){
 const select=document.getElementById('generalLanguage');
 select.replaceChildren();
 for(const [code,label] of UI_LANGUAGES){
  const option=document.createElement('option');option.value=code;option.textContent=label+' ('+code+')';select.append(option);
 }
 select.value=generalSettings.language;
}
function applyGeneralSettings(){
 document.documentElement.lang=generalSettings.language;
 document.documentElement.style.setProperty('--code-font',CODE_FONTS[generalSettings.codeFont]);
 document.querySelectorAll('[data-i18n]').forEach(node=>{node.textContent=t(node.dataset.i18n)});
 for(const [attr,real] of [['data-i18n-title','title'],['data-i18n-placeholder','placeholder'],['data-i18n-aria','aria-label']]){
   document.querySelectorAll('['+attr+']').forEach(node=>node.setAttribute(real,t(node.getAttribute(attr))));
 }
 const preferencesButton=document.getElementById('generalSettingsButton');
 preferencesButton.title=t('ui.general_settings');
 preferencesButton.setAttribute('aria-label',preferencesButton.title);

 document.getElementById('generalSettingsTitle').textContent=t('ui.static.e977040102');
 document.querySelector('label[for="generalCodeFont"]').textContent=t('ui.static.661ea6edc2');
 document.querySelector('label[for="generalLanguage"]').textContent=t('ui.static.8bfe8ec988');
 document.getElementById('generalSettingsReset').textContent=t('ui.static.a9de6307cf');
 document.getElementById('generalSettingsDone').textContent=t('ui.static.a3be8a9af8');
 document.getElementById('generalSettingsClose').setAttribute('aria-label',t('ui.static.a3be8a9af8'));
 document.getElementById('generalSettingsHint').textContent=generalSettingsStorageFailed?
  t('ui.settings.storage_failed'):
  t('ui.settings.storage_hint');
 updateGeneralSettingsFontChoices();
 updateGeneralSettingsLanguageChoices();
 if(keyboardEditorState)populateInputProfileSelect();
 // Update the currently open editor's UI labels only; do not touch source AHK content or form values.
 const editorTitle=document.getElementById('addHotkeyTitle');
 if(editorTitle&&document.getElementById('addHotkeyModal').classList.contains('on')){
   editorTitle.textContent=t(hotkeyEditorMode==='edit'?'ui.details.edit_hotkey':'ui.details.new_hotkey');
   document.getElementById('saveHotkeyEditor').textContent=hotkeyOperationPending?t('ui.hotkey.saving'):(hotkeyEditorMode==='edit'?t('ui.details.save_changes'):t('ui.add_hotkey'));
   if(hotkeyEditorMode==='edit'&&editingHotkeyEntry){
     document.getElementById('addHotkeyContextInfo').textContent=t('ui.details.source_context',{context:editingHotkeyEntry.context});
     document.getElementById('addHotkeyCodeHint').textContent=t('ui.details.edit_code_hint');
   }
 }

 const globalContext=document.querySelector('#contextSelect option[value="Global"]');
 if(globalContext)globalContext.textContent=t('ui.context.global_label');
 const allContexts=document.querySelector('#contextSelect option[value="*"]');
 if(allContexts)allContexts.textContent='('+t('ui.all_contexts')+')';
 const addContext=document.querySelector('#contextSelect option[value="__new_context__"]');
 if(addContext)addContext.textContent=t('ui.new_context');

 const searchInput=document.getElementById('search');
 if(searchInput)searchInput.placeholder=currentMapTab==='snippets'?t('ui.search_snippets'):t('ui.search_combinations_output_files');
 const subtitle=document.getElementById('subtitle');
 if(subtitle?.dataset.generatedLabel)subtitle.textContent=(t('ui.last_updated')+': ')+subtitle.dataset.generatedLabel;
 // This badge is computed from state; never translate its previously rendered text.
 updateLayerIndicator();
 // Translate dynamic captions without reinitializing open editors or discarding draft data.
 refreshLayerCountTranslations();
 if(document.getElementById('newLayerModal')?.classList.contains('on')){
   const selectedMap=layerPickerTargetRow?.querySelector('[data-role="map"]')?.value||'';
   const selectedNamed=[...(DATA.keymap_editor.named_layers||[]),...layerManagerNewLayers].find(x=>x.map===selectedMap);
   document.getElementById('newLayerTitle').textContent=layerPickerMode==='create'?t('ui.new_layer'):selectedNamed?t('ui.notice.17c454744f'):t('ui.notice.b1604dfc33');
   document.getElementById('newLayerSubtitle').textContent=layerPickerMode==='create'?t('ui.static.211c53b521'):selectedNamed?t('ui.layer.edit_name_and_key'):t('ui.layer.choose_physical_key');
   document.getElementById('newLayerHelp').textContent=t('ui.layer.trigger_help');
   const pid=document.getElementById('newLayerPhysicalId').value;
   const input=document.getElementById('newLayerTrigger').value;
   if(pid&&input){const item=layout.find(x=>String(x.physical_id||'')===pid);
     document.getElementById('newLayerSelected').textContent=t('ui.layer.selected_key',{label:item?.label||input,input,note:''});}
   else document.getElementById('newLayerSelected').textContent=t('ui.notice.91d70dd3f3');
 }
 // Dynamic toolbar tooltips contain no user content and are safe to localize.
 const gear=document.getElementById('deviceSettingsButton');
 if(gear){const kind=currentDeviceKind();gear.title=t(kind==='mouse'?'ui.configure_mouse_layout':'ui.configure_keyboard_layout');gear.setAttribute('aria-label',gear.title);}
}
function setGeneralSettings(newFields){
 generalSettings={...generalSettings,...newFields};
 saveGeneralSettings();
 applyGeneralSettings();
 renderStats();
 if(currentMapTab==='snippets')renderSnippets();
 else rerender();
 if(keyboardEditorState&&document.getElementById('layoutConfigurator').classList.contains('on'))syncKeyboardEditorInspector();
 if(mouseCfgState&&document.getElementById('mouseConfigurator').classList.contains('on'))mouseCfgInspector();
 if(!selectedKey){
   const detail=document.getElementById('detail');
   if(detail)detail.innerHTML='<span class="muted">'+t('ui.details.pick_key')+'</span>';
 }

}
function openGeneralSettings(){
 const modal=document.getElementById('generalSettingsModal');
 applyGeneralSettings();modal.classList.add('on');modal.setAttribute('aria-hidden','false');
 document.getElementById('generalCodeFont').focus();
}
function closeGeneralSettings(){
 const modal=document.getElementById('generalSettingsModal');
 modal.classList.remove('on');modal.setAttribute('aria-hidden','true');
 document.getElementById('generalSettingsButton').focus();
}
function initGeneralSettings(){
 const get=id=>document.getElementById(id);
 get('generalSettingsButton').addEventListener('click',openGeneralSettings);
 get('generalSettingsClose').addEventListener('click',closeGeneralSettings);
 get('generalSettingsDone').addEventListener('click',closeGeneralSettings);
 get('generalSettingsModal').addEventListener('click',e=>{if(e.target.id==='generalSettingsModal')closeGeneralSettings()});
 get('generalCodeFont').addEventListener('change',e=>setGeneralSettings({codeFont:e.target.value}));
 get('generalLanguage').addEventListener('change',e=>setGeneralSettings({language:e.target.value}));
 get('generalSettingsReset').addEventListener('click',()=>setGeneralSettings({...DEFAULT_GENERAL_SETTINGS}));
 applyGeneralSettings();
}

// Device layouts are external JSON files embedded by the Python builder.
// Keyboard geometry is expressed in u; mouse geometry is expressed in px.
const KEYBOARD_LAYOUT=DATA.keyboard_layout||{};
const KEYBOARD_GEOMETRY=KEYBOARD_LAYOUT.geometry||{};
const layout=Array.isArray(KEYBOARD_LAYOUT.keys)?KEYBOARD_LAYOUT.keys:[];
const U=Number(KEYBOARD_GEOMETRY.unit_px)||57;
const KEY_GAP_PX=Number(KEYBOARD_GEOMETRY.key_gap_px)||5;
const KEYBOARD_START_X_PX=Number.isFinite(Number(KEYBOARD_GEOMETRY.start_x_px))?Number(KEYBOARD_GEOMETRY.start_x_px):12;
const KEYBOARD_START_Y_PX=Number.isFinite(Number(KEYBOARD_GEOMETRY.start_y_px))?Number(KEYBOARD_GEOMETRY.start_y_px):14;

function layoutItemInput(item){
  // A firmware-only key with no AHK signal has no logical hotkey identity.
  if(item?.configurable===false&&!String(item?.input??'').trim())return '';
  const fallback=String(item?.input??item?.id??'');
  const native=profileNativeForItem(item,KEYBOARD_LAYOUT);
  return String(native?.base??fallback);
}
function layoutProp(item,snake,legacy){return item?.[snake]??item?.[legacy]}

const NS='http://www.w3.org/2000/svg';

function svgFontSizeForCssPixels(svg,cssPx){
  const vb=svg?.viewBox?.baseVal;
  const rect=svg?.getBoundingClientRect?.();
  const scale=(vb&&vb.width&&rect&&rect.width) ? rect.width/vb.width : 1;
  return cssPx/Math.max(scale,0.01);
}
const contextSel=document.getElementById('contextSelect'), search=document.getElementById('search');
const allLayersToggle=document.getElementById('allLayersToggle');
const activeLayerLabel=document.getElementById('activeLayerLabel');
const detailAllHotkeysToggle=document.getElementById('detailAllHotkeysToggle');
const detailScopeToggleWrap=document.getElementById('detailScopeToggleWrap');
const layerControls=document.getElementById('layerControls');
const contextControls=document.getElementById('contextControls');

let selectedKey=null;
let currentMapTab='keyboard';
let mapSearchCache='';
let snippetSearchCache='';
let selectedSnippetId=null;
let editingSnippetOriginal=null;
let pendingDeleteSnippet=null;
let snippetOperationPending=false;
let outputEditorItem=null;
let outputEditorBusy=false;
let layerManagerBusy=false;
let layerManagerCustomOriginal=[];
let layerManagerNewLayers=[];
let layerManagerPurgeMaps=new Set();
let virtualInputItem=null;
let virtualInputBusy=false;
let layerManagerRenames=new Map();
let layerPickerTargetRow=null;
let layerPickerMode='create';
let hotkeyEditorMode='add';
let editingHotkeyEntry=null;
let pendingDeleteHotkey=null;
let hotkeyOperationPending=false;
let hotkeyTargetContext='Global';
let contextAppsState=[];
let selectedContextApp=null;
let hotkeyContextPicking=false;
let hotkeyPendingApp=null;
let selectingDeviceType=null;
let deviceSelectionPending=false;
let hardwareRefreshPending=false;
let keyboardEditorState=null;
let keyboardEditorOriginal=null;
let keyboardEditorCreateMode=false;
let keyboardEditorCreateTemplateId='';
let layoutDiscardAction=null;
let keyboardEditorSelectedIndex=null;
let keyboardEditorSelectedIds=new Set();
let keyboardEditorUndo=[];
let keyboardEditorRedo=[];
let keyboardEditorPointer=null;
let keyboardEditorBusy=false;
let keyboardEditorCanvasViewBox=null;
let keyboardEditorClipboard=null;
const ISO_ENTER_DEFAULT_TOP_W=1.5;
const ISO_ENTER_DEFAULT_BOTTOM_W=1.25;
const ISO_ENTER_H=2;
const EDITOR_MAX_KEY_W_U=8;
const EDITOR_MAX_KEY_H_U=4;
let snippetState=(DATA.snippets||[]).map(s=>({...s}));
const activeModifiers=new Set();

const MODIFIER_KEYS={
  'Ctrl':   {token:'LCtrl', label:'LCtrl'},
  'LCtrl':  {token:'LCtrl', label:'LCtrl'},
  'LControl':{token:'LCtrl',label:'LCtrl'},
  'RCtrl':  {token:'RCtrl', label:'RCtrl'},
  'RControl':{token:'RCtrl',label:'RCtrl'},
  'LWin':   {token:'LWin', label:'LWin'},
  'RWin':   {token:'RWin', label:'RWin'},
  'Shift':  {token:'LShift', label:'LShift'},
  'LShift': {token:'LShift', label:'LShift'},
  'RShift': {token:'RShift', label:'RShift'},
  'Alt':    {token:'LAlt', label:'LAlt'},
  'LAlt':   {token:'LAlt', label:'LAlt'},
  'RAlt':   {token:'RAlt', label:'RAlt'},
  'AltGr':  {token:'AltGr', label:'AltGr'}
};

function profileUsesAltGr(layoutObj=KEYBOARD_LAYOUT){
  const profile=inputProfileForLayout(layoutObj);
  if(!profile||!profile.keys)return false;
  for(const physicalId of Object.keys(profile.keys)){
    const native=profileNativeForItem({physical_id:physicalId},layoutObj);
    if(native&&(Object.prototype.hasOwnProperty.call(native,'altgr')||Object.prototype.hasOwnProperty.call(native,'shift_altgr')))return true;
  }
  return false;
}
function virtualInputForItem(item){
  const pid=String(item?.physical_id||'');
  return (DATA.keymap_editor?.virtual_inputs||[]).find(x=>x.physical===pid)||null;
}
function ahkInputForItem(item){
  if(item?.configurable===false&&!String(item?.input??'').trim())return '';
  return virtualInputForItem(item)?.target||String(item?.input||'');
}
function canReassignVirtualInput(item){
  return Boolean(item&&item.configurable!==false &&
    (DATA.keymap_editor?.virtual_input_sources||[]).includes(String(item.input||'')));
}
function modifierDefForItem(item,inputValue=''){
  if(item?.configurable===false&&!String(item?.input??'').trim())return null;
  const physical=String(item?.physical_id||'');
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
  return physicalMap[physical]||MODIFIER_KEYS[input]||null;
}

function normKey(k){return (k||'').toLowerCase()}
function keyboardLayoutItem(key){
  const nk=normKey(key);
  if(!nk)return null;
  return layout.find(item=>normKey(layoutItemInput(item))===nk)||null;
}
function mouseLayoutItem(key){
  const nk=normKey(key);
  if(!nk)return null;
  const controls=Array.isArray(DATA.mouse_layout?.controls)?DATA.mouse_layout.controls:[];
  return controls.find(item=>normKey(layoutItemInput(item))===nk)||null;
}
function keyDisplayName(key){
  const keyboardItem=keyboardLayoutItem(key);
  const mouseItem=mouseLayoutItem(key);
  return layoutProp(keyboardItem,'display_name','displayName')
    ||layoutProp(mouseItem,'display_name','displayName')
    ||key;
}
function keyIsConfigurable(key){
  const item=keyboardLayoutItem(key)||mouseLayoutItem(key);
  return item?.configurable!==false;
}
function trimText(s,maxChars){s=String(s??'');if(maxChars<=3)return s.slice(0,maxChars);return s.length>maxChars?s.slice(0,maxChars-3)+'...':s}
function setTrimmedTextWithTooltip(g,textNode,fullText,maxChars){
  const full=String(fullText??'');
  const shown=trimText(full,maxChars);
  textNode.textContent=shown;

  if(shown!==full){
    let title=g.querySelector('title[data-trim-tooltip="1"]');
    if(!title){
      title=document.createElementNS(NS,'title');
      title.setAttribute('data-trim-tooltip','1');
      g.insertBefore(title,g.firstChild);
    }

    const existing=title.textContent ? title.textContent.split('\n') : [];
    if(!existing.includes(full)){
      existing.push(full);
      title.textContent=existing.join('\n');
    }
  }
}
function optionize(sel, values, allLabel, includeCreateAction=false){
  sel.innerHTML='';

  const cleaned=values.filter(v=>!String(v).startsWith('Condizione interna:'));
  const ordered=[...cleaned];

  const gi=ordered.indexOf('Global');
  if(gi>=0)ordered.splice(gi,1);

  if(cleaned.includes('Global')){
    const global=document.createElement('option');
    global.value='Global';
    global.textContent=t('ui.context.global_label');
    sel.appendChild(global);
  }

  const all=document.createElement('option');
  all.value='*';
  all.textContent=`(${allLabel})`;
  sel.appendChild(all);

  ordered.forEach(v=>{
    const x=document.createElement('option');
    x.value=v;
    x.textContent=v;
    sel.appendChild(x);
  });

  if(includeCreateAction){
    const separator=document.createElement('option');
    separator.disabled=true;
    separator.textContent='──────────';
    sel.appendChild(separator);

    const create=document.createElement('option');
    create.value='__new_context__';
    create.textContent=t('ui.new_context');
    sel.appendChild(create);
  }
}
function unique(vals){return [...new Set(vals.filter(Boolean))].sort((a,b)=>a.localeCompare(b,'it'))}
function normalizeModifierToken(m){
  const aliases={
    'Ctrl':'Ctrl','L-Ctrl':'LCtrl','R-Ctrl':'RCtrl',
    'Shift':'Shift','L-Shift':'LShift','R-Shift':'RShift',
    'Alt':'Alt','L-Alt':'LAlt','R-Alt':'RAlt',
    'Win':'Win','L-Win':'LWin','R-Win':'RWin',
    'AltGr':'AltGr'
  };
  return aliases[m]||m;
}

function selectorAcceptsEntryModifier(selector,entryMod){
  const m=normalizeModifierToken(entryMod);
  if(visualLayerForInput(selector))return normKey(selector)===normKey(m);
  const accepted={
    'LCtrl':new Set(['Ctrl','LCtrl']),
    'RCtrl':new Set(['Ctrl','RCtrl']),
    'LShift':new Set(['Shift','LShift']),
    'RShift':new Set(['Shift','RShift']),
    'LAlt':new Set(['Alt','LAlt']),
    'RAlt':new Set(['Alt','RAlt']),
    'AltGr':new Set(['AltGr']),
    'LWin':new Set(['Win','LWin']),
    'RWin':new Set(['Win','RWin'])
  };
  return (accepted[selector]||new Set([selector])).has(m);
}

function entryMatchesActiveModifiers(e){
  if(allLayersToggle.checked)return true;

  const entryMods=(e.modifiers||[]).map(normalizeModifierToken);
  const selectors=[...activeModifiers];

  if(!selectors.length)return entryMods.length===0;
  if(entryMods.length!==selectors.length)return false;

  return selectors.every(sel=>entryMods.some(m=>selectorAcceptsEntryModifier(sel,m)));
}

function activeLayerText(){
  if(allLayersToggle.checked)return t('ui.all_layers');
  if(!activeModifiers.size)return 'Base';

  const labels={
    LCtrl:'LCtrl',RCtrl:'RCtrl',
    LShift:'Shift',RShift:'RShift',
    LAlt:'Alt',RAlt:'RAlt',AltGr:'AltGr',
    LWin:'Win',RWin:'RWin',F24:'F24',F14:'F14'
  };
  return [...activeModifiers].map(t=>labels[t]||t).join(' + ');
}

function updateLayerIndicator(){
  const visual=[...activeModifiers].some(x=>visualLayerForInput(x));
  activeLayerLabel.textContent=visual&&!allLayersToggle.checked?[...activeModifiers].map(x=>visualLayerForInput(x)?.name||x).join(' + '):activeLayerText();
}

function currentComboLabels(key){
  const labels={
    LCtrl:'LCtrl', RCtrl:'RCtrl',
    LShift:'LShift', RShift:'RShift',
    LAlt:'LAlt', RAlt:'RAlt', AltGr:'AltGr',
    LWin:'LWin', RWin:'RWin', F24:'F24', F14:'F14'
  };
  return [...activeModifiers].map(t=>labels[t]||t).concat([keyDisplayName(key)]);
}

function currentComboDisplay(key){
  return currentComboLabels(key).join(' + ');
}

function ahkKeyName(key){
  const aliases={
    'Ctrl':'LControl',
    'Shift':'LShift',
    'Alt':'LAlt',
    'AltGr':'RAlt',
    'LWin':'LWin',
    'RWin':'RWin',
    'RCtrl':'RControl',
    'RShift':'RShift'
  };
  return aliases[key]||key;
}

function currentAhkLhs(key){
  const mods=[...activeModifiers];
  const customTokens=new Set([...(DATA.keymap_editor?.custom_bindings||[]).map(x=>x.trigger),...visualLayerRows().filter(x=>visualLayerForInput(x.trigger)).map(x=>x.trigger)]);
  const special=mods.filter(m=>customTokens.has(m));
  const regular=mods.filter(m=>!customTokens.has(m));

  const symbols={
    LCtrl:'<^', RCtrl:'>^',
    LShift:'<+', RShift:'>+',
    LAlt:'<!', RAlt:'>!', AltGr:'<^>!',
    LWin:'<#', RWin:'>#'
  };

  let prefix=regular.map(m=>symbols[m]||'').join('');
  const k=ahkKeyName(key);

  if(special.length){
    // Binding-defined custom prefix keys; no F14/F24 hardcodes.
    // Extra standard modifiers are kept as a conventional AHK prefix.
    return prefix + special.join(' & ') + ' & ' + k;
  }

  return prefix + k;
}

function currentComboHotkeys(key){
  /* MAP_VARIANT_MANAGED */if(allLayersToggle.checked&&activeModifiers.size)return [];/* MAP_VARIANT_STANDALONE if(allLayersToggle.checked)return []; MAP_VARIANT_END */

  const c=contextSel.value;
  const nk=normKey(key);

  return DATA.entries.filter(e=>
    e.kind==='hotkey' &&
    entryMatchesActiveDevice(e) &&
    normKey(e.key)===nk &&
    /* MAP_VARIANT_MANAGED */(allLayersToggle.checked ? !(e.modifiers||[]).length : entryMatchesActiveModifiers(e))/* MAP_VARIANT_STANDALONE entryMatchesActiveModifiers(e) MAP_VARIANT_END */ &&
    (c==='*'||e.context===c)
  );
}

function buildHotkeySnippet(key){
  // The action description is a separate field, never embedded in the code editor.
  const lhs=currentAhkLhs(key);
  return `${lhs}::\n\t\nreturn`;
}

function hotkeyEditableDescription(entry){
  // Detach only the annotation directly adjacent to the label and inside the
  // verified source fragment. All other comments stay verbatim in the editor.
  const lines=String(entry?.source_code||'').replace(/\r\n/g,'\n').split('\n');
  const description=String(entry?.action_name||'').trim();
  if(!description)return {code:lines.join('\n'),name:''};
  const labelIndex=lines.findIndex(line=>!/^\s*;/.test(line)&&/::/.test(line));
  if(labelIndex<1)return {code:lines.join('\n'),name:''};
  const match=lines[labelIndex-1].match(/^\s*;\s*(?:@map\s*:\s*)?(.+?)\s*$/i);
  if(!match||match[1].trim()!==description)return {code:lines.join('\n'),name:''};
  lines.splice(labelIndex-1,1);
  return {code:lines.join('\n'),name:description};
}

function preferredHotkeyFileForContext(context){
  const files=hotkeyTargetFiles();
  if(context==='Global'){
    return files.find(f=>/^AHK\/Hotkeys\/Global\.ahk$/i.test(f))||
      files.find(f=>/^AHK\/Hotkeys\//i.test(f))||'';
  }
  const appFiles=files.filter(f=>/^AHK\/Apps\//i.test(f));
  const normalize=s=>String(s||'').toLowerCase().replace(/[^a-z0-9]/g,'');
  const wanted=normalize(context);
  const exact=appFiles.find(f=>normalize(f.split('/').pop().replace(/\.ahk$/i,''))===wanted);
  if(exact)return exact;
  const counts=new Map();
  for(const e of DATA.entries){
    if(e.kind==='hotkey'&&e.context===context&&appFiles.includes(e.source)){
      counts.set(e.source,(counts.get(e.source)||0)+1);
    }
  }
  return [...counts].sort((a,b)=>b[1]-a[1])[0]?.[0]||'';
}

function hotkeyContextAllowed(file,context){return Boolean(file&&hotkeyContextsForFile(file).includes(context));}
function hotkeyContextsForFile(file){
  if(!file)return [];
  if(file==='__new__')return DATA.hotkey_new_file_contexts||['Global'];
  return DATA.hotkey_destination_contexts?.[file]||[];
}

function refreshHotkeyContextInfo(preferred=''){
  if(hotkeyEditorMode!=='add')return;
  const file=document.getElementById('addHotkeyFile')?.value||'';
  const choices=hotkeyContextsForFile(file);
  const wrap=document.getElementById('addHotkeyContextWrap');
  const selector=document.getElementById('addHotkeyContext');
  const banner=document.getElementById('addHotkeyContextInfo');
  const hint=document.getElementById('addHotkeyContextHint');
  const label=document.getElementById('addHotkeyContextLabel');
  const previous=selector.value;
  selector.innerHTML='';
  const opt=(value,name)=>{
    const el=document.createElement('option');el.value=value;el.textContent=name;selector.appendChild(el);
  };
  if(!file){
    hotkeyTargetContext='';
    wrap.classList.add('hidden');
    banner.textContent='Contesto di destinazione: scegli prima un file AHK.';
    return;
  }
  if(!choices.length){
    hotkeyTargetContext='';
    wrap.classList.add('hidden');
    banner.textContent=t('ui.notice.92e4766b44');
    return;
  }
  if(file==='__new__'||choices.length>1){
    wrap.classList.remove('hidden');
    opt('','(Scegli contesto)');
    for(const context of choices)opt(context,context);
    // Preserve an explicit user choice for the same file only. A new file
    // always requires confirmation; an ambiguous existing file can start
    // from the already visible Map context if it really exists in the file.
    const selected=choices.includes(preferred)?preferred:'';
    selector.value=selected;
    hotkeyTargetContext=selected;
    label.dataset.i18n=file==='__new__'?'ui.hotkey.new_file_context':'ui.context_in_file';
    label.textContent=t(label.dataset.i18n);
    hint.textContent=file==='__new__'
      ? t('ui.hotkey.new_file_context_hint')
      : 'Questo file contiene più sezioni: scegli dove inserire la hotkey.';
    banner.textContent=selected?`Contesto di destinazione: ${selected} · ${file==='__new__'?'nuovo file':file}`:
      t('ui.hotkey.destination_select');
    return;
  }
  wrap.classList.add('hidden');
  hotkeyTargetContext=choices[0];
  opt(choices[0],choices[0]);
  banner.textContent=t('ui.hotkey.destination',{context:hotkeyTargetContext});
}

function hotkeyFileSelectionChanged(){
  updateHotkeyNewFilePanel();
  if(hotkeyEditorMode==='add')refreshHotkeyContextInfo(hotkeyTargetContext||contextSel.value);
}

function createActionRequestId(){
  return `a${Date.now().toString(36)}_${Math.random().toString(36).slice(2,10)}`;
}

function waitForActionBackend(requestId,callback){
  const started=Date.now();
  const timeoutMs=60000;
  let done=false;
  window.__AHKMAP_ACTION_ACKS__=window.__AHKMAP_ACTION_ACKS__||{};

  function finish(result){
    if(done)return;
    done=true;
    callback(result);
  }

  function poll(){
    if(done)return;
    const existing=window.__AHKMAP_ACTION_ACKS__[requestId];
    if(existing){
      if(existing.handler_version && DATA.handler_version &&
         existing.handler_version!==DATA.handler_version){
        finish({request_id:requestId,ok:false,message:`Handler autohotkey-map:// non allineato: v${existing.handler_version} invece di v${DATA.handler_version}.`});
        return;
      }
      finish(existing);
      return;
    }
    if(Date.now()-started>timeoutMs){
      finish({request_id:requestId,ok:false,message:'Nessuna conferma dal backend entro 60 secondi.'});
      return;
    }
    const script=document.createElement('script');
    script.async=true;
    script.src=`action_ack_${requestId}.js?v=${Date.now()}`;
    script.onload=()=>{
      script.remove();
      const ack=window.__AHKMAP_ACTION_ACKS__[requestId];
      if(ack)finish(ack); else setTimeout(poll,150);
    };
    script.onerror=()=>{script.remove();setTimeout(poll,180)};
    document.head.appendChild(script);
  }
  setTimeout(poll,150);
}

function actionProtocolUri(action,params){
  const query=Object.entries(params)
    .map(([k,v])=>`${encodeURIComponent(k)}=${encodeURIComponent(String(v??''))}`)
    .join('&');
  return `autohotkey-map://${action}?${query}`;
}

function deviceCatalog(kind){
  if(kind==='keyboard')return Array.isArray(DATA.device_catalog?.keyboards)?DATA.device_catalog.keyboards:[];
  if(kind==='mouse')return Array.isArray(DATA.device_catalog?.mice)?DATA.device_catalog.mice:[];
  return [];
}

function currentDeviceKind(){
  if(currentMapTab==='keyboard')return 'keyboard';
  if(currentMapTab==='mouse')return 'mouse';
  return null;
}

function activeDeviceId(kind){
  return String(DATA.active_devices?.[kind]||'');
}

function activeDeviceInfo(kind){
  const id=activeDeviceId(kind);
  return deviceCatalog(kind).find(item=>String(item.id)===id)||null;
}

function updateEmptyDeviceViews(){
  for(const kind of ['keyboard','mouse']){
    const empty=kind==='keyboard'?!layout.length:!MOUSE_KEYS.length;
    const pane=document.getElementById(kind==='keyboard'?'keyboardPane':'mousePane');
    const panel=document.getElementById(kind==='keyboard'?'keyboardEmptyState':'mouseEmptyState');
    pane.classList.toggle('emptyDevice',empty);
    panel.hidden=!empty;
  }
}
function startEmptyDeviceCreation(kind){
  if(kind==='keyboard'){
    if(keyboardTemplateCatalog().length===0 || !(DATA.input_profile_catalog||[]).length){
      const el=document.querySelector('#keyboardEmptyState p');
      el.textContent=t('onboarding.keyboard_missing');return;
    }
    openLayoutTemplateModal();
  }else{
    if(!mouseCfgTemplateCatalog().length){
      document.querySelector('#mouseEmptyState p').textContent=t('onboarding.mouse_missing');return;
    }
    mouseCfgTemplateOpen();
  }
}

function updateDeviceToolbar(){
  const toolbar=document.getElementById('deviceToolbar');
  const button=document.getElementById('activeDeviceButton');
  const settings=document.getElementById('deviceSettingsButton');
  const name=document.getElementById('activeDeviceName');
  const kind=currentDeviceKind();

  if(!kind){
    toolbar.classList.add('hidden');
    settings.classList.add('hidden');
    return;
  }

  toolbar.classList.remove('hidden');
  settings.classList.remove('hidden');
  settings.title=t(kind==='mouse'?'ui.configure_mouse_layout':'ui.configure_keyboard_layout');
  settings.setAttribute('aria-label',settings.title);
  const info=activeDeviceInfo(kind);
  const missing=!deviceCatalog(kind).length;
  name.textContent=missing?t('onboarding.no_layout'):info?.name||activeDeviceId(kind);
  button.disabled=missing;
  settings.disabled=missing;
  document.getElementById('layerManagerButton').classList.toggle('hidden',missing);
  const configured=!!DATA.active_devices_configured?.[kind];
  // Badge appearance reflects a real loaded layout, not a stale/local selection marker.
  button.classList.toggle('unconfigured',!info);
  button.title=info
    ? `Cambia ${kind==='keyboard'?'tastiera':'mouse'} attivo`
    : t('onboarding.no_layout');
}

function closeDeviceSelectModal(){
  if(deviceSelectionPending)return;
  const modal=document.getElementById('deviceSelectModal');
  modal.classList.remove('on');
  modal.setAttribute('aria-hidden','true');
  selectingDeviceType=null;
  setBackendMessage('deviceSelectStatus','');
}

function setDeviceSelectionBusy(busy,message=''){
  deviceSelectionPending=busy;
  document.querySelectorAll('#deviceSelectList button').forEach(btn=>btn.disabled=busy);
  document.getElementById('deviceSelectCancel').disabled=busy;
  document.getElementById('deviceSelectClose').disabled=busy;
  document.getElementById('deviceSelectCreate').disabled=busy;
  setBackendMessage('deviceSelectStatus',message,busy?'pending':'');
}

// Identical edit/delete SVG paths and button base classes as the original
// Layer Manager. No nested buttons and no parallel configurators.
const devicePencilSvg='<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L8 18l-4 1 1-4Z"/></svg>';
const deviceTrashSvg='<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 6h18"/><path d="M8 6V4h8v2"/><path d="M19 6l-1 14H6L5 6"/><path d="M10 11v5M14 11v5"/></svg>';
let deviceQuickDeleteTarget=null;
function renderDeviceChoices(){
  const list=document.getElementById('deviceSelectList');
  list.replaceChildren();
  const kind=selectingDeviceType,active=activeDeviceId(kind);
  for(const item of deviceCatalog(kind)){
    const id=String(item.id||''),isActive=id===active;
    const row=document.createElement('div');row.className='deviceChoice'+(isActive?' active':'');
    const choose=document.createElement('button');choose.type='button';choose.className='deviceChoiceSelect';
    choose.setAttribute('aria-label',(item.name||id));
    const title=document.createElement('div');title.className='deviceChoiceName';title.textContent=item.name||id;
    const meta=document.createElement('div');meta.className='deviceChoiceMeta';meta.textContent=id;
    choose.append(title,meta);
    choose.addEventListener('click',()=>selectDeviceLayout(kind,id));
    const end=document.createElement('div');end.className='deviceChoiceEnd';
    const edit=document.createElement('button');edit.type='button';
    edit.className='snippetIconButton layerRowIcon deviceRowAction';
    edit.title=t('ui.notice.17c454744f');edit.setAttribute('aria-label',edit.title+' · '+(item.name||id));
    edit.innerHTML=devicePencilSvg;
    edit.addEventListener('click',()=>quickEditDevice(kind,id));
    const remove=document.createElement('button');remove.type='button';
    remove.className='snippetIconButton delete layerRowIcon deviceRowAction';
    remove.title=t('ui.delete_layout');remove.setAttribute('aria-label',remove.title+' · '+(item.name||id));
    remove.innerHTML=deviceTrashSvg;
    remove.addEventListener('click',()=>quickDeleteDevicePrompt(kind,item));
    end.append(edit,remove);
    row.append(choose,end);list.append(row);
  }
}
function quickEditDevice(kind,id){
  if(deviceSelectionPending||kind!==selectingDeviceType||!deviceCatalog(kind).some(x=>String(x.id)===id))return;
  if(id===activeDeviceId(kind)){
    closeDeviceSelectModal();if(kind==='keyboard')openKeyboardConfigurator();else openMouseConfigurator();
  }else selectDeviceLayout(kind,id,{resumeEdit:true});
}
function quickDeleteDevicePrompt(kind,item){
  if(deviceSelectionPending||kind!==selectingDeviceType||!item||
     !deviceCatalog(kind).some(x=>String(x.id)===String(item.id)&&x.file_hash===item.file_hash)||
     !/^[a-f0-9]{64}$/i.test(item.file_hash||''))return;
  deviceQuickDeleteTarget={kind,id:String(item.id),name:String(item.name||item.id),hash:String(item.file_hash)};
  document.getElementById('deviceQuickDeleteName').textContent=deviceQuickDeleteTarget.name;
  const remaining=deviceCatalog(kind).filter(x=>String(x.id)!==deviceQuickDeleteTarget.id);
  const isActive=deviceQuickDeleteTarget.id===activeDeviceId(kind);
  document.getElementById('deviceQuickDeleteFallback').textContent=isActive?
    (remaining.length?t('ui.notice.fallback_device',{name:remaining[0].name||remaining[0].id}):t('onboarding.delete_last_warning')):'';
  setBackendMessage('deviceQuickDeleteStatus','');
  document.getElementById('deviceQuickDeleteModal').classList.add('on');
  document.getElementById('deviceQuickDeleteModal').setAttribute('aria-hidden','false');
}
function closeDeviceQuickDelete(){
  if(deviceSelectionPending)return;
  document.getElementById('deviceQuickDeleteModal').classList.remove('on');
  document.getElementById('deviceQuickDeleteModal').setAttribute('aria-hidden','true');
  deviceQuickDeleteTarget=null;
}
function layoutDeleteError(message){
  const raw=String(message||'');
  if(raw==='Remove layout-specific remaps before deleting this keyboard layout')return t('ui.native_remap.delete_referenced');
  if(raw==='An operation is already in progress.')return t('ui.layout_delete.busy');
  if(/^(?:Invalid (?:v2 )?layout deletion(?: request; reopen the Map)?|Layout (?:is no longer in this project; reopen the Map|no longer uniquely available|source is ambiguous; reopen the Map|changed since (?:the )?Map (?:was )?opened(?:; reopen the Map)?)|Active (?:layout changed since the Map opened; reopen the Map|selection changed since the Map opened; reopen the Map|device references an unavailable layout)|Current device(?: selection)? changed; reopen Map)$/.test(raw))return t('ui.layout_delete.stale');
  // Preserve unknown interpreter/transaction diagnostics, with a localized heading.
  return t('ui.layout_delete.failed')+(raw?' — '+raw:'');
}
function confirmDeviceQuickDelete(){
  const target=deviceQuickDeleteTarget;
  if(deviceSelectionPending||!target||target.kind!==selectingDeviceType)return;
  const requestId=createActionRequestId();
  setDeviceSelectionBusy(true,t('ui.delete_layout')+'…');
  for(const id of ['deviceQuickDeleteClose','deviceQuickDeleteCancel','deviceQuickDeleteConfirm'])
    document.getElementById(id).disabled=true;
  setBackendMessage('deviceQuickDeleteStatus',t('ui.delete_layout')+'…','pending');
  window.location.href=actionProtocolUri('layout-delete',{
    request_id:requestId,kind:target.kind,layout_id:target.id,
    source_hash:target.hash,expected_active_id:activeDeviceId(target.kind)
  });
  waitForActionBackend(requestId,ack=>{
    if(!ack?.ok){
      setDeviceSelectionBusy(false);
      for(const id of ['deviceQuickDeleteClose','deviceQuickDeleteCancel','deviceQuickDeleteConfirm'])
        document.getElementById(id).disabled=false;
      setBackendMessage('deviceQuickDeleteStatus',layoutDeleteError(ack?.message),'error');
      return;
    }
    setBackendMessage('deviceQuickDeleteStatus','✓ '+t('ui.layout_delete.done'),'success');
    setTimeout(reloadMapAfterHotkeyChange,350);
  });
}

function actualDeviceCatalogIds(kind){
  return deviceCatalog(kind).map(x=>String(x.id||'')).filter(Boolean).sort((a,b)=>a.localeCompare(b));
}
function ensureHardwareFresh(kind,resume='selector'){
  if(!kind||hardwareRefreshPending||deviceSelectionPending)return;
  hardwareRefreshPending=true;
  const requestId=createActionRequestId();
  const button=document.getElementById('activeDeviceButton');
  const gear=document.getElementById('deviceSettingsButton');
  if(button)button.disabled=true;
  if(gear)gear.disabled=true;

  window.location.href=actionProtocolUri('device-refresh',{
    request_id:requestId,
    kind,
    known_ids:actualDeviceCatalogIds(kind).join('|')
  });

  waitForActionBackend(requestId,ack=>{
    hardwareRefreshPending=false;
    if(button)button.disabled=false;
    if(gear)gear.disabled=false;

    if(!ack?.ok){
      if(resume==='selector'){
        openDeviceSelectModal(kind);
        setBackendMessage('deviceSelectStatus',ack?.message||'Verifica layout non riuscita.','error');
      }else{
        if(kind==='mouse')mouseCfgStatus(ack?.message||'Verifica layout non riuscita.','error');
        else setConfiguratorStatus(ack?.message||'Verifica layout non riuscita.','error');
      }
      return;
    }

    if(ack.changed){
      sessionStorage.setItem('ahkmap_resume_after_refresh',JSON.stringify({kind,resume}));
      window.location.reload();
      return;
    }

    if(resume==='configurator'){if(kind==='mouse')openMouseConfigurator();else openKeyboardConfigurator();}
    else openDeviceSelectModal(kind);
  });
}
function openDeviceSelectModal(kind=currentDeviceKind()){
  if(!kind||deviceSelectionPending)return;
  selectingDeviceType=kind;
  document.getElementById('deviceSelectTitle').textContent=kind==='keyboard'?t('ui.notice.8bf68ec322'):t('ui.notice.0f1e0584d5');
  setBackendMessage('deviceSelectStatus','');
  renderDeviceChoices();
  const createButton=document.getElementById('deviceSelectCreate');
  const createKey=kind==='keyboard'?'device.new_keyboard':'device.new_mouse';
  createButton.dataset.i18n=createKey;
  createButton.textContent=t(createKey);
  const modal=document.getElementById('deviceSelectModal');
  modal.classList.add('on');
  modal.setAttribute('aria-hidden','false');
}

function createDeviceFromSelector(){
  if(deviceSelectionPending)return;
  const kind=selectingDeviceType;
  if(kind==='keyboard'){
    if(!keyboardTemplateCatalog().length || !(DATA.input_profile_catalog||[]).length){
      setBackendMessage('deviceSelectStatus',t('onboarding.keyboard_missing'),'error');return;
    }
  }else if(kind==='mouse'){
    if(!mouseCfgTemplateCatalog().length){
      setBackendMessage('deviceSelectStatus',t('onboarding.mouse_missing'),'error');return;
    }
  }else return;
  closeDeviceSelectModal();
  if(kind==='keyboard')openLayoutTemplateModal();
  else mouseCfgTemplateOpen();
}
function selectDeviceLayout(kind,layoutId,{resumeEdit=false}={}){
  if(deviceSelectionPending||!kind||!layoutId)return;
  if(layoutId===activeDeviceId(kind)&&DATA.active_devices_configured?.[kind]){
    closeDeviceSelectModal();
    if(resumeEdit){if(kind==='keyboard')openKeyboardConfigurator();else openMouseConfigurator()}
    return;
  }

  const requestId=createActionRequestId();
  setDeviceSelectionBusy(true,'Salvataggio layout attivo e rigenerazione mappa…');
  window.location.href=actionProtocolUri('device-select',{
    request_id:requestId,
    kind,
    layout_id:layoutId,
    resume_edit:resumeEdit?'1':'0'
  });
  waitForActionBackend(requestId,ack=>{
    if(!ack?.ok){
      setDeviceSelectionBusy(false);
      setBackendMessage('deviceSelectStatus',ack?.message||'Cambio layout non confermato.','error');
      return;
    }
    setBackendMessage('deviceSelectStatus',`✓ ${ack.message||'Layout aggiornato.'}`,'success');
    // A device switch rebuilds the page: preserve the active Mouse/Keyboard tab
    // and context through the same state handoff used by hotkey CRUD.
    setTimeout(reloadMapAfterHotkeyChange,450);
  });
}


function deepCloneJson(value){return JSON.parse(JSON.stringify(value))}
function roundEditorValue(value,step){return Math.round(value/step)*step}
function keyboardEditorSnap(){
  const snap=Number(keyboardEditorState?.geometry?.snap_u);
  return Number.isFinite(snap)&&snap>0?snap:0.25;
}
function editorKeyStableId(key){return String(key?.id||'')}
function editorSelectedKeys(){
  if(!keyboardEditorState)return [];
  return (keyboardEditorState.keys||[]).filter(k=>keyboardEditorSelectedIds.has(editorKeyStableId(k)));
}
function editorSelectedKey(){
  const keys=editorSelectedKeys();
  return keys.length===1?keys[0]:null;
}
function editorHasSelection(){return editorSelectedKeys().length>0}
function normalizeKeyboardEditorSelection(){
  if(!keyboardEditorState){keyboardEditorSelectedIds=new Set();keyboardEditorSelectedIndex=null;return}
  const existing=new Set((keyboardEditorState.keys||[]).map(editorKeyStableId));
  keyboardEditorSelectedIds=new Set([...keyboardEditorSelectedIds].filter(id=>existing.has(id)));
  if(keyboardEditorSelectedIndex!==null){
    const key=keyboardEditorState.keys?.[keyboardEditorSelectedIndex];
    if(!key||!keyboardEditorSelectedIds.has(editorKeyStableId(key)))keyboardEditorSelectedIndex=null;
  }
  if(keyboardEditorSelectedIndex===null&&keyboardEditorSelectedIds.size){
    keyboardEditorSelectedIndex=(keyboardEditorState.keys||[]).findIndex(k=>keyboardEditorSelectedIds.has(editorKeyStableId(k)));
    if(keyboardEditorSelectedIndex<0)keyboardEditorSelectedIndex=null;
  }
}
function setKeyboardEditorSelection(ids,primaryId=''){
  keyboardEditorSelectedIds=new Set((ids||[]).map(String));
  const keys=keyboardEditorState?.keys||[];
  let idx=primaryId?keys.findIndex(k=>editorKeyStableId(k)===String(primaryId)):-1;
  if(idx<0&&keyboardEditorSelectedIds.size)idx=keys.findIndex(k=>keyboardEditorSelectedIds.has(editorKeyStableId(k)));
  keyboardEditorSelectedIndex=idx>=0?idx:null;
}
function setConfiguratorStatus(message='',kind=''){
  const el=document.getElementById('configuratorStatus');
  el.textContent=message||'';
  el.className='configuratorStatus'+(kind?` ${kind}`:'');
}
function keyboardEditorHasUnsavedChanges(){
  return !!keyboardEditorState&&!!keyboardEditorOriginal&&JSON.stringify(keyboardEditorState)!==JSON.stringify(keyboardEditorOriginal);
}
function keyboardEditorIsDirty(){
  if(!keyboardEditorState)return false;
  if(keyboardEditorCreateMode)return true;
  return keyboardEditorHasUnsavedChanges();
}
function updateKeyboardEditorControls(){
  const dirty=keyboardEditorIsDirty();
  document.getElementById('configuratorDirty').classList.toggle('on',dirty);
  document.getElementById('configuratorUndo').disabled=keyboardEditorBusy||keyboardEditorUndo.length===0;
  document.getElementById('configuratorRedo').disabled=keyboardEditorBusy||keyboardEditorRedo.length===0;
  const hasSelection=editorHasSelection();
  document.getElementById('configuratorDuplicateKey').disabled=keyboardEditorBusy||!hasSelection;
  document.getElementById('configuratorDeleteKey').disabled=keyboardEditorBusy||!hasSelection;
  document.getElementById('configuratorSave').disabled=keyboardEditorBusy||!dirty;
  document.getElementById('configuratorSaveAs').disabled=keyboardEditorBusy;
  document.getElementById('configuratorNewFromTemplate').disabled=keyboardEditorBusy;
  document.getElementById('configuratorDeleteLayout').disabled=keyboardEditorBusy||keyboardEditorCreateMode;
  document.getElementById('configuratorDeleteLayout').title=keyboardEditorCreateMode?'La nuova tastiera non è ancora stata salvata.':'Elimina il layout tastiera attivo';
  document.getElementById('configuratorAddKey').disabled=keyboardEditorBusy;
  document.getElementById('configuratorBack').disabled=keyboardEditorBusy;
}
function pushKeyboardEditorHistory(before){
  if(!before)return;
  keyboardEditorUndo.push(before);
  if(keyboardEditorUndo.length>60)keyboardEditorUndo.shift();
  keyboardEditorRedo=[];
}
function keyboardEditorUndoAction(){
  if(keyboardEditorBusy||!keyboardEditorUndo.length)return;
  const selectedIndices=(keyboardEditorState.keys||[]).map((k,i)=>keyboardEditorSelectedIds.has(k.id)?i:-1).filter(i=>i>=0);
  keyboardEditorRedo.push(deepCloneJson(keyboardEditorState));
  keyboardEditorState=keyboardEditorUndo.pop();
  setKeyboardEditorSelection(selectedIndices.map(i=>keyboardEditorState.keys[i]?.id).filter(Boolean));
  normalizeKeyboardEditorSelection();
  renderKeyboardEditor();
}
function keyboardEditorRedoAction(){
  if(keyboardEditorBusy||!keyboardEditorRedo.length)return;
  const selectedIndices=(keyboardEditorState.keys||[]).map((k,i)=>keyboardEditorSelectedIds.has(k.id)?i:-1).filter(i=>i>=0);
  keyboardEditorUndo.push(deepCloneJson(keyboardEditorState));
  keyboardEditorState=keyboardEditorRedo.pop();
  setKeyboardEditorSelection(selectedIndices.map(i=>keyboardEditorState.keys[i]?.id).filter(Boolean));
  normalizeKeyboardEditorSelection();
  renderKeyboardEditor();
}
function uniqueEditorKeyId(base='key'){
  const existing=new Set((keyboardEditorState?.keys||[]).map(k=>String(k.id||'').toLowerCase()));
  let root=String(base||'key').toLowerCase().replace(/[^a-z0-9._-]+/g,'-').replace(/^-+|-+$/g,'')||'key';
  if(!existing.has(root))return root;
  let i=2;while(existing.has(`${root}-${i}`))i++;return `${root}-${i}`;
}
function editorCustomPhysicalId(keyId){
  const existing=new Set((keyboardEditorState?.keys||[]).map(k=>String(k.physical_id||'').toLowerCase()).filter(Boolean));
  let root=`Custom.${String(keyId||'key').replace(/[^A-Za-z0-9._-]+/g,'-')}`;
  if(!existing.has(root.toLowerCase()))return root;
  let i=2;while(existing.has(`${root}.${i}`.toLowerCase()))i++;return `${root}.${i}`;
}
function cloneEditorKeyWithFreshIdentity(key){
  const copy=deepCloneJson(key);
  copy.id=uniqueEditorKeyId(draftKeySlug(copy.label||copy.input,'key'));
  copy.physical_id=editorCustomPhysicalId(copy.id);
  copy._editor_draft=true;delete copy._editor_manual_id;delete copy._editor_manual_physical;
  delete copy._editor_restore_w;delete copy._editor_restore_h;
  return copy;
}
function isoEnterTopWidthU(key){
  const value=Number(key?.top_w);
  return Number.isFinite(value)&&value>0?value:ISO_ENTER_DEFAULT_TOP_W;
}
function isoEnterBottomWidthU(key){
  const value=Number(key?.bottom_w??key?.stem_w);
  return Number.isFinite(value)&&value>0?value:ISO_ENTER_DEFAULT_BOTTOM_W;
}
function isoEnterOverallWidthU(key){
  return Math.max(isoEnterTopWidthU(key),isoEnterBottomWidthU(key));
}
function isoEnterTopOffsetU(key){
  return isoEnterOverallWidthU(key)-isoEnterTopWidthU(key);
}
function isoEnterBottomOffsetU(key){
  return isoEnterOverallWidthU(key)-isoEnterBottomWidthU(key);
}
function isoEnterLabelRegion(key,unit,gap){
  const top=isoEnterTopWidthU(key);
  const bottom=isoEnterBottomWidthU(key);
  const useBottom=bottom>top;
  const width=useBottom?bottom:top;
  const offset=useBottom?isoEnterBottomOffsetU(key):isoEnterTopOffsetU(key);
  return {
    x:unit*offset,
    y:useBottom?unit:0,
    w:Math.max(1,unit*width-gap),
    h:Math.max(1,unit-gap)
  };
}
function isoEnterPathD(key,unit,gap){
  const overall=isoEnterOverallWidthU(key);
  const right=unit*overall-gap;
  const topLeft=unit*isoEnterTopOffsetU(key);
  const bottomLeft=unit*isoEnterBottomOffsetU(key);
  const totalH=unit*ISO_ENTER_H-gap;
  const splitY=unit-gap;
  const outerR=6,innerR=8;
  const diff=bottomLeft-topLeft;

  // Rettangolo 2u quando le due metà hanno la stessa larghezza.
  if(Math.abs(diff)<0.01){
    return `M ${topLeft+outerR} 0 H ${right-outerR} Q ${right} 0 ${right} ${outerR} V ${totalH-outerR} Q ${right} ${totalH} ${right-outerR} ${totalH} H ${bottomLeft+outerR} Q ${bottomLeft} ${totalH} ${bottomLeft} ${totalH-outerR} V ${outerR} Q ${bottomLeft} 0 ${bottomLeft+outerR} 0 Z`;
  }

  if(diff>0){
    // Classico ISO: parte alta più larga, parte bassa rientrata a sinistra.
    return `M ${topLeft+outerR} 0 H ${right-outerR} Q ${right} 0 ${right} ${outerR} V ${totalH-outerR} Q ${right} ${totalH} ${right-outerR} ${totalH} H ${bottomLeft+outerR} Q ${bottomLeft} ${totalH} ${bottomLeft} ${totalH-outerR} V ${splitY+innerR} Q ${bottomLeft} ${splitY} ${bottomLeft-innerR} ${splitY} H ${topLeft+outerR} Q ${topLeft} ${splitY} ${topLeft} ${splitY-outerR} V ${outerR} Q ${topLeft} 0 ${topLeft+outerR} 0 Z`;
  }

  // Variante "reverse/big Enter": parte bassa più larga.
  // Le due metà restano allineate sul bordo destro.
  return `M ${topLeft+outerR} 0 H ${right-outerR} Q ${right} 0 ${right} ${outerR} V ${totalH-outerR} Q ${right} ${totalH} ${right-outerR} ${totalH} H ${bottomLeft+outerR} Q ${bottomLeft} ${totalH} ${bottomLeft} ${totalH-outerR} V ${splitY+outerR} Q ${bottomLeft} ${splitY} ${bottomLeft+outerR} ${splitY} H ${topLeft-innerR} Q ${topLeft} ${splitY} ${topLeft} ${splitY-innerR} V ${outerR} Q ${topLeft} 0 ${topLeft+outerR} 0 Z`;
}
function editorKeyWidthU(key){return key?.iso_enter?isoEnterOverallWidthU(key):Number(key?.w||1)}
function editorKeyHeightU(key){return key?.iso_enter?ISO_ENTER_H:Number(key?.h||1)}
function keyboardEditorBounds(layoutData=keyboardEditorState){
  const keys=layoutData?.keys||[];
  let maxX=1,maxY=1;
  for(const key of keys){
    maxX=Math.max(maxX,Number(key.x||0)+editorKeyWidthU(key));
    maxY=Math.max(maxY,Number(key.y||0)+editorKeyHeightU(key));
  }
  return {maxX,maxY};
}
function keyboardEditorCanvasLimits(){
  const geometry=keyboardEditorState?.geometry||{},unit=Number(geometry.unit_px)||57,startX=Number(geometry.start_x_px)||12,startY=Number(geometry.start_y_px)||14;
  const vb=keyboardEditorCanvasViewBox||[0,0,1400,520];
  return {
    maxX:Math.max(1,(Number(vb[0]||0)+Number(vb[2]||1400)-startX-20)/unit),
    maxY:Math.max(1,(Number(vb[1]||0)+Number(vb[3]||520)-startY-20)/unit)
  };
}
function smartSnapKeyboardPosition(index,x,y,keyWidth,keyHeight){
  const key=keyboardEditorState?.keys?.[index];
  const ignore=new Set(key?[editorKeyStableId(key)]:[]);
  return smartSnapKeyboardPositionGroup(ignore,x,y,keyWidth,keyHeight);
}
function smartSnapKeyboardPositionGroup(ignoreIds,x,y,keyWidth,keyHeight){
  const snap=keyboardEditorSnap(),threshold=Math.max(0.06,Math.min(0.14,snap*.55));
  let bestX=x,bestY=y,bestDx=threshold+1,bestDy=threshold+1;
  (keyboardEditorState?.keys||[]).forEach((other)=>{
    if(ignoreIds?.has(editorKeyStableId(other)))return;
    const ox=Number(other.x||0),oy=Number(other.y||0),ow=editorKeyWidthU(other),oh=editorKeyHeightU(other);
    for(const candidate of [ox,ox+ow,ox-keyWidth,ox+ow-keyWidth]){
      const d=Math.abs(candidate-x);if(d<bestDx){bestDx=d;bestX=candidate}
    }
    for(const candidate of [oy,oy+oh,oy-keyHeight,oy+oh-keyHeight]){
      const d=Math.abs(candidate-y);if(d<bestDy){bestDy=d;bestY=candidate}
    }
  });
  return {x:bestDx<=threshold?bestX:x,y:bestDy<=threshold?bestY:y};
}
function clampKeyboardEditorKey(key){
  const snap=keyboardEditorSnap(),limits=keyboardEditorCanvasLimits();
  if(key.iso_enter){
    let top=roundEditorValue(isoEnterTopWidthU(key),snap);
    let bottom=roundEditorValue(isoEnterBottomWidthU(key),snap);
    top=Math.max(snap,Math.min(EDITOR_MAX_KEY_W_U,top,limits.maxX));
    bottom=Math.max(snap,Math.min(EDITOR_MAX_KEY_W_U,bottom,limits.maxX));
    key.top_w=top;
    key.bottom_w=bottom;
    key.h=ISO_ENTER_H;
    delete key.w;
    delete key.stem_w;
    delete key.stem_offset;
  }else{
    key.w=Math.max(snap,Math.min(EDITOR_MAX_KEY_W_U,Number(key.w||1),limits.maxX));
    key.h=Math.max(snap,Math.min(EDITOR_MAX_KEY_H_U,Number(key.h||1),limits.maxY));
  }
  const w=editorKeyWidthU(key),h=editorKeyHeightU(key);
  key.x=Math.max(0,Math.min(Number(key.x||0),Math.max(0,limits.maxX-w)));
  key.y=Math.max(0,Math.min(Number(key.y||0),Math.max(0,limits.maxY-h)));
}
function editorSvgPoint(evt){
  const svg=document.getElementById('keyboardEditorSvg');
  const p=svg.createSVGPoint();p.x=evt.clientX;p.y=evt.clientY;
  const m=svg.getScreenCTM();
  return m?p.matrixTransform(m.inverse()):{x:evt.clientX,y:evt.clientY};
}
function renderEditorIsoShape(g,key,w,h,unit,gap){
  const p=document.createElementNS(NS,'path');
  p.setAttribute('d',isoEnterPathD(key,unit,gap));
  g.appendChild(p);
}

function keyboardEditorSelectionBounds(keys=editorSelectedKeys()){
  if(!keys.length)return null;
  let minX=Infinity,minY=Infinity,maxX=-Infinity,maxY=-Infinity;
  for(const key of keys){
    const x=Number(key.x||0),y=Number(key.y||0);
    minX=Math.min(minX,x);minY=Math.min(minY,y);
    maxX=Math.max(maxX,x+editorKeyWidthU(key));maxY=Math.max(maxY,y+editorKeyHeightU(key));
  }
  return {minX,minY,maxX,maxY};
}
function clampKeyboardEditorGroupDelta(startKeys,dx,dy){
  const b=keyboardEditorSelectionBounds(startKeys);
  if(!b)return {dx,dy};
  const limits=keyboardEditorCanvasLimits();
  dx=Math.max(-b.minX,Math.min(dx,limits.maxX-b.maxX));
  dy=Math.max(-b.minY,Math.min(dy,limits.maxY-b.maxY));
  return {dx,dy};
}
function editorKeySelectionRects(key,unit,gap,startX,startY){
  const baseX=startX+Number(key.x||0)*unit,baseY=startY+Number(key.y||0)*unit;
  if(!key.iso_enter){
    return [{x:baseX,y:baseY,w:Math.max(1,unit*editorKeyWidthU(key)-gap),h:Math.max(1,unit*editorKeyHeightU(key)-gap)}];
  }
  const topW=isoEnterTopWidthU(key),bottomW=isoEnterBottomWidthU(key);
  return [
    {x:baseX+unit*isoEnterTopOffsetU(key),y:baseY,w:Math.max(1,unit*topW-gap),h:Math.max(1,unit-gap)},
    {x:baseX+unit*isoEnterBottomOffsetU(key),y:baseY+unit,w:Math.max(1,unit*bottomW-gap),h:Math.max(1,unit-gap)}
  ];
}
function editorRectsIntersect(a,b){
  return a.x<b.x+b.w&&a.x+a.w>b.x&&a.y<b.y+b.h&&a.y+a.h>b.y;
}
function editorRectContains(outer,inner){
  return inner.x>=outer.x&&inner.y>=outer.y&&inner.x+inner.w<=outer.x+outer.w&&inner.y+inner.h<=outer.y+outer.h;
}
function marqueeRectFromPoints(a,b){
  return {x:Math.min(a.x,b.x),y:Math.min(a.y,b.y),w:Math.abs(b.x-a.x),h:Math.abs(b.y-a.y)};
}
function marqueeHitIds(start,current){
  const geometry=keyboardEditorState?.geometry||{},unit=Number(geometry.unit_px)||57,gap=Number(geometry.key_gap_px)||5,startX=Number(geometry.start_x_px)||12,startY=Number(geometry.start_y_px)||14;
  const box=marqueeRectFromPoints(start,current),crossing=current.x<start.x;
  const hits=[];
  for(const key of (keyboardEditorState?.keys||[])){
    const parts=editorKeySelectionRects(key,unit,gap,startX,startY);
    const hit=crossing?parts.some(r=>editorRectsIntersect(box,r)):parts.every(r=>editorRectContains(box,r));
    if(hit)hits.push(editorKeyStableId(key));
  }
  return hits;
}
function startKeyboardEditorMarquee(evt){
  if(keyboardEditorBusy||!keyboardEditorState||evt.button!==0)return;
  if(evt.target?.closest?.('.editorKey'))return;
  blurActiveKeyboardEditorField();
  evt.preventDefault();
  const start=editorSvgPoint(evt);
  keyboardEditorPointer={
    mode:'marquee',start,current:start,
    additive:!!(evt.ctrlKey||evt.metaKey),
    baseSelection:new Set(keyboardEditorSelectedIds),
    moved:false
  };
  if(!keyboardEditorPointer.additive)setKeyboardEditorSelection([]);
  renderKeyboardEditor();
}
function editorLabelLines(label,visualW){
  const value=String(label??'').trim();
  if(!value)return [''];
  const maxChars=Math.max(3,Math.floor((Math.max(20,visualW)-14)/6.2));
  if(value.length<=maxChars)return [value];

  const words=value.split(/\s+/).filter(Boolean);
  let first='',rest=[];
  for(const word of words){
    const next=first?`${first} ${word}`:word;
    if(!first||next.length<=maxChars)first=next;
    else rest.push(word);
  }
  if(rest.length){
    let second=rest.join(' ');
    if(second.length>maxChars)second=second.slice(0,Math.max(1,maxChars-1))+'…';
    return [first,second];
  }

  const firstPart=value.slice(0,maxChars);
  let second=value.slice(maxChars);
  if(second.length>maxChars)second=second.slice(0,Math.max(1,maxChars-1))+'…';
  return [firstPart,second];
}
function appendEditorWrappedLabel(group,label,visualW){
  const lines=editorLabelLines(label,visualW);
  const textEl=document.createElementNS(NS,'text');
  textEl.setAttribute('x','8');textEl.setAttribute('y','18');
  lines.forEach((line,index)=>{
    const span=document.createElementNS(NS,'tspan');
    span.setAttribute('x','8');
    span.setAttribute('dy',index===0?'0':'1.15em');
    span.textContent=line;
    textEl.appendChild(span);
  });
  group.appendChild(textEl);
  return lines.length;
}
function isoEnterLabelHost(parent,key,unit,gap){
  const region=isoEnterLabelRegion(key,unit,gap);
  const host=document.createElementNS(NS,'g');
  host.setAttribute('class','isoLabelHost');
  host.setAttribute('transform',`translate(${region.x},${region.y})`);
  parent.appendChild(host);
  return {host,region};
}

// Editor overview is derived only from the in-memory draft: no JSON writes, no AHK lookup.
function editorOverviewNode(tag,cls,value){
  const node=document.createElement(tag);
  if(cls)node.className=cls;
  if(value!==undefined)node.textContent=String(value);
  return node;
}
function renderEditorOverview(id,visible,metrics,distribution,foot='',distributionTotal=0){
  const root=document.getElementById(id);
  if(!root)return;
  root.hidden=!visible;
  if(!visible)return;
  root.setAttribute('aria-label',t('ui.overview.title'));
  root.replaceChildren();
  const head=editorOverviewNode('div','editorOverviewHead');
  head.append(editorOverviewNode('div','editorOverviewTitle',t('ui.overview.title')));
  head.append(editorOverviewNode('span','editorOverviewTag',t('ui.overview.live')));
  root.append(head);
  const kpis=editorOverviewNode('div','editorOverviewKpis');
  for(const [value,label] of metrics){
    const cell=editorOverviewNode('div','editorOverviewKpi');
    cell.append(editorOverviewNode('span','editorOverviewValue',value));
    cell.append(editorOverviewNode('span','editorOverviewName',label));
    kpis.append(cell);
  }
  root.append(kpis);
  if(distribution?.length){
    root.append(editorOverviewNode('div','editorOverviewSubhead',t('ui.overview.width_distribution')));
    const rows=editorOverviewNode('div','editorOverviewRows');
    const total=Math.max(1,Number(distributionTotal)||distribution.reduce((sum,row)=>sum+row.count,0));
    for(const item of distribution){
      const row=editorOverviewNode('div','editorOverviewRow');
      row.append(editorOverviewNode('span','editorOverviewUnit',item.label));
      const track=editorOverviewNode('div','editorOverviewTrack');
      const fill=editorOverviewNode('div','editorOverviewFill');
      const percentage=100*item.count/total;
      fill.style.width=percentage+'%';track.title=percentage.toFixed(1)+'%';track.setAttribute('aria-label',item.label+': '+percentage.toFixed(1)+'%');
      track.append(fill);row.append(track);
      row.append(editorOverviewNode('span','editorOverviewCount',item.count));
      rows.append(row);
    }
    root.append(rows);
  }
  if(foot)root.append(editorOverviewNode('div','editorOverviewFoot',foot));
}
function renderKeyboardEditorOverview(visible){
  if(!visible||!keyboardEditorState){renderEditorOverview('keyboardEditorOverview',false,[]);return}
  const keys=keyboardEditorState.keys||[];
  const widths=new Map();let iso=0;
  for(const key of keys){
    if(key.iso_enter){iso++;continue} // Enter ISO is irregular; don't mislabel it as rectangular.
    const width=Number(key.w??1);
    if(!Number.isFinite(width)||width<=0)continue;
    const rounded=Math.round(width*1000)/1000;
    widths.set(rounded,(widths.get(rounded)||0)+1);
  }
  const counts=[...widths].sort((a,b)=>a[0]-b[0]).map(([width,count])=>({label:String(width)+'u',count}));
  if(iso)counts.push({label:t('ui.overview.iso_enter'),count:iso});
  renderEditorOverview('keyboardEditorOverview',true,[
    [keys.length,t('ui.overview.keys')],
    [keys.filter(key=>key.configurable===false).length,t('ui.overview.firmware')]
  ],counts,'',keys.length);
}
function renderMouseEditorOverview(visible){
  if(!visible||!mouseCfgState){renderEditorOverview('mouseEditorOverview',false,[]);return}
  const controls=mouseCfgState.controls||[];
  const firmware=controls.filter(c=>c.configurable===false).length;
  const mapped=controls.filter(c=>c.configurable!==false&&String(c.input||'').trim()).length;
  const nums=controls.map(c=>({x:Number(c.x),y:Number(c.y),w:Number(c.w),h:Number(c.h)}))
    .filter(c=>Object.values(c).every(Number.isFinite)&&c.w>0&&c.h>0);
  let extent='—';
  if(nums.length){
    const minX=Math.min(...nums.map(c=>c.x)),minY=Math.min(...nums.map(c=>c.y));
    const maxX=Math.max(...nums.map(c=>c.x+c.w)),maxY=Math.max(...nums.map(c=>c.y+c.h));
    extent=(Math.round((maxX-minX)*10)/10)+' × '+(Math.round((maxY-minY)*10)/10)+' px';
  }
  renderEditorOverview('mouseEditorOverview',true,[
    [controls.length,t('ui.overview.controls')],
    [mapped,t('ui.overview.with_ahk')],
    [firmware,t('ui.overview.firmware')]
  ],null,t('ui.overview.footprint',{size:extent}));
}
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

// Draft-only identities: original JSON IDs are immutable. Newly inserted keys
// follow their labels until the first successful save/reload.
function draftKeySlug(value,fallback='key'){
  const slug=String(value||'').normalize('NFD').replace(/[\u0300-\u036f]/g,'')
    .toLowerCase().trim().replace(/[^a-z0-9]+/g,'-').replace(/^-+|-+$/g,'').slice(0,65);
  return slug||fallback;
}
function draftUniqueIdentity(root,occupied){
  let value=root,index=2;
  while(occupied.has(value.toLowerCase()))value=`${root}-${index++}`;
  return value;
}
// The flags live only in editor memory/history; strip them before serializing.
// New keys keep automatic identities until the user edits either identity manually.
const EDITOR_ID_PATTERN=/^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$/;
function editorIdentityError(rows,item,field,requested){
  const value=String(requested||'').trim();
  if(!EDITOR_ID_PATTERN.test(value))return field==='physical_id'
    ?t('ui.draft.physical_invalid')
    :t('ui.draft.internal_invalid');
  if(rows.some(other=>other!==item&&String(other[field]||'').toLowerCase()===value.toLowerCase()))
    return t(field==='physical_id'?'ui.draft.physical_duplicate':'ui.draft.internal_duplicate',{value});
  return '';
}
function reselectKeyboardDraftId(oldId,newId){
  if(keyboardEditorSelectedIds.has(oldId)){
    keyboardEditorSelectedIds.delete(oldId);keyboardEditorSelectedIds.add(newId);
  }
}
function keyboardDraftSetIdentity(key,field,requested){
  if(!key?._editor_draft)return t('ui.draft.saved_locked');
  const value=String(requested||'').trim();
  const error=editorIdentityError(keyboardEditorState.keys,key,field,value);
  if(error)return error;
  const oldId=String(key.id),oldPhysical=String(key.physical_id||'');
  if(field==='id'){
    key.id=value;key._editor_manual_id=true;
    reselectKeyboardDraftId(oldId,value);
    // When the physical identity is still automatic, follow the edited internal ID.
    if(!key._editor_manual_physical){
      const occupied=new Set(keyboardEditorState.keys.filter(k=>k!==key).map(k=>String(k.physical_id||'').toLowerCase()));
      const root='Custom.'+value;let next=root,i=2;
      while(occupied.has(next.toLowerCase()))next=root+'.'+i++;
      key.physical_id=next;
    }
  }else{
    key.physical_id=value;key._editor_manual_physical=true;
  }
  if(oldPhysical!==String(key.physical_id||''))keyboardDraftMoveOverride(oldPhysical,key.physical_id);
  return '';
}
function keyboardDraftMoveOverride(oldPhysical,newPhysical){
  const overrides=keyboardEditorState?.input_overrides;
  if(overrides&&Object.prototype.hasOwnProperty.call(overrides,oldPhysical)){
    overrides[newPhysical]=overrides[oldPhysical];delete overrides[oldPhysical];
  }
}
function keyboardDraftRekey(key){
  if(!key?._editor_draft)return;
  const oldId=String(key.id),oldPhysical=String(key.physical_id||'');
  if(!key._editor_manual_id){
    const usedIds=new Set(keyboardEditorState.keys.filter(k=>k!==key).map(k=>String(k.id).toLowerCase()));
    key.id=draftUniqueIdentity(draftKeySlug(key.label||key.input,'key'),usedIds);
    reselectKeyboardDraftId(oldId,key.id);
  }
  if(!key._editor_manual_physical){
    const usedPhysical=new Set(keyboardEditorState.keys.filter(k=>k!==key).map(k=>String(k.physical_id||'').toLowerCase()));
    const root='Custom.'+key.id;let next=root,i=2;
    while(usedPhysical.has(next.toLowerCase()))next=root+'.'+i++;
    key.physical_id=next;
  }
  if(oldPhysical!==String(key.physical_id||''))keyboardDraftMoveOverride(oldPhysical,key.physical_id);
}
function keyboardFinalizeDraftIds(data){
  // IDs are already unique when edited; do not replace manual values on Save/Save As.
  for(const key of data.keys||[]){
    delete key._editor_draft;delete key._editor_manual_id;delete key._editor_manual_physical;
  }
}
// Step 9A: independent mouse layout editor. Does not remap AHK hotkeys.
let mouseCfgState=null,mouseCfgOriginal=null,mouseCfgSelected=new Set(),mouseCfgUndo=[],mouseCfgRedo=[];
let mouseCfgDrag=null,mouseCfgBusy=false,mouseCfgClipboard=[],mouseCfgSnapValue=5,mouseCfgSnapTouched=false;
let mouseCfgInspectorLastId=null;
let mouseCfgCreateMode=false,mouseCfgCreateTemplateId='';
const mouseCfgClone=data=>JSON.parse(JSON.stringify(data));
const mouseCfgEl=id=>document.getElementById(id);
function mouseCfgRound(value,step=mouseCfgSnapValue){return step>0?Math.round(value/step)*step:Math.round(value)}
function mouseCfgStatus(message='',kind=''){const el=mouseCfgEl('mouseCfgStatus');el.textContent=message;el.className='configuratorStatus'+(kind?' '+kind:'')}
function mouseCfgDirty(){return !!mouseCfgState&&(mouseCfgCreateMode||JSON.stringify(mouseCfgState)!==JSON.stringify(mouseCfgOriginal)||mouseCfgSnapTouched)}
function mouseCfgSnapshot(before){mouseCfgUndo.push(before);if(mouseCfgUndo.length>90)mouseCfgUndo.shift();mouseCfgRedo=[]}
function mouseCfgMutate(fn){if(!mouseCfgState||mouseCfgBusy)return;const before=mouseCfgClone(mouseCfgState);fn();if(JSON.stringify(before)!==JSON.stringify(mouseCfgState))mouseCfgSnapshot(before);mouseCfgDraw()}
function mouseCfgDraftRekey(control){
  if(!control?._editor_draft||control._editor_manual_id)return;
  const oldId=String(control.id);
  const occupied=new Set(mouseCfgState.controls.filter(c=>c!==control).map(c=>String(c.id).toLowerCase()));
  const id=draftUniqueIdentity(draftKeySlug(control.label||control.input,'mouse-key'),occupied);
  if(oldId===id)return;
  control.id=id;
  if(mouseCfgSelected.has(oldId)){mouseCfgSelected.delete(oldId);mouseCfgSelected.add(id)}
}
function mouseCfgFinalizeDraftIds(data){
  for(const control of data.controls||[]){delete control._editor_draft;delete control._editor_manual_id}
}
function mouseCfgDraftSetId(control,requested){
  if(!control?._editor_draft)return t('ui.draft.saved_locked');
  const value=String(requested||'').trim();
  const error=editorIdentityError(mouseCfgState.controls,control,'id',value);
  if(error)return error;
  const oldId=String(control.id);control.id=value;control._editor_manual_id=true;
  if(mouseCfgSelected.has(oldId)){mouseCfgSelected.delete(oldId);mouseCfgSelected.add(value)}
  return '';
}
function mouseCfgUniqueId(prefix){const existing=new Set(mouseCfgState.controls.map(c=>String(c.id).toLowerCase()));let id=prefix||'new-control',i=2;while(existing.has(id.toLowerCase()))id=`${prefix}-${i++}`;return id}
function mouseCfgSelectedControls(){return (mouseCfgState?.controls||[]).filter(c=>mouseCfgSelected.has(String(c.id)))}
function mouseCfgSingle(){const rows=mouseCfgSelectedControls();return rows.length===1?rows[0]:null}
function mouseCfgBounds(){const geo=mouseCfgState.geometry;return {w:Math.max(50,Number(geo.canvas_width)||1000),h:Math.max(50,Number(geo.canvas_height)||300)}}
function mouseCfgUpdateToolbar(){mouseCfgEl('mouseCfgSaveAsButton').disabled=mouseCfgBusy;mouseCfgEl('mouseCfgNewFromTemplate').disabled=mouseCfgBusy;mouseCfgEl('mouseCfgDirty').classList.toggle('on',mouseCfgDirty());mouseCfgEl('mouseCfgUndo').disabled=mouseCfgBusy||!mouseCfgUndo.length;mouseCfgEl('mouseCfgRedo').disabled=mouseCfgBusy||!mouseCfgRedo.length;mouseCfgEl('mouseCfgDuplicate').disabled=mouseCfgBusy||!mouseCfgSelected.size;mouseCfgEl('mouseCfgDelete').disabled=mouseCfgBusy||!mouseCfgSelected.size;mouseCfgEl('mouseCfgSave').disabled=mouseCfgBusy||!mouseCfgDirty();mouseCfgEl('mouseCfgDeleteLayout').disabled=mouseCfgBusy||mouseCfgCreateMode;mouseCfgEl('mouseCfgDeleteLayout').title=mouseCfgCreateMode?'Il nuovo mouse non è ancora salvato.':'Elimina il layout corrente'}
function mouseCfgInspector(){
  const item=mouseCfgSingle();mouseCfgEl('mouseCfgInspector').hidden=!item;
  const count=mouseCfgSelected.size;
  renderMouseEditorOverview(count===0);
  mouseCfgEl('mouseCfgNoSelection').style.display=item?'none':'';
  if(!item){mouseCfgInspectorLastId=null;mouseCfgEl('mouseCfgNoSelection').textContent=count>1?t('ui.mouse.selected_n',{count}):t('ui.mouse.none');return}
  const changedControl=mouseCfgInspectorLastId!==String(item.id);
  mouseCfgInspectorLastId=String(item.id);
  const data={mouseCfgId:item.id,mouseCfgLabel:item.label||'',mouseCfgInput:item.input||'',mouseCfgSecondary:item.secondary_label||'',mouseCfgDisplay:item.display_name||'',mouseCfgFirmwareNote:item.firmware_note||'',mouseCfgX:item.x,mouseCfgY:item.y,mouseCfgW:item.w,mouseCfgH:item.h};
  for(const [id,value] of Object.entries(data)){const el=mouseCfgEl(id);if(changedControl||document.activeElement!==el)el.value=value}
  const idField=mouseCfgEl('mouseCfgId');
  idField.disabled=mouseCfgBusy||!item._editor_draft;
  idField.title=item._editor_draft?'':t('ui.draft.saved_locked');
  const nonConfigurable=item.configurable===false;
  mouseCfgEl('mouseCfgNonConfigurable').checked=nonConfigurable;
  const inputField=mouseCfgEl('mouseCfgInput');
  inputField.disabled=mouseCfgBusy||nonConfigurable;
  inputField.placeholder=nonConfigurable?t('ui.not_configurable_via_ahk'):'';
  inputField.title=nonConfigurable?t('ui.not_configurable_via_ahk'):'';
  if(nonConfigurable)inputField.value=''; // The saved input (if any) is not erased by a visual toggle.
  mouseCfgEl('mouseCfgFirmwareNoteField').hidden=!nonConfigurable;
  const previous=(MOUSE_LAYOUT.controls||[]).find(c=>c.id===item.id);
  const warns=[];
  if(!nonConfigurable&&previous&&previous.input!==item.input)warns.push(`Input originale: ${previous.input}. Le associazioni mostrate nella Map potrebbero cambiare.`);
  const duplicates=item.input?mouseCfgState.controls.filter(c=>c.id!==item.id&&String(c.input).toLowerCase()===String(item.input).toLowerCase()):[];
  if(!nonConfigurable&&duplicates.length)warns.push(`Input duplicato con ${duplicates.map(c=>c.label||c.id).join(', ')}.`);
  mouseCfgEl('mouseCfgInputWarning').textContent=warns.join(' ');
}
function mouseCfgDraw(){
  if(!mouseCfgState)return;
  const geo=mouseCfgBounds(),svg=mouseCfgEl('mouseCfgSvg');svg.replaceChildren();
  const W=geo.w+40,H=geo.h+40;svg.setAttribute('viewBox',`0 0 ${W} ${H}`);svg.style.width=`${W}px`;svg.style.height=`${H}px`;svg.classList.toggle('marqueeSelecting',mouseCfgDrag?.mode==='marquee');
  const NS='http://www.w3.org/2000/svg',mk=(tag,attrs={})=>{const e=document.createElementNS(NS,tag);for(const [k,v] of Object.entries(attrs))e.setAttribute(k,String(v));return e};
  const bg=mk('rect',{x:20,y:20,width:geo.w,height:geo.h,fill:'#111b26',stroke:'#58718a','stroke-width':1.4,rx:5});svg.append(bg);
  for(let x=0;x<=geo.w;x+=20)svg.append(mk('line',{x1:20+x,y1:20,x2:20+x,y2:20+geo.h,class:x%100===0?'mouseCfgGrid major':'mouseCfgGrid'}));
  for(let y=0;y<=geo.h;y+=20)svg.append(mk('line',{x1:20,y1:20+y,x2:20+geo.w,y2:20+y,class:y%100===0?'mouseCfgGrid major':'mouseCfgGrid'}));
  // Editor: identical stroke policy to Keyboard Configurator, independent
  // of whether a control has an active hotkey. Semantic mapping strokes
  // belong to Main Map only, not to geometry editing.
  for(const item of mouseCfgState.controls){
    const selected=mouseCfgSelected.has(String(item.id));
    const firmwareOnly=item.configurable===false;
    const g=mk('g',{class:'mouseCfgControl'+(selected?' selected':'')+(firmwareOnly?' firmwareOnly':''),transform:`translate(${20+Number(item.x)},${20+Number(item.y)})`});g.dataset.id=item.id;
    // A 1px SVG stroke centered on integer x/y produces half-pixel
    // antialiasing: the same color looks different from key to key.
    // Inset by .5px to align the default outline with Main Map CSS borders.
    const rect=mk('rect',{x:0.5,y:0.5,width:Math.max(0,Number(item.w)-1),height:Math.max(0,Number(item.h)-1),rx:9});g.append(rect);
    // Match .mouseKey (Main Map): a lone label is vertically centered; two
    // labels are centered as one optical block, independent of control height.
    const cy=Number(item.h)/2,hasSecondary=Boolean(item.secondary_label);
    const t=mk('text',{x:Number(item.w)/2,y:hasSecondary?cy-8:cy,
      'text-anchor':'middle','dominant-baseline':'middle'});
    t.textContent=String(item.label||item.input||item.id).slice(0,20);g.append(t);
    if(hasSecondary){const sec=mk('text',{x:Number(item.w)/2,y:cy+9,
      'text-anchor':'middle','dominant-baseline':'middle',class:'secondary'});
      sec.textContent=String(item.secondary_label).slice(0,20);g.append(sec)}
    if(selected&&mouseCfgSelected.size===1){const handle=mk('circle',{cx:Math.max(8,Number(item.w)-4),cy:Math.max(8,Number(item.h)-4),r:6,class:'resize'});handle.dataset.resize='1';g.append(handle)}
    g.addEventListener('pointerdown',e=>mouseCfgStart(e,item.id));svg.append(g);
  }
  if(mouseCfgDrag?.mode==='marquee'){
    const a=mouseCfgDrag.start,b=mouseCfgDrag.current||a;
    svg.append(mk('rect',{class:'mouseCfgMarquee'+(b.x<a.x?' crossing':''),
      x:20+Math.min(a.x,b.x),y:20+Math.min(a.y,b.y),width:Math.abs(b.x-a.x),height:Math.abs(b.y-a.y)}));
  }
  mouseCfgEl('mouseCfgName').value=document.activeElement===mouseCfgEl('mouseCfgName')?mouseCfgEl('mouseCfgName').value:(mouseCfgState.name||'');
  if(document.activeElement!==mouseCfgEl('mouseCfgWidth'))mouseCfgEl('mouseCfgWidth').value=geo.w;
  if(document.activeElement!==mouseCfgEl('mouseCfgHeight'))mouseCfgEl('mouseCfgHeight').value=geo.h;
  mouseCfgInspector();mouseCfgUpdateToolbar();
}
function mouseCfgPoint(e){const svg=mouseCfgEl('mouseCfgSvg'),box=svg.getBoundingClientRect(),v=svg.viewBox.baseVal;return {x:(e.clientX-box.left)*v.width/box.width-20,y:(e.clientY-box.top)*v.height/box.height-20}}
function mouseCfgCommitFocusedField(){
  // pointerdown.preventDefault() keeps sidebar inputs focused and can suppress
  // their native change event. Commit against the OLD selection before changing it.
  const active=document.activeElement;
  if(active&&active.matches?.('#mouseCfgInspector input, #mouseCfgName, #mouseCfgWidth, #mouseCfgHeight'))active.blur();
}
function mouseCfgRigidDelta(items,geo,dx,dy){
  // Clamp the selection as a single bounding box. Per-control clamping would
  // squash their relative spacing when one reaches a canvas edge first.
  if(!items.length)return {dx:0,dy:0};
  const left=Math.min(...items.map(c=>Number(c.x)));
  const top=Math.min(...items.map(c=>Number(c.y)));
  const right=Math.max(...items.map(c=>Number(c.x)+Number(c.w)));
  const bottom=Math.max(...items.map(c=>Number(c.y)+Number(c.h)));
  return {dx:Math.max(-left,Math.min(geo.w-right,dx)),
          dy:Math.max(-top,Math.min(geo.h-bottom,dy))};
}
function mouseCfgStart(e,id){
  if(mouseCfgBusy||e.button!==0)return;
  mouseCfgCommitFocusedField();
  e.preventDefault();e.stopPropagation();
  const multi=e.ctrlKey||e.metaKey,wasSelected=mouseCfgSelected.has(id);
  const resize=!!e.target?.dataset?.resize;
  if(resize)mouseCfgSelected=new Set([id]);
  else if(multi){if(!wasSelected)mouseCfgSelected.add(id)}
  else if(!wasSelected)mouseCfgSelected=new Set([id]);
  mouseCfgDrag={mode:resize?'resize':'move',start:mouseCfgPoint(e),before:mouseCfgClone(mouseCfgState),
    ids:new Set(mouseCfgSelected),changed:false,cloneOnDrag:multi&&!resize,cloned:false,
    ctrlToggleCandidate:multi&&wasSelected,pressedId:id};
  mouseCfgEl('mouseCfgSvg').setPointerCapture(e.pointerId);mouseCfgDraw();
}
function mouseCfgMove(e){
  if(!mouseCfgDrag||!mouseCfgState||mouseCfgBusy)return;
  const d=mouseCfgDrag,p=mouseCfgPoint(e);
  if(d.mode==='marquee'){
    d.current=p;d.moved=Math.hypot(p.x-d.start.x,p.y-d.start.y)>=3;
    const selected=new Set(d.additive?d.baseSelection:[]);
    if(d.moved){
      const x1=Math.min(d.start.x,p.x),x2=Math.max(d.start.x,p.x);
      const y1=Math.min(d.start.y,p.y),y2=Math.max(d.start.y,p.y);
      const crossing=p.x<d.start.x;
      for(const control of mouseCfgState.controls){
        const cx=Number(control.x),cy=Number(control.y),cr=cx+Number(control.w),cb=cy+Number(control.h);
        const hit=crossing?(cx<=x2&&cr>=x1&&cy<=y2&&cb>=y1)
          :(cx>=x1&&cr<=x2&&cy>=y1&&cb<=y2);
        if(hit)selected.add(String(control.id));
      }
    }
    mouseCfgSelected=selected;mouseCfgDraw();return;
  }
  const rawDx=p.x-d.start.x,rawDy=p.y-d.start.y;
  if(d.cloneOnDrag&&!d.cloned){
    if(Math.hypot(rawDx,rawDy)<3)return;
    const copies=[],ids=new Set();
    for(const original of d.before.controls.filter(item=>d.ids.has(item.id))){
      const copy=mouseCfgClone(original);
      copy.id=mouseCfgUniqueId(String(original.id)+'-copy');copy._editor_draft=true;delete copy._editor_manual_id;
      mouseCfgState.controls.push(copy);copies.push(copy);ids.add(copy.id);
    }
    mouseCfgSelected=ids;d.ids=ids;
    d.before.controls.push(...copies.map(mouseCfgClone));
    d.cloned=true;
  }
  const dx=mouseCfgRound(rawDx),dy=mouseCfgRound(rawDy);
  const geo=mouseCfgBounds();
  const originalGroup=d.before.controls.filter(item=>d.ids.has(item.id));
  const rigid=d.mode==='move'?mouseCfgRigidDelta(originalGroup,geo,dx,dy):{dx,dy};
  for(const item of mouseCfgState.controls){
    if(!d.ids.has(item.id))continue;const old=d.before.controls.find(x=>x.id===item.id);if(!old)continue;
    if(d.mode==='resize'){item.w=Math.max(10,Math.min(geo.w-Number(old.x),Number(old.w)+dx));item.h=Math.max(10,Math.min(geo.h-Number(old.y),Number(old.h)+dy))}
    else{item.x=Number(old.x)+rigid.dx;item.y=Number(old.y)+rigid.dy}
  }
  d.changed=JSON.stringify(d.before)!==JSON.stringify(mouseCfgState);mouseCfgDraw();
}
function mouseCfgEnd(){
 if(!mouseCfgDrag)return;
 const d=mouseCfgDrag;mouseCfgDrag=null;
 if(d.mode==='marquee'){
   if(!d.moved&&!d.additive)mouseCfgSelected.clear();
 }else if(d.cloned){
   // Undo must remove the clones, not just undo their movement.
   const before=mouseCfgClone(d.before);
   before.controls=before.controls.filter(c=>!d.ids.has(c.id));
   mouseCfgSnapshot(before);
 }else if(d.changed)mouseCfgSnapshot(d.before);
 else if(d.ctrlToggleCandidate)mouseCfgSelected.delete(d.pressedId);
 mouseCfgDraw();
}
function mouseCfgUndoAction(){if(!mouseCfgUndo.length||mouseCfgBusy)return;const indices=mouseCfgState.controls.map((c,i)=>mouseCfgSelected.has(c.id)?i:-1).filter(i=>i>=0);mouseCfgRedo.push(mouseCfgClone(mouseCfgState));mouseCfgState=mouseCfgUndo.pop();mouseCfgSelected=new Set(indices.map(i=>mouseCfgState.controls[i]?.id).filter(Boolean));mouseCfgDraw()}
function mouseCfgRedoAction(){if(!mouseCfgRedo.length||mouseCfgBusy)return;const indices=mouseCfgState.controls.map((c,i)=>mouseCfgSelected.has(c.id)?i:-1).filter(i=>i>=0);mouseCfgUndo.push(mouseCfgClone(mouseCfgState));mouseCfgState=mouseCfgRedo.pop();mouseCfgSelected=new Set(indices.map(i=>mouseCfgState.controls[i]?.id).filter(Boolean));mouseCfgDraw()}
function mouseCfgAdd(){mouseCfgMutate(()=>{const id=mouseCfgUniqueId('nuovo'),geo=mouseCfgBounds(),item={id,input:'F18',label:'Nuovo',x:mouseCfgRound(Math.max(0,geo.w-125)),y:mouseCfgRound(Math.max(0,geo.h-69)),w:120,h:64,_editor_draft:true};mouseCfgState.controls.push(item);mouseCfgSelected=new Set([id])});mouseCfgStatus('Controllo aggiunto · assegna un input AHK univoco prima di salvare.');}
function mouseCfgDuplicate(){const rows=mouseCfgSelectedControls();if(!rows.length)return;mouseCfgMutate(()=>{const ids=[];for(const item of rows){const copy=mouseCfgClone(item);copy.id=mouseCfgUniqueId(draftKeySlug(copy.label||copy.input,'mouse-key'));copy._editor_draft=true;delete copy._editor_manual_id;copy.x=Math.min(mouseCfgBounds().w-copy.w,Math.max(0,copy.x+mouseCfgSnapValue*2));copy.y=Math.min(mouseCfgBounds().h-copy.h,Math.max(0,copy.y+mouseCfgSnapValue*2));mouseCfgState.controls.push(copy);ids.push(copy.id)}mouseCfgSelected=new Set(ids)});mouseCfgStatus('Copia creata · verifica gli input duplicati prima di salvare.');}
function mouseCfgDelete(){if(!mouseCfgSelected.size)return;mouseCfgMutate(()=>{mouseCfgState.controls=mouseCfgState.controls.filter(c=>!mouseCfgSelected.has(c.id));mouseCfgSelected.clear()})}
function mouseCfgCopy(){mouseCfgClipboard=mouseCfgSelectedControls().map(mouseCfgClone)}
function mouseCfgPaste(){if(!mouseCfgClipboard.length)return;mouseCfgMutate(()=>{const ids=[];for(const item of mouseCfgClipboard){const copy=mouseCfgClone(item);copy.id=mouseCfgUniqueId(draftKeySlug(copy.label||copy.input,'mouse-key'));copy._editor_draft=true;delete copy._editor_manual_id;copy.x=Math.max(0,Math.min(mouseCfgBounds().w-copy.w,copy.x+mouseCfgSnapValue*2));copy.y=Math.max(0,Math.min(mouseCfgBounds().h-copy.h,copy.y+mouseCfgSnapValue*2));mouseCfgState.controls.push(copy);ids.push(copy.id)}mouseCfgSelected=new Set(ids)})}
function mouseCfgNudge(dx,dy,step){mouseCfgMutate(()=>{
  const group=mouseCfgSelectedControls();if(!group.length)return;
  const delta=mouseCfgRigidDelta(group,mouseCfgBounds(),dx*step,dy*step);
  for(const c of group){c.x+=delta.dx;c.y+=delta.dy}
})}
function mouseCfgValidate(data){
 if(!data.name?.trim())return 'Nome layout obbligatorio.';
 if(!Array.isArray(data.controls)||!data.controls.length)return 'Il layout deve contenere almeno un controllo.';
 const geo=data.geometry||{},w=Number(geo.canvas_width),h=Number(geo.canvas_height);
 if(!Number.isInteger(w)||!Number.isInteger(h)||w<50||h<50||w>5000||h>5000)return 'Dimensioni del canvas non valide.';
 const ids=new Set(),inputs=new Set();
 for(const c of data.controls){
   if(c.configurable!==undefined&&typeof c.configurable!=='boolean')return `${c.id}: configurabilità non valida.`;
   if(c.firmware_note!==undefined&&(typeof c.firmware_note!=='string'||c.firmware_note.length>500))return `${c.id}: tooltip non valido (massimo 500 caratteri).`;
   if(!c.id||ids.has(String(c.id).toLowerCase()))return 'ID controllo duplicato o mancante.';
   ids.add(String(c.id).toLowerCase());
   if(typeof c.input!=='string'||(c.input!==''&&!/^[A-Za-z0-9_]+$/.test(c.input)))return `Input AHK non valido: ${c.label||c.id}.`;
   if(c.input){
     if(inputs.has(c.input.toLowerCase()))return `Input AHK duplicato: ${c.input}.`;
     inputs.add(c.input.toLowerCase());
   }
   if(!['x','y','w','h'].every(f=>Number.isInteger(c[f])))return `Coordinate di ${c.id}: servono pixel interi.`;
   if(c.x<0||c.y<0||c.w<10||c.h<10||c.x+c.w>w||c.y+c.h>h)return `${c.label||c.id}: controllo fuori dal canvas.`;
 }
 return '';
}
function openMouseConfigurator(){
 if(currentMapTab!=='mouse'||mouseCfgBusy)return;
 mouseCfgCreateMode=false;mouseCfgCreateTemplateId='';
 mouseCfgOriginal=mouseCfgClone(MOUSE_LAYOUT);mouseCfgState=mouseCfgClone(MOUSE_LAYOUT);mouseCfgSelected=new Set();mouseCfgUndo=[];mouseCfgRedo=[];mouseCfgClipboard=[];mouseCfgDrag=null;
 // Canvas is an editing aid: enlarge only the working copy. The source JSON
 // remains untouched until the user explicitly saves the layout.
 mouseCfgState.geometry.canvas_width=Math.max(1000,Number(mouseCfgState.geometry.canvas_width)||0);
 mouseCfgState.geometry.canvas_height=Math.max(300,Number(mouseCfgState.geometry.canvas_height)||0);
 mouseCfgInspectorLastId=null;
 mouseCfgSnapValue=5;mouseCfgSnapTouched=false;mouseCfgEl('mouseCfgSnap').value='5';
 mouseCfgEl('mouseCfgTitle').textContent=t('ui.configurator.title',{name:mouseCfgState.name||mouseCfgState.id});
 mouseCfgEl('mouseConfigurator').classList.add('on');mouseCfgEl('mouseConfigurator').setAttribute('aria-hidden','false');document.body.classList.add('configuratorOpen');
 mouseCfgStatus('Trascina, seleziona o aggiungi un controllo. Snap predefinito: 5 px.');mouseCfgDraw();
}
function mouseCfgReallyClose(){mouseCfgEl('mouseConfigurator').classList.remove('on');mouseCfgEl('mouseConfigurator').setAttribute('aria-hidden','true');document.body.classList.remove('configuratorOpen');mouseCfgState=null;mouseCfgOriginal=null;mouseCfgCreateMode=false;mouseCfgCreateTemplateId='';mouseCfgInspectorLastId=null;mouseCfgSelected.clear();mouseCfgUndo=[];mouseCfgRedo=[]}
function mouseCfgClose(){if(mouseCfgBusy)return;if(mouseCfgDirty()){openLayoutDiscardModal({title:'Modifiche al mouse non salvate',body:'Le modifiche al layout mouse non sono state salvate. Vuoi scartarle?',action:mouseCfgReallyClose})}else mouseCfgReallyClose()}
function mouseCfgSetBusy(busy,msg=''){mouseCfgBusy=busy;for(const id of ['mouseCfgBack','mouseCfgSaveAsButton','mouseCfgNewFromTemplate','mouseCfgTemplateClose','mouseCfgTemplateCancel','mouseCfgTemplateCreate','mouseCfgTemplateCustomize','mouseCfgTemplateSelect','mouseCfgTemplateName','mouseCfgTemplateId','mouseCfgDeleteLayout','mouseCfgDeleteClose','mouseCfgDeleteCancel','mouseCfgDeleteConfirm','mouseCfgAdd','mouseCfgDelete','mouseCfgDuplicate','mouseCfgName','mouseCfgWidth','mouseCfgHeight','mouseCfgSnap'])mouseCfgEl(id).disabled=busy;mouseCfgStatus(msg,busy?'pending':'');mouseCfgUpdateToolbar()}
function mouseCfgDeleteFallback(){
  return deviceCatalog('mouse').filter(x=>String(x.id).toLowerCase()!==String(mouseCfgOriginal?.id||'').toLowerCase())
    .sort((a,b)=>String(a.name||a.id).localeCompare(String(b.name||b.id),'it',{sensitivity:'base'}))[0]||null;
}
function mouseCfgDeleteOpen(){
  if(mouseCfgBusy||!mouseCfgOriginal)return;
  const fallback=mouseCfgDeleteFallback();
  mouseCfgEl('mouseCfgDeleteName').textContent=mouseCfgOriginal.name||mouseCfgOriginal.id;
  mouseCfgEl('mouseCfgDeleteFallback').textContent=fallback?t('ui.notice.fallback_device',{name:fallback.name||fallback.id}):t('onboarding.delete_last_warning');
  setBackendMessage('mouseCfgDeleteStatus','');
  mouseCfgEl('mouseCfgDeleteModal').classList.add('on');mouseCfgEl('mouseCfgDeleteModal').setAttribute('aria-hidden','false');
}
function mouseCfgDeleteClose(){
  if(mouseCfgBusy)return;
  mouseCfgEl('mouseCfgDeleteModal').classList.remove('on');mouseCfgEl('mouseCfgDeleteModal').setAttribute('aria-hidden','true');
}
function mouseCfgDeleteConfirm(){
  if(mouseCfgBusy||!mouseCfgOriginal)return;
  const requestId=createActionRequestId();
  mouseCfgSetBusy(true,t('ui.delete_layout')+'…');
  setBackendMessage('mouseCfgDeleteStatus',t('ui.delete_layout')+'…','pending');
  window.location.href=actionProtocolUri('layout-delete',{request_id:requestId,kind:'mouse',layout_id:mouseCfgOriginal.id});
  waitForActionBackend(requestId,ack=>{
    if(!ack?.ok){mouseCfgSetBusy(false);const message=layoutDeleteError(ack?.message);setBackendMessage('mouseCfgDeleteStatus',message,'error');mouseCfgStatus(message,'error');return}
    setBackendMessage('mouseCfgDeleteStatus','✓ '+t('ui.layout_delete.done'),'success');
    mouseCfgStatus('✓ '+t('ui.layout_delete.done'),'success');
    // Preserve the Mouse tab (and current view state) after the fallback device is activated.
    setTimeout(reloadMapAfterHotkeyChange,500);
  });
}
function mouseCfgTemplateCatalog(){return Array.isArray(DATA.mouse_template_catalog)?DATA.mouse_template_catalog:[]}
function mouseCfgTemplateById(templateId){return DATA.mouse_templates?.[String(templateId||'')]||null}
function mouseCfgTemplateSelected(){return mouseCfgTemplateCatalog().find(t=>String(t.id)===mouseCfgEl('mouseCfgTemplateSelect').value)||null}
function mouseCfgTemplateRefresh(resetIdentity=false){
  const item=mouseCfgTemplateSelected();
  mouseCfgEl('mouseCfgTemplateMeta').textContent=item?`${item.control_count} controlli · ${item.file||''}`:t('ui.notice.b8d633d409');
  if(resetIdentity&&item){
    const used=new Set(deviceCatalog('mouse').map(t=>String(t.id).toLowerCase()));
    const base=slugLayoutId(String(item.id||'mouse').replace(/-default$/i,'')+'-custom')||'mouse-custom';
    let candidate=base,i=2;while(used.has(candidate.toLowerCase()))candidate=`${base}-${i++}`;
    mouseCfgEl('mouseCfgTemplateName').value=String(item.name||item.id).replace(/_default$/i,'')+' personalizzato';
    mouseCfgEl('mouseCfgTemplateId').value=candidate;
  }
}
function mouseCfgTemplateOpen(){
  if(mouseCfgBusy)return;
  const catalog=mouseCfgTemplateCatalog();
  if(!catalog.length){mouseCfgStatus(t('ui.notice.9abdf9bc2d'),'error');return}
  const select=mouseCfgEl('mouseCfgTemplateSelect');select.replaceChildren();
  for(const item of catalog){const opt=document.createElement('option');opt.value=String(item.id);opt.textContent=String(item.name||item.id);select.append(opt)}
  setBackendMessage('mouseCfgTemplateStatus','');mouseCfgTemplateRefresh(true);
  mouseCfgEl('mouseCfgTemplateModal').classList.add('on');mouseCfgEl('mouseCfgTemplateModal').setAttribute('aria-hidden','false');
  select.focus();
}
function mouseCfgTemplateClose(force=false){
  if(mouseCfgBusy&&!force)return;
  const modal=mouseCfgEl('mouseCfgTemplateModal');modal.classList.remove('on');modal.setAttribute('aria-hidden','true');
  setBackendMessage('mouseCfgTemplateStatus','');
}
function mouseCfgTemplateValues(){
  const selected=mouseCfgTemplateSelected();
  return {templateId:String(selected?.id||''),templateHash:String(selected?.file_hash||''),
    name:mouseCfgEl('mouseCfgTemplateName').value.trim(),layoutId:mouseCfgEl('mouseCfgTemplateId').value.trim()};
}
function mouseCfgTemplateValidate(values){
  if(!values.templateId||!mouseCfgTemplateById(values.templateId))return 'Scegli un modello mouse valido.';
  if(!values.name)return 'Inserisci il nome del nuovo mouse.';
  if(!/^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$/.test(values.layoutId))return 'ID non valido. Usa lettere, numeri, punto, trattino e underscore.';
  if(deviceCatalog('mouse').some(x=>String(x.id).toLowerCase()===values.layoutId.toLowerCase()))return `Esiste già un mouse con ID ${values.layoutId}.`;
  return '';
}
function mouseCfgTemplateData(values){
  const data=mouseCfgClone(mouseCfgTemplateById(values.templateId));
  data.id=values.layoutId;data.name=values.name;data.created_from_template=values.templateId;
  delete data.template;
  return data;
}
function mouseCfgTemplateConfirmDiscard(action){
  if(!mouseCfgDirty()){action();return}
  openLayoutDiscardModal({title:'Sostituire il mouse in modifica?',
    body:'Le modifiche non salvate al mouse corrente verranno scartate. Vuoi continuare con il nuovo modello?',
    cancel:'Continua a modificare',confirm:'Scarta e continua',action});
}
function mouseCfgTemplateCustomize(skipDiscard=false){
  if(mouseCfgBusy)return;
  const values=mouseCfgTemplateValues(),error=mouseCfgTemplateValidate(values);
  if(error){setBackendMessage('mouseCfgTemplateStatus',error,'error');return}
  if(!skipDiscard&&mouseCfgDirty()){mouseCfgTemplateConfirmDiscard(()=>mouseCfgTemplateCustomize(true));return}
  const data=mouseCfgTemplateData(values),invalid=mouseCfgValidate(data);
  if(invalid){setBackendMessage('mouseCfgTemplateStatus',invalid,'error');return}
  mouseCfgCreateMode=true;mouseCfgCreateTemplateId=values.templateId;
  mouseCfgState=data;mouseCfgOriginal=mouseCfgClone(data);mouseCfgSelected=new Set();mouseCfgUndo=[];mouseCfgRedo=[];
  mouseCfgClipboard=[];mouseCfgDrag=null;mouseCfgSnapValue=Number(data.geometry.snap_px??5);
  mouseCfgSnapTouched=false;mouseCfgEl('mouseCfgSnap').value=String(mouseCfgSnapValue);
  mouseCfgInspectorLastId=null;
  mouseCfgTemplateClose(true);
  // The same template modal can be launched directly from the empty Main Map.
  mouseCfgEl('mouseConfigurator').classList.add('on');
  mouseCfgEl('mouseConfigurator').setAttribute('aria-hidden','false');
  document.body.classList.add('configuratorOpen');
  mouseCfgEl('mouseCfgTitle').textContent=t('ui.configurator.new_title',{name:data.name});
  mouseCfgStatus(t('ui.notice.842b3a67df'),'pending');
  mouseCfgDraw();
}
async function mouseCfgTemplateCreate(skipDiscard=false){
  if(mouseCfgBusy)return;
  const values=mouseCfgTemplateValues(),error=mouseCfgTemplateValidate(values);
  if(error){setBackendMessage('mouseCfgTemplateStatus',error,'error');return}
  if(!skipDiscard&&mouseCfgDirty()){mouseCfgTemplateConfirmDiscard(()=>mouseCfgTemplateCreate(true));return}
  const data=mouseCfgTemplateData(values),invalid=mouseCfgValidate(data);
  if(invalid){setBackendMessage('mouseCfgTemplateStatus',invalid,'error');return}
  let payload;try{payload=await encodeLayoutPayload(data)}catch(err){setBackendMessage('mouseCfgTemplateStatus',String(err),'error');return}
  const requestId=createActionRequestId();
  mouseCfgSetBusy(true,'Creazione mouse da modello e rigenerazione mappa…');
  setBackendMessage('mouseCfgTemplateStatus','Creazione…','pending');
  window.location.href=actionProtocolUri('mouse-layout-save',{
    request_id:requestId,mode:'create',source_id:MOUSE_LAYOUT.id,source_hash:DATA.mouse_layout_hash,
    template_id:values.templateId,template_hash:values.templateHash,payload});
  waitForActionBackend(requestId,ack=>{
    if(!ack?.ok){mouseCfgSetBusy(false);setBackendMessage('mouseCfgTemplateStatus',ack?.message||'Creazione non confermata.','error');mouseCfgStatus(ack?.message||'Creazione non confermata.','error');return}
    setBackendMessage('mouseCfgTemplateStatus',`✓ ${ack.message||'Mouse creato.'}`,'success');
    reloadMapAfterHotkeyChange();
  });
}
function mouseCfgSaveAsOpen(){if(!mouseCfgState||mouseCfgBusy)return;mouseCfgEl('mouseCfgSaveAsName').value=(mouseCfgState.name||'Mouse')+(mouseCfgCreateMode?'':' copia');const existing=new Set(deviceCatalog('mouse').map(x=>String(x.id).toLowerCase()));let base=String(mouseCfgState.id||'mouse')+(mouseCfgCreateMode?'':'-copy'),id=base,i=2;while(existing.has(id.toLowerCase()))id=`${base}-${i++}`;mouseCfgEl('mouseCfgSaveAsId').value=id;setBackendMessage('mouseCfgSaveAsStatus','');mouseCfgEl('mouseCfgSaveAs').classList.add('on');mouseCfgEl('mouseCfgSaveAs').setAttribute('aria-hidden','false')}
function mouseCfgSaveAsClose(){if(mouseCfgBusy)return;mouseCfgEl('mouseCfgSaveAs').classList.remove('on');mouseCfgEl('mouseCfgSaveAs').setAttribute('aria-hidden','true')}
async function mouseCfgSave(mode='save'){
 if(!mouseCfgState||mouseCfgBusy)return;
 const fromSaveAs=mode==='save-as';
 if(mouseCfgCreateMode&&(mode==='save'||fromSaveAs))mode='create';
 mouseCfgCommitFocusedField();
 const data=mouseCfgClone(mouseCfgState);
 if(fromSaveAs){data.id=mouseCfgEl('mouseCfgSaveAsId').value.trim();data.name=mouseCfgEl('mouseCfgSaveAsName').value.trim();if(!/^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$/.test(data.id)){setBackendMessage('mouseCfgSaveAsStatus','ID non valido.','error');return}}
 data.geometry.snap_px=mouseCfgSnapValue;
 mouseCfgFinalizeDraftIds(data);
 const error=mouseCfgValidate(data);if(error){mouseCfgStatus(error,'error');if(fromSaveAs)setBackendMessage('mouseCfgSaveAsStatus',error,'error');return}
 let payload;try{payload=await encodeLayoutPayload(data)}catch(err){mouseCfgStatus(String(err),'error');return}
 mouseCfgSetBusy(true,'Verifica del layout, scrittura e rebuild…');
 const requestId=createActionRequestId();
 window.location.href=actionProtocolUri('mouse-layout-save',{request_id:requestId,mode,source_id:MOUSE_LAYOUT.id,source_hash:DATA.mouse_layout_hash,template_id:mouseCfgCreateMode?mouseCfgCreateTemplateId:'',template_hash:mouseCfgCreateMode?(mouseCfgTemplateCatalog().find(t=>String(t.id)===mouseCfgCreateTemplateId)?.file_hash||''):'',payload});
 waitForActionBackend(requestId,ack=>{
   if(!ack?.ok){mouseCfgSetBusy(false);mouseCfgStatus(ack?.message||'Salvataggio non confermato.','error');if(fromSaveAs)setBackendMessage('mouseCfgSaveAsStatus',ack?.message||'Salvataggio non confermato.','error');return}
   mouseCfgStatus(`✓ ${ack.message||'Layout mouse salvato.'}`,'success');
   setTimeout(reloadMapAfterHotkeyChange,450);
 });
}
function initMouseConfigurator(){
 const id=mouseCfgEl;
 id('mouseCfgBack').addEventListener('click',mouseCfgClose);id('mouseCfgUndo').addEventListener('click',mouseCfgUndoAction);id('mouseCfgRedo').addEventListener('click',mouseCfgRedoAction);id('mouseCfgAdd').addEventListener('click',mouseCfgAdd);id('mouseCfgDuplicate').addEventListener('click',mouseCfgDuplicate);id('mouseCfgDelete').addEventListener('click',mouseCfgDelete);id('mouseCfgSave').addEventListener('click',()=>mouseCfgSave('save'));id('mouseCfgSaveAsButton').addEventListener('click',mouseCfgSaveAsOpen);
 id('mouseCfgNewFromTemplate').addEventListener('click',mouseCfgTemplateOpen);
 id('mouseCfgTemplateSelect').addEventListener('change',()=>mouseCfgTemplateRefresh(true));
 id('mouseCfgTemplateClose').addEventListener('click',()=>mouseCfgTemplateClose());id('mouseCfgTemplateCancel').addEventListener('click',()=>mouseCfgTemplateClose());
 id('mouseCfgTemplateCreate').addEventListener('click',()=>mouseCfgTemplateCreate());id('mouseCfgTemplateCustomize').addEventListener('click',()=>mouseCfgTemplateCustomize());
 id('mouseCfgTemplateModal').addEventListener('click',e=>{if(e.target===id('mouseCfgTemplateModal'))mouseCfgTemplateClose()});
 id('mouseCfgDeleteLayout').addEventListener('click',mouseCfgDeleteOpen);
 id('mouseCfgDeleteClose').addEventListener('click',mouseCfgDeleteClose);
 id('mouseCfgDeleteCancel').addEventListener('click',mouseCfgDeleteClose);
 id('mouseCfgDeleteConfirm').addEventListener('click',mouseCfgDeleteConfirm);
 id('mouseCfgDeleteModal').addEventListener('click',e=>{if(e.target===id('mouseCfgDeleteModal'))mouseCfgDeleteClose()});
 id('mouseCfgSaveAsClose').addEventListener('click',mouseCfgSaveAsClose);id('mouseCfgSaveAsCancel').addEventListener('click',mouseCfgSaveAsClose);id('mouseCfgSaveAsConfirm').addEventListener('click',()=>mouseCfgSave('save-as'));
 id('mouseCfgSaveAs').addEventListener('click',e=>{if(e.target===id('mouseCfgSaveAs'))mouseCfgSaveAsClose()});
 id('mouseCfgHelp').addEventListener('click',()=>{id('mouseCfgHelpModal').classList.add('on');id('mouseCfgHelpModal').setAttribute('aria-hidden','false')});
 const helpClose=()=>{id('mouseCfgHelpModal').classList.remove('on');id('mouseCfgHelpModal').setAttribute('aria-hidden','true')};id('mouseCfgHelpClose').addEventListener('click',helpClose);id('mouseCfgHelpDone').addEventListener('click',helpClose);
 id('mouseCfgSnap').addEventListener('change',e=>{mouseCfgSnapValue=Number(e.target.value);mouseCfgSnapTouched=true;mouseCfgUpdateToolbar();mouseCfgStatus(mouseCfgSnapValue?`Snap impostato a ${mouseCfgSnapValue} px.`:'Snap disattivato.')});
 const edit=(input,field,clean=v=>v)=>{id(input).addEventListener('change',e=>{const value=clean(e.target.value);mouseCfgMutate(()=>{const row=mouseCfgSingle();if(row){if(field==='input'&&row.configurable===false)return;if(value===''&&['secondary_label','display_name'].includes(field))delete row[field];else row[field]=value}})})};
 id('mouseCfgId').addEventListener('change',e=>{
   const control=mouseCfgSingle();if(!control||!control._editor_draft){mouseCfgInspector();return}
   const error=editorIdentityError(mouseCfgState.controls,control,'id',e.target.value);
   if(error){mouseCfgStatus(error,'error');e.target.value=String(control.id);return}
   mouseCfgMutate(()=>mouseCfgDraftSetId(control,e.target.value));
 });
 id('mouseCfgLabel').addEventListener('change',e=>{const value=e.target.value;mouseCfgMutate(()=>{const row=mouseCfgSingle();if(row){row.label=value;mouseCfgDraftRekey(row)}})});edit('mouseCfgInput','input',v=>v.trim());edit('mouseCfgSecondary','secondary_label');edit('mouseCfgDisplay','display_name');edit('mouseCfgFirmwareNote','firmware_note');
 id('mouseCfgNonConfigurable').addEventListener('change',e=>{
   const checked=e.target.checked;
   mouseCfgMutate(()=>{const item=mouseCfgSingle();if(!item)return;if(checked)item.configurable=false;else delete item.configurable});
 });
 for(const [eid,field] of [['mouseCfgX','x'],['mouseCfgY','y'],['mouseCfgW','w'],['mouseCfgH','h']])id(eid).addEventListener('change',e=>{const value=Number(e.target.value);if(!Number.isInteger(value)){mouseCfgDraw();return}mouseCfgMutate(()=>{const c=mouseCfgSingle();if(c)c[field]=value})});
 id('mouseCfgName').addEventListener('change',e=>mouseCfgMutate(()=>mouseCfgState.name=e.target.value.trim()));
 for(const [eid,field] of [['mouseCfgWidth','canvas_width'],['mouseCfgHeight','canvas_height']])id(eid).addEventListener('change',e=>{const val=Number(e.target.value);if(!Number.isInteger(val)||val<50||val>5000){mouseCfgDraw();return}mouseCfgMutate(()=>mouseCfgState.geometry[field]=val)});
 const svg=id('mouseCfgSvg');
 svg.addEventListener('pointerdown',e=>{
   if(mouseCfgBusy||!mouseCfgState||e.button!==0||e.target.closest('.mouseCfgControl'))return;
   mouseCfgCommitFocusedField();e.preventDefault();const point=mouseCfgPoint(e),additive=e.ctrlKey||e.metaKey;
   mouseCfgDrag={mode:'marquee',start:point,current:point,additive,baseSelection:new Set(mouseCfgSelected),moved:false};
   svg.setPointerCapture(e.pointerId);mouseCfgDraw();
 });
 svg.addEventListener('pointermove',mouseCfgMove);svg.addEventListener('pointerup',mouseCfgEnd);svg.addEventListener('pointercancel',mouseCfgEnd);
 document.addEventListener('keydown',e=>{
   if(!id('mouseConfigurator').classList.contains('on'))return;
   if(id('layoutDiscardModal').classList.contains('on'))return;
   if(id('mouseCfgTemplateModal').classList.contains('on')){if(e.key==='Escape'){e.preventDefault();mouseCfgTemplateClose()}return}
   if(id('mouseCfgDeleteModal').classList.contains('on')){if(e.key==='Escape'){e.preventDefault();mouseCfgDeleteClose()}return}
   if(id('mouseCfgSaveAs').classList.contains('on')){if(e.key==='Escape'){e.preventDefault();e.stopImmediatePropagation();mouseCfgSaveAsClose()}return}
   if(id('mouseCfgHelpModal').classList.contains('on')){if(e.key==='Escape'){e.preventDefault();helpClose()}return}
   const typing=['INPUT','TEXTAREA','SELECT'].includes(document.activeElement?.tagName),mod=e.ctrlKey||e.metaKey,key=e.key.toLowerCase();
   if(e.key==='Escape'){e.preventDefault();mouseCfgClose();return}
   if(mod&&key==='s'){e.preventDefault();mouseCfgSave('save');return}
   if(mod&&key==='z'){e.preventDefault();e.shiftKey?mouseCfgRedoAction():mouseCfgUndoAction();return}
   if(mod&&key==='y'){e.preventDefault();mouseCfgRedoAction();return}
   if(typing)return;
   if(mod&&key==='c'){e.preventDefault();mouseCfgCopy();return}
   if(mod&&key==='v'){e.preventDefault();mouseCfgPaste();return}
   if(mod&&key==='d'){e.preventDefault();mouseCfgDuplicate();return}
   if(e.key==='Delete'){e.preventDefault();mouseCfgDelete();return}
   if(['ArrowLeft','ArrowRight','ArrowUp','ArrowDown'].includes(e.key)){e.preventDefault();mouseCfgNudge(e.key==='ArrowLeft'?-1:e.key==='ArrowRight'?1:0,e.key==='ArrowUp'?-1:e.key==='ArrowDown'?1:0,e.shiftKey?20:(mouseCfgSnapValue||1))}
 });
}

function openKeyboardConfigurator(){
  if(currentMapTab!=='keyboard'||keyboardEditorBusy)return;
  keyboardEditorCreateMode=false;keyboardEditorCreateTemplateId='';
  keyboardEditorOriginal=deepCloneJson(KEYBOARD_LAYOUT);keyboardEditorState=deepCloneJson(KEYBOARD_LAYOUT);keyboardEditorSelectedIndex=null;keyboardEditorSelectedIds=new Set();keyboardEditorUndo=[];keyboardEditorRedo=[];keyboardEditorPointer=null;keyboardEditorCanvasViewBox=null;keyboardEditorClipboard=[];
  populateInputProfileSelect();
  document.getElementById('configuratorTitle').textContent=t('ui.configurator.title',{name:keyboardEditorState.name||keyboardEditorState.id});
  document.getElementById('layoutConfigurator').classList.add('on');document.getElementById('layoutConfigurator').setAttribute('aria-hidden','false');document.body.classList.add('configuratorOpen');
  setConfiguratorStatus(t('ui.notice.867cb8685e'));renderKeyboardEditor();
}
function reallyCloseKeyboardConfigurator(){
  document.getElementById('layoutConfigurator').classList.remove('on');document.getElementById('layoutConfigurator').setAttribute('aria-hidden','true');document.body.classList.remove('configuratorOpen');keyboardEditorState=null;keyboardEditorOriginal=null;keyboardEditorCreateMode=false;keyboardEditorCreateTemplateId='';keyboardEditorSelectedIndex=null;keyboardEditorSelectedIds=new Set();keyboardEditorUndo=[];keyboardEditorRedo=[];keyboardEditorPointer=null;
}
function openLayoutDiscardModal({
  title='Modifiche non salvate',
  body='Vuoi uscire dal configuratore e scartare le modifiche fatte al layout?',
  cancel='Continua a modificare',
  confirm='Scarta modifiche',
  action=null
}={}){
  layoutDiscardAction=typeof action==='function'?action:null;
  document.getElementById('layoutDiscardTitle').textContent=title;
  document.getElementById('layoutDiscardBody').textContent=body;
  document.getElementById('layoutDiscardCancel').textContent=cancel;
  document.getElementById('layoutDiscardConfirm').textContent=confirm;
  const modal=document.getElementById('layoutDiscardModal');
  modal.classList.add('on');modal.setAttribute('aria-hidden','false');
}
function requestCloseKeyboardConfigurator(){
  if(keyboardEditorBusy)return;
  if(!keyboardEditorIsDirty()){reallyCloseKeyboardConfigurator();return}
  openLayoutDiscardModal({action:reallyCloseKeyboardConfigurator});
}
function closeLayoutDiscardModal(){
  const m=document.getElementById('layoutDiscardModal');
  m.classList.remove('on');m.setAttribute('aria-hidden','true');
  layoutDiscardAction=null;
}
function confirmLayoutDiscard(){
  const action=layoutDiscardAction;
  const m=document.getElementById('layoutDiscardModal');
  m.classList.remove('on');m.setAttribute('aria-hidden','true');
  layoutDiscardAction=null;
  if(action)action();
}
function confirmTemplateReplacement(action){
  if(!keyboardEditorHasUnsavedChanges()){action();return}
  openLayoutDiscardModal({
    title:'Sostituire il layout in modifica?',
    body:'Le modifiche non salvate al layout corrente verranno scartate. Vuoi continuare con il nuovo modello?',
    cancel:'Continua a modificare',
    confirm:'Scarta e continua',
    action
  });
}
function slugLayoutId(value){return String(value||'').trim().toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g,'').replace(/[^a-z0-9._-]+/g,'-').replace(/^-+|-+$/g,'').slice(0,80)}
function keyboardTemplateCatalog(){
  return Array.isArray(DATA.keyboard_template_catalog)?DATA.keyboard_template_catalog:[];
}
function templateFormFactorLabel(value){
  return ({'full-size':'Full-size','tkl':'TKL','1800':'1800','96-percent':'96%','75-exploded':'75% Exploded','75-compact':'75% Compact','65-exploded':'65% Exploded','65-compact':'65% Compact','60-percent':'60%','50-percent':'50%','40-percent':'40%'})[String(value||'').toLowerCase()]||String(value||'');
}
function populateLayoutTemplateSelect(){
  const sel=document.getElementById('layoutTemplateSelect');
  const previous=sel.value;
  sel.innerHTML='';
  for(const item of keyboardTemplateCatalog()){
    const opt=document.createElement('option');
    opt.value=String(item.id||'');
    opt.textContent=String(item.name||item.id||'');
    sel.appendChild(opt);
  }
  if(previous&&keyboardTemplateCatalog().some(x=>String(x.id)===previous))sel.value=previous;
}
function populateLayoutTemplateProfile(){
  const sel=document.getElementById('layoutTemplateProfile');
  const previous=sel.value;
  sel.innerHTML='';
  for(const profile of (DATA.input_profile_catalog||[])){
    const opt=document.createElement('option');
    opt.value=String(profile.id||'');
    opt.textContent=nativeInputProfileDisplayName(profile);
    sel.appendChild(opt);
  }
  // New keyboard: always default to Windows English (US), regardless of active layout/UI language.
  const english=(DATA.input_profile_catalog||[]).find(p=>String(p.locale||'').toLowerCase()==='en-us' || String(p.id||'').toLowerCase()==='windows-us');
  if(english)sel.value=String(english.id);
  else if(sel.options.length)sel.selectedIndex=0;
}
function selectedKeyboardTemplate(){
  const id=document.getElementById('layoutTemplateSelect')?.value||'';
  return keyboardTemplateCatalog().find(x=>String(x.id)===id)||null;
}
function updateLayoutTemplateMeta(resetIdentity=false){
  const item=selectedKeyboardTemplate();
  const meta=document.getElementById('layoutTemplateMeta');
  if(!item){meta.textContent=t('ui.notice.b8d633d409');return}
  const bits=[templateFormFactorLabel(item.form_factor),String(item.standard||''),item.key_count?`${item.key_count} tasti`:''].filter(Boolean);
  meta.textContent=bits.join(' · ');
  if(resetIdentity){
    const baseName=`${item.name||'Tastiera'} personalizzata`;
    const ids=new Set(deviceCatalog('keyboard').map(x=>String(x.id).toLowerCase()));
    let base=slugLayoutId(`${item.id||'keyboard'}-custom`)||'keyboard-custom',candidate=base,i=2;
    while(ids.has(candidate.toLowerCase()))candidate=`${base}-${i++}`;
    document.getElementById('layoutTemplateName').value=baseName;
    document.getElementById('layoutTemplateId').value=candidate;
  }
}
function openLayoutTemplateModal(){
  if(keyboardEditorBusy)return;
  if(!keyboardTemplateCatalog().length){
    setConfiguratorStatus(t('ui.notice.aaea4dbb44'),'error');
    return;
  }
  if(!(DATA.input_profile_catalog||[]).length){
    setConfiguratorStatus(t('ui.notice.a05fcc0ae5'),'error');
    return;
  }
  populateLayoutTemplateSelect();
  populateLayoutTemplateProfile();
  setBackendMessage('layoutTemplateStatus','');
  updateLayoutTemplateMeta(true);
  const modal=document.getElementById('layoutTemplateModal');
  modal.classList.add('on');modal.setAttribute('aria-hidden','false');
  setTimeout(()=>document.getElementById('layoutTemplateSelect').focus(),0);
}
function closeLayoutTemplateModal(force=false){
  if(keyboardEditorBusy&&!force)return;
  const modal=document.getElementById('layoutTemplateModal');
  modal.classList.remove('on');modal.setAttribute('aria-hidden','true');
  setBackendMessage('layoutTemplateStatus','');
}
function keyboardTemplateById(templateId){
  return DATA.keyboard_templates?.[String(templateId||'')]||null;
}
function templateFormValues(){
  return {
    templateId:document.getElementById('layoutTemplateSelect').value,
    profileId:document.getElementById('layoutTemplateProfile').value,
    name:document.getElementById('layoutTemplateName').value.trim(),
    layoutId:document.getElementById('layoutTemplateId').value.trim()
  };
}
function validateTemplateFormValues(values){
  if(!values.templateId)return 'Scegli un modello geometrico.';
  if(!values.profileId)return 'Scegli un profilo input.';
  if(!values.name)return 'Inserisci un nome.';
  if(!/^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$/.test(values.layoutId))return 'ID non valido. Usa lettere, numeri, punto, trattino o underscore.';
  if(deviceCatalog('keyboard').some(x=>String(x.id).toLowerCase()===values.layoutId.toLowerCase()))return `Esiste già un layout con ID ${values.layoutId}.`;
  return '';
}
function customizeKeyboardTemplateBeforeSave(skipDiscardConfirm=false){
  if(keyboardEditorBusy)return;
  if(!skipDiscardConfirm&&keyboardEditorHasUnsavedChanges()){
    confirmTemplateReplacement(()=>customizeKeyboardTemplateBeforeSave(true));
    return;
  }
  const values=templateFormValues();
  const error=validateTemplateFormValues(values);
  if(error){setBackendMessage('layoutTemplateStatus',error,'error');return}
  const source=keyboardTemplateById(values.templateId);
  if(!source){setBackendMessage('layoutTemplateStatus','Dati del modello non disponibili. Rigenera la Map.','error');return}

  const data=deepCloneJson(source);
  data.id=values.layoutId;
  data.name=values.name;
  data.input_profile=values.profileId;
  data.created_from_template=values.templateId;
  delete data.template;
  delete data.input_profile_mode;
  delete data.input_overrides;

  keyboardEditorCreateMode=true;
  keyboardEditorCreateTemplateId=values.templateId;
  keyboardEditorState=data;
  keyboardEditorOriginal=deepCloneJson(data);
  keyboardEditorSelectedIndex=null;
  keyboardEditorSelectedIds=new Set();
  keyboardEditorUndo=[];
  keyboardEditorRedo=[];
  keyboardEditorPointer=null;
  keyboardEditorCanvasViewBox=null;
  keyboardEditorClipboard=[];

  closeLayoutTemplateModal(true);
  document.getElementById('layoutConfigurator').classList.add('on');
  document.getElementById('layoutConfigurator').setAttribute('aria-hidden','false');
  document.body.classList.add('configuratorOpen');
  populateInputProfileSelect();
  document.getElementById('configuratorTitle').textContent=t('ui.configurator.new_title',{name:data.name});
  setConfiguratorStatus(t('ui.notice.c59e93aeaa'),'pending');
  renderKeyboardEditor();
}
function createKeyboardFromTemplate(skipDiscardConfirm=false){
  if(keyboardEditorBusy)return;
  if(!skipDiscardConfirm&&keyboardEditorHasUnsavedChanges()){
    confirmTemplateReplacement(()=>createKeyboardFromTemplate(true));
    return;
  }
  const values=templateFormValues();
  const {templateId,profileId,name,layoutId}=values;
  setBackendMessage('layoutTemplateStatus','');
  const error=validateTemplateFormValues(values);
  if(error){setBackendMessage('layoutTemplateStatus',error,'error');return}

  const requestId=createActionRequestId();
  setKeyboardEditorBusy(true,'Creazione tastiera da modello e rigenerazione mappa…');
  setBackendMessage('layoutTemplateStatus','Creazione…','pending');
  window.location.href=actionProtocolUri('layout-template-create',{
    request_id:requestId,template_id:templateId,profile_id:profileId,layout_id:layoutId,name
  });
  waitForActionBackend(requestId,ack=>{
    if(!ack?.ok){
      setKeyboardEditorBusy(false);
      setBackendMessage('layoutTemplateStatus',ack?.message||'Creazione non confermata.','error');
      setConfiguratorStatus(ack?.message||'Creazione non confermata.','error');
      return;
    }
    setBackendMessage('layoutTemplateStatus','✓ Tastiera creata.','success');
    setConfiguratorStatus(`✓ ${ack.message||'Tastiera creata.'}`,'success');
    setTimeout(()=>window.location.reload(),500);
  });
}
function openLayoutSaveAsModal(){
  if(!keyboardEditorState||keyboardEditorBusy)return;
  const baseName=(keyboardEditorState.name||'Tastiera')+(keyboardEditorCreateMode?'':' copia');
  const ids=new Set(deviceCatalog('keyboard').map(x=>String(x.id).toLowerCase()));
  let base=slugLayoutId(`${keyboardEditorState.id||'keyboard'}${keyboardEditorCreateMode?'':'-copy'}`)||'keyboard-copy',candidate=base,i=2;while(ids.has(candidate.toLowerCase()))candidate=`${base}-${i++}`;
  document.getElementById('layoutSaveAsName').value=baseName;document.getElementById('layoutSaveAsId').value=candidate;setBackendMessage('layoutSaveAsStatus','');const m=document.getElementById('layoutSaveAsModal');m.classList.add('on');m.setAttribute('aria-hidden','false');setTimeout(()=>document.getElementById('layoutSaveAsName').focus(),0);
}
function closeLayoutSaveAsModal(){if(keyboardEditorBusy)return;const m=document.getElementById('layoutSaveAsModal');m.classList.remove('on');m.setAttribute('aria-hidden','true')}
function keyboardDeleteFallback(){
  if(!keyboardEditorOriginal)return null;
  return deviceCatalog('keyboard')
    .filter(x=>String(x.id).toLowerCase()!==String(keyboardEditorOriginal.id).toLowerCase())
    .sort((a,b)=>String(a.name||a.id).localeCompare(String(b.name||b.id),'it',{sensitivity:'base'}))[0]||null;
}
function openLayoutDeleteModal(){
  if(keyboardEditorBusy||!keyboardEditorOriginal)return;
  const fallback=keyboardDeleteFallback();
  document.getElementById('layoutDeleteName').textContent=keyboardEditorOriginal.name||keyboardEditorOriginal.id;
  document.getElementById('layoutDeleteFallback').textContent=fallback?t('ui.notice.fallback_device',{name:fallback.name||fallback.id}):t('onboarding.delete_last_warning');
  setBackendMessage('layoutDeleteStatus','');
  const m=document.getElementById('layoutDeleteModal');m.classList.add('on');m.setAttribute('aria-hidden','false');
}
function closeLayoutDeleteModal(){
  if(keyboardEditorBusy)return;
  const m=document.getElementById('layoutDeleteModal');m.classList.remove('on');m.setAttribute('aria-hidden','true');
}
function deleteCurrentKeyboardLayout(){
  if(keyboardEditorBusy||!keyboardEditorOriginal)return;
  const fallback=keyboardDeleteFallback();
  const requestId=createActionRequestId();
  setKeyboardEditorBusy(true,t('ui.delete_layout')+'…');
  setBackendMessage('layoutDeleteStatus',t('ui.delete_layout')+'…','pending');
  window.location.href=actionProtocolUri('layout-delete',{request_id:requestId,kind:'keyboard',layout_id:keyboardEditorOriginal.id});
  waitForActionBackend(requestId,ack=>{
    if(!ack?.ok){
      setKeyboardEditorBusy(false);
      const message=layoutDeleteError(ack?.message);
      setBackendMessage('layoutDeleteStatus',message,'error');
      setConfiguratorStatus(message,'error');
      return;
    }
    setBackendMessage('layoutDeleteStatus','✓ '+t('ui.layout_delete.done'),'success');
    setConfiguratorStatus('✓ '+t('ui.layout_delete.done'),'success');
    setTimeout(()=>window.location.reload(),500);
  });
}
function ensureEditorGeometryFits(data){
  const g=data.geometry||{},unit=Number(g.unit_px)||57,startX=Number(g.start_x_px)||12,startY=Number(g.start_y_px)||14,b=keyboardEditorBounds(data);const current=Array.isArray(g.view_box)&&g.view_box.length===4?g.view_box:[0,0,1235,390];const neededW=Math.ceil(startX+b.maxX*unit+40),neededH=Math.ceil(startY+b.maxY*unit+40);g.view_box=[Number(current[0])||0,Number(current[1])||0,Math.max(Number(current[2])||0,neededW),Math.max(Number(current[3])||0,neededH)];g.min_width_px=Math.max(Number(g.min_width_px)||0,neededW-15);data.geometry=g;
}
function validateKeyboardEditorData(data){
  if(!data||data.type!=='keyboard')return 'Layout tastiera non valido.';
  if(!String(data.name||'').trim())return 'Il nome del layout è obbligatorio.';
  const profileId=String(data.input_profile||'').trim();
  if(profileId&&!inputProfileById(profileId))return `Profilo input non disponibile: ${profileId}`;
  const profileMode=String(data.input_profile_mode||'').trim().toLowerCase();
  if(!['','standard','custom'].includes(profileMode))return `Modalità profilo input non valida: ${profileMode}`;
  if(profileMode==='custom'&&!profileId)return 'Un profilo personalizzato richiede un profilo base.';
  if(data.input_overrides!==undefined&&(!data.input_overrides||typeof data.input_overrides!=='object'||Array.isArray(data.input_overrides)))return 'input_overrides non valido.';
  if(profileMode!=='custom'&&data.input_overrides&&Object.keys(data.input_overrides).length)return 'Gli override input richiedono la modalità personalizzata.';
  if(!Array.isArray(data.keys)||!data.keys.length)return 'La tastiera deve contenere almeno un tasto.';
  const ids=new Set(),physicalIds=new Set();for(const key of data.keys){const id=String(key.id||'').trim(),input=String(key.input||'').trim(),physicalId=String(key.physical_id||'').trim();if(!id)return 'Ogni tasto deve avere un ID interno.';if(ids.has(id.toLowerCase()))return `ID duplicato: ${id}`;ids.add(id.toLowerCase());if(physicalId){const pf=physicalId.toLowerCase();if(physicalIds.has(pf))return `ID fisico duplicato: ${physicalId}`;physicalIds.add(pf)}if(!input&&key.configurable!==false)return `Il tasto ${id} non ha un input AHK.`;for(const f of ['x','y'])if(!Number.isFinite(Number(key[f])))return `${id}: ${f} non valido.`;for(const f of ['w','h'])if(!Number.isFinite(Number(key[f]??1))||Number(key[f]??1)<=0)return `${id}: ${f} deve essere > 0.`;if(key.iso_enter){const top=isoEnterTopWidthU(key),bottom=isoEnterBottomWidthU(key);if(!Number.isFinite(top)||top<=0||!Number.isFinite(bottom)||bottom<=0)return `${id}: larghezze ISO non valide.`;}}
  if(data.input_overrides){
    for(const [physicalId,override] of Object.entries(data.input_overrides)){
      if(!physicalIds.has(String(physicalId).toLowerCase()))return `Override su ID fisico sconosciuto: ${physicalId}`;
      if(!override||typeof override!=='object'||Array.isArray(override)||!Object.keys(override).length)return `Override non valido: ${physicalId}`;
      const baseNative=inputProfileById(profileId)?.keys?.[physicalId];
      if(!baseNative||!isSingleProfileCharacter(baseNative.base))return `${physicalId}: la mappatura personalizzata è consentita solo sui tasti carattere del profilo base.`;
      for(const [layer,value] of Object.entries(override)){
        if(!['base','shift','altgr','shift_altgr'].includes(layer))return `Layer override non valido: ${physicalId}.${layer}`;
        if(layer==='base'&&(typeof value!=='string'||value===''))return `${physicalId}.base deve essere valorizzato.`;
        if(layer!=='base'&&value!==null&&typeof value!=='string')return `${physicalId}.${layer} deve essere testo o null.`;
        if(layer!=='base'&&value==='')return `${physicalId}.${layer}: usa null per rimuovere il layer.`;
        if(value!==null&&!isSingleProfileCharacter(value))return `${physicalId}.${layer}: è consentito un solo carattere.`;
      }
    }
  }
  return '';
}
function bytesToBase64Url(bytes){let s='';for(let i=0;i<bytes.length;i+=0x8000)s+=String.fromCharCode(...bytes.subarray(i,i+0x8000));return btoa(s).replace(/\+/g,'-').replace(/\//g,'_').replace(/=+$/,'')}
async function encodeLayoutPayload(data){
  if(typeof CompressionStream==='undefined')throw new Error('Il browser non supporta CompressionStream. Apri la Map con un browser Chromium/Firefox aggiornato.');
  const raw=new TextEncoder().encode(JSON.stringify(data));const stream=new Blob([raw]).stream().pipeThrough(new CompressionStream('gzip'));const bytes=new Uint8Array(await new Response(stream).arrayBuffer());return bytesToBase64Url(bytes);
}
async function encodeTextPayload(value){
  if(typeof CompressionStream==='undefined')throw new Error('Il browser non supporta CompressionStream. Apri la Map con un browser Chromium/Firefox aggiornato.');
  const raw=new TextEncoder().encode(String(value??''));const stream=new Blob([raw]).stream().pipeThrough(new CompressionStream('gzip'));const bytes=new Uint8Array(await new Response(stream).arrayBuffer());return bytesToBase64Url(bytes);
}
function setKeyboardEditorBusy(busy,message=''){
  keyboardEditorBusy=busy;for(const id of ['configuratorSave','configuratorSaveAs','configuratorNewFromTemplate','configuratorDeleteLayout','configuratorAddKey','configuratorDuplicateKey','configuratorDeleteKey','configuratorUndo','configuratorRedo','configuratorBack','layoutDeleteConfirm','layoutDeleteCancel','layoutDeleteClose','cfgCreateCustomProfile','cfgResetCustomProfile','cfgResetCustomKey','inputProfileResetConfirm','inputProfileResetCancel','inputProfileResetClose','layoutTemplateClose','layoutTemplateCancel','layoutTemplateCustomize','layoutTemplateCreate','layoutTemplateSelect','layoutTemplateProfile','layoutTemplateName','layoutTemplateId']){const el=document.getElementById(id);if(el)el.disabled=busy}setConfiguratorStatus(message,busy?'pending':'');updateKeyboardEditorControls();syncInputProfileModeUi();if(editorSelectedKey())syncCustomProfileKeyEditor(editorSelectedKey());
}
async function saveKeyboardLayout(mode='save',overrideId='',overrideName=''){
  if(keyboardEditorBusy||!keyboardEditorState)return;
  const active=document.activeElement;if(active&&document.getElementById('layoutConfigurator').contains(active)&&['INPUT','TEXTAREA','SELECT'].includes(active.tagName))active.blur();
  const fromSaveAs=mode==='save-as';
  if(keyboardEditorCreateMode&&(mode==='save'||fromSaveAs))mode='create';
  const data=deepCloneJson(keyboardEditorState);if(fromSaveAs){data.id=overrideId;data.name=overrideName}
  keyboardFinalizeDraftIds(data);
  for(const key of (data.keys||[])){
    if(key.iso_enter){key.top_w=isoEnterTopWidthU(key);key.bottom_w=isoEnterBottomWidthU(key);key.h=ISO_ENTER_H;delete key.w;delete key.stem_w;delete key.stem_offset}
    delete key._editor_restore_w;delete key._editor_restore_h;
  }
  const error=validateKeyboardEditorData(data);
  if(error){
    if(fromSaveAs)setBackendMessage('layoutSaveAsStatus',error,'error');
    else setConfiguratorStatus(error,'error');
    return;
  }
  if((fromSaveAs||mode==='create')&&!/^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$/.test(String(data.id||''))){if(fromSaveAs)setBackendMessage('layoutSaveAsStatus','ID non valido. Usa lettere, numeri, punto, trattino o underscore.','error');else setConfiguratorStatus('ID della nuova tastiera non valido.','error');return}
  ensureEditorGeometryFits(data);let payload='';try{payload=await encodeLayoutPayload(data)}catch(err){
    const message=String(err?.message||err);
    if(fromSaveAs)setBackendMessage('layoutSaveAsStatus',message,'error');
    else setConfiguratorStatus(message,'error');
    return;
  }
  const requestId=createActionRequestId();setKeyboardEditorBusy(true,fromSaveAs?'Creazione copia e rigenerazione mappa…':(mode==='create'?'Creazione nuova tastiera e rigenerazione mappa…':'Salvataggio layout e rigenerazione mappa…'));
  if(fromSaveAs)setBackendMessage('layoutSaveAsStatus','Salvataggio…','pending');
  window.location.href=actionProtocolUri('layout-save',{request_id:requestId,mode,source_id:keyboardEditorCreateMode?'':keyboardEditorOriginal.id,payload});
  waitForActionBackend(requestId,ack=>{
    if(!ack?.ok){
      setKeyboardEditorBusy(false);
      setConfiguratorStatus(ack?.message||'Salvataggio non confermato.','error');
      if(fromSaveAs)setBackendMessage('layoutSaveAsStatus',ack?.message||'Salvataggio non confermato.','error');
      if(ack?.refresh)setTimeout(()=>window.location.reload(),650);
      return
    }
    setConfiguratorStatus(`✓ ${ack.message||'Layout salvato.'}`,'success');if(fromSaveAs)setBackendMessage('layoutSaveAsStatus','✓ Layout creato.','success');setTimeout(()=>window.location.reload(),500);
  });
}
function bindEditorField(id,handler){document.getElementById(id).addEventListener('change',e=>handler(e.target))}
function enforceSingleProfileCharacterInput(el){
  const value=String(el?.value??'');
  const parts=profileCharacterSegments(value);
  if(parts.length<=1)return;
  el.value=parts[0]??'';
  setConfiguratorStatus(t('ui.notice.0cac700457'),'error');
}

function blurActiveKeyboardEditorField(){
  const active=document.activeElement;
  const configurator=document.getElementById('layoutConfigurator');
  if(!active||!configurator?.contains(active))return;
  if(['INPUT','TEXTAREA','SELECT'].includes(active.tagName)||active.isContentEditable)active.blur();
}
function initKeyboardConfigurator(){
  populateAhkInputSuggestions();
  document.getElementById('deviceSettingsButton').addEventListener('click',()=>ensureHardwareFresh(currentDeviceKind(),'configurator'));
  document.getElementById('configuratorBack').addEventListener('click',requestCloseKeyboardConfigurator);
  document.getElementById('configuratorUndo').addEventListener('click',keyboardEditorUndoAction);document.getElementById('configuratorRedo').addEventListener('click',keyboardEditorRedoAction);document.getElementById('configuratorAddKey').addEventListener('click',addKeyboardEditorKey);document.getElementById('configuratorDuplicateKey').addEventListener('click',duplicateKeyboardEditorKey);document.getElementById('configuratorDeleteKey').addEventListener('click',deleteKeyboardEditorKey);document.getElementById('configuratorSave').addEventListener('click',()=>saveKeyboardLayout('save'));document.getElementById('configuratorSaveAs').addEventListener('click',openLayoutSaveAsModal);document.getElementById('configuratorNewFromTemplate').addEventListener('click',openLayoutTemplateModal);document.getElementById('configuratorDeleteLayout').addEventListener('click',openLayoutDeleteModal);
  bindEditorField('cfgLayoutName',el=>mutateKeyboardLayout(()=>keyboardEditorState.name=el.value.trim()));
  bindEditorField('cfgInputProfile',el=>{mutateKeyboardLayout(()=>{if(el.value){keyboardEditorState.input_profile=el.value;delete keyboardEditorState.input_profile_mode;delete keyboardEditorState.input_overrides}else{delete keyboardEditorState.input_profile;delete keyboardEditorState.input_profile_mode;delete keyboardEditorState.input_overrides}});el.blur();populateInputProfileSelect()});
  document.getElementById('cfgCreateCustomProfile').addEventListener('click',createCustomInputProfile);
  document.getElementById('cfgResetCustomProfile').addEventListener('click',openInputProfileResetModal);
  document.getElementById('inputProfileResetClose').addEventListener('click',closeInputProfileResetModal);
  document.getElementById('inputProfileResetCancel').addEventListener('click',closeInputProfileResetModal);
  document.getElementById('inputProfileResetConfirm').addEventListener('click',confirmResetCustomInputProfile);
  document.getElementById('inputProfileResetModal').addEventListener('click',e=>{if(e.target.id==='inputProfileResetModal')closeInputProfileResetModal()});
  for(const id of ['cfgCustomBase','cfgCustomShift','cfgCustomAltGr','cfgCustomShiftAltGr'])document.getElementById(id).addEventListener('input',e=>enforceSingleProfileCharacterInput(e.target));
  bindEditorField('cfgCustomBase',el=>setSelectedCustomProfileLayer('base',el.value));
  bindEditorField('cfgCustomShift',el=>setSelectedCustomProfileLayer('shift',el.value));
  bindEditorField('cfgCustomAltGr',el=>setSelectedCustomProfileLayer('altgr',el.value));
  bindEditorField('cfgCustomShiftAltGr',el=>setSelectedCustomProfileLayer('shift_altgr',el.value));
  document.getElementById('cfgResetCustomKey').addEventListener('click',resetSelectedCustomProfileKey);
  for(const [fieldId,field] of [['cfgKeyId','id'],['cfgKeyPhysicalId','physical_id']]){
    bindEditorField(fieldId,el=>{
      const key=editorSelectedKey();if(!key||!key._editor_draft){syncKeyboardEditorInspector();return}
      const error=editorIdentityError(keyboardEditorState.keys,key,field,el.value);
      if(error){setConfiguratorStatus(error,'error');el.value=String(key[field]||'');return}
      mutateSelectedEditorKey(k=>keyboardDraftSetIdentity(k,field,el.value));
    });
  }
  bindEditorField('cfgKeyLabel',el=>mutateSelectedEditorKey(k=>{k.label=el.value;keyboardDraftRekey(k)}));bindEditorField('cfgKeyInput',el=>mutateSelectedEditorKey(k=>{if(k.configurable!==false)k.input=el.value.trim()}));bindEditorField('cfgKeySecondary',el=>mutateSelectedEditorKey(k=>{if(el.value)k.secondary_label=el.value;else delete k.secondary_label}));
  for(const [id,field] of [['cfgKeyX','x'],['cfgKeyY','y'],['cfgKeyW','w'],['cfgKeyH','h']])bindEditorField(id,el=>{const v=Number(el.value);if(!Number.isFinite(v)||(field==='w'||field==='h')&&v<=0){syncKeyboardEditorInspector();return}mutateSelectedEditorKey(k=>{if(k.iso_enter&&(field==='w'||field==='h'))return;k[field]=v;clampKeyboardEditorKey(k)})});
  bindEditorField('cfgKeyDisplayName',el=>mutateSelectedEditorKey(k=>{if(el.value)k.display_name=el.value;else delete k.display_name}));
  bindEditorField('cfgKeyFirmwareNote',el=>mutateSelectedEditorKey(k=>{if(el.value)k.firmware_note=el.value;else delete k.firmware_note}));
  document.getElementById('cfgKeyConfigurable').addEventListener('change',e=>mutateSelectedEditorKey(k=>{if(e.target.checked)k.configurable=false;else delete k.configurable}));
  document.getElementById('cfgKeyConfigurable').addEventListener('change',e=>{const box=document.getElementById('editorFirmwareNoteField'); if(box)box.style.display=e.target.checked?'':'none';});
  bindEditorField('cfgIsoTopW',el=>mutateSelectedEditorKey(k=>{k.top_w=Number(el.value);clampKeyboardEditorKey(k)}));
  bindEditorField('cfgIsoBottomW',el=>mutateSelectedEditorKey(k=>{k.bottom_w=Number(el.value);clampKeyboardEditorKey(k)}));
  document.getElementById('cfgKeyIsoEnter').addEventListener('change',e=>mutateSelectedEditorKey(k=>{
    if(e.target.checked){
      if(!k.iso_enter){
        const prevW=Number(k.w??1),prevH=Number(k.h??1);
        k._editor_restore_w=Number.isFinite(prevW)&&prevW>0?prevW:1;
        k._editor_restore_h=Number.isFinite(prevH)&&prevH>0?prevH:1;
      }
      k.iso_enter=true;
      k.top_w=ISO_ENTER_DEFAULT_TOP_W;
      k.bottom_w=ISO_ENTER_DEFAULT_BOTTOM_W;
      k.h=ISO_ENTER_H;
      delete k.w;delete k.stem_w;delete k.stem_offset;
    }else{
      const restoreW=Number(k._editor_restore_w),restoreH=Number(k._editor_restore_h);
      delete k.iso_enter;delete k.top_w;delete k.bottom_w;delete k.stem_w;delete k.stem_offset;
      k.w=Number.isFinite(restoreW)&&restoreW>0?restoreW:1;
      k.h=Number.isFinite(restoreH)&&restoreH>0?restoreH:1;
      delete k._editor_restore_w;delete k._editor_restore_h;
    }
    clampKeyboardEditorKey(k);
  }));
  document.getElementById('keyboardEditorSvg').addEventListener('pointerdown',startKeyboardEditorMarquee);
  window.addEventListener('pointermove',moveKeyboardEditorPointer);window.addEventListener('pointerup',endKeyboardEditorPointer);
  document.getElementById('configuratorHelp').addEventListener('click',openKeyboardShortcutsModal);document.getElementById('keyboardShortcutsClose').addEventListener('click',closeKeyboardShortcutsModal);document.getElementById('keyboardShortcutsDone').addEventListener('click',closeKeyboardShortcutsModal);document.getElementById('keyboardShortcutsModal').addEventListener('click',e=>{if(e.target.id==='keyboardShortcutsModal')closeKeyboardShortcutsModal()});
  document.getElementById('layoutTemplateClose').addEventListener('click',()=>closeLayoutTemplateModal());document.getElementById('layoutTemplateCancel').addEventListener('click',()=>closeLayoutTemplateModal());document.getElementById('layoutTemplateCustomize').addEventListener('click',customizeKeyboardTemplateBeforeSave);document.getElementById('layoutTemplateCreate').addEventListener('click',createKeyboardFromTemplate);document.getElementById('layoutTemplateModal').addEventListener('click',e=>{if(e.target.id==='layoutTemplateModal')closeLayoutTemplateModal()});document.getElementById('layoutTemplateSelect').addEventListener('change',()=>updateLayoutTemplateMeta(true));
  document.getElementById('layoutSaveAsClose').addEventListener('click',closeLayoutSaveAsModal);document.getElementById('layoutSaveAsCancel').addEventListener('click',closeLayoutSaveAsModal);document.getElementById('layoutSaveAsConfirm').addEventListener('click',()=>saveKeyboardLayout('save-as',document.getElementById('layoutSaveAsId').value.trim(),document.getElementById('layoutSaveAsName').value.trim()));
  document.getElementById('layoutSaveAsModal').addEventListener('click',e=>{if(e.target===document.getElementById('layoutSaveAsModal'))closeLayoutSaveAsModal()});
  document.getElementById('layoutDiscardClose').addEventListener('click',closeLayoutDiscardModal);document.getElementById('layoutDiscardCancel').addEventListener('click',closeLayoutDiscardModal);document.getElementById('layoutDiscardConfirm').addEventListener('click',confirmLayoutDiscard);
  document.getElementById('layoutDeleteClose').addEventListener('click',closeLayoutDeleteModal);document.getElementById('layoutDeleteCancel').addEventListener('click',closeLayoutDeleteModal);document.getElementById('layoutDeleteConfirm').addEventListener('click',deleteCurrentKeyboardLayout);document.getElementById('layoutDeleteModal').addEventListener('click',e=>{if(e.target.id==='layoutDeleteModal')closeLayoutDeleteModal()});
  document.addEventListener('keydown',e=>{
    const open=document.getElementById('layoutConfigurator').classList.contains('on');if(!open)return;
    if(document.getElementById('keyboardShortcutsModal').classList.contains('on')){if(e.key==='Escape'){e.preventDefault();closeKeyboardShortcutsModal()}return}
    if(document.getElementById('layoutSaveAsModal').classList.contains('on')){if(e.key==='Escape'){e.preventDefault();e.stopImmediatePropagation();closeLayoutSaveAsModal()}return}
    if(document.getElementById('layoutTemplateModal').classList.contains('on')){if(e.key==='Escape'){e.preventDefault();closeLayoutTemplateModal()}return}
    if(document.getElementById('inputProfileResetModal').classList.contains('on')){if(e.key==='Escape'){e.preventDefault();closeInputProfileResetModal()}return}
    const typing=['INPUT','TEXTAREA','SELECT'].includes(document.activeElement?.tagName),mod=e.ctrlKey||e.metaKey,key=e.key.toLowerCase();
    if(mod&&key==='z'){e.preventDefault();e.shiftKey?keyboardEditorRedoAction():keyboardEditorUndoAction();return}
    if(mod&&key==='y'){e.preventDefault();keyboardEditorRedoAction();return}
    if(mod&&key==='s'){e.preventDefault();saveKeyboardLayout('save');return}
    if(!typing&&mod&&key==='c'){e.preventDefault();copyKeyboardEditorKey();return}
    if(!typing&&mod&&key==='v'){e.preventDefault();pasteKeyboardEditorKey();return}
    if(!typing&&mod&&key==='d'){e.preventDefault();duplicateKeyboardEditorKey();return}
    if(!typing&&e.key==='Delete'){e.preventDefault();deleteKeyboardEditorKey();return}
    if(!typing&&['ArrowLeft','ArrowRight','ArrowUp','ArrowDown'].includes(e.key)){
      e.preventDefault();const amount=e.shiftKey?1:keyboardEditorSnap(),dx=e.key==='ArrowLeft'?-1:e.key==='ArrowRight'?1:0,dy=e.key==='ArrowUp'?-1:e.key==='ArrowDown'?1:0;nudgeKeyboardEditorKey(dx,dy,amount);return
    }
    if(e.key==='Escape'&&!typing){e.preventDefault();requestCloseKeyboardConfigurator()}
  });
}

function closeContextModal(){
/* MAP_VARIANT_MANAGED */  window.__AHKMAP_CONTEXT_SCROLL_LOCK__(false);
/* MAP_VARIANT_STANDALONE  MAP_VARIANT_END */  const modal=document.getElementById('contextModal');
  modal.classList.remove('on');modal.setAttribute('aria-hidden','true');
  selectedContextApp=null;
  if(hotkeyContextPicking){
    hotkeyContextPicking=false;
    modal.classList.remove('hotkeyContextPicking');
    document.getElementById('hotkeyContextReuse').hidden=true;
    document.getElementById('hotkeyContextAppsHeading').hidden=true;
    document.getElementById('hotkeyContextPickerActions').hidden=true;
    document.getElementById('contextNameWrap').hidden=false;
    document.getElementById('contextModalTitle').textContent=t('ui.context.modal_title');
    document.getElementById('createContextButton').textContent=t('ui.context.create');
    document.getElementById('addHotkeyModal').inert=false;
    refreshHotkeyContextInfo(hotkeyTargetContext);
    document.getElementById(document.getElementById('addHotkeyFile').value==='__new__'?'addHotkeyNewContext':'addHotkeyContext').focus();
  }
}

function setContextAppsBusy(busy,message=''){
  document.getElementById('refreshContextApps').disabled=busy;
  document.getElementById('contextAppSearch').disabled=busy;
  setBackendMessage('contextAppsStatus',message,busy?'pending':'');
}

function contextExistingFiles(app){
  return Array.isArray(app?.existing_files)?app.existing_files:[];
}

function renderContextSelection(){
  const panel=document.getElementById('contextSelectionPanel');
  const duplicateArea=document.getElementById('contextDuplicateArea');
  const createButton=document.getElementById('createContextButton');
  duplicateArea.innerHTML='';
  setBackendMessage('newContextStatus','');

  if(hotkeyContextPicking){
    panel.classList.add('hidden');
    return;
  }
  if(!selectedContextApp){
    panel.classList.add('hidden');
    return;
  }

  panel.classList.remove('hidden');
  document.getElementById('contextName').value=selectedContextApp.suggested_name||selectedContextApp.name||'';
  document.getElementById('contextExe').value=selectedContextApp.exe||'';

  const existing=contextExistingFiles(selectedContextApp);
  createButton.disabled=existing.length>0;

  if(existing.length){
    const box=document.createElement('div');
    box.className='contextDuplicate';
    box.textContent=existing.length===1
      ? `Esiste già un contesto compatibile: ${existing[0]}`
      : `Esistono già ${existing.length} file compatibili con questo contesto.`;
    duplicateArea.appendChild(box);

    const actions=document.createElement('div');
    actions.className='contextExistingActions';
    for(const file of existing){
      const button=document.createElement('button');
      button.type='button';
      button.className='secondaryButton';
      button.textContent=existing.length===1?'Apri file esistente':`Apri ${file.split('/').at(-1)}`;
      button.addEventListener('click',()=>{
        window.location.href=`autohotkey-map://open?file=${encodeURIComponent(file)}&line=1`;
      });
      actions.appendChild(button);
    }
    duplicateArea.appendChild(actions);
  }
}

function selectContextApp(app){
  selectedContextApp=app;
  document.querySelectorAll('.contextAppItem').forEach(el=>{
    el.classList.toggle('selected',el.dataset.exe===String(app.exe||'').toLowerCase());
  });
  renderContextSelection();
}

function renderContextApps(){
  const host=document.getElementById('contextAppList');
  const q=document.getElementById('contextAppSearch').value.trim().toLowerCase();
  const apps=contextAppsState.filter(app=>{
    const hay=[app.name,app.exe,...(app.titles||[])].join(' ').toLowerCase();
    return !q||hay.includes(q);
  });
  host.innerHTML='';

  if(!apps.length){
    host.innerHTML='<div class="contextAppEmpty">Nessuna applicazione aperta corrisponde alla ricerca.</div>';
    return;
  }

  for(const app of apps){
    const button=document.createElement('button');
    button.type='button';
    button.className='contextAppItem';
    button.dataset.exe=String(app.exe||'').toLowerCase();
    if(selectedContextApp&&button.dataset.exe===String(selectedContextApp.exe||'').toLowerCase())button.classList.add('selected');

    const name=document.createElement('div');
    name.className='contextAppName';
    name.textContent=app.name||app.exe;
    button.appendChild(name);

    const meta=document.createElement('div');
    meta.className='contextAppMeta';
    meta.textContent=app.exe||'';
    button.appendChild(meta);

    const firstTitle=(app.titles||[])[0];
    if(firstTitle){
      const title=document.createElement('div');
      title.className='contextAppTitle';
      title.textContent=firstTitle;
      title.title=firstTitle;
      button.appendChild(title);
    }

    button.addEventListener('click',()=>selectContextApp(app));
    host.appendChild(button);
  }
}

function loadContextApps(){
  const requestId=createActionRequestId();
  selectedContextApp=null;
  contextAppsState=[];
  document.getElementById('contextSelectionPanel').classList.add('hidden');
  document.getElementById('contextAppList').innerHTML='<div class="contextAppEmpty">Lettura applicazioni aperte…</div>';
  setContextAppsBusy(true,'Lettura delle finestre aperte…');
  window.location.href=actionProtocolUri('context-apps',{request_id:requestId});
  waitForActionBackend(requestId,ack=>{
    if(!ack?.ok){
      setContextAppsBusy(false,ack?.message||'Impossibile leggere le applicazioni aperte.');
      document.getElementById('contextAppList').innerHTML='<div class="contextAppEmpty">Elenco non disponibile.</div>';
      return;
    }
    contextAppsState=Array.isArray(ack.apps)?ack.apps:[];
    setContextAppsBusy(false,'');
    renderContextApps();
  });
}

function openContextModal(){
/* MAP_VARIANT_MANAGED */  window.__AHKMAP_CONTEXT_SCROLL_LOCK__(true);
/* MAP_VARIANT_STANDALONE  MAP_VARIANT_END */  document.getElementById('contextAppSearch').value='';
  setBackendMessage('contextAppsStatus','');
  setBackendMessage('newContextStatus','');
  const modal=document.getElementById('contextModal');
  modal.classList.add('on');modal.setAttribute('aria-hidden','false');
  loadContextApps();
  setTimeout(()=>document.getElementById('contextAppSearch').focus(),0);
}

function createContextFile(){
  if(!selectedContextApp)return;
  if(hotkeyContextPicking){
    const exe=selectedContextApp.exe;
    if(typeof exe!=='string'||!/^[A-Za-z0-9][A-Za-z0-9 ._()+-]{0,125}\.exe$/i.test(exe))return;
    hotkeyPendingApp=exe;
    hotkeyTargetContext=DATA.hotkey_context_exes?.[exe.toLowerCase()]||'@app:'+exe;
    closeContextModal();
    refreshHotkeyContextInfo(hotkeyTargetContext);
    return;
  }
  const name=document.getElementById('contextName').value.trim();
  const exe=selectedContextApp.exe||'';
  if(!name){setBackendMessage('newContextStatus','Inserisci il nome del contesto.','error');return}
  if(/[\/:*?"<>|]/.test(name)){
    setBackendMessage('newContextStatus',t('ui.notice.d03a7793f9'),'error');return;
  }

  const requestId=createActionRequestId();
  const createButton=document.getElementById('createContextButton');
  createButton.disabled=true;
  createButton.textContent='Creazione…';
  setBackendMessage('newContextStatus','Creazione file, #Include e rigenerazione mappa…','pending');
  window.location.href=actionProtocolUri('new-context',{request_id:requestId,exe,name});
  waitForActionBackend(requestId,ack=>{
    createButton.textContent='Crea e apri';
    if(!ack?.ok){
      if(ack?.existing&&Array.isArray(ack.existing_files)){
        selectedContextApp={...selectedContextApp,existing_files:ack.existing_files};
        renderContextSelection();
      }
      createButton.disabled=contextExistingFiles(selectedContextApp).length>0;
      setBackendMessage('newContextStatus',ack?.message||'Creazione non confermata.','error');
      return;
    }
    setBackendMessage('newContextStatus',`✓ ${ack.message||'Contesto creato.'}`,'success');
    setTimeout(()=>window.location.reload(),550);
  });
}

function projectAhkFiles(){
  return (DATA.files||[])
    .map(f=>String(f).replace(/\\/g,'/'))
    .filter(f=>{
      if(!f.toLowerCase().endsWith('.ahk'))return false;
      // Resources contains independent/black-box utilities, not runtime AHK sources.
      // Keep legacy Assets excluded for compatibility with older snapshots.
      if(/(^|\/)(?:assets?|resources)(\/|$)/i.test(f))return false;
      return true;
    })
    .sort((a,b)=>a.localeCompare(b,'it',{sensitivity:'base'}));
}

function buildProjectTree(files){
  const root={dirs:new Map(),files:[]};
  for(const file of files){
    const parts=file.split('/').filter(Boolean);
    let node=root;
    for(let i=0;i<parts.length-1;i++){
      const part=parts[i];
      if(!node.dirs.has(part))node.dirs.set(part,{dirs:new Map(),files:[]});
      node=node.dirs.get(part);
    }
    node.files.push({name:parts.at(-1),path:file});
  }
  return root;
}

function appendProjectTreeNode(container,node){
  const files=[...node.files].sort((a,b)=>a.name.localeCompare(b.name,'it',{sensitivity:'base'}));
  for(const file of files){
    const button=document.createElement('button');
    button.type='button';
    button.className='treeFileButton';
    button.textContent=file.name;
    button.title=file.path;
    button.addEventListener('click',()=>{
      window.location.href=`autohotkey-map://open?file=${encodeURIComponent(file.path)}&line=1`;
    });
    container.appendChild(button);
  }

  const dirs=[...node.dirs.entries()].sort((a,b)=>a[0].localeCompare(b[0],'it',{sensitivity:'base'}));
  for(const [name,child] of dirs){
    const details=document.createElement('details');
    details.className='treeDir';
    details.open=true;
    const summary=document.createElement('summary');
    summary.textContent=name;
    details.appendChild(summary);
    const children=document.createElement('div');
    children.className='treeChildren';
    appendProjectTreeNode(children,child);
    details.appendChild(children);
    container.appendChild(details);
  }
}

function renderProjectFileTree(){
  const host=document.getElementById('projectFileTree');
  const q=document.getElementById('projectFileSearch').value.trim().toLowerCase();
  const files=projectAhkFiles().filter(f=>!q||f.toLowerCase().includes(q));
  host.innerHTML='';
  if(!files.length){
    host.innerHTML='<div class="projectTreeEmpty">Nessun file .ahk corrisponde alla ricerca.</div>';
    return;
  }
  appendProjectTreeNode(host,buildProjectTree(files));
}

function updateNewAhkIncludeDefault(){
  const folder=document.getElementById('newAhkFolder').value;
  document.getElementById('newAhkInclude').checked=folder!=='AHK/Lib';
}

function setNewAhkBusy(busy,message='',kind=''){
  document.getElementById('newAhkFolder').disabled=busy;
  document.getElementById('newAhkName').disabled=busy;
  document.getElementById('newAhkInclude').disabled=busy;
  document.getElementById('createNewAhk').disabled=busy;
  document.getElementById('cancelNewAhk').disabled=busy;
  document.getElementById('createNewAhk').textContent=busy?'Creazione…':'Crea e apri';
  setBackendMessage('newAhkStatus',message,busy?'pending':kind);
}

function toggleNewAhkPanel(force){
  const panel=document.getElementById('newAhkPanel');
  const show=force===undefined?panel.classList.contains('hidden'):!!force;
  panel.classList.toggle('hidden',!show);
  if(show){
    setBackendMessage('newAhkStatus','');
    setTimeout(()=>document.getElementById('newAhkName').focus(),0);
  }
}

function createNewAhkFile(){
  const folder=document.getElementById('newAhkFolder').value;
  let name=document.getElementById('newAhkName').value.trim();
  const include=document.getElementById('newAhkInclude').checked;
  if(!name){setBackendMessage('newAhkStatus','Inserisci il nome del file.','error');return}
  if(!name.toLowerCase().endsWith('.ahk'))name+='.ahk';
  if(/[\\/:*?"<>|]/.test(name)){
    setBackendMessage('newAhkStatus',t('ui.notice.d03a7793f9'),'error');return;
  }
  const requestId=createActionRequestId();
  setNewAhkBusy(true,'Creazione file, aggiornamento Main e rigenerazione mappa…');
  window.location.href=actionProtocolUri('new-ahk',{
    request_id:requestId,folder,name,include:include?'1':'0'
  });
  waitForActionBackend(requestId,ack=>{
    if(!ack?.ok){setNewAhkBusy(false,ack?.message||'Creazione non confermata.','error');return}
    setNewAhkBusy(false,`✓ ${ack.message||'File creato.'}`,'success');
    setTimeout(()=>window.location.reload(),500);
  });
}

function openProjectFilesModal(){
  document.getElementById('projectFileSearch').value='';
  document.getElementById('newAhkPanel').classList.add('hidden');
  document.getElementById('newAhkName').value='';
  document.getElementById('newAhkFolder').value='AHK/Hotkeys';
  updateNewAhkIncludeDefault();
  setBackendMessage('newAhkStatus','');
  renderProjectFileTree();
  const modal=document.getElementById('projectFilesModal');
  modal.classList.add('on');modal.setAttribute('aria-hidden','false');
  setTimeout(()=>document.getElementById('projectFileSearch').focus(),0);
}

function closeProjectFilesModal(){
  const modal=document.getElementById('projectFilesModal');
  modal.classList.remove('on');modal.setAttribute('aria-hidden','true');
}

function setVersionBusy(busy,message='',kind=''){
  ['versionAhk','versionMap','versionSchema','versionAhkUp','versionMapUp','versionSchemaUp'].forEach(id=>document.getElementById(id).disabled=busy);
  document.getElementById('saveVersions').disabled=busy;
  document.getElementById('versionModalCancel').disabled=busy;
  document.getElementById('versionModalClose').disabled=busy;
  document.getElementById('saveVersions').textContent=busy?'Salvataggio…':'Salva e rigenera';
  setBackendMessage('versionStatus',message,busy?'pending':kind);
}

function incrementVersionField(inputId){
  const input=document.getElementById(inputId);
  const value=input.value.trim();
  if(!/^\d+\.\d+(?:\.\d+)?$/.test(value)){
    setBackendMessage('versionStatus','Usa Major.Minor oppure Major.Minor.Patch prima di incrementare.','error');
    input.focus();
    return;
  }

  const parts=value.split('.').map(Number);
  parts[parts.length-1]+=1;
  input.value=parts.join('.');
  setBackendMessage('versionStatus','');
  input.focus();
  input.select();
}

function incrementSchemaField(){
  const input=document.getElementById('versionSchema');
  const value=input.value.trim();
  if(!/^\d+$/.test(value)||Number(value)<1){
    setBackendMessage('versionStatus','Schema deve essere un intero >= 1 prima di incrementare.','error');
    input.focus();
    return;
  }

  input.value=String(Number(value)+1);
  setBackendMessage('versionStatus','');
  input.focus();
  input.select();
}

function openVersionModal(focusId='versionAhk'){
  document.getElementById('versionAhk').value=DATA.autohotkey_version||'';
  document.getElementById('versionMap').value=DATA.hotkey_map_version||'';
  document.getElementById('versionSchema').value=DATA.schema_version||1;
  setBackendMessage('versionStatus','');
  const modal=document.getElementById('versionModal');
  modal.classList.add('on');modal.setAttribute('aria-hidden','false');
  setTimeout(()=>{
    const target=document.getElementById(focusId)||document.getElementById('versionAhk');
    target.focus();
    target.select();
  },0);
}

function closeVersionModal(){
  const modal=document.getElementById('versionModal');
  modal.classList.remove('on');modal.setAttribute('aria-hidden','true');
}

function saveVersions(){
  const ahk=document.getElementById('versionAhk').value.trim();
  const map=document.getElementById('versionMap').value.trim();
  const schema=Number(document.getElementById('versionSchema').value);
  const versionRe=/^\d+\.\d+(?:\.\d+)?$/;
  if(!versionRe.test(ahk)||!versionRe.test(map)){
    setBackendMessage('versionStatus','Usa Major.Minor oppure Major.Minor.Patch.','error');return;
  }
  if(!Number.isInteger(schema)||schema<1){
    setBackendMessage('versionStatus','Schema deve essere un intero >= 1.','error');return;
  }
  const requestId=createActionRequestId();
  setVersionBusy(true,'Aggiornamento VERSION.ini, backup release precedente e build…');
  window.location.href=actionProtocolUri('version',{
    request_id:requestId,ahk,map,schema
  });
  waitForActionBackend(requestId,ack=>{
    if(!ack?.ok){setVersionBusy(false,ack?.message||'Aggiornamento non confermato.','error');return}
    setVersionBusy(false,`✓ ${ack.message||'Versioni aggiornate.'}`,'success');
    setTimeout(()=>window.location.reload(),550);
  });
}

function hotkeyTargetFiles(){
  return (DATA.files||[])
    .map(f=>String(f).replace(/\\/g,'/'))
    .filter(f=>{
      if(!f.toLowerCase().endsWith('.ahk'))return false;
      if(/^main\.ahk$/i.test(f))return false;
      if(/(^|\/)assets?(\/|$)/i.test(f))return false;
      return /^AHK\/[^/]+\/.+\.ahk$/i.test(f);
    })
    .sort((a,b)=>a.localeCompare(b,'it',{sensitivity:'base'}));
}

const HOTKEY_CREATE_CATEGORIES=['Hotkeys','Apps','Features','Lib'];

function hotkeyCategoryFromSource(source){
  const m=String(source||'').match(/^AHK\/([^/]+)\//i);
  return m?m[1]:'';
}

function populateHotkeyCategorySelect(preferred=''){
  const categorySel=document.getElementById('addHotkeyCategory');
  if(!categorySel)return;

  const previous=preferred||categorySel.value;
  const files=hotkeyTargetFiles();
  const discovered=files.map(f=>f.split('/')[1]).filter(Boolean);
  const categories=[...new Set([...HOTKEY_CREATE_CATEGORIES,...discovered])]
    .sort((a,b)=>a.localeCompare(b,'it',{sensitivity:'base'}));

  categorySel.innerHTML='';

  for(const category of categories){
    const opt=document.createElement('option');
    opt.value=category;
    opt.textContent=category;
    categorySel.appendChild(opt);
  }

  categorySel.value=categories.includes(previous)?previous:categories.includes('Hotkeys')?'Hotkeys':categories[0]||'';
  populateHotkeyFileSelect();
}

function updateHotkeyNewFilePanel(){
  const fileSel=document.getElementById('addHotkeyFile');
  const panel=document.getElementById('addHotkeyNewFilePanel');
  const openButton=document.getElementById('openHotkeyFile');
  const isNew=hotkeyEditorMode==='add'&&fileSel?.value==='__new__';

  const enteringNew=isNew&&panel.classList.contains('hidden');
  panel.classList.toggle('hidden',!isNew);
  document.getElementById('addHotkeyNewFileHeading').classList.toggle('hidden',!isNew);
  openButton.disabled=!fileSel?.value||isNew;

  if(enteringNew){
    const folderSel=document.getElementById('addHotkeyNewFolder');
    folderSel.value='';
    document.getElementById('addHotkeyNewInclude').checked=folderSel.value!=='AHK/Lib';
    setTimeout(()=>document.getElementById('addHotkeyNewName').focus(),0);
  }
}

function populateHotkeyFileSelect(preferred=''){
  const categorySel=document.getElementById('addHotkeyCategory');
  const fileSel=document.getElementById('addHotkeyFile');
  const openButton=document.getElementById('openHotkeyFile');
  if(!categorySel||!fileSel||!openButton)return;

  const category=categorySel.value;
  const previous=preferred||fileSel.value;
  fileSel.innerHTML='';


  if(!category){
    fileSel.disabled=true;
    openButton.disabled=true;
    updateHotkeyNewFilePanel();
    return;
  }

  const prefix=`AHK/${category}/`;
  const files=hotkeyTargetFiles().filter(f=>f.startsWith(prefix));

  for(const file of files){
    const opt=document.createElement('option');
    opt.value=file;
    opt.textContent=file.slice(prefix.length);
    fileSel.appendChild(opt);
  }

  if(hotkeyEditorMode==='add'){
    const sep=document.createElement('option');
    sep.disabled=true;
    sep.textContent='──────────';
    fileSel.appendChild(sep);

    const add=document.createElement('option');
    add.value='__new__';
    add.textContent='+ Nuovo…';
    fileSel.appendChild(add);
  }

  fileSel.disabled=false;
  if(previous&&(files.includes(previous)||(previous==='__new__'&&hotkeyEditorMode==='add')))fileSel.value=previous;
  else fileSel.value=files.find(f=>/^AHK\/Hotkeys\/Global\.ahk$/i.test(f))||files[0]||(hotkeyEditorMode==='add'?'__new__':'');
  openButton.disabled=!fileSel.value||fileSel.value==='__new__';
  updateHotkeyNewFilePanel();
}

function openSelectedHotkeyFile(){
  const file=document.getElementById('addHotkeyFile')?.value||editingHotkeyEntry?.source||'';
  if(!file||file==='__new__')return;
  const line=hotkeyEditorMode==='edit'?(editingHotkeyEntry?.source_start_line||1):1;
  window.location.href=`autohotkey-map://open?file=${encodeURIComponent(file)}&line=${encodeURIComponent(line)}`;
}

function setHotkeyEditorBusy(busy,message='',kind=''){
  hotkeyOperationPending=busy;
  const modal=document.getElementById('addHotkeyModal');
  modal.querySelectorAll('input,select,textarea').forEach(el=>{el.disabled=busy||(
    hotkeyEditorMode==='edit'&&(el.id==='addHotkeyCategory'||el.id==='addHotkeyFile')
  )});
  ['addHotkeyClose','addHotkeyCancel','copyHotkeySnippet','saveHotkeyEditor'].forEach(id=>{
    const el=document.getElementById(id);if(el)el.disabled=busy;
  });
  document.getElementById('openHotkeyFile').disabled=busy||!(document.getElementById('addHotkeyFile').value||editingHotkeyEntry?.source)||document.getElementById('addHotkeyFile').value==='__new__';
  const save=document.getElementById('saveHotkeyEditor');
  save.textContent=busy?t('ui.hotkey.saving'):(hotkeyEditorMode==='edit'?t('ui.details.save_changes'):t('ui.add_hotkey'));
  setBackendMessage('addHotkeyStatus',message,busy?'pending':kind);
}

function resetHotkeyEditorTargetUi(){
  document.getElementById('addHotkeyNewFilePanel').classList.add('hidden');
  document.getElementById('addHotkeyNewFileHeading').classList.add('hidden');
  const contextWrap=document.getElementById('addHotkeyContextWrap');
  document.getElementById('addHotkeyContextHome').after(contextWrap);
  document.getElementById('addHotkeyDestinationRow').after(document.getElementById('addHotkeyContextHint'));
  document.getElementById('addHotkeyContextInfo').hidden=hotkeyEditorMode==='add';
  document.getElementById('addHotkeyContextHint').hidden=hotkeyEditorMode==='edit';
  document.getElementById('addHotkeyNewName').value='';
  document.getElementById('addHotkeyNewFolder').value='AHK/Hotkeys';
  document.getElementById('addHotkeyNewInclude').checked=true;
}

function reloadMapAfterHotkeyChange(){
  const context=contextSel.value;
  const tab=currentMapTab;
  try{
    sessionStorage.setItem('ahkmap_hotkey_view_context',context);
    sessionStorage.setItem('ahkmap_hotkey_view_tab',tab);
    sessionStorage.setItem('ahkmap_hotkey_view_modifiers',JSON.stringify([...activeModifiers]));
    sessionStorage.setItem('ahkmap_hotkey_view_all_layers',String(allLayersToggle.checked));
  }catch(_){
    // Keep context AND tab when file:// session storage is unavailable.
    window.location.hash='ahkmap-view-state='+encodeURIComponent(JSON.stringify({context,tab,modifiers:[...activeModifiers],allLayers:allLayersToggle.checked}));
  }
  window.location.reload();
}

function openHotkeyContextNotice(){
  const modal=document.getElementById('hotkeyContextNoticeModal');
  modal.classList.add('on');modal.setAttribute('aria-hidden','false');
  document.getElementById('hotkeyContextNoticeOk').focus();
}
function closeHotkeyContextNotice(){
  const modal=document.getElementById('hotkeyContextNoticeModal');
  modal.classList.remove('on');modal.setAttribute('aria-hidden','true');
  document.getElementById('addHotkeyCurrentButton')?.focus();
}
function addHotkeyCustomBlockReason(){
  if(![...activeModifiers].some(visualLayerForInput))return '';
  return activeModifiers.size!==1?'ui.details.multi_custom_trigger_tooltip':'';
}
function setAddHotkeyBlockHint(button,reason){
  const hint=reason?t(reason):'';
  button.title=hint;
  const wrap=button.closest('.detailActionWrap');
  if(!wrap)return;
  if(hint){wrap.title=hint;wrap.tabIndex=0;wrap.setAttribute('aria-label',hint);}
  else{wrap.removeAttribute('title');wrap.removeAttribute('tabindex');wrap.removeAttribute('aria-label');}
}
function openAddHotkeyModal(key){
  if(addHotkeyCustomBlockReason())return;
  if(/* MAP_VARIANT_MANAGED */(allLayersToggle.checked&&activeModifiers.size)/* MAP_VARIANT_STANDALONE allLayersToggle.checked MAP_VARIANT_END */||hotkeyOperationPending)return;
  const initialContext=contextSel.value==='*'?'Global':contextSel.value;

  hotkeyEditorMode='add';
  editingHotkeyEntry=null;
  pendingDeleteHotkey=null;
  hotkeyTargetContext='';
  hotkeyPendingApp=null;
  selectedKey=key;
  document.getElementById('addHotkeyContextWrap').classList.add('hidden');
  document.getElementById('addHotkeyTitle').textContent=t('ui.details.new_hotkey');
  document.getElementById('addHotkeyCombo').textContent=currentComboDisplay(key);
  document.getElementById('addHotkeyNameWrap').style.display='';
  document.getElementById('addHotkeyName').value='';
  document.getElementById('addHotkeyCode').value=buildHotkeySnippet(key);
  document.getElementById('addHotkeyCodeHint').textContent=t('ui.hotkey.new_hint');
  resetHotkeyEditorTargetUi();
  const preferred=preferredHotkeyFileForContext(initialContext);
  populateHotkeyCategorySelect(preferred?hotkeyCategoryFromSource(preferred):initialContext==='Global'?'Hotkeys':'Apps');
  if(preferred){
    populateHotkeyFileSelect(preferred);
    document.getElementById('addHotkeyFile').value=preferred;
  }
  refreshHotkeyContextInfo(initialContext);
  setBackendMessage('addHotkeyStatus','');
  setHotkeyEditorBusy(false);

  const modal=document.getElementById('addHotkeyModal');
  modal.classList.add('on');
  modal.setAttribute('aria-hidden','false');
  setTimeout(()=>document.getElementById('addHotkeyName').focus(),0);
}

function openEditHotkeyModal(entry){
  if(hotkeyOperationPending||!entry||entry.edit_mode!=='static_block')return;

  hotkeyEditorMode='edit';
  editingHotkeyEntry={...entry};
  pendingDeleteHotkey=null;
  document.getElementById('addHotkeyContextWrap').classList.add('hidden');
  document.getElementById('addHotkeyContextInfo').textContent=t('ui.details.source_context',{context:entry.context});

  document.getElementById('addHotkeyTitle').textContent=t('ui.details.edit_hotkey');
  document.getElementById('addHotkeyCombo').textContent=`${formatEntryCombo(entry)} · ${entry.source}:${entry.source_start_line}`;
  const editable=hotkeyEditableDescription(entry);
  document.getElementById('addHotkeyNameWrap').style.display='';
  document.getElementById('addHotkeyName').value=editable.name;
  document.getElementById('addHotkeyCode').value=editable.code;
  document.getElementById('addHotkeyCodeHint').textContent=t('ui.details.edit_code_hint');
  resetHotkeyEditorTargetUi();

  const category=hotkeyCategoryFromSource(entry.source);
  populateHotkeyCategorySelect(category);
  if(category){
    document.getElementById('addHotkeyCategory').value=category;
    populateHotkeyFileSelect(entry.source);
    document.getElementById('addHotkeyFile').value=entry.source;
  }
  document.getElementById('addHotkeyCategory').disabled=true;
  document.getElementById('addHotkeyFile').disabled=true;
  document.getElementById('openHotkeyFile').disabled=false;
  setBackendMessage('addHotkeyStatus','');
  setHotkeyEditorBusy(false);

  const modal=document.getElementById('addHotkeyModal');
  modal.classList.add('on');
  modal.setAttribute('aria-hidden','false');
  setTimeout(()=>document.getElementById('addHotkeyCode').focus(),0);
}

function closeAddHotkeyModal(force=false){
  if(hotkeyOperationPending&&!force)return;
  const modal=document.getElementById('addHotkeyModal');
  modal.classList.remove('on');
  modal.setAttribute('aria-hidden','true');
  editingHotkeyEntry=null;
  hotkeyEditorMode='add';
  setBackendMessage('addHotkeyStatus','');
}

async function copyHotkeySnippet(){
  const value=document.getElementById('addHotkeyCode').value;
  let copied=false;
  try{
    if(navigator.clipboard?.writeText){
      await navigator.clipboard.writeText(value);
      copied=true;
    }
  }catch(_){}
  if(!copied){
    const ta=document.createElement('textarea');
    ta.value=value;ta.style.position='fixed';ta.style.opacity='0';
    document.body.appendChild(ta);ta.focus();ta.select();
    try{copied=document.execCommand('copy')}catch(_){}
    ta.remove();
  }
  const btn=document.getElementById('copyHotkeySnippet');
  const old=btn.textContent;
  btn.textContent=copied?'Copiato ✓':'Copia non riuscita';
  setTimeout(()=>btn.textContent=old,1300);
}

async function saveHotkeyEditor(){
  if(hotkeyOperationPending||hotkeyContextPicking)return;
  const code=document.getElementById('addHotkeyCode').value.replace(/\r\n/g,'\n').replace(/\r/g,'\n');
  if(!code.trim()){setBackendMessage('addHotkeyStatus','Inserisci il codice AHK.','error');return}
  if(code.length>20000){setBackendMessage('addHotkeyStatus','Blocco troppo lungo per l’editor rapido (max 20.000 caratteri).','error');return}

  let payload='';
  try{payload=await encodeTextPayload(code)}
  catch(err){setBackendMessage('addHotkeyStatus',String(err?.message||err),'error');return}

  const params={
    request_id:createActionRequestId(),
    op:hotkeyEditorMode,
    payload,
    action_name:document.getElementById('addHotkeyName').value.trim()
  };

  if(hotkeyEditorMode==='edit'){
    const e=editingHotkeyEntry;
    if(!e||!e.source_hash){setBackendMessage('addHotkeyStatus','Metadati sorgente mancanti. Rigenera la Map.','error');return}
    Object.assign(params,{
      file:e.source,
      start_line:e.source_start_line,
      end_line:e.source_end_line,
      source_hash:e.source_hash,
      source_file_hash:e.source_file_hash
    });
  }else{
    const fileSel=document.getElementById('addHotkeyFile');
    params.context=hotkeyTargetContext;
    if(!params.context||!hotkeyContextAllowed(fileSel.value,params.context)){
      setBackendMessage('addHotkeyStatus','Destinazione non determinata: scegli un file e, se richiesto, il suo contesto.','error');return;
    }
    if(!fileSel.value){setBackendMessage('addHotkeyStatus','Scegli un file AHK o + Nuovo…','error');return}
    if(fileSel.value==='__new__'){
      let name=document.getElementById('addHotkeyNewName').value.trim();
      const folder=document.getElementById('addHotkeyNewFolder').value;
      if(!name){setBackendMessage('addHotkeyStatus','Inserisci il nome del nuovo file.','error');return}
      if(!name.toLowerCase().endsWith('.ahk'))name+='.ahk';
      if(/[\\/:*?"<>|]/.test(name)){setBackendMessage('addHotkeyStatus','Nome file non valido.','error');return}
      Object.assign(params,{
        op:'add-new',
        main_source_hash:DATA.main_source_hash||'',
        folder,
        name,
        include:document.getElementById('addHotkeyNewInclude').checked?'1':'0'
      });
    }else{
      params.file=fileSel.value;
      params.source_file_hash=DATA.source_file_hashes?.[fileSel.value]||'';
    }
  }

  setHotkeyEditorBusy(true,hotkeyEditorMode==='edit'?'Verifica sorgente, salvataggio e rebuild…':'Scrittura hotkey e rebuild…');
  window.location.href=actionProtocolUri('hotkey',params);
  waitForActionBackend(params.request_id,ack=>{
    if(!ack?.ok){
      setHotkeyEditorBusy(false);
      setBackendMessage('addHotkeyStatus',ack?.message||'Operazione non confermata.','error');
      return;
    }
    setHotkeyEditorBusy(false,`✓ ${ack.message||'Hotkey salvata.'}`,'success');
    setTimeout(reloadMapAfterHotkeyChange,420);
  });
}

function openHotkeyDeleteModal(entry){
  if(hotkeyOperationPending||!entry||entry.edit_mode!=='static_block')return;
  pendingDeleteHotkey={...entry};
  document.getElementById('hotkeyDeleteMessage').textContent=
    `Eliminare ${formatEntryCombo(entry)} da ${entry.source}:${entry.source_start_line}-${entry.source_end_line}?`;
  setBackendMessage('hotkeyDeleteStatus','');
  const modal=document.getElementById('hotkeyDeleteModal');
  modal.classList.add('on');modal.setAttribute('aria-hidden','false');
}

function closeHotkeyDeleteModal(force=false){
  if(hotkeyOperationPending&&!force)return;
  const modal=document.getElementById('hotkeyDeleteModal');
  modal.classList.remove('on');modal.setAttribute('aria-hidden','true');
  pendingDeleteHotkey=null;
  setBackendMessage('hotkeyDeleteStatus','');
}

function setHotkeyDeleteBusy(busy,message=''){
  hotkeyOperationPending=busy;
  ['hotkeyDeleteConfirm','hotkeyDeleteCancel','hotkeyDeleteClose'].forEach(id=>document.getElementById(id).disabled=busy);
  document.getElementById('hotkeyDeleteConfirm').textContent=busy?'Eliminazione…':'Elimina';
  setBackendMessage('hotkeyDeleteStatus',message,busy?'pending':'');
}

function confirmHotkeyDelete(){
  const e=pendingDeleteHotkey;
  if(hotkeyOperationPending||!e)return;
  const requestId=createActionRequestId();
  setHotkeyDeleteBusy(true,'Verifica sorgente, eliminazione e rebuild…');
  window.location.href=actionProtocolUri('hotkey',{
    request_id:requestId,
    op:'delete',
    file:e.source,
    start_line:e.source_start_line,
    end_line:e.source_end_line,
    source_hash:e.source_hash,
    source_file_hash:e.source_file_hash
  });
  waitForActionBackend(requestId,ack=>{
    if(!ack?.ok){
      setHotkeyDeleteBusy(false);
      setBackendMessage('hotkeyDeleteStatus',ack?.message||'Eliminazione non confermata.','error');
      return;
    }
    setHotkeyDeleteBusy(false);
    setBackendMessage('hotkeyDeleteStatus',`✓ ${ack.message||'Hotkey eliminata.'}`,'success');
    setTimeout(reloadMapAfterHotkeyChange,420);
  });
}

function toggleModifierKey(item,inputValue=''){
  const def=modifierDefForItem(item,inputValue);
  if(!def)return;

  if(allLayersToggle.checked){
    allLayersToggle.checked=false;
    activeModifiers.clear();
    activeModifiers.add(def.token);
  }else if(activeModifiers.has(def.token)){
    activeModifiers.delete(def.token);
  }else{
    activeModifiers.add(def.token);
  }

  // A bridged physical key must remain inspectable even when it functions
  // as a modifier.  Otherwise the only restoration action is unreachable.
  selectedKey=virtualInputForItem(item)?layoutItemInput(item):null;
  updateLayerIndicator();
  rerender();
}

function deviceDisplayName(kind,id){
  const list=kind==='keyboard'
    ? (DATA.device_catalog?.keyboards||[])
    : (DATA.device_catalog?.mice||[]);
  const found=list.find(x=>normKey(x.id)===normKey(id));
  return found?.name||id;
}

function entryMatchesActiveDevice(e){
  const activeKeyboard=normKey(DATA.active_devices?.keyboard||'');
  const activeMouse=normKey(DATA.active_devices?.mouse||'');

  const requiredKeyboards=(e.required_keyboards||[]).map(normKey).filter(Boolean);
  const excludedKeyboards=(e.excluded_keyboards||[]).map(normKey).filter(Boolean);
  const requiredMice=(e.required_mice||[]).map(normKey).filter(Boolean);
  const excludedMice=(e.excluded_mice||[]).map(normKey).filter(Boolean);

  // Top-level #If terms are joined with &&. Multiple different positive
  // KeyboardIs()/MouseIs() requirements therefore cannot be satisfied by the
  // single active device of that type; every requirement must match.
  if(requiredKeyboards.length && !requiredKeyboards.every(id=>id===activeKeyboard))return false;
  if(requiredMice.length && !requiredMice.every(id=>id===activeMouse))return false;
  if(excludedKeyboards.some(id=>id===activeKeyboard))return false;
  if(excludedMice.some(id=>id===activeMouse))return false;
  return true;
}

function entryHardwareLabels(e){
  const labels=[];
  for(const id of (e.required_keyboards||[])){
    labels.push(`Tastiera: ${deviceDisplayName('keyboard',id)}`);
  }
  for(const id of (e.excluded_keyboards||[])){
    labels.push(`Esclusa tastiera: ${deviceDisplayName('keyboard',id)}`);
  }
  for(const id of (e.required_mice||[])){
    labels.push(`Mouse: ${deviceDisplayName('mouse',id)}`);
  }
  for(const id of (e.excluded_mice||[])){
    labels.push(`Escluso mouse: ${deviceDisplayName('mouse',id)}`);
  }
  return labels;
}

function entryContextDisplay(e){
  const parts=[e.context];
  const excluded=(e.exclusions||[]).filter(Boolean);
  if(excluded.length)parts.push(`Escluso: ${excluded.join(', ')}`);
  parts.push(...entryHardwareLabels(e));
  return parts.filter(Boolean).join(' · ');
}

function entrySearchText(e){
  return [
    e.combo,
    formatEntryCombo(e),
    e.output,
    e.action,
    e.action_name,
    actionDisplay(e),
    e.context,
    keyDisplayName(e.key),
    ...(e.held_keys||[]).map(keyDisplayName),
    ...(e.exclusions||[]),
    ...(e.required_keyboards||[]),
    ...(e.excluded_keyboards||[]),
    ...(e.required_mice||[]),
    ...(e.excluded_mice||[]),
    ...entryHardwareLabels(e),
    e.source,
    e.raw
  ].filter(Boolean).join(' ').toLowerCase();
}

function filtered(){
  const c=contextSel.value,q=search.value.trim().toLowerCase();
  return DATA.entries.filter(e=>
    (e.kind==='hotkey'||e.kind==='system') &&
    entryMatchesActiveDevice(e) &&
    entryMatchesActiveModifiers(e) &&
    (c==='*'||e.context===c) &&
    (!q||entrySearchText(e).includes(q))
  );
}
function keyboardMatches(key, entries){const nk=normKey(key);return nk?entries.filter(e=>normKey(e.key)===nk):[]}
function entryUsesKey(e,key){
  const nk=normKey(key);
  return normKey(e.key)===nk || (e.held_keys||[]).some(k=>normKey(k)===nk);
}
function entryUsesKeyAsHeld(e,key){
  const nk=normKey(key);
  return normKey(e.key)!==nk && (e.held_keys||[]).some(k=>normKey(k)===nk);
}
function allKeyMatches(key){
  return DATA.entries.filter(e=>
    (e.kind==='hotkey'||e.kind==='system') &&
    entryMatchesActiveDevice(e) &&
    entryUsesKey(e,key)
  );
}

function currentKeyMatches(key){
  const c=contextSel.value;

  return DATA.entries.filter(e=>
    (e.kind==='hotkey'||e.kind==='system') &&
    entryMatchesActiveDevice(e) &&
    entryUsesKey(e,key) &&
    entryMatchesActiveModifiers(e) &&
    (c==='*'||e.context===c)
  );
}

function detailKeyMatches(key){
  return detailAllHotkeysToggle.checked
    ? allKeyMatches(key).filter(e=>e.kind==='hotkey')
    : currentKeyMatches(key).filter(e=>e.kind==='hotkey');
}
const MOUSE_LAYOUT=DATA.mouse_layout||{};
const MOUSE_GEOMETRY=MOUSE_LAYOUT.geometry||{};
const MOUSE_KEYS=Array.isArray(MOUSE_LAYOUT.controls)?MOUSE_LAYOUT.controls:[];

function renderMouse(){
  const tab=document.getElementById('mouseTab');
  const pane=document.getElementById('mousePane');

  if(!DATA.show_mouse_map){
    tab.style.display='none';
    pane.style.display='none';
    return;
  }

  tab.style.display='';
  const grid=document.getElementById('mouseGrid');
  grid.innerHTML='';
  // The saved geometry is a drawing aid, NOT the visible extent of the Map.
  // Preserve all inter-button distances while removing unused canvas margins.
  const minX=MOUSE_KEYS.length?Math.min(...MOUSE_KEYS.map(k=>Number(k.x)||0)):0;
  const minY=MOUSE_KEYS.length?Math.min(...MOUSE_KEYS.map(k=>Number(k.y)||0)):0;
  const maxX=MOUSE_KEYS.length?Math.max(...MOUSE_KEYS.map(k=>(Number(k.x)||0)+(Number(k.w)||100))):0;
  const maxY=MOUSE_KEYS.length?Math.max(...MOUSE_KEYS.map(k=>(Number(k.y)||0)+(Number(k.h)||64))):0;
  grid.style.width=`${Math.max(0,maxX-minX)}px`;
  grid.style.height=`${Math.max(0,maxY-minY)}px`;
  const entries=filtered();

  for(const item of MOUSE_KEYS){
    const input=String(item.input??'').trim();
    const matches=input?keyboardMatches(input,entries):[];
    const realHotkeys=matches.filter(e=>e.kind==='hotkey');
    const firmwareOnly=item.configurable===false;
    const hasMapping=!firmwareOnly&&realHotkeys.length>0;

    const div=document.createElement('div');
    div.className='mouseKey'+(hasMapping?' custom':'')+(firmwareOnly?' firmwareOnly':'');
    if(selectedKey===input)div.classList.add('selected');
    div.style.cursor=firmwareOnly?'help':(input?'pointer':'default');
    div.style.left=`${(Number(item.x)||0)-minX}px`;
    div.style.top=`${(Number(item.y)||0)-minY}px`;
    div.style.width=`${Number(item.w)||100}px`;
    div.style.height=`${Number(item.h)||64}px`;

    const name=document.createElement('div');
    name.className='mouseName';
    name.textContent=item.label||input;
    div.appendChild(name);

    const secondary=layoutProp(item,'secondary_label','secondaryLabel');
    if(secondary){
      const bridge=document.createElement('div');
      bridge.className='mouseBridge';
      bridge.textContent=secondary;
      div.appendChild(bridge);
      div.title=`${item.label||input}: ${secondary}`;
    }
    if(firmwareOnly){
      // SVG border uses the keyboard map's exact stroke/dash pattern;
      // CSS border-style:dashed has browser-dependent spacing.
      const outline=document.createElementNS('http://www.w3.org/2000/svg','svg');
      outline.setAttribute('class','mouseFirmwareOutline');
      outline.setAttribute('aria-hidden','true');
      outline.setAttribute('preserveAspectRatio','none');
      outline.setAttribute('viewBox',`0 0 ${Number(item.w)||100} ${Number(item.h)||64}`);
      const border=document.createElementNS('http://www.w3.org/2000/svg','rect');
      border.setAttribute('x','.5');border.setAttribute('y','.5');
      border.setAttribute('width',String((Number(item.w)||100)-1));
      border.setAttribute('height',String((Number(item.h)||64)-1));
      border.setAttribute('rx','9');
      outline.appendChild(border);div.appendChild(outline);
    }
    // Keep the mouse tooltip contract identical to the keyboard: the
    // descriptive name is independent of the non-configurable note.
    const displayName=layoutProp(item,'display_name','displayName');
    const firmwareNote=firmwareOnly?layoutProp(item,'firmware_note','firmwareNote'):'';
    if(displayName||firmwareNote){
      div.title=firmwareNote
        ? `${displayName||input} — ${firmwareNote}`
        : (displayName||input);
    }

    div.onclick=()=>{
      // A geometric control with no AHK input is visible, but there is no
      // hotkey identity to select or edit in the Main Map.
      if(!input){selectedKey=null;rerender();return;}
      selectedKey=(selectedKey===input)?null:input;
      rerender();
    };

    grid.appendChild(div);
  }
}
function sourceLabel(e){return e.line>0?`${e.source}:${e.line}`:e.source}
function inputProfileById(profileId){
  const id=String(profileId||'');
  if(!id)return null;
  const profiles=DATA.input_profiles||{};
  return profiles[id]||Object.values(profiles).find(p=>String(p?.id||'').toLowerCase()===id.toLowerCase())||null;
}
function inputProfileForLayout(layoutObj){
  return inputProfileById(layoutObj?.input_profile);
}
function profileCharacterSegments(value){
  const text=String(value??'');
  if(!text)return [];
  try{
    if(typeof Intl!=='undefined'&&Intl.Segmenter){
      return [...new Intl.Segmenter(undefined,{granularity:'grapheme'}).segment(text)].map(x=>x.segment);
    }
  }catch(_){}
  return Array.from(text);
}
function isSingleProfileCharacter(value){return profileCharacterSegments(value).length===1}
function firstProfileCharacter(value){return profileCharacterSegments(value)[0]??''}
function baseProfileSupportsCharacterKey(item,layoutObj=KEYBOARD_LAYOUT){
  const native=baseProfileNativeForItem(item,layoutObj);
  return !!(native&&isSingleProfileCharacter(native.base));
}

function isCustomInputProfile(layoutObj=KEYBOARD_LAYOUT){
  return String(layoutObj?.input_profile_mode||'').toLowerCase()==='custom'&&!!inputProfileForLayout(layoutObj);
}
function baseProfileNativeForItem(item,layoutObj=KEYBOARD_LAYOUT){
  const profile=inputProfileForLayout(layoutObj);
  const physicalId=String(item?.physical_id||'');
  const native=profile?.keys?.[physicalId];
  return native&&typeof native==='object'?native:null;
}
function profileNativeForItem(item,layoutObj=KEYBOARD_LAYOUT){
  const physicalId=String(item?.physical_id||'');
  if(!physicalId)return null;
  const base=baseProfileNativeForItem(item,layoutObj);
  const merged=base?{...base}:{};
  if(isCustomInputProfile(layoutObj)){
    const override=layoutObj?.input_overrides?.[physicalId];
    if(override&&typeof override==='object'){
      for(const layer of ['base','shift','altgr','shift_altgr']){
        if(!Object.prototype.hasOwnProperty.call(override,layer))continue;
        const value=override[layer];
        if(value===null)delete merged[layer];
        else if(typeof value==='string')merged[layer]=value;
      }
    }
  }
  return Object.keys(merged).length?merged:null;
}
function isNumpadOutputKey(item){
  return !!DATA.keymap_editor?.numpad_native?.[String(item?.physical_id||'')];
}
function isOutputEditableKey(item,layoutObj=KEYBOARD_LAYOUT){
  if(!item||item.configurable===false)return false;
  return isNumpadOutputKey(item)||isStandardCharKey(item,layoutObj);
}
function isStandardCharKey(item,layoutObj=KEYBOARD_LAYOUT){
  if(item?.configurable===false&&!String(item?.input??'').trim())return false;
  const native=profileNativeForItem(item,layoutObj);
  return !!(native&&isSingleProfileCharacter(native.base));
}
function isNormalLetterNative(native){
  const base=String(native?.base||''),shift=String(native?.shift||'');
  return /^[a-z]$/i.test(base)&&shift===base.toUpperCase()&&base!==shift;
}
function isSingleCharacterOutput(e){const v=String(e?.output??'');return !!v&&Array.from(v).length===1}
function isCharacterMapping(e,item){return e?.kind==='hotkey'&&((e.generated_from&&e.action==='Output')||isSingleCharacterOutput(e))}
function nativeLegend(item,layer,layoutObj=KEYBOARD_LAYOUT){
  const native=profileNativeForItem(item,layoutObj);
  const field={Base:'base',Shift:'shift',AltGr:'altgr','Shift+AltGr':'shift_altgr'}[layer];
  return field?String(native?.[field]??''):'';
}
function effectiveLegend(item,layer){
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
}
function renderEditorProfileLegends(g,key,w,h){
  const native=profileNativeForItem(key,keyboardEditorState);
  if(!native)return false;
  addCornerLegend(g,String(native.shift||''),8,17,'start');
  if(!isNormalLetterNative(native))addCornerLegend(g,String(native.base||''),8,h-8,'start');
  addCornerLegend(g,String(native.shift_altgr||''),w-8,17,'end');
  addCornerLegend(g,String(native.altgr||''),w-8,h-8,'end');
  return true;
}

function sourceHref(e){if(!e||!e.source||e.line<=0||e.source.startsWith('System/'))return '';return `autohotkey-map://open?file=${encodeURIComponent(e.source)}&line=${encodeURIComponent(e.line)}`}
function sourceHtml(e){const label=esc(sourceLabel(e)),href=sourceHref(e);return href?`<a class="sourceLink" href="${href}">${label}</a>`:label}
function actionDisplay(e){
  const label=e?.action_name||e?.output||e?.e3_name;
  if(label)return label;
  const action=e?.action||'';
  return e?.kind==='hotkey'&&['Macro','AHK v2 code','AHK v2'].includes(action)?'Hotkey':action;
}
function formatComboText(combo){
  const s=String(combo??'');
  if(!s||s==='+')return s;

  // Special case: '+' itself is the final key, e.g. Shift++ -> Shift + +
  if(s.endsWith('++')){
    const prefix=s.slice(0,-2);
    return (prefix?prefix.split('+').join(' + ')+' + ':'')+'+';
  }

  return s.split('+').join(' + ');
}
function formatEntryCombo(e){
  if(e&&Array.isArray(e.modifiers)){
    const parts=[...e.modifiers];
    for(const held of (e.held_keys||[]))parts.push(keyDisplayName(held));
    if(e.key!==undefined&&e.key!==null&&e.key!=='')parts.push(keyDisplayName(e.key));
    if(parts.length)return parts.join(' + ');
  }
  return formatComboText(e?.combo??e);
}
/* Step 11J: physical key bounds, not the editable layout's stored canvas.
   The stored view_box / min_width_px may legitimately remain larger after
   removing a numpad; neither is a reason to leave blank space in Main Map.
   Keep editor / layer modals on their own existing rendering paths. */
const MAIN_KEYBOARD_REFERENCE_WIDTH_PX=1365; // full-size ISO reference at 57 px/u
const MAIN_KEYBOARD_REFERENCE_HEIGHT_PX=408; // uniform vertical display area
const MAIN_KEYBOARD_INSET_PX=12;
function mainKeyboardPhysicalBounds(){
  const unit=U,gap=KEY_GAP_PX;
  let left=Infinity,top=Infinity,right=-Infinity,bottom=-Infinity;
  for(const item of layout){
    const x=KEYBOARD_START_X_PX+Number(item.x||0)*unit;
    const y=KEYBOARD_START_Y_PX+Number(item.y||0)*unit;
    const iso=Boolean(layoutProp(item,'iso_enter','isoEnter'));
    const wu=iso?isoEnterOverallWidthU(item):Number(item.w||1);
    const hu=iso?ISO_ENTER_H:Number(item.h||1);
    if(![x,y,wu,hu].every(Number.isFinite)||wu<=0||hu<=0)continue;
    left=Math.min(left,x);top=Math.min(top,y);
    right=Math.max(right,x+wu*unit-gap);
    bottom=Math.max(bottom,y+hu*unit-gap);
  }
  if(!Number.isFinite(left))return {x:0,y:0,w:1,h:1};
  return {
    x:left-MAIN_KEYBOARD_INSET_PX,
    y:top-MAIN_KEYBOARD_INSET_PX,
    w:Math.max(1,right-left+MAIN_KEYBOARD_INSET_PX*2),
    h:Math.max(1,bottom-top+MAIN_KEYBOARD_INSET_PX*2)
  };
}
const mainKeyboardBounds=mainKeyboardPhysicalBounds();
function fitMainKeyboardMap(){
  const wrap=document.getElementById('keyboardWrap');
  const svg=document.getElementById('keyboard');
  if(!wrap||!svg||!wrap.clientWidth)return;
  // Same maximum pixel scale for every keyboard on this viewport. Never
  // enlarge a TKL/compact board to fill the width of a full-size board.
  const scale=Math.min(1,wrap.clientWidth/Math.max(MAIN_KEYBOARD_REFERENCE_WIDTH_PX,mainKeyboardBounds.w));
  const logicalHeight=Math.max(MAIN_KEYBOARD_REFERENCE_HEIGHT_PX,mainKeyboardBounds.h);
  svg.style.width=`${(mainKeyboardBounds.w*scale).toFixed(2)}px`;
  svg.style.height=`${(mainKeyboardBounds.h*scale).toFixed(2)}px`;
  wrap.style.height=`${(logicalHeight*scale).toFixed(2)}px`;
}
function renderKeyboard(){
  const svg=document.getElementById('keyboard');
  svg.innerHTML='';
  svg.setAttribute('viewBox',[
    mainKeyboardBounds.x,mainKeyboardBounds.y,
    mainKeyboardBounds.w,mainKeyboardBounds.h
  ].join(' '));
  svg.setAttribute('preserveAspectRatio','xMidYMid meet');
  svg.style.minWidth='0';
  // Size the SVG before labels are created so text using pixel-based font
  // calibration sees the actual (shared) scale on its very first render.
  fitMainKeyboardMap();

  const entries=filtered();
  const unit=U,gap=KEY_GAP_PX,rowH=U;
  const startX=KEYBOARD_START_X_PX,startY=KEYBOARD_START_Y_PX;
  layout.forEach(item=>{
    const input=layoutItemInput(item);
    const x=startX+Number(item.x||0)*unit;
    const y=startY+Number(item.y||0)*rowH;
    const isoEnter=Boolean(layoutProp(item,'iso_enter','isoEnter'));
    const topW=isoEnter?isoEnterTopWidthU(item):Number(item.w||1);
    const w=unit*(isoEnter?isoEnterOverallWidthU(item):topW)-gap;
    const h=unit*(isoEnter?ISO_ENTER_H:Number(item.h||1))-gap;
    const matches=keyboardMatches(input,entries);
    const realHotkeys=matches.filter(e=>e.kind==='hotkey');
    const namedOutputPreview=isStandardCharKey(item)?namedOutputForSelectedLayer(matches):null;
    const hasCharacter=realHotkeys.some(e=>isCharacterMapping(e,item));
    const hasCustom=realHotkeys.some(e=>!isCharacterMapping(e,item));
    const layerDef=modifierDefForItem(item,input);
    const layerSelected=layerDef && !allLayersToggle.checked && activeModifiers.has(layerDef.token);

    const g=document.createElementNS(NS,'g');
    let keyClass='key';
    const firmwareOnly=item.configurable===false;
    if(firmwareOnly)keyClass+=' firmwareOnly';
    if(layerDef&&!firmwareOnly)keyClass+=' layerKey';
    if(!firmwareOnly&&input&&(DATA.keymap_editor?.custom_bindings||[]).some(b=>b.trigger===ahkInputForItem(item)))keyClass+=' customTrigger';
    if(layerSelected)keyClass+=' layerOn';
    if(!layerDef){
      if(!firmwareOnly&&hasCustom)keyClass+=' custom';
      else if(!firmwareOnly&&hasCharacter)keyClass+=' active';
      if(!firmwareOnly&&namedOutputPreview!==null){
        keyClass=keyClass.replace(' custom','');
        if(!keyClass.includes(' active'))keyClass+=' active';
      }
      if(input&&selectedKey===input)keyClass+=' selected';
    }

    g.setAttribute('class',keyClass);
    g.setAttribute('transform',`translate(${x},${y})`);
    g.style.cursor=firmwareOnly?'help':'pointer';

    const displayName=layoutProp(item,'display_name','displayName');
    const firmwareNote=firmwareOnly?layoutProp(item,'firmware_note','firmwareNote'):'';
    const softwareAlias=virtualInputForItem(item);
    if(displayName||firmwareNote||softwareAlias){
      const title=document.createElementNS(NS,'title');
      title.textContent=firmwareNote
        ? `${displayName||input} — ${firmwareNote}`
        : (displayName||input);
      if(softwareAlias)title.textContent+=` · input virtuale AHK ${softwareAlias.source} → ${softwareAlias.target}`;
      g.appendChild(title);
    }
    if(isoEnter){
      const p=document.createElementNS(NS,'path');
      p.setAttribute('d',isoEnterPathD(item,unit,gap));
      g.appendChild(p);
    } else {
      const r=document.createElementNS(NS,'rect');
      r.setAttribute('rx','6');
      r.setAttribute('width',w);
      r.setAttribute('height',h);
      g.appendChild(r);
    }
    if(isStandardCharKey(item)){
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
    } else {
      const labelInfo=isoEnter?isoEnterLabelHost(g,item,unit,gap):{host:g,region:{x:0,y:0,w,h}};
      const labelHost=labelInfo.host,labelRegion=labelInfo.region;
      const t=document.createElementNS(NS,'text');
      t.setAttribute('x','8');t.setAttribute('y','17');
      const label=item.label??input;
      if(label==='Num Lock'){
        t.textContent='';
        const line1=document.createElementNS(NS,'tspan');
        line1.setAttribute('x',8);
        line1.setAttribute('dy',0);
        line1.textContent='Num';
        t.appendChild(line1);
        const line2=document.createElementNS(NS,'tspan');
        line2.setAttribute('x',8);
        line2.setAttribute('dy','1.15em');
        line2.textContent='Lock';
        t.appendChild(line2);
      }else{
        setTrimmedTextWithTooltip(labelHost,t,label,Math.max(3,Math.floor(labelRegion.w/8)));
      }
      labelHost.appendChild(t);

      const secondaryLabel=layoutProp(item,'secondary_label','secondaryLabel');
      if(secondaryLabel){
        const st=document.createElementNS(NS,'text');
        st.setAttribute('class','secondaryLabel');
        st.setAttribute('x','8');
        st.setAttribute('y','34');
        st.textContent=secondaryLabel;
        labelHost.appendChild(st);
      }

      if(matches.length){
        renderNonProfileCharacterOutputs(labelHost,matches,labelRegion.w,labelRegion.h);
      }
    }
    if(layerDef&&!firmwareOnly){
      g.onclick=()=>toggleModifierKey(item,input);
    }else{
      g.onclick=()=>{
        // No AHK input means the firmware control cannot be selected as a hotkey.
        if(!input){selectedKey=null;rerender();return;}
        selectedKey=(selectedKey===input)?null:input;
        rerender();
      };
    }
    svg.appendChild(g);
  });
}

// Step 8A: inspect all literal bindings; edit only optional blocker flags.
// Custom trigger creation/renaming will be added separately, with collision checks.
// Diagnostic counts are derived from the final parsed Map entries, not guessed
// from F-key names. A static prefix hotkey is distinct from a generated output.
// C29: source-derived output counts and explicit static hotkeys are separate.
// Count only parsed hotkeys (not native/system or generated KeymapsData entries).
// Recognize left/right Shift when grouping by the four standard output levels;
// Ctrl/Alt/Win combinations are NOT silently treated as plain Shift hotkeys.
function layerTriggerDiagnostics(mapName, layerName, trigger, prefix){
  const generated=layerOutputCount(mapName);
  const direct=new Set();
  const normalized=String(layerName||'').split('+').map(part=>{
    const name=part.trim().toLowerCase();
    if(['l-shift','r-shift','lshift','rshift','shift'].includes(name))return 'Shift';
    if(['altgr','raltgr'].includes(name))return 'AltGr';
    return part.trim();
  }).join('+');
  const wanted={'BaseMap':'Base','ShiftMap':'Shift','AltGrMap':'AltGr',
    'ShiftAltGrMap':'Shift+AltGr'}[mapName];
  for(const e of DATA.entries||[]){
    if(e?.kind!=='hotkey'||e.generated_from)continue;
    const raw=String(e.raw||'');
    if(trigger){
      const directPrefix=new RegExp('^[~*$]*'+escapeRegExp(trigger)+'\\s*&\\s*','i');
      if(!directPrefix.test(raw))continue;
    }else{
      const canonical=String(e.layer||'').split('+').map(part=>{
        const name=part.trim().toLowerCase();
        if(['l-shift','r-shift','lshift','rshift','shift'].includes(name))return 'Shift';
        if(name==='altgr')return 'AltGr';
        return part.trim();
      }).join('+');
      if(!wanted||canonical!==wanted||normalized!==wanted)continue;
    }
    direct.add(`${e.source}|${e.line}|${raw}|${e.context}`);
  }
  return {generated,direct:direct.size};
}
function prettyLayerName(value){
  const map={BaseMap:'Base',ShiftMap:'Shift',AltGrMap:'AltGr',ShiftAltGrMap:'Shift + AltGr',Base:'Base',Shift:'Shift',AltGr:'AltGr','Shift+AltGr':'Shift + AltGr'};
  return map[String(value)]||String(value).replace(/Map$/,'');
}
function standardAhkHint(mapName){
  const hints={BaseMap:'—',ShiftMap:'+',AltGrMap:'<^>!',ShiftAltGrMap:'+<^>!'};
  return hints[String(mapName)]||'—';
}
function triggerAhkHint(trigger){
  return String(trigger||'—');
}
function layerOptionLabel(mapName){
  const pending=layerManagerNewLayers.find(x=>x.map===mapName);
  const owned=(DATA.keymap_editor.named_layers||[]).find(x=>x.map===mapName);
  return pending?.name||layerManagerRenames.get(mapName)||owned?.name||prettyLayerName(mapName);
}
function layerOutputCount(mapName){
  return Object.keys(DATA.keymap_editor?.outputs?.[String(mapName||'')]||{}).length;
}
function escapeRegExp(value){
  return String(value||'').replace(/[-/\\^$*+?.()|[\]{}]/g,'\\$&');
}
function explicitHotkeyConflicts(trigger,key){
  if(!trigger||!key)return [];
  const wanted=String(trigger).toLowerCase(),target=String(key).toLowerCase();
  const pattern=new RegExp('^[~*$]*'+escapeRegExp(trigger)+'\\s*&\\s*'+escapeRegExp(key)+'\\s*::','i');
  return (DATA.entries||[]).filter(e=>{
    if(e?.kind!=='hotkey'||e?.generated_from)return false;
    if(String(e.key||'').toLowerCase()!==target&&!pattern.test(String(e.raw||'')))return false;
    const held=(e.held_keys||[]).map(x=>String(x).toLowerCase());
    const raw=String(e.raw||'');
    const prefixRe=new RegExp('^[~*$]*'+escapeRegExp(trigger)+'\\s*&','i');
    return (held.includes(wanted)||prefixRe.test(raw));
  });
}
function explicitHotkeyConflictLabel(entry){
  const action=String(entry?.action_name||'').trim();
  return action||entry?.e3_name||'Hotkey';
}
function explicitHotkeyConflictDescription(items){
  return items.map(e=>explicitHotkeyConflictLabel(e)+' · '+String(e.context||'Global')).join(' / ');
}

function layerCountFromNumbers(generated,direct){
  const cell=document.createElement('span');cell.className='countText';
  cell.dataset.generated=String(generated);cell.dataset.direct=String(direct);
  renderLayerCount(cell);return cell;
}
function renderLayerCount(cell){
  const generated=Number(cell.dataset.generated||0),direct=Number(cell.dataset.direct||0);
  cell.replaceChildren();
  const labels=[];
  if(generated>0){
    const output=document.createElement('b');output.textContent=String(generated);
    cell.append(output,' '+t('ui.layer.outputs'));
    labels.push(generated+' '+t('ui.layer.outputs'));
  }
  if(direct>0){
    const info=document.createElement('span');info.className='layerMeta layerCountExplicit';
    const number=document.createElement('b');number.textContent=String(direct);
    info.append(number,' '+t('ui.layer.explicit_hotkeys'));cell.appendChild(info);
    labels.push(direct+' '+t('ui.layer.explicit_hotkeys'));
  }
  cell.title=labels.join(' · ');
}
function layerCountCell(mapName,layerName,trigger,prefix){
  const counts=layerTriggerDiagnostics(mapName,layerName,trigger,prefix);
  return layerCountFromNumbers(counts.generated,counts.direct);
}
function refreshLayerCountTranslations(){
  for(const cell of document.querySelectorAll('.countText[data-direct-only]'))renderNativeDirectCount(cell);
  for(const cell of document.querySelectorAll('.countText[data-generated]'))renderLayerCount(cell);
  for(const cell of document.querySelectorAll('#layerManagerStaticBindings [data-explicit-count]'))
    cell.textContent=cell.dataset.explicitCount+' '+t('ui.layer.explicit_hotkeys');
}
function layerMatrixCell(className,textValue){
  const el=document.createElement('span');
  if(className)el.className=className;
  el.textContent=textValue;return el;
}
// A read-only inventory of the same parsed entries and active aliases that
// drive the keyboard. Do not enumerate mixed physical/alias chord permutations.
function nativeLayerSignature(parts){
  const order=['Ctrl','LCtrl','RCtrl','Shift','LShift','RShift','Alt','LAlt','RAlt','AltGr','Win','LWin','RWin'];
  const normalized=(parts||[]).map(normalizeModifierToken);
  if(normalized.some(m=>!order.includes(m)))return null;
  return [...new Set(normalized)].sort((a,b)=>order.indexOf(a)-order.indexOf(b));
}
function nativeLayerBadges(parts){
  const cell=document.createElement('span');cell.className='layerManagerKeyBadges';
  if(!parts.length){cell.textContent='—';return cell;}
  parts.forEach((part,i)=>{
    if(i){const plus=document.createElement('span');plus.className='badgePlus';plus.textContent='+';cell.append(plus);}
    const key=document.createElement('kbd');key.textContent=part;cell.append(key);
  });return cell;
}
function appendLayerSourceGroup(cell,parts){
  if(cell.lastElementChild){
    const comma=document.createElement('span');comma.className='badgePlus sourceComma';comma.textContent=',';
    cell.lastElementChild.append(comma);
  }
  const group=nativeLayerBadges(parts);group.classList.add('layerManagerSourceGroup');cell.append(group);
}
function nativeLayerSources(parts){
  const cell=document.createElement('span');cell.className='nativeLayerSources';
  const aliases=DATA.native_remap_state?.active_rows||[];
  const physical=layout.filter(item=>item.configurable!==false&&!virtualInputForItem(item)).map(item=>modifierDefForItem(item,item.input)?.token).filter(Boolean);
  if(parts.length&&parts.every(part=>physical.some(token=>selectorAcceptsEntryModifier(token,part))))appendLayerSourceGroup(cell,parts);
  const groups=new Set();
  for(const alias of aliases){
    const mods=nativeLayerSignature(nativeModifierParts(alias.native_target));
    // A generic destination actually sends the left-hand modifier. An explicit
    // side can satisfy a generic hotkey, but never the opposite side.
    if(!mods||!mods.length||mods.length!==parts.length)continue;
    const concrete=mods.map(token=>({Ctrl:'LCtrl',Shift:'LShift',Alt:'LAlt',Win:'LWin'}[token]||token));
    if(!parts.every(part=>concrete.some(token=>selectorAcceptsEntryModifier(token,part))))continue;
    const label=String(alias.display_source||alias.source||'');
    if(!label||groups.has(label))continue;groups.add(label);
    appendLayerSourceGroup(cell,[label]);
  }
  if(!cell.childElementCount)cell.textContent='—';return cell;
}
function renderNativeLayerRows(host){
  const permanent=new Map([['','BaseMap'],['Shift','ShiftMap'],['AltGr','AltGrMap'],['Shift+AltGr','ShiftAltGrMap']]);
  const counts=new Map();
  for(const entry of DATA.entries||[]){
    if(entry.kind!=='hotkey'||entry.generated_from||(entry.held_keys||[]).length)continue;
    const parts=nativeLayerSignature(entry.modifiers||[]);
    if(parts===null)continue; // custom prefixes belong only to their own layer
    const signature=parts.join('+');
    if(!counts.has(signature))counts.set(signature,new Set());
    counts.get(signature).add(JSON.stringify([entry.source,entry.line,entry.raw,entry.context]));
  }
  const detected=[...counts.keys()].filter(key=>!permanent.has(key)).sort((a,b)=>a.split('+').length-b.split('+').length||a.localeCompare(b));
  const outputs=DATA.v2_index?DATA.v2_managed_outputs?.outputs:DATA.keymap_editor?.outputs;
  for(const signature of [...permanent.keys(),...detected]){
    const parts=signature?signature.split('+'):[],label=signature||'Base',mapName=permanent.get(signature);
    const row=document.createElement('div');row.className='layerManagerGrid layerManagerMatrixRow static';row.dataset.standardLayer=label;
    const title=document.createElement('span');title.textContent=parts.length?parts.join(' + '):'Base';
    const direct=counts.get(signature)?.size||0;
    let combinations;
    if(mapName){combinations=layerCountFromNumbers(Object.keys(outputs?.[mapName]||{}).length,direct);}
    else{combinations=document.createElement('span');combinations.className='countText';combinations.dataset.directOnly=String(direct);renderNativeDirectCount(combinations);}
    row.append(title,nativeLayerBadges(parts),nativeLayerSources(parts),combinations,document.createElement('span'));host.append(row);
  }
}
function renderNativeDirectCount(cell){
  cell.replaceChildren();
  if(Number(cell.dataset.directOnly)>0){
    const number=document.createElement('b');number.textContent=cell.dataset.directOnly;
    cell.append(number,' '+t('ui.layer.explicit_hotkeys'));
  }
}

function renderLayerManager(){
  layerManagerNewLayers=[];
  const bindings=document.getElementById('layerManagerBindings');
  bindings.replaceChildren();
  renderNativeLayerRows(bindings);
  layerManagerCustomOriginal=(DATA.keymap_editor.custom_bindings||[]).map(x=>({...x}));
  renderLayerManagerCustomRows(layerManagerCustomOriginal);
  renderStaticPrefixRows();
  refreshLayerManagerSave();
}
// Show only ungrouped explicit hotkeys from the same projected entries as the Map.
function renderStaticPrefixRows(){
  const staticSection=document.getElementById('layerManagerStaticSection');
  const staticHost=document.getElementById('layerManagerStaticBindings');
  staticHost.replaceChildren();
  const actualBindings=new Set([...layerManagerCustomOriginal,...visualLayerRows()].map(x=>normKey(x.trigger)));
  const staticCombos=new Map();
  const builtinModifiers=new Set(['ctrl','lctrl','rctrl','control','lcontrol','rcontrol','shift','lshift','rshift','alt','lalt','ralt','altgr','win','lwin','rwin']);
  for(const entry of DATA.entries||[]){
    if(entry.kind!=='hotkey'||entry.generated_from||entry.visual_output)continue;
    const match=/^[~*$]*([A-Za-z0-9]+)\s*&\s*(\S+)/i.exec(String(entry.raw||''));
    if(!match)continue;
    const prefix=match[1],key=normKey(prefix);
    if(builtinModifiers.has(key)||actualBindings.has(key))continue;
    if(!staticCombos.has(key))staticCombos.set(key,{prefix,combos:new Set()});
    staticCombos.get(key).combos.add(JSON.stringify([entry.source,entry.line,entry.raw,entry.context]));
  }
  for(const {prefix,combos} of [...staticCombos.values()].sort((a,b)=>a.prefix.localeCompare(b.prefix))){
    const item=document.createElement('span');item.className='layerManagerStaticItem';
    const label=document.createElement('b');label.textContent=prefix;
    const count=document.createElement('span');count.dataset.explicitCount=String(combos.size);
    count.textContent=combos.size+' '+t('ui.layer.explicit_hotkeys');
    item.append(label,count);staticHost.appendChild(item);
  }
  staticSection.hidden=!staticHost.childElementCount;
}
// Every visual row owns exactly one binding; incomplete rows remain drafts.
function layerMapOptions(select,value){
  select.replaceChildren();
  const empty=document.createElement('option');empty.value='';empty.textContent=t('ui.layer.select_layer');select.appendChild(empty);
  for(const name of [...Object.keys(DATA.keymap_editor.bindings||{}),...layerManagerNewLayers.map(x=>x.map)]){
    const option=document.createElement('option');option.value=name;
    option.textContent=layerOptionLabel(name);select.appendChild(option);
  }
  const add=document.createElement('option');add.value='__new_layer__';add.textContent=t('ui.layer.add_new');
  select.appendChild(add);select.value=value||'';
}
function discardUnusedPendingLayers(){
  const used=new Set([...document.querySelectorAll('#layerManagerCustomBindings .layerManagerCustomRow [data-role="map"]')]
    .map(x=>x.value).filter(Boolean));
  layerManagerNewLayers=layerManagerNewLayers.filter(x=>used.has(x.map));
}
function layerCustomRow(mapValue='',triggerValue=''){
  const row=document.createElement('div');row.className='layerManagerGrid layerManagerMatrixRow custom layerManagerCustomRow';
  const matchingPhysical=layout.filter(x=>ahkInputForItem(x)===triggerValue && x.configurable!==false);
  row.dataset.physicalId=matchingPhysical.length===1?String(matchingPhysical[0].physical_id||''):'';
  const map=document.createElement('select');map.setAttribute('aria-label',t('ui.layer.associated_layer'));map.dataset.role='map';
  layerMapOptions(map,mapValue);
  const layerCell=document.createElement('div');layerCell.className='layerManagerLayerCell';
  const layerLabel=document.createElement('div');layerLabel.className='layerManagerLayerLabel';
  const primary=document.createElement('div');primary.className='layerManagerLayerPrimary';
  layerLabel.append(primary);layerCell.append(layerLabel,map);
  const triggerCell=document.createElement('div');triggerCell.className='layerManagerTriggerCell';
  const keyText=document.createElement('button');keyText.type='button';keyText.className='triggerName unset';keyText.dataset.role='trigger';
  keyText.title=t('ui.notice.307ccf182c');
  triggerCell.append(keyText);
  const sources=document.createElement('span');sources.className='layerManagerSourceCell layerManagerKeyBadges';
  const counts=document.createElement('span');
  const actions=document.createElement('div');actions.className='layerManagerRowActions';
  const edit=document.createElement('button');edit.type='button';edit.className='snippetIconButton layerRowIcon triggerEdit';
  edit.setAttribute('aria-label',t('ui.notice.17c454744f'));edit.title=t('ui.notice.17c454744f');
  edit.innerHTML='<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L8 18l-4 1 1-4Z"/></svg>';
  const remove=document.createElement('button');remove.type='button';remove.className='snippetIconButton delete layerRowIcon layerRowDelete removeTrigger';
  remove.title=t('ui.layer.remove_binding');remove.setAttribute('aria-label',remove.title);
  remove.innerHTML='<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 6h18"/><path d="M8 6V4h8v2"/><path d="M19 6l-1 14H6L5 6"/><path d="M10 11v5M14 11v5"/></svg>';
  actions.append(edit,remove);
  function updateRowActions(){
    // Drafts always need a way out; editing a trigger only makes sense once
    // the row has both a map and a physical key.
    const complete=Boolean(map.value && row.dataset.trigger);
    edit.hidden=!complete;
    actions.hidden=false;
  }
  function refreshLayerPresentation(explicitSource){
    const selected=map.selectedOptions[0];
    primary.textContent=selected?.textContent||'';

    sources.replaceChildren();
    const trigger=row.dataset.trigger||'';
    const inputs=explicitSource?[explicitSource]:layout.filter(item=>item.configurable!==false&&trigger&&ahkInputForItem(item)===trigger).map(item=>String(item.input||''));
    for(const input of [...new Set(inputs.filter(Boolean))])appendLayerSourceGroup(sources,[input]);
    if(!sources.childElementCount)sources.textContent='—';
  }
  row._refreshLayerPresentation=refreshLayerPresentation;
  function setTrigger(value,physicalId=''){
    row.dataset.trigger=value||'';row.dataset.physicalId=physicalId||'';
    keyText.textContent=value||t('ui.layer.choose_key');
    keyText.classList.toggle('unset',!value);
    keyText.disabled=Boolean(value);
    keyText.title=value?t('ui.notice.627be4f9bc'):t('ui.notice.307ccf182c');
    refreshLayerPresentation();
    counts.replaceChildren();
    if(value&&map.value)counts.appendChild(layerCountCell(map.value,value,value,value+' & '));
    if(value&&map.value){
      const pending=layerManagerNewLayers.find(x=>x.map===map.value);
      if(pending){pending.trigger=value;pending.physical_id=physicalId||pending.physical_id;}
    }
    updateRowActions();
    refreshLayerManagerSave();
  }
  row._setTrigger=setTrigger;
  map.addEventListener('change',()=>{
    if(map.value==='__new_layer__'){
      map.value=map.dataset.previous||'';
      openNewLayerModal(row,'create');return;
    }
    const names=[...(DATA.keymap_editor.named_layers||[]).map(x=>x.map),...layerManagerNewLayers.map(x=>x.map)];
    if(names.includes(map.value)&&currentLayerManagerCustom().filter(x=>x.map===map.value).length>1){
      map.value=map.dataset.previous||'';
      setBackendMessage('layerManagerStatus',t('ui.notice.e59406a89c'),'error');return;
    }
    map.dataset.previous=map.value;
    discardUnusedPendingLayers();
    // A trigger valid for a dormant personal map (e.g. Home) may be unsafe
    // for a populated standard map. Invalidate it instead of saving a trap.
    if(row.dataset.trigger){
      const permitted=layerPickerCandidates(row,'trigger');
      if(permitted.get(row.dataset.physicalId)!==row.dataset.trigger){
        row._setTrigger('','');
        setBackendMessage('layerManagerStatus',t('ui.layer.choose_compatible_key'));
      }
    }
    counts.replaceChildren();
    if(row.dataset.trigger&&map.value)counts.appendChild(layerCountCell(map.value,row.dataset.trigger,row.dataset.trigger,row.dataset.trigger+' & '));
    updateRowActions();
    refreshLayerManagerSave();
  });
  map.dataset.previous=map.value;
  keyText.addEventListener('click',()=>{
    if(!row.dataset.trigger)openNewLayerModal(row,'trigger');
  });
  edit.addEventListener('click',()=>openNewLayerModal(row,'trigger'));
  remove.addEventListener('click',()=>{
    const currentMap=map.value;
    const existingLayer=(DATA.keymap_editor.named_layers||[]).find(x=>x.map===currentMap);
    const outputCount=existingLayer?layerOutputCount(currentMap):0;
    const dropRow=()=>{
      row.remove();discardUnusedPendingLayers();refreshLayerManagerSave();
    };
    if(existingLayer&&outputCount>0){
      openLayoutDiscardModal({
        title:'Eliminare layer personalizzato?',
        body:`Il layer “${layerOptionLabel(currentMap)}” contiene ${outputCount} override. Se continui, tutte le override verranno eliminate insieme al layer.`,
        cancel:'Annulla',
        confirm:'Elimina layer',
        action:()=>{layerManagerPurgeMaps.add(currentMap);dropRow();setBackendMessage('layerManagerStatus',t('ui.notice.f1c1a04582'));}
      });
      return;
    }
    dropRow();
  });
  row.append(layerCell,triggerCell,sources,counts,actions);
  setTrigger(triggerValue,row.dataset.physicalId);
  return row;
}
function renderLayerManagerCustomRows(rows){
  const host=document.getElementById('layerManagerCustomBindings');host.replaceChildren();
  for(const item of rows)host.appendChild(layerCustomRow(item.map,item.trigger));
}
function currentLayerManagerCustom(){
  return [...document.querySelectorAll('#layerManagerCustomBindings .layerManagerCustomRow')].map(row=>({
    map:row.querySelector('[data-role="map"]').value,
    trigger:row.dataset.trigger||''
  }));
}

// Visual layer metadata is independent of legacy KeymapsData rows.
// Function declarations can be used by the existing renderer.
function visualLayerRows(){return DATA.visual_layer_state?.rows||[];}
function visualLayerForInput(input){
  const key=normKey(input);
  // Legacy ownership wins if a manual/source edit introduces a later conflict.
  if(!key||visualLayerExcluded.has(key)||(DATA.keymap_editor?.custom_bindings||[]).some(x=>normKey(x.trigger)===key))return null;
  return visualLayerRows().find(x=>normKey(x.trigger)===key)||null;
}
let visualLayerSelected=null,visualLayerEditing=null,visualLayerOrigin='manager',visualLayerPending=null,visualLayerTimer=null,visualLayerUnknown=false;
function visualLayerWritable(){return !!DATA.visual_layer_state?.token&&!visualLayerUnknown&&!visualLayerPending;}
function visualLayerItems(trigger){return layout.filter(item=>item.configurable!==false&&normKey(ahkInputForItem(item))===normKey(trigger));}
function visualLayerNameValid(name){return !!name&&name.length<=60&&!/[\x00-\x1f\x7f]/.test(name)&&!visualLayerRows().some(x=>x.id!==visualLayerEditing?.id&&normKey(x.name)===normKey(name));}
function visualLayerRenderRows(){
  const host=document.getElementById('visualLayerRows');host.replaceChildren();
  for(const layer of visualLayerRows()){
    const row=document.createElement('div');row.className='layerManagerGrid layerManagerMatrixRow';row.dataset.visualLayerId=layer.id;
    const name=document.createElement('div');name.className='visualLayerIdentity';const strong=document.createElement('b');strong.textContent=layer.name;name.append(strong);
    const sources=document.createElement('span');sources.className='layerManagerSourceCell layerManagerKeyBadges';
    for(const item of visualLayerItems(layer.trigger))appendLayerSourceGroup(sources,[String(item.input||'')]);
    if(!sources.childElementCount)sources.textContent='—';
    const hotkeys=new Set((DATA.entries||[]).filter(e=>e.kind==='hotkey'&&!e.generated_from&&(e.modifiers||[]).some(m=>normKey(m)===normKey(layer.trigger))).map(e=>`${e.source}|${e.line}|${e.raw}|${e.context}`));
    const counts=layerCountFromNumbers(0,hotkeys.size);
    const actions=document.createElement('div');actions.className='layerManagerRowActions';
    const edit=document.createElement('button');edit.type='button';edit.className='snippetIconButton layerRowIcon triggerEdit';edit.title=t('ui.layer.visual_edit');edit.setAttribute('aria-label',edit.title);edit.disabled=!visualLayerWritable();edit.innerHTML='<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L8 18l-4 1 1-4Z"/></svg>';edit.addEventListener('click',()=>openVisualLayerCreate(null,layer));
    const del=document.createElement('button');del.type='button';del.className='snippetIconButton delete layerRowIcon layerRowDelete';del.title=t('ui.layer.c40_delete');del.setAttribute('aria-label',del.title);del.disabled=!visualLayerWritable();del.innerHTML='<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 6h18"/><path d="M8 6V4h8v2"/><path d="M19 6l-1 14H6L5 6"/><path d="M10 11v5M14 11v5"/></svg>';del.addEventListener('click',()=>openLayoutDiscardModal({title:t('ui.layer.visual_delete'),body:layer.name+' · '+t('ui.layer.visual_delete_body'),cancel:t('ui.cancel'),confirm:t('ui.layer.c40_delete'),action:()=>visualLayerSubmit('delete',layer.id)}));actions.append(edit,del);
    row.append(name,nativeLayerBadges([layer.trigger]),sources,counts,actions);host.append(row);
  }
  const add=document.getElementById('layerManagerAddTrigger');add.disabled=!visualLayerWritable();add.removeAttribute('aria-disabled');
  if(!visualLayerWritable()&&!visualLayerPending)setBackendMessage('layerManagerStatus',t('ui.layer.c50_unknown_commit'),'error');
}
function visualLayerSubmit(op,id=null){
  if(!visualLayerWritable())return;
  const name=document.getElementById('visualLayerName').value.trim();
  const source=visualLayerSelected;
  const trigger=source?ahkInputForItem(source):visualLayerEditing?.trigger;
  if(op!=='delete'&&(!visualLayerNameValid(name)||!trigger||(!visualLayerEditing&&(!source||visualLayerStatus(source)!=='available'))))return;
  const unchanged=visualLayerEditing&&normKey(trigger)===normKey(visualLayerEditing.trigger);
  const params={op,layer_id:id,token:DATA.visual_layer_state.token,...(op==='delete'?{}:{name,physical_id:unchanged?null:source?.physical_id,trigger})};
  const request_id='visual-'+Date.now().toString(36)+'-'+Math.random().toString(36).slice(2);
  visualLayerPending={request_id,op,id};
  visualLayerUpdate();visualLayerRenderRows();
  setBackendMessage(op==='delete'?'layerManagerStatus':'visualLayerStatusMessage',t('ui.layer.c40_saving'));
  parent.postMessage({app:'AutoHotkeyMap',action:'visual-layer-write',params:{...params,request_id}},'*');
  visualLayerTimer=setTimeout(()=>visualLayerFinish(null),90000);
}
function visualLayerFinish(state){
  if(!visualLayerPending)return;
  clearTimeout(visualLayerTimer);const pending=visualLayerPending;visualLayerPending=null;
  if(!state||!Array.isArray(state.rows)||!state.token){
    visualLayerUnknown=true;visualLayerUpdate();visualLayerRenderRows();
    setBackendMessage('visualLayerStatusMessage',t('ui.layer.c50_unknown_commit'),'error');return;
  }
  const previous=visualLayerRows();DATA.visual_layer_state=state;
  const current=new Set(state.rows.map(x=>normKey(x.trigger)));
  for(const old of previous)if(!current.has(normKey(old.trigger)))activeModifiers.delete(old.trigger);
  if(pending.op!=='delete')closeVisualLayerCreate();
  visualLayerRenderRows();setBackendMessage('layerManagerStatus','');
  // Recompute after create, edit or delete without resetting unsaved policies.
  renderStaticPrefixRows();
  updateLayerIndicator();rerender();
}
const visualLayerExcluded=new Set(['ctrl','lctrl','rctrl','control','lcontrol','rcontrol','shift','lshift','rshift','alt','lalt','ralt','altgr','win','lwin','rwin','capslock','numlock','scrolllock','enter','return','numpadenter','space','tab','pause','ctrlbreak','break']);
function visualLayerStatus(item){
  const source=String(item?.input||'').trim(),logical=ahkInputForItem(item),normalize=x=>normKey(String(x||'').trim());
  if(!source||item.configurable===false)return 'readonly';
  if(visualLayerExcluded.has(normalize(source))||visualLayerExcluded.has(normalize(logical)))return 'incompatible';
  const occupied=new Set([...(DATA.keymap_editor?.custom_bindings||[]).map(x=>normalize(x.trigger)),...Array.from(document.querySelectorAll('#layerManagerCustomBindings .layerManagerCustomRow[data-trigger]'),r=>normalize(r.dataset.trigger))]);
  for(const row of visualLayerRows())if(row.id!==visualLayerEditing?.id)occupied.add(normalize(row.trigger));
  if(occupied.has(normalize(source))||occupied.has(normalize(logical)))return 'inuse';
  // Hotkeys do not veto visual grouping. Reassignment eligibility is separate.
  return 'available';
}
function visualLayerToggle(id,on){const node=document.getElementById(id);node.classList.toggle('on',on);node.setAttribute('aria-hidden',String(!on));}
function visualLayerUpdate(){
  const source=visualLayerSelected, label=document.getElementById('visualLayerSourceLabel'),route=document.getElementById('visualLayerRoute');
  label.textContent=source?String(source.input):(visualLayerEditing?.trigger||t('ui.notice.91d70dd3f3'));route.replaceChildren();
  const name=document.getElementById('visualLayerName').value.trim();
  const confirm=document.getElementById('visualLayerConfirm');
  confirm.disabled=!visualLayerWritable()||!visualLayerNameValid(name)||!(source||visualLayerEditing)||!!(source&&visualLayerStatus(source)!=='available'&&normKey(ahkInputForItem(source))!==normKey(visualLayerEditing?.trigger));
  for(const id of ['visualLayerName','visualLayerPick','visualLayerCancel','visualLayerCreateClose'])document.getElementById(id).disabled=!!visualLayerPending;
  const append=(text,cls)=>{const n=document.createElement('span');n.className=cls;n.textContent=text;route.append(n);};
  if(!source&&!visualLayerEditing){append('—','muted');return;}
  append(source?String(source.input):visualLayerEditing.trigger,'visualLayerChip');append('→','muted');
  const logical=source?ahkInputForItem(source):visualLayerEditing.trigger;if(source&&normKey(logical)!==normKey(source.input)){append(logical,'visualLayerChip');append('→','muted');}
  append(document.getElementById('visualLayerName').value.trim()||t('ui.new_layer'),'visualLayerChip layer');
}
function openVisualLayerCreate(item=null,existing=null,origin='manager'){
  if(layerManagerBusy||!visualLayerWritable())return;
  visualLayerEditing=existing;visualLayerOrigin=origin;
  visualLayerSelected=existing?(visualLayerItems(existing.trigger)[0]||null):item;
  document.getElementById('visualLayerName').value=existing?.name||'';
  document.getElementById('visualLayerCreateTitle').textContent=t(existing?'ui.layer.visual_edit':'ui.new_layer');
  document.getElementById('visualLayerConfirm').textContent=t(existing?'ui.save':'ui.layer.c40_create');
  setBackendMessage('visualLayerStatusMessage','');visualLayerUpdate();
  visualLayerToggle('layerManagerModal',false);visualLayerToggle('visualLayerCreateModal',true);document.getElementById('visualLayerName').focus();
}
function closeVisualLayerCreate(){
  if(visualLayerPending)return;
  visualLayerToggle('visualLayerCreateModal',false);visualLayerSelected=null;visualLayerEditing=null;
  if(visualLayerOrigin==='manager'){visualLayerToggle('layerManagerModal',true);document.getElementById('layerManagerAddTrigger').focus();}
  else document.getElementById('detailCreateLayer')?.focus();
}
function closeVisualLayerPicker(){
  visualLayerToggle('visualLayerPickerModal',false);visualLayerToggle('visualLayerCreateModal',true);visualLayerUpdate();document.getElementById('visualLayerPick').focus();
}
function openVisualLayerPicker(){
  const svg=document.getElementById('visualLayerPickerKeyboard');svg.replaceChildren();
  if(Array.isArray(KEYBOARD_GEOMETRY.view_box))svg.setAttribute('viewBox',KEYBOARD_GEOMETRY.view_box.join(' '));
  for(const item of layout){
    const status=visualLayerStatus(item),available=status==='available';
    const g=document.createElementNS(NS,'g');g.dataset.physicalId=String(item.physical_id||'');g.dataset.status=status;g.dataset.input=String(item.input||'');
    g.setAttribute('class','newLayerKey '+(available?'selectable':'blocked '+status)+(visualLayerSelected===item?' selected':''));
    g.setAttribute('transform',`translate(${KEYBOARD_START_X_PX+Number(item.x||0)*U},${KEYBOARD_START_Y_PX+Number(item.y||0)*U})`);
    let shape;if(layoutProp(item,'iso_enter','isoEnter')){shape=document.createElementNS(NS,'path');shape.setAttribute('d',isoEnterPathD(item,U,KEY_GAP_PX));}else{shape=document.createElementNS(NS,'rect');shape.setAttribute('rx','6');shape.setAttribute('width',U*Number(item.w||1)-KEY_GAP_PX);shape.setAttribute('height',U*Number(item.h||1)-KEY_GAP_PX);}shape.setAttribute('class','shape');g.append(shape);
    const label=String(item.label||item.input||'');
    const input=String(item.input||''),logical=ahkInputForItem(item),softwareAlias=virtualInputForItem(item);
    const text=document.createElementNS(NS,'text');text.setAttribute('x','7');text.setAttribute('y','17');
    const maxPrimary=Math.max(3,Math.floor((U*Number(item.w||1)-KEY_GAP_PX)/8));
    setTrimmedTextWithTooltip(g,text,label,maxPrimary);
    g.append(text);
    const secondaryLabel=layoutProp(item,'secondary_label','secondaryLabel');
    if(secondaryLabel){
      const st=document.createElementNS(NS,'text');
      st.setAttribute('class','secondaryLabel');
      st.setAttribute('x','8');
      st.setAttribute('y',softwareAlias?'32':'34');
      setTrimmedTextWithTooltip(g,st,String(secondaryLabel),Math.max(4,Math.floor((U*Number(item.w||1)-KEY_GAP_PX)/7)));
      g.append(st);
    }
    // Same independent bottom-right alias affordance as the main Map (C43/C44).
    if(softwareAlias&&softwareAlias.source===item.input&&/^F(?:1[3-9]|2[0-4])$/.test(softwareAlias.target)){
      const w=U*Number(item.w||1)-KEY_GAP_PX,h=U*Number(item.h||1)-KEY_GAP_PX;
      const badge=document.createElementNS(NS,'text');
      badge.setAttribute('class','ahkmapVirtualIndicator');
      badge.setAttribute('text-anchor','end');
      badge.setAttribute('x',String(Math.max(15,w-5)));
      badge.setAttribute('y',String(Math.max(14,h-6)));
      badge.textContent='→ '+softwareAlias.target;
      g.appendChild(badge);
    }
    const title=document.createElementNS(NS,'title');const messages={available:'ui.static.d7f701bdca',inuse:'ui.reviewed.occupied',incompatible:'ui.reviewed.incompatible',readonly:'ui.not_configurable'};title.textContent=[label,...(input&&input!==label?[input]:[]),...(logical&&logical!==input?[logical]:[]),t(messages[status])].join(' · ');g.append(title);g.setAttribute('aria-label',title.textContent);g.setAttribute('role','button');g.setAttribute('aria-disabled',String(!available));
    if(available){g.setAttribute('tabindex','0');const choose=()=>{if(visualLayerStatus(item)!=='available')return;visualLayerSelected=item;closeVisualLayerPicker();};g.addEventListener('click',choose);g.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();choose();}});}
    svg.append(g);
  }
  visualLayerToggle('visualLayerCreateModal',false);visualLayerToggle('visualLayerPickerModal',true);document.getElementById('visualLayerPickerClose').focus();
}
function wireVisualLayerCreate(){
  const get=id=>document.getElementById(id);
  // Capture only the manager Add action before either original v1/v2 handler.
  get('layerManagerModal').addEventListener('click',e=>{if(e.target.closest('#layerManagerAddTrigger')&&!get('layerManagerAddTrigger').disabled){e.preventDefault();e.stopImmediatePropagation();openVisualLayerCreate();}},true);
  for(const id of ['visualLayerCreateClose','visualLayerCancel'])get(id).addEventListener('click',closeVisualLayerCreate);
  for(const id of ['visualLayerPickerClose','visualLayerPickerCancel'])get(id).addEventListener('click',closeVisualLayerPicker);
  get('visualLayerName').addEventListener('input',visualLayerUpdate);get('visualLayerPick').addEventListener('click',openVisualLayerPicker);
  get('visualLayerConfirm').addEventListener('click',()=>visualLayerSubmit(visualLayerEditing?'edit':'create',visualLayerEditing?.id||null));
  get('layerManagerButton').addEventListener('click',()=>setTimeout(visualLayerRenderRows,0));
  get('detail').addEventListener('click',e=>{if(!e.target.closest('#detailCreateLayer')||e.target.closest('#detailCreateLayer').disabled)return;const item=keyboardLayoutItem(selectedKey);if(item&&visualLayerStatus(item)==='available')openVisualLayerCreate(item,null,'detail');});
  window.addEventListener('message',e=>{if(e.source!==parent||e.data?.app!=='AutoHotkeyMap'||e.data.action!=='visual-layer-result'||e.data.request_id!==visualLayerPending?.request_id)return;visualLayerFinish(e.data.ok===true?e.data.state:null);});
  for(const [id,close] of [['visualLayerCreateModal',closeVisualLayerCreate],['visualLayerPickerModal',closeVisualLayerPicker]]){
    const modal=get(id);modal.addEventListener('click',e=>{if(e.target===modal)close();});
    modal.addEventListener('keydown',e=>{e.stopPropagation();if(e.key!=='Tab')return;const nodes=[...modal.querySelectorAll('button:not(:disabled),input:not(:disabled),[tabindex="0"]')].filter(n=>n.getClientRects().length);if(!nodes.length)return;const first=nodes[0],last=nodes[nodes.length-1];if(e.shiftKey&&document.activeElement===first){e.preventDefault();last.focus();}else if(!e.shiftKey&&document.activeElement===last){e.preventDefault();first.focus();}});
  }
  document.addEventListener('keydown',e=>{const picker=get('visualLayerPickerModal').classList.contains('on'),form=get('visualLayerCreateModal').classList.contains('on');if(!picker&&!form)return;if(e.key==='Escape'){e.preventDefault();e.stopImmediatePropagation();(picker?closeVisualLayerPicker:closeVisualLayerCreate)();}},true);
}

function addLayerManagerTrigger(){
  if(layerManagerBusy)return;
  document.getElementById('layerManagerCustomBindings').appendChild(layerCustomRow());
  refreshLayerManagerSave();
}
const NEW_LAYER_ALLOWED_F=/^F(?:1[3-9]|2[0-4])$/;
function newLayerKeyboardCandidates(){
  // A layer trigger must be a dedicated AHK key already exposed by one actual
  // physical key in the active layout, never a key with native tap/toggle output.
  const found=new Map(),duplicates=new Set();
  for(const item of layout){
    const input=ahkInputForItem(item).trim(),pid=String(item?.physical_id||'').trim();
    if(!pid||item.configurable===false||!NEW_LAYER_ALLOWED_F.test(input))continue;
    if(found.has(input))duplicates.add(input);else found.set(input,pid);
  }
  for(const input of duplicates)found.delete(input);
  return new Map([...found].map(([input,pid])=>[pid,input]));
}
function layerPickerCandidates(_row,_mode){
  return newLayerKeyboardCandidates();
}
function newLayerExistingTriggers(){
  const taken=new Set(currentLayerManagerCustom().map(x=>x.trigger).filter(Boolean));
  for(const e of DATA.entries||[]){
    if(e.kind!=='hotkey'||e.generated_from)continue;
    const match=/^[*$~]?([A-Za-z0-9]+)\s*&\s*\S+/i.exec(String(e.raw||''));
    if(match)taken.add(match[1]);
  }
  return taken;
}
function drawNewLayerKeyboard(){
  const svg=document.getElementById('newLayerKeyboard');svg.replaceChildren();
  const busy=newLayerExistingTriggers();
  const row=layerPickerTargetRow;
  const current=layerPickerMode==='trigger'?(row?.dataset.trigger||''):'';
  const candidates=layerPickerCandidates(row,layerPickerMode);
  const currentPid=layerPickerMode==='trigger'?(row?.dataset.physicalId||''):'';
  if(Array.isArray(KEYBOARD_GEOMETRY.view_box))svg.setAttribute('viewBox',KEYBOARD_GEOMETRY.view_box.join(' '));
  for(const item of layout){
    const pid=String(item.physical_id||'');
    const input=candidates.get(pid)||'';
    const inUse=Boolean(input&&busy.has(input)&&input!==current);
    const g=document.createElementNS(NS,'g');g.dataset.physicalId=pid;
    g.setAttribute('class','newLayerKey '+(input?'selectable':'blocked')+(inUse?' inuse':'')+(input&&current===input&&currentPid===pid?' selected':''));
    g.setAttribute('transform',`translate(${KEYBOARD_START_X_PX+Number(item.x||0)*U},${KEYBOARD_START_Y_PX+Number(item.y||0)*U})`);
    const iso=Boolean(layoutProp(item,'iso_enter','isoEnter'));
    let shape;
    if(iso){shape=document.createElementNS(NS,'path');shape.setAttribute('d',isoEnterPathD(item,U,KEY_GAP_PX));}
    else{shape=document.createElementNS(NS,'rect');shape.setAttribute('rx','6');shape.setAttribute('width',U*Number(item.w||1)-KEY_GAP_PX);shape.setAttribute('height',U*Number(item.h||1)-KEY_GAP_PX);}
    shape.setAttribute('class','shape');g.appendChild(shape);
    const label=String(item.label||item.input||pid);
    const lines=label==='Num Lock'?['Num','Lock']:(label.includes(' ')&&label.length<=12?label.split(/\s+/).slice(0,2):[label.length>10?label.slice(0,9)+'…':label]);
    const caption=document.createElementNS(NS,'text');caption.setAttribute('x','7');caption.setAttribute('y','17');
    lines.forEach((part,j)=>{const t=document.createElementNS(NS,'tspan');t.setAttribute('x','7');t.setAttribute('dy',j?'1.1em':'0');t.textContent=part;caption.appendChild(t);});g.appendChild(caption);
    if(input&&input!==label){const secondary=document.createElementNS(NS,'text');secondary.classList.add('second');secondary.textContent=input;secondary.setAttribute('x','7');secondary.setAttribute('y','30');g.appendChild(secondary);}
    const title=document.createElementNS(NS,'title');title.textContent=input?t('ui.layer.key_available',{label,input,note:inUse?t('ui.layer.in_use_suffix'):''}):t('ui.layer.key_unavailable',{label});g.appendChild(title);
    if(input){
      g.setAttribute('tabindex','0');g.setAttribute('role','button');g.setAttribute('aria-label',title.textContent);
      const choose=()=>{
        document.getElementById('newLayerTrigger').value=input;
        document.getElementById('newLayerPhysicalId').value=pid;
        for(const node of svg.querySelectorAll('.newLayerKey'))node.classList.toggle('selected',node.dataset.physicalId===pid);
        document.getElementById('newLayerSelected').textContent=t('ui.layer.selected_key',{label,input,note:inUse?t('ui.layer.in_use_warning'):''});
        document.getElementById('newLayerConfirm').disabled=false;
        setBackendMessage('newLayerStatus','');
      };
      g.addEventListener('click',choose);
      g.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();choose();}});
    }
    svg.appendChild(g);
  }
  if(!candidates.size)document.getElementById('newLayerSelected').textContent=t('ui.notice.2ff8d0de97');
  else if(current){
    const selected=[...svg.querySelectorAll('.newLayerKey.selected')][0];
    if(selected){
      document.getElementById('newLayerTrigger').value=current;
      document.getElementById('newLayerPhysicalId').value=currentPid;
      const item=layout.find(x=>String(x.physical_id||'')===currentPid);
      document.getElementById('newLayerSelected').textContent=t('ui.layer.selected_key',{label:item?.label||current,input:current,note:''});
      document.getElementById('newLayerConfirm').disabled=false;
    }
  }
}
function openNewLayerModal(row,mode='create'){
  if(layerManagerBusy||!row||!row.isConnected)return;
  layerPickerTargetRow=row;layerPickerMode=mode;
  document.getElementById('newLayerTrigger').value='';
  document.getElementById('newLayerPhysicalId').value='';
  const selectedMap=row.querySelector('[data-role="map"]')?.value||'';
  const selectedNamed=[...(DATA.keymap_editor.named_layers||[]),...layerManagerNewLayers].find(x=>x.map===selectedMap);
  document.getElementById('newLayerName').value=mode==='trigger'&&selectedNamed?layerOptionLabel(selectedMap):'';
  document.getElementById('newLayerName').classList.remove('newLayerInvalid');
  document.getElementById('newLayerNameField').hidden=mode==='trigger'&&!selectedNamed;
  document.getElementById('newLayerTitle').textContent=mode==='create'?t('ui.new_layer'):selectedNamed?t('ui.notice.17c454744f'):t('ui.notice.b1604dfc33');
  document.getElementById('newLayerSubtitle').textContent=mode==='create'?t('ui.static.211c53b521'):selectedNamed?t('ui.layer.edit_name_and_key'):t('ui.layer.choose_physical_key');
  document.getElementById('newLayerHelp').textContent=t('ui.layer.trigger_help');
  document.getElementById('newLayerSelected').textContent=t('ui.notice.91d70dd3f3');
  document.getElementById('newLayerConfirm').disabled=true;
  setBackendMessage('newLayerStatus','');
  drawNewLayerKeyboard();
  const modal=document.getElementById('newLayerModal');modal.classList.add('on');modal.setAttribute('aria-hidden','false');
  if(mode==='create'||selectedNamed)document.getElementById('newLayerName').focus();
}
function closeNewLayerModal(){
  const modal=document.getElementById('newLayerModal');modal.classList.remove('on');modal.setAttribute('aria-hidden','true');
  layerPickerTargetRow=null;
}
function confirmNewLayer(){
  const row=layerPickerTargetRow;
  if(!row||!row.isConnected)return;
  const trigger=document.getElementById('newLayerTrigger').value;
  const physicalId=document.getElementById('newLayerPhysicalId').value;
  if(!physicalId||layerPickerCandidates(row,layerPickerMode).get(physicalId)!==trigger){
    setBackendMessage('newLayerStatus',t('ui.notice.50cf09d482'),'error');return;
  }
  const map=row.querySelector('[data-role="map"]');
  if(layerPickerMode==='trigger'){
    const selectedMap=map.value;
    const pending=layerManagerNewLayers.find(x=>x.map===selectedMap);
    const existing=(DATA.keymap_editor.named_layers||[]).find(x=>x.map===selectedMap);
    const named=pending||existing;
    let desiredName='';
    if(named){
      desiredName=document.getElementById('newLayerName').value.trim();
      if(!/^[A-Za-z][A-Za-z0-9_]{0,30}$/.test(desiredName)){
        document.getElementById('newLayerName').classList.add('newLayerInvalid');
        setBackendMessage('newLayerStatus',t('ui.layer.invalid_name'),'error');return;
      }
      const candidate='Keymaps_Custom_'+desiredName;
      const otherMaps=[...Object.keys(DATA.keymap_editor.bindings||{}),...layerManagerNewLayers.map(x=>x.map)];
      const conflict=otherMaps.some(x=>x!==selectedMap&&x.toLowerCase()===candidate.toLowerCase()) ||
        [...layerManagerRenames].some(([m,n])=>m!==selectedMap&&n.toLowerCase()===desiredName.toLowerCase());
      if(conflict){
        document.getElementById('newLayerName').classList.add('newLayerInvalid');
        setBackendMessage('newLayerStatus',t('ui.notice.b1b58f1378'),'error');return;
      }
    }
    row._setTrigger(trigger,physicalId);
    if(named){
      if(pending){
        const oldMap=pending.map;
        const newMap='Keymaps_Custom_'+desiredName;
        pending.name=desiredName;pending.map=newMap;
        for(const select of document.querySelectorAll('#layerManagerCustomBindings [data-role="map"]')){
          const previous=select.value===oldMap?newMap:select.value;
          layerMapOptions(select,previous);select.dataset.previous=select.value;
        }
        pending.trigger=trigger;pending.physical_id=physicalId;
      }else if(desiredName!==existing.name){layerManagerRenames.set(selectedMap,desiredName)}
      else layerManagerRenames.delete(selectedMap);
      for(const select of document.querySelectorAll('#layerManagerCustomBindings [data-role="map"]')){
        const previous=select.value;layerMapOptions(select,previous);select.dataset.previous=select.value;
      }
    }
    closeNewLayerModal();refreshLayerManagerSave();return;
  }
  const name=document.getElementById('newLayerName').value.trim();
  if(!/^[A-Za-z][A-Za-z0-9_]{0,30}$/.test(name)){
    document.getElementById('newLayerName').classList.add('newLayerInvalid');
    setBackendMessage('newLayerStatus',t(name?'ui.layer.invalid_name':'ui.layer.enter_name'),'error');return;
  }
  const varName='Keymaps_Custom_'+name;
  const all=[...Object.keys(DATA.keymap_editor.bindings||{}),...layerManagerNewLayers.map(x=>x.map)];
  if(all.some(x=>x.toLowerCase()===varName.toLowerCase()) ||
     ['Base','Shift','AltGr','ShiftAltGr'].some(x=>x.toLowerCase()===name.toLowerCase())){
    document.getElementById('newLayerName').classList.add('newLayerInvalid');
    setBackendMessage('newLayerStatus',t('ui.notice.b1b58f1378'),'error');return;
  }
  layerManagerNewLayers.push({name,trigger,physical_id:physicalId,map:varName});
  // Fill THIS row, never append another one.
  for(const select of document.querySelectorAll('#layerManagerCustomBindings [data-role="map"]')){
    const prev=select.value;layerMapOptions(select,prev);
    select.dataset.previous=select.value;
  }
  map.value=varName;map.dataset.previous=varName;
  row._setTrigger(trigger,physicalId);
  closeNewLayerModal();refreshLayerManagerSave();
  setBackendMessage('layerManagerStatus',`Layer ${name} pronto nella riga selezionata · Salva modifiche per applicare.`);
}

function refreshLayerManagerSave(){
  const custom=JSON.stringify(currentLayerManagerCustom())!==JSON.stringify(layerManagerCustomOriginal);
  const incomplete=currentLayerManagerCustom().some(x=>!x.map||!x.trigger);
  document.getElementById('layerManagerSave').disabled=layerManagerBusy||incomplete||!(custom||layerManagerNewLayers.length||layerManagerRenames.size);
  document.getElementById('layerManagerSave').title=incomplete?'Completa oppure elimina le righe senza layer o tasto.':'';
}
function openLayerManager(){
  if(layerManagerBusy)return;
  layerManagerPurgeMaps=new Set();
  layerManagerRenames=new Map();
  renderLayerManager();
  setBackendMessage('layerManagerStatus','');
  const m=document.getElementById('layerManagerModal');
  m.classList.add('on');m.setAttribute('aria-hidden','false');
}
function layerManagerHasUnsavedChanges(){
  return JSON.stringify(currentLayerManagerCustom())!==JSON.stringify(layerManagerCustomOriginal) ||
    layerManagerNewLayers.length>0 || layerManagerPurgeMaps.size>0 || layerManagerRenames.size>0;
}
function reallyCloseLayerManager(){
  const m=document.getElementById('layerManagerModal');
  m.classList.remove('on');m.setAttribute('aria-hidden','true');
}
function closeLayerManager(){
  if(layerManagerBusy)return;
  if(layerManagerHasUnsavedChanges()){
    openLayoutDiscardModal({
      title:'Modifiche ai layer non salvate',
      body:'Le modifiche a trigger o layer non sono state salvate. Vuoi scartarle?',
      action:reallyCloseLayerManager
    });
    return;
  }
  reallyCloseLayerManager();
}
function setLayerManagerBusy(busy,message=''){
  layerManagerBusy=busy;
  for(const id of ['layerManagerClose','layerManagerCancel'])document.getElementById(id).disabled=busy;
  for(const input of document.querySelectorAll('#layerManagerCustomBindings select, #layerManagerCustomBindings button'))input.disabled=busy;
  document.getElementById('layerManagerAddTrigger').disabled=busy;
  setBackendMessage('layerManagerStatus',message,busy?'pending':'');
  refreshLayerManagerSave();
}
async function saveLayerManager(){
  if(layerManagerBusy||document.getElementById('layerManagerSave').disabled)return;
  if(currentLayerManagerCustom().some(x=>!x.map||!x.trigger)){
    setBackendMessage('layerManagerStatus','Completa o elimina le righe senza layer o tasto.','error');return;
  }
  const currentBindings=currentLayerManagerCustom();
  const values={policies:[],bindings:currentBindings,reservations:[],
                new_layers:layerManagerNewLayers.map(({name,trigger,physical_id})=>({name,trigger,physical_id})),
                purge_layers:[...layerManagerPurgeMaps].filter(mapName=>!currentBindings.some(row=>row.map===mapName)),
                rename_layers:[...layerManagerRenames].filter(([mapName])=>currentBindings.some(row=>row.map===mapName)).map(([mapName,name])=>({map:mapName,name})),
                keyboard_layout_hash:DATA.keymap_editor.keyboard_layout_hash};
  setLayerManagerBusy(true,'Verifica sorgente, validazione AHK e rebuild…');
  try{
    const payload=await encodeTextPayload(JSON.stringify(values));
    const requestId=createActionRequestId();
    window.location.href=actionProtocolUri('keymap-layer-config',{
      request_id:requestId,
      source_file_hash:DATA.keymap_editor.file_hash,
      payload
    });
    waitForActionBackend(requestId,ack=>{
      if(!ack?.ok){setLayerManagerBusy(false);setBackendMessage('layerManagerStatus',ack?.message||'Modifica annullata.','error');return;}
      setLayerManagerBusy(false);
      setBackendMessage('layerManagerStatus',`✓ ${ack.message||'Associazioni salvate.'}`,'success');
      setTimeout(reloadMapAfterHotkeyChange,420);
    });
  }catch(error){setLayerManagerBusy(false);setBackendMessage('layerManagerStatus',error?.message||String(error),'error')}
}

function openVirtualInputModal(item){
/* MAP_VARIANT_MANAGED */  nativeRemapControls(false);
/* MAP_VARIANT_STANDALONE  MAP_VARIANT_END */  if(virtualInputBusy||!item||!canReassignVirtualInput(item))return;
  virtualInputItem=item;
  const previous=virtualInputForItem(item);
  const select=document.getElementById('virtualInputTarget');select.replaceChildren();
  const none=document.createElement('option');none.value='';none.textContent='— Seleziona input F —';select.appendChild(none);
  const occupied=new Set(layout.filter(x=>x.physical_id!==item.physical_id).map(x=>ahkInputForItem(x)));
  const mouseInputs=(DATA.mouse_layout?.controls||[]).map(x=>String(x.input||''));
  for(let i=13;i<=24;i++){
    const target='F'+i;
    if(occupied.has(target)||mouseInputs.includes(target))continue;
    const option=document.createElement('option');option.value=target;option.textContent=target;select.appendChild(option);
  }
  select.value=previous?.target||'';
  document.getElementById('virtualInputSubtitle').textContent=
    `${item.label||item.input} · tasto fisico ${item.physical_id} · input originale ${item.input}`;
  document.getElementById('virtualInputAcknowledged').checked=false;
  document.getElementById('virtualInputRemove').hidden=!previous;
  setBackendMessage('virtualInputStatus','');
  const modal=document.getElementById('virtualInputModal');modal.classList.add('on');modal.setAttribute('aria-hidden','false');
}
function closeVirtualInputModal(){
  if(virtualInputBusy)return;
  const modal=document.getElementById('virtualInputModal');modal.classList.remove('on');modal.setAttribute('aria-hidden','true');
  virtualInputItem=null;
}
function setVirtualInputBusy(busy,message=''){
  virtualInputBusy=busy;
  for(const id of ['virtualInputClose','virtualInputCancel','virtualInputRemove','virtualInputSave','virtualInputTarget','virtualInputAcknowledged'])
    document.getElementById(id).disabled=busy;
  setBackendMessage('virtualInputStatus',message,busy?'pending':'');
}
async function saveVirtualInput(remove=false,confirmedRemoval=false){
  if(virtualInputBusy||!virtualInputItem)return;
  const item=virtualInputItem;
  const target=remove?'':document.getElementById('virtualInputTarget').value;
  const previous=virtualInputForItem(item);
  if(remove&&previous&&!confirmedRemoval){
    const rows=(DATA.keymap_editor?.custom_bindings||[]).filter(x=>x.trigger===previous.target);
    if(rows.length){
      const names=rows.map(x=>layerOptionLabel(x.map));
      const owned=new Set((DATA.keymap_editor?.named_layers||[]).map(x=>x.map));
      const personal=rows.filter(x=>owned.has(x.map)).map(x=>layerOptionLabel(x.map));
      const detail=personal.length
        ? ` Le mappe personali ${personal.join(', ')} e tutti i loro output saranno eliminati.`
        : ' Le mappe standard rimarranno intatte.';
      openLayoutDiscardModal({
        title:'Ripristinare il tasto originale?',
        body:`${item.label||item.input} simula ${previous.target}. Saranno rimosse ${rows.length} associazioni di layer (${names.join(', ')}).${detail} Il ripristino avverrà soltanto dopo questa conferma.`,
        cancel:'Annulla', confirm:'Ripristina e rimuovi',
        action:()=>saveVirtualInput(true,true)
      });
      return;
    }
  }
  if(!remove){
    if(!/^F(?:1[3-9]|2[0-4])$/.test(target)){
      setBackendMessage('virtualInputStatus',t('ui.notice.1c0ddc1ce7'),'error');return;
    }
    if(!document.getElementById('virtualInputAcknowledged').checked){
      setBackendMessage('virtualInputStatus','Conferma prima di aver compreso la perdita della funzione originale.','error');return;
    }
  }
  setVirtualInputBusy(true,'Verifica conflitti, sintassi AHK, rebuild e rollback…');
  try{
    const payload=await encodeTextPayload(JSON.stringify({
      physical_id:String(item.physical_id||''),source:String(item.input||''),target,
      remove_bindings:Boolean(remove&&confirmedRemoval),
      keyboard_layout_hash:DATA.keymap_editor.keyboard_layout_hash
    }));
    const requestId=createActionRequestId();
    window.location.href=actionProtocolUri('keymap-virtual-input',{
      request_id:requestId,source_file_hash:DATA.keymap_editor.file_hash,payload
    });
    waitForActionBackend(requestId,ack=>{
      if(!ack?.ok){setVirtualInputBusy(false);setBackendMessage('virtualInputStatus',ack?.message||'Riassegnazione annullata.','error');return;}
      setVirtualInputBusy(false);
      setBackendMessage('virtualInputStatus',`✓ ${ack.message||'Input virtuale aggiornato.'}`,'success');
      setTimeout(reloadMapAfterHotkeyChange,420);
    });
  }catch(error){setVirtualInputBusy(false);setBackendMessage('virtualInputStatus',error?.message||String(error),'error')}
}

function outputEditorKeyForItem(item){
  const numpad=DATA.keymap_editor?.numpad_native?.[String(item?.physical_id||'')];
  if(numpad)return numpad.ahk;
  // ISO IntlBackslash uses OEM_102: '<' alone is not a valid AHK key name.
  if(String(item?.physical_id||'')==='IntlBackslash')return 'vkE2';
  const base=String(profileNativeForItem(item,KEYBOARD_LAYOUT)?.base||'');
  if(base==='.')return 'vkBE';
  if(base.length===1&&(/^[a-zA-Z0-9]$/.test(base)||"\\',-ìòàèùé+".includes(base)))return base;
  return '';
}
function openOutputEditor(item){
  if(outputEditorBusy||!item||!isOutputEditableKey(item))return;
  const key=outputEditorKeyForItem(item);
  if(!key)return;
  outputEditorItem=item;
  const numpad=DATA.keymap_editor?.numpad_native?.[String(item.physical_id||'')];
  const native=numpad?{base:numpad.base}:profileNativeForItem(item,KEYBOARD_LAYOUT)||{};
  const isNumLockDependent=Boolean(numpad&&DATA.keymap_editor?.numpad_shift_limited?.includes(String(item.physical_id||'')));
  document.getElementById('outputEditorKeyInfo').textContent=t('ui.output.key_info',{label:item.label||native.base||key,key})+(numpad?` · Num Lock OFF: ${numpad.off}`:'');
  const keycap=document.getElementById('outputEditorFields');
  keycap.replaceChildren();
  // Physical corners: Shift top-left, Shift+AltGr top-right, Base bottom-left, AltGr bottom-right.
  for(const [layer,field] of [['Shift','shift'],['Shift+AltGr','shift_altgr'],['Base','base'],['AltGr','altgr']]){
    const map=DATA.keymap_editor.layers[layer];
    const override=DATA.keymap_editor.outputs?.[map]?.[key]??'';
    const corner=document.createElement('div');corner.className='outputKeyCorner';corner.dataset.layer=layer;
    corner.classList.toggle('hasOverride',Boolean(override));
    const title=document.createElement('label');title.className='outputKeyLayer';title.textContent=layer;
    const nativeValue=document.createElement('div');nativeValue.className='outputKeyNative';
    nativeValue.textContent=native[field]??'—';nativeValue.classList.toggle('empty',!native[field]);
    const input=document.createElement('input');input.className='outputKeyOverride';input.dataset.layer=layer;
    input.type='text';input.maxLength=64;input.value=override;input.placeholder=t('ui.output.no_override');
    input.autocomplete='off';input.spellcheck=false;
    const shiftBlocked=isNumLockDependent&&(layer==='Shift'||layer==='Shift+AltGr');
    input.dataset.locked=shiftBlocked?'1':'0';
    if(shiftBlocked){
      input.disabled=true;
      // Native NumLock-OFF behaviour is informational, not a source-owned override.
      // Display the native NumLock-OFF function, not an editable Shift override.
      // Shift can temporarily toggle NumLock behaviour in Windows/AHK.
      const offNames={Left:'←',Right:'→',Up:'↑',Down:'↓',Insert:'Ins',Delete:'Del',
                      PgUp:'PgUp',PgDn:'PgDn',Clear:'Clear',Home:'Home',End:'End'};
      input.placeholder=String(offNames[numpad.off]||numpad.off||'—');
      input.title=t('ui.not_configurable');
      corner.title=t('ui.not_configurable');
      corner.classList.add('numpadDisabled');
    }
    input.id='outputKey_'+field;title.htmlFor=input.id;
    input.setAttribute('aria-label',t('ui.output.override_layer',{layer}));
    input.addEventListener('input',()=>corner.classList.toggle('hasOverride',Boolean(input.value)));
    corner.append(title,nativeValue,input);keycap.appendChild(corner);
  }
  const namedHost=document.getElementById('namedOutputFields');namedHost.replaceChildren();
  for(const layer of (DATA.keymap_editor.named_layers||[])){
    const binding=(DATA.keymap_editor.custom_bindings||[]).find(x=>x.map===layer.map);
    const row=document.createElement('div');row.className='namedOutputRow';
    const caption=document.createElement('label');
    caption.textContent=layer.name;
    const note=document.createElement('small');note.textContent=binding?.trigger||t('ui.output.no_trigger');caption.appendChild(note);
    const input=document.createElement('input');input.type='text';input.maxLength=64;
    input.autocomplete='off';input.spellcheck=false;input.dataset.map=layer.map;
    input.setAttribute('aria-label',t('ui.output.custom_layer',{name:layer.name}));
    input.placeholder=t('ui.output.no_override');
    input.value=DATA.keymap_editor.outputs?.[layer.map]?.[key]??'';
    const conflicts=binding?explicitHotkeyConflicts(binding.trigger,key):[];
    const locked=!binding||binding.trigger==='Home';
    input.dataset.locked=locked?'1':'0';
    input.disabled=locked;
    if(!binding){input.title=t('ui.output.layer_no_trigger');input.placeholder=t('ui.output.no_trigger');}
    else if(locked){input.title=t('ui.output.layer_home_locked');input.placeholder=t('ui.output.empty_layer');}
    else if(conflicts.length){
      const description=explicitHotkeyConflictDescription(conflicts);
      input.dataset.storedValue=input.value;
      input.dataset.occupied='1';
      input.dataset.locked='1';
      input.disabled=true;
      input.value=description;
      row.classList.add('occupied');
      input.title=t('ui.output.conflict_tooltip',{description});
    }
    const update=()=>row.classList.toggle('hasOverride',!!input.value&&input.dataset.locked!=='1'&&input.dataset.occupied!=='1');
    input.addEventListener('input',update);update();
    row.append(caption,input);namedHost.appendChild(row);
  }
  document.getElementById('namedOutputSection').hidden=!namedHost.childElementCount;
  document.querySelector('.outputEditorBox').classList.toggle('namedOutputsActive',!!namedHost.childElementCount);
  clearTimeout(resetOutputEditorKey._noticeTimer);
  setBackendMessage('outputEditorStatus','');
  document.getElementById('outputEditorModal').classList.add('on');
  document.getElementById('outputEditorModal').setAttribute('aria-hidden','false');
}
function closeOutputEditor(){
  if(outputEditorBusy)return;
  clearTimeout(resetOutputEditorKey._noticeTimer);
  outputEditorItem=null;
  document.querySelector('.outputEditorBox').classList.remove('namedOutputsActive');
  const modal=document.getElementById('outputEditorModal');modal.classList.remove('on');
  modal.setAttribute('aria-hidden','true');
}
function resetOutputEditorKey(){
  if(outputEditorBusy||!outputEditorItem)return;
  for(const input of document.querySelectorAll('#outputEditorFields input, #namedOutputFields input')){
    if(input.disabled)continue;
    input.value='';
    input.dispatchEvent(new Event('input',{bubbles:true}));
  }
  clearTimeout(resetOutputEditorKey._noticeTimer);
  setBackendMessage('outputEditorStatus',t('ui.output.reset_status'),'resetHint');
  resetOutputEditorKey._noticeTimer=setTimeout(()=>{
    const notice=document.getElementById('outputEditorStatus');
    if(notice?.classList.contains('resetHint'))setBackendMessage('outputEditorStatus','');
  },5000);
}
function setOutputEditorBusy(busy,message=''){
  clearTimeout(resetOutputEditorKey._noticeTimer);
  outputEditorBusy=busy;
  for(const id of ['outputEditorSave','outputEditorCancel','outputEditorClose','outputEditorReset'])document.getElementById(id).disabled=busy;
  for(const input of document.querySelectorAll('#outputEditorFields input, #namedOutputFields input'))input.disabled=busy||input.dataset.locked==='1';
  setBackendMessage('outputEditorStatus',message,busy?'pending':'');
}
async function saveOutputEditor(){
  if(outputEditorBusy||!outputEditorItem)return;
  const values={},custom={};
  for(const input of document.querySelectorAll('#outputEditorFields input, #namedOutputFields input')){
    const value=input.dataset.occupied==='1'?(input.dataset.storedValue||''):input.value;
    if(value.length>64||/[\u0000-\u001f\u007f]/.test(value)){
      setBackendMessage('outputEditorStatus','Gli output non possono contenere caratteri di controllo o nuove righe.','error');return;
    }
    if(input.dataset.map)custom[input.dataset.map]=value;
    else values[input.dataset.layer]=value;
  }
  values.custom=custom;
  setOutputEditorBusy(true,'Verifica hash, validazione AHK, rebuild e rollback…');
  try{
    const payload=await encodeTextPayload(JSON.stringify(values));
    const requestId=createActionRequestId();
    window.location.href=actionProtocolUri('keymap-output',{
      request_id:requestId,
      physical_id:String(outputEditorItem.physical_id||''),
      source_file_hash:DATA.keymap_editor.file_hash,
      payload
    });
    waitForActionBackend(requestId,ack=>{
      if(!ack?.ok){setOutputEditorBusy(false);setBackendMessage('outputEditorStatus',ack?.message||'Salvataggio non confermato.','error');return;}
      setOutputEditorBusy(false);
      setBackendMessage('outputEditorStatus',`✓ ${ack.message||'Output salvati.'}`,'success');
      setTimeout(reloadMapAfterHotkeyChange,420);
    });
  }catch(error){setOutputEditorBusy(false);setBackendMessage('outputEditorStatus',error?.message||String(error),'error')}
}

function renderDetail(matches,key){
  const d=document.getElementById('detail');
  const item=keyboardLayoutItem(key)||mouseLayoutItem(key);
  let html=`<div class="detailTitle">${esc(keyDisplayName(key))}</div>`;

  if(item?.configurable===false){
    html+=`<div style="margin-top:8px"><span class="chip">Firmware</span> <b>${t('ui.details.firmware')}</b></div>`;
    const firmwareNote=layoutProp(item,'firmware_note','firmwareNote');
    if(firmwareNote){
      html+=`<div class="muted" style="margin-top:8px">${esc(firmwareNote)}</div>`;
    }
    d.innerHTML=html;
    return;
  }

  if(matches.length){
    html+=matches.map((e,index)=>{
      const heldRole=entryUsesKeyAsHeld(e,key)
        ? `<span class="chip">${t('ui.details.held')}</span> `
        : '';
      const excluded=(e.exclusions||[]).filter(Boolean);
      const exclusionChip=excluded.length
        ? ` <span class="chip">Escluso: ${esc(excluded.join(', '))}</span>`
        : '';
      const hardwareChips=entryHardwareLabels(e)
        .map(label=>` <span class="chip">${esc(label)}</span>`)
        .join('');
      const editable=e.kind==='hotkey'&&e.edit_mode==='static_block'&&e.source_hash&&e.source_code;
      const actions=editable
        ? `<div class="detailEntryActions">
            <button class="snippetIconButton hotkeyEditButton" data-entry-index="${index}" type="button" title="${t('ui.details.edit_hotkey')}" aria-label="${t('ui.details.edit_hotkey')}">
              <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L8 18l-4 1 1-4Z"/></svg>
            </button>
            <button class="snippetIconButton delete hotkeyDeleteButton" data-entry-index="${index}" type="button" title="${t('ui.details.delete_hotkey')}" aria-label="${t('ui.details.delete_hotkey')}">
              <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 6h18"/><path d="M8 6V4h8v2"/><path d="M19 6l-1 14H6L5 6"/><path d="M10 11v5M14 11v5"/></svg>
            </button>
          </div>`
        : '';
      const readOnlyHint=(!editable&&e.kind==='hotkey'&&e.edit_reason)
        ? `<div class="hotkeyReadOnlyHint">${esc(e.edit_reason)}</div>`
        : '';
      return `<div class="detailEntry">
        <div class="detailEntryTop">
          <div class="detailEntryMain">${heldRole}<span class="chip">${esc(formatEntryCombo(e))}</span> <span class="chip">${esc(e.context)}</span>${exclusionChip}${hardwareChips} <b>${esc(actionDisplay(e))}</b>${e.action_name?` <span class="muted">(${esc(e.action)})</span>`:''}</div>
          ${actions}
        </div>
        <div class="muted mono detailSource">${sourceHtml(e)} · ${esc(e.raw)}</div>
        ${readOnlyHint}
      </div>`;
    }).join('');
  }else{
    html+=detailAllHotkeysToggle.checked
      ? `<div class="muted" style="margin-top:8px">${t('ui.details.none_associated')}</div>`
      : `<div class="muted" style="margin-top:8px">${t('ui.details.none_current')}</div>`;
  }

  if(item&&(canReassignVirtualInput(item)||virtualInputForItem(item))){
    const alias=virtualInputForItem(item);
    html+=`<div class="outputEditorAction"><div class="virtualInputDetails"><span class="chip">Input virtuale AHK</span><code>${esc(alias?alias.source+' → '+alias.target:'Non attivo · input '+String(item.input||''))}</code></div><button class="secondaryButton" id="openVirtualInput" type="button">${alias?'Modifica riassegnazione…':'Riassegna tasto…'}</button><div class="outputEditorHint">Riassegnazione software AHK, indipendente dal layout hardware.</div></div>`;
  }
  if(item&&isOutputEditableKey(item)&&DATA.keymap_editor?.file){
    const mapKey=outputEditorKeyForItem(item);
    if(mapKey){
      html+=`<div class="outputEditorAction"><button class="secondaryButton" id="openOutputEditor" type="button">${t('ui.details.edit_output')}</button><div class="outputEditorHint">${isNumpadOutputKey(item)?t('ui.details.output_numlock_hint'):t('ui.details.output_hint')}</div></div>`;
    }
  }

  if(/* MAP_VARIANT_MANAGED */allLayersToggle.checked&&activeModifiers.size/* MAP_VARIANT_STANDALONE allLayersToggle.checked MAP_VARIANT_END */){
    html+=`<div class="addHotkeyBox"><div class="addHotkeyText"><b>${t('ui.details.create_hotkey')}</b><span class="muted">${t('ui.details.choose_layer')}</span></div></div>`;
  }else if(currentComboHotkeys(key).length===0){
    html+=`<div class="addHotkeyBox"><div class="addHotkeyText"><b>${esc(currentComboDisplay(key))}</b><span class="muted">${t('ui.details.no_hotkeys_combo')}</span></div><span class="detailActionWrap"><button class="actionButton" id="addHotkeyCurrentButton" type="button" ${addHotkeyCustomBlockReason()?'disabled':''}>${t('ui.details.add_hotkey')}</button></span></div>`;
  }

  d.innerHTML=html;

  const virtualButton=document.getElementById('openVirtualInput');
  if(virtualButton)virtualButton.addEventListener('click',()=>openVirtualInputModal(item));
  const outputButton=document.getElementById('openOutputEditor');
  if(outputButton)outputButton.addEventListener('click',()=>openOutputEditor(item));
  const addButton=document.getElementById('addHotkeyCurrentButton');
  if(addButton){setAddHotkeyBlockHint(addButton,addHotkeyCustomBlockReason());addButton.addEventListener('click',()=>openAddHotkeyModal(key));}

  d.querySelectorAll('.hotkeyEditButton').forEach(button=>{
    button.addEventListener('click',()=>{
      const index=Number(button.dataset.entryIndex);
      const entry=matches[index];
      if(entry)openEditHotkeyModal(entry);
    });
  });
  d.querySelectorAll('.hotkeyDeleteButton').forEach(button=>{
    button.addEventListener('click',()=>{
      const index=Number(button.dataset.entryIndex);
      const entry=matches[index];
      if(entry)openHotkeyDeleteModal(entry);
    });
  });
}
function esc(s){return String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}
function renderTable(){const body=document.getElementById('rows');const arr=filtered().filter(e=>e.kind==='hotkey');body.innerHTML=arr.map(e=>`<tr><td><b>${esc(formatEntryCombo(e))}</b><div class="mono muted">${esc(e.raw)}</div></td><td>${esc(actionDisplay(e))}</td><td>${esc(entryContextDisplay(e))}</td><td>${esc(e.layer)}</td><td class="mono">${sourceHtml(e)}</td></tr>`).join('')}

function snippetSectionsInOrder(){
  const seen=new Set();
  const result=[];

  for(const section of (DATA.snippet_sections||[])){
    if(section&&!seen.has(section)){
      seen.add(section);
      result.push(section);
    }
  }

  for(const s of snippetState){
    if(s.section&&!seen.has(s.section)){
      seen.add(s.section);
      result.push(s.section);
    }
  }

  // Keep the unsectioned group first without changing the order of other groups.
  const unsectioned=result.indexOf('Senza sezione');
  if(unsectioned>0)result.unshift(result.splice(unsectioned,1)[0]);
  return result;
}

function snippetPreviewText(content){
  const text=String(content??'').replace(/\r/g,'');
  const lines=text.split('\n');
  const compact=lines.slice(0,2).join('\n').trim();
  return compact || '—';
}

function selectedSnippet(){
  return snippetState.find(s=>s.id===selectedSnippetId)||null;
}

function updateSnippetToolbar(){
  const button=document.getElementById('addSnippetButton');
  // With no saved snippets, creation is offered by the large onboarding CTA.
  button.hidden=snippetState.length===0;
  button.disabled=snippetOperationPending;
}

function renderSnippets(){
  const container=document.getElementById('snippetsContent');
  const source=document.getElementById('snippetsSource');
  const onboarding=document.getElementById('snippetsEmptyState');
  const isEmpty=snippetState.length===0;
  document.querySelector('#snippetsPane .snippetToolbar').hidden=isEmpty;
  onboarding.hidden=!isEmpty;
  if(isEmpty){
    source.textContent='';
    container.innerHTML='';
    updateSnippetToolbar();
    return;
  }

  if(DATA.snippets_file && DATA.snippets_file_exists){
    const href=`autohotkey-map://open?file=${encodeURIComponent(DATA.snippets_file)}&line=1`;
    source.innerHTML=`${esc(t('ui.source'))}: <a class="sourceLink" href="${href}">${esc(DATA.snippets_file)}</a>`;
  }else{
    source.textContent=`${t('ui.source')}: ${DATA.snippets_file||'AHK/Features/Hotstrings.ahk'}`;
  }

  const q=(currentMapTab==='snippets'?search.value:snippetSearchCache).trim().toLowerCase();
  const filteredSnippets=snippetState.filter(s=>
    !q || [s.trigger,s.section,s.kind,s.content].join(' ').toLowerCase().includes(q)
  );

  if(!filteredSnippets.length){
    container.innerHTML='<div class="snippetEmpty">'+esc(t('ui.snippets.no_matches'))+'</div>';
    updateSnippetToolbar();
    return;
  }

  const groups=new Map();
  for(const section of snippetSectionsInOrder())groups.set(section,[]);
  for(const s of filteredSnippets){
    if(!groups.has(s.section))groups.set(s.section,[]);
    groups.get(s.section).push(s);
  }

  let html='';
  for(const [section,items] of groups){
    if(!items.length)continue;

    items.sort((a,b)=>a.trigger.localeCompare(b.trigger,'it',{sensitivity:'base'}));

    html+=`<section class="snippetSection">
      <div class="snippetSectionHead">
        <b>${esc(section)}</b>
        <span class="snippetSectionCount">${items.length} ${esc(t(items.length===1?'ui.hotstrings.count_one':'ui.stats.snippets'))}</span>
      </div>
      <div class="snippetList">`;

    for(const s of items){
      const selected=s.id===selectedSnippetId?' selected':'';
      html+=`<div class="snippetItem${selected}" data-snippet-id="${esc(s.id)}">
        <div class="snippetTrigger">${esc(s.trigger)}</div>
        <div class="snippetType">${s.kind==='script'?'AHK':esc(t('ui.snippets.text_kind'))}</div>
        <div class="snippetPreview">${esc(snippetPreviewText(s.content))}</div>
        <div class="snippetItemActions">
          <button class="snippetIconButton snippetEditButton" type="button" title="${esc(t('ui.notice.58efa1e8ed'))}" aria-label="${esc(t('ui.notice.58efa1e8ed'))}: ${esc(s.trigger)}">
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L8 18l-4 1 1-4Z"/></svg>
          </button>
          <button class="snippetIconButton delete snippetDeleteButton" type="button" title="${esc(t('ui.delete_snippet'))}" aria-label="${esc(t('ui.delete_snippet'))}: ${esc(s.trigger)}">
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 6h18"/><path d="M8 6V4h8v2"/><path d="M19 6l-1 14H6L5 6"/><path d="M10 11v5M14 11v5"/></svg>
          </button>
        </div>
      </div>`;
    }

    html+='</div></section>';
  }

  container.innerHTML=html;

  container.querySelectorAll('.snippetItem').forEach(el=>{
    el.addEventListener('click',()=>{
      const id=el.getAttribute('data-snippet-id');
      selectedSnippetId=(selectedSnippetId===id)?null:id;
      renderSnippets();
    });
  });

  container.querySelectorAll('.snippetEditButton').forEach(button=>{
    button.addEventListener('click',event=>{
      event.stopPropagation();
      const row=button.closest('.snippetItem');
      const id=row?.getAttribute('data-snippet-id');
      if(!id)return;
      selectedSnippetId=id;
      openSnippetEditor('edit');
    });
  });

  container.querySelectorAll('.snippetDeleteButton').forEach(button=>{
    button.addEventListener('click',event=>{
      event.stopPropagation();
      const row=button.closest('.snippetItem');
      const id=row?.getAttribute('data-snippet-id');
      if(!id)return;
      deleteSnippetById(id);
    });
  });

  updateSnippetToolbar();
}

function setSnippetStatus(text,kind=''){
  const el=document.getElementById('snippetStatus');
  el.textContent=text||'';
  el.className=`snippetStatus${kind?` ${kind}`:''}`;

  clearTimeout(setSnippetStatus._timer);
  if(text&&kind!=='pending'){
    setSnippetStatus._timer=setTimeout(()=>{
      el.textContent='';
      el.className='snippetStatus';
    },3600);
  }
}

function setBackendMessage(id,text='',kind=''){
  const el=document.getElementById(id);
  if(!el)return;
  el.textContent=text||'';
  el.className=`backendMessage${kind?` ${kind}`:''}`;
}

function createSnippetRequestId(){
  return `r${Date.now().toString(36)}_${Math.random().toString(36).slice(2,10)}`;
}

function waitForSnippetBackend(requestId,callback){
  const started=Date.now();
  const timeoutMs=10000;
  let done=false;

  window.__AHKMAP_SNIPPET_ACKS__=window.__AHKMAP_SNIPPET_ACKS__||{};

  function finish(result){
    if(done)return;
    done=true;
    callback(result);
  }

  function poll(){
    if(done)return;

    const existing=window.__AHKMAP_SNIPPET_ACKS__[requestId];
    if(existing){
      if(existing.handler_version && DATA.handler_version &&
         existing.handler_version!==DATA.handler_version){
        finish({
          request_id:requestId,
          ok:false,
          message:`Handler autohotkey-map:// non allineato: v${existing.handler_version} invece di v${DATA.handler_version}. Rigenera la mappa.`
        });
        return;
      }
      finish(existing);
      return;
    }

    if(Date.now()-started>timeoutMs){
      finish({
        request_id:requestId,
        ok:false,
        message:'Nessuna conferma dal backend. Il file non è stato considerato salvato dalla GUI.'
      });
      return;
    }

    const script=document.createElement('script');
    script.async=true;
    script.src=`snippet_ack_${requestId}.js?v=${Date.now()}`;

    script.onload=()=>{
      script.remove();
      const ack=window.__AHKMAP_SNIPPET_ACKS__[requestId];
      if(ack)finish(ack);
      else setTimeout(poll,120);
    };

    script.onerror=()=>{
      script.remove();
      setTimeout(poll,160);
    };

    document.head.appendChild(script);
  }

  setTimeout(poll,140);
}

function populateSnippetSectionSelect(preferred='',allowEmpty=false){
  const sel=document.getElementById('snippetSection');
  const sections=snippetSectionsInOrder();
  sel.innerHTML='';

  if(allowEmpty){
    const empty=document.createElement('option');
    empty.value='';
    empty.textContent='(Scegli sezione)';
    sel.appendChild(empty);
  }

  for(const section of sections){
    const opt=document.createElement('option');
    opt.value=section;
    opt.textContent=section;
    sel.appendChild(opt);
  }

  const add=document.createElement('option');
  add.value='__new__';
  add.textContent='+ Nuova sezione…';
  sel.appendChild(add);

  if(preferred&&sections.includes(preferred))sel.value=preferred;
  else if(allowEmpty)sel.value='';
  else if(sections.length)sel.value=sections[0];
  else sel.value='__new__';

  updateNewSnippetSectionVisibility();
}

function updateNewSnippetSectionVisibility(){
  const isNew=document.getElementById('snippetSection').value==='__new__';
  document.getElementById('snippetNewSectionWrap').style.display=isNew?'flex':'none';
}

function setSnippetEditorBusy(busy,message=''){
  snippetOperationPending=busy;
  const modal=document.getElementById('snippetEditorModal');
  modal.querySelectorAll('input,select,textarea').forEach(el=>{el.disabled=busy});
  document.getElementById('snippetEditorSave').disabled=busy;
  document.getElementById('snippetEditorCancel').disabled=busy;
  document.getElementById('snippetEditorClose').disabled=busy;
  document.getElementById('snippetEditorSave').textContent=busy?'Salvataggio…':t('ui.save_snippet');
  setBackendMessage('snippetEditorError',message,busy?'pending':'');
}

function openSnippetEditor(mode){
  if(!DATA.snippets_file||snippetOperationPending)return;

  const selected=selectedSnippet();
  if(mode==='edit'&&!selected)return;

  const source=mode==='edit'?selected:null;
  editingSnippetOriginal=source?{...source}:null;
  document.getElementById('snippetEditorTitle').textContent=mode==='edit'?t('ui.notice.58efa1e8ed'):t('ui.notice.a989f7242a');
  setBackendMessage('snippetEditorError','');

  // Add starts from a completely clean form even if another snippet is selected.
  populateSnippetSectionSelect(source?.section||'',mode==='add');
  document.getElementById('snippetNewSection').value='';
  document.getElementById('snippetTrigger').value=source?.trigger||'';
  document.getElementById('snippetRequireEnding').checked=source?snippetRequiresEnding(source.options):false;
  document.getElementById('snippetKind').value=source?.kind||'text';
  document.getElementById('snippetContent').value=source?.content||'';

  const modal=document.getElementById('snippetEditorModal');
  modal.classList.add('on');
  modal.setAttribute('aria-hidden','false');
  setTimeout(()=>document.getElementById('snippetTrigger').focus(),0);
}

function closeSnippetEditor(force=false){
  if(snippetOperationPending&&!force)return;
  const modal=document.getElementById('snippetEditorModal');
  modal.classList.remove('on');
  modal.setAttribute('aria-hidden','true');
  editingSnippetOriginal=null;
  setBackendMessage('snippetEditorError','');
}

function snippetEditorSection(){
  const sel=document.getElementById('snippetSection');
  if(sel.value==='__new__')return document.getElementById('snippetNewSection').value.trim();
  return sel.value;
}

function snippetProtocolUri(params){
  const query=Object.entries(params)
    .map(([k,v])=>`${encodeURIComponent(k)}=${encodeURIComponent(String(v??''))}`)
    .join('&');
  return `autohotkey-map://snippet?${query}`;
}

function applyConfirmedSnippetSave(payload,original){
  if(original){
    const target=snippetState.find(s=>s.id===original.id);
    if(target){
      target.section=payload.section;
      target.trigger=payload.trigger;
      target.kind=payload.kind;
      target.content=payload.content;
      target.options=payload.options;
    }
    selectedSnippetId=original.id;
  }else{
    const id=`${payload.trigger}@client-${Date.now()}`;
    snippetState.push({
      id,
      section:payload.section,
      trigger:payload.trigger,
      options:payload.options,
      kind:payload.kind,
      content:payload.content,
      source:DATA.snippets_file,
      start_line:0,
      end_line:0
    });
    selectedSnippetId=id;
  }
}

function snippetRequiresEnding(options){
  const stars=String(options||'').match(/\*0?/g)||[];
  return !stars.length||stars[stars.length-1]==='*0';
}
function snippetEndingOptions(options,required){
  const raw=String(options??'');
  const framed=raw.startsWith(':')&&raw.endsWith(':')?raw:':'+raw+':';
  if(snippetRequiresEnding(framed)===required)return framed;
  return ':'+(required?'':'*')+framed.slice(1,-1).replace(/\*0?/g,'')+':';
}
function saveSnippetEditor(){
  if(snippetOperationPending)return;

  const section=snippetEditorSection();
  const trigger=document.getElementById('snippetTrigger').value.trim();
  const kind=document.getElementById('snippetKind').value;
  const content=document.getElementById('snippetContent').value.replace(/\r\n/g,'\n');

  setBackendMessage('snippetEditorError','');

  if(!section){
    setBackendMessage('snippetEditorError','Scegli o inserisci una sezione.','error');
    return;
  }
  if(!trigger){
    setBackendMessage('snippetEditorError','Inserisci il trigger della hotstring.','error');
    return;
  }
  if(trigger.includes('\n')||trigger.includes('::')){
    setBackendMessage('snippetEditorError','Il trigger non può contenere righe multiple o "::".','error');
    return;
  }
  if(!content.trim()){
    setBackendMessage('snippetEditorError','Inserisci il contenuto della hotstring.','error');
    return;
  }
  if(content.length>10000){
    setBackendMessage('snippetEditorError','Hotstring troppo lunga per l’editor rapido (max 10.000 caratteri).','error');
    return;
  }

  const original=editingSnippetOriginal?{...editingSnippetOriginal}:null;
  const duplicate=snippetState.find(s=>
    s.trigger.toLowerCase()===trigger.toLowerCase() &&
    (!original||s.id!==original.id)
  );
  if(duplicate){
    setBackendMessage('snippetEditorError',`Esiste già una hotstring con trigger ${duplicate.trigger}.`,'error');
    return;
  }

  const payload={
    op:original?'edit':'add',
    old_trigger:original?.trigger||'',
    section,
    trigger,
    kind,
    content,
    options:snippetEndingOptions(original?.options||':*:',document.getElementById('snippetRequireEnding').checked),
    require_ending:document.getElementById('snippetRequireEnding').checked
  };
  const requestId=createSnippetRequestId();

  setSnippetEditorBusy(true,'Salvataggio e verifica del file…');

  window.location.href=snippetProtocolUri({
    ...payload,
    request_id:requestId
  });

  waitForSnippetBackend(requestId,ack=>{
    if(!ack?.ok){
      setSnippetEditorBusy(false);
      setBackendMessage(
        'snippetEditorError',
        ack?.message||'Salvataggio non confermato dal backend.',
        'error'
      );
      return;
    }

    // The GUI changes only after the handler has written and re-read Snippets.ahk.
    applyConfirmedSnippetSave(payload,original);
    DATA.snippets_file_exists=true;
    setSnippetEditorBusy(false);
    setBackendMessage('snippetEditorError',`✓ ${ack.message||'Salvato nel file base.'}`,'success');

    setTimeout(()=>{
      closeSnippetEditor(true);
      renderSnippets();
      renderStats();
      setSnippetStatus(`✓ ${ack.message||'Salvato nel file base.'}`,'success');
    },320);
  });
}

function setSnippetDeleteBusy(busy,message=''){
  snippetOperationPending=busy;
  document.getElementById('snippetDeleteConfirm').disabled=busy;
  document.getElementById('snippetDeleteCancel').disabled=busy;
  document.getElementById('snippetDeleteClose').disabled=busy;
  document.getElementById('snippetDeleteConfirm').textContent=busy?'Eliminazione…':'Elimina';
  setBackendMessage('snippetDeleteError',message,busy?'pending':'');
}

function openSnippetDeleteModal(id){
  if(snippetOperationPending)return;
  const s=snippetState.find(x=>x.id===id)||null;
  if(!s||!DATA.snippets_file)return;

  pendingDeleteSnippet={...s};
  document.getElementById('snippetDeleteMessage').innerHTML=
    `Vuoi eliminare definitivamente la hotstring <b class="mono">${esc(s.trigger)}</b>?`;
  setBackendMessage('snippetDeleteError','');

  const modal=document.getElementById('snippetDeleteModal');
  modal.classList.add('on');
  modal.setAttribute('aria-hidden','false');
  setTimeout(()=>document.getElementById('snippetDeleteConfirm').focus(),0);
}

function closeSnippetDeleteModal(force=false){
  if(snippetOperationPending&&!force)return;
  const modal=document.getElementById('snippetDeleteModal');
  modal.classList.remove('on');
  modal.setAttribute('aria-hidden','true');
  pendingDeleteSnippet=null;
  setBackendMessage('snippetDeleteError','');
}

function deleteSnippetById(id){
  openSnippetDeleteModal(id);
}

function confirmSnippetDelete(){
  if(snippetOperationPending||!pendingDeleteSnippet)return;

  const s={...pendingDeleteSnippet};
  const requestId=createSnippetRequestId();
  setSnippetDeleteBusy(true,'Eliminazione e verifica del file…');

  window.location.href=snippetProtocolUri({
    op:'delete',
    old_trigger:s.trigger,
    request_id:requestId
  });

  waitForSnippetBackend(requestId,ack=>{
    if(!ack?.ok){
      setSnippetDeleteBusy(false);
      setBackendMessage(
        'snippetDeleteError',
        ack?.message||'Eliminazione non confermata dal backend.',
        'error'
      );
      return;
    }

    snippetState=snippetState.filter(x=>x.id!==s.id);
    if(selectedSnippetId===s.id)selectedSnippetId=null;

    setSnippetDeleteBusy(false);
    setBackendMessage('snippetDeleteError',`✓ ${ack.message||'Hotstring eliminata.'}`,'success');

    setTimeout(()=>{
      closeSnippetDeleteModal(true);
      renderSnippets();
      renderStats();
      setSnippetStatus(`✓ ${ack.message||'Hotstring eliminata dal file base.'}`,'success');
    },320);
  });
}

function renderStats(){
  const hot=DATA.entries.filter(e=>e.kind==='hotkey'&&entryMatchesActiveDevice(e));
  const sys=DATA.entries.filter(e=>e.kind==='system'&&entryMatchesActiveDevice(e));
  const conflicts=(DATA.conflicts||[]).filter(entryMatchesActiveDevice);
  document.getElementById('stats').innerHTML=`<div class="stat"><b>${hot.length}</b><span>${t("ui.stats.hotkeys_found")}</span></div><div class="stat"><b>${sys.length}</b><span>${t("ui.stats.native_mappings")}</span></div><div class="stat"><b>${snippetState.length}</b><span>${t("ui.stats.snippets")}</span></div><div class="stat"><b>${DATA.files.length}</b><span>${t("ui.stats.ahk_files")}</span></div><div class="stat"><b>${conflicts.length}</b><span>${t("ui.stats.exact_duplicates")}</span></div>`;
}
function renderConflicts(){
  const c=document.getElementById('conflicts');
  const conflicts=(DATA.conflicts||[]).filter(entryMatchesActiveDevice);
  document.getElementById('conflictCard').hidden=!conflicts.length;
  if(!conflicts.length){c.replaceChildren();return;}
  c.innerHTML=conflicts.map(x=>{
    const hardware=entryHardwareLabels(x);
    const hwText=hardware.length?` · ${esc(hardware.join(' · '))}`:'';
    return `<div class="warn" style="margin:5px 0"><b>${esc(formatComboText(x.combo))}</b> · ${esc(x.context)}${hwText} — ${esc(t('ui.conflicts.definitions',{count:x.count}))} <span class="muted">${esc(x.sources.join(', '))}</span></div>`;
  }).join('');
}
function rerender(){
  renderKeyboard();
  renderMouse();
  renderTable();

  if(selectedKey){
    detailScopeToggleWrap.classList.toggle('hidden',!keyIsConfigurable(selectedKey));
    renderDetail(detailKeyMatches(selectedKey),selectedKey);
  }else{
    detailScopeToggleWrap.classList.add('hidden');
    document.getElementById('detail').innerHTML='<span class="muted">'+t('ui.details.pick_key')+'</span>';
  }
}
function setMapTab(name){
  const previous=currentMapTab;
  if(previous==='snippets')snippetSearchCache=search.value;
  else mapSearchCache=search.value;

  const keyboardOn=name==='keyboard';
  const mouseOn=name==='mouse' && DATA.show_mouse_map;
  const snippetsOn=name==='snippets';

  currentMapTab=snippetsOn?'snippets':(mouseOn?'mouse':'keyboard');

  document.getElementById('keyboardTab').classList.toggle('on',keyboardOn&&!snippetsOn&&!mouseOn);
  document.getElementById('mouseTab').classList.toggle('on',mouseOn);
  document.getElementById('snippetsTab').classList.toggle('on',snippetsOn);

  document.getElementById('keyboardPane').classList.toggle('on',keyboardOn&&!snippetsOn&&!mouseOn);
  document.getElementById('mousePane').classList.toggle('on',mouseOn);
  document.getElementById('snippetsPane').classList.toggle('on',snippetsOn);

  layerControls.style.display=snippetsOn?'none':'';
  contextControls.style.display=snippetsOn?'none':'';
  document.getElementById('detailCard').style.display=snippetsOn?'none':'';
  document.getElementById('conflictCard').style.display=snippetsOn?'none':'';
  document.getElementById('combinationsCard').style.display=snippetsOn?'none':'';

  search.value=snippetsOn?snippetSearchCache:mapSearchCache;
  search.placeholder=snippetsOn?t('ui.search_snippets'):t('ui.search_combinations_output_files');
  updateDeviceToolbar();

  if(snippetsOn)renderSnippets();
  else rerender();
}

function init(){
  {
    const generated=new Date(DATA.generated_at);

    let generatedLabel=DATA.generated_at;
    if(!Number.isNaN(generated.getTime())){
      const pad=n=>String(n).padStart(2,'0');
      generatedLabel=
        `${pad(generated.getDate())}/${pad(generated.getMonth()+1)}/${generated.getFullYear()} ` +
        `${pad(generated.getHours())}:${pad(generated.getMinutes())}:${pad(generated.getSeconds())}`;
    }

    document.getElementById('mapVersionBadge').textContent=
      DATA.hotkey_map_version?`Map ${DATA.hotkey_map_version}`:'Map ?';
    document.getElementById('subtitle').dataset.generatedLabel=generatedLabel;
    document.getElementById('subtitle').textContent=
      `${t('ui.last_updated')}: ${generatedLabel}`;
  }
  initGeneralSettings();
  updateEmptyDeviceViews();
  document.getElementById('emptyKeyboardCreate').addEventListener('click',()=>startEmptyDeviceCreation('keyboard'));
  document.getElementById('emptyMouseCreate').addEventListener('click',()=>startEmptyDeviceCreation('mouse'));
  document.getElementById('projectFilesButton').addEventListener('click',openProjectFilesModal);
  document.getElementById('activeDeviceButton').addEventListener('click',()=>ensureHardwareFresh(currentDeviceKind(),'selector'));
  initKeyboardConfigurator();
  initMouseConfigurator();
  document.getElementById('deviceSelectClose').addEventListener('click',closeDeviceSelectModal);
  document.getElementById('deviceSelectCancel').addEventListener('click',closeDeviceSelectModal);
  document.getElementById('deviceSelectCreate').addEventListener('click',createDeviceFromSelector);
  for(const id of ['deviceQuickDeleteClose','deviceQuickDeleteCancel'])document.getElementById(id).addEventListener('click',closeDeviceQuickDelete);
  document.getElementById('deviceQuickDeleteConfirm').addEventListener('click',confirmDeviceQuickDelete);
  document.getElementById('deviceQuickDeleteModal').addEventListener('click',e=>{if(e.target.id==='deviceQuickDeleteModal')closeDeviceQuickDelete()});
  document.getElementById('deviceSelectModal').addEventListener('click',e=>{
    if(e.target.id==='deviceSelectModal')closeDeviceSelectModal();
  });
  try{
    const raw=sessionStorage.getItem('ahkmap_resume_after_refresh');
    if(raw){
      sessionStorage.removeItem('ahkmap_resume_after_refresh');
      const pending=JSON.parse(raw);
      setTimeout(()=>{
        if(pending?.resume==='configurator'){if(pending.kind==='mouse')openMouseConfigurator();else openKeyboardConfigurator();}
        else if(pending?.resume==='selector')openDeviceSelectModal(pending?.kind||currentDeviceKind());
      },80);
    }
  }catch(_){
    try{sessionStorage.removeItem('ahkmap_resume_after_refresh')}catch(__){}
  }
  document.getElementById('contextAppSearch').addEventListener('input',renderContextApps);
  document.getElementById('refreshContextApps').addEventListener('click',loadContextApps);
  document.getElementById('createContextButton').addEventListener('click',createContextFile);
  document.getElementById('contextModalClose').addEventListener('click',closeContextModal);
  document.getElementById('contextModalCancel').addEventListener('click',closeContextModal);
  document.getElementById('contextModal').addEventListener('click',e=>{
    if(e.target.id==='contextModal')closeContextModal();
  });

  document.getElementById('projectFileSearch').addEventListener('input',renderProjectFileTree);
  document.getElementById('toggleNewAhkPanel').addEventListener('click',()=>toggleNewAhkPanel());
  document.getElementById('newAhkFolder').addEventListener('change',updateNewAhkIncludeDefault);
  document.getElementById('createNewAhk').addEventListener('click',createNewAhkFile);
  document.getElementById('cancelNewAhk').addEventListener('click',()=>toggleNewAhkPanel(false));
  document.getElementById('projectFilesClose').addEventListener('click',closeProjectFilesModal);
  document.getElementById('projectFilesModal').addEventListener('click',e=>{
    if(e.target.id==='projectFilesModal')closeProjectFilesModal();
  });

  document.getElementById('versionAhkUp').addEventListener('click',()=>incrementVersionField('versionAhk'));
  document.getElementById('versionMapUp').addEventListener('click',()=>incrementVersionField('versionMap'));
  document.getElementById('versionSchemaUp').addEventListener('click',incrementSchemaField);
  document.getElementById('saveVersions').addEventListener('click',saveVersions);
  document.getElementById('versionModalClose').addEventListener('click',closeVersionModal);
  document.getElementById('versionModalCancel').addEventListener('click',closeVersionModal);
  document.getElementById('versionModal').addEventListener('click',e=>{
    if(e.target.id==='versionModal')closeVersionModal();
  });

  const rebuildButton=document.getElementById('rebuildMapButton');
  if(rebuildButton&&!DATA.show_rebuild_button)rebuildButton.style.display='none';

  const visualEntries=DATA.entries.filter(e=>e.kind==='hotkey'||e.kind==='system');

  optionize(contextSel,unique(visualEntries.map(e=>e.context)),t('ui.all_contexts'),true);
  if([...contextSel.options].some(o=>o.value==='Global'))contextSel.value='Global';
  let restoredContext='',restoredTab='',restoredModifiers=null,restoredAllLayers=null;
  try{
    restoredContext=sessionStorage.getItem('ahkmap_hotkey_view_context')||'';
    restoredTab=sessionStorage.getItem('ahkmap_hotkey_view_tab')||'';
    restoredModifiers=JSON.parse(sessionStorage.getItem('ahkmap_hotkey_view_modifiers')||'null');
    restoredAllLayers=sessionStorage.getItem('ahkmap_hotkey_view_all_layers');
    sessionStorage.removeItem('ahkmap_hotkey_view_context');
    sessionStorage.removeItem('ahkmap_hotkey_view_tab');
    sessionStorage.removeItem('ahkmap_hotkey_view_modifiers');
    sessionStorage.removeItem('ahkmap_hotkey_view_all_layers');
  }catch(_){}
  if(window.location.hash.startsWith('#ahkmap-view-state=')){
    try{
      const previous=JSON.parse(decodeURIComponent(window.location.hash.slice('#ahkmap-view-state='.length)));
      if(!restoredContext)restoredContext=String(previous.context||'');
      if(!restoredTab)restoredTab=String(previous.tab||'');
      if(!Array.isArray(restoredModifiers))restoredModifiers=previous.modifiers;
      if(restoredAllLayers===null&&typeof previous.allLayers==='boolean')restoredAllLayers=String(previous.allLayers);
    }catch(_){}
  }
  if(!restoredContext&&window.location.hash.startsWith('#ahkmap-view-context=')){
    try{restoredContext=decodeURIComponent(window.location.hash.slice('#ahkmap-view-context='.length))}catch(_){}
  }
  if(restoredContext&&[...contextSel.options].some(o=>o.value===restoredContext))contextSel.value=restoredContext;
  contextSel.dataset.lastValue=contextSel.value;

  contextSel.addEventListener('change',()=>{
    if(contextSel.value==='__new_context__'){
      contextSel.value=contextSel.dataset.lastValue||'Global';
      openContextModal();
      return;
    }
    contextSel.dataset.lastValue=contextSel.value;
    rerender();
  });
  search.addEventListener('input',()=>{
    if(currentMapTab==='snippets')renderSnippets();
    else rerender();
  });
  detailAllHotkeysToggle.addEventListener('change',rerender);

  document.getElementById('keyboardTab').addEventListener('click',()=>setMapTab('keyboard'));
  document.getElementById('mouseTab').addEventListener('click',()=>setMapTab('mouse'));
  document.getElementById('snippetsTab').addEventListener('click',()=>setMapTab('snippets'));

  document.getElementById('addSnippetButton').addEventListener('click',()=>openSnippetEditor('add'));
  document.getElementById('emptySnippetCreate').addEventListener('click',()=>openSnippetEditor('add'));
  document.getElementById('snippetSection').addEventListener('change',updateNewSnippetSectionVisibility);
  document.getElementById('snippetEditorSave').addEventListener('click',saveSnippetEditor);
  document.getElementById('snippetEditorClose').addEventListener('click',closeSnippetEditor);
  document.getElementById('snippetEditorCancel').addEventListener('click',closeSnippetEditor);
  document.getElementById('snippetEditorModal').addEventListener('click',e=>{
    if(e.target.id==='snippetEditorModal')closeSnippetEditor();
  });

  document.getElementById('snippetDeleteConfirm').addEventListener('click',confirmSnippetDelete);
  document.getElementById('snippetDeleteCancel').addEventListener('click',()=>closeSnippetDeleteModal());
  document.getElementById('snippetDeleteClose').addEventListener('click',()=>closeSnippetDeleteModal());
  document.getElementById('snippetDeleteModal').addEventListener('click',e=>{
    if(e.target.id==='snippetDeleteModal')closeSnippetDeleteModal();
  });

  // AHK editor: literal Tab, and Enter preserves the current line's indentation.
  // Shift+Tab stays keyboard navigation; do not infer syntax or reformat existing code.
  document.getElementById('addHotkeyCode').addEventListener('keydown',event=>{
    const editor=event.currentTarget;
    if(event.defaultPrevented||event.isComposing||editor.disabled||editor.readOnly||event.shiftKey||event.ctrlKey||event.altKey||event.metaKey)return;
    if(event.key==='Enter'){
      const before=editor.value.slice(0,editor.selectionStart);
      const indent=before.slice(before.lastIndexOf('\n')+1).match(/^[\t ]*/)[0];
      if(!indent)return; // Keep native newline behavior on unindented lines.
      event.preventDefault();
      const text='\n'+indent;
      // Chromium/WebView2 insertText keeps the native undo history when supported.
      try{if(document.execCommand('insertText',false,text))return;}catch(_){/* fallback */}
      editor.setRangeText(text,editor.selectionStart,editor.selectionEnd,'end');
      editor.dispatchEvent(new Event('input',{bubbles:true}));
      return;
    }
    if(event.key!=='Tab')return;
    event.preventDefault();
    editor.setRangeText('\t',editor.selectionStart,editor.selectionEnd,'end');
    editor.dispatchEvent(new Event('input',{bubbles:true}));
  });
  document.getElementById('copyHotkeySnippet').addEventListener('click',copyHotkeySnippet);
  document.getElementById('layerManagerButton').addEventListener('click',openLayerManager);
  document.getElementById('layerManagerSave').addEventListener('click',saveLayerManager);
  document.getElementById('layerManagerAddTrigger').addEventListener('click',addLayerManagerTrigger);
  wireVisualLayerCreate();
  document.getElementById('newLayerClose').addEventListener('click',closeNewLayerModal);
  document.getElementById('newLayerCancel').addEventListener('click',closeNewLayerModal);
  document.getElementById('newLayerConfirm').addEventListener('click',confirmNewLayer);
  document.getElementById('newLayerName').addEventListener('focus',e=>{
    e.target.classList.remove('newLayerInvalid');
  });
  document.getElementById('newLayerModal').addEventListener('click',e=>{if(e.target.id==='newLayerModal')closeNewLayerModal()});
  document.getElementById('layerManagerClose').addEventListener('click',closeLayerManager);
  document.getElementById('layerManagerCancel').addEventListener('click',closeLayerManager);
  document.getElementById('layerManagerModal').addEventListener('click',e=>{if(e.target.id==='layerManagerModal')closeLayerManager();});
  document.getElementById('virtualInputSave').addEventListener('click',()=>saveVirtualInput(false));
  document.getElementById('virtualInputRemove').addEventListener('click',()=>saveVirtualInput(true));
  document.getElementById('virtualInputCancel').addEventListener('click',closeVirtualInputModal);
  document.getElementById('virtualInputClose').addEventListener('click',closeVirtualInputModal);
  document.getElementById('virtualInputModal').addEventListener('click',e=>{if(e.target.id==='virtualInputModal')closeVirtualInputModal()});
  document.getElementById('outputEditorSave').addEventListener('click',saveOutputEditor);
  document.getElementById('outputEditorReset').addEventListener('click',resetOutputEditorKey);
  document.getElementById('outputEditorCancel').addEventListener('click',closeOutputEditor);
  document.getElementById('outputEditorClose').addEventListener('click',closeOutputEditor);
  document.getElementById('outputEditorModal').addEventListener('click',event=>{if(event.target.id==='outputEditorModal')closeOutputEditor()});
  document.getElementById('saveHotkeyEditor').addEventListener('click',saveHotkeyEditor);
  document.getElementById('openHotkeyFile').addEventListener('click',openSelectedHotkeyFile);
  document.getElementById('addHotkeyContext').addEventListener('change',e=>{
    if(hotkeyEditorMode==='add'){
      hotkeyTargetContext=e.target.value;
      const file=document.getElementById('addHotkeyFile').value;
      document.getElementById('addHotkeyContextInfo').textContent=hotkeyTargetContext
        ? t('ui.hotkey.destination_file',{context:hotkeyTargetContext,file:file==='__new__'?t('ui.hotkey.new_file'):file})
        : t('ui.hotkey.destination_select');
    }
  });
  document.getElementById('addHotkeyCategory').addEventListener('change',()=>{
    populateHotkeyFileSelect();refreshHotkeyContextInfo();
  });
  document.getElementById('addHotkeyFile').addEventListener('change',hotkeyFileSelectionChanged);
  document.getElementById('addHotkeyNewFolder').addEventListener('change',e=>{
    document.getElementById('addHotkeyNewInclude').checked=!['AHK/Lib','AHK/Features'].includes(e.target.value);
  });
  document.getElementById('hotkeyContextNoticeOk').addEventListener('click',closeHotkeyContextNotice);
  document.getElementById('addHotkeyClose').addEventListener('click',()=>closeAddHotkeyModal());
  document.getElementById('addHotkeyCancel').addEventListener('click',()=>closeAddHotkeyModal());
  document.getElementById('addHotkeyModal').addEventListener('click',e=>{
    if(e.target.id==='addHotkeyModal')closeAddHotkeyModal();
  });
  document.getElementById('hotkeyDeleteConfirm').addEventListener('click',confirmHotkeyDelete);
  document.getElementById('hotkeyDeleteCancel').addEventListener('click',()=>closeHotkeyDeleteModal());
  document.getElementById('hotkeyDeleteClose').addEventListener('click',()=>closeHotkeyDeleteModal());
  document.getElementById('hotkeyDeleteModal').addEventListener('click',e=>{
    if(e.target.id==='hotkeyDeleteModal')closeHotkeyDeleteModal();
  });
  document.addEventListener('keydown',e=>{
    const target=e.target;
    const tag=(target?.tagName||'').toLowerCase();
    const isTyping=tag==='input'||tag==='textarea'||tag==='select'||target?.isContentEditable;
    const deleteModal=document.getElementById('snippetDeleteModal');
    const editorModal=document.getElementById('snippetEditorModal');
    const hotkeyModal=document.getElementById('addHotkeyModal');
    const hotkeyDeleteModal=document.getElementById('hotkeyDeleteModal');
    const projectFilesModal=document.getElementById('projectFilesModal');
    const versionModal=document.getElementById('versionModal');
    const contextModal=document.getElementById('contextModal');
    const deviceSelectModal=document.getElementById('deviceSelectModal');

    if(e.key==='Escape'){
      if(document.getElementById('generalSettingsModal').classList.contains('on')){e.preventDefault();closeGeneralSettings();return;}
      if(document.getElementById('hotkeyContextNoticeModal').classList.contains('on')){
        e.preventDefault();closeHotkeyContextNotice();
      }else if(document.getElementById('layoutDiscardModal').classList.contains('on')){
        e.preventDefault();closeLayoutDiscardModal();
      }else if(document.getElementById('newLayerModal').classList.contains('on')){
        e.preventDefault();closeNewLayerModal();
      }else if(document.getElementById('layerManagerModal').classList.contains('on')){
        e.preventDefault();closeLayerManager();
      }else if(deviceSelectModal.classList.contains('on')){
        e.preventDefault();
        closeDeviceSelectModal();
      }else if(contextModal.classList.contains('on')){
        e.preventDefault();
        closeContextModal();
      }else if(projectFilesModal.classList.contains('on')){
        e.preventDefault();
        closeProjectFilesModal();
      }else if(versionModal.classList.contains('on')){
        e.preventDefault();
        closeVersionModal();
      }else if(hotkeyDeleteModal.classList.contains('on')){
        e.preventDefault();
        closeHotkeyDeleteModal();
      }else if(deleteModal.classList.contains('on')){
        e.preventDefault();
        closeSnippetDeleteModal();
      }else if(editorModal.classList.contains('on')){
        e.preventDefault();
        closeSnippetEditor();
      }else if(hotkeyModal.classList.contains('on')){
        e.preventDefault();
        closeAddHotkeyModal();
      }
      return;
    }

    if(e.ctrlKey&&e.key==='Enter'&&hotkeyModal.classList.contains('on')&&!contextModal.classList.contains('on')){
      e.preventDefault();
      saveHotkeyEditor();
      return;
    }
    if(e.ctrlKey&&e.key==='Enter'&&editorModal.classList.contains('on')){
      e.preventDefault();
      saveSnippetEditor();
      return;
    }

    if(e.key==='\\'&&!isTyping&&projectFilesModal.classList.contains('on')){
      e.preventDefault();
      const projectSearch=document.getElementById('projectFileSearch');
      projectSearch.focus();
      projectSearch.select();
      return;
    }

    if(e.key==='\\'&&!isTyping
      &&!deleteModal.classList.contains('on')
      &&!hotkeyDeleteModal.classList.contains('on')
      &&!editorModal.classList.contains('on')
      &&!hotkeyModal.classList.contains('on')
      &&!projectFilesModal.classList.contains('on')
      &&!versionModal.classList.contains('on')
      &&!contextModal.classList.contains('on')
      &&!deviceSelectModal.classList.contains('on')){
      e.preventDefault();
      search.focus();
      search.select();
    }
  });

  window.addEventListener('resize',()=>{
    if(currentMapTab==='keyboard')rerender();
  });
  if(typeof ResizeObserver!=='undefined'){
    const keyboardResizeObserver=new ResizeObserver(()=>fitMainKeyboardMap());
    keyboardResizeObserver.observe(document.getElementById('keyboardWrap'));
  }

  allLayersToggle.addEventListener('change',()=>{
    if(allLayersToggle.checked)activeModifiers.clear();
    selectedKey=null;
    updateLayerIndicator();
    rerender();
  });

  if(Array.isArray(restoredModifiers)){
    // A user may have moved a custom map to a different trigger during the
    // previous save. Never reselect a now-unbound trigger on page reload.
    const valid=new Set(layout.map(item=>modifierDefForItem(item,layoutItemInput(item))?.token).filter(Boolean));
    activeModifiers.clear();
    for(const token of restoredModifiers){
      if(typeof token==='string'&&valid.has(token))activeModifiers.add(token);
    }
  }
  if(restoredAllLayers==='true'||restoredAllLayers==='false')allLayersToggle.checked=restoredAllLayers==='true';
  if(allLayersToggle.checked)activeModifiers.clear();
  updateLayerIndicator();
  renderStats();
  renderConflicts();
  renderSnippets();
  rerender();
  setMapTab(['keyboard','mouse','snippets'].includes(restoredTab)?restoredTab:'keyboard');
}
init();
