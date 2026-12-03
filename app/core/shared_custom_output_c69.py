"""C69: bridge source-owned v2 custom text outputs into the EXISTING output editor.

This patches the generated shared Map only; legacy builder and v1 UI are unchanged.
The historical four-corner button continues to save standard outputs through the
existing writer. A custom change requires one independent, validated transaction.
Never silently combine writers or silently discard edits from either group.
"""
from __future__ import annotations
import json
from core.v2_output_identity import SCAN_CODES


def patch_c69(html: str) -> str:
    open_anchor="  document.getElementById('namedOutputSection').hidden=!namedHost.childElementCount;"
    save_anchor='  values.custom=custom;'
    if html.count(open_anchor)!=1 or html.count(save_anchor)!=1:
        raise RuntimeError('Original shared output editor changed; refusing v2 custom integration')
    html=html.replace(open_anchor,
        '  if(DATA.v2_index)c69PrepareCustomOutputEditor(item,namedHost);\n'+open_anchor,1)
    html=html.replace(save_anchor,
        save_anchor,1)
    js=r'''<script>
// C69: existing four-corner/output modal, existing namedOutputRow markup.
// Only canonical v2 writer-owned custom layers are listed here. No new editor.
(function(){
 const scanCodes=__C69_SCAN_CODES__;
 const hash=h=>typeof h==='string'&&/^[a-f0-9]{64}$/i.test(h);
 const state=()=>DATA.v2_managed_custom_outputs;
 const layers=()=>DATA.v2_managed_custom_layers;
 let pending=null,timer=null,unknown=false;
 function showError(key){setBackendMessage('outputEditorStatus',t(key),'error');}
 window.c69PrepareCustomOutputEditor=function(item,host){
   if(!DATA.v2_index)return;
   const output=state(),owned=layers();
   if(!output||output.writable!==true||!owned||owned.writable!==true)return;
   const known=Object.entries(owned.bindings||{}).filter(([trigger,name])=>
     /^F(?:1[3-9]|2[0-4])$/.test(trigger)&&/^[A-Za-z][A-Za-z0-9_]{0,30}$/.test(name));
   if(!known.length)return;
   const physical=String(item?.physical_id||'');
   const scan=scanCodes[physical] ? 'sc'+scanCodes[physical].toLowerCase() : (item.character_output===true?DATA.keymap_editor?.physical_output_keys?.[physical]||'':'');
   const base=String(item?.input||'');
   const available=Boolean(scan&&(item.character_output===true&&!scanCodes[physical]||/^[A-Za-z0-9]$/.test(base)&&(physical.startsWith('Key')||physical.startsWith('Digit'))));
   const existing=output.outputs||[];
   for(const [trigger,name] of known.sort((a,b)=>a[1].localeCompare(b[1]))){
     const row=document.createElement('div');row.className='namedOutputRow';
     const caption=document.createElement('label');caption.textContent=name;
     const note=document.createElement('small');note.textContent=trigger;caption.appendChild(note);
     const input=document.createElement('input');input.type='text';input.maxLength=64;
     input.autocomplete='off';input.spellcheck=false;
     input.dataset.c69Custom='1';input.dataset.c69Name=name;
     input.dataset.map='Keymaps_Custom_'+name;input.dataset.locked=available?'0':'1';
     input.setAttribute('aria-label',t('ui.output.custom_layer',{name}));
     input.placeholder=t('ui.output.no_override');
     input.value=available?String(existing.find(x=>x.name===name&&x.key===scan)?.value||''):'';
     input.dataset.c69Original=input.value;
     if(!available){input.disabled=true;input.title=t('ui.not_configurable');}
     const update=()=>row.classList.toggle('hasOverride',Boolean(input.value)&&available);
     input.addEventListener('input',update);update();
     row.append(caption,input);host.appendChild(row);
   }
   for(const input of document.querySelectorAll('#outputEditorFields input'))
     input.dataset.c69Original=input.value;
 };
 // Called by the ORIGINAL Save handler. The original standard-output writer
 // runs unchanged when none of the custom rows has been edited.
 window.c69HandleCustomOutputSave=function(){
   const inputs=[...document.querySelectorAll('#namedOutputFields input[data-c69-custom]')];
   if(!inputs.length)return false;
   if(pending||unknown){showError('ui.layer.c50_unknown_commit');return true;}
   const dirty=inputs.filter(x=>x.value!==x.dataset.c69Original);
   if(!dirty.length)return false;
   if(dirty.length!==1){showError('ui.output.c69_one_at_time');return true;}
   const stdDirty=[...document.querySelectorAll('#outputEditorFields input')]
     .some(x=>x.value!==x.dataset.c69Original);
   if(stdDirty){showError('ui.output.c69_separate');return true;}
   const input=dirty[0],value=input.value;
   if(input.disabled||input.dataset.locked==='1'||value.length>64||
      /[\u0000-\u001f\u007f\u0085\u2028\u2029]/.test(value)){
     showError('ui.output.v2_text_restricted');return true;
   }
   const output=state(),owned=layers(),physical=String(outputEditorItem?.physical_id||'');
   const active=String(DATA.active_devices?.keyboard||'');
   const keyboardHash=DATA.keymap_editor?.keyboard_layout_hash;
   if(!DATA.v2_index||!output?.writable||!owned?.writable||
      !hash(output.main_sha256)||!hash(owned.source_sha256)||
      !(output.source_sha256===null||hash(output.source_sha256))||
      !hash(keyboardHash)||!/^[A-Za-z0-9_.-]{1,80}$/.test(active)||
      !/^[A-Za-z0-9_.-]{1,80}$/.test(physical)||
      !Object.values(owned.bindings||{}).includes(input.dataset.c69Name)){
     showError('ui.layer.c59_readonly');return true;
   }
   const id='v2-co-'+Date.now().toString(36)+'-'+Math.random().toString(36).slice(2,8);
   pending=id;
   setOutputEditorBusy(true,t('ui.layer.c40_saving'));
   window.parent.postMessage({app:'AutoHotkeyMap',action:'v2-custom-output-write',params:{
     request_id:id,name:input.dataset.c69Name,physical_id:physical,value,
     keyboard_id:active,keyboard_layout_hash:keyboardHash,
     main_sha256:output.main_sha256,custom_sha256:owned.source_sha256,
     source_sha256:output.source_sha256,acknowledged:true
   }},'*');
   timer=window.setTimeout(()=>{
     if(pending!==id)return;
     pending=null;timer=null;unknown=true;
     setOutputEditorBusy(false);
     document.getElementById('outputEditorSave').disabled=true;
     document.getElementById('outputEditorReset').disabled=true;
     for(const field of inputs)field.disabled=true;
     showError('ui.layer.c50_unknown_commit');
   },45000);
   return true;
 };
 window.addEventListener('message',event=>{
   const p=event.data;
   if(event.source!==window.parent||!p||p.app!=='AutoHotkeyMap'||
      p.action!=='v2-custom-output-result'||!pending||p.request_id!==pending)return;
   pending=null;if(timer!==null){window.clearTimeout(timer);timer=null;}
   if(p.ok===true&&hash(p.new_hash)){
     // Only source-owned postcommit hash confirms the transaction.
     setOutputEditorBusy(false);
     setBackendMessage('outputEditorStatus',t('ui.output.saved'),'success');
     window.setTimeout(reloadMapAfterHotkeyChange,350);
     return;
   }
   if(p.ok===true||p.error_code==='unknown_outcome')unknown=true;
   setOutputEditorBusy(false);
   if(unknown){
     document.getElementById('outputEditorSave').disabled=true;
     document.getElementById('outputEditorReset').disabled=true;
     document.querySelectorAll('#namedOutputFields input[data-c69-custom]').forEach(e=>e.disabled=true);
     showError('ui.layer.c50_unknown_commit');
   }else{
     setBackendMessage('outputEditorStatus',String(p.message||t('ui.layer.c40_failed')).slice(0,320),'error');
   }
 });
})();
</script>'''
    html=html.replace('</body>',js.replace('__C69_SCAN_CODES__',json.dumps(SCAN_CODES,ensure_ascii=True))+'\n</body>',1)
    return html
