"""Shared AHK v1 hotstring source transformations.

The block below the explicit boundary is also embedded in the generated
standalone source helper. Keep its only external dependency (re) available
in both contexts. No project I/O or runtime actions belong here.
"""
import re


# BEGIN SHARED HOTSTRING SOURCE
HOTSTRING_RE = re.compile(r"^\s*(:[^:]*:)([^:]+)::(.*)$")
SECTION_SEP_RE = re.compile(r"^\s*;\s*=+\s*$")


def _section_title_at(lines: list[str], i: int) -> str | None:
    if i <= 0 or i + 1 >= len(lines):
        return None
    if not SECTION_SEP_RE.match(lines[i - 1]) or not SECTION_SEP_RE.match(lines[i + 1]):
        return None
    m = re.match(r"^\s*;\s*(.*?)\s*$", lines[i])
    if not m:
        return None
    title = m.group(1).strip()
    if not title or set(title) <= {"="}:
        return None
    return "Senza sezione" if title.casefold() == "senza sezione" else title


def _parse_snippet_blocks(lines: list[str]) -> list[dict]:
    blocks = []
    current_section = "Senza sezione"
    i = 0

    while i < len(lines):
        title = _section_title_at(lines, i)
        if title:
            if title.upper() != "SNIPPETS":
                current_section = title
            i += 2
            continue

        m = HOTSTRING_RE.match(lines[i])
        if not m:
            i += 1
            continue

        options, trigger, rhs = m.groups()
        start = i
        end = i
        kind = "text"

        if not rhs.strip():
            if i + 1 < len(lines) and lines[i + 1].strip() == "(":
                kind = "text"
                j = i + 2
                while j < len(lines) and lines[j].strip() != ")":
                    j += 1
                if j < len(lines):
                    end = j
            else:
                kind = "script"
                j = i + 1
                while j < len(lines):
                    if re.match(r"(?i)^\s*return\b", lines[j]):
                        end = j
                        break
                    if HOTSTRING_RE.match(lines[j]) or _section_title_at(lines, j):
                        end = j - 1
                        break
                    end = j
                    j += 1

        blocks.append({
            "section": current_section,
            "trigger": trigger.strip(),
            "options": options,
            "kind": kind,
            "start": start,
            "end": end,
        })
        i = max(i + 1, end + 1)

    return blocks


def _build_snippet_block(options: str, trigger: str, kind: str, content: str) -> list[str]:
    options = (options or ":*:").strip()
    if not re.fullmatch(r":[^:\r\n]*:", options):
        options = ":*:"

    trigger = trigger.strip()
    if not trigger or "\n" in trigger or "\r" in trigger or "::" in trigger:
        raise ValueError("Invalid trigger")

    content = content.replace("\r\n", "\n").replace("\r", "\n")

    if kind == "script":
        body = content.split("\n")
        while body and not body[0].strip():
            body.pop(0)
        while body and not body[-1].strip():
            body.pop()
        return [f"{options}{trigger}::", *body, "return"]

    if "\n" in content:
        return [f"{options}{trigger}::", "(", *content.split("\n"), ")"]

    return [f"{options}{trigger}::{content}"]


def _section_ranges(lines: list[str]) -> list[dict]:
    headings = []
    for i in range(len(lines)):
        title = _section_title_at(lines, i)
        if title and title.upper() != "SNIPPETS":
            headings.append({"title": title, "header_start": i - 1, "header_end": i + 1})

    for idx, item in enumerate(headings):
        item["content_start"] = item["header_end"] + 1
        item["content_end"] = (
            headings[idx + 1]["header_start"] - 1
            if idx + 1 < len(headings)
            else len(lines) - 1
        )
    return headings


def _snippet_sort_key(trigger: str) -> tuple[str, str]:
    return (trigger.casefold(), trigger)


def _insert_snippet(
    lines: list[str],
    section: str,
    block: list[str],
    trigger: str,
) -> list[str]:
    section = section.strip()
    if not section:
        raise ValueError("Missing section")

    ranges = _section_ranges(lines)
    target = next((r for r in ranges if r["title"].lower() == section.lower()), None)

    if target is None:
        while lines and not lines[-1].strip():
            lines.pop()
        if lines:
            lines.append("")
        lines.extend([
            ";===============================================================================",
            f"; {section.upper()}",
            ";===============================================================================",
            "",
            *block,
            "",
        ])
        return lines

    # Insert before the first alphabetically later snippet. If the section
    # contains maintenance comments or other free-standing lines, they are
    # preserved untouched.
    section_blocks = [
        b for b in _parse_snippet_blocks(lines)
        if b["section"].lower() == section.lower()
    ]
    later = [
        b for b in section_blocks
        if _snippet_sort_key(b["trigger"]) > _snippet_sort_key(trigger)
    ]

    if later:
        insert_at = min(b["start"] for b in later)
        while insert_at > target["content_start"] and not lines[insert_at - 1].strip():
            insert_at -= 1
    else:
        insert_at = target["content_end"] + 1
        while insert_at > target["content_start"] and not lines[insert_at - 1].strip():
            insert_at -= 1

    payload = []
    if insert_at > 0 and lines[insert_at - 1].strip():
        payload.append("")
    payload.extend(block)
    payload.append("")
    lines[insert_at:insert_at] = payload
    return lines


def _sort_snippet_section(lines: list[str], section: str) -> list[str]:
    # Sort the whole section only when every nonblank line belongs to a parsed
    # snippet. If there are free-standing comments/code, leave them untouched.
    ranges = _section_ranges(lines)
    target = next((r for r in ranges if r["title"].lower() == section.lower()), None)
    if target is None:
        return lines

    blocks = [
        b for b in _parse_snippet_blocks(lines)
        if b["section"].lower() == section.lower()
        and target["content_start"] <= b["start"] <= target["content_end"]
    ]
    if len(blocks) < 2:
        return lines

    occupied = set()
    for b in blocks:
        occupied.update(range(b["start"], b["end"] + 1))

    for i in range(target["content_start"], target["content_end"] + 1):
        if i not in occupied and lines[i].strip():
            return lines

    ordered = sorted(blocks, key=lambda b: _snippet_sort_key(b["trigger"]))
    rebuilt: list[str] = [""]

    def is_inline_block(b: dict) -> bool:
        return b["kind"] == "text" and b["start"] == b["end"]

    for pos, b in enumerate(ordered):
        rebuilt.extend(lines[b["start"]:b["end"] + 1])

        if pos != len(ordered) - 1:
            next_block = ordered[pos + 1]

            # Consecutive one-line hotstrings stay directly adjacent.
            # Multiline/script snippets keep one blank separator.
            if not (is_inline_block(b) and is_inline_block(next_block)):
                rebuilt.append("")

    rebuilt.append("")

    lines[target["content_start"]:target["content_end"] + 1] = rebuilt
    return lines


def _remove_snippet_block(lines: list[str], block: dict) -> list[str]:
    start, end = block["start"], block["end"]
    del lines[start:end + 1]

    # Remove only one redundant blank generated by the deletion itself.
    if 0 < start < len(lines) and not lines[start - 1].strip() and not lines[start].strip():
        del lines[start]

    return lines
