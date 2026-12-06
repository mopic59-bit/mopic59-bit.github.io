"""Build the material index from official HIRA attachments on a Linux runner.

python tools/remote_material.py --register data/notices.bin --out build/material \
    [--links data/official-attachments.bin] [--quick] [--workers 3]
"""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import gzip
import hashlib
import io
import json
from pathlib import Path
import re
import tempfile
import time
import zipfile
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

import extract_materials as materials
import index_attachments as index

HOST='www.hira.or.kr'
SUFFIX=re.compile(r'\.(xlsx|xlsm|xlsb|xls|zip|csv)(?:\.|$)',re.I)
BIFF=(b'\x09\x00',b'\x09\x02',b'\x09\x04',b'\x09\x08')
QUICK_IDS=('47123','53233')
STATES={'확인','첨부 미표시'}

def read_packed(path):
    return json.loads(gzip.decompress(path.read_bytes()))

def atomic_json(path, data, compress=False):
    raw=json.dumps(data,ensure_ascii=False,separators=(',',':')).encode()
    out=path.with_suffix('.partial')
    out.write_bytes(gzip.compress(raw,mtime=0) if compress else raw)
    out.replace(path)

def is_hira(url):
    p=urlsplit(url)
    return p.scheme=='https' and p.hostname==HOST and p.port in (None,443) and p.username is None and p.password is None

class SameOrigin(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not is_hira(newurl):raise ValueError('심평원 이외 주소로 연결')
        return super().redirect_request(req,fp,code,msg,headers,newurl)

def lookup(n,links):
    key=n['category']+'/'+n['id']
    if not n['id'].isdigit() or not is_hira(n['url']):return key,[],'공식 주소 확인 필요'
    if parse_qs(urlsplit(n['url']).query).get('brdBltNo')!=[n['id']]:
        return key,[],'게시물 식별자 확인 필요'
    if key in links and links[key][0] in STATES:
        state,files=links[key]
        return key,files,state
    return index.inspect(n)

def candidates(items):
    seen=set()
    for name,icon,url in items:
        if url in seen:continue
        seen.add(url)
        exts=SUFFIX.findall(name)
        ext=exts[-1].lower() if exts else str(icon or '').lower()
        if ext in index.KINDS or ext in ('','etc','exe','unknown','file'):
            yield name,ext or 'etc',url

def bounded_name(name,ext):
    # Keep a short, readable Korean filename while respecting Linux byte component limits.
    s=re.sub(r'[\x00-\x1f<>:"/\\|?*]','_',name).strip(' .')
    if s.lower().endswith('.'+ext):s=s[:-(len(ext)+1)]
    return s.encode('utf8')[:156].decode('utf8','ignore').strip(' .')+'.'+ext

def identify(path,first,declared):
    if first.startswith(BIFF):return 'xls'
    if first.startswith(b'\xd0\xcf\x11\xe0'):
        from xlrd.compdoc import CompDoc
        compound=CompDoc(path.read_bytes(),logfile=io.StringIO())
        streams={entry.name for entry in compound.dirlist if entry.etype==2}
        if 'Workbook' in streams or 'Book' in streams:return 'xls'
        if 'FileHeader' in streams and (compound.get_named_stream('FileHeader') or b'').startswith(b'HWP Document File'):
            return 'hwp'
        return 'unknown-ole'
    if first.startswith((b'PK',b'MZ')) and zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as archive:
            names=set(archive.namelist())
            if 'xl/workbook.xml' in names:return 'xlsx'
            if 'xl/workbook.bin' in names:return 'xlsb'
            if 'word/document.xml' in names:return 'docx'
            if 'Contents/content.hpf' in names:return 'hwpx'
            return 'zip'
    if first.startswith(b'%PDF-'):return 'pdf'
    if first.startswith(b'MZ'):return 'non-archive-exe'
    if declared=='csv':return 'csv'
    return 'unknown'

def fetch(task):
    base,n,order,name,ext,url=task
    when=(n.get('effective') or n.get('posted') or '')[:10]
    record=dict(id=n['id'],reference=when,posted=n.get('posted',''),effective=n.get('effective',''),
                basis=n.get('basis',''),notice=n['url'],name=name,url=url,extension=ext)
    if not is_hira(url) or urlsplit(url).path!='/bbs/bbsCDownLoad.do':
        return {**record,'state':'공식 다운로드 주소 확인 필요'},None
    q=parse_qs(urlsplit(url).query)
    fields=('apndNo','apndBrdBltNo','apndBrdTyNo','apndBltNo')
    if not all(len(q.get(k,[]))==1 and q[k][0].isdigit() for k in fields):
        return {**record,'state':'첨부 식별자 확인 필요'},None
    if not re.fullmatch(r'\d{4}-\d\d-\d\d',when):
        return {**record,'state':'자료 날짜 확인 필요'},None
    path=base/(f'{when}_{n["id"]}_{order:03d}_'+bounded_name(name,ext))
    req=Request(url,headers={'User-Agent':'HIRA code history archive/1.0','Accept-Language':'ko','Referer':n['url']})
    for attempt in range(3):
        try:
            digest=hashlib.sha256();size=0
            with build_opener(SameOrigin()).open(req,timeout=60) as response,path.open('wb') as dest:
                if not is_hira(response.geturl()):raise ValueError('공식 호스트 확인 필요')
                first=response.read(512)
                if not first:raise ValueError('빈 응답')
                if first.lstrip().lower().startswith((b'<!doctype html',b'<html')):raise ValueError('첨부 대신 HTML 반환')
                dest.write(first);digest.update(first);size=len(first)
                for chunk in iter(lambda:response.read(1024*1024),b''):
                    dest.write(chunk);digest.update(chunk);size+=len(chunk)
            detected=identify(path,first,ext)
            record.update(detectedFormat=detected,bytes=size,sha256=digest.hexdigest())
            if detected not in index.KINDS:
                path.unlink()
                state='형식 확인 필요' if detected in ('unknown','unknown-ole') else '표 외 첨부'
                return {**record,'state':state},None
            if detected!=ext:
                corrected=path.with_suffix('.'+detected)
                path.rename(corrected);path=corrected
            record.update(state='다운로드 완료',filename=path.name)
            return record,path
        except Exception as exc:
            path.unlink(missing_ok=True)
            if isinstance(exc,ValueError) or isinstance(exc,HTTPError) and exc.code in (400,401,403,404,410) or attempt==2:
                return {**record,'state':'다운로드 실패','error':str(exc)[:160]},None
            time.sleep(2**attempt)

def run(args):
    notices=[n for n in read_packed(args.register) if n.get('category')=='치료재료']
    if not notices:raise ValueError('치료재료 원문 등록 목록이 비어 있습니다.')
    if args.quick:
        notices=[n for n in notices if n['id'] in QUICK_IDS]
        if {n['id'] for n in notices}!=set(QUICK_IDS):raise ValueError('빠른 구축에 필요한 두 원문 공고 미확인')
    links=read_packed(args.links) if args.links and args.links.is_file() else {}
    out=args.out;out.mkdir(parents=True,exist_ok=True)
    notice_rows=[];file_rows=[];flags=Counter()
    with tempfile.TemporaryDirectory(prefix='hira-material-') as tmp:
        base=Path(tmp);cache=base/'parsed';cache.mkdir();jobs=[]
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            lookups={pool.submit(lookup,n,links):n for n in notices}
            for done in as_completed(lookups):
                n=lookups[done]
                try:_,items,state=done.result()
                except Exception as exc:items=[];state=str(exc)[:140]
                matches=list(candidates(items))
                notice_rows.append(dict(id=n['id'],reference=n.get('effective') or n.get('posted'),url=n['url'],
                                        state=state,listed=len(items),candidates=len(matches)))
                for i,(name,ext,url) in enumerate(matches):
                    jobs.append((base,n,i,name,ext,url))
        downloaded=[];record_by_file={}
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            futures={pool.submit(fetch,j):j[1] for j in jobs}
            for num,f in enumerate(as_completed(futures),1):
                row,path=f.result();file_rows.append(row)
                if path is not None:
                    n=futures[f]
                    if row['detectedFormat'] in ('xlsb','csv'):
                        row['parse']='변환 필요';flags['unsupported']+=1
                    else:
                        # Every parser job receives the register metadata and official URL directly.
                        downloaded.append((str(path),str(cache),row['reference'],'title' if n.get('effective') else 'post',n['url']))
                        record_by_file[path.name]=row
                if num%100==0:print(f'치료재료 원문 확인 {num}/{len(jobs)}',flush=True)
        counts=Counter(r['state'] for r in file_rows);usable=set()
        with ProcessPoolExecutor(max_workers=args.workers) as pool:
            for result in pool.map(materials.work,sorted(downloaded),chunksize=1):
                meta=json.loads(Path(result).read_text('utf8'));row=record_by_file[meta['file']]
                row['recognizedRows']=meta['rows'];row['parse']='행 확인' if meta['rows'] else '코드·품명 행 미확인'
                if meta['errors']:row['parseErrors']=meta['errors']
                if meta['rows']:usable.add(row['id'])
        materials.aggregate(args,cache,len(jobs),downloaded)
        cover=json.loads((out/'material-coverage.json').read_text('utf8'))
        missing=sum(1 for r in notice_rows if r['state'] not in STATES)
        got=counts['다운로드 완료'];other=counts['표 외 첨부'];skipped=len(jobs)-got-other
        notes=[('공식 과거·최근 원문 2건으로 구축한 빠른 조회판입니다.' if args.quick else
                 f'등록된 치료재료 심평원 게시물 {len(notices):,}건을 대상으로 첨부를 확인했습니다.'),
               f'첨부 후보 {len(jobs):,}개에서 표·ZIP {got:,}개를 받았고, {cover["with_rows"]:,}개에서 코드·품명 행을 확인했습니다.']
        if other:notes.append(f'파일 본문에서 확인한 한글·PDF 등 표 외 첨부 {other:,}개를 구분했습니다.')
        if missing or skipped or flags['unsupported']:
            notes.append(f'게시물 확인 필요 {missing:,}건, 내려받기 미완료 {skipped:,}개, 형식 변환 필요 {flags["unsupported"]:,}개입니다.')
        if cover['quarantined_rows']:notes.append(f'날짜·금액 확인이 필요한 원본 행 {cover["quarantined_rows"]:,}건을 이력에서 제외했습니다.')
        ledger={'notices':sorted(notice_rows,key=lambda x:x['id']),'files':sorted(file_rows,key=lambda x:(x['id'],x['url']))}
        atomic_json(out/'remote-ledger.json.gz',ledger,True)
        status=dict(mode='quick' if args.quick else 'full',checkedAt=datetime.now(timezone.utc).isoformat(),
                    notices=len(notices),noticeFailures=missing,attachments=len(jobs),downloaded=got,nonTabular=other,parseable=cover['with_rows'],
                    sourceNotices=len(usable),codes=cover['records'],events=cover['events'],notes=notes)
        atomic_json(out/'remote-status.json',status)
        print(json.dumps(status,ensure_ascii=False),flush=True)
        if args.quick:
            for row in ledger['files']:
                print(json.dumps({k:row[k] for k in ('id','name','extension','detectedFormat','state','recognizedRows','error','parseErrors') if k in row},ensure_ascii=False),flush=True)
        if not cover['records'] or args.quick and usable!=set(QUICK_IDS):
            gaps=sorted(set(QUICK_IDS)-usable) if args.quick else []
            raise RuntimeError(f'공식 원문에서 코드 행 확인 실패. 해당 공고 {gaps}. remote-ledger.json.gz 참조')
        if args.quick:
            with gzip.open(out/'material.jsonl.gz','rt',encoding='utf8') as data:
                sample=next((json.loads(line) for line in data if '"code":"A0013001"' in line),None)
            if not sample or len({d[0][:4] for d in sample['events']})<2:
                raise RuntimeError('A0013001의 두 시점 원문 이력 확인 필요')

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--register',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    p.add_argument('--quick',action='store_true');p.add_argument('--links',type=Path)
    p.add_argument('--workers',type=int,choices=range(1,9),default=3)
    args=p.parse_args();args.output=args.out;run(args)
