"""Export changes explicitly stated in HIRA notices and pre-baseline price-table records.

python extract_drug_amendments.py --sources DRUG_FOLDER --notices notices.json --out OUT
Requires openpyxl, xlrd and lxml. Original files are read-only. A notice's issue date
is never substituted for an effective date. Price records do not establish first listing.
"""
import argparse
import collections
import datetime as dt
import gzip
import itertools
import json
import re
import unicodedata
import zipfile
from pathlib import Path

import openpyxl
from lxml import etree as et

BASELINE = "2008-04-01"
DATE = re.compile(r"(?<!\d)((?:19|20)\d\d|\d\d)\s*[.년/-]\s*(\d{1,2})\s*[.월/-]\s*(\d{1,2})(?!\d)")
ACTIONS = {"신설":"고시 신설","변경":"고시 변경","삭제":"삭제 고시"}
CODES = re.compile(r"[A-Z0-9]{8,9}")

# The paired official notices identify the effective editions. The annex number
# matters: separate provisions in both notices give different transition periods.
# 2002-27: HIRA 47235 (tables), 47242 (effective master), clauses 1–3.
# 2002-32: HIRA 47247 (tables), 47248 (notice text), 47250 (effective master).
EARLY_RULES = {
    "47235": {
        "별표1":("2002-04-01","고시 신설","중신설","보건복지부 고시 제2002-27호 부칙 제1항"),
        "별표2":("2002-04-01","한시급여 신설","한시급여신설","고시 제2002-27호 부칙 제2항 · 2002-04-30까지 보험급여"),
        "별표3":("2002-04-01","급여 지속 고시","일부본인부담약제","고시 제2002-27호 · 종전 경과조치에도 2002-04-30 이후 보험급여 지속"),
        "별표4":("2002-04-01","고시 변경","중변경","보건복지부 고시 제2002-27호 부칙 제1항"),
        "별표5":("2002-04-01","삭제 고시","중삭제","고시 제2002-27호 부칙 제3항 · 2002-09-30까지 보험급여"),
    },
    "47247": {
        "별표8":("2002-05-01","삭제 고시","중삭제","고시 제2002-32호 별표8 · 2002-05-01자 삭제 품목"),
    },
}
EARLY_MASTERS = {"47233","47242","47250","48036","48372"}


def string(v):
    if v is None:
        return ""
    if isinstance(v,float) and v.is_integer():
        return str(int(v))
    return " ".join(unicodedata.normalize("NFKC",str(v)).split())


def date(v):
    if isinstance(v,dt.date):
        return v.strftime("%Y-%m-%d")
    val=string(v)
    if re.fullmatch(r"(19|20)\d{6}(?:\.0)?",val):
        try:
            return dt.datetime.strptime(val[:8],"%Y%m%d").date().isoformat()
        except ValueError:
            return None
    m=DATE.search(val)
    if not m:
        return None
    year,month,day=map(int,m.groups())
    if year<100:
        year+=1900 if year>=80 else 2000
    try:
        return dt.date(year,month,day).isoformat()
    except ValueError:
        return None


def encode(obj):
    return json.dumps(obj,ensure_ascii=False,separators=(",",":")).encode()


def listing(rows, sheet, compare, action, default_day):
    rows=iter(rows)
    for row in itertools.islice(rows,16):
        keys={string(v).replace(" ",""):i for i,v in enumerate(row) if string(v)}
        ci=next((keys[k] for k in ("제품코드","표준코드","보험코드") if k in keys),None)
        ni=next((keys[k] for k in ("제품명","품명") if k in keys),None)
        if ci is not None and ni is not None:
            break
    else:
        return
    if compare and not all(k in keys for k in ("변경전","변경후","시행일")):
        return
    def field(row,*names):
        return next((string(row[keys[n]]) for n in names if n in keys and keys[n]<len(row)),"")
    for row in rows:
        if len(row)<=max(ci,ni):
            continue
        code,name=string(row[ci]),string(row[ni])
        if not CODES.fullmatch(code) or not name:
            continue
        day=default_day
        if "시행일" in keys and keys["시행일"]<len(row) and row[keys["시행일"]] not in ("",None):
            day=date(row[keys["시행일"]])
        if not day:
            continue
        note=field(row,"비고")
        price=field(row,"상한금액","상한금액(원)","상한금액표금액")
        companies=field(row,"업체명","업소명","제약사명")
        ingredient=field(row,"주성분코드","성분코드")
        details=[]
        if compare:
            before,after=field(row,"변경전"),field(row,"변경후")
            if not (before or after):
                continue
            details.append(f"{note or '항목 변경'}: {before or '원본 공란'} → {after or '원본 공란'}")
            price=after if "상한금액" in note and re.fullmatch(r"[0-9,.]+",after) else ""
        else:
            for label,val in (("업체명",companies),("주성분코드",ingredient),
                              ("규격",field(row,"규격","단위(g)")),("단위",field(row,"단위")),
                              ("투여",field(row,"투여")),("비고",note)):
                if val:
                    details.append(label+" "+val)
            if action=="삭제":
                if price:
                    details.append("별지 기재 상한금액 "+price+"원")
                price=""
                if "~" in sheet:
                    details.append("유예 표기 "+sheet.split("~",1)[1].strip())
                else:
                    details.append("급여종료 시점은 원문 부칙 확인")
        yield code,day,ACTIONS[action],name,price," · ".join(details),[companies,ingredient]


def workbook_sheets(path):
    if path.suffix.lower()==".xls":
        import xlrd
        w=xlrd.open_workbook(path,on_demand=True)
        try:
            for s in w.sheets():
                yield s.name,([xlrd.xldate_as_datetime(c.value,w.datemode) if c.ctype==xlrd.XL_CELL_DATE else c.value
                               for c in s.row(i)] for i in range(s.nrows))
        finally:
            w.release_resources()
    else:
        w=openpyxl.load_workbook(path,read_only=True,data_only=True)
        try:
            for s in w.worksheets:
                yield s.title,s.values
        finally:
            w.close()


def sheet_names(path):
    if path.suffix.lower()==".xls":
        import xlrd
        w=xlrd.open_workbook(path,on_demand=True)
        try:
            return w.sheet_names()
        finally:
            w.release_resources()
    with zipfile.ZipFile(path) as z:
        return [s.get("name") for s in et.fromstring(z.read("xl/workbook.xml")).findall(".//{*}sheet")]


def early_rows(rows, post, sheet, *, dated_master=False):
    """Use a dated legal clause or a row's own effective date in an old drug master."""
    prefix=list(itertools.islice(rows,18))
    title="".join(string(v) for v in (prefix[0] if prefix else [])).replace(" ","")
    is_master=dated_master or post in EARLY_MASTERS
    rule=EARLY_RULES.get(post,{}).get(sheet.replace(" ",""))
    if not is_master and (not rule or rule[2] not in title):
        return
    if "약국수가" in sheet.replace(" ","") or post=="47126":
        return
    def col(keys,*names):
        return next((keys[n] for n in names if n in keys),None)
    for pos,row in enumerate(prefix):
        keys={string(v).replace(" ",""):i for i,v in enumerate(row) if string(v)}
        ci=col(keys,"제품코드","약품코드","약제코드","보험코드","청구코드","코드","코드번호")
        ni=col(keys,"제품명","약품명","약제명","품명","한글명","명칭")
        di=col(keys,"적용시작일자","적용시작일","적용일자","적용일","적용년월일","적용개시일자","적용개시일","시행일","시행일자")
        if ci is not None and ni is not None and (not is_master or di is not None):
            break
    else:
        return
    before_col=col(keys,"변경전","전")
    after_col=col(keys,"변경후","후")
    if pos+1<len(prefix):
        second={string(v).replace(" ",""):i for i,v in enumerate(prefix[pos+1]) if string(v)}
        if "전" in second and "후" in second:
            before_col,after_col=second["전"],second["후"]
    def value(row,idx):
        return string(row[idx]) if idx is not None and idx<len(row) else ""
    issuer=col(keys,"업소명","업체명","제약사명","제조사","제조회사")
    money=col(keys,"상한금액","상한가","상한금액(원)","금액","약가")
    ingredient=col(keys,"주성분코드","성분코드")
    benefit=col(keys,"급여기준","급여구분","급여여부","급여","구분")
    note_col=col(keys,"비고")
    for row in itertools.chain(prefix[pos+1:],rows):
        code=value(row,ci)
        name=value(row,ni)
        if not CODES.fullmatch(code) or not name:
            continue
        alias=[name,value(row,issuer),value(row,ingredient)]
        price=value(row,money)
        if is_master:
            day=date(row[di] if di<len(row) else None)
            if not day or not "1970-01-01"<=day<BASELINE:
                continue
            label="약가파일 적용기록"
            details=[]
        else:
            day,label,_,reason=rule
            details=[reason]
        for field,idx in (("급여구분",benefit),("업소명",issuer),("주성분코드",ingredient),
                         ("규격",col(keys,"규격")),("단위",col(keys,"단위")),("투여",col(keys,"투여","투여구분","투여경로"))):
            if value(row,idx):
                details.append(field+" "+value(row,idx))
        old,new=value(row,before_col),value(row,after_col)
        note=value(row,note_col)
        if old or new:
            details.append(f"{note or '변경 내용'}: {old or '원본 공란'} → {new or '원본 공란'}")
            if "상한금액" in note or "약가" in note:
                price=new
            if "제품명"==note:
                name=new or name
        elif note:
            details.append("비고 "+note)
        if label=="삭제 고시":
            if price:
                details.append("별표 기재 상한금액 "+price+"원")
            price=""
        yield code,day,label,name,price," · ".join(details),alias


def amend_kind(name):
    if "대비표" in name and ("변경" in name or "신구" in name):
        return True,"변경",None
    n=name.replace(" ","")
    if not re.match(r"(?:별지|붙임)\d+",n):
        return None
    matches=re.findall("신설|변경|삭제",n)
    if len(matches)!=1 or not re.search(r"시행",n):
        return None
    m=DATE.search(n.split("시행",1)[0])
    if not m:
        return None
    return False,matches[0],date(m.group())


def raw_price_records(path):
    """Read legacy records from wide claim-price workbooks, testing only the date column."""
    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())
        if not {"xl/sharedStrings.xml","xl/worksheets/sheet1.xml"}<=names:
            raise ValueError("Unsupported claim-price workbook layout")
        sst=et.fromstring(z.read("xl/sharedStrings.xml"))
        texts=["".join(s.itertext()) for s in sst]
        del sst
        raw=z.read("xl/worksheets/sheet1.xml")
    rowre=re.compile(rb"<row\b[^>]*>.*?</row>",re.S)
    cellre=re.compile(rb'<c\b([^>]*\br="([A-Z]+)\d+"[^>]*?)(?<!/)>(?:<f[^>]*>[^<]*</f>)?<v>([^<]*)</v></c>',re.S)
    def decode(s,attrs):
        value=s.decode()
        return texts[int(value)] if b't="s"' in attrs else value
    def cells(row):
        return {col.decode():decode(v,attrs) for attrs,col,v in cellre.findall(row)}
    first=rowre.search(raw)
    if not first:
        raise ValueError("Missing header")
    columns={value.strip():code for code,value in cells(first.group()).items()}
    for preferred,alternate in (("약품코드","제품코드"),("품명","제품명"),("업소명","업체명")):
        if preferred not in columns and alternate in columns:
            columns[preferred]=columns[alternate]
    if not {"약품코드","적용시작일자","품명","급여기준","상한가"}<=columns.keys():
        raise ValueError("Missing claim-price columns")
    date_col=columns["적용시작일자"].encode()
    datere=re.compile(rb'<c\b([^>]*\br="'+date_col+rb'\d+"[^>]*?)(?<!/)><v>([^<]*)</v></c>')
    old_strings={i:t for i,t in enumerate(texts) if re.fullmatch(r"(?:19|20)\d{2}-\d\d-\d\d",t) and t<BASELINE}
    for m in datere.finditer(raw):
        value=m[2]
        if b't="s"' in m[1]:
            at=old_strings.get(int(value))
        elif re.fullmatch(rb"\d{5}(?:\.0+)?",value):
            at=(dt.date(1899,12,30)+dt.timedelta(days=int(float(value)))).isoformat()
        else:
            at=date(value.decode())
        if not at or not "1970-01-01"<=at<BASELINE:
            continue
        start=raw.rfind(b"<row ",0,m.start())
        end=raw.find(b"</row>",m.end())
        if start<0 or end<0:
            raise ValueError("Unrecognized original row")
        row=cells(raw[start:end+6])
        def field(key):
            return string(row.get(columns.get(key)))
        code,name=field("약품코드"),field("품명")
        if not CODES.fullmatch(code) or not name:
            continue
        detail=" · ".join(k+" "+field(k) for k in ("급여기준","업소명","규격","단위","주성분코드","고시일자") if field(k))
        yield code,at,"약가파일 적용기록",name,field("상한가"),detail,[field("주성분코드"),field("업소명")]


def build(root, notices, output):
    meta={str(p["id"]):p for p in json.loads(notices.read_bytes()) if p["category"]=="약제"}
    paths=[p for p in sorted(root.iterdir()) if re.match(r"^\d{4}-\d\d-\d\d_\d+_",p.name) and p.suffix.lower() in (".xls",".xlsx")]
    grouped={}
    skipped=collections.Counter()
    errors=[]
    pre={}
    legacy_review=[]
    for path in paths:
        postid=path.name.split("_",2)[1]
        post=meta.get(postid)
        if not post or not post.get("url","").startswith("https://www.hira.or.kr/"):
            skipped["게시물 대조 필요"]+=1
            continue
        if re.search("행정예고|의견조회|의견수렴",post["title"]):
            skipped["의견수렴"]+=1
            continue
        try:
            sheets=sheet_names(path)
            if sheets==["약가통신제공"] and path.suffix.lower()==".xlsx":
                for code,day,label,name,price,detail,aliases in raw_price_records(path):
                    key=(code,day,label,name,price,detail)
                    candidate=(post["posted"],int(postid),path.name)
                    if key not in pre or candidate>pre[key][0]:
                        pre[key]=(candidate,post["url"],aliases)
                continue
            old_master=postid in EARLY_MASTERS or bool(post.get("posted") and post["posted"]<BASELINE
                    and re.search(r"약가[파화]일",post["title"].replace(" ","")) and "약국수가" not in post["title"].replace(" ",""))
            old_notice=postid in EARLY_RULES or old_master
            if not old_notice and not any(amend_kind(n) for n in sheets):
                skipped["명시된 시행일 및 개정 행 없음"]+=1
                continue
            for sheet,rows in workbook_sheets(path):
                rule=amend_kind(sheet)
                if old_notice:
                    records=early_rows(iter(rows),postid,sheet,dated_master=old_master)
                elif rule:
                    records=listing(rows,sheet,*rule)
                else:
                    continue
                recovered=0
                for code,day,label,name,price,detail,aliases in records:
                    recovered+=1
                    if old_master:
                        key=(code,day,label,name,price,detail)
                        candidate=(post["posted"],int(postid),path.name)
                        if key not in pre or candidate>pre[key][0]:
                            pre[key]=(candidate,post["url"],aliases,sheet)
                        continue
                    key=(code,day,label,postid,path.name)
                    item=grouped.setdefault(key,dict(names=[],prices=[],details=[],aliases=set(),sheets=[],url=post["url"]))
                    for k,v in (("names",name),("prices",price),("details",detail),("sheets",sheet)):
                        if v and v not in item[k]:
                            item[k].append(v)
                    item["aliases"].update(v for v in aliases if v)
                if old_notice and not recovered:
                    legacy_review.append([postid,sheet,"코드·시행일·별표별 적용 근거 확인 필요"])
        except (ValueError,KeyError,IndexError,zipfile.BadZipFile,OSError) as exc:
            errors.append([path.name,str(exc)])
    for (code,day,label,name,price,detail),proof in pre.items():
        (_,num,file),url,aliases=proof[:3]
        sheet=proof[3] if len(proof)>3 else "약가통신제공"
        grouped[(code,day,label,str(num),file,name,price,detail)] = dict(names=[name],prices=[price] if price else [],details=[detail],aliases=set(aliases)-{""},sheets=[sheet],url=url)
    grouped_results=collections.defaultdict(list)
    alias_map=collections.defaultdict(set)
    sources=[]
    lookup={}
    counts=collections.Counter()
    for key,item in sorted(grouped.items()):
        code,day,label,post,file=key[:5]
        source=(file," / ".join(item["sheets"]),item["url"])
        if source not in lookup:
            lookup[source]=len(sources)
            sources.append(source)
        name=" / ".join(item["names"])
        price=" / ".join(item["prices"])
        grouped_results[code].append([day,label,name,price," | ".join(item["details"]),lookup[source]])
        alias_map[code].update(item["names"]+list(item["aliases"]))
        counts[label]+=1
    output.mkdir(parents=True,exist_ok=True)
    if not grouped_results:
        raise ValueError("No dated records recovered")
    with (output/"drug-amendments.tmp.gz").open("wb") as fp,gzip.GzipFile(fileobj=fp,mode="wb",mtime=0) as stream:
        for code,ev in sorted(grouped_results.items()):
            name=ev[-1][2]
            stream.write(encode({"code":code,"name":name,"kind":"약제","aliases":sorted(alias_map[code]-{name}),"events":ev})+b"\n")
    coverage={"scannedFiles":len(paths),"recordBearingFiles":len({s[0] for s in sources}),"codes":len(grouped_results),
              "eventTypes":counts,"dates":{k:[min(e[0] for ev in grouped_results.values() for e in ev if e[1]==k),
                  max(e[0] for ev in grouped_results.values() for e in ev if e[1]==k)] for k in counts},
              "excluded":dict(skipped),"review":errors,"legacyReview":legacy_review}
    (output/"drug-amendment-sources.json").write_bytes(encode(sources))
    (output/"drug-amendment-coverage.json").write_bytes(encode(coverage))
    (output/"drug-amendments.tmp.gz").replace(output/"drug-amendments.jsonl.gz")
    print(json.dumps(coverage,ensure_ascii=False),flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for key in ("sources","notices","out"):
        p.add_argument("--"+key,type=Path,required=True)
    a=p.parse_args()
    build(a.sources,a.notices,a.out)
