"""C56 conservative generated-HTML overlay: v2 virtual writer + locale parity.

Never edit the historical builder itself; every replacement checks source count.
"""
def one(page: str, old: str, new: str) -> str:
    count=page.count(old)
    if count!=1:
        raise RuntimeError(f'C56 shared virtual preview changed ({count}): {old[:95]!r}')
    return page.replace(old,new,1)

def patch_c56(page: str) -> str:
    page=one(page,"'Modifica riassegnazione…':'Riassegna tasto…'",
                   "t('ui.virtual_input.edit_reassignment'):t('ui.virtual_input.reassign')")
    page=one(page,'<span class="chip">Input virtuale AHK</span>',
                  '<span class="chip">${t(\'ui.virtual_input.chip\')}</span>')
    page=one(page,"'Non attivo · input '+String(item.input||'')",
                  "t('ui.virtual_input.inactive')+' · '+String(item.input||'')")
    page=one(page,'<div class="outputEditorHint">Riassegnazione software AHK, indipendente dal layout hardware.</div>',
                  '<div class="outputEditorHint">${t(\'ui.virtual_input.hint\')}</div>')
    # Original modal (v1/v2): its text is built from the same function as before.
    page=one(page,"none.textContent='— Seleziona input F —'",
                  "none.textContent=t('ui.virtual_input.select_target')")
    page=one(page,"""  const v1Writable=!DATA.v2_index &&
    (DATA.keymap_editor?.virtual_input_sources||[]).includes(String(item.input||''));""",
                  """  const v1Writable=(!DATA.v2_index||DATA.v2_managed_virtual_inputs?.writable===true) &&
    (DATA.keymap_editor?.virtual_input_sources||[]).includes(String(item.input||''));""")
    page=one(page,"if(c42VirtualPending||DATA.v2_index||!virtualInputItem)return;",
                  "if(c42VirtualPending||(DATA.v2_index&&!DATA.v2_managed_virtual_inputs?.writable)||!virtualInputItem)return;")
    page=one(page,"if(c42VirtualPending||DATA.v2_index||virtualInputItem!==item)return;",
                  "if(c42VirtualPending||(DATA.v2_index&&!DATA.v2_managed_virtual_inputs?.writable)||virtualInputItem!==item)return;")
    start=page.index('  function c42VirtualRequest(remove,event){')
    end=page.index('  function c42VirtualCommit(',start)
    chunk=page[start:end]
    chunk=one(chunk,"""    const keyboard_layout_hash=DATA.keymap_editor?.keyboard_layout_hash||'';
    const source_sha256=DATA.keymap_editor?.file_hash||'';""",
                  """    const keyboard_layout_hash=DATA.keymap_editor?.keyboard_layout_hash||'';
    const source_sha256=DATA.v2_index?(DATA.v2_managed_virtual_inputs?.source_sha256??null):(DATA.keymap_editor?.file_hash||'');""")
    chunk=one(chunk,"""       !/^[a-f0-9]{64}$/i.test(source_sha256)){""",
                  """       !(DATA.v2_index?(source_sha256===null||/^[a-f0-9]{64}$/i.test(source_sha256)):
         /^[a-f0-9]{64}$/i.test(source_sha256))||
       (DATA.v2_index&&!/^[a-f0-9]{64}$/i.test(DATA.v2_managed_virtual_inputs?.main_sha256||''))){""")
    page=page[:start]+chunk+page[end:]
    start=page.index('  function c42VirtualCommit(')
    end=page.index("  window.addEventListener('message',event=>{",start)
    chunk=page[start:end]
    chunk=one(chunk,"action:'v1-virtual-input-write',params:{",
                  "action:DATA.v2_index?'v2-virtual-input-write':'v1-virtual-input-write',params:{")
    chunk=one(chunk,"keyboard_id,keyboard_layout_hash,source_sha256,acknowledged:true}},'*');",
                  "keyboard_id,keyboard_layout_hash,source_sha256,...(DATA.v2_index?{main_sha256:DATA.v2_managed_virtual_inputs.main_sha256}:{}),acknowledged:true}},'*');")
    page=page[:start]+chunk+page[end:]
    start=page.index("  window.addEventListener('message',event=>{",start)
    end=page.index("  document.getElementById('virtualInputSave').addEventListener",start) if "  document.getElementById('virtualInputSave').addEventListener" in page[start:] else len(page)
    chunk=page[start:end]
    chunk=one(chunk,"p.action!=='v1-virtual-input-result'||",
                  "p.action!==(DATA.v2_index?'v2-virtual-input-result':'v1-virtual-input-result')||")
    page=page[:start]+chunk+page[end:]
    return page
