// Trusted, managed-only catalog. A generator returns one action, never a
// declaration, scope or write request. Each action owns its parameter type.
const commandPresets=(()=>{
  const catalog=/* MAP_PRESET_DATA */;
  function literal(value,v2){
    let out='"';
    for(const c of value){
      if(c==='"')out+=v2?'`"':'""';
      else if(c==='`')out+='``';
      else if(c==='\n')out+='`n';
      else if(c==='\t')out+='`t';
      // A space followed by a semicolon can start a comment even inside
      // an AHK v2 string. Quote it in every literal, including Send and Run.
      else if(c===';'||(!v2&&'%,'.includes(c)))out+='`'+c;
      else out+=c;
    }
    return out+'"';
  }
  function parameter(action,value,v2){
    const id=action.type;
    if(!action||typeof v2!=='boolean'||typeof value!=='string')return {error:'invalid'};
    const raw=value.replace(/\r\n?/g,'\n');
    if(id==='maproot'&&!raw.length)return {code:'""'};
    if(!raw.length)return {error:'required'};
    if(/[\x00-\x08\x0b-\x1f\x7f-\x9f\u2028\u2029\ud800-\udfff]/u.test(raw)||
        (!action.multi&&/[\n\t]/.test(raw)))return {error:'invalid'};
    if(id==='enum'){
      return action.options.includes(raw)?{code:literal(raw,v2)}:{error:'invalid'};
    }
    if(id==='integer'){
      if(!/^\d+$/.test(raw)||!Number.isSafeInteger(Number(raw))||Number(raw)>action.max||Number(raw)<action.min)return {error:action.label};
      return {code:String(Number(raw))};
    }
    let arg=raw;
    if(id==='web'){
      if(!/^https?:\/\/[^/\\?#]/i.test(raw)||/[\s"<>\\]/.test(raw))return {error:'url'};
      try{
        const url=new URL(raw);
        if(!url.hostname||url.username||url.password)return {error:'url'};
      }catch(_){return {error:'url'};}
    }else if(['app','file','folder','maproot'].includes(id)){
      // Accept a single local drive path. Never append a free-form command line.
      if(!/^[a-z]:\\[^<>:"|?*]*$/i.test(raw)||/[. ](?:\\|$)/.test(raw)||
          (!['folder','maproot'].includes(id)&&raw.endsWith('\\'))||
          (id==='app'&&!/\.exe$/i.test(raw)))return {error:id==='app'?'exe':'path'};
      if(id==='maproot')return {code:literal(raw.replace(/\\+$/,''),v2)};
      arg='"'+raw+'"';
    }
    if(id==='sequence'&&!raw.trim())return {error:'sequence'};
    return {code:literal(arg,v2)};
  }
  function generate(id,values,v2){
    const action=catalog.find(item=>item.id===id);
    if(!action||typeof v2!=='boolean'||!values||typeof values!=='object')return {error:'invalid'};
    const args=new Map();
    for(const spec of action.parameters){
      const value=parameter(spec,values[spec.id],v2);
      if(value.error)return {...value,field:spec.id};
      args.set(spec.id,value.code);
    }
    // Substitute once. User strings are never reinterpreted as placeholders.
    const code=action[v2?'v2':'v1'].replace(/{{([a-z][a-z0-9_]*)}}/g,(_,key)=>args.get(key));
    return new TextEncoder().encode(code).length>4096?{error:'long'}:{code};
  }
  return {catalog,generate};
})();

// The existing textarea stays authoritative while the form is open. The
// preview can only be adopted through the explicit button below.
function createPresetPanel({get,v2,drawDevice,resolveKey,hasKeyboard,hasMouse,current,preview,enter,leave,blocked,sync}){
  const panel=get('presetPanel'),select=get('presetAction'),use=get('presetUse');
  const input=get('presetInput'),multi=get('presetText'),output=get('presetPreview');
  const codeTab=get('hotkeyCodeMode'),presetTab=get('hotkeyPresetMode');
  const confirm=get('presetConfirm'),accept=get('presetAccept');
  const values=new Map(),controls=new Map();
  const extra=get('presetExtra');
  let active=false,action=null,last=null,proposal=null;
  const label=id=>t('ui.preset.'+id);
  const browse=get('presetBrowse'),picker=get('sendPicker');
  let pending=null;
  const icons={
    map:'M3 4H21V20H3ZM3 8H21M6 12H8M11 12H13M16 12H18M8 16H16',
    helper:'M17 10A7 7 0 1 1 3 10A7 7 0 1 1 17 10M15 15L21 21',
    restart:'M4 10A8.5 8.5 0 1 1 5 17M4 4V10H10',
    message:'M4 3H20Q22 3 22 5V15Q22 17 20 17H10L4 21V17Q2 17 2 15V5Q2 3 4 3ZM7 8H17M7 12H13',
    wait:'M21 12A9 9 0 1 1 3 12A9 9 0 1 1 21 12M12 7V12L16 14',
    text:'M4 7V4H20V7M12 4V20M8 20H16',
    keys:'M2 5H22V19H2ZM6 10H7M11 10H12M16 10H17M7 15H17',
    app:'M3 4H21V20H3ZM3 8H21M10 11L15 14L10 17Z',
    file:'M5 2H14L19 7V22H5ZM14 2V7H19M9 12H15M9 16H15',
    folder:'M2 5H10L12 8H22V20H2ZM2 11H22',
    web:'M22 12A10 10 0 1 1 2 12A10 10 0 1 1 22 12M2 12H22M12 2Q3 12 12 22Q21 12 12 2'
  };
  // Filters belong to this editor draft. Applying a filter changes the
  // suggestions, never the chosen action or its parameter values.
  const filters=get('presetFilters'),filterButton=get('presetFilterButton');
  const filterOptions=get('presetFilterOptions'),clear=get('presetFilterClear');
  const groups=Array.from(new Set(commandPresets.catalog.map(item=>item.group)));
  const checks=new Map();
  let selectedGroups=new Set();
  function updateFilterButton(){
    filterButton.setAttribute('aria-pressed',String(selectedGroups.size>0));
    const names=Array.from(selectedGroups,label);
    filterButton.title=[label('filter'),...names].join(' · ');
    filterButton.setAttribute('aria-label',filterButton.title);
  }
  function updateClear(){
    clear.disabled=!Array.from(checks.values()).some(box=>box.checked);
  }
  function installFilters(){
    filterButton.addEventListener('click',()=>{
      closeList();
      checks.clear();filterOptions.replaceChildren();
      for(const group of groups){
        const row=document.createElement('label'),box=document.createElement('input');
        box.type='checkbox';box.value=group;box.checked=selectedGroups.has(group);
        box.addEventListener('change',updateClear);
        const name=document.createElement('span');name.textContent=label(group);
        row.append(box,name);filterOptions.append(row);checks.set(group,box);
      }
      updateClear();filters.showModal();
    });
    clear.addEventListener('click',()=>{
      selectedGroups.clear();
      updateFilterButton();
      filters.close();
    });
    filters.addEventListener('keydown',e=>e.stopPropagation());
    get('presetFilterCancel').addEventListener('click',()=>filters.close());
    let outside=false;
    const onBackdrop=e=>{
      if(e.target!==filters)return false;
      const r=filters.getBoundingClientRect();
      return e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom;
    };
    filters.addEventListener('pointerdown',e=>{outside=onBackdrop(e);});
    filters.addEventListener('click',e=>{
      if(outside&&onBackdrop(e))filters.close();
      outside=false;
    });
    get('presetFilterApply').addEventListener('click',()=>{
      selectedGroups=new Set(groups.filter(group=>checks.get(group).checked));
      if(selectedGroups.size===groups.length)selectedGroups.clear();
      updateFilterButton();filters.close();
      select.focus();openList();
    });
  }
  const list=get('presetList');
  let matches=[],cursor=-1;
  function showSelection(){
    select.value=label(action.id);
    select.setSelectionRange(0,0);
    select.dataset.action=action.id;
    get('presetIcon').setAttribute('d',icons[action.id]||icons.file);
  }
  function closeList(){
    if(list.hidden)return;
    list.hidePopover?.();
    list.hidden=true;
    select.setAttribute('aria-expanded','false');
    select.removeAttribute('aria-activedescendant');
    if(action)showSelection();
  }
  function point(index,keyboard=true){
    cursor=index;
    matches.forEach((item,i)=>item.row.classList.toggle('highlight',i===cursor));
    if(index<0){select.removeAttribute('aria-activedescendant');return;}
    const row=matches[index].row;
    select.setAttribute('aria-activedescendant',row.id);
    if(keyboard)row.scrollIntoView({block:'nearest'});
  }
  function placeList(){
    if(list.hidden)return;
    const r=select.getBoundingClientRect();
    const modal=get('addHotkeyModal').querySelector('.modalBox').getBoundingClientRect();
    const top=Math.max(0,modal.top)+8,bottom=Math.min(window.innerHeight,modal.bottom)-8;
    const below=bottom-r.bottom-4,above=r.top-4-top;
    const width=Math.min(Math.max(290,r.width),window.innerWidth-16,modal.width-16);
    const left=Math.max(8,modal.left+8,Math.min(r.left,modal.right-width-8,window.innerWidth-width-8));
    Object.assign(list.style,{width:width+'px',left:left+'px'});
    // Nine measured rows, including variable label heights and group gaps.
    const first=matches[0]?.row,last=matches[Math.min(matches.length,9)-1]?.row;
    const limit=first?Math.ceil(last.getBoundingClientRect().bottom-first.getBoundingClientRect().top)+10:52;
    const up=below<limit&&above>below;
    Object.assign(list.style,{top:up?'auto':(r.bottom+4)+'px',
      bottom:up?(window.innerHeight-r.top+4)+'px':'auto',
      maxHeight:Math.max(0,Math.min(limit,up?above:below))+'px'});
  }
  function chooseAction(item){
    closeList();showField(item);
    select.focus();select.setSelectionRange(0,0);
  }
  function search(query){
    const norm=value=>value.normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase();
    const words=norm(query).trim().split(/\s+/);
    list.replaceChildren();matches=[];
    let previous;
    for(const item of commandPresets.catalog){
      if(selectedGroups.size&&!selectedGroups.has(item.group))continue;
      const command=item[v2()?'v2':'v1'].match(/^\w+/)?.[0]||'';
      const text=norm([label(item.id),label(item.group),command,item.id].join(' '));
      if(!words.every(word=>text.includes(word)))continue;
      const row=document.createElement('div'),name=document.createElement('span');
      row.id='presetOption_'+item.id;row.dataset.action=item.id;
      row.setAttribute('role','option');row.setAttribute('aria-selected',String(action===item));
      const svg=document.createElementNS(NS,'svg'),path=document.createElementNS(NS,'path');
      svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('aria-hidden','true');
      path.setAttribute('d',icons[item.id]||icons.file);svg.append(path);
      name.textContent=label(item.id);row.append(svg,name);
      if(previous!==item.group){
        const category=document.createElement('small');category.textContent=label(item.group);
        row.classList.add('groupStart');row.append(category);previous=item.group;
      }
      const index=matches.length;
      const hover=()=>{if(cursor!==index)point(index,false);};
      row.addEventListener('pointerenter',hover);
      row.addEventListener('pointermove',hover);
      row.addEventListener('pointerleave',()=>{if(cursor===index)point(-1,false);});
      row.addEventListener('mousedown',e=>e.preventDefault());
      row.addEventListener('click',()=>chooseAction(item));
      matches.push({row,item});list.append(row);
    }
    if(!matches.length){
      const empty=document.createElement('div');
      empty.setAttribute('role','status');empty.textContent=label('empty');list.append(empty);
    }
    if(list.hidden){
      list.hidden=false;list.showPopover?.();
      select.setAttribute('aria-expanded','true');
    }
    list.scrollTop=0;placeList();
    point(query&&matches.length?0:-1);
  }
  function openList(){
    select.value='';search('');
  }
  function installSearch(){
    list.addEventListener('pointerleave',()=>point(-1,false));
    list.addEventListener('pointermove',e=>{if(e.target===list&&cursor!==-1)point(-1,false);});
    select.addEventListener('beforeinput',()=>{
      if(list.hidden)select.value='';
    });
    select.addEventListener('focus',()=>{
      if(list.hidden)select.setSelectionRange(0,0);
    });
    select.addEventListener('click',()=>{if(list.hidden)openList();});
    select.addEventListener('input',()=>search(select.value));
    select.addEventListener('blur',closeList);
    select.addEventListener('keydown',e=>{
      if(e.isComposing)return;
      if(['ArrowDown','ArrowUp'].includes(e.key)){
        e.preventDefault();e.stopPropagation();
        if(list.hidden)openList();
        if(matches.length){
          const down=e.key==='ArrowDown';
          point(cursor<0?(down?0:matches.length-1):(cursor+(down?1:-1)+matches.length)%matches.length);
        }
      }else if(e.key==='Enter'||(!list.hidden&&e.key==='Escape')){
        e.preventDefault();e.stopPropagation();
        if(e.key==='Escape')closeList();
        else if(list.hidden)openList();
        else if(cursor>=0)chooseAction(matches[cursor].item);
      }
    });
    window.addEventListener('resize',placeList);
    window.addEventListener('scroll',placeList,true);
  }
  function positionField(spec,key){
    const caption=document.createElement('label'),trigger=document.createElement('button');
    const menu=document.createElement('div'),items=[];
    trigger.type='button';trigger.id='presetField_position';
    caption.htmlFor=trigger.id;caption.textContent=label(spec.label);
    menu.id='presetPositions';menu.setAttribute('popover','auto');
    menu.setAttribute('role','group');menu.setAttribute('aria-label',caption.textContent);
    trigger.setAttribute('aria-controls',menu.id);
    trigger.setAttribute('aria-expanded','false');
    controls.set(spec.id,trigger);
    const choose=id=>{
      trigger.value=id;trigger.textContent=label(id);
      trigger.setAttribute('aria-label',caption.textContent+' · '+label(id));
      for(const b of items)b.setAttribute('aria-pressed',String(b.value===id));
    };
    const close=()=>{menu.hidePopover();trigger.focus({preventScroll:true});};
    spec.options.forEach((id,i)=>{
      const b=document.createElement('button');
      b.type='button';b.value=id;b.title=label(id);b.tabIndex=-1;
      b.setAttribute('aria-label',b.title);
      if(id==='cursor')b.textContent=b.title;
      else{
        const monitor=document.createElement('span');
        monitor.style.setProperty('--x',(i%3)*50+'%');
        monitor.style.setProperty('--y',Math.floor(i/3)*50+'%');
        b.append(monitor);
      }
      b.onclick=()=>{choose(id);values.set(key,id);render();close();};
      items.push(b);menu.append(b);
    });
    function place(){
      const r=trigger.getBoundingClientRect();
      menu.style.width=r.width+'px';
      const h=menu.offsetHeight||130;
      menu.style.left=Math.max(4,Math.min(innerWidth-r.width-4,r.left))+'px';
      menu.style.top=Math.max(4,r.bottom+h+5<=innerHeight?r.bottom+4:r.top-h-4)+'px';
    }
    menu.ontoggle=()=>{
      const open=menu.matches(':popover-open');
      if(open){
        place();items.find(b=>b.value===trigger.value).focus({preventScroll:true});
      }
      trigger.setAttribute('aria-expanded',String(open));
      for(const event of ['resize','scroll'])
        window[open?'addEventListener':'removeEventListener'](event,place,true);
    };
    trigger.popoverTargetElement=menu;
    menu.onbeforetoggle=e=>{if(e.newState==='open')place();};
    menu.onkeydown=e=>{
      e.stopPropagation();
      if(e.key==='Tab'){close();return;}
      if(e.key==='Escape'){e.preventDefault();close();return;}
      const i=items.indexOf(e.target);
      const next={ArrowLeft:i-1,ArrowRight:i+1,ArrowDown:Math.min(i+3,9),
        ArrowUp:i===9?7:i-3,Home:0,End:9}[e.key];
      if(next!==undefined){e.preventDefault();items[next]?.focus({preventScroll:true});}
    };
    choose(values.get(key)??spec.default);
    extra.append(caption,trigger,menu);
  }
  function cancelTools(){
    const positions=get('presetPositions');
    if(positions?.matches?.(':popover-open'))positions.hidePopover();
    closeList();
    pending=null;browse.disabled=false;
    if(filters.open)filters.close();
    if(picker.open)picker.close();
    original=null;draft.value='';
  }
  function sendToken(item,mouse){
    const raw=resolveKey(item);
    if(!raw)return '';
    // Send uses Ctrl+Alt as the portable AltGr chord. The directional
    // hotkey prefix <^>! would also type the angle brackets in Send.
    const symbols={Ctrl:'^',LCtrl:'^',RCtrl:'^',Shift:'+',LShift:'+',RShift:'+',
      Alt:'!',LAlt:'!',RAlt:'!',AltGr:'^!',Win:'#',LWin:'#',RWin:'#'};
    const parts=raw.split('+');
    if(parts.every(key=>Object.hasOwn(symbols,key)))return parts.map(key=>symbols[key]).join('');
    const key=ahkKeyName(raw);
    if(key.length===1)return '!^+#{}'.includes(key)?'{'+key+'}':key.toLowerCase();
    return /^[a-z0-9_]+$/i.test(key)?'{'+key+'}':'';
  }
  // Keep the entire sequence local until the user confirms it. Device changes
  // only redraw the grid, so the text and its selection survive the switch.
  const draft=get('sendDraft'),apply=get('sendApply');
  const keyboardTab=get('sendKeyboardTab'),mouseTab=get('sendMouseTab');
  let original=null;
  function checkDraft(){
    const result=commandPresets.generate('keys',{value:draft.value},v2());
    const invalid=!!result.error&&result.error!=='required';
    draft.setAttribute('aria-invalid',String(invalid));
    get('sendError').textContent=invalid?label(result.error):'';
    apply.disabled=!!result.error||blocked()||input.value!==original;
  }
  function showDevice(mouse){
    const grid=get('sendGrid');
    const token=item=>sendToken(item,mouse);
    keyboardTab.setAttribute('aria-pressed',String(!mouse));
    mouseTab.setAttribute('aria-pressed',String(mouse));
    drawDevice(grid,mouse,item=>!!token(item),item=>{
      const value=token(item);
      if(!picker.open||!value)return;
      draft.setRangeText(value,draft.selectionStart,draft.selectionEnd,'end');
      checkDraft();
      draft.focus();
    });
    const items=mouse?DATA.mouse_layout.controls:KEYBOARD_LAYOUT.keys;
    Array.from(grid.children).forEach((el,i)=>{
      const value=token(items[i]);
      el.querySelectorAll('title').forEach(node=>node.remove());
      const description=value?[items[i].label||items[i].input,value].join(' → '):t('ui.not_configurable');
      el.setAttribute('aria-label',description);
      if(value){
        const hint=document.createElementNS(NS,'title');hint.textContent=description;el.prepend(hint);
      }
      el.dataset.send=value;
    });
  }
  function pick(mouse){
    if(!active||blocked()||action?.id!=='keys'||picker.open)return;
    original=input.value;
    draft.value=original;
    checkDraft();
    showDevice(mouse);
    picker.showModal();
    draft.focus();
    draft.setSelectionRange(input.selectionStart,input.selectionEnd,input.selectionDirection);
  }
  function finishPick(commit){
    if(!picker.open)return;
    if(commit){
      checkDraft();
      if(apply.disabled||!active||action?.id!=='keys')return;
    }
    const start=draft.selectionStart,end=draft.selectionEnd;
    picker.close();
    if(commit){
      input.value=draft.value;
      input.oninput();
      input.setSelectionRange(start,end);
    }
    original=null;draft.value='';
    input.focus();
  }
  function installTools(){
    installSearch();installFilters();
    get('sendKeyboard').addEventListener('click',()=>pick(false));
    get('sendMouse').addEventListener('click',()=>pick(true));
    keyboardTab.disabled=!hasKeyboard;
    mouseTab.disabled=!hasMouse;
    keyboardTab.addEventListener('click',()=>showDevice(false));
    mouseTab.addEventListener('click',()=>showDevice(true));
    draft.addEventListener('input',checkDraft);
    apply.addEventListener('click',()=>finishPick(true));
    get('sendCancel').addEventListener('click',()=>finishPick(false));
    picker.addEventListener('cancel',e=>{e.preventDefault();finishPick(false);});
    picker.addEventListener('keydown',e=>{
      e.stopPropagation();
      if(e.isComposing||e.defaultPrevented)return;
      if(e.key==='Escape'){e.preventDefault();finishPick(false);}
      else if(e.key==='Enter'&&(e.target===draft||e.ctrlKey)){
        e.preventDefault();finishPick(true);
      }
    });
    const outside=e=>{
      if(e.target!==picker)return false;
      const r=picker.getBoundingClientRect();
      return e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom;
    };
    let backdrop=false;
    picker.addEventListener('pointerdown',e=>{backdrop=outside(e);});
    picker.addEventListener('click',e=>{
      if(backdrop&&outside(e))finishPick(false);
      backdrop=false;
    });
    browse.addEventListener('click',()=>{
      if(!active||blocked()||pending||browse.hidden)return;
      pending={id:createActionRequestId(),original:input.value};
      browse.disabled=true;
      window.parent.postMessage({app:'AutoHotkeyMap',action:'preset-browse',kind:action.id==='map'?'folder':action.id,request_id:pending.id},'*');
    });
    window.addEventListener('message',e=>{
      const msg=e.data;
      if(e.source!==window.parent||msg?.app!=='AutoHotkeyMap'||msg.action!=='preset-browse-result'||
          !pending||pending.id!==msg.request_id)return;
      const unchanged=input.value===pending.original;
      pending=null;browse.disabled=false;
      if(!active||blocked()||!unchanged||msg.cancelled||confirm.open)return;
      if(msg.failed||typeof msg.path!=='string'){
        setBackendMessage('addHotkeyStatus',label('browse_error'),'error');return;
      }
      setBackendMessage('addHotkeyStatus','');
      input.value=msg.path;input.oninput();input.focus();
    });
  }
  function showField(item=action||commandPresets.catalog[0]){
    closeList();
    if(action!==item)cancelTools();
    action=item;
    showSelection();
    browse.hidden=!['app','file','folder','map'].includes(action.id);
    const hint=get('presetHint');
    hint.hidden=!action.hint;hint.textContent=action.hint?label(action.hint):'';
    get('presetParam').hidden=true;
    get('presetTools').hidden=!action.parameters.length||action.parameters[0].multi||action.parameters[0].type==='enum';
    get('sendKeyboard').hidden=action.id!=='keys'||!hasKeyboard;
    get('sendMouse').hidden=action.id!=='keys'||!hasMouse;
    input.hidden=multi.hidden=true;
    controls.clear();extra.replaceChildren();
    if(action.id==='helper'){
      extra.className='helperFields';
    }else extra.className='';
    action.parameters.forEach((spec,index)=>{
      const key=action.id+'.'+spec.id;
      if(spec.type==='integer'&&spec.slider){
        const field=document.createElement('div'),caption=document.createElement('label');
        const value=document.createElement('output'),el=document.createElement('input');
        field.className='presetCount';
        el.id='presetField_'+spec.id;el.type='range';
        el.min=spec.min;el.max=spec.max;el.step=1;
        caption.htmlFor=el.id;caption.textContent=label(spec.label);
        value.setAttribute('for',el.id);
        el.value=values.get(key)??spec.default;
        controls.set(spec.id,el);
        const update=()=>{
          value.value=el.value;
          el.style.setProperty('--progress',100*(Number(el.value)-spec.min)/(spec.max-spec.min)+'%');
        };
        el.oninput=()=>{update();values.set(key,el.value);render();};
        update();
        field.append(caption,value,el);extra.append(field);
        return;
      }
      if(action.id==='helper'&&spec.id==='position')return positionField(spec,key);
      if(spec.checkbox){
        const row=document.createElement('label'),el=document.createElement('input');
        el.id='presetField_'+spec.id;el.type='checkbox';
        el.value=values.get(key)??spec.default;
        el.checked=el.value==='on';
        controls.set(spec.id,el);
        el.onchange=()=>{
          el.value=el.checked?'on':'off';
          values.set(key,el.value);render();
        };
        row.append(el,document.createTextNode(label(spec.label)));
        extra.append(row);
        return;
      }
      const base=index===0&&spec.type!=='enum';
      const labelEl=base?get('presetParam'):document.createElement('label');
      if(!index)get('presetParam').hidden=!base;
      const el=base?(spec.multi?multi:input):document.createElement(
        spec.type==='enum'?'select':spec.multi?'textarea':'input');
      if(!base){
        el.id='presetField_'+spec.id;
        extra.append(labelEl,el);
      }
      el.hidden=false;
      labelEl.htmlFor=el.id;labelEl.textContent=label(spec.label);
      if(spec.type==='enum'){
        for(const value of spec.options){
          const option=document.createElement('option');
          option.value=value;option.textContent=label(value);el.append(option);
        }
      }
      el.inputMode=spec.type==='integer'?'numeric':'text';
      el.placeholder=spec.type==='maproot'?label('automatic'):spec.sample||'';
      el.value=values.get(key)??spec.default;
      controls.set(spec.id,el);
      el.oninput=()=>{values.set(key,el.value);render();};
    });
    render();
  }
  function render(){
    const args=Object.fromEntries(Array.from(controls,([key,el])=>[key,el.value]));
    const result=commandPresets.generate(action.id,args,v2());
    const full=result.code?preview(result.code):'';
    last=result.code?{body:result.code,full}:null;
    const invalid=!!result.error&&result.error!=='required';
    for(const [id,el] of controls)el.setAttribute('aria-invalid',String(invalid&&result.field===id));
    output.textContent=result.code?(full||result.code):label(result.error);
    output.classList.toggle('invalid',invalid);
    output.classList.toggle('empty',!result.code);
    get('presetHeading').textContent=label('preview')+' · AHK '+(v2()?'v2':'v1')+
      (result.code&&!full?' · '+t('ui.hotkey.body'):'');
    use.disabled=!last||blocked();
    get('copyHotkeySnippet').disabled=!full||blocked();
  }
  function refresh(available){
    codeTab.setAttribute('aria-pressed',String(!active));
    presetTab.setAttribute('aria-pressed',String(active));
    codeTab.disabled=!active||blocked();
    presetTab.disabled=active||blocked()||!available;
    presetTab.title=available?'':t('ui.hotkey.full_only');
    panel.hidden=!active;use.hidden=!active;
    get('saveHotkeyEditor').hidden=active;
    get('hotkeyViews').hidden=active;
    get('addHotkeyCode').hidden=active;
    if(active){showField();}
  }
  function close(body){
    if(!active||blocked())return;
    cancelTools();active=false;last=null;
    leave(body);
  }
  function install(){
    presetTab.addEventListener('click',()=>{
      if(active||blocked()||!enter())return;
      active=true;showField();sync();
      panel.focus({preventScroll:true});
    });
    codeTab.addEventListener('click',()=>close());
    installTools();
    use.addEventListener('click',()=>{
      if(!active||blocked()||!last)return;
      if(!current().trim()||current()===last.body){close(last.body);return;}
      proposal={...last,original:current()};
      confirm.showModal();get('presetCancel').focus();
    });
    confirm.addEventListener('keydown',e=>e.stopPropagation());
    get('presetCancel').addEventListener('click',()=>confirm.close());
    accept.addEventListener('click',()=>{
      if(!confirm.open||blocked())return;
      confirm.close();
      if(proposal&&last&&proposal.body===last.body&&proposal.full===last.full&&proposal.original===current())
        close(last.body);
      proposal=null;
    });
  }
  function reset(){
    cancelTools();
    if(confirm.open)confirm.close();
    selectedGroups.clear();updateFilterButton();
    values.clear();controls.clear();extra.replaceChildren();active=false;action=last=proposal=null;
    input.value=multi.value=output.textContent='';
    refresh(false);
  }
  return {install,refresh,reset,active:()=>active,copy:()=>last?.full||''};
}
