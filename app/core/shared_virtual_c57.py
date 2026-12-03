"""C57: lock the original shared dialog until virtual-input writer ACK.

The legacy builder already guards closeVirtualInputModal with `virtualInputBusy`.
C42 maintained a second, lexical `c42VirtualPending` without synchronizing
that shared lock. Reuse the original lock; never reach into a different JS
lexical scope from the close function. No original builder modification.
"""
def _one(page: str,old: str,new: str) -> str:
    n=page.count(old)
    if n!=1:
        raise RuntimeError(f'C57 virtual modal contract changed ({n}): {old[:65]!r}')
    return page.replace(old,new,1)

def patch_c57(page: str) -> str:
    page=_one(page,"""function closeVirtualInputModal(){
  if(virtualInputBusy)return;""",
                  """function closeVirtualInputModal(){
  if(virtualInputBusy)return;""")
    page=_one(page,"""    c42VirtualPending=id;
    for(const control of ['virtualInputSave'""",
                  """    c42VirtualPending=id;
    virtualInputBusy=true; // shared lock used by modal X, backdrop, and Escape handlers
    for(const control of ['virtualInputSave'""")
    page=_one(page,"""    c42VirtualPending=null;
    setBackendMessage('virtualInputStatus',message,'error');""",
                  """    c42VirtualPending=null;
    virtualInputBusy=false;
    setBackendMessage('virtualInputStatus',message,'error');""")
    page=_one(page,"""    c42VirtualPending=null;
    if(p.ok&&/^[a-fA-F0-9]{64}$/.test(p.new_hash||'')){""",
                  """    c42VirtualPending=null;
    virtualInputBusy=false;
    if(p.ok&&/^[a-fA-F0-9]{64}$/.test(p.new_hash||'')){""")
    page=_one(page,
        "String(p.message||t('ui.layer.c42_failed')).slice(0,320),true);",
        "String(p.error_code==='unknown_outcome'?t('ui.layer.c42_timeout'):(p.message||t('ui.layer.c42_failed'))).slice(0,320),p.error_code!=='unknown_outcome');")
    # The shared close function already blocks when virtualInputBusy; add
    # Escape's capture guard for the event path that does not call close.
    hook="""  document.getElementById('virtualInputSave').addEventListener('click',ev=>c42VirtualRequest(false,ev),true);"""
    intercept="""  document.addEventListener('keydown',ev=>{
    if(virtualInputBusy&&ev.key==='Escape'&&
       document.getElementById('virtualInputModal').classList.contains('on')){
      ev.preventDefault();ev.stopImmediatePropagation();
    }
  },true);
"""
    return _one(page,hook,intercept+hook)
