"""Native tray menu and tooltip source ownership; no script execution or runtime changes."""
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
    pos = _startup_offset(body)
    # Leave the independently owned menu at the startup boundary.
    if menu_enabled(raw, family):
        menu = menu_block(family, nl)
        if not body.startswith(menu, pos):
            raise ProjectError(MENU_EDITED)
        pos += len(menu)
    return prefix+body[:pos]+new+body[pos:]


# This is source-owned, independently of the tooltip metadata. Imported and
# restored Main files are never upgraded just by opening project settings.
MENU_BEGIN = b'; AutoHotkey Map: open from tray (begin)'
MENU_END = b'; AutoHotkey Map: open from tray (end)'
MENU_CONFLICT = 'TRAY_MENU_CONFLICT'
MENU_EDITED = 'TRAY_MENU_EDITED'
_MENU_SOURCE = {
    # v1 standard items are not ordinary custom menu targets. Append without
    # rebuilding the menu or changing the native Open default.
    'v1': r'''Menu, Tray, Add, Open AutoHotkey Map, AHKMap_OpenFromTray
AHKMap_OpenFromTray(args*) {
    local mapRoot, mapPython, mapLauncher
    mapRoot := RegExReplace(A_ScriptDir, "i)\\data\\projects\\[^\\]+\\AHK$")
    mapPython := mapRoot . "\runtime\python\pythonw.exe"
    mapLauncher := mapRoot . "\app\bootstrap\launch.pyw"
    if (mapRoot = A_ScriptDir || !FileExist(mapPython) || !FileExist(mapLauncher)) {
        MsgBox, 48, AutoHotkey Map, Cannot find the portable launcher.
        return
    }
    Run, "%mapPython%" "%mapLauncher%", %mapRoot%\, Hide UseErrorLevel
    if (ErrorLevel = "ERROR")
        MsgBox, 48, AutoHotkey Map, Could not open AutoHotkey Map.
}''',
    'v2': r'''A_TrayMenu.Insert("2&", "Open AutoHotkey Map", AHKMap_OpenFromTray)
AHKMap_OpenFromTray(*) {
    local mapRoot, mapPython, mapLauncher
    mapRoot := RegExReplace(A_ScriptDir, "i)\\data\\projects\\[^\\]+\\AHK$")
    mapPython := mapRoot "\runtime\python\pythonw.exe"
    mapLauncher := mapRoot "\app\bootstrap\launch.pyw"
    if (mapRoot = A_ScriptDir || !FileExist(mapPython) || !FileExist(mapLauncher)) {
        MsgBox("Cannot find the portable launcher.", "AutoHotkey Map", 48)
        return
    }
    try Run('"' mapPython '" "' mapLauncher '"', mapRoot "\", "Hide")
    catch
        MsgBox("Could not open AutoHotkey Map.", "AutoHotkey Map", 48)
}''',
}


def menu_block(family, nl):
    code = _MENU_SOURCE[family].encode('ascii').replace(b'\n', nl)
    return nl.join((MENU_BEGIN, code, MENU_END, b'', b''))


def _menu_conflict(raw):
    for line in raw.removeprefix(BOM).splitlines():
        line = line.lstrip()
        if line.startswith(b';'):
            continue
        if re.search(rb'(?i)\b(?:AHKMap_OpenFromTray|A_TrayMenu|A_IconHidden)\b', line):
            return True
        if re.match(rb'(?i)#NoTrayIcon\b|Menu(?:\s*,\s*|\s+)Tray\s*,(?!\s*Tip\b)', line):
            return True
    return False


def check_menu_sources(stage):
    # Scan only the private, bounded AHK copy validated by the settings writer.
    for path in (stage / 'AHK').rglob('*'):
        if path.suffix.casefold() == '.ahk' and path != stage / 'AHK/Main.ahk' and path.is_file():
            if _menu_conflict(path.read_bytes()):
                raise ProjectError(MENU_CONFLICT)


def _startup_offset(body):
    pos = 0
    for line in body.splitlines(keepends=True):
        if not (line.endswith(b'\n') and re.match(
                rb'(?i)^\s*#(?:Requires|NoEnv|SingleInstance|Persistent|Warn|NoTrayIcon)\b', line)):
            break
        pos += len(line)
    return pos


def menu_enabled(raw, family):
    if MENU_BEGIN not in raw or raw.count(MENU_BEGIN) != 1 or raw.count(MENU_END) != 1:
        return False
    return any(menu_block(family, nl) in raw for nl in (b'\n', b'\r\n'))


def update_menu(raw, family, enabled):
    if type(enabled) is not bool:
        raise ProjectError('Invalid tray menu setting')
    if b'\0' in raw:
        raise ProjectError(MENU_EDITED)
    prefix = BOM if raw.startswith(BOM) else b''
    body = raw[len(prefix):]
    nl = b'\r\n' if b'\r\n' in body else b'\n'
    block = menu_block(family, nl)
    pos = _startup_offset(body)
    if MENU_BEGIN in body or MENU_END in body:
        if not menu_enabled(raw, family) or not body.startswith(block, pos):
            raise ProjectError(MENU_EDITED)
        return raw if enabled else prefix + body[:pos] + body[pos + len(block):]
    if not enabled:
        return raw
    if _menu_conflict(body):
        raise ProjectError(MENU_CONFLICT)
    return prefix + body[:pos] + block + body[pos:]


def mask_v1_startup(lines):
    """Keep the original indices in strict v1 include planners. Skip only
    the exact generated preamble, never arbitrary code between two comments.
    """
    if not any(line.rstrip('\r\n') == MENU_BEGIN.decode() for line in lines):
        return lines
    plain = [line.rstrip('\r\n') for line in lines]
    text = '\n'.join(plain) + '\n'
    raw = text.encode('utf-8')
    body = raw.removeprefix(BOM)
    pos = _startup_offset(body)
    block = menu_block('v1', b'\n')
    if not menu_enabled(raw, 'v1') or not body.startswith(block, pos):
        return lines
    start = body[:pos].count(b'\n')
    count = block.count(b'\n')
    return lines[:start] + [''] * count + lines[start + count:]
