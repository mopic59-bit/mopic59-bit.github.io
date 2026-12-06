"""Build an isolated delta from the explicitly labeled tabs of one HIRA workbook.

python extract_fee_changes.py changes.xlsx --notice 53242 --effective 2026-12-01 --through 2026-12-06 --out delta
"""
import argparse
from collections import Counter,defaultdict
from datetime import date
import gzip
import hashlib
import json
from pathlib import Path
import re
from tempfile import TemporaryFile
from urllib.parse import urlencode

import extract_fees as fees


def explicit_action(sheet):
    # Only the action in the tab's main title is evidence of an explicit event.
    # A '변경' occurrence inside a commentary/snapshot tab may describe the release.
    title=re.sub(r'[(（][^()（）]*[)）]','',sheet)
    if any(x in sheet for x in ('전체','반영내역','대비표','변경전','변경 전','현행')):return ''
    matches={action for token,action in [('신설','신설'),('신규','신설'),('변경','변경'),('정정','정정'),('삭제','삭제')] if token in title}
    if len(matches)!=1:return ''
    return matches.pop()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('workbook',type=Path)
    parser.add_argument('--name',help='Official attachment name if the local download was renamed')
    parser.add_argument('--notice',required=True,type=int)
    parser.add_argument('--effective',required=True,type=date.fromisoformat,help='Default effective date confirmed in the source notice')
    parser.add_argument('--from-date',type=date.fromisoformat,help='Earliest included date (default: --effective)')
    parser.add_argument('--through',type=date.fromisoformat,help='Latest included date (default: --effective)')
    parser.add_argument('--out',type=Path,required=True)
    args=parser.parse_args()
    start=(args.from_date or args.effective).isoformat()
    end=(args.through or args.effective).isoformat()
    if end<start:parser.error('--through precedes --from-date')
    if args.notice<=0:parser.error('--notice must be a positive HIRA notice number')
    args.out.mkdir(exist_ok=True,parents=True)
    label=args.name or args.workbook.name
    official='https://www.hira.or.kr/rc/drug/insuadtcrtr/bbsView.do?'+urlencode(
        dict(pgmid='HIRAA030069000400',brdScnBltNo=4,brdBltNo=args.notice))
    sources=[]; accepted=defaultdict(set);kinds=defaultdict(set)
    audits={}; issues=[]; totals=Counter()
    def visit(member,sheet,rows):
        key=member+' / '+sheet
        action=explicit_action(sheet)
        if not action:
            audits[key]={'status':'명시적 단일 변경 유형이 없는 시트'};return
        with TemporaryFile(mode='w+t',encoding='utf-8',newline='\n') as temp:
            # parse_sheet writes tab-separated rows to the selected code bucket.
            sinks=dict.fromkeys(range(fees.SHARDS),temp)
            parsed=fees.parse_sheet(rows,sheet,args.effective.isoformat(),0,sinks)
            if parsed['result']!='parsed' or parsed.get('missing_date') or parsed.get('noncode_or_unnamed'):
                issues.append([key,parsed])
            temp.seek(0)
            sid=len(sources)
            count=0;outside=0;duplicates=0
            for line in temp:
                code,d,parsed_action,name,price,detail,_,kind=line.rstrip('\r\n').split('\t')
                # Explicit inclusive end dates are distinct from deletion start dates.
                event_type='적용 종료' if parsed_action=='적용 종료' or (action=='삭제' and '까지' in sheet and fees.iso(sheet)) else action
                if not start<=d<=end:outside+=1;continue
                event=(d,event_type,name,price,detail,sid)
                if event in accepted[code]:duplicates+=1;continue
                accepted[code].add(event);kinds[code].add(kind);totals[event_type]+=1;count+=1
            if count:sources.append([member,sheet,official])
            audits[key]=dict(parsed,action=action,included=count,duplicates=duplicates,outside_period=outside)
    try:fees.walk_books(args.workbook,label,issues,visit)
    except Exception as exc:issues.append([label,type(exc).__name__+': '+str(exc)])
    with args.workbook.open('rb') as raw:
        digest=hashlib.sha256()
        for block in iter(lambda:raw.read(1048576),b''):digest.update(block)
    audit=dict(source=official,filename=label,sha256=digest.hexdigest(),effective=args.effective.isoformat(),
               start=start,end=end,codes=len(accepted),events=dict(totals),sheets=audits,issues=issues)
    (args.out/'fee-delta-audit.json').write_text(fees.jdump(audit),encoding='utf-8')
    if not accepted or issues:
        raise SystemExit('변경표 확인 필요. fee-delta-audit.json을 확인하십시오.')
    temp=args.out/'fees.jsonl.gz.tmp'
    with gzip.open(temp,'wt',encoding='utf-8',compresslevel=6,newline='\n') as f:
        for code,rows in sorted(accepted.items()):
            events=sorted(rows,key=lambda e:(e[0],e[-1],e[1:5]))
            name=next((e[2] for e in reversed(events) if e[2]),code)
            record=dict(code=code,kind='검사' if '검사' in kinds[code] else '행위',name=name,events=events)
            print(fees.jdump(record),file=f)
    temp.replace(args.out/'fees.jsonl.gz')
    (args.out/'fee-sources.json').write_text(fees.jdump(sources),encoding='utf-8')
    print(fees.jdump(dict(codes=len(accepted),events=totals,sources=len(sources),sha256=audit['sha256'])))


if __name__=='__main__':main()
