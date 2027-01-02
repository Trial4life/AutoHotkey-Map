"""Native Windows shortcut reference. No server, hooks or global key bindings."""
import ctypes as c
from ctypes import wintypes as w
from collections import Counter
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import time

from core.helper_model import groups, initial_tab
from core.project_analysis import helper_hotkeys
from app_preferences import read_preferences

user, kernel, gdi = [c.WinDLL(name, use_last_error=True) for name in ('user32', 'kernel32', 'gdi32')]
H, D, I, S, P = c.c_void_p, w.DWORD, c.c_int, w.LPCWSTR, c.c_ssize_t
proc_type = c.WINFUNCTYPE(P, H, w.UINT, w.WPARAM, w.LPARAM)


def api(dll, name, result, *args):
    fn = getattr(dll, name) if isinstance(name, str) else dll[name]
    fn.restype = result
    fn.argtypes = args
    return fn


def ui(name, result, *args):
    return api(user, name, result, *args)


class WindowClass(c.Structure):
    _fields_ = [('style', w.UINT), ('callback', proc_type), ('extra', I), ('window', I),
                ('instance', H), ('icon', H), ('cursor', H), ('brush', H), ('menu', S), ('name', S)]


class Monitor(c.Structure):
    _fields_ = [('size', D), ('screen', w.RECT), ('work', w.RECT), ('flags', D)]


create = ui('CreateWindowExW', H, D, S, S, D, I, I, I, I, H, H, H, H)
send = ui('SendMessageW', P, H, w.UINT, w.WPARAM, w.LPARAM)
foreground = ui('GetForegroundWindow', H)
get_pid = ui('GetWindowThreadProcessId', D, H, c.POINTER(D))
default = ui('DefWindowProcW', P, H, w.UINT, w.WPARAM, w.LPARAM)
set_text = ui('SetWindowTextW', I, H, S)
instance = api(kernel, 'GetModuleHandleW', H, S)(None)
close = api(kernel, 'CloseHandle', I, H)
destroy = ui('DestroyWindow', I, H)
move = ui('SetWindowPos', I, H, H, I, I, I, I, w.UINT)
root = Path(__file__).resolve().parents[2]


visible = ui('IsWindowVisible', I, H)
iconic = ui('IsIconic', I, H)
show_window = ui('ShowWindow', I, H, I)


def reveal(hwnd):
    # STARTF_USESHOWWINDOW can override our first ShowWindow with SW_HIDE.
    # R1 hotkeys already saved in user projects launch exactly that way.
    # ShowWindow returns the *previous* visibility. Check the actual state.
    show_window(hwnd, 5)  # SW_SHOW
    if not visible(hwnd) or iconic(hwnd):
        show_window(hwnd, 9)  # SW_RESTORE
    if not visible(hwnd) or iconic(hwnd):
        raise RuntimeError('Helper window did not become visible')


def process(hwnd, expected=None):
    pid = D()
    if not hwnd or not get_pid(hwnd, c.byref(pid)) or pid.value == os.getpid():
        return ''
    if expected is not None and pid.value != expected:
        return ''
    handle = api(kernel, 'OpenProcess', H, D, I, D)(0x1000, False, pid.value)
    if not handle:
        return ''
    try:
        buf, size = c.create_unicode_buffer(32768), D(32768)
        query = api(kernel, 'QueryFullProcessImageNameW', I, H, D, S, c.POINTER(D))
        return buf.value if query(handle, 0, buf, c.byref(size)) else ''
    finally:
        close(handle)


def application_name(path):
    """Prefer the local executable's description without starting the app."""
    file = Path(path)
    stem = file.stem or '—'
    fallback = stem if stem != stem.lower() else stem[:1].upper()+stem[1:]
    if not file.is_absolute() or file.drive.startswith('\\\\'):
        return fallback
    if api(kernel, 'GetDriveTypeW', w.UINT, S)(file.anchor) != 3:
        return fallback
    try:
        version = c.WinDLL('version')
        size = api(version, 'GetFileVersionInfoSizeW', D, S, H)(path, None)
        if not 0 < size <= 1024*1024:
            return fallback
        data = c.create_string_buffer(size)
        read = api(version, 'GetFileVersionInfoW', I, S, D, D, H)
        query = api(version, 'VerQueryValueW', I, H, S, H, H)
        ptr, count = H(), w.UINT()
        if read(path, 0, size, data) and query(data, r'\VarFileInfo\Translation',
                                              c.byref(ptr), c.byref(count)) and count.value>=4:
            pair = c.cast(ptr, c.POINTER(w.WORD))
            key = fr'\StringFileInfo\{pair[0]:04x}{pair[1]:04x}\FileDescription'
            if query(data, key, c.byref(ptr), c.byref(count)) and 1<count.value<=256:
                return ' '.join(c.wstring_at(ptr, count.value-1).split()) or fallback
    except (OSError, ValueError):
        pass
    return fallback


def window_class(hwnd):
    buf = c.create_unicode_buffer(256)
    if hwnd and ui('GetClassNameW', I, H, S, I)(hwnd, buf, len(buf)):
        return buf.value
    return ''


destroy_icon = ui('DestroyIcon', I, H)


def application_icon(hwnd, path):
    """Own copies only. Never destroy an icon supplied by another window."""
    copy = ui('CopyIcon', H, H)
    if hwnd:
        ask = ui('SendMessageTimeoutW', P, H, w.UINT, w.WPARAM, w.LPARAM, w.UINT, w.UINT, H)
        for size in (1, 2, 0):  # WM_GETICON, prefer the larger image
            icon = H()
            if ask(hwnd, 0x7f, size, 0, 0x22, 45, c.byref(icon)) and icon.value:
                owned = copy(icon)
                if owned:
                    return owned
        get = ui('GetClassLongPtrW' if c.sizeof(H)==8 else 'GetClassLongW', H, H, I)
        for slot in (-14, -34):
            raw = get(hwnd, slot)
            owned = copy(raw) if raw else None
            if owned:
                return owned
    file = Path(path)
    if file.is_absolute() and not file.drive.startswith('\\\\') and api(kernel, 'GetDriveTypeW', w.UINT, S)(file.anchor)==3:
        extract = api(c.WinDLL('shell32'), 'ExtractIconExW', w.UINT, S, I, H, H, w.UINT)
        icon = H()
        if extract(path, 0, c.byref(icon), None, 1)==1 and icon.value:
            return icon.value
    return copy(ui('LoadIconW', H, H, H)(None, 32512))


# Small antialiased vector strokes. Cache coverage independently of hover
# and pin color so repeated paints only blend the edge pixels.
@lru_cache(maxsize=24)
def strokes(pin, size):
    paths = ([(1,15),(5.5,10.5)],
             [(1.5,6.5),(2.6,5.5),(5.3,5.4),(9.3,2.7),(8.6,2),
              (8.6,1.3),(9.6,.6),(10.3,.7),(15.3,5.7),(15.4,6.4),
              (14.7,7.4),(14,7.4),(13.3,6.7),(10.6,10.7),(10.5,13.4),
              (9.5,14.5),(1.5,6.5)]) if pin else ([(3,3),(13,13)],[(13,3),(3,13)])
    dots = set()
    scale = size*4/16
    radius = (.68 if pin else .74)*scale
    for path in paths:
        for (x,y),(u,v) in zip(path,path[1:]):
            x,y,u,v = x*scale,y*scale,u*scale,v*scale
            dx,dy = u-x,v-y
            for i in range(max(0,int(min(x,u)-radius)),min(size*4,int(max(x,u)+radius)+1)):
                for j in range(max(0,int(min(y,v)-radius)),min(size*4,int(max(y,v)+radius)+1)):
                    a,b = i+.5-x,j+.5-y
                    t = min(1,max(0,(a*dx+b*dy)/(dx*dx+dy*dy)))
                    if (a-t*dx)**2+(b-t*dy)**2 <= radius**2:
                        dots.add((i,j))
    return Counter((i//4,j//4) for i,j in dots).items()


pixel = api(gdi,'SetPixelV',I,H,I,I,D)


def glyph(dc, pin, width, height, fg, bg):
    size = dc.px(15)
    x,y = dc.px(width/2)-size//2, dc.px(height/2)-size//2
    for (i,j), amount in strokes(pin,size):
        color = sum(((((fg>>k)&255)*amount+((bg>>k)&255)*(16-amount)+8)//16)<<k
                    for k in (0,8,16))
        pixel(dc.dc, x+i, y+j, color)


# Fingerprints of the RT_ICON frames in Keyboard.ico. Resource ordinals vary
# by Windows release. Only load matching images, and never run DLL code.
KEYBOARD_FRAMES = {
    22624: (256, 'ab35c34e2be95e1d6abeab47b73edfa2239a994be12f9161dad8bf28f66d111e'),
    16936: (64, 'f5b50b405e930b87918aec5da28aa48436755e0ca84bc016155ddce59373826e'),
    9640: (48, '41d9adabcfd7d2cfeafec68ceab8aa5c18c64a178e329faf2eb0a5601a5edde5'),
    6760: (40, 'acde90be04a64f4aba9ba13588c98ac92f7856191a670dd615c27c79e2256478'),
    4264: (32, '29f54c87aa812aeb7615d1f26e510a5c8d4fa0c179beb20d2ff66ef0cb59b08f'),
    2440: (24, '13efcd22bbd300e63cce1d8e38ea66ffba066f646f208a81f9bb2f7fc84f94ca'),
    1720: (20, '64938e3a366967a7b8b6846655ae2a3630cf2e944dea7540a12411399c5ffe4e'),
    1128: (16, '8aae2b59c05b7db6dabf6175897514e7e90b84453bcb930d733f0881a4ea4543'),
}


def keyboard_frames():
    directory = c.create_unicode_buffer(32768)
    length = api(kernel,'GetSystemDirectoryW',w.UINT,S,w.UINT)(directory,len(directory))
    if not 0 < length < len(directory):
        return {}
    path = str(Path(directory.value)/'DDORes.dll')
    lib = api(kernel,'LoadLibraryExW',H,S,H,D)(path,None,0x22)
    if not lib:
        return {}
    result = {}
    try:
        find = api(kernel,'FindResourceW',H,H,H,H)
        size = api(kernel,'SizeofResource',D,H,H)
        load = api(kernel,'LoadResource',H,H,H)
        lock = api(kernel,'LockResource',H,H)
        callback_type = c.WINFUNCTYPE(I,H,H,H,P)

        @callback_type
        def visit(module, kind, name, unused):
            resource = find(lib,name,3)
            count = size(lib,resource) if resource else 0
            if count in KEYBOARD_FRAMES:
                side,digest = KEYBOARD_FRAMES[count]
                ptr = lock(load(lib,resource))
                if ptr and side not in result:
                    raw = c.string_at(ptr,count)
                    if hashlib.sha256(raw).hexdigest()==digest:
                        result[side] = raw
            return int(len(result)<len(KEYBOARD_FRAMES))

        api(kernel,'EnumResourceNamesW',I,H,H,callback_type,P)(lib,3,visit,0)
    finally:
        api(kernel,'FreeLibrary',I,H)(lib)
    return result


def fallback_keyboard(side):
    # A two-tone keyboard if a Windows build supplies different artwork.
    stride = ((side+15)//16)*2
    mask, light = bytearray([255])*(stride*side), bytearray(stride*side)
    for y in range(side):
        for x in range(side):
            u,v = (x+.5)*32/side,(y+.5)*32/side
            if 1<=u<31 and 9<=v<23:
                i = y*stride+x//8
                bit = 128>>(x%8)
                mask[i] &= ~bit
                if (u<2 or u>=30 or v<10 or v>=22 or
                        (3<=u<29 and 11<=v<21 and (v-11)%4<2.5
                         and ((u-3)%4<2.5 or (v>=19 and 7<=u<25)))):
                    light[i] |= bit
    return ui('CreateIcon',H,H,I,I,w.BYTE,w.BYTE,H,H)(
        instance,side,side,1,1,bytes(mask),bytes(light))


@lru_cache(maxsize=1)
def taskbar_art():
    try:
        frames = keyboard_frames()
    except (OSError,AttributeError):
        frames = {}
    try:
        api(c.WinDLL('shell32'),'SetCurrentProcessExplicitAppUserModelID',c.c_long,S)(
            'AutoHotkeyMap.HotkeyList')
    except (OSError,AttributeError):
        pass
    return frames


@lru_cache(maxsize=32)
def taskbar_icon(side):
    frames = taskbar_art()
    if frames:
        best = next((n for n in sorted(frames) if n>=side),max(frames))
        raw = frames[best]
        icon = ui('CreateIconFromResourceEx',H,H,D,I,D,I,I,w.UINT)(
            raw,len(raw),1,0x30000,side,side,0)
        if icon:
            return icon
    return fallback_keyboard(side)


MIN_WIDTH = 410
ROW_HEIGHT = 40
CHROME = 224


def placement(work, point, position, scale, height):
    width = min(round(MIN_WIDTH*scale),work.right-work.left)
    height = min(height,work.bottom-work.top)
    x,y = (work.left+work.right-width)//2,(work.top+work.bottom-height)//2
    if position=='cursor':
        x,y = point.x+12,point.y+12
    else:
        if position.endswith('left'):
            x = work.left+16
        elif position.endswith('right'):
            x = work.right-width-16
        if position.startswith('top'):
            y = work.top+16
        elif position.startswith('bottom'):
            y = work.bottom-height-16
    return (max(work.left,min(x,work.right-width)),max(work.top,min(y,work.bottom-height)),
            width,height)


def monitor_area(hwnd, position):
    point = w.POINT()
    user.GetCursorPos(c.byref(point))
    if position == 'cursor':
        monitor = ui('MonitorFromPoint', H, w.POINT, D)(point, 2)
    else:
        monitor = ui('MonitorFromWindow', H, H, D)(hwnd, 2)
    info = Monitor(c.sizeof(Monitor))
    if not ui('GetMonitorInfoW', I, H, H)(monitor, c.byref(info)):
        raise c.WinError(c.get_last_error())
    rect = info.work
    dpi, other = w.UINT(96), w.UINT(96)
    api(c.WinDLL('shcore'), 'GetDpiForMonitor', I, H, I, H, H)(monitor, 0, c.byref(dpi), c.byref(other))
    scale = dpi.value / 96
    return rect,point,scale


# Native EDIT and LISTBOX keep text input, scroll and keyboard navigation.
# Paint the chrome and owner-drawn controls in the Map palette.
class Paint(c.Structure):
    _fields_ = [('dc', H), ('erase', I), ('rect', w.RECT), ('restore', I),
                ('update', I), ('reserved', c.c_byte*32)]


class Draw(c.Structure):
    _fields_ = [('kind', w.UINT), ('id', w.UINT), ('index', w.UINT), ('action', w.UINT),
                ('state', w.UINT), ('hwnd', H), ('dc', H), ('rect', w.RECT), ('data', H)]


class Track(c.Structure):
    _fields_ = [('size', D), ('flags', D), ('window', H), ('delay', D)]


subtype = c.WINFUNCTYPE(P, H, w.UINT, w.WPARAM, w.LPARAM, w.WPARAM, w.WPARAM)
common = c.WinDLL('comctl32')
subclass = api(common, 'SetWindowSubclass' if hasattr(common,'SetWindowSubclass') else 410, I, H, subtype, w.WPARAM, w.WPARAM)
forward = api(common, 'DefSubclassProc' if hasattr(common,'DefSubclassProc') else 413, P, H, w.UINT, w.WPARAM, w.LPARAM)
invalidate = ui('InvalidateRect', I, H, H, I)
client = ui('GetClientRect', I, H, H)
focus = ui('GetFocus', H)
get_dc = ui('GetDC', H, H)
release_dc = ui('ReleaseDC', I, H, H)
paint_text = ui('DrawTextW', I, H, S, I, H, w.UINT)
stock = api(gdi, 'GetStockObject', H, I)
select = api(gdi, 'SelectObject', H, H, H)
delete = api(gdi, 'DeleteObject', I, H)
new_brush = api(gdi, 'CreateSolidBrush', H, D)
ink = api(gdi, 'SetTextColor', D, H, D)
background = api(gdi, 'SetBkColor', D, H, D)
transparent = api(gdi, 'SetBkMode', I, H, I)
brush = api(gdi, 'SetDCBrushColor', D, H, D)
pen = api(gdi, 'SetDCPenColor', D, H, D)
rectangle = api(gdi, 'Rectangle', I, H, I, I, I, I)
round_rect = api(gdi, 'RoundRect', I, H, I, I, I, I, I, I)
save = api(gdi, 'SaveDC', I, H)
restore = api(gdi, 'RestoreDC', I, H, I)


def rgb(code):
    return int.from_bytes(bytes.fromhex(code), 'little')


PANEL, FIELD, TRACK, LINE = map(rgb, ('17222d', '111b24', '0e1821', '364858'))
TEXT, MUTED, BLUE, DIVIDER = map(rgb, ('e2ebf4', '9dafc0', '8ebce4', '293948'))
ACTIVE, OUTLINE, HOVER, DOWN = map(rgb, ('294b68', '416383', '243748', '304d66'))
ROW_HOVER, CAP, RIM = map(rgb, ('1d2c3a', '253643', '486174'))

TITLES = {'it-IT': 'Elenco hotkey', 'en-US': 'Hotkeys list', 'de-DE': 'Hotkey-Liste',
          'es-ES': 'Lista de atajos', 'fr-FR': 'Liste des raccourcis', 'pt-BR': 'Lista de atalhos',
          'pl-PL': 'Lista skrótów', 'ru-RU': 'Список сочетаний', 'ja-JP': 'ホットキー一覧',
          'ko-KR': '단축키 목록', 'zh-CN': '快捷键列表'}


def keycaps(combo):
    # A literal plus is a key too. Preserve uncommon AHK expressions verbatim.
    if combo == '+':
        return ['+']
    seq = combo.replace(' & ', '+')
    if len(seq)>2 and seq.endswith('++') and '' not in seq[:-2].split('+'):
        return seq[:-2].split('+') + ['+']
    parts = seq.split('+')
    return parts if all(parts) else [combo]


class Canvas:
    """One paint pass with coordinates in device-independent pixels."""
    def __init__(self, view, dc, left=0, top=0):
        self.dc, self.view = dc, view
        self.x, self.y = left, top
        self.px = view.px

    def __enter__(self):
        self.saved = save(self.dc)
        transparent(self.dc, 1)
        select(self.dc, stock(18))  # DC_BRUSH
        select(self.dc, stock(19))  # DC_PEN
        return self

    def __exit__(self, *exc):
        restore(self.dc, self.saved)

    def box(self, x, y, width, height, fill, border=None, radius=0):
        brush(self.dc, fill)
        pen(self.dc, border if border is not None else fill)
        r = self.px(2*radius)
        bounds = self.x+self.px(x), self.y+self.px(y), self.x+self.px(x+width), self.y+self.px(y+height)
        if r:
            round_rect(self.dc, *bounds, r, r)
        else:
            rectangle(self.dc, *bounds)

    def text(self, value, x, y, width, height, color=TEXT, font='body', align=0):
        if width <= 0:
            return
        select(self.dc, self.view.fonts[font])
        ink(self.dc, color)
        rect = w.RECT(self.x+self.px(x), self.y+self.px(y),
                      self.x+self.px(x+width), self.y+self.px(y+height))
        paint_text(self.dc, value, -1, c.byref(rect), 0x8824 | align)

    def measure(self, value, font='small'):
        select(self.dc, self.view.fonts[font])
        rect = w.RECT()
        paint_text(self.dc, value, -1, c.byref(rect), 0xc20)
        return rect.right/self.view.scale


FRAME = rgb('526579')


def native_frame(hwnd):
    """Ask the Windows 11 compositor to own the exterior and its border."""
    try:
        set_attr = api(c.WinDLL('dwmapi'), 'DwmSetWindowAttribute', c.c_long, H, D, H, D)
        for attribute, value in ((33, 2), (34, FRAME)):  # DWMWCP_ROUND, border color
            data = D(value)
            if set_attr(hwnd,attribute,c.byref(data),c.sizeof(data)) != 0:
                return False
    except (AttributeError, OSError):
        return False
    return True


begin_layout = ui('BeginDeferWindowPos',H,I)
defer_layout = ui('DeferWindowPos',H,H,H,H,I,I,I,I,w.UINT)
end_layout = ui('EndDeferWindowPos',I,H)
redraw = ui('RedrawWindow',I,H,H,H,w.UINT)
window_rect = ui('GetWindowRect',I,H,H)


def place_controls(positions):
    # No z-order change, no activation, no intermediate redraw, no copying
    # old pixels. Repaint the complete parent and children after the batch.
    flags = 0x4 | 0x10 | 0x8 | 0x100
    batch = begin_layout(len(positions))
    for control, box in positions:
        if not batch:
            break
        batch = defer_layout(batch,control,None,*box,flags)
    if not batch or not end_layout(batch):
        for control, box in positions:
            move(control,None,*box,flags)


def control_color(is_pin, active, hover, pressed, keyboard):
    if is_pin:
        if pressed:
            return rgb('429ddf')
        if active:
            return rgb('a3dfff') if hover or keyboard else rgb('63bdff')
        return TEXT if hover or keyboard else MUTED
    if pressed:
        return rgb('ff8888')
    return rgb('ffffff') if hover or keyboard else MUTED


@lru_cache(maxsize=12)
def corner_shading(radius):
    # The window region clips the exterior. Smooth the inner border against
    # the opaque panel without requiring a layered window or bitmap controls.
    edges = []
    for x in range(radius):
        for y in range(radius):
            distance = ((radius-x-.5)**2+(radius-y-.5)**2)**.5
            opacity = min(1,max(0,distance-radius+1.5))
            if opacity:
                color = sum(round(((FRAME>>k)&255)*opacity + ((PANEL>>k)&255)*(1-opacity))<<k
                            for k in (0,8,16))
                edges.append((x,y,color))
    return edges


def header(view, dc, width, height):
    if view.composed:
        dc.box(0, 0, width, height, PANEL)
    elif view.resizing:
        dc.box(0, 0, width, height, PANEL, FRAME)
    else:
        dc.box(0, 0, width, height, PANEL, FRAME)
        right,bottom = dc.px(width)-1,dc.px(height)-1
        for x,y,color in corner_shading(dc.px(14)):
            for i,j in ((x,y),(right-x,y),(x,bottom-y),(right-x,bottom-y)):
                pixel(dc.dc,i,j,color)
    dc.text(view.title, 16, 10, width-104, 34, TEXT, 'title')
    if view.icon:
        ui('DrawIconEx',I,H,I,I,H,I,I,w.UINT,H,w.UINT)(
            dc.dc, dc.px(20), dc.px(61), view.icon, dc.px(32), dc.px(32), 0, None, 3)
    dc.text(view.app_name, 66, 55, width-82, 21, TEXT, 'bold')
    dc.text(view.exe or '—', 66, 76, width-82, 21, MUTED)
    dc.box(16, 111, width-32, 44, TRACK, LINE, 7)
    dc.box(16, 167, width-32, 38, FIELD, BLUE if focus()==view.search else LINE, 6)


def button(view, dc, control, width, height, state):
    pressed = state & 1
    hover = control == view.hover
    keyboard = state & 16 and not state & 0x200 and view.keyboard
    if control in (view.pin, view.cross):
        active = control == view.pin and view.pinned
        dc.box(0, 0, width, height, PANEL)
        fg = control_color(control==view.pin, active, hover, pressed, keyboard)
        glyph(dc, control==view.pin, width, height, fg, PANEL)
    else:
        tab = 'application' if control == view.app else 'global'
        active = view.tab == tab
        color = ACTIVE if active else HOVER if hover else TRACK
        dc.box(0, 0, width, height, TRACK)
        dc.box(0, 0, width, height, DOWN if pressed else color,
               BLUE if keyboard else OUTLINE if active else None, 5)
        dc.text(view.captions[tab], 5, 0, width-10, height, TEXT, 'body', 1)


def cap_layout(combo, measure):
    """Wrap keycaps as units. Split only a single unusually long token."""
    limit = 164
    lines = [[]]
    used = 0
    for part in keycaps(combo):
        if len(part)==1 and part.isalpha():
            part = part.upper()
        while part:
            n = len(part)
            if measure(part)+14 > limit:
                n = 1
                while n < len(part) and measure(part[:n+1])+14 <= limit:
                    n += 1
            key, part = part[:n], part[n:]
            size = max(25, round(measure(key))+14)
            if used and used+size > limit:
                lines.append([])
                used = 0
            lines[-1].append((key,size))
            used += size+4
    return lines


def list_row(view, dc, row, width, height, selected, last, hovered, lines):
    _, name, shadow, _, _ = row
    dc.box(0, 0, width, height, HOVER if selected else ROW_HOVER if hovered else PANEL)
    if not last:
        dc.box(0, height-1, width, 1, DIVIDER)
    y = (height-26-30*(len(lines)-1))/2
    for line in lines:
        x = 8
        for key, size in line:
            dc.box(x, y, size, 26, CAP, RIM, 4)
            dc.text(key, x+3, y, size-6, 26, TEXT, 'small', 1)
            x += size+4
        y += 30
    start = view.description_x
    label = name + ('  ·  '+view.t('overlap') if shadow else '')
    dc.text(label, start, 0, width-start-8, height)


class Guide:
    def __init__(self, args, project, exe):
        self.args, self.project = args, project
        self.icon = None
        self.set_app(exe, args.hwnd if exe else 0)
        self.pinned = args.pin == 'on'
        self.rows = helper_hotkeys(project['id'],with_sources=True)
        self.tab = initial_tab(args.tab, groups(self.rows, self.exe, window_class=self.cls)[0])
        locale = (read_preferences() or {}).get('language', 'en-US')
        self.labels = json.loads((root/'app/localization'/f'{locale}.json').read_text('utf-8'))
        self.title = 'AutoHotkey Map — '+TITLES.get(locale, TITLES['en-US'])
        self.composed = self.resizing = False
        self.ready = self.activated = False
        self.controls = []
        self.scale = 1
        self.failure = None

    def t(self, key):
        return self.labels['ui.preset.' + key]

    def set_app(self, path, hwnd):
        self.target, self.cls = hwnd, window_class(hwnd)
        if path != getattr(self,'path',None):
            self.path = path
            self.exe = Path(path).name
            self.app_name = application_name(path)
        old, self.icon = self.icon, application_icon(hwnd,path)
        if old:
            destroy_icon(old)

    def row_at(self, lp):
        hit = send(self.table, 0x1a9, 0, lp)
        index = hit & 0xffff
        if not hit >> 16 and index < len(self.items):
            rect = w.RECT()
            if send(self.table,0x198,index,c.addressof(rect)) != -1:
                x,y = c.c_short(lp).value, c.c_short(lp >> 16).value
                if rect.left <= x < rect.right and rect.top <= y < rect.bottom:
                    return index
        return None

    def open_row(self, index):
        if index is None or not 0 <= index < len(self.items):
            return
        path, line = self.items[index][3:]
        try:
            from core.project_source_open import open_project_source
            open_project_source(self.project['id'],path,line)
        except Exception as exc:
            ui('MessageBoxW',I,H,S,S,w.UINT)(self.hwnd,str(exc),self.title,0x30)

    def update_hover(self, lp=None):
        row = self.row_at(lp) if lp is not None else None
        if row != self.row_hover:
            self.row_hover = row
            invalidate(self.table,None,False)

    def round_window(self, rect):
        geometry = rect.right, rect.bottom, self.px(28)
        if self.geometry == geometry or min(geometry)<=0:
            return
        width,height,d = geometry
        if self.composed or self.resizing:
            self.geometry = geometry
            return
        region = api(gdi,'CreateRoundRectRgn',H,I,I,I,I,I,I)(0,0,width+1,height+1,d,d)
        if region:
            previous,self.geometry = self.geometry, geometry
            if not ui('SetWindowRgn',I,H,H,I)(self.hwnd,region,True):
                self.geometry = previous
                delete(region)

    def px(self, n):
        return round(n*self.scale)

    def render(self):
        buf = c.create_unicode_buffer(256)
        ui('GetWindowTextW', I, H, S, I)(self.search, buf, len(buf))
        app, base = groups(self.rows, self.exe, buf.value.strip(), self.cls)
        self.row_hover = None
        self.captions = {}
        for control, tab, rows in [(self.app, 'application', app), (self.base, 'global', base)]:
            self.captions[tab] = f'{self.t(tab)} ({len(rows)})'
            set_text(control, self.captions[tab])
            invalidate(control, None, False)
        self.items = app if self.tab == 'application' else base
        self.pressed_row = None
        dc = get_dc(self.table)
        try:
            with Canvas(self,dc) as canvas:
                widths = {}
                def measure(key):
                    if key not in widths:
                        widths[key] = canvas.measure(key)
                    return widths[key]
                self.layouts = [cap_layout(row[0],measure) for row in self.items]
        finally:
            release_dc(self.table,dc)
        widest = max((sum(w+4 for _,w in line)-4 for lines in self.layouts for line in lines),default=0)
        self.description_x = max(124, widest+22)
        send(self.table, 0xb, 0, 0)
        send(self.table, 0x184, 0, 0)  # LB_RESETCONTENT
        for combo, name, shadow, _, _ in self.items:
            label = c.create_unicode_buffer(combo+'   '+name+(' · '+self.t('overlap') if shadow else ''))
            send(self.table, 0x180, 0, c.addressof(label))
        send(self.table, 0xb, 1, 0)
        invalidate(self.table, None, True)
        invalidate(self.hwnd, None, False)

    def children(self):
        self.on_child = subtype(self.child_proc)
        self.brushes = {color: new_brush(color) for color in (PANEL, FIELD)}
        self.scale = ui('GetDpiForWindow', w.UINT, H)(self.hwnd)/96
        self.fonts = {}
        self.items = self.layouts = []
        self.pressed_row = None
        self.captions = {'application':'', 'global':''}
        self.row_hover = self.geometry = None
        self.hand = ui('LoadCursorW',H,H,H)(None,32649)
        self.hover = None
        self.keyboard = False

        def add(kind, label, style, identifier):
            control = create(0, kind, label, 0x54010000 | style, 0, 0, 0, 0,
                             self.hwnd, identifier, instance, None)
            if not control or not subclass(control, self.on_child, 1, 0):
                raise c.WinError(c.get_last_error())
            self.controls.append(control)
            return control

        self.pin = add('BUTTON', self.t('pin'), 11, 11)
        self.cross = add('BUTTON', self.labels['ui.close'], 11, 10)
        self.app = add('BUTTON', '', 11, 13)
        self.base = add('BUTTON', '', 11, 14)
        self.search = add('EDIT', '', 0x80, 12)
        send(self.search, 0xc5, 255, 0)
        # Native vertical scrolling and keyboard navigation. Retain the
        # complete row as a string for accessibility and type-ahead.
        self.table = add('LISTBOX', '', 0x200000 | 0x100 | 0x40 | 0x20, 15)
        try:
            api(c.WinDLL('uxtheme'), 'SetWindowTheme', I, H, S, S)(self.table,'DarkMode_Explorer',None)
        except (AttributeError, OSError):
            pass
        self.layout()
        self.render()

    def layout(self):
        rect = w.RECT()
        client(self.hwnd, c.byref(rect))
        scale = ui('GetDpiForWindow', w.UINT, H)(self.hwnd)/96
        width, height = round(rect.right/scale), round(rect.bottom/scale)
        changed = scale != self.scale
        if not self.fonts or changed:
            self.scale = scale
            font = api(gdi, 'CreateFontW', H, *([I]*13), S)
            old, self.fonts = self.fonts, {}
            for key, size, weight in [('title',18,700), ('body',14,400), ('bold',14,650),
                                      ('small',12,400)]:
                family = 'Segoe UI'
                self.fonts[key] = font(-self.px(size),0,0,0,weight,0,0,0,1,0,0,5,0,family)
            for control in self.controls:
                send(control, 0x30, self.fonts['body'], 0)
            send(self.search, 0xd3, 3, 0)  # explicit zero EDIT margins

            for handle in old.values():
                delete(handle)
        if changed and self.ready:
            self.render()
        half = (width-44)//2
        boxes = [
                (width-82,10,33,33), (width-47,10,33,33),
                (20,115,half,36), (24+half,115,width-half-44,36),
                (27,176,width-54,20), (16,211,width-32,max(40,height-CHROME))]
        place_controls([(control,tuple(self.px(x) for x in box))
                        for control,box in zip(self.controls,boxes)])
        self.round_window(rect)
        if self.ready:
            # RDW_INVALIDATE | RDW_ERASE | RDW_ALLCHILDREN | RDW_UPDATENOW
            redraw(self.hwnd,None,None,0x185)
        else:
            invalidate(self.hwnd,None,False)

    def child_proc(self, hwnd, msg, wp, lp, ident, ref):
        try:
            if self.ready:
                buttons = (self.pin,self.cross,self.app,self.base)
                if hwnd==self.table:
                    if msg==0x20 and (lp & 0xffff)==1:
                        pt = w.POINT()
                        user.GetCursorPos(c.byref(pt))
                        ui('ScreenToClient',I,H,H)(hwnd,c.byref(pt))
                        if self.row_at((pt.y & 65535)<<16 | (pt.x & 65535)) is not None:
                            ui('SetCursor',H,H)(self.hand)
                            return 1
                    elif msg==0x201:
                        self.keyboard = False
                        self.pressed_row = self.row_at(lp)
                        if self.pressed_row is None:
                            # Some hosts route directly to the child HWND.
                            pt = w.POINT(c.c_short(lp).value,c.c_short(lp>>16).value)
                            ui('ClientToScreen',I,H,H)(hwnd,c.byref(pt))
                            send(self.hwnd,0xa1,2,((pt.y&65535)<<16)|(pt.x&65535))
                            return 0
                        ui('SetFocus',H,H)(hwnd)
                        send(hwnd,0x186,self.pressed_row,0)
                        ui('SetCapture',H,H)(hwnd)
                        return 0
                    elif msg==0x202 and self.pressed_row is not None:
                        index,self.pressed_row = self.pressed_row,None
                        ui('ReleaseCapture',I)()
                        if self.row_at(lp)==index:
                            self.open_row(index)
                        return 0
                    elif msg in (0x215,0x1f):
                        self.pressed_row = None
                if msg == 0x20 and hwnd in buttons and (lp & 0xffff)==1:
                    ui('SetCursor',H,H)(self.hand)
                    return 1
                if hwnd==self.table and msg==0x200:
                    track = Track(c.sizeof(Track),2,hwnd,0)
                    ui('TrackMouseEvent',I,H)(c.byref(track))
                    self.update_hover(lp)
                elif hwnd==self.table and msg in (0x20a,0x115,0x100,0x2a3):
                    self.update_hover()
                    if msg==0x20a:
                        result = forward(hwnd,msg,wp,lp)
                        pt = w.POINT()
                        user.GetCursorPos(c.byref(pt))
                        ui('ScreenToClient',I,H,H)(hwnd,c.byref(pt))
                        self.update_hover((pt.y & 65535)<<16 | (pt.x & 65535))
                        return result
                elif msg == 0x200 and hwnd in buttons:
                    if self.hover != hwnd:
                        self.hover = hwnd
                        track = Track(c.sizeof(Track), 2, hwnd, 0)
                        ui('TrackMouseEvent', I, H)(c.byref(track))
                        invalidate(hwnd, None, False)
                elif msg == 0x2a3 and self.hover == hwnd:
                    self.hover = None
                    invalidate(hwnd, None, False)
                elif msg in (7,8):  # focus in/out
                    invalidate(self.hwnd, None, False)
                    invalidate(hwnd, None, False)
                elif msg == 0x201:
                    self.keyboard = False
                elif msg == 15 and (hwnd==self.search or hwnd==self.table):
                    result = forward(hwnd,msg,wp,lp)
                    hint = hwnd==self.search and not send(hwnd,14,0,0)
                    if hint or (hwnd==self.table and not self.items):
                        dc = get_dc(hwnd)
                        try:
                            r = w.RECT()
                            client(hwnd,c.byref(r))
                            with Canvas(self,dc) as canvas:
                                if hint:
                                    send(hwnd,0xb2,0,c.addressof(r))  # EM_GETRECT
                                    canvas.text(self.t('find'),r.left/self.scale,r.top/self.scale,
                                                (r.right-r.left)/self.scale,(r.bottom-r.top)/self.scale,MUTED)
                                else:
                                    canvas.text(self.t('noresults'),8,0,r.right/self.scale-16,48,MUTED)
                        finally:
                            release_dc(hwnd,dc)
                    return result
        except Exception as exc:
            self.failure = exc
            user.PostQuitMessage(1)
            return 0
        return forward(hwnd,msg,wp,lp)

    def paint(self):
        ps, rect = Paint(), w.RECT()
        dc = ui('BeginPaint', H, H, H)(self.hwnd, c.byref(ps))
        try:
            client(self.hwnd, c.byref(rect))
            with Canvas(self,dc) as canvas:
                header(self,canvas,rect.right/self.scale,rect.bottom/self.scale)
        finally:
            ui('EndPaint', I, H, H)(self.hwnd,c.byref(ps))

    def draw_item(self, item):
        r = item.rect
        width, height = (r.right-r.left)/self.scale, (r.bottom-r.top)/self.scale
        with Canvas(self,item.dc,r.left,r.top) as canvas:
            if item.hwnd == self.table:
                if item.index < len(self.items):
                    list_row(self,canvas,self.items[item.index],width,height,
                             item.state & 1,item.index==len(self.items)-1,
                             item.index==self.row_hover,self.layouts[item.index])
            else:
                button(self,canvas,item.hwnd,width,height,item.state)

    def hit_test(self, hwnd, lp):
        r = w.RECT()
        window_rect(hwnd,c.byref(r))
        x,y = c.c_short(lp).value,c.c_short(lp >> 16).value
        edge = self.px(6)
        left,right = x<r.left+edge,x>=r.right-edge
        if y<r.top+edge:return 13 if left else 14 if right else 12
        if y>=r.bottom-edge:return 16 if left else 17 if right else 15
        if left or right:return 10 if left else 11
        # HTCLIENT keeps actual controls interactive. Check the scrollbar
        # separately from blank space in the list. Coordinates can be negative.
        for control in self.controls:
            if not window_rect(control,c.byref(r)):
                continue
            if r.left <= x < r.right and r.top <= y < r.bottom:
                if control==self.table:
                    pt = w.POINT(x,y)
                    ui('ScreenToClient',I,H,H)(control,c.byref(pt))
                    client(control,c.byref(r))
                    if 0<=pt.x<r.right and 0<=pt.y<r.bottom:
                        if self.row_at((pt.y<<16)|pt.x) is None:
                            return 2
                return 1
        return 1 if self.search_padding(x,y) else 2  # HTCAPTION

    def search_padding(self, x, y):
        pt = w.POINT(x,y)
        ui('ScreenToClient',I,H,H)(self.hwnd,c.byref(pt))
        r = w.RECT()
        client(self.hwnd,c.byref(r))
        return (self.px(16)<=pt.x<r.right-self.px(16)
                and self.px(167)<=pt.y<self.px(205))

    def message(self, hwnd, msg, wp, lp):
        if msg == 0x83:  # WM_NCCALCSIZE
            if self.composed:
                # Reserve one physical pixel for the system's outer frame.
                r = c.cast(lp,c.POINTER(w.RECT)).contents
                if r.right-r.left>2 and r.bottom-r.top>2:
                    r.left += 1
                    r.top += 1
                    r.right -= 1
                    r.bottom -= 1
            return 0x300 if wp else 0  # WVR_REDRAW on width or height change
        if msg == 0x86:
            return default(hwnd,msg,wp,-1)
        if msg == 0x2c and wp == 15:  # WM_MEASUREITEM, variable-height list
            info = c.cast(lp,c.POINTER(w.UINT))
            index = info[2]
            count = len(self.layouts[index]) if index < len(self.layouts) else 1
            info[4] = self.px(ROW_HEIGHT+30*(count-1))
            return 1
        if msg == 0x14:
            return 1
        if msg == 2:
            self.ready = False
            if self.icon:
                destroy_icon(self.icon)
                self.icon = None
            for value in (*getattr(self,'fonts',{}).values(), *getattr(self,'brushes',{}).values()):
                delete(value)
            user.PostQuitMessage(0)
            return 0
        if not self.ready:
            return default(hwnd,msg,wp,lp)
        if msg == 0x84:
            return self.hit_test(hwnd,lp)
        if msg == 0x201:  # the painted padding around the native EDIT
            ui('SetFocus',H,H)(self.search)
            return 0
        if msg == 0x214 and not self.resizing:  # WM_SIZING
            self.resizing = True
            if not self.composed:
                # Never resize a clipping region underneath moving controls.
                ui('SetWindowRgn',I,H,H,I)(hwnd,None,False)
        if msg == 0x232 and self.resizing:  # WM_EXITSIZEMOVE
            self.resizing = False
            self.geometry = None
            self.layout()
        if msg == 15:
            self.paint()
            return 0
        if msg == 0x2b:
            self.draw_item(c.cast(lp,c.POINTER(Draw)).contents)
            return 1
        if msg in (0x133,0x134):
            color = FIELD if lp==self.search else PANEL
            ink(wp,TEXT)
            background(wp,color)
            return self.brushes[color]
        if msg == 6:  # WM_ACTIVATE
            if wp & 0xffff:
                self.activated = True
            elif self.activated and not self.pinned and self.args.close == 'on':
                # Defer until Windows has settled the foreground owner.
                ui('SetTimer', w.WPARAM, H, w.WPARAM, w.UINT, H)(hwnd, 2, 130, None)
        elif msg == 0x113:
            target = foreground()
            pid = D()
            get_pid(target, c.byref(pid))
            if wp == 2:
                ui('KillTimer', I, H, w.WPARAM)(hwnd, 2)
                if not self.pinned and target and pid.value != os.getpid():
                    destroy(hwnd)
            elif self.pinned and self.args.follow == 'on' and target and target != hwnd:
                exe = process(target)
                transient = ('shellexperiencehost.exe', 'searchhost.exe', 'startmenuexperiencehost.exe')
                context = (target,exe,window_class(target))
                if (exe and context == getattr(self,'pending',None)
                        and context != (self.target,self.path,self.cls)
                        and Path(exe).name.casefold() not in transient):
                    self.set_app(exe,target)
                    self.render()
                self.pending = context
            return 0
        elif msg == 0x111:
            if lp == self.pin and wp >> 16 == 0:
                self.pinned = not self.pinned
                invalidate(self.pin,None,False)
                move(hwnd, -1 if self.pinned else -2, 0, 0, 0, 0, 0x13)
            elif lp == self.cross and wp >> 16 == 0:
                destroy(hwnd)
            elif lp in (self.app, self.base) and wp >> 16 == 0:
                self.tab = 'application' if lp == self.app else 'global'
                self.render()
            elif lp == self.search and wp >> 16 == 0x300:
                self.render()
                invalidate(self.search, None, False)
            return 0
        elif msg == 5 and wp != 1:
            self.layout()
        elif msg == 0x2e0:
            r = c.cast(lp, c.POINTER(w.RECT)).contents
            move(hwnd, None, r.left, r.top, r.right-r.left, r.bottom-r.top, 0x14)
            self.layout()
            return 0
        elif msg == 0x24:
            sizes = c.cast(lp, c.POINTER(w.POINT))
            sizes[3].x, sizes[3].y = round(MIN_WIDTH*self.scale), round(340*self.scale)
            return 0
        return default(hwnd, msg, wp, lp)

    def callback(self, hwnd, msg, wp, lp):
        try:
            return self.message(hwnd, msg, wp, lp)
        except Exception as exc:
            self.failure = exc
            user.PostQuitMessage(1)
            return 0

    def open(self, name, signature):
        common.InitCommonControls()
        area,point,scale = monitor_area(self.args.hwnd,self.args.position)
        big,small = taskbar_icon(round(32*scale)),taskbar_icon(round(16*scale))
        target = round((CHROME+ROW_HEIGHT*self.args.rows)*scale)
        initial = placement(area,point,self.args.position,scale,target)
        callback = proc_type(self.callback)
        wc = WindowClass(0, callback, 0, 0, instance, big, ui('LoadCursorW', H, H, H)(None, 32512),
                         None, None, name)
        if not ui('RegisterClassW', w.ATOM, H)(c.byref(wc)):
            raise c.WinError(c.get_last_error())
        self.wc = wc  # Keep the WNDPROC alive until the loop ends.
        self.hwnd = create(8 if self.pinned else 0, name, self.title,
                           0x820e0000, *initial, None, None, instance, None)
        if not self.hwnd:
            raise c.WinError(c.get_last_error())
        ui('SetPropW', I, H, S, H)(self.hwnd, 'MapOptions', signature)
        self.task_icons = (big,small)
        for flag,icon in ((1,big),(0,small)):
            if icon:
                send(self.hwnd,0x80,flag,icon)
        self.composed = native_frame(self.hwnd)
        if self.composed:
            move(self.hwnd,None,0,0,0,0,0x37)  # recalc non-client border
        self.children()
        # Size once before reveal. Reserve a normal slot for missing entries,
        # and include the actual height of wrapped shortcuts and the frame.
        client_area,outer = w.RECT(),w.RECT()
        client(self.hwnd,c.byref(client_area))
        window_rect(self.hwnd,c.byref(outer))
        frame = outer.bottom-outer.top-client_area.bottom
        table_height = 0
        for index in range(self.args.rows):
            actual = send(self.table,0x1a1,index,0) if index<len(self.items) else 0
            table_height += actual if actual>0 else self.px(ROW_HEIGHT)
        target = self.px(CHROME)+table_height+frame
        box = placement(area,point,self.args.position,self.scale,target)
        move(self.hwnd,None,*box,0x14)
        self.layout()
        self.ready = True
        ui('SetTimer', w.WPARAM, H, w.WPARAM, w.UINT, H)(self.hwnd, 1, 500, None)
        reveal(self.hwnd)
        if self.failure:
            raise self.failure
        ui('SetForegroundWindow', I, H)(self.hwnd)
        ui('SetFocus', H, H)(self.search)

    def loop(self):
        event = w.MSG()
        get = ui('GetMessageW', I, H, H, w.UINT, w.UINT)
        dialog = ui('IsDialogMessageW', I, H, H)
        while get(c.byref(event), None, 0, 0) > 0:
            if event.message == 0x100 and event.wParam == 9:
                self.keyboard = True
            if event.message == 0x100 and event.wParam == 13 and focus() in (self.pin,self.cross,self.app,self.base):
                send(focus(),0xf5,0,0)
            elif event.message == 0x100 and event.wParam == 13 and focus()==self.table:
                if not event.lParam & (1<<30):
                    self.open_row(send(self.table,0x188,0,0))
            elif event.message == 0x100 and event.wParam == 27:
                destroy(self.hwnd)
            elif event.message == 0x100 and event.wParam == 0x74 and not event.lParam & (1 << 30):
                # F5 explicitly re-reads this project, preserving tab and query.
                self.rows = helper_hotkeys(self.project['id'],with_sources=True)
                self.render()
            elif not dialog(self.hwnd, c.byref(event)):
                user.TranslateMessage(c.byref(event))
                user.DispatchMessageW(c.byref(event))
        # Focus-loss auto-close must not terminate the Map editor's short
        # foreground handoff while an existing editor receives the document.
        import threading
        for thread in threading.enumerate():
            if thread.name=='document-focus':
                thread.join(timeout=2.6)
        if self.failure:
            raise self.failure


def show(args, project):
    ui('SetProcessDpiAwarenessContext', I, H)(-4)
    key = str(root).casefold() + '/' + project['id']
    name = 'AHKMapHelper_' + hashlib.sha256(key.encode()).hexdigest()[:32]
    signature = int(hashlib.sha256(repr(vars(args) | {'pid': 0, 'hwnd': 0}).encode()).hexdigest()[:7], 16)+1
    mutex = api(kernel, 'CreateMutexW', H, H, I, S)(None, False, 'Local\\'+name)
    if not mutex:
        raise c.WinError(c.get_last_error())
    try:
        if api(kernel, 'WaitForSingleObject', D, H, D)(mutex, 10000) not in (0, 128):
            raise TimeoutError('Helper is busy')
        try:
            find = ui('FindWindowW', H, S, S)
            old = find(name, None)
            exe = process(args.hwnd, args.pid)
            if old:
                # A hidden R1 window must not consume the next invocation.
                same = visible(old) and ui('GetPropW', H, H, S)(old, 'MapOptions') == signature
                if same and iconic(old):
                    reveal(old)
                    ui('SetForegroundWindow', I, H)(old)
                    return
                ui('PostMessageW', I, H, w.UINT, w.WPARAM, w.LPARAM)(old, 0x10, 0, 0)
                if same:
                    return
                for _ in range(50):
                    if not find(name, None):
                        break
                    time.sleep(.02)
                else:
                    raise TimeoutError('Previous Helper is busy')
            window = Guide(args, project, exe)
            window.open(name, signature)
        finally:
            api(kernel, 'ReleaseMutex', I, H)(mutex)
    finally:
        close(mutex)
    window.loop()
