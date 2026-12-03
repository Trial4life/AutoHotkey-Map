"""Canonical AHK v2 double-quoted SendText payloads, not executable code."""
import re
from core.project_transactions import TransactionError

# The only accepted escape sequences in managed output sources are those
# generated here. In particular, `n and `t are never interpreted as escapes.
BODY = r'(?:`["`;]|[^"`\r\n])*'
_LITERAL = re.compile(BODY)


def encode(value: str) -> str:
    body = value.replace('`', '``').replace('"', '`"')
    # AHK strips whitespace-prefixed semicolon comments before string parsing.
    return re.sub(r'(?<=[ \t\u00a0]);', '`;', body)


def decode(body: str) -> str:
    if not _LITERAL.fullmatch(body):
        raise TransactionError('Invalid escaped v2 output literal')
    return re.sub(r'`(["`;])', lambda match: match[1], body)
