"""Public stories (src/dflsite/stories.py): only the reader-facing fields, an opaque id, and lists that name only what is shown."""
import json
import os
import sys
import unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'src'))
from dflsite import stories as ST


def item(i, **kw):
    d = {'id': 'abc%03d' % i, 'outlet': 'div-central', 'kind': 'recap', 'season': 1, 'week': 3, 'headline': 'H%d' % i, 'text': 'T%d' % i, 'step': 'S001-W03-3sunM', 'horizon': 'S001-W03-0pre',
         'claims': [{'src': [{'gid': 'S001/reg:w03:g01', 'path': 'final.away', 't': 'box'}], 'text': 'X', 'tag': 'fact'}], 'subject': {'gid': 'S001/reg:w03:g01'}, 'words': 3}
    d.update(kw)
    return d


class Public(unittest.TestCase):
    def test_a_public_story_has_exactly_the_reader_fields_and_nothing_private(self):
        doc = ST.public_item(item(1))
        self.assertEqual(sorted(doc), sorted(ST.FIELDS))
        raw = ST.canonical(doc).decode()
        for private in ('claims', 'horizon', 'step', 'subject', 'S001/reg:w03:g01', 'words'):
            self.assertNotIn(private, raw)

    def test_a_story_without_a_field_an_unknown_kind_or_a_non_opaque_id_is_refused(self):
        with self.assertRaises(ST.StoryError):
            ST.public_item(item(1, headline=''))
        with self.assertRaises(ST.StoryError):
            ST.public_item(item(1, kind='rumor'))
        with self.assertRaises(ST.StoryError):
            ST.public_item(item(1, id='a/b'))

    def test_the_lists_hold_only_the_given_stories_in_a_fixed_order_and_a_week_without_one_has_no_file(self):
        shown = [ST.public_item(item(i, week=3 if i < 3 else 5, outlet='o%d' % (i % 2))) for i in (4, 1, 2, 3)]
        files = ST.lists(shown)
        self.assertEqual(sorted(files), ['stories/S001/W03.json', 'stories/S001/W05.json', 'stories/S001/index.json', 'stories/index.json'])
        self.assertEqual(files, ST.lists(list(reversed(shown))), 'the order stories were shown in does not change the lists')
        top = json.loads(files['stories/index.json'])
        self.assertEqual(top['seasons'], [{'season': 1, 'file': 'S001/index.json', 'count': 4}])
        self.assertEqual([w['week'] for w in json.loads(files['stories/S001/index.json'])['weeks']], [3, 5])
        self.assertFalse([p for p in files if 'W04' in p])

    def test_incremental_lists_equal_the_full_lists_and_touch_only_what_changed(self):
        docs = [ST.public_item(item(i, week=1 + i % 3, season=1 + i // 5)) for i in range(10)]
        inc, files = ST.Lists(), {}
        for k in range(0, 10, 3):
            changed = inc.add(docs[k:k + 3])
            files.update(changed)
        self.assertEqual(files, ST.lists(docs))
        again = inc.add([ST.public_item(item(99, week=2, season=2))])
        self.assertEqual(sorted(again), ['stories/S002/W02.json', 'stories/S002/index.json', 'stories/index.json'])

    def test_earlier_seasons_are_carried_in_the_top_index_without_being_listed_again(self):
        carried = [{'season': 1, 'file': 'S001/index.json', 'count': 40}]
        files = ST.lists([ST.public_item(item(1, season=2))], carried)
        self.assertEqual([e['season'] for e in json.loads(files['stories/index.json'])['seasons']], [1, 2])
        self.assertNotIn('stories/S001/index.json', files)


if __name__ == '__main__':
    unittest.main()
