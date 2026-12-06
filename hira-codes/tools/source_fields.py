"""Read named search fields from HIRA Excel/ZIP editions and retain distinct historical variants."""
from concurrent.futures import ProcessPoolExecutor
from collections import defaultdict
from functools import lru_cache
from itertools import groupby, islice
import gzip, hashlib, json, re, sqlite3, sys
from pathlib import Path
from extract_fees import walk_books
from pack import encode

FOLDERS={"drug":"약품급여목록표","fee":"행위 코드","material":"재료 코드"}
COLUMNS={
    "drug":[("제품코드","보험코드"),("주성분코드","주성분코드동일제형"),("주성분명","성분명"),("업체명","회사명","제약회사"),("제품명","품명")],
    "fee":[("수가코드","EDI코드","수가코드번호","코드"),("분류번호","분류번호명"),("한글명","한글명칭","행위명","수가명칭","명칭","수가명"),("영문명","영문명칭","영문행위명","영문")],
    "material":[("코드","치료재료코드","재료코드","EDI코드"),("중분류","중분류명"),("중분류코드","중분류번호"),("품명","제품명","품목명","치료재료명","재료명")]
}
def clean(v):return " ".join(v.replace("_x000D_"," ").split())
def head(v):return re.sub(r"[\s_()]","",v.replace("_x000D_","")).upper()

def extract(job):
    key,path,asof,out=job
    dest=out/(hashlib.sha256(path.name.encode()).hexdigest()[:18]+".gz")
    issues=[]
    if dest.exists():return dest
    tmp=dest.with_suffix(".tmp")
    with gzip.open(tmp,"wb",compresslevel=1) as f:
        def visit(member,title,rows):
            if title in ("반영내역","수가반영내역"):return
            for row in islice(rows,35):
                h={head(v):i for i,v in enumerate(row) if v}
                cols=[next((h[k] for k in aliases if k in h),None) for aliases in COLUMNS[key]]
                if cols[0] is not None and sum(i is not None for i in cols[1:])>=2:break
            else:return
            green={}
            for row in rows:
                data=[clean(row[i]) if i is not None else "" for i in cols]
                code,*values=data;code=code.upper()
                if key=="drug":
                    main,ingredient,company,product=values
                    if not re.fullmatch(r"[A-Z0-9]{8,12}",code) or not any(x.isdigit() for x in code):
                        if re.fullmatch(r"[A-Z0-9]{6,12}",main) and not company and (ingredient or product or data[0]):
                            green[main]=ingredient or product or data[0]
                        continue
                    if not product:continue
                    values=[main,ingredient or green.get(main,""),company,product]
                elif not re.fullmatch(r"[A-Z0-9]{3,14}",code) or not any(x.isdigit() for x in code):continue
                if not any(values):continue
                f.write(encode([code,values])+b"\n")
        try:walk_books(path,path.name,issues,visit)
        except Exception as exc:issues.append([path.name,str(exc)])
    tmp.replace(dest)
    if issues:dest.with_suffix(".issues").write_bytes(encode(issues))
    return dest

def run(root,register,out,key,workers):
    out.mkdir(exist_ok=True,parents=True)
    cat={"drug":"약제","fee":"행위","material":"치료재료"}[key]
    notices=[n for n in json.loads(register.read_bytes()) if n["category"]==cat]
    names={f:n for n in notices for f in n["localFiles"]}
    jobs=[]; source=[]
    for path in sorted((root/FOLDERS[key]).iterdir()):
        if path.name.startswith("~$") or path.suffix.lower() not in (".xls",".xlsx",".xlsb",".zip"):continue
        n=names.get(path.name)
        if not n:continue
        date=n["effective"] or n["posted"]
        if key=="drug":
            # Drug master list dates are explicit in the edition titles.
            m=re.search(r"(20\d{2})[.년/-]\s*(\d{1,2})[.월/-]\s*(\d{1,2})",n["title"])
            if m:date=f"{int(m[1]):04}-{int(m[2]):02}-{int(m[3]):02}"
        jobs.append((key,path,date,out));source.append((date,path.name,n["url"]))
    db=sqlite3.connect(out/"fields.sqlite")
    db.execute("create table if not exists field(code,fields,rank,src, primary key(code,fields)) without rowid")
    db.execute("create table if not exists done(name primary key)")
    done={v[0] for v in db.execute("select name from done")}
    pending=[i for i,j in enumerate(jobs) if j[1].name not in done]
    with ProcessPoolExecutor(workers) as pool:
        for i,cache in zip(pending,pool.map(extract,[jobs[i] for i in pending])):
            with gzip.open(cache,"rb") as f:
                def rows():
                    for line in f:
                        code,values=json.loads(line)
                        yield(code,encode(values),source[i][0],i)
                db.executemany("insert into field values(?,?,?,?) on conflict(code,fields) do update set rank=excluded.rank,src=excluded.src where excluded.rank>field.rank",rows())
            db.execute("insert into done values(?)",(jobs[i][1].name,));db.commit()
            if (i+1)%100==0:print(i+1,len(jobs),flush=True)
    with gzip.open(out/"fields.jsonl.gz","wb",compresslevel=6) as f:
        for code,rows in groupby(db.execute("select code,fields,rank,src from field order by code,rank desc"),key=lambda r:r[0]):
            f.write(encode([code,[[day,*json.loads(v),sid] for _,v,day,sid in rows]])+b"\n")
    (out/"field-sources.json").write_bytes(encode(source))
    db.close()

if __name__=="__main__":run(Path(sys.argv[1]),Path(sys.argv[2]),Path(sys.argv[3]),sys.argv[4],int(sys.argv[5]))
