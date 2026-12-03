"""C54: render Pause without an action, preserving older source-owned aliases.

No change to the historical builder or existing Keymaps runtime.  A Pause
remap already recorded in an older project is not erased automatically.
"""

def patch_c54(html: str) -> str:
    previous="if(item&&(canReassignVirtualInput(item)||virtualInputForItem(item))){"
    replacement="if(item&&String(item.input||'')!=='Pause'&&(canReassignVirtualInput(item)||virtualInputForItem(item))){"
    if html.count(previous)!=1:
        raise RuntimeError('C54 Pause button contract changed')
    html=html.replace(previous,replacement,1)
    previous="bound?t('ui.layer.c42_bound'):String(item.input||'')==='Pause'?t('ui.layer.c53_pause_one_shot'):'');"
    replacement="bound?t('ui.layer.c42_bound'):'');"
    if html.count(previous)!=1:
        raise RuntimeError('C54 Pause note contract changed')
    return html.replace(previous,replacement,1)
