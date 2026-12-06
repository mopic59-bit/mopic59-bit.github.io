"""Index HIRA disease-group workbooks, retaining the scope, date basis and source sheet."""
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
import gzip
import hashlib
import itertools
import json
from pathlib import Path
import re
import sqlite3
import sys

from extract_fees import iso, walk_books
from pack import encode

KIND = "포괄수가(DRG)"
CODE_HEADERS = ("질병군분류번호", "DRG번호", "DRGNO", "DRG", "질병군코드", "응급의료행위EDI코드", "응급코드", "수가코드", "EDI코드", "코드", "치료재료코드")
NAME_HEADERS = ("질병군명칭","질병군명","질병군","질병군비급여명칭","질병군급여명칭","명칭","코드명칭","행위명","품명","제품명","한글명","항목명","항목")
START = ("질병군적용시작일자","질별군적용시작일자","적용시작일자","적용시작일","적용일자","적용일","시행일")
END = ("질병군적용종료일자","적용종료일자","적용종료일")

def normalize(value):
    return re.sub(r"[\s_()]+","",value.replace("_x000D_","")).upper()

@lru_cache(maxsize=8192)
def day(value):
    parsed=iso(value)
    return parsed if "1900" < parsed < "2200" else ""

def parse(job):
    path, out, notice = job
    cache=out/(hashlib.sha256(path.name.encode()).hexdigest()[:16]+".gz")
    issues=[]; sheets=Counter()
    date=notice["effective"] or notice["posted"]
    def visit(member,sheet,rows):
        if "설명" in sheet or "반영내역" in sheet:return
        for row in itertools.islice(rows,24):
            fields={normalize(v):i for i,v in enumerate(row) if v}
            codekey=next((k for k in CODE_HEADERS if k in fields),None)
            if codekey:break
        else:return
        idx=fields[codekey]
        def col(keys):return next((fields[k] for k in keys if k in fields),None)
        ni=col(NAME_HEADERS); starting=col(START); ending=col(END)
        old_daily=codekey=="DRGNO" and "부담자" in fields
        if ni is None and not old_daily:return
        extra=col(("산정명칭",))
        if old_daily:scope="질병군 일자별 수가"
        elif codekey.startswith("DRG") or codekey in ("질병군분류번호","질병군코드"):scope="질병군 분류"
        elif "응급" in (path.name+sheet):scope="질병군 응급가산"
        elif "비급여" in sheet:scope="질병군 비급여"
        elif "별도보상" in (path.name+sheet):scope="질병군 별도보상"
        else:scope="질병군 목록"
        prior=""
        for row in rows:
            code=row[idx].strip().upper()
            if old_daily and not code and re.sub(r"\s","",row[fields["부담자"]])=="환자":code=prior
            if not re.fullmatch(r"[A-Z0-9][A-Z0-9.-]{2,14}",code) or not any(c.isdigit() for c in code):continue
            prior=code
            name=row[ni] if ni is not None else "질병군 "+code
            if not name:continue
            if extra is not None and row[extra] and row[extra] not in name:name+=" / "+row[extra]
            start=day(row[starting]) if starting is not None else ""
            end=day(row[ending]) if ending is not None else ""
            if start and end and end<start:continue
            details=[]
            for key in ("급여구분","보상률","질병군관련근거","행위관련근거","관련근거","분류번호","자재규격","규격","부담자"):
                if key in fields and row[fields[key]]:
                    value=row[fields[key]]
                    details.append(key+" "+value)
            if end:details.append("적용 종료일 "+end)
            if not start:details.append("고시 기준일" if notice["effective"] else "게시일 기준 관측")
            prices=[]
            for key in ("상급종합병원","종합병원","병원","의원","금액","상대가치점수","질병군상대가치점수"):
                if key in fields and row[fields[key]] and scope!="질병군 분류":prices.append(key+" "+row[fields[key]])
            if old_daily:
                prices=[k+" "+row[i]+"원" for k,i in fields.items() if re.fullmatch(r"\d+일",k) and row[i]]
            subkind="신설" if "신설" in sheet else "변경" if "변경" in sheet else "수록"
            # A deletion sheet describes an end. Never assign a deletion to a historical start date.
            end_sheet=any(v in sheet for v in ("삭제","종료","중지"))
            date0=(end or date) if end_sheet else (start or date)
            event=scope+" "+("종료" if end_sheet and end else "종료 목록 수록" if end_sheet else subkind)
            source=[member,sheet,notice["url"]]
            def emit(d,action):
                stream.write(encode([code,d,action,name," · ".join(prices)," · ".join(details),source])+b"\n")
                sheets[sheet]+=1
            if date0:emit(date0,event)
            if end and not end_sheet:emit(end,scope+" 종료일 명시")
    with gzip.open(cache,"wb",compresslevel=1) as stream:
        try:walk_books(path,path.name,issues,visit)
        except Exception as exc:issues.append([path.name,str(exc)])
    return cache,dict(sheets),issues

def build(root,register,out,workers):
    out.mkdir(exist_ok=True,parents=True)
    notices={n["id"]:n for n in json.loads(register.read_bytes()) if n["category"]==KIND}
    jobs=[]
    for path in sorted(root.iterdir()):
        m=re.match(r"\d{4}-\d\d-\d\d_(\d+)_",path.name)
        if path.is_file() and m and m[1] in notices:jobs.append((path,out,notices[m[1]]))
    sources={}; coverage=[]; counts=Counter()
    db=sqlite3.connect(out/"events.sqlite")
    db.execute("drop table if exists event")
    db.execute("create table event(code,day,action,name,price,detail,src integer,primary key(code,day,action,name,price,detail)) without rowid")
    with ProcessPoolExecutor(workers) as pool:
        for job,(cache,sheets,issues) in zip(jobs,pool.map(parse,jobs)):
            def records():
                with gzip.open(cache,"rb") as f:
                    for line in f:
                        *v,src=json.loads(line);sid=sources.setdefault(tuple(src),len(sources))
                        yield (*v,sid)
            db.executemany("insert or ignore into event values (?,?,?,?,?,?,?)",records())
            db.commit()
            coverage.append(dict(file=job[0].name,sheets=sheets,issues=issues))
            if len(coverage)%25==0:print(len(coverage),"/",len(jobs),flush=True)
    (out/"drg-sources.json").write_bytes(encode(list(sources)))
    with gzip.open(out/"drg.jsonl.gz","wb",compresslevel=5) as target:
        for code,rows in itertools.groupby(db.execute("select * from event order by code,day,action"),key=lambda r:r[0]):
            events=[list(r[1:]) for r in rows]
            target.write(encode(dict(code=code,name=events[-1][2],kind=KIND,events=events))+b"\n")
            counts["codes"]+=1; counts["events"]+=len(events)
    db.close()
    (out/"drg-audit.json").write_bytes(encode(dict(counts=counts,files=coverage)))

if __name__=="__main__":
    build(Path(sys.argv[1]),Path(sys.argv[2]),Path(sys.argv[3]),int(sys.argv[4]))
