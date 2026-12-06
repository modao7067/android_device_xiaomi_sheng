#!/usr/bin/env python3
"""Merge the two Cure declarations into a complete sheng registry; emit a new file."""
import argparse
from pathlib import Path
from xml.etree import ElementTree as ET
from xml.parsers import expat

NS = '{http://schemas.android.com/audio/audio_effects_conf/v2_0}'
FRAGMENT = Path(__file__).with_name('cure.xml')


def merge(source):
    root = ET.fromstring(source)
    fragment = ET.parse(FRAGMENT).getroot()
    if root.tag != fragment.tag or root.get('version') != '2.0':
        raise ValueError('expected an Android v2.0 effects registry')
    # Use actual closing-tag byte offsets so comments, prefixes outside the
    # insertion sites, line endings and the other effects survive verbatim.
    ends = {}
    stack = []
    parser = expat.ParserCreate(namespace_separator='}')
    parser.StartElementHandler = lambda name, attrs: stack.append(name)

    def end(name):
        if len(stack) == 2:
            ends['{'+name] = parser.CurrentByteIndex
        stack.pop()

    parser.EndElementHandler = end
    parser.Parse(source, True)
    newline = b'\r\n' if b'\r\n' in source else b'\n'
    edits = []
    for section in fragment:
        parents = root.findall(section.tag)
        if len(parents) != 1:
            raise ValueError(f'expected one {section.tag} section')
        entry, = section
        parent = parents[0]
        # Includes nested effectProxy implementations when checking UUIDs.
        keys = ('name','uuid') if entry.tag == NS+'effect' else ('name','path')
        overlaps = [node for node in parent.iter() if any(node.get(k, '').lower() == entry.get(k).lower()
                    for k in keys)]
        if overlaps:
            if (len(overlaps) == 1 and overlaps[0] in list(parent) and overlaps[0].tag == entry.tag
                    and overlaps[0].attrib == entry.attrib and not len(overlaps[0])):
                continue
            raise ValueError(f'conflicting or duplicate {entry.get("name")} in {section.tag}')
        offset = ends[section.tag]
        indent = source[source.rfind(b'\n', 0, offset)+1:offset]
        if indent.strip() or not source[offset:].startswith(b'</'):
            raise ValueError('expected closing section tag on its own line')
        line = ET.tostring(ET.Element(entry.tag.removeprefix(NS), entry.attrib), encoding='utf-8')
        edits.append((offset, b'    '+line+newline+indent))
    for pos, data in sorted(edits, reverse=True):
        source = source[:pos]+data+source[pos:]
    result = ET.fromstring(source)
    for section in fragment:
        entry, = section
        matches = [node for node in result.find(section.tag) if node.tag == entry.tag and node.attrib == entry.attrib]
        if len(matches) != 1:
            raise ValueError('unresolved namespace or invalid registration')
    if any(node.get('effect') == fragment.find(NS+'effects')[0].get('name') for node in result.iter()):
        raise ValueError('unexpected automatic Cure attachment')
    return source


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('parent', type=Path)
    cli.add_argument('output', type=Path, help='new file, never overwrites the parent')
    args = cli.parse_args()
    candidate = merge(args.parent.read_bytes())
    with args.output.open('xb') as output:
        output.write(candidate)
