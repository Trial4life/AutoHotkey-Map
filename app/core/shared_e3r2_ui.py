"""E3-R2 small UX enhancements to the ORIGINAL shared Map modals."""
SCRIPT=r'''<style>
/* The original File AHK filename control shares the hotkey editor suffix. */
#newAhkPanel .ahkmapFilenameWrap{display:flex;align-items:center;border:1px solid var(--line);border-radius:8px;background:#111923;min-width:0;overflow:hidden}
#newAhkPanel .ahkmapFilenameWrap:focus-within{outline:2px solid #8a9cff;border-color:#8a9cff}
#newAhkPanel .ahkmapFilenameWrap input{flex:1;min-width:0;border:0;outline:0;background:transparent;box-shadow:none}
#newAhkPanel .ahkmapFilenameSuffix{padding:0 11px 0 2px;font-family:var(--code-font);font-size:12px;color:#bdcde1;white-space:nowrap;user-select:none}
</style>
<script>
(function(){
 const input=document.getElementById('newAhkName');
 if(!input)throw Error('Original AHK filename field is missing');
 input.placeholder='MioFile.ahk';
 const wrap=document.createElement('div');wrap.className='ahkmapFilenameWrap';
 const suffix=document.createElement('span');suffix.className='ahkmapFilenameSuffix';suffix.textContent='.ahk';
 suffix.setAttribute('aria-hidden','true');
 input.parentElement.insertBefore(wrap,input);wrap.append(input,suffix);
 const normalize=()=>{
   const clean=input.value.replace(/\.ahk$/i,'').replace(/\./g,'');
   if(input.value!==clean)input.value=clean;
   suffix.style.visibility=clean.trim()?'visible':'hidden';
 };
 input.addEventListener('input',normalize);input.addEventListener('change',normalize);
 // The original opener clears the input programmatically, so a new panel
 // must never keep a stale visible extension from the previous attempt.
 const originalOpen=openProjectFilesModal;
 openProjectFilesModal=function(...args){const result=originalOpen(...args);normalize();return result};
 for(const id of ['newAhkFolder','addHotkeyNewFolder']){
   const element=document.getElementById(id);
   if(!element)continue;
   for(const option of element.options){
     if(/^AHK\/(?:Hotkeys|Apps|Lib|Features)$/.test(option.value))
       option.textContent=id==='addHotkeyNewFolder'?option.value.slice(4):option.value.replace('/',String.fromCharCode(92));
   }
 }
 // Visible labels may be friendly, but the underlying select values remain
 // exact technical context expressions for the relevant AHK writer.
 const format=()=>{
   const dropdown=document.getElementById('addHotkeyContext');
   if(!dropdown)return;
   for(const option of dropdown.options){
     const label=DATA.ahkmap_context_labels?.[option.value];
     if(label)option.textContent=label[0].toUpperCase()+label.slice(1);
   }
 };
 const refresh=refreshHotkeyContextInfo;
 refreshHotkeyContextInfo=function(...args){const result=refresh(...args);format();return result;};
 normalize();
})();
</script>'''
