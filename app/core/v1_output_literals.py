"""Managed AHK v1.1 output literal grammar and lossless encoder/decoder.

The v1 expression grammar escapes a quotation mark by doubling it. Managed
parser instances select this grammar directly; no source inspection or dynamic
compilation is needed. The standalone engine keeps its original grammar.
"""
import re

OUTPUT_BODY = r'(?:`[nrt"`;]|""|[^"`]|`(?![nrt"`;]))*'


def encode_v1_output(value: str) -> str:
    # The v1 line reader strips whitespace-prefixed semicolon comments
    # before parsing expressions, even inside quotes. Escape those semicolons.
    body = value.replace('`', '``').replace('"', '""')
    body = re.sub(r'(?<=[ \t\u00a0]);', '`;', body)
    return '"' + body + '"'


def decode_v1_output(value: str) -> str:
    # Single pass: literal ``n is a backtick followed by n, not a newline.
    # Read historical backtick-quote data too, but never generate it.
    escapes = {'``': '`', '`n': '\\n', '`r': '\\r', '`t': '\\t', '`"': '"', '`;': ';', '""': '"'}
    return re.sub(r'``|`[nrt";]|""', lambda m: escapes[m[0]], value)


def configure_managed_output_literals(parser):
    """Configure an isolated parser with the managed v1 output grammar."""
    parser.configure_output_literals(OUTPUT_BODY, decode_v1_output)
