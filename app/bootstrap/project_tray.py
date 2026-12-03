"""Native tray tooltip source ownership; no script execution or runtime changes."""
import re
from project_store import ProjectError

DEFAULT = {"mode": "default", "text": ""}
BEGIN = b"; AutoHotkey Map: tray tooltip (begin)"
END = b"; AutoHotkey Map: tray tooltip (end)"
BOM = b"\xef\xbb\xbf"

def settings(value=None):
    if value is None:
        return dict(DEFAULT)
    if not isinstance(value, dict) or set(value) != {"mode", "text"}:
        raise ProjectError("Invalid tray tooltip setting")
    mode, text = value["mode"], value["text"]
    if mode not in ("default", "project", "custom") or not isinstance(text, str):
        raise ProjectError("Invalid tray tooltip setting")
    if any(ord(c)<32 or 127<=ord(c)<160 or 0xD800<=ord(c)<=0xDFFF for c in text) or len(text.encode("utf-16-le"))//2>127:
        raise ProjectError("Tray tooltip must contain at most 127 characters on one line")
    if mode == "custom" and not text.strip():
        raise ProjectError("Enter a custom tray tooltip")
    return {"mode": mode, "text": text if mode == "custom" else ""}

def expression(text):
    # ASCII-only source works even for legacy v1 files without a UTF-8 BOM.
    parts=[]; literal=""
    for c in text:
        if 32 <= ord(c) <= 126 and c not in '"`%,;':
            literal += c.replace("`", "``").replace('"', '`"')
        else:
            if literal: parts.append('"'+literal+'"'); literal=""
            parts.append(f"Chr({ord(c)})")
    if literal: parts.append('"'+literal+'"')
    return " . ".join(parts) or '""'

def block(family, name, cfg, nl):
    if cfg["mode"] == "default": return b""
    text=name if cfg["mode"]=="project" else cfg["text"]
    if len(text.encode("utf-16-le"))//2>127:
        raise ProjectError("Tray tooltip must contain at most 127 characters on one line")
    expr=expression(text)
    command=('Menu, Tray, Tip, % '+expr if family=='v1' else 'A_IconTip := '+expr).encode('ascii')
    return nl.join((BEGIN, command, END, b"")) + nl

def check_other_sources(root):
    pattern=rb"(?im)^\s*(?:Menu\s*,\s*Tray\s*,\s*Tip\b|A_IconTip\s*:?=)"
    for path in (root/'AHK').rglob('*.ahk'):
        if path==root/'AHK/Main.ahk': continue
        if path.is_symlink() or getattr(path,'is_junction',lambda:False)():
            raise ProjectError('Unsafe AHK path for tray tooltip')
        if path.is_file() and path.stat().st_size<=2*1024*1024 and re.search(pattern,path.read_bytes().removeprefix(BOM)):
            raise ProjectError('Another AHK source defines a tray tooltip; edit it manually first')

def update(raw, family, old_name, old_cfg, new_name, new_cfg):
    old_cfg=settings(old_cfg); new_cfg=settings(new_cfg)
    if old_cfg==new_cfg and (old_cfg['mode']!='project' or old_name==new_name): return raw
    if b"\x00" in raw: raise ProjectError("Unsupported Main encoding for tray tooltip")
    prefix=BOM if raw.startswith(BOM) else b""
    body=raw[len(prefix):]; nl=b"\r\n" if b"\r\n" in body else b"\n"
    old=block(family,old_name,old_cfg,nl); new=block(family,new_name,new_cfg,nl)
    if old:
        if body.count(old)!=1 or body.count(BEGIN)!=1 or body.count(END)!=1:
            raise ProjectError("Managed tray tooltip was edited manually; review Main.ahk")
        return prefix+body.replace(old,new,1)
    if BEGIN in body or END in body:
        raise ProjectError("Managed tray tooltip was edited manually; review Main.ahk")
    if not new: return raw
    if re.search(rb"(?im)^\s*(?:Menu\s*,\s*Tray\s*,\s*Tip\b|A_IconTip\s*:?=)",body):
        raise ProjectError("Main already defines a tray tooltip; edit it manually first")
    # Only skip initial simple directives; insert before auto-execute, never after a hotkey/include.
    pos=0
    for line in body.splitlines(keepends=True):
        if re.match(rb"(?i)^\s*#(?:Requires|NoEnv|SingleInstance|Persistent|Warn|NoTrayIcon)\b",line) and line.endswith(b"\n"):
            pos+=len(line)
        else: break
    return prefix+body[:pos]+new+body[pos:]
