"""Fetch official HIRA fee attachments, keeping downloaded workbooks only during import.

python remote_fees.py --register data/notices-....bin --out work/fee --quick
For a resumable historical run, keep --out and use optional --offset / --limit waves.
The index contains all completed attachments accumulated in that output directory.
"""
import argparse
from collections import Counter
from contextlib import closing
from datetime import date
import gzip
import hashlib
import itertools
import json
import os
from pathlib import Path
import re
import sqlite3
import struct
from tempfile import TemporaryDirectory
import time
import zipfile
from urllib.error import HTTPError
from urllib.parse import parse_qs,urlsplit
from urllib.request import HTTPRedirectHandler,Request,build_opener

import extract_fees as fees
from index_attachments import extract as extract_links

HOST='www.hira.or.kr'
QUICK=('53217','53242')
CROSS_LISTED={('약제','47126')}  # verified pharmacy service fee workbook, not a drug price list
TABLES={'xls','xlsx','xlsm','xlsb','zip'}
GENERIC={'','etc','file','attach','bin'}
PROBES=('C8031','X5061')


def official_url(url):
    u=urlsplit(url)
    if (u.scheme,u.hostname,u.port)!=('https',HOST,None) or u.username or u.password:
        raise ValueError('심평원 공식 HTTPS 주소 확인 필요')
    return url


class OfficialRedirect(HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        return super().redirect_request(req,fp,code,msg,headers,official_url(newurl))


OPENER=build_opener(OfficialRedirect())


def get(url,store=None,referer=None):
    headers={'User-Agent':'HIRA public fee archive/1.0','Accept-Language':'ko-KR,ko'}
    if referer:headers['Referer']=official_url(referer)
    for attempt in range(3):
        try:
            with OPENER.open(Request(official_url(url),headers=headers),timeout=75) as response:
                official_url(response.geturl())
                if store is None:
                    body=response.read(4_000_001)
                    if len(body)>4_000_000:raise ValueError('게시물 응답 크기 초과')
                    return body
                digest=hashlib.sha256();size=0
                with store.open('wb') as output:
                    for block in iter(lambda:response.read(1024*1024),b''):
                        size+=len(block)
                        if size>fees.MAX_MEMBER:raise ValueError('단일 첨부 크기 한도 초과')
                        digest.update(block);output.write(block)
                declared=response.headers.get('Content-Length')
                if not size or (declared and int(declared)!=size):raise OSError('첨부 다운로드 불완전')
                return digest.hexdigest(),size
        except (OSError,HTTPError) as exc:
            if attempt==2 or getattr(exc,'code',None) in (400,403,404):raise
            time.sleep(2**attempt)


def read_bin(p):
    return json.loads(gzip.decompress(p.read_bytes()))


def effective(notice):
    # The register separates an explicit title date from a posting date.
    value=notice.get('effective','')
    if notice.get('basis')!='title' or not re.fullmatch(r'\d{4}-\d\d-\d\d',value or ''):return ''
    return date.fromisoformat(value).isoformat()


def attachment_list(notice,links):
    official_url(notice['url'])
    cached=links.get(notice['category']+'/'+str(notice['id']),[])
    if len(cached)==2 and cached[0]=='확인' and cached[1]:return cached[1]
    if len(cached)==2 and cached[0]=='첨부 미표시':return []
    items,valid=extract_links(get(notice['url']))
    if not (items or valid):raise ValueError('게시물 상세 화면 식별 실패')
    return items


def init_db(conn):
    conn.executescript("""
    PRAGMA journal_mode=WAL;
    PRAGMA synchronous=NORMAL;
    PRAGMA temp_store=FILE;
    PRAGMA cache_size=-65536;
    CREATE TABLE IF NOT EXISTS imports(url TEXT PRIMARY KEY,bulletin TEXT,report TEXT);
    CREATE TABLE IF NOT EXISTS sources(id INTEGER PRIMARY KEY,name TEXT,sheet TEXT,url TEXT,UNIQUE(name,sheet,url));
    CREATE TABLE IF NOT EXISTS events(code TEXT,digest BLOB,date TEXT,label TEXT,name TEXT,price TEXT,detail TEXT,
        source INTEGER,kind TEXT,PRIMARY KEY(code,digest)) WITHOUT ROWID;
    CREATE TABLE IF NOT EXISTS observations(id TEXT PRIMARY KEY,report TEXT);
    """)


def add_workbook(conn,notice,name,url,path,sha,size,cache):
    parse_name=name
    if sniff(path)=='xlsb':
        # Stream BIFF12 cells. Some official .etc attachments are binary workbooks.
        try:
            import pyxlsb
            from openpyxl import Workbook
        except ImportError as exc:raise RuntimeError('XLSB 판독에는 pyxlsb 및 openpyxl 필요') from exc
        converted=path.with_name('converted.xlsx')
        normal=Workbook(write_only=True)
        with pyxlsb.open_workbook(str(path)) as original:
            for tab in original.sheets:
                with original.get_sheet(tab) as sheet:
                    ws=normal.create_sheet(tab)
                    for row in sheet.rows(sparse=True):
                        vals=[None]*52
                        for cell in row:
                            if 0<=cell.c<52:vals[cell.c]=cell.v
                        ws.append(vals)
        normal.save(converted);path=converted
        parse_name=name+'.xlsx'
    directory,info=fees.parse_file((path,0,effective(notice),notice['url'],cache,parse_name))
    mapped={}
    for sid,(label,sheet,article) in info['sources'].items():
        if label==parse_name:label=name
        conn.execute('INSERT OR IGNORE INTO sources(name,sheet,url) VALUES(?,?,?)',(label,sheet,article))
        mapped[int(sid)]=conn.execute('SELECT id FROM sources WHERE name=? AND sheet=? AND url=?',(label,sheet,article)).fetchone()[0]
    def records():
        for bucket in info['buckets']:
            with gzip.open(directory/f'{bucket}.tsv.gz','rt',encoding='utf-8') as f:
                for line in f:
                    code,d,action,n,price,detail,sid,kind=line.rstrip('\r\n').split('\t')
                    if int(sid) not in mapped:continue
                    # Keep source-attributed positive and negative events separate.
                    key=hashlib.blake2b('\t'.join((d,action,n,price,detail,kind)).encode(),digest_size=16).digest()
                    yield code,key,d,action,n,price,detail,mapped[int(sid)],kind
    conn.executemany('INSERT OR IGNORE INTO events VALUES(?,?,?,?,?,?,?,?,?)',records())
    used=info['sheets']
    report=dict(name=name,url=url,sha256=sha,bytes=size,rows=sum(s['rows'] for s in used.values()),
        sheets={k:v['rows'] for k,v in used.items() if v['rows']},
        issues=info.get('issues',[])+[[k,v] for k,v in used.items() if not v['rows'] or v.get('missing_date') or v.get('noncode_or_unnamed')])
    if report['rows']:
        conn.execute('INSERT INTO imports VALUES(?,?,?)',(url,str(notice['id']),fees.jdump(report)))
    return report


def verify_attachment(url,notice):
    u=urlsplit(official_url(url));q=parse_qs(u.query)
    if u.path!='/bbs/bbsCDownLoad.do' or q.get('apndBrdBltNo')!=[str(notice['id'])]:
        raise ValueError('공고 번호와 첨부 URL 불일치')


def sniff(path):
    with path.open('rb') as f:sig=f.read(12)
    if sig.startswith(b'PK'):
        with fees.open_book(path) as z:
            if 'xl/workbook.xml' in z.namelist():return 'xlsx'
            if 'xl/workbook.bin' in z.namelist():return 'xlsb'
            return 'zip'
    if sig.startswith(b'\xd0\xcf\x11\xe0'):
        with path.open('rb') as f:
            header=f.read(512)
            if len(header)==512:
                shift=struct.unpack_from('<H',header,30)[0]
                first=struct.unpack_from('<I',header,48)[0]
                if shift in (9,12) and (first+1)*(1<<shift)<path.stat().st_size:
                    f.seek((first+1)*(1<<shift));directory=f.read(1<<shift)
                    if any(s.encode('utf-16le') in directory for s in ('FileHeader','DocInfo','BodyText')):return 'hwp'
                    if 'WordDocument'.encode('utf-16le') in directory:return 'doc'
        return 'xls'
    if sig.startswith((b'\x09\x00',b'\x09\x02',b'\x09\x04',b'\x09\x08')):return 'xls'
    if sig.startswith(b'7z\xbc\xaf\x27\x1c'):return '7z'
    if sig.startswith(b'Rar!'):return 'rar'
    if sig.startswith(b'%PDF'):return 'pdf'
    return ''


def process(conn,notice,links,work):
    result=dict(id=str(notice['id']),registerCategory=notice['category'],posted=notice['posted'],effective=effective(notice),files=[],excluded=[],errors=[])
    try:items=attachment_list(notice,links)
    except Exception as exc:
        result['errors'].append(str(exc));return result
    for name,icon,url in items:
        ext=Path(name).suffix.lower().lstrip('.')
        if ext in ('pdf','hwp','hwpx','doc','docx'):
            result['excluded'].append([name,ext]);continue
        if ext not in TABLES:ext=icon.lower().lstrip('.')
        if ext not in TABLES|GENERIC:
            result['excluded'].append([name,icon]);continue
        try:
            verify_attachment(url,notice)
            previous=conn.execute('SELECT report FROM imports WHERE url=?',(url,)).fetchone()
            if previous:
                result['files'].append(json.loads(previous[0]));continue
            with TemporaryDirectory(dir=work) as folder:
                temp=Path(folder)
                path=temp/('attachment.'+ext)
                sha,size=get(url,path,notice['url'])
                kind=sniff(path)
                if kind not in TABLES:
                    result['excluded'].append([name,'파일 서명 '+(kind or '형식 미확인'),url,sha,size])
                    if kind not in ('pdf','hwp','doc'):result['errors'].append([name,'표 판독 형식 미확인: '+(kind or 'unknown')])
                    continue
                if Path(name).suffix.lower().lstrip('.') not in TABLES:
                    base=name[:-4] if name.lower().endswith('.etc') else name
                    name=base+'.'+kind
                with conn:report=add_workbook(conn,notice,name,url,path,sha,size,temp/'parsed')
                result['files'].append(report)
                if not report['rows']:result['errors'].append([name,'코드 행을 확인할 수 없음'])
        except Exception as exc:
            result['errors'].append([name,type(exc).__name__+': '+str(exc)])
    return result


def export(conn,out):
    lookup={};catalog=[]
    for sid,name,sheet,url in conn.execute('SELECT id,name,sheet,url FROM sources ORDER BY id'):
        lookup[sid]=len(catalog);catalog.append([name,sheet,url])
    seen=Counter();actions=Counter();minimum=None;maximum=None;probes={}
    rows=conn.execute('SELECT code,date,label,name,price,detail,source,kind FROM events ORDER BY code')
    with gzip.open(out/'fees.jsonl.gz.tmp','wt',encoding='utf8',compresslevel=4,newline='\n') as f:
        for code,records in itertools.groupby(rows,key=lambda r:r[0]):
            items=[(d,t,n,p,details,lookup[s],kind) for _,d,t,n,p,details,s,kind in records]
            name,kind,history=fees.compact(sorted(items,key=lambda r:(r[5],r[0],r[1:5])))
            dates=[e[0] for e in history];lo=min(dates);hi=max(dates)
            minimum=min(minimum,lo) if minimum else lo;maximum=max(maximum,hi) if maximum else hi
            actions.update(e[1] for e in history);seen[kind]+=1
            if code in PROBES:probes[code]=[kind,name]
            print(fees.jdump(dict(code=code,name=name or code,kind=kind,events=history)),file=f)
    (out/'fee-sources.tmp').write_text(fees.jdump(catalog),encoding='utf8')
    return dict(codes=sum(seen.values()),kinds=seen,events=sum(actions.values()),actions=actions,
                minDate=minimum,maxDate=maximum,probes=probes)


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--register',type=Path,required=True)
    ap.add_argument('--out',type=Path,required=True)
    ap.add_argument('--links',type=Path)
    ap.add_argument('--quick',action='store_true')
    ap.add_argument('--offset',type=int,default=0)
    ap.add_argument('--limit',type=int)
    args=ap.parse_args()
    if args.offset<0 or (args.limit is not None and args.limit<1):ap.error('Invalid --offset/--limit')
    if args.quick and (args.offset or args.limit):ap.error('Quick mode uses two pinned official releases')
    register=read_bin(args.register)
    notices=sorted((n for n in register if n['category']=='행위' or (n['category'],str(n['id'])) in CROSS_LISTED),
                   key=lambda n:(n['posted'],int(n['id'])))
    if len(notices)!=len({str(n['id']) for n in notices}):raise ValueError('공고 번호 중복')
    if args.quick:
        selected=[n for n in notices if n['id'] in QUICK]
        if {n['id'] for n in selected}!=set(QUICK):raise ValueError('11월·12월 공식 공고 등록 정보 없음')
    else:selected=notices[args.offset:args.offset+args.limit if args.limit is not None else None]
    links=read_bin(args.links) if args.links else {}
    out=args.out;out.mkdir(parents=True,exist_ok=True)
    state=out/('fee-quick.sqlite' if args.quick else 'fee-full.sqlite')
    with closing(sqlite3.connect(state)) as conn:
        init_db(conn)
        for i,n in enumerate(selected,1):
            report=process(conn,n,links,out)
            with conn:conn.execute('INSERT OR REPLACE INTO observations VALUES(?,?)',(report['id'],fees.jdump(report)))
            print(f"{i}/{len(selected)} {n['id']} 첨부 {len(report['files'])}개, 오류 {len(report['errors'])}개",flush=True)
        records=[json.loads(r[0]) for r in conn.execute('SELECT report FROM observations ORDER BY id')]
        status=export(conn,out)
        current=next((r for r in records if r['id']=='53242'),{})
        tabs=[s for f in current.get('files',[]) for s,k in f['sheets'].items() if k]
        master=any('전체' in s for s in tabs);delta=any(fees.sheet_type(s) in ('신설','변경','삭제','정정') for s in tabs if '전체' not in s)
        error_count=sum(len(r['errors']) for r in records)
        attached=[(r,f) for r in records for f in r['files'] if f['rows']]
        dates=[r['posted'] for r,f in attached if r['posted']]
        issue_count=sum(len(f['issues']) for r in records for f in r['files'])
        mode='2026년 11·12월 공식 자료' if args.quick else '공식 자료실 과거 수집분'
        notes=[f"행위·검사 {mode}. 공고 {len(records):,}건을 조회해 첨부파일 {len(attached):,}개에서 코드 {status['codes']:,}개와 이력 {status['events']:,}건을 색인했습니다."]
        if any(r['id']=='47126' for r,f in attached):
            notes.append("약제 자료실의 공고 47126호에는 약국 서비스 수가가 수록되어 행위 검색에 포함했습니다.")
        if dates:notes.append(f"색인된 원본 게시일은 {min(dates)}~{max(dates)}이며, 행에 기록된 적용일 또는 자료에 명시된 기준일은 {status['minDate']}~{status['maxDate']}입니다.")
        if current and not delta:notes.append("2026년 12월 1일 공고에서 신설·변경·삭제가 명시된 코드 행은 아직 확인되지 않았습니다.")
        if error_count or issue_count:notes.append(f'행위 첨부 조회·판독 오류 {error_count:,}건, 시트·행 확인 사항 {issue_count:,}건이 있습니다.')
        status.update(notes=notes,registerFeeNotices=len(notices),checkedNotices=len(records),importedFiles=len(attached),
            quick=args.quick,decemberMaster=master,decemberChanges=delta,noticeErrors=error_count,sheetIssues=issue_count)
        (out/'remote-status.json').write_text(fees.jdump(status),encoding='utf8')
        (out/'remote-fee-audit.json').write_text(fees.jdump(records),encoding='utf8')
        if not attached or not status['codes']:raise SystemExit('공식 행위 자료를 색인하지 못했습니다.')
        if args.quick and not(master and set(status['probes'])==set(PROBES)):
            raise SystemExit('12월 전체판 또는 검증 코드 미확인. remote-fee-audit.json 확인 필요')
        os.replace(out/'fee-sources.tmp',out/'fee-sources.json')
        os.replace(out/'fees.jsonl.gz.tmp',out/'fees.jsonl.gz')
        print(fees.jdump(status),flush=True)

if __name__=='__main__':main()
