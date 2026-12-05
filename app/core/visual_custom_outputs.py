"""Literal outputs for visual layers, in one source-owned project feature.
No runtime, no layer ownership, no arbitrary AHK accepted from the UI.
"""
from __future__ import annotations
import json,re
from project_store import ProjectError
from core.project_transactions import TransactionError, _root_for_id, _path, sha256, commit_validated
from core.v1_output_literals import encode_v1_output, decode_v1_output, OUTPUT_BODY
from core.v2_output_literal import encode, decode, BODY
from core.visual_layers import read_visual_layers, EXCLUDED

SOURCE='AHK/Features/CustomOutputs.ahk'
MAIN='AHK/Main.ahk'
INCLUDE=r'#Include %A_ScriptDir%\Features\CustomOutputs.ahk'
HEADER='; AutoHotkey Map - CustomOutputs (managed literal hotkeys).\n'
# Use only literal AHK key identities already qualified by the active layout.
TRIGGER=re.compile(r'[A-Za-z0-9_]{1,80}\Z')
KEY_EXPR=r'(?:[a-z0-9]|sc[0-9a-f]{3}|vk[0-9a-f]{2})'
KEY=re.compile(KEY_EXPR+r'\Z')

def text_value(value):
    if not isinstance(value,str) or len(value)>64 or any(not c.isprintable() or c in '\u2028\u2029' for c in value):
        raise TransactionError('Invalid custom output text')
    return value

def render(rows,family,*,legacy_case=False):
    if len(rows)>256:raise TransactionError('Too many custom outputs')
    result=[HEADER,'#If\n' if family=='v1' else '#HotIf\n']
    for (trigger,key),value in sorted(rows.items()):
        if not TRIGGER.fullmatch(trigger) or not KEY.fullmatch(key) or trigger==key or not text_value(value):raise TransactionError('Invalid custom output identity')
        label=trigger.upper() if not legacy_case and re.fullmatch(r'f(?:[1-9]|1[0-9]|2[0-4])',trigger) else trigger
        lhs=f'{label} & {key}::'
        if family=='v1':result.append(lhs+'\n    SendInput, % "{Text}" . '+encode_v1_output(value)+'\nreturn\n')
        else:result.append(lhs+'SendText("'+encode(value)+'")\n')
    return b'\xef\xbb\xbf'+''.join(result).encode('utf-8')

def parse(blob,family):
    text=blob.decode('utf-8-sig');prefix=HEADER+('#If\n' if family=='v1' else '#HotIf\n')
    if not text.startswith(prefix):raise TransactionError('CustomOutputs already exists and is not Map-owned')
    body=text[len(prefix):];rows={};line=3;records=[]
    pattern=(r'([A-Za-z0-9_]+) & ('+KEY_EXPR+r')::\n    SendInput, % "\{Text\}" \. "('+OUTPUT_BODY+r')"\nreturn\n' if family=='v1' else r'([A-Za-z0-9_]+) & ('+KEY_EXPR+r')::SendText\("('+BODY+r')"\)\n')
    while body:
        match=re.match(pattern,body)
        if not match:raise TransactionError('CustomOutputs contains manual or unsupported code')
        trigger,key,literal=match.groups();trigger=trigger.lower();pair=(trigger,key)
        if pair in rows:raise TransactionError('Duplicate custom output')
        value=(decode_v1_output if family=='v1' else decode)(literal);rows[pair]=text_value(value)
        records.append({'trigger':trigger,'key':key,'value':value,'line':line})
        body=body[match.end():];line+=match.group().count('\n')
    if blob not in (render(rows,family),render(rows,family,legacy_case=True)):raise TransactionError('CustomOutputs is not canonical; preserve manual changes')
    return rows,records

def inspect(pid,data):
    root=_root_for_id(pid);family='v2' if data.get('v2_index') else 'v1'
    main=_path(root,MAIN).read_bytes();source=_path(root,SOURCE)
    if source.exists() and source.stat().st_size>2*1024*1024:raise TransactionError('CustomOutputs source too large')
    raw=source.read_bytes() if source.exists() else None
    text=main.decode('utf-8-sig');matches=re.findall(r'(?im)^\s*#Include\s+%A_ScriptDir%\\Features\\CustomOutputs\.ahk[ \t]*$',text)
    if len(matches)>1 or len(re.findall(r'(?i)(?<![A-Za-z0-9_.-])CustomOutputs\.ahk(?![A-Za-z0-9_.-])',text))!=len(matches) or bool(matches)!=(raw is not None):raise TransactionError('CustomOutputs include is ambiguous or missing')
    # A second include in another source would make the canonical file execute twice.
    for candidate in (root/'AHK').rglob('*.ahk'):
        rel=candidate.relative_to(root).as_posix()
        if rel.casefold() in (MAIN.casefold(),SOURCE.casefold()) or rel.lower().startswith('ahk/_runtime/'):continue
        if re.search(rb'(?im)^\s*#Include(?:Again)?\b[^\r\n]*(?<![A-Za-z0-9_.-])CustomOutputs\.ahk(?![A-Za-z0-9_.-])',_path(root,rel).read_bytes()):
            raise TransactionError('CustomOutputs already referenced by another source')
    rows,records=parse(raw,family) if raw is not None else ({},[])
    return root,family,main,raw,rows,records

def identities(data):
    editor=data.get('keymap_editor') or {};model=data.get('keyboard_layout') or {};keys=model.get('keys',[])
    remapped={a.get('physical') for a in editor.get('virtual_inputs',[])}
    approved=editor.get('physical_output_keys') or {};profile=data.get('input_profile') or {};out={};aliases={};display={}
    from core.v2_output_identity import SCAN_CODES, LEGACY_HOTKEY_VK
    def base(k):
        pid=k.get('physical_id')
        if k.get('character_output') is True:return str(k.get('input') or '')
        native=(profile.get('keys') or {}).get(pid,{})
        override=(model.get('input_overrides') or {}).get(pid,{}) if model.get('input_profile_mode')=='custom' else {}
        return str(override.get('base',native.get('base',k.get('input'))) or '')
    for k in keys:
        pid=k.get('physical_id');value=base(k).casefold()
        if not pid or pid not in approved or k.get('configurable') is False or pid in remapped or not value:continue
        # Prefer a unique ordinary character; otherwise use the already
        # qualified scan/VK identity (not a guessed keyboard symbol).
        if re.fullmatch(r'[a-z0-9]',value) and sum(base(x).casefold()==value for x in keys)==1:token=value
        else:
            token=str(approved[pid]).lower()
            if not KEY.fullmatch(token) and pid in SCAN_CODES:token='sc'+SCAN_CODES[pid].lower()
        if not KEY.fullmatch(token):continue
        out[pid]=token
        aliases[token]=sorted({token,value, *(['sc'+SCAN_CODES[pid].lower()] if pid in SCAN_CODES else []), *([LEGACY_HOTKEY_VK[pid].lower()] if pid in LEGACY_HOTKEY_VK else [])})
        display[token]=str((data.get('v2_hotkey_physical_keys') or {}).get(pid) or base(k))
    counts={k:list(out.values()).count(k) for k in set(out.values())}
    out={pid:k for pid,k in out.items() if counts[k]==1}
    return out,aliases,display

def collision(data,trigger,key,aliases=None):
    equivalent=set((aliases or {}).get(key,[key]))
    for e in data.get('entries',[]):
        if e.get('kind')!='hotkey' or str(e.get('source','')).replace('\\','/').lower()==SOURCE.lower():continue
        raw=str(e.get('raw','')).strip().lower().lstrip('~$*')
        mods={str(x).lower() for x in e.get('modifiers',[])+e.get('held_keys',[])}
        if str(e.get('key','')).lower() in equivalent and trigger in mods:return True
        chord=re.fullmatch(re.escape(trigger)+r'\s*&\s*[~$*]*(.+?)(?:\s+up)?',raw)
        if chord and chord[1].removeprefix('`') in equivalent:return True
    return False

def projection(pid,data):
    try:
        root,family,main,raw,rows,records=inspect(pid,data)
        available,aliases,display=identities(data)
        layers=read_visual_layers(pid)
        legacy={str(x.get('trigger','')).lower() for x in (data.get('keymap_editor') or {}).get('custom_bindings',[])}
        triggers=[r['trigger'].lower() for r in layers['rows'] if TRIGGER.fullmatch(r['trigger']) and r['trigger'].lower() not in EXCLUDED|legacy]
        locked=[[t,k] for t in triggers for k in set(available.values()) if t==k or collision(data,t,k,aliases)]
        state={'writable':True,'rows':records,'keys':available,'key_aliases':aliases,'display':display,'locked':locked,'main_hash':sha256(main),'source_hash':sha256(raw) if raw else None,'layer_token':layers['token']}
    except (OSError,ValueError,ProjectError,TypeError):
        state={'writable':False,'rows':[],'keys':{},'locked':[]}
    return state

def write(pid,request,interpreter=None):
    from core.project_analysis import render_project_preview
    if set(request)!={'physical_id','values','main_hash','source_hash','layer_token','keyboard_id','keyboard_layout_hash'}:raise TransactionError('Invalid custom output request')
    root=_root_for_id(pid)
    # Pin all inspected sources before fresh analysis, not after it.
    def pins():
        return {f.relative_to(root).as_posix():sha256(_path(root,f.relative_to(root).as_posix()).read_bytes()) for f in (root/'AHK').rglob('*.ahk') if not f.relative_to(root).as_posix().lower().startswith('ahk/_runtime/')}
    source_pins=pins()
    data=json.JSONDecoder().raw_decode(render_project_preview(pid).decode('utf-8').split('const DATA = ',1)[1])[0]
    root,family,main,raw,rows,records=inspect(pid,data)
    if pins()!=source_pins:raise TransactionError('AHK sources changed during analysis')
    state=projection(pid,data)
    if not state['writable'] or any(request[k]!=state[k] for k in ('main_hash','source_hash','layer_token')):raise TransactionError('Custom output source or layers changed; reopen Map')
    if request['keyboard_id']!=(data.get('active_devices') or {}).get('keyboard') or request['keyboard_layout_hash']!=(data.get('keymap_editor') or {}).get('keyboard_layout_hash'):raise TransactionError('Keyboard changed; reopen Map')
    if not isinstance(request['physical_id'],str):raise TransactionError('Invalid physical key')
    key=state['keys'].get(request['physical_id']);values=request['values']
    if not key or not isinstance(values,dict) or not values or len(values)>256:raise TransactionError('Invalid custom output key')
    layers={r['id']:r['trigger'].lower() for r in read_visual_layers(pid)['rows']}
    legacy={str(x.get('trigger','')).lower() for x in (data.get('keymap_editor') or {}).get('custom_bindings',[])}
    for lid,value in values.items():
        trigger=layers.get(lid);text_value(value)
        if not trigger or not TRIGGER.fullmatch(trigger) or trigger in EXCLUDED|legacy or trigger in state['key_aliases'].get(key,[key]) or collision(data,trigger,key,state['key_aliases']):raise TransactionError('Custom combination unavailable or occupied')
        if value:rows[(trigger,key)]=value
        else:rows.pop((trigger,key),None)
    new=render(rows,family)
    if new==raw or (raw is None and not rows):return {'hashes':{}}
    changes={SOURCE:new};expected={SOURCE:state['source_hash']}
    if raw is None:
        # Append only after existing source, with an explicit context reset
        # in the feature itself. Preserve encoding and existing newline bytes.
        newline=b'\r\n' if b'\r\n' in main else b'\n'
        changes[MAIN]=main+(b'' if main.endswith(b'\n') else newline)+INCLUDE.encode('ascii')+newline
        expected[MAIN]=state['main_hash']
    deps={rel:digest for rel,digest in source_pins.items() if rel not in changes}
    from core.v1_keymap_outputs import _active_keyboard
    _,layout_rel,active_hash=_active_keyboard(root,request['keyboard_id'],request['keyboard_layout_hash'])
    deps[layout_rel]=request['keyboard_layout_hash'];deps['Hardware/[Local]/active.ini']=active_hash
    if family=='v1':
        from core.project_write_adapter import commit_v1_changes
        return commit_v1_changes(pid,changes,expected,interpreter=interpreter,dependencies=deps)
    from core.v2_interpreter import validate_v2_staged_main
    return commit_validated(pid,changes,expected,validate_v2_staged_main,dependencies=deps)

def inject_outputs(html,pid):
    source=html.decode('utf-8');at=source.index('const DATA = ')+len('const DATA = ')
    data,end=json.JSONDecoder().raw_decode(source[at:]);state=projection(pid,data)
    data['visual_output_state']=state
    owned={r['line']:r for r in state['rows']}
    for e in data.get('entries',[]):
        if str(e.get('source','')).replace('\\','/').lower()!=SOURCE.lower():continue
        row=owned.get(e.get('line'))
        if row and e.get('kind')=='hotkey':
            e.update(output=row['value'],action='Output',visual_output=True,edit_mode='read_only',generated_from='CustomOutputs',key=state.get('display',{}).get(row['key'],e['key']))
    source=source[:at]+json.dumps(data,ensure_ascii=False).replace('</','<\\/')+source[at+end:]
    # Apply after the historical v1/v2 adapters, so their contracts stay intact.
    def one(old,new):
        nonlocal source
        if source.count(old)!=1:raise RuntimeError('Visual output preview contract: '+old[:80])
        source=source.replace(old,new,1)
    one("  document.getElementById('namedOutputSection').hidden=!namedHost.childElementCount;", "  visualOutputFields(item,namedHost);\n  document.getElementById('namedOutputSection').hidden=!namedHost.childElementCount;")
    one('  const values={},custom={};', '  if(visualOutputSave())return;\n  const values={},custom={};')
    # Existing writers never receive visual fields.
    one("    const value=input.dataset.occupied==='1'?(input.dataset.storedValue||''):input.value;", "    if(input.dataset.visualLayerId)continue;\n    const value=input.dataset.occupied==='1'?(input.dataset.storedValue||''):input.value;")
    one('function previewNamedOutputForSelectedLayer(item){', '''function previewNamedOutputForSelectedLayer(item){
  if(!allLayersToggle.checked&&activeModifiers.size===1){
    const trigger=normKey([...activeModifiers][0]),key=DATA.visual_output_state?.keys?.[item?.physical_id];
    const row=DATA.visual_output_state?.rows?.find(r=>r.trigger===trigger&&r.key===key);
    if(row&&visualLayerForInput(trigger))return row.value;
  }''')
    one('const counts=layerCountFromNumbers(0,hotkeys.size);',"const counts=layerCountFromNumbers((DATA.visual_output_state?.rows||[]).filter(r=>r.trigger===normKey(layer.trigger)).length,hotkeys.size);")
    one('(total,layer)=>total+Object.values(layer||{}).filter(Boolean).length,0);','(total,layer)=>total+Object.values(layer||{}).filter(Boolean).length,0)+(DATA.visual_output_state?.rows||[]).length;')
    # Data is source-derived; no extra user-supplied HTML.
    js=r'''<script>
let visualOutputRequest=null,visualOutputTimeout=null,visualOutputUnknown=false;
function visualOutputFields(item,host){
  const state=DATA.visual_output_state||{},key=state.keys?.[item.physical_id];
  for(const layer of visualLayerRows()){
    if(!visualLayerForInput(layer.trigger))continue;
    const row=document.createElement('div');row.className='namedOutputRow';
    const label=document.createElement('label');label.textContent=layer.name;const note=document.createElement('small');note.textContent=layer.trigger;label.append(note);
    const input=document.createElement('input');input.type='text';input.maxLength=64;input.autocomplete='off';input.spellcheck=false;
    input.dataset.visualLayerId=layer.id;input.setAttribute('aria-label',t('ui.output.custom_layer',{name:layer.name}));input.placeholder=t('ui.output.no_override');
    const trigger=normKey(layer.trigger),existing=state.rows?.find(r=>r.trigger===trigger&&r.key===key);
    const equivalents=new Set(state.key_aliases?.[key]||[key]);
    const selfTrigger=equivalents.has(trigger);
    const occupied=selfTrigger||(DATA.entries||[]).some(e=>e.kind==='hotkey'&&!e.visual_output&&
      [...(e.modifiers||[]),...(e.held_keys||[])].some(m=>normKey(m)===trigger)&&equivalents.has(normKey(e.key)))||(state.locked||[]).some(([a,b])=>a===trigger&&b===key);
    input.value=existing?.value||'';input.disabled=visualOutputUnknown||!state.writable||!key||!/^[a-z0-9_]+$/i.test(trigger)||occupied;input.dataset.locked=input.disabled?'1':'0';
    if(input.disabled){input.title=selfTrigger?t('ui.output.self_trigger_tooltip'):occupied?t('ui.output.explicit_hotkey_tooltip'):t('ui.not_configurable');if(occupied){row.classList.add('occupied');input.placeholder=selfTrigger?t('ui.output.self_trigger'):t('ui.output.explicit_hotkey');}}
    const update=()=>row.classList.toggle('hasOverride',!!input.value&&!input.disabled);input.addEventListener('input',update);update();row.append(label,input);host.append(row);
  }
  for(const input of document.querySelectorAll('#outputEditorFields input,#namedOutputFields input'))input.dataset.visualInitial=input.value;
}
function visualOutputSave(){
  const fields=[...document.querySelectorAll('#namedOutputFields input[data-visual-layer-id]')];
  const changed=fields.filter(i=>!i.disabled&&i.value!==i.dataset.visualInitial);
  if(!changed.length)return false;
  const other=[...document.querySelectorAll('#outputEditorFields input,#namedOutputFields input:not([data-visual-layer-id])')];
  if(other.some(i=>!i.disabled&&i.value!==i.dataset.visualInitial)){
    setBackendMessage('outputEditorStatus',t('ui.output.visual_separate'),'error');return true;
  }
  if(changed.some(i=>i.value.length>64||/[\x00-\x1f\x7f\u0085\u2028\u2029]/.test(i.value))){setBackendMessage('outputEditorStatus',t('ui.output.v2_text_restricted'),'error');return true;}
  const state=DATA.visual_output_state,request_id=createActionRequestId();visualOutputRequest=request_id;
  setOutputEditorBusy(true,t('ui.output.visual_saving'));
  parent.postMessage({app:'AutoHotkeyMap',action:'visual-output-write',params:{request_id,physical_id:outputEditorItem.physical_id,values:Object.fromEntries(changed.map(i=>[i.dataset.visualLayerId,i.value])),main_hash:state.main_hash,source_hash:state.source_hash,layer_token:DATA.visual_layer_state.token,keyboard_id:DATA.active_devices.keyboard,keyboard_layout_hash:DATA.keymap_editor.keyboard_layout_hash}},'*');
  visualOutputTimeout=setTimeout(()=>{visualOutputRequest=null;visualOutputUnknown=true;setOutputEditorBusy(false);setBackendMessage('outputEditorStatus',t('ui.layer.c50_unknown_commit'),'error');document.getElementById('outputEditorSave').disabled=true;},90000);return true;
}
window.addEventListener('message',e=>{if(e.source!==parent||e.data?.app!=='AutoHotkeyMap'||e.data.action!=='visual-output-result'||e.data.request_id!==visualOutputRequest)return;
  clearTimeout(visualOutputTimeout);visualOutputRequest=null;setOutputEditorBusy(false);
  if(e.data.ok){setBackendMessage('outputEditorStatus',t('ui.output.saved'),'success');setTimeout(reloadMapAfterHotkeyChange,420);}else setBackendMessage('outputEditorStatus',e.data.message||t('ui.layer.c50_unknown_commit'),'error');
});
</script>'''
    one('</body>',js+'</body>')
    # Scripts above are declared after the initial Map script, but the editor
    # is opened only by user interaction after load.
    return source.encode('utf-8')
