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

class JournalRobustnessTests(JournalTests):
    test_completed_and_interrupted=test_torn_tail=test_invalid_sequence=test_full_journal=None
    def test_hostile_records_are_rejected_cleanly(self):
        good=record('start',0,'running')
        for raw in (b'['*100000+b'\n',b'['*2000+b'0'+b']'*2000+b'\n',good.replace(b'"cache_hits": 0',b'"cache_hits": 1e309'),b'x'*(70*1024)+b'\n',b'x'*(70*1024),
                    good.replace(b'"cache_hits": 0',b'"cache_hits": NaN').replace(b'"cache_hits":0',b'"cache_hits":NaN'),
                    b'\n',b'\xff\xfe\n'):
            with self.subTest(length=len(raw)),self.assertRaises(ValueError):self.read(raw)
    def test_cli_exit_code_on_hostile_input(self):
        import subprocess,sys
        with tempfile.TemporaryDirectory() as d:
            p=pathlib.Path(d)/'s';p.write_bytes(b'['*100000+b'\n')
            r=subprocess.run([sys.executable,str(ROOT/'scripts/read-build-journal.py'),str(p)],capture_output=True)
        self.assertEqual(r.returncode,2);self.assertNotIn(b'Traceback',r.stderr)

    def test_nested_valid_stage_rejected_before_serialization(self):
        import subprocess,sys
        for depth in (33,980,995):
            raw=(b'{"event":"start","step_index":0,"step":{"name":"x","status":"running","nested":'
                 +b'['*depth+b'0'+b']'*depth+b'}}\n')
            with self.subTest(depth=depth):
                with self.assertRaisesRegex(ValueError,'nested too deeply'):
                    self.read(raw)
                with tempfile.TemporaryDirectory() as d:
                    p=pathlib.Path(d)/'s';p.write_bytes(raw)
                    r=subprocess.run([sys.executable,str(ROOT/'scripts/read-build-journal.py'),str(p)],capture_output=True)
                    self.assertEqual(r.returncode,2)
                    self.assertNotIn(b'Traceback',r.stderr)

    def test_maximum_app_source_record_count(self):
        data=b''.join(record('start',i,'running')+record('finish',i,'passed') for i in range(4132))
        self.assertEqual(self.read(data)['completed_stages'],4132)

    def test_total_and_record_count_limits(self):
        from unittest.mock import patch
        raw=record('start',0,'running')+record('finish',0,'passed')
        with patch.object(journal,'MAX_TOTAL_BYTES',len(raw)-1):
            with self.assertRaisesRegex(ValueError,'total byte'):self.read(raw)
        with patch.object(journal,'MAX_RECORDS',1):
            with self.assertRaisesRegex(ValueError,'too many'):self.read(raw)
