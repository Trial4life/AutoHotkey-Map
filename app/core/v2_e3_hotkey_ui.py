"""E3: reuse the ORIGINAL v1 hotkey modal for v2 file destinations.

No second modal, keyboard renderer, private filesystem access or v1 writer.
Only strict v2 add/add-new requests reach the authenticated parent bridge.
"""
SCRIPT = r'''<script>
(function(){
 const data=DATA.v2_file_hotkey_targets||{};
 const oldOpen=openAddHotkeyModal;
 openAddHotkeyModal=function(key){
   oldOpen(key);
   const modal=document.getElementById('addHotkeyModal');
   if(!modal.classList.contains('on'))return;
   // C17 previously hid these existing original controls for v2. E3 restores
   // the EXACT original modal markup, including filename and source selector.
   document.getElementById('addHotkeyNameWrap').style.display='';
   document.getElementById('addHotkeyTargetWrap').style.display='';
   document.getElementById('openHotkeyFile').style.display='';
   document.getElementById('copyHotkeySnippet').style.display='';
   // C30 verified the directional modifier vocabulary (<^, >+, ...).
   // Reuse the already-normalized v2 C17 combo, not the v1 display token.
   const editor=document.getElementById('addHotkeyCode');
   // The C17 scaffold now also supplies a valid, bounded #HotIf wrapper.
   // Preserve it; the backend derives the destination app condition.
   if(!editor.value.includes('::{'))return;
   document.getElementById('addHotkeyCodeHint').textContent=t(editor.value.startsWith('#HotIf ')?'ui.v2_hotkey_conditional_hint':'ui.e3_hotkey_hint');
   document.getElementById('addHotkeyName').value='';
   document.getElementById('addHotkeyCategory').disabled=hotkeyOperationPending||document.getElementById('addHotkeyFile').value==='__new__';
   // The original initialOpen() already populated the source/category field.
   // A newly selected file is explicit; never silently choose another source.
   if(document.getElementById('addHotkeyCategory').value &&
      !document.getElementById('addHotkeyFile').value){
      document.getElementById('addHotkeyFile').disabled=false;
   }
   document.getElementById('addHotkeyName').focus();
 };
 const originalEdit=openEditHotkeyModal;
 openEditHotkeyModal=function(entry){
   originalEdit(entry);
   // Keep the previous C17 managed edit contract and its exact owner source.
   // This E3 increment supports additive file hotkeys; unrelated manual
   // source ranges remain read-only and cannot be mistaken for v1 blocks.
   if(document.getElementById('addHotkeyModal').classList.contains('on')){
     document.getElementById('addHotkeyNameWrap').style.display='';
     document.getElementById('addHotkeyTargetWrap').style.display='';
     document.getElementById('addHotkeyCodeHint').textContent=t('ui.e3_hotkey_hint');
   }
 };
 window.__AHKMAP_E3_SAVE__=function(){
   if(hotkeyOperationPending||hotkeyEditorMode!=='add'||hotkeyContextPicking)return;
   const code=document.getElementById('addHotkeyCode').value.replace(/\r\n/g,'\n');
   if(!code.trim()||new TextEncoder().encode(code).length>24000){
     setBackendMessage('addHotkeyStatus',t('ui.v2_file_hotkey_error_limits'),'error');return;
   }
   const file=document.getElementById('addHotkeyFile').value;
   const context=hotkeyTargetContext;
   const category=document.getElementById('addHotkeyCategory').value;
   if(!['Hotkeys','Apps'].includes(category)||!file||!context||!hotkeyContextAllowed(file,context)){
     setBackendMessage('addHotkeyStatus',t('ui.e3_hotkey_destination'),'error');return;
   }
   const isNew=file==='__new__';
   if(isNew){
     const folder=document.getElementById('addHotkeyNewFolder').value;
     let name=document.getElementById('addHotkeyNewName').value.trim();
     if(!name){setBackendMessage('addHotkeyStatus',t('ui.e3_hotkey_destination'),'error');return;}
     if(!name.toLowerCase().endsWith('.ahk'))name+='.ahk';
     if(!/^[A-Za-z0-9][A-Za-z0-9_-]{0,78}\.ahk$/i.test(name)||
        !['AHK/Hotkeys','AHK/Apps'].includes(folder)||folder!=='AHK/'+category){
       setBackendMessage('addHotkeyStatus',t('ui.e3_hotkey_destination'),'error');return;
     }
   }else if(!data[file]||!hotkeyContextAllowed(file,context)){
     setBackendMessage('addHotkeyStatus',t('ui.e3_hotkey_destination'),'error');return;
   }
   const params={request_id:createActionRequestId(),op:isNew?'add-new':'add',
     main_sha256:DATA.v2_file_hotkey_state?.main_sha256,
     context,code,action_name:document.getElementById('addHotkeyName').value.trim(),
     include:true};
   if(isNew){
     params.folder=document.getElementById('addHotkeyNewFolder').value;
     params.name=document.getElementById('addHotkeyNewName').value.trim();
     params.include=document.getElementById('addHotkeyNewInclude').checked;
   }else{
     params.file=file;
     params.source_sha256=data[file].hash;
   }
   if(!/^[a-f0-9]{64}$/i.test(params.main_sha256||'')){
     setBackendMessage('addHotkeyStatus',t('ui.e3_hotkey_refresh'),'error');return;
   }
   setHotkeyEditorBusy(true,t('ui.hotkey.saving'));
   window.__AHKMAP_PREVIEW_ACTION__('v2-file-hotkey',params);
   waitForActionBackend(params.request_id,ack=>{
     if(!ack?.ok){
       setHotkeyEditorBusy(false);
       setBackendMessage('addHotkeyStatus',ack?.message||t('ui.e3_hotkey_refresh'),'error');return;
     }
     setHotkeyEditorBusy(false,t('ui.v2_hotkey_saved'),'success');
     setTimeout(reloadMapAfterHotkeyChange,420);
   });
 };
})();
</script>'''
