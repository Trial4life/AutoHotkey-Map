"""Extend the protected v1 parser with bounded, independently owned statements.

This is an ownership grammar, not an AHK interpreter. The real staged AHK
validator remains mandatory. No inference from indentation or brace counts.
"""
from __future__ import annotations
import re


class _Boundary(Exception):
    pass


# Only expression-style If/While and conventional For/Loop headers. Legacy
# IfEqual, x, y, command and other inline control commands remain ambiguous.
_CONTROL = re.compile(r'(?i)^(if|while|for|loop)\b(.*)$')
_UNSAFE = re.compile(r'(?i)^(?:if\w*|else|loop|while|for|try|catch|finally|switch|case|default|until|goto|gosub)\b')
_LABEL = re.compile(r'^[A-Za-z_#@$?][\w#@$?]*:\s*$')


def _expression(text):
    # Require a complete, single-line expression for the unbraced grammar.
    # In particular `if (x) return` must never consume the following Return.
    text = text.strip()
    if re.fullmatch(r'!?\s*[\w]+', text):
        return True
    if not re.match(r'!?\s*(?:\(|[\w]+\s*\()', text):
        return False
    depth = 0
    quoted = escaped = False
    seen = False
    for i, c in enumerate(text):
        if escaped:
            escaped = False
            continue
        if c == '`':
            escaped = True
            continue
        if c == '"':
            quoted = not quoted
            continue
        if quoted:
            continue
        if c == '(':
            seen = True
            depth += 1
        elif c == ')':
            depth -= 1
            if depth < 0 or (depth == 0 and text[i+1:].strip()):
                return False
    return seen and depth == 0 and not quoted and not escaped


def _structured_end(parser, lines, codes, label_index):
    # Tokenize only structural `} else ...` joins, leaving the source untouched.
    # A blank/comment does not end a statement; unknown lexical constructs do.
    tokens = []
    for i in range(label_index + 1, min(len(lines), label_index + 501)):
        raw, code = lines[i].lstrip(), codes[i]
        if raw.startswith(('(', '/*', '*/')):
            tokens.append((i, '<boundary>'))
        elif code:
            if re.match(r'(?i)^}\s*else\b', code):
                tokens.append((i, '}'))
                tokens.append((i, code[1:].strip()))
            else:
                tokens.append((i, code))
    def peek(pos):
        if pos >= len(tokens):
            raise _Boundary
        return tokens[pos][1]
    def optional(pos):
        return tokens[pos][1] if pos < len(tokens) else ''
    def body(pos, brace, depth):
        if depth > 32:
            raise _Boundary
        if brace or optional(pos) == '{':
            if not brace:
                pos += 1
            while peek(pos) != '}':
                pos = statement(pos, depth + 1)
            return pos + 1
        return statement(pos, depth + 1)
    def statement(pos, depth=0):
        if depth > 32:
            raise _Boundary
        code = peek(pos)
        if (code == '<boundary>' or code.startswith(('#', ':', '{', '}', ',', '&&', '||', '('))
                or parser._match_static_hotkey_label(code) or _LABEL.fullmatch(code)):
            raise _Boundary
        match = _CONTROL.fullmatch(code)
        if match:
            kind, expr = match[1].lower(), match[2].strip()
            brace = expr.endswith('{')
            expr = expr[:-1].rstrip() if brace else expr
            if kind in ('if', 'while') and not _expression(expr):
                raise _Boundary
            if kind == 'for' and not re.fullmatch(r'(?i)[\w]+(?:\s*,\s*[\w]+)?\s+in\s+.+', expr):
                raise _Boundary
            if kind == 'loop' and expr and not re.fullmatch(r',?\s*(?:\d+|[\w]+)', expr):
                raise _Boundary
            pos = body(pos + 1, brace, depth)
            if kind == 'if' and re.match(r'(?i)^else\b', optional(pos)):
                rest = optional(pos)[4:].strip()
                if re.match(r'(?i)^if\b', rest):
                    # Preserve the source line number while parsing Else If.
                    original = tokens[pos]
                    tokens[pos] = (original[0], rest)
                    try:
                        return statement(pos, depth + 1)
                    finally:
                        tokens[pos] = original
                if rest not in ('', '{'):
                    raise _Boundary
                pos = body(pos + 1, rest == '{', depth)
            return pos
        if _UNSAFE.match(code) or re.match(r'(?i)^return\b', code) and code.lower() != 'return':
            raise _Boundary
        # Commands and expressions are validated by AHK itself; reject a
        # possible detached function/body opener, not Send {Enter} literals.
        if code.endswith('{'):
            raise _Boundary
        return pos + 1
    try:
        pos = 0
        while True:
            if peek(pos).lower() == 'return':
                return tokens[pos][0] + 1  # 1-based inclusive source end
            pos = statement(pos)
    except (_Boundary, RecursionError):
        return None


def extend_structured_hotkeys(parser):
    """Install in both the preview and writer's disposable parser instances."""
    original = parser._static_hotkey_edit_blocks
    def blocks(lines):
        result = original(lines)
        codes = parser._hotkey_code_lines(lines)
        for n, info in result.items():
            # Do not override any other ownership restriction (shared labels,
            # inline code, continuation sections, etc.).
            if info['edit_reason'] != 'Flusso di controllo complesso: modifica dal file AHK.':
                continue
            end = _structured_end(parser, lines, codes, n - 1)
            if end is None:
                continue
            start = parser._attached_hotkey_comment_start(lines, n - 1) + 1
            fragment = '\n'.join(lines[start - 1:end])
            info.update(start_line=start, end_line=end, source_code=fragment,
                        source_hash=parser._source_fragment_hash(fragment),
                        edit_mode='static_block', edit_reason='')
        return result
    parser._static_hotkey_edit_blocks = blocks
