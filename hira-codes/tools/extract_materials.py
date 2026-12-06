"""Import the HIRA material reimbursement attachments and export source-linked code histories.

Dependencies: Python 3.10+, openpyxl (manifest), xlrd (legacy BIFF). The attachment tree is read-only.
Usage: python extract_materials.py <material-folder> --output <directory> [--fast] [--workers 4]
"""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from datetime import date, datetime, timedelta
from functools import lru_cache
import gzip
import hashlib
import html
import io
import json
import os
from pathlib import Path
import posixpath
import re
import sys
import zipfile
import xml.etree.ElementTree as ET

SPACE = re.compile(r'\s+')
ITEM = re.compile(r'[A-Z][A-Z0-9]{6,10}')
CALENDAR = re.compile(r'(?<!\d)((?:19|20)\d{2})[-./년\s]+(\d{1,2})[-./월\s]+(\d{1,2})(?!\d)')
NS = '{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
REL = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id'
ROW = re.compile(rb'<(?:\w+:)?row\b[^>]*>(.*?)</(?:\w+:)?row>', re.S)
CELL = re.compile(rb'<(?:\w+:)?c\b([^>]*?)(?<!/)>(.*?)</(?:\w+:)?c>', re.S)
REF = re.compile(rb'\br="([A-Z]+)\d+"')
TYPE = re.compile(rb'\bt="([^"]+)"')
VALUE = re.compile(rb'<(?:\w+:)?v(?:\s[^>]*)?>(.*?)</(?:\w+:)?v>', re.S)
TEXT = re.compile(rb'<(?:\w+:)?t(?:\s[^>]*)?>(.*?)</(?:\w+:)?t>', re.S)
STRING = re.compile(rb'<(?:\w+:)?si(?:\s[^>]*)?>(.*?)</(?:\w+:)?si>', re.S)

def dump(x):
    return json.dumps(x, ensure_ascii=False, separators=(',', ':'))

def tidy(x):
    if x is None: return ''
    if isinstance(x,float) and x.is_integer(): return str(int(x))
    return SPACE.sub(' ', str(x)).strip()

@lru_cache(maxsize=20000)
def iso(v, epoch=0):
    if not v: return ''
    v=tidy(v).strip("'").rstrip('.')
    try:
        if re.fullmatch(r'\d{8}(?:\.0+)?',v):
            d = datetime.strptime(v[:8],'%Y%m%d').date()
        elif v.replace('.0','').isdigit() and 30000<=float(v)<=70000:
            d = (date(1904,1,1) if epoch else date(1899,12,30)) + timedelta(days=int(float(v)))
        else:
            m = CALENDAR.search(v)
            if not m: return ''
            d = date(*map(int,m.groups()))
        return d.isoformat() if 1990<=d.year<2100 else ''
    except (ValueError,OverflowError): return ''

@lru_cache(maxsize=1200)
def col(b):
    n=0
    for c in b:n=n*26+c-64
    return n-1

def xmltext(b):
    s=b.decode('utf-8')
    return html.unescape(s) if '&' in s else s

def xlsx_sheets(data):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        book=ET.fromstring(z.read('xl/workbook.xml'))
        rels={a.attrib['Id']:a.attrib['Target'] for a in ET.fromstring(z.read('xl/_rels/workbook.xml.rels'))}
        pr=book.find(NS+'workbookPr')
        epoch=int(pr is not None and pr.get('date1904','0') in ('1','true'))
        ss=[]
        if 'xl/sharedStrings.xml' in z.namelist():
            ss=[tidy(''.join(xmltext(t) for t in TEXT.findall(s))) for s in STRING.findall(z.read('xl/sharedStrings.xml'))]
        def rows(path):
            for mo in ROW.finditer(z.read(path)):
                row=['']*36
                for attrs,body in CELL.findall(mo.group(1)):
                    ref=REF.search(attrs)
                    if not ref:continue
                    i=col(ref[1])
                    if i>=len(row):continue
                    t=TYPE.search(attrs);t=t[1] if t else b''
                    m=VALUE.search(body)
                    if t==b's' and m:
                        try: row[i]=ss[int(m[1])]
                        except (ValueError,IndexError):pass
                    elif m:row[i]=xmltext(m[1])
                    elif t==b'inlineStr':row[i]=tidy(''.join(xmltext(v) for v in TEXT.findall(body)))
                yield row
        for sheet in book.findall(NS+'sheets/'+NS+'sheet'):
            target=rels[sheet.get(REL)]
            path=target.lstrip('/') if target.startswith('/') else posixpath.normpath('xl/'+target)
            yield sheet.get('name'),rows(path),epoch

def xls_sheets(data):
    import xlrd
    w=xlrd.open_workbook(file_contents=data,on_demand=True,logfile=io.StringIO())
    try:
        for i,name in enumerate(w.sheet_names()):
            s=w.sheet_by_index(i)
            yield name,([tidy(v) for v in s.row_values(j,0,min(36,s.ncols))] for j in range(s.nrows)),w.datemode
            w.unload_sheet(i)
    finally:w.release_resources()

def members(data,name,depth=0):
    if depth>3:return
    if data.startswith(b'PK') or (data.startswith(b'MZ') and zipfile.is_zipfile(io.BytesIO(data))):
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            if 'xl/workbook.xml' in z.namelist():
                yield name,xlsx_sheets(data)
            else:
                for f in z.infolist():
                    n=f.filename
                    if not f.flag_bits&0x800:
                        try:n=n.encode('cp437').decode('cp949')
                        except UnicodeError:pass
                    if n.lower().endswith(('.xlsx','.xls','.xlsm','.zip','.exe')) and not Path(n).name.startswith('~$'):
                        yield from members(z.read(f),name+' › '+n,depth+1)
    elif data.startswith((b'\xd0\xcf\x11\xe0',b'\x09\x00',b'\x09\x02',b'\x09\x04',b'\x09\x08')):
        yield name,xls_sheets(data)

def status(sheet,filename,title):
    s=re.sub(r'\s','',sheet+' '+title)
    for needle, label in [('허가초과삭제','허가초과 삭제'),('삭제','삭제'),('급여중지','급여중지'),('급여정지','급여정지'),('비급여','비급여'),('정액수가','정액수가'),('허가초과','허가초과'),('100분의100미만','선별급여'),('산정불가','산정불가'),('행위료포함','행위료 포함'),('전액본인부담','전액본인부담'),('100분의100','전액본인부담'),('일부본인부담','본인일부부담'),('본인일부부담','본인일부부담'),('급여','급여')]:
        if needle in s:return label
    for needle in ['(비급여)','(정액수가)','(급여)']:
        if needle in filename:return needle[1:-1]
    return ''

def mapping(row):
    out={}
    for i,value in enumerate(row):
        v=re.sub(r'[\s_·]','',tidy(value))
        if v in ('코드','신코드','치료재료코드','재료코드','품목코드','EDI코드','보험코드','코드번호'):out.setdefault('code',i)
        elif v=='구코드':out['구코드']=i
        elif v in ('품명','제품명','품목명','치료재료명','재료명'):out.setdefault('name',i)
        elif v.startswith('상한금액') or v in ('금액','정액수가','상한가'):out.setdefault('price',i)
        elif v.startswith('최초등재'):out['first']=i
        elif v in ('적용일자','적용일','적용시작일자','시행일자','시행일','변경일자','삭제일자','삭제일','급여중지일자','급여중지일'):out.setdefault('date',i)
        elif v in ('중분류','중분류명'):out.setdefault('class',i)
        elif v in ('규격','단위','제조회사','제조사','수입(판매)업소','제조수입업소','수입업소','가감구분'):out.setdefault(v,i)
    return out

def extract_sheet(sheet,rows,epoch,book,post_date,date_basis,out,sid):
    header=None;paired=set();heading='';lines=0
    for i,row in enumerate(rows):
        if not header:
            keys=mapping(row)
            if 'code' in keys and 'name' in keys:
                header=keys
                scope=status(sheet,book,heading)
            elif any(row) and i<6:
                heading=tidy(next((x for x in row if x),''))[:120]
            if i>80 and not header:break
            continue
        def get(k,offset=0):
            j=header.get(k,-99)+offset
            return tidy(row[j]) if 0<=j<len(row) else ''
        cell=get('code')
        if '코드' in cell.replace(' ',''):
            keys=mapping(row)
            if 'code' in keys and 'name' in keys:
                header=keys;paired=set();continue
        if not ITEM.fullmatch(cell.upper()):
            prior_labels={'변경전','변경前','개정전','현행','당초','기존'}
            post_labels={'변경후','변경後','개정후','개정','개정안','변경'}
            matched={k for k in header if get(k).replace(' ','') in prior_labels and get(k,1).replace(' ','') in post_labels}
            if matched:
                paired=matched;continue
        if 'code' in paired and get('code',1) and ITEM.fullmatch(get('code',1).upper()):
            code=get('code',1).upper()
        else:code=cell.upper()
        if re.fullmatch(r'[A-Z][A-Z0-9]-[A-Z0-9]{3}-[A-Z0-9]{3}',code):
            code=code.replace('-','')
        if not ITEM.fullmatch(code) or not any(c.isdigit() for c in code):continue
        def after(k):
            v=get(k,1) if k in paired else ''
            return v if v and v not in ('〃','좌동','동일') else get(k)
        name=after('name')
        if not name:continue
        day=iso(after('date'),epoch);first=iso(get('first'),epoch)
        if day and post_date and int(day[:4])>int(post_date[:4])+5:
            day=''
        if not day and not post_date:continue
        price=after('price')
        if not re.fullmatch(r'\d+(?:,\d{3})*(?:\.\d+)?',price):price=''
        fee=scope
        change='적용' if day else ('기준일 수록' if date_basis!='post' else '게시자료 수록')
        if scope in ('삭제','허가초과 삭제','급여중지','급여정지') and day:
            change=scope
            if post_date and day>post_date:change+=' 예정'
        elif paired:change='변경대비표' if day or date_basis!='post' else '변경대비표 게시'
        elif '신규' in sheet and day:change='신규'
        elif '변경' in sheet or '조정' in sheet:change='변경표 수록'
        details=[fee] if fee else []
        for k in ('class','규격','단위','제조회사','제조사','수입(판매)업소','제조수입업소','수입업소','구코드'):
            value=after(k)
            if value not in ('','-','－'):
                details.append(({'class':'분류','제조회사':'제조사','수입(판매)업소':'수입사','제조수입업소':'제조·수입사'}.get(k,k))+' '+value)
        if paired:
            before=[('code','코드'),('name','품명'),('price','상한금액'),('규격','규격'),('단위','단위'),('제조회사','제조사'),('수입(판매)업소','수입사')]
            for k,label in before:
                a,b=get(k),after(k)
                if a and b and a!=b:details.append(f'{label} {a} → {b}')
        if price:details.append('상한금액(원)')
        if not day and date_basis=='post':details.append('게시일 기준')
        out.write(dump([code,day or post_date,change,name,price,' · '.join(details),sid,first])+'\n')
        lines+=1
    return lines

def work(args):
    f,cache,post_date,date_basis,url=args
    f=Path(f);out=Path(cache)
    stat=f.stat();key=hashlib.sha1((f.name+str(stat.st_size)+str(stat.st_mtime_ns)).encode()).hexdigest()[:18]
    base=out/key;info=base.with_suffix('.json')
    if info.exists():return str(info)
    meta={'file':f.name,'url':url,'postdate':post_date,'basis':date_basis,'sheets':[],'rows':0,'errors':[]}
    with gzip.open(base.with_suffix('.gz.tmp'),'wt',encoding='utf8',compresslevel=1) as output:
        try:
            for book,sh in members(f.read_bytes(),f.name):
                for sheet,rows,epoch in sh:
                    sid=len(meta['sheets'])
                    try:n=extract_sheet(sheet,rows,epoch,book,post_date,date_basis,output,sid)
                    except Exception as e:n=0;meta['errors'].append([book,sheet,str(e)])
                    meta['sheets'].append([book,sheet,n]);meta['rows']+=n
        except Exception as e:meta['errors'].append(str(e))
    base.with_suffix('.gz.tmp').replace(base.with_suffix('.gz'))
    info.write_text(dump(meta),'utf8')
    return str(info)

def manifest(base):
    import openpyxl
    found=next(base.glob('*manifest*.xlsx'),None)
    if not found:return {}
    w=openpyxl.load_workbook(found,read_only=True,data_only=True)
    try:return {str(r[9]):(str(r[1])[:10],r[2],r[8]) for r in list(w['posts'].values)[1:] if r[0]=='치료재료'}
    finally:w.close()

def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('folder',type=Path);ap.add_argument('--output',type=Path,default=Path('.'));ap.add_argument('--workers',type=int,default=4);ap.add_argument('--fast',action='store_true')
    ap.add_argument('--aggregate-only',action='store_true');args=ap.parse_args()
    cache=args.output/'cache';cache.mkdir(parents=True,exist_ok=True);posts=manifest(args.folder.parent)
    files=[p for p in args.folder.rglob('*') if p.suffix.lower() in ('.xls','.xlsx','.zip') and not p.name.startswith('~$')]
    def priority(p):
        if p.name.startswith('2026-12-01_53233'):return 0
        if '변경대비표' in p.name or p.name.startswith(('2000','2001','2002','2003','2004','2005')):return 1
        if 'MEDICAL_DEVICE' in p.name.upper():return 4
        return 2 if p.stat().st_size<3_000_000 else 3
    jobs=[]
    for p in sorted(files,key=lambda p:(priority(p),p.name)):
        ident=re.match(r'(\d{4}-\d\d-\d\d)_(\d+)_',p.name)
        d,b,u=posts.get(ident[2],(ident[1],'post','')) if ident else (iso(p.name),'filename','')
        if not u and ident:u='https://www.hira.or.kr/rc/drug/insuadtcrtr/bbsView.do?pgmid=HIRAA030069000400&brdScnBltNo=4&brdBltNo='+ident[2]
        if not u and '2026.11.1.' in p.name:u=next((v[2] for k,v in posts.items() if k=='53212'),'')
        if not u and 'MEDICAL_DEVICE_PRICE_LIST_2026.12.1.' in p.name:u=posts.get('53235',('','',''))[2]
        if args.fast and priority(p)>1:continue
        jobs.append((str(p),str(cache),d,b,u))
    if not args.aggregate_only:
        with ProcessPoolExecutor(max_workers=args.workers) as pool:
            for i,_ in enumerate(pool.map(work,jobs,chunksize=1),1):
                if i%40==0:print(f'{i}/{len(jobs)} attachments',flush=True)
    aggregate(args,cache,len(files),jobs)

def aggregate(args,cache,found,jobs):
    pending=[];metas=[]
    for path,*_ in jobs:
        p=Path(path);s=p.stat();k=hashlib.sha1((p.name+str(s.st_size)+str(s.st_mtime_ns)).encode()).hexdigest()[:18]
        f=cache/(k+'.json')
        if f.exists():metas.append((f,json.loads(f.read_text('utf8'))))
        else:pending.append(p.name)
    source=[]; records=defaultdict(dict);firsts={}; problems=[];usable=0;observations=0;quarantined=0
    # Corrections and later releases come last at a given effective date. Prefer fee-master tables.
    def rank(meta):
        name=meta['file']
        master=bool(re.search(r'치료재료대|파일\(|정액수가|인체조직포함',name))
        return (master, meta['postdate'], '수정' in name or '정정' in name,name)
    for f,m in sorted(metas,key=lambda x:rank(x[1])):
        if m['errors'] or not m['rows']:problems.append([m['file'],m['errors'] or '인식 가능한 코드·품명 행 없음'])
        if not m['rows']:continue
        usable+=1;ids={}
        for i,(book,sheet,num) in enumerate(m['sheets']):
            if num:
                ids[i]=len(source);source.append([book,sheet,m['url']])
        observations+=m['rows']
        with gzip.open(f.with_suffix('.gz'),'rt',encoding='utf8') as stream:
            for l in stream:
                code,day,label,name,price,detail,sid,first=json.loads(l)
                if sid not in ids:continue
                if m['postdate'] and int(day[:4])>int(m['postdate'][:4])+5:
                    quarantined+=1;continue
                if price and not re.fullmatch(r'\d+(?:,\d{3})*(?:\.\d+)?',price):
                    quarantined+=1;continue
                sid=ids[sid]
                book,sheet,_=source[sid]
                if '급여중지' in book and '삭제' in book and '삭제' not in sheet and '중지' not in sheet and label.startswith(('삭제','급여중지')):
                    label='급여중지·삭제 목록 수록'
                    detail='급여중지·삭제 통합 목록 · '+detail.partition(' · ')[2]
                if first and first<=day and (code not in firsts or m['postdate']>=firsts[code][3]):firsts[code]=(first,name,sid,m['postdate'])
                pathway=label if label in ('삭제','삭제 예정','급여중지','급여중지 예정','허가초과 삭제','급여정지','변경대비표','변경대비표 게시') else 'base'
                records[code][(day,pathway)]=[day,label,name,price,detail,sid]
    count=0;starts=[];stops=[]
    cutoff=max((m['postdate'] for _,m in metas if m['postdate']),default='')
    tmp=args.output/'material.tmp.gz'
    with gzip.open(tmp,'wt',encoding='utf8',compresslevel=6) as out:
        for code,rec in sorted(records.items()):
            events=[];prior=None;name=''
            for (_,pathway),row in sorted(rec.items()):
                day,label,n,price,detail,sid=row
                state=(n,price,detail)
                if pathway=='base':
                    if state==prior and label in ('적용','기준일 수록','게시자료 수록'):continue
                    if label=='적용':
                        if prior is None:row[1]='적용 내역'
                        elif prior[1] and price and prior[1]!=price:row[1]='상한금액 변경'
                        elif prior[0].casefold()!=n.casefold():row[1]='품명 기재 변경'
                        else:row[1]='적용 내역'
                    prior=state
                events.append(row);name=n
            if code in firsts:
                day,n,sid,_=firsts[code]
                events.append([day,'최초등재일',n,'','원문 최초등재일 열 · 해당 판본의 품명 · 당시 상한금액 미상',sid])
            if not events:continue
            events.sort(key=lambda e:(e[0],e[1]!='최초등재일',e[5]))
            qualify(events,source,cutoff)
            count+=len(events);starts.append(events[0][0]);stops.append(events[-1][0])
            out.write(dump({'kind':'치료재료','code':code,'name':name,'events':events})+'\n')
    tmp.replace(args.output/'material.jsonl.gz')
    for n,obj in [('material-sources.json',source),('material-coverage.json',{'found':found,'processed':len(metas),'with_rows':usable,'records':len(records),'events':count,'observations':observations,'quarantined_rows':quarantined,'first_event':min(starts,default=''),'last_event_including_scheduled':max(stops,default=''),'problems':problems,'pending':pending})]:
        (args.output/(n+'.tmp')).write_text(dump(obj),'utf8');(args.output/(n+'.tmp')).replace(args.output/n)
    print(dump({'files':len(metas),'with_rows':usable,'codes':len(records),'events':count,'rows':observations}),flush=True)

def qualify(events,sources,cutoff):
    """Retain co-dated source rows without inferring price changes from administrative closures."""
    closures={row[0] for row in events if row[1].startswith(('삭제','급여중지','급여정지','허가초과 삭제'))}
    for row in events:
        day,label,_,price,detail,source=row
        book,sheet,_=sources[source]
        if '급여중지' in book and '삭제' in book and '삭제' not in sheet and '중지' not in sheet and label.startswith(('삭제','급여중지')):
            row[1]='급여중지·삭제 목록 수록'
            row[4]='급여중지·삭제 통합 목록 · '+detail.partition(' · ')[2]
        elif label in ('적용 내역','상한금액 변경','품명 기재 변경') and day in closures:
            row[1]='동일자 원문 수록'
            if price:row[4]=detail.replace('상한금액(원)','원문 병기 상한금액(원)')
        elif cutoff and day>cutoff and '예정' not in label and label not in ('최초등재일','동일자 원문 수록'):
            row[1]=label+' 예정'

if __name__=='__main__':main()
