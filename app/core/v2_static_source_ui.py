"""Conservative UI bridge for explicitly selected static v2 source hotkeys.

Reuses the ORIGINAL edit/delete modals. No additional custom controls.
"""
SCRIPT = r'''<script>
(function(){
 const previousOpen=openEditHotkeyModal;
 openEditHotkeyModal=function(entry){
   if(!entry?.v2_static_source)return previousOpen(entry);
   if(hotkeyOperationPending)return;
   hotkeyEditorMode='edit';editingHotkeyEntry={...entry};pendingDeleteHotkey=null;
   document.getElementById('addHotkeyTitle').textContent=t('ui.details.edit_hotkey');
   document.getElementById('addHotkeyCombo').textContent=formatEntryCombo(entry);
   document.getElementById('addHotkeyNameWrap').style.display='none';
   document.getElementById('addHotkeyName').value='';
   document.getElementById('addHotkeyCode').value=entry.source_code;
   document.getElementById('addHotkeyCodeHint').textContent=t('ui.v2_hotkey_help');
   document.getElementById('addHotkeyTargetWrap').style.display='';
   document.getElementById('addHotkeyContextInfo').textContent=t('ui.details.source_context',{context:entry.context});
   document.getElementById('addHotkeyContextWrap').classList.add('hidden');
   document.getElementById('addHotkeyCategory').value=entry.source.split('/')[1];
   populateHotkeyCategorySelect(entry.source.split('/')[1]);
   populateHotkeyFileSelect(entry.source);
   document.getElementById('addHotkeyFile').value=entry.source;
   document.getElementById('addHotkeyNewFilePanel').classList.add('hidden');
   document.getElementById('openHotkeyFile').style.display='';
   setHotkeyEditorBusy(false);
   document.getElementById('addHotkeyCategory').disabled=true;
   document.getElementById('addHotkeyFile').disabled=true;
   document.getElementById('openHotkeyFile').disabled=false;
   setBackendMessage('addHotkeyStatus','');
   const modal=document.getElementById('addHotkeyModal');
   modal.classList.add('on');modal.setAttribute('aria-hidden','false');
   document.getElementById('addHotkeyCode').focus();
 };
 const mainHash=()=>DATA.v2_file_hotkey_state?.main_sha256||'';
 function sendStatic(op,entry,code){
   if(hotkeyOperationPending)return;
   if(!entry||!entry.v2_static_source)return;
   const params={request_id:createActionRequestId(),op,file:entry.source,
      line:entry.source_start_line,source_sha256:entry.source_file_hash,
      block_sha256:entry.source_hash,main_sha256:mainHash(),code};
   if(![params.main_sha256,params.source_sha256,params.block_sha256]
        .every(s=>typeof s==='string'&&/^[a-f0-9]{64}$/i.test(s))){
     setBackendMessage(op==='delete'?'hotkeyDeleteStatus':'addHotkeyStatus',t('ui.e3_hotkey_refresh'),'error');return;
   }
   if(op==='edit')setHotkeyEditorBusy(true,t('ui.hotkey.saving'));
   else setHotkeyDeleteBusy(true,t('ui.hotkey.saving'));
   window.__AHKMAP_PREVIEW_ACTION__('v2-static-hotkey',params);
   waitForActionBackend(params.request_id,ack=>{
     if(!ack?.ok){
       if(op==='edit'){setHotkeyEditorBusy(false);setBackendMessage('addHotkeyStatus',ack?.message||t('ui.e3_hotkey_refresh'),'error');}
       else{setHotkeyDeleteBusy(false);setBackendMessage('hotkeyDeleteStatus',ack?.message||t('ui.e3_hotkey_refresh'),'error');}
       return;
     }
     if(op==='edit')setHotkeyEditorBusy(false,t('ui.v2_hotkey_saved'),'success');
     else setHotkeyDeleteBusy(false);
     setTimeout(reloadMapAfterHotkeyChange,420);
   });
 }
 window.__AHKMAP_V2_STATIC_SAVE__=function(){
   if(hotkeyEditorMode!=='edit'||!editingHotkeyEntry?.v2_static_source)return;
   const code=document.getElementById('addHotkeyCode').value.replace(/\r\n?/g,'\n');
   if(!code.trim()||new TextEncoder().encode(code).length>4096){
     setBackendMessage('addHotkeyStatus',t('ui.v2_hotkey_error_limits'),'error');return;
   }
   sendStatic('edit',editingHotkeyEntry,code);
 };
 document.getElementById('hotkeyDeleteConfirm').addEventListener('click',event=>{
   if(!pendingDeleteHotkey?.v2_static_source)return;
   event.preventDefault();event.stopImmediatePropagation();
   sendStatic('delete',pendingDeleteHotkey,null);
 },true);
})();
</script>'''
