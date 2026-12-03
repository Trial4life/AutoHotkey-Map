"""Step 05.C41: safe generated-HTML adjustments, never modify legacy builder."""

def _only(html, old, new):
    n=html.count(old)
    if n!=1:
        raise RuntimeError(f'C41 shared preview signature changed: {old[:60]!r} ({n})')
    return html.replace(old,new,1)


def patch_c41_shared_preview(html: str) -> str:
    # All old virtual-input mutators use an unsupported private protocol in
    # the multiproject app. Expose the HISTORICAL modal as a read-only preview
    # for three additional keys, without claiming a writer/Save exists.
    html=_only(html, """  return Boolean(item&&item.configurable!==false &&
    (DATA.keymap_editor?.virtual_input_sources||[]).includes(String(item.input||'')));""",
    """  return Boolean(item&&item.configurable!==false &&
    ((DATA.keymap_editor?.virtual_input_sources||[]).includes(String(item.input||'')) ||
     ['PrintScreen','ScrollLock','Pause'].includes(String(item.input||''))));""")
    html=_only(html,
        """  const modal=document.getElementById('virtualInputModal');modal.classList.add('on');modal.setAttribute('aria-hidden','false');
}
function closeVirtualInputModal(){""",
        """  const modal=document.getElementById('virtualInputModal');modal.classList.add('on');modal.setAttribute('aria-hidden','false');
  // C41: no project-scoped virtual-input writer exists for either family.
  // Never let the original private action protocol navigate/modify sources.
  document.getElementById('virtualInputSave').disabled=true;
  document.getElementById('virtualInputRemove').hidden=true;
  document.getElementById('virtualInputTarget').disabled=true;
  document.getElementById('virtualInputAcknowledged').disabled=true;
  setBackendMessage('virtualInputStatus',t('ui.layer.c41_virtual_readonly'));
}
function closeVirtualInputModal(){""")
    # Make state explicit in keyboard picker without falsely marking Ctrl/Win
    # as supported custom triggers. The four standard levels are not writable
    # via the F13..F24 named-layer backend.
    html=_only(html,"""    const input=candidates.get(pid)||'';
    const inUse=Boolean(input&&busy.has(input)&&input!==current);""",
    """    const input=candidates.get(pid)||'';
    const roleInput=String(item.input||'');
    const isAltGr=roleInput==='RAlt'&&item.alt_gr===true;
    const standardUsed=['LShift','RShift','Shift'].includes(roleInput)||isAltGr;
    const standardModifier=['LCtrl','RCtrl','Control','Ctrl','LWin','RWin','LAlt','RAlt','Alt'].includes(roleInput)&&!isAltGr;
    const inUse=Boolean(input&&busy.has(input)&&input!==current);""")
    html=_only(html,
        """    g.setAttribute('class','newLayerKey '+(input?'selectable':'blocked')+(inUse?' inuse':'')+(input&&current===input&&currentPid===pid?' selected':''));""",
        """    g.setAttribute('class','newLayerKey '+(input?'selectable':standardUsed?'blocked standard-used':standardModifier?'blocked standard-modifier':'blocked')+(inUse?' inuse':'')+(input&&current===input&&currentPid===pid?' selected':''));""")
    html=_only(html,
        """const title=document.createElementNS(NS,'title');title.textContent=input?t('ui.layer.key_available',{label,input,note:inUse?t('ui.layer.in_use_suffix'):''}):t('ui.layer.key_unavailable',{label});g.appendChild(title);""",
        """const title=document.createElementNS(NS,'title');title.textContent=input?t('ui.layer.key_available',{label,input,note:inUse?t('ui.layer.in_use_suffix'):''}):standardUsed?t('ui.layer.c41_standard_used'):standardModifier?t('ui.layer.c41_standard_modifier'):t('ui.layer.key_unavailable',{label});g.appendChild(title);""")
    # C69: occupied F triggers remain yellow (original inuse legend), but
    # are still not clickable. Never recolour ordinary physical modifiers.
    html=_only(html, """    if(input){
      g.setAttribute('tabindex','0');g.setAttribute('role','button');g.setAttribute('aria-label',title.textContent);""",
              """    if(input&&!inUse){
      g.setAttribute('tabindex','0');g.setAttribute('role','button');g.setAttribute('aria-label',title.textContent);""")
    if '</style>' not in html: raise RuntimeError('C41 preview CSS closing tag missing')
    html=html.replace('</style>', """/* C69: only non-interactive physical Shift/Ctrl/Win/Alt are neutral.
   F13-F24 keep the canonical free/occupied/selected legend colours. */
#newLayerKeyboard .newLayerKey.standard-used .shape,
#newLayerKeyboard .newLayerKey.standard-modifier .shape{
  fill:#18232e;stroke:#76889a;stroke-width:1.1;stroke-dasharray:5 4
}
/* Occupied F still displays its original amber legend, but no pointer affordance. */
#newLayerKeyboard .newLayerKey.selectable.inuse{cursor:not-allowed}
#newLayerKeyboard .newLayerKey.selectable.inuse:hover .shape{filter:none}
</style>""",1)
    return html
