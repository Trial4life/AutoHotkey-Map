"""C43: source-backed layer creation and unobtrusive virtual-input indication.

Applies ONLY to the disposable shared Map HTML. The historical builder, user
keyboard labels and private project data are never modified by this overlay.
"""

def _one(doc: str, old: str, new: str) -> str:
    count=doc.count(old)
    if count!=1:
        raise RuntimeError(f'C43 shared Map contract missing {old[:95]!r} ({count})')
    return doc.replace(old,new,1)


def patch_c43(doc: str) -> str:
    # C40 mistakenly used the original physical input even when C42 had saved
    # an owned virtual alias. The picker uses ahkInputForItem, so use exactly
    # the same source-backed identity when authorizing the scoped CREATE call.
    # The C42 patch already made the candidates alias-aware, but left the
    # final create-button validation on k.input (the original physical source).
    if "const unique=keys.filter(k=>keys.filter(o=>ahkInputForItem(o)===ahkInputForItem(k)).length===1);" not in doc:
        raise RuntimeError('C43 requires source-backed unique-key candidates')
    if ("!unique.some(k=>ahkInputForItem(k)===trigger&&k.physical_id===physical)" not in doc
            and "matches.length!==1||matches[0].physical_id!==physical" not in doc):
        raise RuntimeError('C43/C46 requires alias-aware create authorization')
    # Replace the original private-protocol guidance, which was both misleading
    # and not localised. The actual creation action uses the authenticated writer.
    doc=_one(doc, "setBackendMessage('layerManagerStatus',`Layer ${name} pronto nella riga selezionata · Salva modifiche per applicare.`);",
         "setBackendMessage('layerManagerStatus',t('ui.layer.c43_creating'));" )
    # C46 owns the picker Confirm directly. Do not reintroduce C43's
    # extra hidden second click on the now-removed "Create layer" button.
    # Derive the indicator ONLY from writer-owned KeymapsData alias metadata.
    # Do not overwrite secondary_label in saved keyboard JSON: doing so would
    # destroy a user-edited label or leave a stale name after alias removal.
    editor_before="""    if(keyboardEditorSelectedIds.size===1&&keyboardEditorSelectedIds.has(editorKeyStableId(key))&&!iso){"""
    editor_after="""    // C43: read-only virtual-input badge in the graphical configurator.
    const ownedVirtual=(DATA.keymap_editor?.virtual_inputs||[]).find(v=>
      v.physical===key.physical_id&&v.source===key.input&&/^F(?:1[3-9]|2[0-4])$/.test(v.target));
    if(ownedVirtual){
      const badge=document.createElementNS(NS,'text');
      badge.setAttribute('class','ahkmapVirtualIndicator');
      badge.setAttribute('text-anchor','end');
      badge.setAttribute('x',String(Math.max(15,visualW-5)));
      badge.setAttribute('y',String(Math.max(14,h-6)));
      badge.textContent='→ '+ownedVirtual.target;
      g.appendChild(badge);
      const tip=document.createElementNS(NS,'title');
      tip.textContent=String(ownedVirtual.source)+' → '+String(ownedVirtual.target);
      g.appendChild(tip);
    }
    if(keyboardEditorSelectedIds.size===1&&keyboardEditorSelectedIds.has(editorKeyStableId(key))&&!iso){"""
    doc=_one(doc,editor_before,editor_after)
    main_before="""    if(layerDef&&!firmwareOnly){
      g.onclick=()=>toggleModifierKey(item,input);"""
    main_after="""    // C43: the same source-backed identity on the actual Map. A subtle
    // neutral text badge coexists with output, hotkey and layer colours.
    if(softwareAlias&&softwareAlias.source===item.input&&
       /^F(?:1[3-9]|2[0-4])$/.test(softwareAlias.target)){
      const badge=document.createElementNS(NS,'text');
      badge.setAttribute('class','ahkmapVirtualIndicator');
      badge.setAttribute('text-anchor','end');
      badge.setAttribute('x',String(Math.max(15,w-5)));
      badge.setAttribute('y',String(Math.max(14,h-6)));
      badge.textContent='→ '+softwareAlias.target;
      g.appendChild(badge);
    }
    if(layerDef&&!firmwareOnly){
      g.onclick=()=>toggleModifierKey(item,input);"""
    doc=_one(doc,main_before,main_after)
    if '</style>' not in doc: raise RuntimeError('C43 style block missing')
    doc=doc.replace('</style>', """/* C43: virtual assignments have a neutral textual affordance, not a new
   functional colour or a persistent keyboard-label mutation. */
.editorKey text.ahkmapVirtualIndicator,.key text.ahkmapVirtualIndicator{
  fill:#d8e3ee;font-family:var(--code-font),Consolas,monospace;
  font-size:10px;font-weight:600;pointer-events:none;
  paint-order:stroke;stroke:#1a2430;stroke-width:1.5px;stroke-linejoin:round;
}
</style>""",1)
    return doc
