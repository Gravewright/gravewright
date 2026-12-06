"""Plain text from agents becomes valid journal documents and reads back the same."""

from django.test import SimpleTestCase

from gravewright.assistant import richtext
from gravewright.journals import documents


class RichTextTests(SimpleTestCase):
    def test_supported_blocks_and_marks(self):
        doc = richtext.to_doc('## Clues\n\nFirst line\nsecond line\n\n1. Ask the *ferryman*\n2. Pay **him**\n\n- loose')
        self.assertEqual(doc['format'], documents.DOC_FORMAT)
        blocks = doc['doc']['content']
        self.assertEqual([block['type'] for block in blocks], ['heading', 'paragraph', 'orderedList', 'bulletList'])
        self.assertEqual(blocks[0]['attrs']['level'], 2)
        self.assertEqual(blocks[1]['content'][1], {'type': 'hardBreak'})
        item = blocks[2]['content'][0]['content'][0]['content']
        self.assertEqual(item[1], {'type': 'text', 'text': 'ferryman', 'marks': [{'type': 'italic'}]})
        self.assertEqual(doc, documents.validate_document(doc))

    def test_round_trip(self):
        source = '# Title\n\nA paragraph with **bold**.\nAnd a break.\n\n- one\n- two\n\n1. first\n2. second'
        self.assertEqual(richtext.to_text(richtext.to_doc(source)), source)

    def test_literal_text_stays_literal(self):
        for source in ('2 * 3 * 4', 'snake_case*value*', '**', 'a ** b', '#hashtag'):
            with self.subTest(source=source):
                self.assertEqual(richtext.to_text(richtext.to_doc(source)), source)
        self.assertEqual(richtext.to_doc('')['doc']['content'], [])
        self.assertEqual(richtext.to_doc(None)['doc']['content'], [])

    def test_media_detection(self):
        self.assertFalse(richtext.has_media(richtext.to_doc('Plain')))
        doc = richtext.to_doc('Plain')
        doc['doc']['content'].append({'type': 'gwImage', 'attrs': {'src': '/game/journal/asset/a1'}})
        self.assertTrue(richtext.has_media(doc))
        self.assertIn('[image: untitled]', richtext.to_text(doc))
