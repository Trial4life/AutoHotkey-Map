"""Preserve interpreter output for the independent restart client's dialog.

Browser summaries remain bounded and localized by the existing callers.
Only the authenticated managed-restart response carries this extra detail.
"""
from __future__ import annotations

MAX_DIAGNOSTIC = 24000


def capture(result, stage):
    streams=[]
    for name in ('stderr','stdout'):
        raw=getattr(result,name,None)
        if isinstance(raw,bytes):
            try:text=raw.decode('utf-8-sig')
            except UnicodeDecodeError:text=raw.decode('cp1252',errors='replace')
        elif isinstance(raw,str):text=raw
        else:continue
        if text.strip():streams.append(text)
    text='\n'.join(streams)
    # Retain original wording and formatting, never embed control bytes in a
    # Windows message box. The preflight maps the disposable project path to
    # the actual local project before reporting it to its requesting client.
    text=''.join(c for c in text if c in '\r\n\t' or ord(c)>=32)
    return {'exit_code':int(result.returncode),'text':text[:MAX_DIAGNOSTIC],
            'truncated':len(text)>MAX_DIAGNOSTIC,'stage':str(stage)}


def for_project(diagnostic,root):
    result=dict(diagnostic)
    stage=result.pop('stage','')
    if stage:result['text']=result['text'].replace(stage,str(root))
    return result
