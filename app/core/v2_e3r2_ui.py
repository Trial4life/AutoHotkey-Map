"""E3-R2: v2 original-editor ownership, browser file creation, and lifecycle."""
SCRIPT=r'''<script>
(function(){
 const originalEdit=openEditHotkeyModal;
 openEditHotkeyModal=function(entry){
  if(!entry?.e3_owned)return originalEdit(entry);
  if(hotkeyOperationPending)return;
  hotkeyEditorMode='edit';editingHotkeyEntry={...entry};pendingDeleteHotkey=null;
  document.getElementById('addHotkeyTitle').textContent=t('ui.details.edit_hotkey');
  document.getElementById('addHotkeyCombo').textContent=formatEntryCombo(entry);
  document.getElementById('addHotkeyNameWrap').style.display='';
  document.getElementById('addHotkeyName').value=entry.e3_name||'';
  document.getElementById('addHotkeyCode').value=entry.source_code||'';
  document.getElementById('addHotkeyCodeHint').textContent=t('ui.e3_hotkey_hint');
  document.getElementById('addHotkeyTargetWrap').style.display='';
  document.getElementById('addHotkeyContextInfo').textContent=t('ui.details.source_context',{context:entry.e3_context});
  document.getElementById('addHotkeyContextWrap').classList.add('hidden');
  document.getElementById('addHotkeyCategory').value=entry.source.split('/')[1];
  populateHotkeyCategorySelect(entry.source.split('/')[1]);
  populateHotkeyFileSelect(entry.source);
  document.getElementById('addHotkeyFile').value=entry.source;
  document.getElementById('addHotkeyNewFilePanel').classList.add('hidden');
  setHotkeyEditorBusy(false);
  document.getElementById('addHotkeyCategory').disabled=true;
  document.getElementById('addHotkeyFile').disabled=true;
  document.getElementById('openHotkeyFile').disabled=false;
  setBackendMessage('addHotkeyStatus','');
  const modal=document.getElementById('addHotkeyModal');
  modal.classList.add('on');modal.setAttribute('aria-hidden','false');
  document.getElementById('addHotkeyCode').focus();
 };
 const originalDelete=openHotkeyDeleteModal;
 openHotkeyDeleteModal=function(entry){
  if(!entry?.e3_owned)return originalDelete(entry);
  if(hotkeyOperationPending)return;
  pendingDeleteHotkey={...entry};
  document.getElementById('hotkeyDeleteMessage').textContent=
    `${formatEntryCombo(entry)} · ${entry.source}`;
  setBackendMessage('hotkeyDeleteStatus','');
  const modal=document.getElementById('hotkeyDeleteModal');
  modal.classList.add('on');modal.setAttribute('aria-hidden','false');
 };
 const initialSave=window.__AHKMAP_E3_SAVE__;
 window.__AHKMAP_E3_SAVE__=function(){
   if(hotkeyEditorMode!=='edit'||!editingHotkeyEntry?.e3_owned)return initialSave();
   if(hotkeyOperationPending)return;
   const entry=editingHotkeyEntry;
   const code=document.getElementById('addHotkeyCode').value.replace(/\r\n?/g,'\n');
   const params={request_id:createActionRequestId(),op:'edit',file:entry.source,
     source_sha256:entry.source_file_hash,main_sha256:DATA.v2_file_hotkey_state?.main_sha256,
     context:entry.e3_context,old_trigger:entry.e3_trigger,code,
     action_name:document.getElementById('addHotkeyName').value.trim(),include:true};
   if(!/^[a-f0-9]{64}$/i.test(params.main_sha256||'')||
      !/^[a-f0-9]{64}$/i.test(params.source_sha256||'')){
      setBackendMessage('addHotkeyStatus',t('ui.e3_hotkey_refresh'),'error');return;}
   setHotkeyEditorBusy(true,t('ui.hotkey.saving'));
   window.__AHKMAP_PREVIEW_ACTION__('v2-file-hotkey',params);
   waitForActionBackend(params.request_id,ack=>{
     if(!ack?.ok){setHotkeyEditorBusy(false);setBackendMessage('addHotkeyStatus',ack?.message||t('ui.e3_hotkey_refresh'),'error');return;}
     setHotkeyEditorBusy(false,t('ui.v2_hotkey_saved'),'success');
     setTimeout(reloadMapAfterHotkeyChange,420);
   });
 };
 document.getElementById('hotkeyDeleteConfirm').addEventListener('click',event=>{
   if(!pendingDeleteHotkey?.e3_owned)return;
   event.preventDefault();event.stopImmediatePropagation();
   if(hotkeyOperationPending)return;
   const entry=pendingDeleteHotkey;
   const params={request_id:createActionRequestId(),op:'delete',file:entry.source,
     source_sha256:entry.source_file_hash,main_sha256:DATA.v2_file_hotkey_state?.main_sha256,
     context:entry.e3_context,old_trigger:entry.e3_trigger,code:null,
     action_name:'',include:true};
   setHotkeyDeleteBusy(true,t('ui.hotkey.saving'));
   window.__AHKMAP_PREVIEW_ACTION__('v2-file-hotkey',params);
   waitForActionBackend(params.request_id,ack=>{
      if(!ack?.ok){setHotkeyDeleteBusy(false);setBackendMessage('hotkeyDeleteStatus',ack?.message||t('ui.e3_hotkey_refresh'),'error');return;}
      setHotkeyDeleteBusy(false);setTimeout(reloadMapAfterHotkeyChange,420);
   });
 },true);
 // Original File AHK browser: same controls for v1 and v2, different writer.
 document.getElementById('createNewAhk').addEventListener('click',event=>{
   event.preventDefault();event.stopImmediatePropagation();
   const folder=document.getElementById('newAhkFolder').value;
   const name=document.getElementById('newAhkName').value.trim();
   const include=document.getElementById('newAhkInclude').checked;
   if(!name||!/^[A-Za-z0-9][A-Za-z0-9_-]{0,78}$/.test(name)){
      setBackendMessage('newAhkStatus',t('ui.e3_hotkey_destination'),'error');return;}
   const main_sha256=DATA.v2_file_hotkey_state?.main_sha256;
   if(!/^[a-f0-9]{64}$/i.test(main_sha256||'')){
      setBackendMessage('newAhkStatus',t('ui.e3_hotkey_refresh'),'error');return;}
   const params={request_id:createActionRequestId(),folder,name:name+'.ahk',include,main_sha256};
   setNewAhkBusy(true,t('ui.hotkey.saving'));
   window.__AHKMAP_PREVIEW_ACTION__('v2-file-create',params);
   waitForActionBackend(params.request_id,ack=>{
      if(!ack?.ok){setNewAhkBusy(false);setBackendMessage('newAhkStatus',ack?.message||t('ui.e3_hotkey_refresh'),'error');return;}
      setNewAhkBusy(false,t('ui.v2_hotkey_saved'),'success');
      setTimeout(()=>window.location.reload(),420);
   });
 },true);
 const folder=document.getElementById('newAhkFolder');
 const defaultInclude=updateNewAhkIncludeDefault;
 updateNewAhkIncludeDefault=function(){
   defaultInclude();
   const unsupported=['AHK/Lib','AHK/Features'].includes(folder.value);
   const checkbox=document.getElementById('newAhkInclude');
   if(unsupported){checkbox.checked=false;checkbox.disabled=true;}
   else checkbox.disabled=false;
 };
 folder.addEventListener('change',()=>queueMicrotask(updateNewAhkIncludeDefault));
 // The original Busy helper re-enables every control. A failed v2 creation
 // must not leave an empty Lib or Features with a misleading active include.
 const originalBusy=setNewAhkBusy;
 setNewAhkBusy=function(busy,...args){
   originalBusy(busy,...args);
   if(!busy&&['AHK/Lib','AHK/Features'].includes(folder.value)){
     const check=document.getElementById('newAhkInclude');
     check.checked=false;check.disabled=true;
   }
 };
})();
</script>'''
