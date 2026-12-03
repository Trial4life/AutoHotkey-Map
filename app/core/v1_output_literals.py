"""R4: scoped AHK v1.1 output literal compatibility for the protected builder.

The v1 expression grammar escapes a quotation mark by doubling it, not by
using the v2 backtick-quote syntax. Keep the historical builder byte-identical;
only its two output-reading functions and two output regexes are adapted in
isolated modern parser instances. The source is trusted application code, not
project content. Other parsing contracts remain unchanged.
"""
import inspect
import re

OLD_BODY = r'(?:``|`[nrt"`;]|[^"])*'
NEW_BODY = r'(?:`[nrt"`;]|""|[^"`]|`(?![nrt"`;]))*'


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


def extend_v1_output_literals(parser):
    if getattr(parser, '_ahkmap_output_literals_r4', False):
        return
    for name in ('KEYMAP_OUTPUT_ASSIGN_RE', 'KEYMAP_NAMED_OUTPUT_ASSIGN_RE'):
        old = getattr(parser, name)
        if old.pattern.count(OLD_BODY) != 2:
            raise RuntimeError('Protected v1 output regex changed: ' + name)
        setattr(parser, name, re.compile(old.pattern.replace(OLD_BODY, NEW_BODY), old.flags))
    parser.decode_v1_output = decode_v1_output
    # Keep the original ownership, marker, duplicate and display logic; replace
    # only the string grammar and the output-specific decoder in its functions.
    for name, expected_bodies in (('_output_source_map', 0), ('parse_map_assignments', 2)):
        original = inspect.getsource(getattr(parser, name))
        if original.count(OLD_BODY) != expected_bodies or original.count('decode_ahk_string(') != 2:
            raise RuntimeError('Protected v1 output reader changed: ' + name)
        adapted = original.replace(OLD_BODY, NEW_BODY).replace('decode_ahk_string(', 'decode_v1_output(')
        exec(compile(adapted, parser.__file__, 'exec'), vars(parser))
    parser._ahkmap_output_literals_r4 = True
