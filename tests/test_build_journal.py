import importlib.util
import json
import pathlib
import tempfile
import unittest
ROOT=pathlib.Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('journal',ROOT/'scripts/read-build-journal.py')
journal=importlib.util.module_from_spec(spec);spec.loader.exec_module(journal)
def record(event,index,status,name='test'):
    return json.dumps(dict(event=event,step_index=index,step=dict(name=name,status=status),counters=dict(cache_hits=index))).encode()+b'\n'
class JournalTests(unittest.TestCase):
    def read(self,raw):
        with tempfile.TemporaryDirectory() as d:
            p=pathlib.Path(d)/'stages.ndjson';p.write_bytes(raw)
            return journal.read_journal(p)
    def test_completed_and_interrupted(self):
        r=self.read(record('start',0,'running')+record('finish',0,'passed')+record('start',1,'running'))
        self.assertEqual(r['completed_stages'],1)
        self.assertEqual(r['last_stage']['status'],'running')
    def test_torn_tail(self):
        r=self.read(record('start',0,'running')+b'{"event":')
        self.assertTrue(r['discarded_partial_tail'])
        self.assertEqual(r['completed_stages'],0)
    def test_invalid_sequence(self):
        for raw in (record('finish',0,'passed'),record('start',1,'running'),record('start',0,'running')+record('finish',0,'passed','wrong'),b'garbage\n'):
            with self.subTest(raw=raw),self.assertRaises(ValueError):self.read(raw)
    def test_full_journal(self):
        data=b''.join(record('start',i,'running')+record('finish',i,'passed') for i in range(2054))
        r=self.read(data)
        self.assertEqual(r['completed_stages'],2054)
        self.assertFalse(r['discarded_partial_tail'])
