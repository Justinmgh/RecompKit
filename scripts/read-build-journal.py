#!/usr/bin/env python3
"""Read a RecompKit append-only stage journal without resuming compiler state."""
import argparse
import json
from pathlib import Path

MAX_RECORD_BYTES=64*1024
MAX_RECORDS=1_000_000

def reject_constant(value):
    raise ValueError(f'non-finite number in journal: {value}')

def read_journal(path):
    steps=[]
    counters={}
    incomplete=False
    with Path(path).open('rb') as f:
        for count,line in enumerate(iter(lambda: f.readline(MAX_RECORD_BYTES+1),b'')):
            if len(line)>MAX_RECORD_BYTES:
                raise ValueError('journal record too long')
            if count>=MAX_RECORDS:
                raise ValueError('too many journal records')
            if not line.endswith(b'\n'):
                incomplete=True
                break
            try:
                record=json.loads(line,parse_constant=reject_constant)
            except RecursionError:
                raise ValueError('journal record nested too deeply') from None
            if not isinstance(record,dict):
                raise ValueError('invalid journal record')
            event,index,step=record.get('event'),record.get('step_index'),record.get('step')
            if type(index) is not int or not isinstance(step,dict) or not isinstance(step.get('name'),str):
                raise ValueError('invalid stage record')
            if event=='start' and index==len(steps) and (not steps or steps[-1]['status']!='running') and step.get('status')=='running':
                steps.append(step)
            elif event=='finish' and index==len(steps)-1 and index>=0 and steps[-1]['status']=='running' and step.get('name')==steps[-1]['name'] and step.get('status') in ('passed','failed'):
                steps[-1]=step
            else:
                raise ValueError('unexpected stage sequence')
            counters=record.get('counters',{})
            if not isinstance(counters,dict):
                raise ValueError('invalid counters')
    return dict(steps=steps,counters=counters,discarded_partial_tail=incomplete,
                completed_stages=sum(s['status']!='running' for s in steps),
                last_stage=steps[-1] if steps else None)

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('journal',type=Path)
    args=parser.parse_args()
    try:
        print(json.dumps(read_journal(args.journal),indent=2))
    except (ValueError,OSError) as exc:
        parser.exit(2,f'Journal rejected: {exc}\n')
