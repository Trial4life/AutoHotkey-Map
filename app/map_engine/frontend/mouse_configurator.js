// Step 9A: independent mouse layout editor. Does not remap AHK hotkeys.
let mouseCfgState=null,mouseCfgOriginal=null,mouseCfgSelected=new Set(),mouseCfgUndo=[],mouseCfgRedo=[];
let mouseCfgDrag=null,mouseCfgBusy=false,mouseCfgClipboard=[],mouseCfgSnapValue=5,mouseCfgSnapTouched=false;
let mouseCfgInspectorLastId=null;
let mouseCfgCreateMode=false,mouseCfgCreateTemplateId='';
const mouseCfgClone=data=>JSON.parse(JSON.stringify(data));
const mouseCfgEl=id=>document.getElementById(id);
function mouseCfgRound(value,step=mouseCfgSnapValue){return step>0?Math.round(value/step)*step:Math.round(value)}
function mouseCfgStatus(message='',kind=''){const el=mouseCfgEl('mouseCfgStatus');el.textContent=message;el.className='configuratorStatus'+(kind?' '+kind:'')}
function mouseCfgDirty(){return !!mouseCfgState&&(mouseCfgCreateMode||JSON.stringify(mouseCfgState)!==JSON.stringify(mouseCfgOriginal)||mouseCfgSnapTouched)}
function mouseCfgSnapshot(before){mouseCfgUndo.push(before);if(mouseCfgUndo.length>90)mouseCfgUndo.shift();mouseCfgRedo=[]}
function mouseCfgMutate(fn){if(!mouseCfgState||mouseCfgBusy)return;const before=mouseCfgClone(mouseCfgState);fn();if(JSON.stringify(before)!==JSON.stringify(mouseCfgState))mouseCfgSnapshot(before);mouseCfgDraw()}
function mouseCfgDraftRekey(control){
  if(!control?._editor_draft||control._editor_manual_id)return;
  const oldId=String(control.id);
  const occupied=new Set(mouseCfgState.controls.filter(c=>c!==control).map(c=>String(c.id).toLowerCase()));
  const id=draftUniqueIdentity(draftKeySlug(control.label||control.input,'mouse-key'),occupied);
  if(oldId===id)return;
  control.id=id;
  if(mouseCfgSelected.has(oldId)){mouseCfgSelected.delete(oldId);mouseCfgSelected.add(id)}
}
function mouseCfgFinalizeDraftIds(data){
  for(const control of data.controls||[]){delete control._editor_draft;delete control._editor_manual_id}
}
function mouseCfgDraftSetId(control,requested){
  if(!control?._editor_draft)return t('ui.draft.saved_locked');
  const value=String(requested||'').trim();
  const error=editorIdentityError(mouseCfgState.controls,control,'id',value);
  if(error)return error;
  const oldId=String(control.id);control.id=value;control._editor_manual_id=true;
  if(mouseCfgSelected.has(oldId)){mouseCfgSelected.delete(oldId);mouseCfgSelected.add(value)}
  return '';
}
function mouseCfgUniqueId(prefix){const existing=new Set(mouseCfgState.controls.map(c=>String(c.id).toLowerCase()));let id=prefix||'new-control',i=2;while(existing.has(id.toLowerCase()))id=`${prefix}-${i++}`;return id}
function mouseCfgSelectedControls(){return (mouseCfgState?.controls||[]).filter(c=>mouseCfgSelected.has(String(c.id)))}
function mouseCfgSingle(){const rows=mouseCfgSelectedControls();return rows.length===1?rows[0]:null}
function mouseCfgBounds(){const geo=mouseCfgState.geometry;return {w:Math.max(50,Number(geo.canvas_width)||1000),h:Math.max(50,Number(geo.canvas_height)||300)}}
function mouseCfgUpdateToolbar(){mouseCfgEl('mouseCfgSaveAsButton').disabled=mouseCfgBusy;mouseCfgEl('mouseCfgNewFromTemplate').disabled=mouseCfgBusy;mouseCfgEl('mouseCfgDirty').classList.toggle('on',mouseCfgDirty());mouseCfgEl('mouseCfgUndo').disabled=mouseCfgBusy||!mouseCfgUndo.length;mouseCfgEl('mouseCfgRedo').disabled=mouseCfgBusy||!mouseCfgRedo.length;mouseCfgEl('mouseCfgDuplicate').disabled=mouseCfgBusy||!mouseCfgSelected.size;mouseCfgEl('mouseCfgDelete').disabled=mouseCfgBusy||!mouseCfgSelected.size;mouseCfgEl('mouseCfgSave').disabled=mouseCfgBusy||!mouseCfgDirty();mouseCfgEl('mouseCfgDeleteLayout').disabled=mouseCfgBusy||mouseCfgCreateMode;mouseCfgEl('mouseCfgDeleteLayout').title=mouseCfgCreateMode?'Il nuovo mouse non è ancora salvato.':'Elimina il layout corrente'}
function mouseCfgInspector(){
  const item=mouseCfgSingle();mouseCfgEl('mouseCfgInspector').hidden=!item;
  const count=mouseCfgSelected.size;
  renderMouseEditorOverview(count===0);
  mouseCfgEl('mouseCfgNoSelection').style.display=item?'none':'';
  if(!item){mouseCfgInspectorLastId=null;mouseCfgEl('mouseCfgNoSelection').textContent=count>1?t('ui.mouse.selected_n',{count}):t('ui.mouse.none');return}
  const changedControl=mouseCfgInspectorLastId!==String(item.id);
  mouseCfgInspectorLastId=String(item.id);
  const data={mouseCfgId:item.id,mouseCfgLabel:item.label||'',mouseCfgInput:item.input||'',mouseCfgSecondary:item.secondary_label||'',mouseCfgDisplay:item.display_name||'',mouseCfgFirmwareNote:item.firmware_note||'',mouseCfgX:item.x,mouseCfgY:item.y,mouseCfgW:item.w,mouseCfgH:item.h};
  for(const [id,value] of Object.entries(data)){const el=mouseCfgEl(id);if(changedControl||document.activeElement!==el)el.value=value}
  const idField=mouseCfgEl('mouseCfgId');
  idField.disabled=mouseCfgBusy||!item._editor_draft;
  idField.title=item._editor_draft?'':t('ui.draft.saved_locked');
  const nonConfigurable=item.configurable===false;
  mouseCfgEl('mouseCfgNonConfigurable').checked=nonConfigurable;
  const inputField=mouseCfgEl('mouseCfgInput');
  inputField.disabled=mouseCfgBusy||nonConfigurable;
  inputField.placeholder=nonConfigurable?t('ui.not_configurable_via_ahk'):'';
  inputField.title=nonConfigurable?t('ui.not_configurable_via_ahk'):'';
  if(nonConfigurable)inputField.value=''; // The saved input (if any) is not erased by a visual toggle.
  mouseCfgEl('mouseCfgFirmwareNoteField').hidden=!nonConfigurable;
  const previous=(MOUSE_LAYOUT.controls||[]).find(c=>c.id===item.id);
  const warns=[];
  if(!nonConfigurable&&previous&&previous.input!==item.input)warns.push(`Input originale: ${previous.input}. Le associazioni mostrate nella Map potrebbero cambiare.`);
  const duplicates=item.input?mouseCfgState.controls.filter(c=>c.id!==item.id&&String(c.input).toLowerCase()===String(item.input).toLowerCase()):[];
  if(!nonConfigurable&&duplicates.length)warns.push(`Input duplicato con ${duplicates.map(c=>c.label||c.id).join(', ')}.`);
  mouseCfgEl('mouseCfgInputWarning').textContent=warns.join(' ');
}
function mouseCfgDraw(){
  if(!mouseCfgState)return;
  const geo=mouseCfgBounds(),svg=mouseCfgEl('mouseCfgSvg');svg.replaceChildren();
  const W=geo.w+40,H=geo.h+40;svg.setAttribute('viewBox',`0 0 ${W} ${H}`);svg.style.width=`${W}px`;svg.style.height=`${H}px`;svg.classList.toggle('marqueeSelecting',mouseCfgDrag?.mode==='marquee');
  const NS='http://www.w3.org/2000/svg',mk=(tag,attrs={})=>{const e=document.createElementNS(NS,tag);for(const [k,v] of Object.entries(attrs))e.setAttribute(k,String(v));return e};
  const bg=mk('rect',{x:20,y:20,width:geo.w,height:geo.h,fill:'#111b26',stroke:'#58718a','stroke-width':1.4,rx:5});svg.append(bg);
  for(let x=0;x<=geo.w;x+=20)svg.append(mk('line',{x1:20+x,y1:20,x2:20+x,y2:20+geo.h,class:x%100===0?'mouseCfgGrid major':'mouseCfgGrid'}));
  for(let y=0;y<=geo.h;y+=20)svg.append(mk('line',{x1:20,y1:20+y,x2:20+geo.w,y2:20+y,class:y%100===0?'mouseCfgGrid major':'mouseCfgGrid'}));
  // Editor: identical stroke policy to Keyboard Configurator, independent
  // of whether a control has an active hotkey. Semantic mapping strokes
  // belong to Main Map only, not to geometry editing.
  for(const item of mouseCfgState.controls){
    const selected=mouseCfgSelected.has(String(item.id));
    const firmwareOnly=item.configurable===false;
    const g=mk('g',{class:'mouseCfgControl'+(selected?' selected':'')+(firmwareOnly?' firmwareOnly':''),transform:`translate(${20+Number(item.x)},${20+Number(item.y)})`});g.dataset.id=item.id;
    // A 1px SVG stroke centered on integer x/y produces half-pixel
    // antialiasing: the same color looks different from key to key.
    // Inset by .5px to align the default outline with Main Map CSS borders.
    const rect=mk('rect',{x:0.5,y:0.5,width:Math.max(0,Number(item.w)-1),height:Math.max(0,Number(item.h)-1),rx:9});g.append(rect);
    // Match .mouseKey (Main Map): a lone label is vertically centered; two
    // labels are centered as one optical block, independent of control height.
    const cy=Number(item.h)/2,hasSecondary=Boolean(item.secondary_label);
    const t=mk('text',{x:Number(item.w)/2,y:hasSecondary?cy-8:cy,
      'text-anchor':'middle','dominant-baseline':'middle'});
    t.textContent=String(item.label||item.input||item.id).slice(0,20);g.append(t);
    if(hasSecondary){const sec=mk('text',{x:Number(item.w)/2,y:cy+9,
      'text-anchor':'middle','dominant-baseline':'middle',class:'secondary'});
      sec.textContent=String(item.secondary_label).slice(0,20);g.append(sec)}
    if(selected&&mouseCfgSelected.size===1){const handle=mk('circle',{cx:Math.max(8,Number(item.w)-4),cy:Math.max(8,Number(item.h)-4),r:6,class:'resize'});handle.dataset.resize='1';g.append(handle)}
    g.addEventListener('pointerdown',e=>mouseCfgStart(e,item.id));svg.append(g);
  }
  if(mouseCfgDrag?.mode==='marquee'){
    const a=mouseCfgDrag.start,b=mouseCfgDrag.current||a;
    svg.append(mk('rect',{class:'mouseCfgMarquee'+(b.x<a.x?' crossing':''),
      x:20+Math.min(a.x,b.x),y:20+Math.min(a.y,b.y),width:Math.abs(b.x-a.x),height:Math.abs(b.y-a.y)}));
  }
  mouseCfgEl('mouseCfgName').value=document.activeElement===mouseCfgEl('mouseCfgName')?mouseCfgEl('mouseCfgName').value:(mouseCfgState.name||'');
  if(document.activeElement!==mouseCfgEl('mouseCfgWidth'))mouseCfgEl('mouseCfgWidth').value=geo.w;
  if(document.activeElement!==mouseCfgEl('mouseCfgHeight'))mouseCfgEl('mouseCfgHeight').value=geo.h;
  mouseCfgInspector();mouseCfgUpdateToolbar();
}
function mouseCfgPoint(e){const svg=mouseCfgEl('mouseCfgSvg'),box=svg.getBoundingClientRect(),v=svg.viewBox.baseVal;return {x:(e.clientX-box.left)*v.width/box.width-20,y:(e.clientY-box.top)*v.height/box.height-20}}
function mouseCfgCommitFocusedField(){
  // pointerdown.preventDefault() keeps sidebar inputs focused and can suppress
  // their native change event. Commit against the OLD selection before changing it.
  const active=document.activeElement;
  if(active&&active.matches?.('#mouseCfgInspector input, #mouseCfgName, #mouseCfgWidth, #mouseCfgHeight'))active.blur();
}
function mouseCfgRigidDelta(items,geo,dx,dy){
  // Clamp the selection as a single bounding box. Per-control clamping would
  // squash their relative spacing when one reaches a canvas edge first.
  if(!items.length)return {dx:0,dy:0};
  const left=Math.min(...items.map(c=>Number(c.x)));
  const top=Math.min(...items.map(c=>Number(c.y)));
  const right=Math.max(...items.map(c=>Number(c.x)+Number(c.w)));
  const bottom=Math.max(...items.map(c=>Number(c.y)+Number(c.h)));
  return {dx:Math.max(-left,Math.min(geo.w-right,dx)),
          dy:Math.max(-top,Math.min(geo.h-bottom,dy))};
}
function mouseCfgStart(e,id){
  if(mouseCfgBusy||e.button!==0)return;
  mouseCfgCommitFocusedField();
  e.preventDefault();e.stopPropagation();
  const multi=e.ctrlKey||e.metaKey,wasSelected=mouseCfgSelected.has(id);
  const resize=!!e.target?.dataset?.resize;
  if(resize)mouseCfgSelected=new Set([id]);
  else if(multi){if(!wasSelected)mouseCfgSelected.add(id)}
  else if(!wasSelected)mouseCfgSelected=new Set([id]);
  mouseCfgDrag={mode:resize?'resize':'move',start:mouseCfgPoint(e),before:mouseCfgClone(mouseCfgState),
    ids:new Set(mouseCfgSelected),changed:false,cloneOnDrag:multi&&!resize,cloned:false,
    ctrlToggleCandidate:multi&&wasSelected,pressedId:id};
  mouseCfgEl('mouseCfgSvg').setPointerCapture(e.pointerId);mouseCfgDraw();
}
function mouseCfgMove(e){
  if(!mouseCfgDrag||!mouseCfgState||mouseCfgBusy)return;
  const d=mouseCfgDrag,p=mouseCfgPoint(e);
  if(d.mode==='marquee'){
    d.current=p;d.moved=Math.hypot(p.x-d.start.x,p.y-d.start.y)>=3;
    const selected=new Set(d.additive?d.baseSelection:[]);
    if(d.moved){
      const x1=Math.min(d.start.x,p.x),x2=Math.max(d.start.x,p.x);
      const y1=Math.min(d.start.y,p.y),y2=Math.max(d.start.y,p.y);
      const crossing=p.x<d.start.x;
      for(const control of mouseCfgState.controls){
        const cx=Number(control.x),cy=Number(control.y),cr=cx+Number(control.w),cb=cy+Number(control.h);
        const hit=crossing?(cx<=x2&&cr>=x1&&cy<=y2&&cb>=y1)
          :(cx>=x1&&cr<=x2&&cy>=y1&&cb<=y2);
        if(hit)selected.add(String(control.id));
      }
    }
    mouseCfgSelected=selected;mouseCfgDraw();return;
  }
  const rawDx=p.x-d.start.x,rawDy=p.y-d.start.y;
  if(d.cloneOnDrag&&!d.cloned){
    if(Math.hypot(rawDx,rawDy)<3)return;
    const copies=[],ids=new Set();
    for(const original of d.before.controls.filter(item=>d.ids.has(item.id))){
      const copy=mouseCfgClone(original);
      copy.id=mouseCfgUniqueId(String(original.id)+'-copy');copy._editor_draft=true;delete copy._editor_manual_id;
      mouseCfgState.controls.push(copy);copies.push(copy);ids.add(copy.id);
    }
    mouseCfgSelected=ids;d.ids=ids;
    d.before.controls.push(...copies.map(mouseCfgClone));
    d.cloned=true;
  }
  const dx=mouseCfgRound(rawDx),dy=mouseCfgRound(rawDy);
  const geo=mouseCfgBounds();
  const originalGroup=d.before.controls.filter(item=>d.ids.has(item.id));
  const rigid=d.mode==='move'?mouseCfgRigidDelta(originalGroup,geo,dx,dy):{dx,dy};
  for(const item of mouseCfgState.controls){
    if(!d.ids.has(item.id))continue;const old=d.before.controls.find(x=>x.id===item.id);if(!old)continue;
    if(d.mode==='resize'){item.w=Math.max(10,Math.min(geo.w-Number(old.x),Number(old.w)+dx));item.h=Math.max(10,Math.min(geo.h-Number(old.y),Number(old.h)+dy))}
    else{item.x=Number(old.x)+rigid.dx;item.y=Number(old.y)+rigid.dy}
  }
  d.changed=JSON.stringify(d.before)!==JSON.stringify(mouseCfgState);mouseCfgDraw();
}
function mouseCfgEnd(){
 if(!mouseCfgDrag)return;
 const d=mouseCfgDrag;mouseCfgDrag=null;
 if(d.mode==='marquee'){
   if(!d.moved&&!d.additive)mouseCfgSelected.clear();
 }else if(d.cloned){
   // Undo must remove the clones, not just undo their movement.
   const before=mouseCfgClone(d.before);
   before.controls=before.controls.filter(c=>!d.ids.has(c.id));
   mouseCfgSnapshot(before);
 }else if(d.changed)mouseCfgSnapshot(d.before);
 else if(d.ctrlToggleCandidate)mouseCfgSelected.delete(d.pressedId);
 mouseCfgDraw();
}
function mouseCfgUndoAction(){if(!mouseCfgUndo.length||mouseCfgBusy)return;const indices=mouseCfgState.controls.map((c,i)=>mouseCfgSelected.has(c.id)?i:-1).filter(i=>i>=0);mouseCfgRedo.push(mouseCfgClone(mouseCfgState));mouseCfgState=mouseCfgUndo.pop();mouseCfgSelected=new Set(indices.map(i=>mouseCfgState.controls[i]?.id).filter(Boolean));mouseCfgDraw()}
function mouseCfgRedoAction(){if(!mouseCfgRedo.length||mouseCfgBusy)return;const indices=mouseCfgState.controls.map((c,i)=>mouseCfgSelected.has(c.id)?i:-1).filter(i=>i>=0);mouseCfgUndo.push(mouseCfgClone(mouseCfgState));mouseCfgState=mouseCfgRedo.pop();mouseCfgSelected=new Set(indices.map(i=>mouseCfgState.controls[i]?.id).filter(Boolean));mouseCfgDraw()}
function mouseCfgAdd(){mouseCfgMutate(()=>{const id=mouseCfgUniqueId('nuovo'),geo=mouseCfgBounds(),item={id,input:'F18',label:'Nuovo',x:mouseCfgRound(Math.max(0,geo.w-125)),y:mouseCfgRound(Math.max(0,geo.h-69)),w:120,h:64,_editor_draft:true};mouseCfgState.controls.push(item);mouseCfgSelected=new Set([id])});mouseCfgStatus('Controllo aggiunto · assegna un input AHK univoco prima di salvare.');}
function mouseCfgDuplicate(){const rows=mouseCfgSelectedControls();if(!rows.length)return;mouseCfgMutate(()=>{const ids=[];for(const item of rows){const copy=mouseCfgClone(item);copy.id=mouseCfgUniqueId(draftKeySlug(copy.label||copy.input,'mouse-key'));copy._editor_draft=true;delete copy._editor_manual_id;copy.x=Math.min(mouseCfgBounds().w-copy.w,Math.max(0,copy.x+mouseCfgSnapValue*2));copy.y=Math.min(mouseCfgBounds().h-copy.h,Math.max(0,copy.y+mouseCfgSnapValue*2));mouseCfgState.controls.push(copy);ids.push(copy.id)}mouseCfgSelected=new Set(ids)});mouseCfgStatus('Copia creata · verifica gli input duplicati prima di salvare.');}
function mouseCfgDelete(){if(!mouseCfgSelected.size)return;mouseCfgMutate(()=>{mouseCfgState.controls=mouseCfgState.controls.filter(c=>!mouseCfgSelected.has(c.id));mouseCfgSelected.clear()})}
function mouseCfgCopy(){mouseCfgClipboard=mouseCfgSelectedControls().map(mouseCfgClone)}
function mouseCfgPaste(){if(!mouseCfgClipboard.length)return;mouseCfgMutate(()=>{const ids=[];for(const item of mouseCfgClipboard){const copy=mouseCfgClone(item);copy.id=mouseCfgUniqueId(draftKeySlug(copy.label||copy.input,'mouse-key'));copy._editor_draft=true;delete copy._editor_manual_id;copy.x=Math.max(0,Math.min(mouseCfgBounds().w-copy.w,copy.x+mouseCfgSnapValue*2));copy.y=Math.max(0,Math.min(mouseCfgBounds().h-copy.h,copy.y+mouseCfgSnapValue*2));mouseCfgState.controls.push(copy);ids.push(copy.id)}mouseCfgSelected=new Set(ids)})}
function mouseCfgNudge(dx,dy,step){mouseCfgMutate(()=>{
  const group=mouseCfgSelectedControls();if(!group.length)return;
  const delta=mouseCfgRigidDelta(group,mouseCfgBounds(),dx*step,dy*step);
  for(const c of group){c.x+=delta.dx;c.y+=delta.dy}
})}
function mouseCfgValidate(data){
 if(!data.name?.trim())return 'Nome layout obbligatorio.';
 if(!Array.isArray(data.controls)||!data.controls.length)return 'Il layout deve contenere almeno un controllo.';
 const geo=data.geometry||{},w=Number(geo.canvas_width),h=Number(geo.canvas_height);
 if(!Number.isInteger(w)||!Number.isInteger(h)||w<50||h<50||w>5000||h>5000)return 'Dimensioni del canvas non valide.';
 const ids=new Set(),inputs=new Set();
 for(const c of data.controls){
   if(c.configurable!==undefined&&typeof c.configurable!=='boolean')return `${c.id}: configurabilità non valida.`;
   if(c.firmware_note!==undefined&&(typeof c.firmware_note!=='string'||c.firmware_note.length>500))return `${c.id}: tooltip non valido (massimo 500 caratteri).`;
   if(!c.id||ids.has(String(c.id).toLowerCase()))return 'ID controllo duplicato o mancante.';
   ids.add(String(c.id).toLowerCase());
   if(typeof c.input!=='string'||(c.input!==''&&!/^[A-Za-z0-9_]+$/.test(c.input)))return `Input AHK non valido: ${c.label||c.id}.`;
   if(c.input){
     if(inputs.has(c.input.toLowerCase()))return `Input AHK duplicato: ${c.input}.`;
     inputs.add(c.input.toLowerCase());
   }
   if(!['x','y','w','h'].every(f=>Number.isInteger(c[f])))return `Coordinate di ${c.id}: servono pixel interi.`;
   if(c.x<0||c.y<0||c.w<10||c.h<10||c.x+c.w>w||c.y+c.h>h)return `${c.label||c.id}: controllo fuori dal canvas.`;
 }
 return '';
}
function openMouseConfigurator(){
 if(currentMapTab!=='mouse'||mouseCfgBusy)return;
 mouseCfgCreateMode=false;mouseCfgCreateTemplateId='';
 mouseCfgOriginal=mouseCfgClone(MOUSE_LAYOUT);mouseCfgState=mouseCfgClone(MOUSE_LAYOUT);mouseCfgSelected=new Set();mouseCfgUndo=[];mouseCfgRedo=[];mouseCfgClipboard=[];mouseCfgDrag=null;
 // Canvas is an editing aid: enlarge only the working copy. The source JSON
 // remains untouched until the user explicitly saves the layout.
 mouseCfgState.geometry.canvas_width=Math.max(1000,Number(mouseCfgState.geometry.canvas_width)||0);
 mouseCfgState.geometry.canvas_height=Math.max(300,Number(mouseCfgState.geometry.canvas_height)||0);
 mouseCfgInspectorLastId=null;
 mouseCfgSnapValue=5;mouseCfgSnapTouched=false;mouseCfgEl('mouseCfgSnap').value='5';
 mouseCfgEl('mouseCfgTitle').textContent=t('ui.configurator.title',{name:mouseCfgState.name||mouseCfgState.id});
 mouseCfgEl('mouseConfigurator').classList.add('on');mouseCfgEl('mouseConfigurator').setAttribute('aria-hidden','false');document.body.classList.add('configuratorOpen');
 mouseCfgStatus('Trascina, seleziona o aggiungi un controllo. Snap predefinito: 5 px.');mouseCfgDraw();
}
function mouseCfgReallyClose(){mouseCfgEl('mouseConfigurator').classList.remove('on');mouseCfgEl('mouseConfigurator').setAttribute('aria-hidden','true');document.body.classList.remove('configuratorOpen');mouseCfgState=null;mouseCfgOriginal=null;mouseCfgCreateMode=false;mouseCfgCreateTemplateId='';mouseCfgInspectorLastId=null;mouseCfgSelected.clear();mouseCfgUndo=[];mouseCfgRedo=[]}
function mouseCfgClose(){if(mouseCfgBusy)return;if(mouseCfgDirty()){openLayoutDiscardModal({title:'Modifiche al mouse non salvate',body:'Le modifiche al layout mouse non sono state salvate. Vuoi scartarle?',action:mouseCfgReallyClose})}else mouseCfgReallyClose()}
function mouseCfgSetBusy(busy,msg=''){mouseCfgBusy=busy;for(const id of ['mouseCfgBack','mouseCfgSaveAsButton','mouseCfgNewFromTemplate','mouseCfgTemplateClose','mouseCfgTemplateCancel','mouseCfgTemplateCreate','mouseCfgTemplateCustomize','mouseCfgTemplateSelect','mouseCfgTemplateName','mouseCfgTemplateId','mouseCfgDeleteLayout','mouseCfgDeleteClose','mouseCfgDeleteCancel','mouseCfgDeleteConfirm','mouseCfgAdd','mouseCfgDelete','mouseCfgDuplicate','mouseCfgName','mouseCfgWidth','mouseCfgHeight','mouseCfgSnap'])mouseCfgEl(id).disabled=busy;mouseCfgStatus(msg,busy?'pending':'');mouseCfgUpdateToolbar()}
function mouseCfgDeleteFallback(){
  return deviceCatalog('mouse').filter(x=>String(x.id).toLowerCase()!==String(mouseCfgOriginal?.id||'').toLowerCase())
    .sort((a,b)=>String(a.name||a.id).localeCompare(String(b.name||b.id),'it',{sensitivity:'base'}))[0]||null;
}
function mouseCfgDeleteOpen(){
  if(mouseCfgBusy||!mouseCfgOriginal)return;
  const fallback=mouseCfgDeleteFallback();
  mouseCfgEl('mouseCfgDeleteName').textContent=mouseCfgOriginal.name||mouseCfgOriginal.id;
  mouseCfgEl('mouseCfgDeleteFallback').textContent=fallback?t('ui.notice.fallback_device',{name:fallback.name||fallback.id}):t('onboarding.delete_last_warning');
  setBackendMessage('mouseCfgDeleteStatus','');
  mouseCfgEl('mouseCfgDeleteModal').classList.add('on');mouseCfgEl('mouseCfgDeleteModal').setAttribute('aria-hidden','false');
}
function mouseCfgDeleteClose(){
  if(mouseCfgBusy)return;
  mouseCfgEl('mouseCfgDeleteModal').classList.remove('on');mouseCfgEl('mouseCfgDeleteModal').setAttribute('aria-hidden','true');
}
function mouseCfgDeleteConfirm(){
  if(mouseCfgBusy||!mouseCfgOriginal)return;
  const requestId=createActionRequestId();
  mouseCfgSetBusy(true,t('ui.delete_layout')+'…');
  setBackendMessage('mouseCfgDeleteStatus',t('ui.delete_layout')+'…','pending');
  window.location.href=actionProtocolUri('layout-delete',{request_id:requestId,kind:'mouse',layout_id:mouseCfgOriginal.id});
  waitForActionBackend(requestId,ack=>{
    if(!ack?.ok){mouseCfgSetBusy(false);const message=layoutDeleteError(ack?.message);setBackendMessage('mouseCfgDeleteStatus',message,'error');mouseCfgStatus(message,'error');return}
    setBackendMessage('mouseCfgDeleteStatus','✓ '+t('ui.layout_delete.done'),'success');
    mouseCfgStatus('✓ '+t('ui.layout_delete.done'),'success');
    // Preserve the Mouse tab (and current view state) after the fallback device is activated.
    setTimeout(reloadMapAfterHotkeyChange,500);
  });
}
function mouseCfgTemplateCatalog(){return Array.isArray(DATA.mouse_template_catalog)?DATA.mouse_template_catalog:[]}
function mouseCfgTemplateById(templateId){return DATA.mouse_templates?.[String(templateId||'')]||null}
function mouseCfgTemplateSelected(){return mouseCfgTemplateCatalog().find(t=>String(t.id)===mouseCfgEl('mouseCfgTemplateSelect').value)||null}
function mouseCfgTemplateRefresh(resetIdentity=false){
  const item=mouseCfgTemplateSelected();
  mouseCfgEl('mouseCfgTemplateMeta').textContent=item?`${item.control_count} controlli · ${item.file||''}`:t('ui.notice.b8d633d409');
  if(resetIdentity&&item){
    const used=new Set(deviceCatalog('mouse').map(t=>String(t.id).toLowerCase()));
    const base=slugLayoutId(String(item.id||'mouse').replace(/-default$/i,'')+'-custom')||'mouse-custom';
    let candidate=base,i=2;while(used.has(candidate.toLowerCase()))candidate=`${base}-${i++}`;
    mouseCfgEl('mouseCfgTemplateName').value=String(item.name||item.id).replace(/_default$/i,'')+' personalizzato';
    mouseCfgEl('mouseCfgTemplateId').value=candidate;
  }
}
function mouseCfgTemplateOpen(){
  if(mouseCfgBusy)return;
  const catalog=mouseCfgTemplateCatalog();
  if(!catalog.length){mouseCfgStatus(t('ui.notice.9abdf9bc2d'),'error');return}
  const select=mouseCfgEl('mouseCfgTemplateSelect');select.replaceChildren();
  for(const item of catalog){const opt=document.createElement('option');opt.value=String(item.id);opt.textContent=String(item.name||item.id);select.append(opt)}
  setBackendMessage('mouseCfgTemplateStatus','');mouseCfgTemplateRefresh(true);
  mouseCfgEl('mouseCfgTemplateModal').classList.add('on');mouseCfgEl('mouseCfgTemplateModal').setAttribute('aria-hidden','false');
  select.focus();
}
function mouseCfgTemplateClose(force=false){
  if(mouseCfgBusy&&!force)return;
  const modal=mouseCfgEl('mouseCfgTemplateModal');modal.classList.remove('on');modal.setAttribute('aria-hidden','true');
  setBackendMessage('mouseCfgTemplateStatus','');
}
function mouseCfgTemplateValues(){
  const selected=mouseCfgTemplateSelected();
  return {templateId:String(selected?.id||''),templateHash:String(selected?.file_hash||''),
    name:mouseCfgEl('mouseCfgTemplateName').value.trim(),layoutId:mouseCfgEl('mouseCfgTemplateId').value.trim()};
}
function mouseCfgTemplateValidate(values){
  if(!values.templateId||!mouseCfgTemplateById(values.templateId))return 'Scegli un modello mouse valido.';
  if(!values.name)return 'Inserisci il nome del nuovo mouse.';
  if(!/^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$/.test(values.layoutId))return 'ID non valido. Usa lettere, numeri, punto, trattino e underscore.';
  if(deviceCatalog('mouse').some(x=>String(x.id).toLowerCase()===values.layoutId.toLowerCase()))return `Esiste già un mouse con ID ${values.layoutId}.`;
  return '';
}
function mouseCfgTemplateData(values){
  const data=mouseCfgClone(mouseCfgTemplateById(values.templateId));
  data.id=values.layoutId;data.name=values.name;data.created_from_template=values.templateId;
  delete data.template;
  return data;
}
function mouseCfgTemplateConfirmDiscard(action){
  if(!mouseCfgDirty()){action();return}
  openLayoutDiscardModal({title:'Sostituire il mouse in modifica?',
    body:'Le modifiche non salvate al mouse corrente verranno scartate. Vuoi continuare con il nuovo modello?',
    cancel:'Continua a modificare',confirm:'Scarta e continua',action});
}
function mouseCfgTemplateCustomize(skipDiscard=false){
  if(mouseCfgBusy)return;
  const values=mouseCfgTemplateValues(),error=mouseCfgTemplateValidate(values);
  if(error){setBackendMessage('mouseCfgTemplateStatus',error,'error');return}
  if(!skipDiscard&&mouseCfgDirty()){mouseCfgTemplateConfirmDiscard(()=>mouseCfgTemplateCustomize(true));return}
  const data=mouseCfgTemplateData(values),invalid=mouseCfgValidate(data);
  if(invalid){setBackendMessage('mouseCfgTemplateStatus',invalid,'error');return}
  mouseCfgCreateMode=true;mouseCfgCreateTemplateId=values.templateId;
  mouseCfgState=data;mouseCfgOriginal=mouseCfgClone(data);mouseCfgSelected=new Set();mouseCfgUndo=[];mouseCfgRedo=[];
  mouseCfgClipboard=[];mouseCfgDrag=null;mouseCfgSnapValue=Number(data.geometry.snap_px??5);
  mouseCfgSnapTouched=false;mouseCfgEl('mouseCfgSnap').value=String(mouseCfgSnapValue);
  mouseCfgInspectorLastId=null;
  mouseCfgTemplateClose(true);
  // The same template modal can be launched directly from the empty Main Map.
  mouseCfgEl('mouseConfigurator').classList.add('on');
  mouseCfgEl('mouseConfigurator').setAttribute('aria-hidden','false');
  document.body.classList.add('configuratorOpen');
  mouseCfgEl('mouseCfgTitle').textContent=t('ui.configurator.new_title',{name:data.name});
  mouseCfgStatus(t('ui.notice.842b3a67df'),'pending');
  mouseCfgDraw();
}
async function mouseCfgTemplateCreate(skipDiscard=false){
  if(mouseCfgBusy)return;
  const values=mouseCfgTemplateValues(),error=mouseCfgTemplateValidate(values);
  if(error){setBackendMessage('mouseCfgTemplateStatus',error,'error');return}
  if(!skipDiscard&&mouseCfgDirty()){mouseCfgTemplateConfirmDiscard(()=>mouseCfgTemplateCreate(true));return}
  const data=mouseCfgTemplateData(values),invalid=mouseCfgValidate(data);
  if(invalid){setBackendMessage('mouseCfgTemplateStatus',invalid,'error');return}
  let payload;try{payload=await encodeLayoutPayload(data)}catch(err){setBackendMessage('mouseCfgTemplateStatus',String(err),'error');return}
  const requestId=createActionRequestId();
  mouseCfgSetBusy(true,'Creazione mouse da modello e rigenerazione mappa…');
  setBackendMessage('mouseCfgTemplateStatus','Creazione…','pending');
  window.location.href=actionProtocolUri('mouse-layout-save',{
    request_id:requestId,mode:'create',source_id:MOUSE_LAYOUT.id,source_hash:DATA.mouse_layout_hash,
    template_id:values.templateId,template_hash:values.templateHash,payload});
  waitForActionBackend(requestId,ack=>{
    if(!ack?.ok){mouseCfgSetBusy(false);setBackendMessage('mouseCfgTemplateStatus',ack?.message||'Creazione non confermata.','error');mouseCfgStatus(ack?.message||'Creazione non confermata.','error');return}
    setBackendMessage('mouseCfgTemplateStatus',`✓ ${ack.message||'Mouse creato.'}`,'success');
    reloadMapAfterHotkeyChange();
  });
}
function mouseCfgSaveAsOpen(){if(!mouseCfgState||mouseCfgBusy)return;mouseCfgEl('mouseCfgSaveAsName').value=(mouseCfgState.name||'Mouse')+(mouseCfgCreateMode?'':' copia');const existing=new Set(deviceCatalog('mouse').map(x=>String(x.id).toLowerCase()));let base=String(mouseCfgState.id||'mouse')+(mouseCfgCreateMode?'':'-copy'),id=base,i=2;while(existing.has(id.toLowerCase()))id=`${base}-${i++}`;mouseCfgEl('mouseCfgSaveAsId').value=id;setBackendMessage('mouseCfgSaveAsStatus','');mouseCfgEl('mouseCfgSaveAs').classList.add('on');mouseCfgEl('mouseCfgSaveAs').setAttribute('aria-hidden','false')}
function mouseCfgSaveAsClose(){if(mouseCfgBusy)return;mouseCfgEl('mouseCfgSaveAs').classList.remove('on');mouseCfgEl('mouseCfgSaveAs').setAttribute('aria-hidden','true')}
async function mouseCfgSave(mode='save'){
 if(!mouseCfgState||mouseCfgBusy)return;
 const fromSaveAs=mode==='save-as';
 if(mouseCfgCreateMode&&(mode==='save'||fromSaveAs))mode='create';
 mouseCfgCommitFocusedField();
 const data=mouseCfgClone(mouseCfgState);
 if(fromSaveAs){data.id=mouseCfgEl('mouseCfgSaveAsId').value.trim();data.name=mouseCfgEl('mouseCfgSaveAsName').value.trim();if(!/^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$/.test(data.id)){setBackendMessage('mouseCfgSaveAsStatus','ID non valido.','error');return}}
 data.geometry.snap_px=mouseCfgSnapValue;
 mouseCfgFinalizeDraftIds(data);
 const error=mouseCfgValidate(data);if(error){mouseCfgStatus(error,'error');if(fromSaveAs)setBackendMessage('mouseCfgSaveAsStatus',error,'error');return}
 let payload;try{payload=await encodeLayoutPayload(data)}catch(err){mouseCfgStatus(String(err),'error');return}
 mouseCfgSetBusy(true,'Verifica del layout, scrittura e rebuild…');
 const requestId=createActionRequestId();
 window.location.href=actionProtocolUri('mouse-layout-save',{request_id:requestId,mode,source_id:MOUSE_LAYOUT.id,source_hash:DATA.mouse_layout_hash,template_id:mouseCfgCreateMode?mouseCfgCreateTemplateId:'',template_hash:mouseCfgCreateMode?(mouseCfgTemplateCatalog().find(t=>String(t.id)===mouseCfgCreateTemplateId)?.file_hash||''):'',payload});
 waitForActionBackend(requestId,ack=>{
   if(!ack?.ok){mouseCfgSetBusy(false);mouseCfgStatus(ack?.message||'Salvataggio non confermato.','error');if(fromSaveAs)setBackendMessage('mouseCfgSaveAsStatus',ack?.message||'Salvataggio non confermato.','error');return}
   mouseCfgStatus(`✓ ${ack.message||'Layout mouse salvato.'}`,'success');
   setTimeout(reloadMapAfterHotkeyChange,450);
 });
}
function initMouseConfigurator(){
 const id=mouseCfgEl;
 id('mouseCfgBack').addEventListener('click',mouseCfgClose);id('mouseCfgUndo').addEventListener('click',mouseCfgUndoAction);id('mouseCfgRedo').addEventListener('click',mouseCfgRedoAction);id('mouseCfgAdd').addEventListener('click',mouseCfgAdd);id('mouseCfgDuplicate').addEventListener('click',mouseCfgDuplicate);id('mouseCfgDelete').addEventListener('click',mouseCfgDelete);id('mouseCfgSave').addEventListener('click',()=>mouseCfgSave('save'));id('mouseCfgSaveAsButton').addEventListener('click',mouseCfgSaveAsOpen);
 id('mouseCfgNewFromTemplate').addEventListener('click',mouseCfgTemplateOpen);
 id('mouseCfgTemplateSelect').addEventListener('change',()=>mouseCfgTemplateRefresh(true));
 id('mouseCfgTemplateClose').addEventListener('click',()=>mouseCfgTemplateClose());id('mouseCfgTemplateCancel').addEventListener('click',()=>mouseCfgTemplateClose());
 id('mouseCfgTemplateCreate').addEventListener('click',()=>mouseCfgTemplateCreate());id('mouseCfgTemplateCustomize').addEventListener('click',()=>mouseCfgTemplateCustomize());
 id('mouseCfgTemplateModal').addEventListener('click',e=>{if(e.target===id('mouseCfgTemplateModal'))mouseCfgTemplateClose()});
 id('mouseCfgDeleteLayout').addEventListener('click',mouseCfgDeleteOpen);
 id('mouseCfgDeleteClose').addEventListener('click',mouseCfgDeleteClose);
 id('mouseCfgDeleteCancel').addEventListener('click',mouseCfgDeleteClose);
 id('mouseCfgDeleteConfirm').addEventListener('click',mouseCfgDeleteConfirm);
 id('mouseCfgDeleteModal').addEventListener('click',e=>{if(e.target===id('mouseCfgDeleteModal'))mouseCfgDeleteClose()});
 id('mouseCfgSaveAsClose').addEventListener('click',mouseCfgSaveAsClose);id('mouseCfgSaveAsCancel').addEventListener('click',mouseCfgSaveAsClose);id('mouseCfgSaveAsConfirm').addEventListener('click',()=>mouseCfgSave('save-as'));
 id('mouseCfgSaveAs').addEventListener('click',e=>{if(e.target===id('mouseCfgSaveAs'))mouseCfgSaveAsClose()});
 id('mouseCfgHelp').addEventListener('click',()=>{id('mouseCfgHelpModal').classList.add('on');id('mouseCfgHelpModal').setAttribute('aria-hidden','false')});
 const helpClose=()=>{id('mouseCfgHelpModal').classList.remove('on');id('mouseCfgHelpModal').setAttribute('aria-hidden','true')};id('mouseCfgHelpClose').addEventListener('click',helpClose);id('mouseCfgHelpDone').addEventListener('click',helpClose);
 id('mouseCfgSnap').addEventListener('change',e=>{mouseCfgSnapValue=Number(e.target.value);mouseCfgSnapTouched=true;mouseCfgUpdateToolbar();mouseCfgStatus(mouseCfgSnapValue?`Snap impostato a ${mouseCfgSnapValue} px.`:'Snap disattivato.')});
 const edit=(input,field,clean=v=>v)=>{id(input).addEventListener('change',e=>{const value=clean(e.target.value);mouseCfgMutate(()=>{const row=mouseCfgSingle();if(row){if(field==='input'&&row.configurable===false)return;if(value===''&&['secondary_label','display_name'].includes(field))delete row[field];else row[field]=value}})})};
 id('mouseCfgId').addEventListener('change',e=>{
   const control=mouseCfgSingle();if(!control||!control._editor_draft){mouseCfgInspector();return}
   const error=editorIdentityError(mouseCfgState.controls,control,'id',e.target.value);
   if(error){mouseCfgStatus(error,'error');e.target.value=String(control.id);return}
   mouseCfgMutate(()=>mouseCfgDraftSetId(control,e.target.value));
 });
 id('mouseCfgLabel').addEventListener('change',e=>{const value=e.target.value;mouseCfgMutate(()=>{const row=mouseCfgSingle();if(row){row.label=value;mouseCfgDraftRekey(row)}})});edit('mouseCfgInput','input',v=>v.trim());edit('mouseCfgSecondary','secondary_label');edit('mouseCfgDisplay','display_name');edit('mouseCfgFirmwareNote','firmware_note');
 id('mouseCfgNonConfigurable').addEventListener('change',e=>{
   const checked=e.target.checked;
   mouseCfgMutate(()=>{const item=mouseCfgSingle();if(!item)return;if(checked)item.configurable=false;else delete item.configurable});
 });
 for(const [eid,field] of [['mouseCfgX','x'],['mouseCfgY','y'],['mouseCfgW','w'],['mouseCfgH','h']])id(eid).addEventListener('change',e=>{const value=Number(e.target.value);if(!Number.isInteger(value)){mouseCfgDraw();return}mouseCfgMutate(()=>{const c=mouseCfgSingle();if(c)c[field]=value})});
 id('mouseCfgName').addEventListener('change',e=>mouseCfgMutate(()=>mouseCfgState.name=e.target.value.trim()));
 for(const [eid,field] of [['mouseCfgWidth','canvas_width'],['mouseCfgHeight','canvas_height']])id(eid).addEventListener('change',e=>{const val=Number(e.target.value);if(!Number.isInteger(val)||val<50||val>5000){mouseCfgDraw();return}mouseCfgMutate(()=>mouseCfgState.geometry[field]=val)});
 const svg=id('mouseCfgSvg');
 svg.addEventListener('pointerdown',e=>{
   if(mouseCfgBusy||!mouseCfgState||e.button!==0||e.target.closest('.mouseCfgControl'))return;
   mouseCfgCommitFocusedField();e.preventDefault();const point=mouseCfgPoint(e),additive=e.ctrlKey||e.metaKey;
   mouseCfgDrag={mode:'marquee',start:point,current:point,additive,baseSelection:new Set(mouseCfgSelected),moved:false};
   svg.setPointerCapture(e.pointerId);mouseCfgDraw();
 });
 svg.addEventListener('pointermove',mouseCfgMove);svg.addEventListener('pointerup',mouseCfgEnd);svg.addEventListener('pointercancel',mouseCfgEnd);
 document.addEventListener('keydown',e=>{
   if(!id('mouseConfigurator').classList.contains('on'))return;
   if(id('layoutDiscardModal').classList.contains('on'))return;
   if(id('mouseCfgTemplateModal').classList.contains('on')){if(e.key==='Escape'){e.preventDefault();mouseCfgTemplateClose()}return}
   if(id('mouseCfgDeleteModal').classList.contains('on')){if(e.key==='Escape'){e.preventDefault();mouseCfgDeleteClose()}return}
   if(id('mouseCfgSaveAs').classList.contains('on')){if(e.key==='Escape'){e.preventDefault();e.stopImmediatePropagation();mouseCfgSaveAsClose()}return}
   if(id('mouseCfgHelpModal').classList.contains('on')){if(e.key==='Escape'){e.preventDefault();helpClose()}return}
   const typing=['INPUT','TEXTAREA','SELECT'].includes(document.activeElement?.tagName),mod=e.ctrlKey||e.metaKey,key=e.key.toLowerCase();
   if(e.key==='Escape'){e.preventDefault();mouseCfgClose();return}
   if(mod&&key==='s'){e.preventDefault();mouseCfgSave('save');return}
   if(mod&&key==='z'){e.preventDefault();e.shiftKey?mouseCfgRedoAction():mouseCfgUndoAction();return}
   if(mod&&key==='y'){e.preventDefault();mouseCfgRedoAction();return}
   if(typing)return;
   if(mod&&key==='c'){e.preventDefault();mouseCfgCopy();return}
   if(mod&&key==='v'){e.preventDefault();mouseCfgPaste();return}
   if(mod&&key==='d'){e.preventDefault();mouseCfgDuplicate();return}
   if(e.key==='Delete'){e.preventDefault();mouseCfgDelete();return}
   if(['ArrowLeft','ArrowRight','ArrowUp','ArrowDown'].includes(e.key)){e.preventDefault();mouseCfgNudge(e.key==='ArrowLeft'?-1:e.key==='ArrowRight'?1:0,e.key==='ArrowUp'?-1:e.key==='ArrowDown'?1:0,e.shiftKey?20:(mouseCfgSnapValue||1))}
 });
}
