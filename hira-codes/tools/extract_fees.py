"""Extract HIRA fee workbooks. Use Python 3.10+ and xlrd 2.x for BIFF (.xls).

python extract_fees.py --root <archive-parent-or-행위-코드-folder> --out <index-folder>
"""
import argparse
import collections
import concurrent.futures
import datetime
import functools
import gzip
import hashlib
import html
import io
import itertools
import json
import os
import posixpath
from pathlib import Path
import re
import struct
import zipfile
import zlib
from xml.etree import ElementTree as ET


CACHE_VERSION = 3
SUPPORTED = {'.zip','.xls','.xlsx','.xlsm'}
MAX_MEMBER = 512 * 1024**2
MAX_EXPANDED = 3 * 1024**3
ROWS = re.compile(rb'<row\b[^>]*>(.*?)</row>', re.S)
CELLS = re.compile(rb'<c\b[^>]*?\br="([A-Z]+)\d+"([^>]*?)(?<!/)>(.*?)</c>', re.S)
VALUE = re.compile(rb'<v(?:\s[^>]*)?>([^<]*)</v>')
TEXT = re.compile(rb'<t(?:\s[^>]*)?>(.*?)</t>', re.S)
SI = re.compile(rb'<si(?:\s[^>]*)?>(.*?)</si>',re.S)
DATE = re.compile(r"(?<!\d)(\d{4}|\d{2})[.년/\-]\s*(\d{1,2})[.월/\-]\s*(\d{1,2})(?!\d)")
CODE = re.compile(r'[A-Za-z0-9]{3,12}\Z')
COLS = {bytes([65+i]): i for i in range(26)}
COLS.update({('A'+chr(65+i)).encode():26+i for i in range(26)})
CLEAN = re.compile(r'[\t\r\n]+')
HEADER = re.compile(r'[\s_()]')
SHARDS = 48


def jdump(o): return json.dumps(o,ensure_ascii=False,separators=(',', ':'))


@functools.lru_cache(maxsize=4096)
def iso(value):
    if not value: return ''
    if re.fullmatch(r'\d{8}',value):
        try: return datetime.datetime.strptime(value,'%Y%m%d').date().isoformat()
        except ValueError: return ''
    m=DATE.search(value)
    if m:
        y,m,d=map(int,m.groups())
        try:return datetime.date(y+2000 if y<60 else (y+1900 if y<100 else y),m,d).isoformat()
        except ValueError: return ''
    if re.fullmatch(r'\d{5}(?:\.0+)?',value) and 26000<=float(value)<70000:
        return (datetime.date(1899,12,30)+datetime.timedelta(days=int(float(value)))).isoformat()
    return ''


def xmltext(data):
    val=data.decode('utf-8')
    return CLEAN.sub(' ',html.unescape(val) if '&' in val else val).strip()


def shared(z):
    if 'xl/sharedStrings.xml' not in z.namelist(): return []
    return [xmltext(b''.join(TEXT.findall(s))) for s in SI.findall(z.read('xl/sharedStrings.xml'))]


def sheets(z):
    xml=ET.fromstring(z.read('xl/workbook.xml'))
    rel={x.get('Id'):x.get('Target') for x in ET.fromstring(z.read('xl/_rels/workbook.xml.rels'))}
    for s in xml.findall('.//{*}sheet'):
        sid=next(v for k,v in s.items() if k.endswith('}id'))
        t=rel[sid]
        yield s.get('name'),t.lstrip('/') if t.startswith('/') else posixpath.normpath('xl/'+t)


def streamrows(z,t,ss):
    with z.open(t) as f:
        carry=b''
        while block:=f.read(1024*1024):
            whole=carry+block
            end=whole.rfind(b'</row>')
            if end<0:
                carry=whole
                continue
            end+=6
            carry=whole[end:]
            for m in ROWS.finditer(whole,0,end):
                row=['']*52
                for col,attrs,body in CELLS.findall(m.group(1)):
                    if col not in COLS: continue
                    v=VALUE.search(body)
                    if v:
                        raw=v.group(1)
                        row[COLS[col]]=ss[int(raw)] if b't="s"' in attrs else xmltext(raw)
                    elif b'inlineStr' in attrs:
                        row[COLS[col]]=xmltext(b''.join(TEXT.findall(body)))
                yield row


def open_book(p):
    try: return zipfile.ZipFile(p)
    except zipfile.BadZipFile:
        # Some downloads have intact ZIP members but a truncated central directory.
        # Accept only decompressed entries with verified CRC and advertised length.
        if isinstance(p,Path):
            if p.stat().st_size>MAX_MEMBER:raise ValueError('손상 ZIP 복구 크기 한도 초과')
            raw=p.read_bytes()
        else:raw=p.getvalue()
        handle=io.BytesIO()
        written=0
        with zipfile.ZipFile(handle,'w') as rebuilt:
            at=0
            while raw[at:at+4]==b'PK\x03\x04':
                _,_,flags,method,_,_,crc,n,size,nlen,elen=struct.unpack_from('<IHHHHHIIIHH',raw,at)
                if flags&9 or method not in (0,8): break
                if size>MAX_MEMBER or written+size>MAX_MEMBER: raise ValueError('손상 ZIP 복구 크기 한도 초과')
                name=raw[at+30:at+30+nlen].decode('utf-8')
                at+=30+nlen+elen
                data=raw[at:at+n]
                if len(data)!=n:break
                at+=n
                try:plain=zlib.decompressobj(-15).decompress(data,size+1) if method==8 else data
                except zlib.error: break
                if len(plain)!=size or zlib.crc32(plain)!=crc: break
                rebuilt.writestr(name,plain)
                written+=size
        if not written:raise ValueError('유효한 ZIP 항목 없음')
        handle.seek(0)
        archive=zipfile.ZipFile(handle)
        archive.recovered=True
        return archive


def manifest(root):
    posts={}; files={}; listing=next(root.glob('*manifest*.xlsx'),None)
    if not listing:return posts,files
    with open_book(listing) as z:
        ss=shared(z)
        for n,t in sheets(z):
            for r in streamrows(z,t,ss):
                if r[0]!='행위': continue
                if n=='posts':posts[r[9]]=r[8]
                if n=='files_on_box':files[r[2]]=(r[1],r[5])
    return posts,files


def sheet_type(name):
    if '삭제' in name: return '삭제'
    if '정정' in name or '수정' in name: return '정정'
    if '신설' in name or '신규' in name: return '신설'
    if '변경' in name or '연장' in name: return '변경'
    if '전체' in name: return '목록 수록'
    return '자료 수록'


def parse_sheet(rows,sname,sourcedate,source_id,outputs):
    header={}
    for row in itertools.islice(rows,30):
        h={HEADER.sub('',v):i for i,v in enumerate(row) if v}
        if any(k in h for k in ['수가코드','EDI코드','수가코드번호','코드']):
            header=h;break
    if not header: return {'rows':0,'result':'코드 표 없음'}
    pick=lambda *keys: next((header[k] for k in keys if k in header),51)
    ci=pick('수가코드','EDI코드','수가코드번호','코드')
    ni=pick('한글명','수가명칭','행위명','수가명','한글명칭','명칭')
    di=pick('적용일자','적용시작일자','적용시작일','적용일','시행일자','시행일')
    d_end=pick('삭제일자','삭제일','종료일자','적용종료일')
    cl=pick('분류번호'); ch=pick('장구분'); sec=pick('절구분'); sub=pick('세분류')
    basis=pick('산정명칭','산정명'); note=pick('비고'); ref=pick('관련근거'); op=pick('수술여부')
    prices=[(n,i) for n,i in header.items() if '단가' in n or n=='요양·정신병원' or (n=='금액' and '약국' in sname)]
    score=pick('상대가치점수')
    copay=[(n,i) for n,i in header.items() if '본인부담' in n or '중복인정' in n]
    et=sheet_type(sname)
    spec=next((x for x in ['비급여','100대100','급여'] if x in sname),'')
    exam_allowed='한방' not in sname and '약국' not in sname
    sheet_date=iso(sname) if et=='삭제' else ''
    nrows=0; missing=0; bad=0
    for row in rows:
        code=row[ci].strip().upper()
        if not CODE.fullmatch(code):
            if code and code!='수가코드':bad+=1
            continue
        name=row[ni]
        if not name and et!='삭제':
            bad+=1;continue
        dt=iso(row[di]);fallback=False
        if et=='삭제':
            dt=sheet_date or iso(row[d_end]) or sourcedate
            fallback=not (sheet_date or iso(row[d_end]))
        elif not dt:
            dt=sourcedate;fallback=True
        if not dt:missing+=1;continue
        if et=='삭제' and row[d_end] and not sheet_date and '종료' in ''.join(k for k,i in header.items() if i==d_end): 
            # End date is inclusive. Keep the source date as an explicitly labeled end.
            label='적용 종료'
        else: label=et
        kind='검사' if exam_allowed and row[ch].strip() in ('02','2','검사료','제2장 검사료') else '행위'
        qualifiers=row[basis]
        if qualifiers and qualifiers not in name:name=f'{name} / {qualifiers}'
        price=' · '.join([f'{n} {row[i]}원' for n,i in prices if row[i] not in ('','0','0.0')]+([f'상대가치 {row[score]}점'] if row[score] else []))
        detail=' · '.join(filter(None, [spec,'시범사업' if '시범' in sname else '',f'분류번호 {row[cl]}' if row[cl] else '',f'장 {row[ch]}' if row[ch] else '',f'절 {row[sec]}' if row[sec] else '',row[sub], '수술' if row[op] in ('1','Y') else '',*(n for n,i in copay if row[i]=='Y'),row[note],row[ref],'자료 기준일' if fallback else '']))
        bucket=zlib.crc32(code.encode())%SHARDS
        print('\t'.join([code,dt,label,name,price,detail,str(source_id),kind]),file=outputs[bucket])
        nrows+=1
    return {'rows':nrows,'missing_date':missing,'noncode_or_unnamed':bad,'result':'parsed'}


def legacy_sheets(data):
    try:import xlrd
    except ImportError as exc:raise RuntimeError('구형 XLS에는 xlrd 2.x 필요') from exc
    options={'filename':str(data)} if isinstance(data,Path) else {'file_contents':data.getvalue()}
    book=xlrd.open_workbook(**options,on_demand=True,formatting_info=True,logfile=io.StringIO())
    def rows(sheet):
        for ri in range(sheet.nrows):
            row=['']*52
            for ci,cell in enumerate(sheet.row(ri)[:52]):
                value=cell.value
                if cell.ctype==xlrd.XL_CELL_DATE:
                    value=xlrd.xldate_as_datetime(value,book.datemode).date().isoformat()
                elif cell.ctype==xlrd.XL_CELL_NUMBER and value.is_integer():
                    value=str(int(value))
                    xf=book.xf_list[cell.xf_index]
                    fmt=book.format_map.get(xf.format_key)
                    if fmt and re.fullmatch(r'0{2,15}',fmt.format_str):value=value.zfill(len(fmt.format_str))
                row[ci]=CLEAN.sub(' ',str(value)).strip()
            yield row
    try:
        for i,name in enumerate(book.sheet_names()):
            yield name,rows(book.sheet_by_index(i))
            book.unload_sheet(i)
    finally:book.release_resources()


def zipname(member):
    if not member.flag_bits&0x800:
        try:return member.filename.encode('cp437').decode('cp949')
        except UnicodeError:pass
    return member.filename


def walk_books(data,label,issues,visit,depth=0,budget=None):
    """Read in place. Archive filenames never enter the output filesystem."""
    if budget is None:budget=[0,0]
    if Path(label).suffix.lower() not in SUPPORTED:
        issues.append([label,'지원하지 않는 첨부 형식']);return
    if depth>4:raise ValueError('중첩 ZIP 깊이 한도 초과')
    if isinstance(data,Path):
        with data.open('rb') as raw:sig=raw.read(8)
    else:sig=data.getbuffer()[:8].tobytes()
    if sig.startswith(b'PK'):
        with open_book(data) as archive:
            if getattr(archive,'recovered',False):issues.append([label,'ZIP 중앙 목록 손상, CRC 검증된 항목 복구'])
            members=archive.infolist()
            budget[1]+=len(members)
            if budget[1]>50000:raise ValueError('ZIP 항목 수 한도 초과')
            if any(m.file_size>MAX_MEMBER for m in members):raise ValueError('ZIP 단일 항목 크기 한도 초과')
            budget[0]+=sum(m.file_size for m in members)
            if budget[0]>MAX_EXPANDED:raise ValueError('ZIP 누적 해제 크기 한도 초과')
            if 'xl/workbook.xml' in archive.namelist():
                ss=shared(archive)
                for name,path in sheets(archive):visit(label,name,streamrows(archive,path,ss))
            else:
                if not any(not m.is_dir() for m in members):issues.append([label,'첨부가 없는 ZIP'])
                for m in members:
                    if m.is_dir():continue
                    member=label+' > '+zipname(m)
                    if Path(member).suffix.lower() not in SUPPORTED:
                        issues.append([member,'지원하지 않는 첨부 형식']);continue
                    try:
                        with io.BytesIO(archive.read(m)) as nested:
                            walk_books(nested,member,issues,visit,depth+1,budget)
                    except Exception as exc:issues.append([member,type(exc).__name__+': '+str(exc)])
    elif sig.startswith((b'\xd0\xcf\x11\xe0',b'\x09\x00',b'\x09\x02',b'\x09\x04',b'\x09\x08')):
        for name,rows in legacy_sheets(data):visit(label,name,rows)
    else:issues.append([label,'Excel 또는 ZIP 형식을 식별할 수 없음'])


def parse_file(job):
    p,idx,srcdate,url,cache,relative=job
    # A corrected workbook can keep its original filename and byte count.
    stamp=p.stat()
    signature=jdump([CACHE_VERSION,relative,stamp.st_size,stamp.st_mtime_ns,srcdate,url])
    dest=cache/(str(idx)+'-'+hashlib.sha1(signature.encode()).hexdigest()[:12])
    dest.mkdir(exist_ok=True,parents=True)
    done=dest/'done.json'
    if done.exists(): return dest,json.loads(done.read_text(encoding='utf-8'))
    sources={}; counts={}; issues=[];failed=False
    class Out(dict):
        def __missing__(self,k):
            f=gzip.open(dest/(str(k)+'.tsv.gz'),'wt',encoding='utf-8',compresslevel=1,newline='\n')
            self[k]=f;return f
    out=Out()
    sequence=itertools.count(idx << 32)
    def visit(label,name,rows):
        nonlocal failed
        if name.strip() in ('반영내역','수가반영내역'):return
        key=name if label==relative else label+' / '+name
        if key in counts:key+=' #'+str(len(counts)+1)
        sid=next(sequence)
        try:
            counts[key]=parse_sheet(rows,name,srcdate,sid,out)
            if counts[key]['rows']:sources[sid]=[label,name,url]
        except Exception as exc:
            failed=True
            counts[key]={'result':type(exc).__name__+': '+str(exc),'rows':0}
            issues.append([key,'시트 판독 오류'])
    try:
        walk_books(p,relative,issues,visit)
    except Exception as e:
        failed=True
        issues.append([relative,type(e).__name__+': '+str(e)])
    finally:
        for f in out.values(): f.close()
    if not counts and not issues:issues.append([relative,'자료 시트 없음'])
    result={'name':relative,'asof':srcdate,'sources':sources,'sheets':counts,'issues':issues,'buckets':list(out)}
    if not issues and not failed:done.write_text(jdump(result),encoding='utf-8')
    return dest,result


def compact(items):
    # Identical row repeated in different full masters is a single observation.
    by_value={}
    for date,label,name,price,details,source,kind in items:
        key=(date,name,price,details)
        bucket=by_value.setdefault(key,{})
        bucket.setdefault(label,(source,kind))
    events=[];is_exam=False
    for (date,name,price,details),labels in by_value.items():
        if len(labels)>1:
            for neutral in ('목록 수록','자료 수록'):
                if len(labels)>1:labels.pop(neutral,None)
        for label,(source,kind) in labels.items():
            events.append([date,label,name,price,details,source])
            is_exam|=kind=='검사'
    events.sort(key=lambda x:(x[0],x[5],x[1]))
    previous=None
    for e in events:
        value=tuple(e[2:5])
        if e[1] in ('목록 수록','자료 수록') and previous and previous[0]<e[0] and value!=previous[1]:
            e[1]='자료 간 변경'
        if e[1] not in ('삭제','적용 종료'):previous=(e[0],value)
        else:previous=None
    return next((e[2] for e in reversed(events) if e[2]),''),'검사' if is_exam else '행위',events


def combine(parsed,output):
    catalog=[];mapping={}; kinds=collections.Counter(); labels=collections.Counter()
    for dest,info in parsed:
        for sid,data in info['sources'].items():
            mapping[int(sid)]=len(catalog);catalog.append(data)
    (output/'fee-sources.json').write_text(jdump(catalog),encoding='utf-8')
    with gzip.open(output/'fees.jsonl.gz.tmp','wt',encoding='utf-8',compresslevel=5,newline='\n') as target:
        for bucket in range(SHARDS):
            codes=collections.defaultdict(set)
            for dest,info in parsed:
                path=dest/(str(bucket)+'.tsv.gz')
                if bucket not in info['buckets']:continue
                with gzip.open(path,'rt',encoding='utf-8') as f:
                    for ln in f:
                        code,date,label,name,price,details,sid,kind=ln.rstrip('\r\n').split('\t')
                        source_id=int(sid)
                        if source_id in mapping:
                            codes[code].add((date,label,name,price,details,mapping[source_id],kind))
            for code,items in sorted(codes.items()):
                name,kind,events=compact(sorted(items,key=lambda x:x[5]))
                kinds[kind]+=1;labels.update(e[1] for e in events)
                print(jdump(dict(code=code,name=name or code,kind=kind,events=events)),file=target)
    os.replace(output/'fees.jsonl.gz.tmp',output/'fees.jsonl.gz')
    summary={'codes':kinds,'events':labels,'files':[i for _,i in parsed]}
    (output/'fee-audit.json').write_text(jdump(summary),encoding='utf-8')
    print('완료',dict(kinds),dict(labels),flush=True)


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--root',type=Path,required=True,help='행위 코드 폴더 또는 그 상위 수집 폴더')
    ap.add_argument('--out',type=Path,default=Path('fee-index'),help='검색 색인 및 cache 출력 폴더')
    ap.add_argument('--workers',type=int,default=4)
    ap.add_argument('--subset',action='store_true',help='Extract small workbooks only.')
    args=ap.parse_args()
    folder=args.root if args.root.name=='행위 코드' else args.root/'행위 코드'
    if not folder.is_dir():ap.error(f'행위 코드 폴더 없음: {folder}')
    output=args.out.resolve()
    if output==folder.resolve():ap.error('원본 폴더와 출력 폴더를 구분하십시오')
    posts,manifestfiles=manifest(folder.parent)
    jobs=[]
    nested_output=output.is_relative_to(folder.resolve())
    files=(p for p in folder.rglob('*') if p.is_file() and not (nested_output and p.resolve().is_relative_to(output)))
    for idx,p in enumerate(sorted(files)):
        if args.subset and p.stat().st_size>5000000:continue
        prefix=re.match(r'(\d{4}-\d\d-\d\d)_(\d+)_',p.name)
        if prefix:date,pid=prefix.groups()
        else:date,pid=manifestfiles.get(p.name,(iso(p.name),''))
        url=posts.get(pid,'')
        if not url and pid.isdecimal():
            url='https://www.hira.or.kr/rc/drug/insuadtcrtr/bbsView.do?pgmid=HIRAA030069000400&brdScnBltNo=4&brdBltNo='+pid
        jobs.append((p,idx,date,url,output/'cache',p.relative_to(folder).as_posix()))
    parsed=[]
    with concurrent.futures.ProcessPoolExecutor(args.workers) as pool:
        running={pool.submit(parse_file,j):j for j in sorted(jobs,key=lambda j:j[0].stat().st_size,reverse=True)}
        for f in concurrent.futures.as_completed(running):
            dest,info=f.result();parsed.append((dest,info));print(len(parsed),len(jobs),info['name'][:45],sum(n['rows'] for n in info['sheets'].values()),flush=True)
    parsed.sort(key=lambda x:(x[1]['asof'],x[1]['name']))
    args.out.mkdir(parents=True,exist_ok=True)
    combine(parsed,args.out)
if __name__=='__main__':main()
