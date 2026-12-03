"""E3-R5: intercept the original File AHK 'Create and open' click once.

The historical listener still calls the offline autohotkey-map:// protocol.
The new multi-project shell instead routes both families through the verified
project writer. A capture-phase listener prevents the legacy read-only refusal
and any duplicate v2 bubble listener, while preserving the original modal.
"""
SCRIPT = r'''<script>
(function(){
 const button=document.getElementById('createNewAhk');
 if(!button)throw Error('Original File AHK create control is unavailable');
 const folderPicker=document.getElementById('newAhkFolder');
 const choice=document.getElementById('newAhkInclude');
 // The shared browser creates empty source files. Features/Lib are copy only;
 // ownership or v1 autoload semantics must not be guessed from a blank file.
 const syncFolder=()=>{
   const copyOnly=['AHK/Features','AHK/Lib'].includes(folderPicker.value);
   if(copyOnly)choice.checked=false;
   choice.disabled=copyOnly;
 };
 const previousDefault=updateNewAhkIncludeDefault;
 updateNewAhkIncludeDefault=function(){previousDefault();syncFolder();};
 folderPicker.addEventListener('change',()=>queueMicrotask(syncFolder));
 const previousBusy=setNewAhkBusy;
 setNewAhkBusy=function(busy,...args){previousBusy(busy,...args);if(!busy)syncFolder();};
 syncFolder();
 button.addEventListener('click',event=>{
   // Stop BEFORE the legacy protocol action and the old v2 bubble handler.
   event.preventDefault();event.stopImmediatePropagation();
   if(button.disabled)return;
   const folder=document.getElementById('newAhkFolder').value;
   const input=document.getElementById('newAhkName');
   const basename=input.value.trim().replace(/\.ahk$/i,'');
   const include=document.getElementById('newAhkInclude').checked;
   const main_sha256=DATA.v2_index?DATA.v2_file_hotkey_state?.main_sha256:DATA.main_source_hash;
   if(!['AHK/Hotkeys','AHK/Apps','AHK/Features','AHK/Lib'].includes(folder)||
      !/^[A-Za-z0-9][A-Za-z0-9_-]{0,78}$/.test(basename)||
      (include&& !['AHK/Hotkeys','AHK/Apps'].includes(folder))){
     setBackendMessage('newAhkStatus',t('ui.e3_hotkey_destination'),'error');return;
   }
   if(!/^[a-f0-9]{64}$/i.test(main_sha256||'')){
     setBackendMessage('newAhkStatus',t('ui.e3_hotkey_refresh'),'error');return;
   }
   const name=basename+'.ahk';
   const request_id=createActionRequestId();
   setNewAhkBusy(true,t('ui.hotkey.saving'));
   window.__AHKMAP_PREVIEW_ACTION__(DATA.v2_index?'v2-file-create':'v1-file-create',{
     request_id,folder,name,include,main_sha256
   });
   waitForActionBackend(request_id,ack=>{
     if(!ack?.ok){
       setNewAhkBusy(false);
       const raw=String(ack?.message||'');
       const message=raw==='AHKMAP_FILE_EXISTS_OR_DESTINATION_UNAVAILABLE'||
         /^(?:Target AHK filename already exists|File already exists or destination is unavailable)$/i.test(raw)
         ?t('ui.e4_file_exists_or_unavailable'):(raw||t('ui.e3_hotkey_refresh'));
       setBackendMessage('newAhkStatus',message,'error');
       return;
     }
     setNewAhkBusy(false,t('ui.v2_hotkey_saved'),'success');
     // Open is a separate explicit action, only after a validated commit ACK.
     // The shell starts the configured TEXT editor, never a .ahk association.
     window.__AHKMAP_OPEN_SOURCE__(folder+'/'+name);
     setTimeout(()=>window.location.reload(),450);
   });
 },true);
})();
</script>'''
