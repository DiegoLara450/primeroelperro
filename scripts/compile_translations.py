"""Compile locale/*.po files to .mo without requiring gettext tools.

Usage:
    python scripts/compile_translations.py
"""

import ast
import struct
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
LOCALE_DIR = BASE_DIR / 'locale'


def parse_po(path):
    entries = {}
    msgid = None
    msgstr = None
    target = None

    for raw_line in path.read_text(encoding='utf-8').splitlines():
        line = raw_line.strip()
        if not line or line.startswith('#'):
            continue

        if line.startswith('msgid '):
            if msgid is not None:
                entries[msgid] = msgstr
            msgid = ast.literal_eval(line[len('msgid '):])
            msgstr = ''
            target = 'id'
        elif line.startswith('msgstr '):
            msgstr = ast.literal_eval(line[len('msgstr '):])
            target = 'str'
        elif line.startswith('"'):
            chunk = ast.literal_eval(line)
            if target == 'id' and msgid is not None:
                msgid += chunk
            elif target == 'str' and msgstr is not None:
                msgstr += chunk

    if msgid is not None:
        entries[msgid] = msgstr
    return entries


def compile_mo(entries, destination):
    keys = sorted(entries)
    count = len(keys)

    original_table_offset = 28
    translation_table_offset = original_table_offset + count * 8
    original_strings_offset = translation_table_offset + count * 8

    original_strings = b''
    original_index = []
    cursor = original_strings_offset
    for key in keys:
        encoded = key.encode('utf-8')
        original_index.append((len(encoded), cursor))
        original_strings += encoded + b'\0'
        cursor += len(encoded) + 1

    translation_strings = b''
    translation_index = []
    cursor += len(translation_strings)
    for key in keys:
        encoded = entries[key].encode('utf-8')
        translation_index.append((len(encoded), cursor))
        translation_strings += encoded + b'\0'
        cursor += len(encoded) + 1

    table = b''
    for length, offset in original_index:
        table += struct.pack('<II', length, offset)
    for length, offset in translation_index:
        table += struct.pack('<II', length, offset)

    header = struct.pack(
        '<7I',
        0x950412DE,
        0,
        count,
        original_table_offset,
        translation_table_offset,
        0,
        0,
    )

    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(header + table + original_strings + translation_strings)


def main():
    for po_path in LOCALE_DIR.glob('*/LC_MESSAGES/*.po'):
        mo_path = po_path.with_suffix('.mo')
        entries = parse_po(po_path)
        compile_mo(entries, mo_path)
        print(f'{mo_path.relative_to(BASE_DIR)}: {len(entries)} strings')


if __name__ == '__main__':
    main()
