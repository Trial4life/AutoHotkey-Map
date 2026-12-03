"""Distinguish real logical F-key ownership from use in an explicit hotkey.
A direct v1 F-key can be the prefix of many independent combinations. A software
alias cannot promise those physical combinations: the v1 runtime mirrors only
managed maps, and injected prefix events are not a physical held key.
"""
from __future__ import annotations
import re
from core.project_transactions import TransactionError, _path


def token_in_header(header: str, token: str) -> bool:
    return bool(token and re.search(r"(?<![A-Za-z0-9_])"+re.escape(token)+r"(?![A-Za-z0-9_])",header,re.I))


def v1_headers(root, parser, *, exclude=()):
    """Conservative, bounded scan. Include disabled/unreachable files only when
    they contain actual uncommented hotkey headers, not hotstrings or comments.
    Return source hashes as dependencies for the staged transaction.
    """
    from hashlib import sha256
    headers=[]; deps={}
    for candidate in sorted((root/'AHK').rglob('*')):
        if candidate.suffix.casefold()!='.ahk':continue
        rel=candidate.relative_to(root).as_posix()
        if rel.casefold().startswith('ahk/_runtime/') or rel in exclude:
            continue
        if len(deps)>=1024:raise TransactionError('Too many AHK sources to check layer ownership')
        file=_path(root,rel)
        if not file.is_file() or file.stat().st_size>2*1024*1024:
            raise TransactionError('Unsafe AHK source')
        raw=file.read_bytes();deps[rel]=sha256(raw).hexdigest()
        for line in parser._hotkey_code_lines(raw.decode('utf-8-sig').splitlines()):
            code=parser.strip_inline_comment(line).strip()
            if code and not code.startswith((';',':')) and '::' in code:
                lhs=code.split('::',1)[0].strip()
                # AHK punctuation keys are valid; executable expressions are not headers.
                if re.fullmatch(r"[~*$<>!^+#]*[^\s:\"()]+(?:\s*&\s*[^\s:\"()]+)?(?:\s+Up)?",lhs,re.I):
                    headers.append(lhs)
    return headers,deps


def prefix_suffix(header: str, trigger: str):
    match=re.fullmatch(r'[~*$]*'+re.escape(trigger)+r'\s*&\s*([^\s:]+)',header.strip(),re.I)
    return match[1].casefold() if match else None


def check_virtual_destination(headers, target, *, bound=False):
    """Plain target hotkeys can receive SendLevel events. A held physical
    prefix or a target already consumed by a managed modifier is different.
    Never silently rewrite a manual combination or its runtime semantics.
    """
    for header in headers:
        if not token_in_header(header,target):continue
        # A simple logical F-prefix is adapted in the validated source
        # transaction. The bridge checks exact scope, body and ownership.
        if re.fullmatch(re.escape(target)+r'\s*&\s*[A-Za-z0-9_]+',header.strip(),re.I):
            continue
        if bound and '&' not in header:
            raise TransactionError('Virtual target has an independent standalone hotkey; manual review required')
        if bound or '&' in header:
            raise TransactionError('Virtual target is used by an explicit held combination or bound layer; use a physical F-key or change the hotkey')


# Exact registration vocabulary of the protected v1 Keymaps_RegisterBlocker.
BLOCK_KEYS=set('abcdefghijklmnopqrstuvwxyz0123456789')|set('space tab enter backspace esc up down left right home end pgup pgdn insert delete numpaddot numpaddiv numpadmult numpadadd numpadsub numpadenter vkba vkbb vkbc vkbd vkbe vkbf vkc0 vkdb vkdc vkdd vkde vke2'.split())|{f'f{i}' for i in range(1,13)}|{f'numpad{i}' for i in range(10)}

def blocker_can_claim(suffix):
    # Punctuation and scan codes can be aliases of a registered OEM key.
    # Do not guess an OS profile when a held combination would be suppressed.
    key=suffix.casefold()
    return key in BLOCK_KEYS or key.startswith(('sc','vk')) or (len(key)==1 and not key.isascii()) or (len(key)==1 and not key.isalnum())

