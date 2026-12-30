"""E3-R3 conservative UX parity on the original disposable Map document.

The JS changes only the browse view and hotkey destination presentation; the
independent v1/v2 writers still authenticate/validate every write.
"""
SCRIPT=r'''<style>
/* Edit mode is source-pinned; the destination must LOOK non-interactive. */
#addHotkeyModal select:disabled{opacity:.56;color:#8999aa;background:#101923;border-color:#334254;cursor:not-allowed}
#addHotkeyModal select:disabled option{color:#8999aa}
#addHotkeyNewFilePanel .hotkeyNewFileRow{grid-template-columns:repeat(3,minmax(0,1fr))}
#addHotkeyNewFilePanel .hotkeyNewFileRow select,#addHotkeyNewFilePanel .hotkeyNewFileRow input{box-sizing:border-box;width:100%;min-width:0}
#addHotkeyTargetWrap{--hotkey-section-gap:12px}
#addHotkeyDestinationRow .modalField{margin:var(--hotkey-section-gap) 0 0}
#addHotkeyNewFileHeading{margin:var(--hotkey-section-gap) 0 6px}
#addHotkeyNewName::placeholder{color:var(--muted);opacity:1}
#addHotkeyDestinationRow + #addHotkeyContextHint{min-height:12px;margin:4px 0 0}
#hotkeyContextReuse .modalField{width:clamp(180px,33.333%,280px);max-width:100%}
/* Keep the selected placeholder muted even on focus; popup options have their own colors. */
#addHotkeyModal select:not(:disabled),#hotkeyContextReuseSelect{color:var(--text);background-color:var(--panel)}
#addHotkeyModal select:has(option[value=""]:checked):not(:disabled),#hotkeyContextReuseSelect:has(option[value=""]:checked){color:var(--muted)}
#addHotkeyModal select:not(:disabled) option,#hotkeyContextReuseSelect option{background-color:var(--panel)}
#addHotkeyModal select:not(:disabled) option:not(:disabled),#hotkeyContextReuseSelect option:not(:disabled){color:var(--text)}
#addHotkeyModal select:not(:disabled) option:disabled,#hotkeyContextReuseSelect option:disabled{color:var(--muted)}
@media(max-width:620px){#addHotkeyNewFilePanel .hotkeyNewFileRow{grid-template-columns:1fr}#hotkeyContextReuse .modalField{width:100%}}
</style>
<script>
(function(){
 // A file browser is not the include graph: show ALL bounded project-local
 // sources and the standard empty AHK directories, not DATA.files (linked).
 const browser=DATA.ahkmap_browser_tree||{files:[],directories:[]};
 const allFiles=Array.isArray(browser.files)?browser.files:[];
 const allDirectories=Array.isArray(browser.directories)?browser.directories:[];
 projectAhkFiles=function(){
   return allFiles.filter(f=>typeof f==='string'&&f.toLowerCase().endsWith('.ahk')&&
     !f.split('/').some(part=>['_runtime','.map','__pycache__'].includes(part.toLowerCase())))
     .sort((a,b)=>a.localeCompare(b,undefined,{sensitivity:'base'}));
 };
 buildProjectTree=function(files){
   const root={dirs:new Map(),files:[]};
   const addDirectory=path=>{
     let node=root;
     for(const name of String(path).split('/').filter(Boolean)){
       if(!node.dirs.has(name))node.dirs.set(name,{dirs:new Map(),files:[]});
       node=node.dirs.get(name);
     }
     return node;
   };
   if(!document.getElementById('projectFileSearch').value.trim())
     for(const dir of allDirectories)addDirectory(dir);
   for(const file of files){
     const parts=file.split('/').filter(Boolean);
     const node=addDirectory(parts.slice(0,-1).join('/'));
     node.files.push({name:parts.at(-1),path:file});
   }
   return root;
 };

 const friendly=context=>context==='Global'?t('ui.context.global_label'):context.startsWith('@app:')?context.slice(5):DATA.ahkmap_context_labels?.[context]||context;
 const currentScope=()=>contextSel.value==='*'?'Global':contextSel.value;
 const originalPreferred=preferredHotkeyFileForContext;
 preferredHotkeyFileForContext=function(context){
   if(context&&context!=='*'&&context!=='Global'){
     const choices=Object.entries(DATA.hotkey_destination_contexts||{})
       .filter(([path,scopes])=>/^AHK\/(?:Apps|Hotkeys)\/[^/]+\.ahk$/i.test(path)&&
         Array.isArray(scopes)&&scopes.includes(context))
       .map(([path])=>path);
     const label=String(friendly(context)).toLowerCase().replace(/[^a-z0-9]/g,'');
     const exact=choices.find(path=>path.split('/').at(-1).replace(/\.ahk$/i,'')
       .toLowerCase().replace(/[^a-z0-9]/g,'')===label);
     if(exact)return exact;
     if(choices.length===1)return choices[0];
     // More than one valid source: don't silently choose the wrong file.
     return '';
   }
   const original=originalPreferred(context);
   if(original&&!Object.hasOwn(DATA.hotkey_destination_contexts||{},original))return '';
   return original;
 };
 const saveButton=document.getElementById('saveHotkeyEditor');
 const fileSelect=document.getElementById('addHotkeyFile');
 const selector=document.getElementById('addHotkeyContext');
 const lowerSelector=document.getElementById('addHotkeyNewContext');
 const categorySelect=document.getElementById('addHotkeyCategory');
 const folderSelect=document.getElementById('addHotkeyNewFolder');
 const newMode=()=>fileSelect.value==='__new__'&&hotkeyEditorMode==='add';
 let newContextReady=false,wasNew=false,newCategoryDisplay='';
 const originalReset=resetHotkeyEditorTargetUi;
 resetHotkeyEditorTargetUi=function(...args){newContextReady=false;wasNew=false;newCategoryDisplay='';return originalReset(...args);};
 const destinationSelector=()=>newMode()?lowerSelector:selector;
 const isAllowedFile=file=>Object.hasOwn(DATA.hotkey_destination_contexts||{},file);
 const originalTargets=hotkeyTargetFiles;
 hotkeyTargetFiles=function(){return hotkeyEditorMode==='add'?originalTargets().filter(isAllowedFile):originalTargets();};
 const available=()=>DATA.hotkey_new_file_contexts||['Global'];
 const present=file=>file==='__new__'||!file?[]:hotkeyContextsForFile(file);
 const processChosen=value=>typeof value==='string'&&value.startsWith('@app:')&&value.slice(5)===hotkeyPendingApp;
 const choices=file=>[...new Set([...present(file),...available()])];
 hotkeyContextAllowed=function(file,value){
   if(file==='__new__'&&newMode()&&(!newContextReady||!folderSelect.value))return false;
   return !!file&&(file==='__new__'||Object.hasOwn(DATA.hotkey_destination_contexts||{},file))&&
     (choices(file).includes(value)||processChosen(value));
 };
 const syncSave=()=>{
   const badTarget=hotkeyEditorMode==='add'&&(!hotkeyContextAllowed(fileSelect.value,hotkeyTargetContext)||
     (newMode()&&(!folderSelect.value||!document.getElementById('addHotkeyNewName').value.trim())));
   saveButton.disabled=hotkeyOperationPending||hotkeyContextPicking||badTarget||hotkeyDraft.blocked();
 };
 hotkeyDraft.bindSave(syncSave);
 const option=(host,value,label,disabled=false)=>{
   const el=document.createElement('option');el.value=value;el.textContent=label;el.disabled=disabled;host.appendChild(el);return el;
 };
 refreshHotkeyContextInfo=function(preferred=''){
   if(hotkeyEditorMode!=='add')return;
   const file=fileSelect.value, existing=present(file), valid=choices(file);
   const desired=preferred||hotkeyTargetContext||currentScope();
   hotkeyTargetContext=(valid.includes(desired)||processChosen(desired))?desired:valid.includes('Global')?'Global':valid[0]||'';
   const wrap=document.getElementById('addHotkeyContextWrap');
   const banner=document.getElementById('addHotkeyContextInfo');
   const hint=document.getElementById('addHotkeyContextHint');
   wrap.classList.remove('hidden');banner.hidden=true;selector.replaceChildren();

   // Only contexts in this file are directly selectable. A missing default
   // from the Map (or a deliberate picker selection) remains visibly pending.
   const direct=file&&file!=='__new__'?existing:valid;
   for(const context of direct)option(selector,context,friendly(context));
   const pending=hotkeyTargetContext&&!direct.includes(hotkeyTargetContext);
   if(pending)option(selector,hotkeyTargetContext,friendly(hotkeyTargetContext)+' *');
   option(selector,'__separator__','──────────',true);
   option(selector,'__add_context__','+ '+t('ui.add_context')+'…');
   selector.value=hotkeyTargetContext;
   const isNew=newMode();
   const enteringNew=isNew&&!wasNew;
   if(enteringNew){
     newContextReady=false;
     // Preserve the browse category above; require an explicit destination
     // below, just as for context selection. No silent Apps/Hotkeys switch.
     newCategoryDisplay=categorySelect.value;
     folderSelect.value='';
   }
   wasNew=isNew;
   lowerSelector.replaceChildren();
   if(isNew){
     const placeholder=option(lowerSelector,'',t('ui.context.choose'),true);placeholder.hidden=true;
     for(const el of selector.options)lowerSelector.appendChild(el.cloneNode(true));
     lowerSelector.value=newContextReady?hotkeyTargetContext:'';
     const oldFolder=folderSelect.querySelector('option[value=""]');
     if(!oldFolder){const placeholder=option(folderSelect,'',t('ui.hotkey.choose_category'),true);placeholder.hidden=true;folderSelect.prepend(placeholder);}
     else oldFolder.textContent=t('ui.hotkey.choose_category');
     if(folderSelect.value)newCategoryDisplay=folderSelect.value.replace(/^AHK\//,'');
     categorySelect.value=newCategoryDisplay;
     document.getElementById('addHotkeyNewName').placeholder='';
   }else if(file){
     const category=hotkeyCategoryFromSource(file);
     if(category)categorySelect.value=category;
   }
   if(isNew&&!newContextReady&&pending&&selector.selectedOptions[0])selector.selectedOptions[0].textContent=friendly(hotkeyTargetContext);
   selector.disabled=hotkeyOperationPending||isNew;
   categorySelect.disabled=hotkeyOperationPending||isNew;
   lowerSelector.disabled=hotkeyOperationPending||!isNew;
   hint.hidden=false;
   hint.textContent='*: '+t('ui.context.pending_hint');
   hint.style.visibility=pending&&file&&(!isNew||newContextReady)?'visible':'hidden';
   banner.textContent=hotkeyTargetContext?t('ui.hotkey.destination_file',{context:friendly(hotkeyTargetContext),file:file==='__new__'?t('ui.hotkey.new_file'):file}):t('ui.hotkey.destination_select');
   syncSave();
 };
 function openPicker(){
   if(hotkeyOperationPending||hotkeyEditorMode!=='add')return;
   const modal=document.getElementById('contextModal');
   const reuse=document.getElementById('hotkeyContextReuseSelect');
   reuse.replaceChildren();option(reuse,'',t('ui.context.choose'));
   const missing=available().filter(c=>!present(fileSelect.value).includes(c));
   for(const c of missing)option(reuse,c,friendly(c));
   document.getElementById('hotkeyContextReuse').hidden=!missing.length;
   document.getElementById('hotkeyContextPickerActions').hidden=false;
   document.getElementById('hotkeyContextUseButton').disabled=true;
   document.getElementById('hotkeyContextAppsHeading').hidden=false;
   document.getElementById('contextNameWrap').hidden=true;
   document.getElementById('contextModalTitle').textContent=t('ui.add_context');
   document.getElementById('createContextButton').textContent=t('ui.context.use');
   hotkeyContextPicking=true;modal.classList.add('hotkeyContextPicking');
   document.getElementById('addHotkeyModal').inert=true;
   syncSave();openContextModal();
 }
 const reuseSelect=document.getElementById('hotkeyContextReuseSelect');
 const useButton=document.getElementById('hotkeyContextUseButton');
 const validReuse=()=>available().includes(reuseSelect.value)&&!!reuseSelect.value;
 const syncPicker=()=>{
   if(hotkeyContextPicking)useButton.disabled=!(validReuse()||selectedContextApp);
 };
 reuseSelect.addEventListener('change',()=>{
   if(!hotkeyContextPicking)return;
   if(validReuse()){
     selectedContextApp=null;
     renderContextApps();
   }
   syncPicker();
 });
 const originalSelectApp=selectContextApp;
 selectContextApp=function(app){
   if(hotkeyContextPicking)reuseSelect.value='';
   originalSelectApp(app);syncPicker();
 };
 const originalLoadApps=loadContextApps;
 loadContextApps=function(...args){
   const result=originalLoadApps(...args);syncPicker();return result;
 };
 useButton.addEventListener('click',()=>{
   if(!hotkeyContextPicking||useButton.disabled)return;
   if(newMode())newContextReady=true;
   if(validReuse()){
     hotkeyTargetContext=reuseSelect.value;closeContextModal();refreshHotkeyContextInfo(hotkeyTargetContext);
   }else if(selectedContextApp)createContextFile();
 });
 document.getElementById('hotkeyContextPickerCancel').addEventListener('click',closeContextModal);
 // Capture before the original listener; never send the action sentinel as
 // a scope or overwrite the chosen context when the picker is cancelled.
 for(const target of [selector,lowerSelector])target.addEventListener('change',event=>{
   if(hotkeyEditorMode!=='add')return;
   event.stopImmediatePropagation();
   if(target!==destinationSelector()||target.disabled){target.value=hotkeyTargetContext;return;}
   if(target.value==='__add_context__'){
     target.value=hotkeyTargetContext;openPicker();return;
   }
   if(!target.value||target.value==='__separator__'){target.value=hotkeyTargetContext;return;}
   hotkeyTargetContext=target.value;
   if(newMode())newContextReady=true;
   refreshHotkeyContextInfo(hotkeyTargetContext);
 },true);
 // The new-file folder is authoritative; the upper category is a display
 // of that choice until an existing file is selected again.
 categorySelect.addEventListener('change',event=>{
   if(!newMode())return;
   event.stopImmediatePropagation();
   categorySelect.value=newCategoryDisplay;
 },true);
 folderSelect.addEventListener('change',()=>{
   if(!newMode())return;
   // Rebuild the upper file options for the chosen category, preserving + New.
   if(folderSelect.value){
     newCategoryDisplay=folderSelect.value.replace(/^AHK\//,'');
     categorySelect.value=newCategoryDisplay;
     populateHotkeyFileSelect('__new__');
   }
   refreshHotkeyContextInfo(hotkeyTargetContext);
 });
 document.getElementById('addHotkeyNewName').addEventListener('input',syncSave);
 const localEditorMessages={"Inserisci il codice AHK.": "ui.hotkey.error_empty", "Blocco troppo lungo per l’editor rapido (max 20.000 caratteri).": "ui.hotkey.error_length", "Inserisci il nome del nuovo file.": "ui.hotkey.error_filename", "Inserisci il nome del contesto.": "ui.context.error_name", "Operazione non confermata.": "ui.hotkey.error_unconfirmed", "Creazione non confermata.": "ui.hotkey.error_unconfirmed", "Save rejected": "ui.hotkey.error_unconfirmed", "Metadati sorgente mancanti. Rigenera la Map.": "ui.e3_hotkey_refresh", "Destinazione non determinata: scegli un file e, se richiesto, il suo contesto.": "ui.e3_hotkey_destination", "Scegli un file AHK o + Nuovo…": "ui.e3_hotkey_destination", "Nome file non valido.": "ui.notice.d03a7793f9"};
 const originalBackendMessage=setBackendMessage;
 setBackendMessage=function(id,message='',kind=''){
   if(['addHotkeyStatus','newContextStatus'].includes(id)&&kind==='error'&&Object.hasOwn(localEditorMessages,message))message=t(localEditorMessages[message]);
   return originalBackendMessage(id,message,kind);
 };
 const originalSetBusy=setHotkeyEditorBusy;
 setHotkeyEditorBusy=function(busy,...args){
   const result=originalSetBusy(busy,...args);
   if(hotkeyEditorMode==='add'){for(const el of [selector,categorySelect,fileSelect])el.removeAttribute('aria-disabled');selector.disabled=busy||newMode();categorySelect.disabled=busy||newMode();lowerSelector.disabled=busy||!newMode();syncSave();}
   if(hotkeyEditorMode==='edit'){
     // All edit routes (v1, v2 managed and v2 static) are source-pinned.
     const entry=editingHotkeyEntry;
     if(entry){
       const context=entry.context||entry.e3_context||'Global';
       document.getElementById('addHotkeyContextWrap').classList.remove('hidden');
       document.getElementById('addHotkeyContextInfo').hidden=true;
       document.getElementById('addHotkeyContextHint').hidden=true;
       document.getElementById('addHotkeyNewFileHeading').classList.add('hidden');
       document.getElementById('addHotkeyNewFilePanel').classList.add('hidden');
       selector.replaceChildren();option(selector,context,friendly(context));selector.value=context;
       // Do not infer/move the source when it is absent from the add inventory.
       const path=entry.source;
       if(path){
         const category=hotkeyCategoryFromSource(path)||path.split('/')[1]||'';
         if(!Array.from(categorySelect.options).some(o=>o.value===category))option(categorySelect,category,category);
         categorySelect.value=category;
         fileSelect.replaceChildren();option(fileSelect,path,path.split('/').at(-1));fileSelect.value=path;
       }
     }
     for(const id of ['addHotkeyCategory','addHotkeyFile','addHotkeyContext']){
       const select=document.getElementById(id);select.disabled=true;select.setAttribute('aria-disabled','true');
     }
   }
   return result;
 };
 const originalApplySettings=applyGeneralSettings;
 applyGeneralSettings=function(...args){const result=originalApplySettings(...args);
   if(document.getElementById('addHotkeyModal').classList.contains('on')&&hotkeyEditorMode==='add')refreshHotkeyContextInfo(hotkeyTargetContext);
   return result;
 };

})();
</script>'''
