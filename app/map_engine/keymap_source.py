"""Shared AHK v1 Keymaps source transformations.

The managed writer uses the corrected v1 output literal encoder. The generated
standalone helper retains its historical encoder. Both use the same function
bodies below; the builder embeds these two blocks without changing their text.
Only re and the context-specific encoder are external dependencies. The parser
is passed explicitly; no project I/O belongs in this module.
"""
import re
from core.v1_output_literals import encode_v1_output as _keymap_encode_string


# BEGIN SHARED KEYMAP EDITS
def _keymap_edit_output_lines(builder, lines: list[str], key: str, updates: dict) -> list[str]:
    # Revalidate the entire deterministic source; never use blind text search.
    before = builder._output_source_map(lines)
    result = list(lines)
    for layer, map_name in builder.KEYMAP_OUTPUT_LAYERS.items():
        value = updates[layer]
        locations = []
        declaration = []
        for index, line in enumerate(result):
            decl = builder.KEYMAP_OUTPUT_DECL_RE.fullmatch(line)
            if decl and decl.group(1) == map_name:
                declaration.append(index)
            match = builder.KEYMAP_OUTPUT_ASSIGN_RE.fullmatch(line)
            if match and match.group('map') == map_name:
                locations.append((index, match, builder.decode_ahk_string(match.group('key'))))
        if len(declaration) != 1:
            raise RuntimeError(f'Sezione {map_name} non univoca.')
        matched = [(idx, m) for idx, m, parsed_key in locations if parsed_key == key]
        if len(matched) > 1:
            raise RuntimeError(f'{map_name}: assegnazione duplicata.')
        if matched:
            idx, match = matched[0]
            if not value:
                del result[idx]
            else:
                raw = result[idx]
                result[idx] = (raw[:match.start('value')] + _keymap_encode_string(value)
                               + raw[match.end('value'):])
        elif value:
            # Only insert in the declared map section. New sections are never
            # synthesized, and neighbouring map comments are left unchanged.
            last = max((idx for idx, _, _ in locations), default=declaration[0])
            indent = (locations[-1][1].group('indent') if locations else '    ')
            escaped_key = _keymap_encode_string(key)
            result.insert(last + 1, f'{indent}{map_name}[{escaped_key}] := {_keymap_encode_string(value)}')
    after = builder._output_source_map(result)
    for layer, map_name in builder.KEYMAP_OUTPUT_LAYERS.items():
        if after[map_name].get(key, '') != updates[layer]:
            raise RuntimeError(f'Verifica output fallita: {map_name}.')
        expected = dict(before[map_name])
        if updates[layer]:
            expected[key] = updates[layer]
        else:
            expected.pop(key, None)
        if after[map_name] != expected:
            raise RuntimeError(f'Verifica non distruttiva fallita: {map_name}.')
    return result


def _keymap_edit_named_output_lines(builder, lines: list[str], key: str, updates: dict) -> list[str]:
    # Update marker-owned assignments only; lossless and transactional.
    before = builder._output_source_map(lines)
    if not isinstance(updates, dict) or set(updates) != {x['map'] for x in builder.keymap_named_layer_definitions(lines)}:
        raise ValueError('Layer personali non allineati al sorgente.')
    result = list(lines)
    for map_name, value in updates.items():
        match_positions = []
        for idx, line in enumerate(result):
            m = builder.KEYMAP_NAMED_OUTPUT_ASSIGN_RE.fullmatch(line)
            if m and m.group('map') == map_name:
                match_positions.append((idx, m, builder.decode_ahk_string(m.group('key'))))
        matches = [(idx, m) for idx,m,k in match_positions if k == key]
        if len(matches) > 1:
            raise RuntimeError(f'{map_name}: assegnazione duplicata.')
        if matches:
            idx, m = matches[0]
            if not value:
                del result[idx]
            else:
                raw = result[idx]
                result[idx] = raw[:m.start('value')] + _keymap_encode_string(value) + raw[m.end('value'):]
        elif value:
            declarations = [i for i, ln in enumerate(result)
                            if (d := builder.KEYMAP_NAMED_LAYER_DECL_RE.fullmatch(ln))
                            and d.group('variable') == map_name]
            if len(declarations) != 1:
                raise RuntimeError(f'{map_name}: dichiarazione assente o ambigua.')
            insertion = max((i for i,_,_ in match_positions), default=declarations[0]) + 1
            result.insert(insertion, f'    {map_name}[{_keymap_encode_string(key)}] := {_keymap_encode_string(value)}')
    after = builder._output_source_map(result)
    expected = {name:dict(values) for name,values in before.items()}
    for name,value in updates.items():
        if value:
            expected[name][key] = value
        else:
            expected[name].pop(key,None)
    if after != expected:
        raise RuntimeError('Verifica non distruttiva dei layer personalizzati fallita.')
    return result


# BEGIN SHARED KEYMAP RESERVED KEYS
def _keymap_literal_reserved_keys(builder, lines: list[str], variable: str) -> set[str]:
    # Read a blocker reservation from simple AHK string assignments only.

    # A reservation may be built with := "..." and subsequent .= pieces.
    # Never evaluate AHK expressions or assume a malformed reservation is empty.
    # If it cannot be read deterministically, refuse the trigger migration.
    ident = re.escape(variable)
    assignment = re.compile(
        r'^\s*' + ident + r'\s*(?P<op>:=|\.=)\s*"'
        r'(?P<value>(?:`.|[^"`])*)"\s*(?:;.*)?$'
    )
    starts_assignment = re.compile(r'^\s*' + ident + r'\s*(?::=|\.=)')
    found, chunks = False, []
    for line in lines:
        if line.lstrip().startswith(';') or not starts_assignment.match(line):
            continue
        match = assignment.fullmatch(line)
        if not match:
            raise ValueError(f'Riserva {variable}: definizione non letterale, modifica manuale necessaria.')
        if match.group('op') == ':=':
            if found:
                raise ValueError(f'Riserva {variable}: dichiarazione multipla non supportata.')
            found = True
        elif not found:
            raise ValueError(f'Riserva {variable}: concatenazione senza valore iniziale.')
        chunks.append(builder.decode_ahk_string(match.group('value')))
    if not found:
        raise ValueError(f'Riserva {variable}: variabile non definita in KeymapsData.')
    return {item.strip().casefold() for item in ''.join(chunks).split('|') if item.strip()}
