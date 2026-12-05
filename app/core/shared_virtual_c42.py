"""C42: verified generated-page-only v1 virtual-input / new layer workflow.

No changes to the historical builder or old private protocol; a capturing
handler stops navigation to that protocol and uses the project HTTP bridge.
"""
def _one(page, before, after):
    count=page.count(before)
    if count!=1:raise RuntimeError(f'C42 preview contract missing: {before[:72]!r} ({count})')
    return page.replace(before,after,1)

def patch_c42(page: str) -> str:
    page=_one(page,"""  document.getElementById('virtualInputSave').disabled=true;
  document.getElementById('virtualInputRemove').hidden=true;
  document.getElementById('virtualInputTarget').disabled=true;
  document.getElementById('virtualInputAcknowledged').disabled=true;
  setBackendMessage('virtualInputStatus',t('ui.layer.c41_virtual_readonly'));""",
    """  const v1Writable=!DATA.v2_index &&
    (DATA.keymap_editor?.virtual_input_sources||[]).includes(String(item.input||''));
  const bound=Boolean(previous&&(DATA.keymap_editor?.custom_bindings||[]).some(
    x=>x.trigger===previous.target));
  document.getElementById('virtualInputSave').disabled=!v1Writable;
  document.getElementById('virtualInputRemove').hidden=!v1Writable||!previous||bound;
  document.getElementById('virtualInputTarget').disabled=!v1Writable;
  document.getElementById('virtualInputAcknowledged').disabled=!v1Writable;
  // The v1 action is available, so no stale orange "preview" warning.
  setBackendMessage('virtualInputStatus',!v1Writable?t('ui.layer.c41_virtual_readonly'):
    bound?t('ui.layer.c42_bound'):'');
  if(nativeRemapItem(item))nativeRemapOpen(item,previous);""")
    # The actual trigger selector already uses the effective physical alias.
    # The C40 add button should use that SAME source-grounded identity.
    page=_one(page, """      k?.configurable!==false&&/^F(?:1[3-9]|2[0-4])$/.test(String(k.input||'')));
    const unique=keys.filter(k=>keys.filter(o=>o.input===k.input).length===1);""",
      """      k?.configurable!==false&&/^F(?:1[3-9]|2[0-4])$/.test(ahkInputForItem(k)));
    const unique=keys.filter(k=>keys.filter(o=>ahkInputForItem(o)===ahkInputForItem(k)).length===1);""")
    # C46 removes the redundant second Create button and its old validation.
    # The new picker capture validates the effective source-backed trigger.
    if "!unique.some(k=>k.input===trigger&&k.physical_id===physical)" in page:
        page=_one(page,"!unique.some(k=>k.input===trigger&&k.physical_id===physical)",
                       "!unique.some(k=>ahkInputForItem(k)===trigger&&k.physical_id===physical)")
    elif "lifecycleSubmit({op:'create',name,trigger,physical_id:physical" not in page:
        raise RuntimeError('C46 direct-create source identity contract missing')
    # Existing C28 trigger-rebind writer still requires an actual F13–F24
    # physical input; do not offer it for a source-owned virtual alias yet.
    # C44 routes rename/delete/rebind through the TWO original icon buttons.
    if "for(const op of ['rename','delete','rebind']){" in page:
        page=_one(page,"for(const op of ['rename','delete','rebind']){",
          "for(const op of ((DATA.keymap_editor?.virtual_inputs||[]).some(v=>v.target===row.dataset.trigger)?['rename','delete']:['rename','delete','rebind'])){")
    elif 'edit.dataset.c44OwnedWired' not in page:
        raise RuntimeError('C42/C44 owned-layer icon contract changed')
    # Capture a click before any legacy document handlers; block the private
    # action protocol even on failure. AHK v2 is still genuinely read-only.
    hook="""  document.getElementById('virtualInputSave').addEventListener('click',()=>saveVirtualInput(false));"""
    intercept=r'''  // C42: the original protocol is private legacy-only; never navigate to it.
  let c42VirtualPending=null;
  function c42VirtualRequest(remove,event){
    if(virtualInputItem&&nativeRemapItem(virtualInputItem)){event.preventDefault();event.stopImmediatePropagation();nativeRemapRequest(remove);return;}
    event.preventDefault();event.stopImmediatePropagation();
    if(c42VirtualPending||DATA.v2_index||!virtualInputItem)return;
    const item=virtualInputItem,prior=virtualInputForItem(item);
    const sources=DATA.keymap_editor?.virtual_input_sources||[];
    if(!sources.includes(String(item.input||'')))return;
    const bound=prior&&(DATA.keymap_editor?.custom_bindings||[]).some(x=>x.trigger===prior.target);
    if(remove&&(!prior||bound)){setBackendMessage('virtualInputStatus',t('ui.layer.c42_bound'),'error');return}
    if(!remove&&!document.getElementById('virtualInputAcknowledged').checked){
      setBackendMessage('virtualInputStatus',t('ui.layer.c42_ack'),'error');return;
    }
    const target=remove?'':document.getElementById('virtualInputTarget').value;
    if(!remove&&!/^F(?:1[3-9]|2[0-4])$/.test(target||'')){
      setBackendMessage('virtualInputStatus',t('ui.notice.1c0ddc1ce7'),'error');return;
    }
    const keyboard_id=String(DATA.active_devices?.keyboard||'');
    const keyboard_layout_hash=DATA.keymap_editor?.keyboard_layout_hash||'';
    const source_sha256=DATA.keymap_editor?.file_hash||'';
    if(!/^[A-Za-z0-9_.-]{1,80}$/.test(keyboard_id)||
       !/^[a-f0-9]{64}$/i.test(keyboard_layout_hash)||
       !/^[a-f0-9]{64}$/i.test(source_sha256)){
      setBackendMessage('virtualInputStatus',t('ui.layer.c42_failed'),'error');return;
    }
    // The Map runs in an allow-scripts-only sandbox. Native window.confirm()
    // is forbidden there, so always use the original in-page confirmation UI.
    openLayoutDiscardModal({
      title:t('ui.layer.c42_confirm'),
      body:String(item.label||item.input)+' → '+(target||String(item.input))+'. '+
        t('ui.virtual_input.full_warning'),
      cancel:t('ui.cancel'),
      confirm:t('ui.save_reassignment'),
      action:()=>c42VirtualCommit(remove,item,target,keyboard_id,keyboard_layout_hash,source_sha256)
    });
  }
  let c42VirtualTimer=null;
  function c42VirtualRecover(message,mayRetry){
    if(c42VirtualTimer!==null){window.clearTimeout(c42VirtualTimer);c42VirtualTimer=null}
    c42VirtualPending=null;
    setBackendMessage('virtualInputStatus',message,'error');
    for(const name of ['virtualInputClose','virtualInputCancel'])
      document.getElementById(name).disabled=false;
    // A timeout is not proof of failure. Never allow an immediate duplicate
    // write against an unknown commit state; reopen the Map to resynchronise.
    for(const name of ['virtualInputTarget','virtualInputAcknowledged'])
      document.getElementById(name).disabled=!mayRetry;
    document.getElementById('virtualInputSave').disabled=!mayRetry;
    const previous=virtualInputItem&&virtualInputForItem(virtualInputItem);
    const bound=previous&&(DATA.keymap_editor?.custom_bindings||[]).some(x=>x.trigger===previous.target);
    const remove=document.getElementById('virtualInputRemove');
    remove.hidden=!previous||Boolean(bound);
    remove.disabled=!mayRetry;
  }
  function c42VirtualCommit(remove,item,target,keyboard_id,keyboard_layout_hash,source_sha256){
    if(c42VirtualPending||DATA.v2_index||virtualInputItem!==item)return;
    if(!remove&&document.getElementById('virtualInputTarget').value!==target){
      setBackendMessage('virtualInputStatus',t('ui.layer.c42_failed'),'error');return;
    }
    const id='virtual-'+Date.now().toString(36)+'-'+Math.random().toString(36).slice(2,9);
    c42VirtualPending=id;
    for(const control of ['virtualInputSave','virtualInputRemove','virtualInputTarget','virtualInputAcknowledged','virtualInputClose','virtualInputCancel'])
      document.getElementById(control).disabled=true;
    setBackendMessage('virtualInputStatus',t('ui.layer.c42_saving'));
    // A lost or rejected bridge message must never lock the dialog forever.
    c42VirtualTimer=window.setTimeout(()=>{
      if(c42VirtualPending===id)c42VirtualRecover(t('ui.layer.c42_timeout'),false);
    },45000);
    try{
      window.parent.postMessage({app:'AutoHotkeyMap',action:'v1-virtual-input-write',params:{
        request_id:id,physical_id:String(item.physical_id||''),source_input:String(item.input||''),target,
        keyboard_id,keyboard_layout_hash,source_sha256,acknowledged:true}},'*');
    }catch(_){c42VirtualRecover(t('ui.layer.c42_failed'),true)}
  }
  document.getElementById('virtualInputSave').addEventListener('click',ev=>c42VirtualRequest(false,ev),true);
  document.getElementById('virtualInputRemove').addEventListener('click',ev=>c42VirtualRequest(true,ev),true);
  window.addEventListener('message',event=>{
    const p=event.data;
    if(event.source!==window.parent||!p||p.app!=='AutoHotkeyMap'||p.action!=='v1-virtual-input-result'||
       p.request_id!==c42VirtualPending)return;
    if(c42VirtualTimer!==null){window.clearTimeout(c42VirtualTimer);c42VirtualTimer=null}
    c42VirtualPending=null;
    if(p.ok&&/^[a-fA-F0-9]{64}$/.test(p.new_hash||'')){
      DATA.keymap_editor.file_hash=p.new_hash;
      setBackendMessage('virtualInputStatus',t('ui.layer.c42_saved'),'success');
      window.location.reload();
    }else{
      c42VirtualRecover(p.error_code==='invalid_request'?t('ui.layer.c42_invalid'):
        String(p.message||t('ui.layer.c42_failed')).slice(0,320),true);
    }
  });
'''
    return _one(page,hook,intercept+hook)
