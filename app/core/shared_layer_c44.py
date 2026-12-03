"""C44: source-derived virtual modifiers + visual label consistency.

Changes only disposable Map HTML. Historical builder/source files untouched.
"""

def _one(doc, old, new):
    count=doc.count(old)
    if count!=1:
        raise RuntimeError(f'C44 preview contract changed: {old[:90]!r} ({count})')
    return doc.replace(old,new,1)


def patch_c44(doc):
    # C35 compared physical F12 rather than the owned virtual input F19.
    doc=_one(doc,
        """  const dynamic=(DATA.keymap_editor?.custom_bindings||[]).some(x=>x.trigger===input);
  if(dynamic)return {token:input,label:input};
  return null;""",
        """  const effective=ahkInputForItem(item);
  const dynamic=/^F(?:1[3-9]|2[0-4])$/.test(effective)&&
    (DATA.keymap_editor?.custom_bindings||[]).some(x=>x.trigger===effective);
  if(dynamic)return {token:effective,label:effective};
  return null;""")
    doc=_one(doc,
        """.editorKey text.ahkmapVirtualIndicator,.key text.ahkmapVirtualIndicator{
  fill:#d8e3ee;font-family:var(--code-font),Consolas,monospace;
  font-size:10px;font-weight:600;pointer-events:none;
  paint-order:stroke;stroke:#1a2430;stroke-width:1.5px;stroke-linejoin:round;
}""",
        """.editorKey text.ahkmapVirtualIndicator,.key text.ahkmapVirtualIndicator,
.key.layerKey text.ahkmapVirtualIndicator,.key.layerKey.layerOn text.ahkmapVirtualIndicator{
  fill:var(--muted);font-family:Inter,Segoe UI,Arial,sans-serif;
  font-size:10px;font-weight:600;pointer-events:none;
}
.key.layerKey.layerOn text.ahkmapVirtualIndicator{fill:#c9c2df}""")
    if '</style>' not in doc:raise RuntimeError('C46 confirmation styles missing')
    doc=doc.replace('</style>', """/* C46: optional virtual-input restoration is a neutral user choice. */
#layoutDiscardConfirm.c46NeutralConfirm{background:#263648;border-color:#536d86;color:#e8f1fa}
</style>""",1)
    return doc
