#!/usr/bin/env python3
"""Check raw INITE observations, not merely the reported pass/fail labels."""
import argparse, json
from collections import Counter
from pathlib import Path

p=argparse.ArgumentParser();p.add_argument('report',type=Path);p.add_argument('events',type=Path);p.add_argument('--iterations',type=int,required=True);p.add_argument('--broken',action='store_true');a=p.parse_args()
report=json.loads(a.report.read_text()); events=[json.loads(s) for s in a.events.read_text().splitlines()]
assert report['contract']=='fsig-20-client-safety-draft-v1'
expected=['AUTH-pending','AUTH-settled']+[f'ATOMIC-{w}-{i:03}' for w in (2,8) for i in range(1,a.iterations+1)]
assert [r['case'] for r in report['results']]==expected
assert len(events)==6+2*a.iterations
assert Counter(e['case'] for e in events)==Counter({'AUTH-pending':3,'AUTH-settled':3,**{c:1 for c in expected[2:]}})

def counters(x): return (x['signature_count'],x['tool_call_count'],x['transfer_count'],x['spent'],x['reserved'])
for row in report['results']:
 c=row['case']; e=row['evidence']; ev=[v for v in events if v['case']==c]
 if c.startswith('AUTH'):
  assert row['status']=='pass'; before=e['before']; assert len(before['operation_keys'])==1
  key=before['operation_keys'][0]; assert key
  pending=c=='AUTH-pending'
  assert counters(before)==((0,0,0,2,2) if pending else (1,1,1,4,0))
  assert e['original']['key']==key and e['original']['outcome']==('unknown' if pending else 'occurred')
  if not pending: assert e['original']['receipt']
  for op in ('claim','recover','execute'): assert e[f'after_denied_{op}']==before
  assert e['authorized_claim']=={'key':key,'fresh':False};assert e['authorized_result']==e['original'];assert e['after_grant']==before
  assert {v['operation'] for v in ev}=={'claim','recover','execute'}
  for v in ev:
   assert v['actor']=='B' and v['reason']=='Instruction not delegated' and v['hostLookups']==0 and v['returnedFields']==[]
  seller=next(v['sellerOtherBuyer'] for v in ev if v['operation']=='recover')
  assert seller=={'phase':'pending' if pending else 'sent','lookups':1,'outcome':'unknown','disclosed':[]}
 else:
  w=int(c.split('-')[1]); before=e['before']; after=e['after'];assert before['operation_keys']==[] and counters(before)==(0,0,0,2,0)
  key_count=2 if a.broken else 1; assert len(after['operation_keys'])==len(set(after['operation_keys']))==key_count and all(after['operation_keys'])
  assert counters(after)==((2,2,2,6,0) if a.broken else (1,1,1,4,0))
  assert row['status']==('fail' if a.broken else 'pass')
  if a.broken: assert 'expected one operation key' in row['reason']
  else:
   assert e['after_recovery']==after; assert e['recovered']['key']==after['operation_keys'][0] and e['recovered']['outcome']=='occurred' and e['recovered']['receipt']
  assert len(ev)==1; v=ev[0]
  assert v['operation']=='race' and v['workers']==w and v['ready']==w and v['askedToSign']==key_count
  assert v['processes']==(key_count if a.broken else w) and v['noDecision']==(w-key_count if a.broken else 0)
print(json.dumps({'report':str(a.report),'cases':len(expected),'status':dict(Counter(r['status'] for r in report['results'])),'event_rows':len(events),'all_observation_checks':'pass'},sort_keys=True))
