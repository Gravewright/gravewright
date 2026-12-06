"""Convert agent prose to and from journal block documents.

Agents write plain text; the journal editor stores ``gw-journal-doc-v1``. Input
supports paragraphs separated by blank lines, line breaks inside a paragraph,
``#``/``##``/``###`` headings, ``-``/``*`` bullet items, ``1.`` numbered items and
``**bold**``/``*italic*`` marks. Everything else stays literal text, and the
result always goes through the journal validator.
"""

import re

from gravewright.journals import documents

HEADING = re.compile(r'^(#{1,3})\s+(.+)$')
BULLET = re.compile(r'^[-*•]\s+(.+)$')
ORDERED = re.compile(r'^\d{1,3}[.)]\s+(.+)$')
INLINE = re.compile(r'\*\*(?=\S)(.+?)(?<=\S)\*\*|(?<![*\w])\*(?=[^\s*])(.+?)(?<=[^\s*])\*(?![*\w])')


def inline(text):
    """Split one line into text nodes with bold/italic marks."""
    nodes, position = [], 0
    for match in INLINE.finditer(text):
        if match.start() > position:
            nodes.append({'type': 'text', 'text': text[position:match.start()]})
        mark = 'bold' if match.group(1) is not None else 'italic'
        nodes.append({'type': 'text', 'text': match.group(1) or match.group(2), 'marks': [{'type': mark}]})
        position = match.end()
    if position < len(text):
        nodes.append({'type': 'text', 'text': text[position:]})
    return nodes


def lines_content(lines):
    content = []
    for index, line in enumerate(lines):
        if index:
            content.append({'type': 'hardBreak'})
        content.extend(inline(line))
    return content


def paragraph(lines):
    node = {'type': 'paragraph', 'attrs': {'visibility': 'public'}}
    content = lines_content(lines)
    if content:
        node['content'] = content
    return node


def to_doc(text):
    """Return a validated journal document for ``text`` (empty text gives an empty document)."""
    blocks, pending, items, kind = [], [], [], None

    def flush_paragraph():
        if pending:
            blocks.append(paragraph(pending))
            pending.clear()

    def flush_list():
        nonlocal kind
        if items:
            blocks.append({'type': kind, 'attrs': {'visibility': 'public'},
                           'content': [{'type': 'listItem', 'content': [paragraph([item])]} for item in items]})
            items.clear()
        kind = None

    for raw in str(text or '').replace('\r\n', '\n').replace('\r', '\n').split('\n'):
        line = raw.strip()
        if not line:
            flush_paragraph()
            flush_list()
            continue
        heading = HEADING.match(line)
        bullet = BULLET.match(line)
        ordered = None if bullet else ORDERED.match(line)
        if heading:
            flush_paragraph()
            flush_list()
            blocks.append({'type': 'heading', 'attrs': {'visibility': 'public', 'level': len(heading.group(1))},
                           'content': inline(heading.group(2).strip())})
        elif bullet or ordered:
            flush_paragraph()
            wanted = 'bulletList' if bullet else 'orderedList'
            if kind != wanted:
                flush_list()
                kind = wanted
            items.append((bullet or ordered).group(1).strip())
        else:
            flush_list()
            pending.append(line)
    flush_paragraph()
    flush_list()
    return documents.validate_document({'format': documents.DOC_FORMAT, 'version': documents.DOC_VERSION,
                                        'doc': {'type': 'doc', 'content': blocks}})


def inline_text(nodes):
    parts = []
    for node in nodes or []:
        kind = node.get('type')
        if kind == 'hardBreak':
            parts.append('\n')
        elif kind == 'gwResourceLink':
            parts.append('[linked document]')
        elif kind == 'text':
            value = node.get('text', '')
            marks = {mark.get('type') for mark in node.get('marks', [])}
            if 'bold' in marks:
                value = f'**{value}**'
            elif 'italic' in marks:
                value = f'*{value}*'
            parts.append(value)
    return ''.join(parts)


def block_text(node):
    kind = node.get('type')
    attrs = node.get('attrs') or {}
    if kind == 'paragraph':
        return inline_text(node.get('content'))
    if kind == 'heading':
        return '#' * attrs.get('level', 1) + ' ' + inline_text(node.get('content'))
    if kind in ('bulletList', 'orderedList'):
        rows = []
        for number, item in enumerate(node.get('content', []), 1):
            marker = '-' if kind == 'bulletList' else f'{number}.'
            body = ' '.join(filter(None, (block_text(child) for child in item.get('content', []))))
            rows.append(f'{marker} {body}')
        return '\n'.join(rows)
    if kind in ('blockquote', 'gwCallout'):
        title = attrs.get('title') if kind == 'gwCallout' else ''
        body = '\n'.join(filter(None, (block_text(child) for child in node.get('content', []))))
        return '\n'.join('> ' + line for line in ([title] if title else []) + body.split('\n'))
    if kind == 'horizontalRule':
        return '---'
    if kind == 'gwImage':
        return f'[image: {attrs.get("alt") or attrs.get("caption") or "untitled"}]'
    return ''


def to_text(document):
    """Render a journal document as the same plain-text subset ``to_doc`` reads."""
    clean = documents.validate_document(document)
    return '\n\n'.join(filter(None, (block_text(node) for node in clean['doc']['content'])))


def has_media(document):
    """Whether replacing this document from text would drop images or links."""
    found = []

    def walk(nodes):
        for node in nodes or []:
            if node.get('type') in ('gwImage', 'gwResourceLink'):
                found.append(node)
            walk(node.get('content'))
    walk(documents.validate_document(document)['doc']['content'])
    return bool(found)
