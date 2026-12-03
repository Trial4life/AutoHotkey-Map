"""Explicit character key metadata, independent of the selected language profile.
No guessed hardware scan codes. Old layouts retain their inferred role.
"""
import re
import unicodedata

# Common literal inputs supported by the v1 dynamic output engine and v2
# static writer. Additional native glyphs can be used as layer outputs.
CUSTOM_INPUT = r"[a-zA-Z0-9àèéìòù,.'\\+\-]"
TOKEN = re.compile(CUSTOM_INPUT + r'\Z', re.I)
PID = re.compile(r'[A-Za-z0-9_.-]{1,80}\Z')
LAYERS = ('shift','altgr','shift_altgr')


def explicit_native(item):
    if item.get('character_output') is not True or item.get('configurable') is False:
        return {}
    return {'base':item.get('input',''), **{k:v for k,v in item.get('character_layers',{}).items() if k in LAYERS and v is not None}}


def validate_character_metadata(layout):
    if layout.get('type')!='keyboard':return
    for item in layout.get('keys',[]):
        if not isinstance(item,dict):raise ValueError('Invalid keyboard key')
        if 'character_output' in item and type(item['character_output']) is not bool:
            raise ValueError('Character output role must be boolean')
        layers=item.get('character_layers',{})
        if not isinstance(layers,dict) or set(layers)-set(LAYERS):
            raise ValueError('Invalid character layers')
        for v in layers.values():
            if v is not None and (not isinstance(v,str) or len(unicodedata.normalize('NFC',v))!=1 or not v.isprintable() or v.isspace()):
                raise ValueError('Character layer requires one printable character')
        if item.get('character_output') is True:
            if (item.get('configurable') is False or item.get('iso_enter') or item.get('alt_gr') or
                not isinstance(item.get('input'),str) or not TOKEN.fullmatch(item['input']) or
                not isinstance(item.get('physical_id'),str) or not PID.fullmatch(item['physical_id'])):
                raise ValueError('Character output requires a supported single AHK character input and physical ID')


def extend_character_parser(parser):
    old=parser._effective_input_layers_for_physical_id
    def effective(layout,profile,pid):
        item=next((k for k in layout.get('keys',[]) if k.get('physical_id')==pid),None)
        if item and item.get('character_output') is False:return {}
        if item and item.get('character_output') is True:return explicit_native(item)
        return old(layout,profile,pid)
    parser._effective_input_layers_for_physical_id=effective
    original=parser.load_device_layout
    def load(path,kind):
        data=original(path,kind);validate_character_metadata(data)
        if kind=='keyboard' and any(k.get('character_output') is True for k in data.get('keys',[])):
            profile=None
            if data.get('input_profile'):
                from pathlib import Path
                import json
                for file in (Path(__file__).resolve().parents[1]/'defaults/input_profiles').glob('*.json'):
                    candidate=json.loads(file.read_text(encoding='utf-8-sig'))
                    if str(candidate.get('id','')).casefold()==str(data['input_profile']).casefold():profile=candidate;break
            for item in data['keys']:
                if item.get('character_output') is True and not custom_identity(item,data,profile,parser):
                    raise ValueError('Duplicate or unsupported explicit character input')
        return data
    parser.load_device_layout=load
    return parser


def custom_identity(item,layout,profile,parser):
    """A unique explicit character, never inferred from an invented position."""
    if item.get('character_output') is not True:return ''
    value=item.get('input','')
    if not isinstance(value,str) or not TOKEN.fullmatch(value):return ''
    for other in layout.get('keys',[]):
        if other is item or other.get('configurable') is False:continue
        native=parser._effective_input_layers_for_physical_id(layout,profile,other.get('physical_id'))
        inputs={str(native.get('base') or other.get('input','')).casefold()}
        if value.casefold() in inputs:return ''
    return value.lower()


def patch_character_ui(html):
    def one(old,new):
        nonlocal html
        if html.count(old)!=1:raise RuntimeError('Character UI contract changed: '+old[:90])
        html=html.replace(old,new,1)
    anchor='          <label class="editorCheckRow"><input id="cfgKeyConfigurable"'
    one(anchor, '          <label class="editorCheckRow"><input id="cfgCharacterOutput" type="checkbox"><span data-i18n="ui.character_output_key">Tasto output carattere</span></label>\n'+anchor)
    one('function profileNativeForItem(item,layoutObj=KEYBOARD_LAYOUT){', '''function profileNativeForItem(item,layoutObj=KEYBOARD_LAYOUT){
  if(item?.character_output===false)return null;
  if(item?.character_output===true)return {base:String(item.input||''),...(item.character_layers||{})};''')
    one('  const profileCustom=isCustomInputProfile(keyboardEditorState);', '''  const explicit=key.character_output===true;
  const profileCustom=isCustomInputProfile(keyboardEditorState)||explicit;''')
    one('  labelEl.disabled=profileManaged;', '''  document.getElementById('cfgCharacterOutput').checked=profileManaged&&isSingleProfileCharacter(profileBase)||explicit;
  document.getElementById('cfgCharacterOutput').disabled=keyboardEditorBusy||key.configurable===false||isNumpadOutputKey(key);
  document.getElementById('cfgKeySecondary').closest('.modalField').hidden=profileManaged||explicit;
  labelEl.closest('.modalField').hidden=profileManaged||explicit;
  document.getElementById('cfgCustomBase').closest('.modalField').hidden=false;
  labelEl.disabled=profileManaged;''')
    one('  inputEl.disabled=keyboardEditorBusy||profileManaged||!configurable;', '  inputEl.disabled=keyboardEditorBusy||(profileManaged&&!profileCustom)||!configurable;')
    one("  if(!key||!isCustomInputProfile(keyboardEditorState))return;\n  const physicalId=String(key.physical_id||'');\n  if(!physicalId){", '''  if(!key)return;
  if(key.character_output===true){
    const raw=String(value??'');
    if(layer==='base'?!isSupportedCharacterInput(raw):raw&&!isSingleProfileCharacter(raw)){
      setConfiguratorStatus(t('ui.character_input_invalid'),'error');syncKeyboardEditorInspector();return;
    }
    mutateKeyboardLayout(()=>{
      if(layer==='base'){key.input=raw;key.label=raw;}
      else {key.character_layers={...(key.character_layers||{}),[layer]:raw||null};}
    });return;
  }
  if(!isCustomInputProfile(keyboardEditorState))return;
  const physicalId=String(key.physical_id||'');
  if(!physicalId){''')
    one('  const show=!!key&&custom&&!!physicalId&&baseProfileSupportsCharacterKey(key,keyboardEditorState);', '  const show=!!key&&key.character_output!==false&&(key.character_output===true||(custom&&!!physicalId&&baseProfileSupportsCharacterKey(key,keyboardEditorState)));')
    one("  document.getElementById('cfgResetCustomKey').disabled=keyboardEditorBusy||!customProfileOverrideForPhysicalId(physicalId);", "  document.getElementById('cfgResetCustomKey').hidden=key.character_output===true;\n  document.getElementById('cfgResetCustomKey').disabled=keyboardEditorBusy||!customProfileOverrideForPhysicalId(physicalId);")
    one("bindEditorField('cfgKeyInput',el=>mutateSelectedEditorKey(k=>{", "  bindEditorField('cfgKeyInput',el=>{const key=editorSelectedKey();if(key&&(key.character_output===true||(isCustomInputProfile(keyboardEditorState)&&key.character_output!==false&&baseProfileSupportsCharacterKey(key,keyboardEditorState)))){setSelectedCustomProfileLayer('base',el.value);return;}mutateSelectedEditorKey(k=>{")
    one("    if(input!=='enter')clearIsoEnterOnInputChange(k);\n  }));", "    if(input!=='enter')clearIsoEnterOnInputChange(k);\n  });});")
    one("  document.getElementById('cfgKeyConfigurable').addEventListener('change',e=>mutateSelectedEditorKey(k=>{if(e.target.checked)k.configurable=false;else delete k.configurable}));", '''  document.getElementById('cfgCharacterOutput').addEventListener('change',e=>{
    const key=editorSelectedKey();if(!key||key.configurable===false)return;
    mutateKeyboardLayout(()=>{
      if(e.target.checked){
        const native=profileNativeForItem(key,keyboardEditorState)||baseProfileNativeForItem(key,keyboardEditorState)||{};
        if(key.character_output===false&&!key.character_layers&&baseProfileSupportsCharacterKey(key,keyboardEditorState)){delete key.character_output;return;}
        key.character_output=true;
        if(!key.character_layers)key.character_layers=Object.fromEntries(['shift','altgr','shift_altgr'].filter(l=>native[l]!=null).map(l=>[l,native[l]]));
        const base=isSupportedCharacterInput(native.base)?native.base:(isSupportedCharacterInput(key.input)?key.input:'a');
        key.input=key.label=base;
        delete key.alt_gr;clearIsoEnterOnInputChange(key);
      }else{const native=profileNativeForItem(key,keyboardEditorState);if(native?.base){key.input=native.base;key.label=native.base;}key.character_output=false;}
    });
  });
  document.getElementById('cfgKeyConfigurable').addEventListener('change',e=>mutateSelectedEditorKey(k=>{if(e.target.checked){k.configurable=false;if(k.character_output===true)k.character_output=false;}else delete k.configurable}));''')
    one('  const copy=deepCloneJson(key);\n  copy.id=uniqueEditorKeyId(draftKeySlug(copy.label||copy.input,\'key\'));', '''  const copy=deepCloneJson(key);
  const native=profileNativeForItem(key,keyboardEditorState);
  if(key.character_output!==false&&native&&isSingleProfileCharacter(native.base)){
    copy.character_output=true;copy.input=copy.label=native.base;
    copy.character_layers=Object.fromEntries(['shift','altgr','shift_altgr'].filter(l=>native[l]!=null).map(l=>[l,native[l]]));
  }
  copy.id=uniqueEditorKeyId(draftKeySlug(copy.label||copy.input,'key'));''')
    one('function validateKeyboardEditorData(data){', '''function isSupportedCharacterInput(v){return /^[a-zA-Z0-9àèéìòù,.'\\\\+\\-]$/i.test(String(v||''));}
function validateKeyboardEditorData(data){
  for(const key of data.keys||[]){if(key.character_output!==true)continue;
    if(!isSupportedCharacterInput(key.input)||key.configurable===false)return t('ui.character_input_invalid');
    if((data.keys||[]).some(k=>k!==key&&k.configurable!==false&&String(profileNativeForItem(k,data)?.base||k.input||'').toLowerCase()===String(key.input).toLowerCase()))return t('ui.character_input_duplicate');
  }''')
    html=html.replace('</style>', '.modalField[hidden],#cfgResetCustomKey[hidden]{display:none!important} #cfgCustomProfileEditor .configuratorFieldGrid{grid-template-columns:repeat(2,minmax(0,1fr))}\n</style>',1)
    return html
