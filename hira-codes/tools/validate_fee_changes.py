"""Check an isolated delta and optionally compare its records with a prior full import."""
import argparse
from collections import Counter
import gzip
import json
from pathlib import Path
from extract_fee_changes import explicit_action


def stream(path):
    with gzip.open(path,'rt',encoding='utf-8') as f:
        for line in f:yield json.loads(line)


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('directory',type=Path)
    ap.add_argument('--against',type=Path,help='Optional full search index JSONL.GZ to cross-check')
    ap.add_argument('--probe',help='Require a particular code in this delta')
    args=ap.parse_args()
    audit=json.loads((args.directory/'fee-delta-audit.json').read_text(encoding='utf8'))
    src=json.loads((args.directory/'fee-sources.json').read_text(encoding='utf8'))
    seen={};counts=Counter()
    for item in stream(args.directory/'fees.jsonl.gz'):
        code=item['code']
        if code in seen or not item['events']:raise ValueError(f'Duplicate/empty code {code}')
        seen[code]=set()
        for d,label,name,price,detail,sid in item['events']:
            if not audit['start']<=d<=audit['end']:raise ValueError(f'Out-of-period {code} {d}')
            if not isinstance(sid,int) or not 0<=sid<len(src):raise ValueError('Unresolved source')
            _,sheet,url=src[sid]
            if url!=audit['source'] or not (label==explicit_action(sheet) or (label=='적용 종료' and explicit_action(sheet)=='삭제')):
                raise ValueError(f'Unexpected source or label for {code}')
            counts[label]+=1
            seen[code].add((d,label,name,price,detail))
    if audit['issues'] or counts!=audit['events'] or not counts or len(seen)!=audit['codes']:
        raise ValueError('Audit mismatch')
    if args.probe and args.probe not in seen:raise ValueError(f'Missing {args.probe}')
    if args.against:
        unmatched={}
        pending=set(seen)
        for item in stream(args.against):
            code=item['code']
            if code not in pending:continue
            pending.remove(code)
            rows={tuple(e[:5]) for e in item['events']}
            if seen[code]-rows:unmatched[code]=len(seen[code]-rows)
            if not pending:break
        if pending or unmatched:raise ValueError(f'Cross-check mismatch {len(pending)=} {list(unmatched.items())[:6]=}')
    print(f'검증 통과 코드 {len(seen):,}개, 이력 {sum(counts.values()):,}건, 출처 {len(src)}개')


if __name__=='__main__':main()
