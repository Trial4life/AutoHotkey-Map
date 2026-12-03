"""C53: display the Pause one-shot limitation in the unchanged modal.

Only affects rendered HTML, never the historical builder or source ownership.
"""
def patch_c53(html):
    old="""  setBackendMessage('virtualInputStatus',!v1Writable?t('ui.layer.c41_virtual_readonly'):
    bound?t('ui.layer.c42_bound'):'');"""
    new="""  setBackendMessage('virtualInputStatus',!v1Writable?t('ui.layer.c41_virtual_readonly'):
    bound?t('ui.layer.c42_bound'):String(item.input||'')==='Pause'?t('ui.layer.c53_pause_one_shot'):'');"""
    if html.count(old)!=1:raise RuntimeError('C53 virtual input status contract changed')
    return html.replace(old,new,1)
