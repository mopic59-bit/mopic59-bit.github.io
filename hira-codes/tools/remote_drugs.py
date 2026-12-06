"""Rebuild the HIRA drug index from public HIRA HTTPS attachments.

python tools/remote_drugs.py --register data/notices-....bin --out intermediate [--quick]
The pinned audit contains worksheet metadata and hashes. Raw workbooks are fetched from
HIRA. The cache is content-addressed and verified before reuse. Dependencies: openpyxl,
xlrd, lxml and adjacent export_drugs, rebuild_drug_seed, extract_drug_amendments modules.
"""
import argparse
import collections
import concurrent.futures
import datetime as dt
import gzip
import hashlib
import html
import io
import json
import os
import re
import shutil
import tempfile
import threading
import time
import zipfile
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

import openpyxl

from export_drugs import convert_product, export, read_public_master
from rebuild_drug_seed import rebuild
from extract_drug_amendments import build as build_amendments

TOOLS = Path(__file__).resolve().parent
HOST = "www.hira.or.kr"
BASE = "https://" + HOST
CALL = re.compile(r"""downLoadBbs\(\s*['"](\d+)['"]\s*,\s*['"](\d+)['"]\s*,\s*['"](\d+)['"]\s*,\s*['"](\d+)['"]\s*\)""",re.I)
LI = re.compile(r"<li\b[^>]*>(?:(?!<li\b).)*?</li>", re.S | re.I)
PARAMS = ("apndNo", "apndBrdBltNo", "apndBrdTyNo", "apndBltNo")


def store(path, obj):
    data = json.dumps(obj,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode()
    path.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
        f.write(data)
        temp = Path(f.name)
    os.replace(temp,path)


def fingerprint(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()


def safe_name(name):
    if not name or Path(name).name!=name or "/" in name or "\\" in name or name in {".",".."}:
        raise ValueError("Invalid attachment basename")
    return name


def official(url):
    parts=urlsplit(url)
    if parts.scheme!="https" or parts.hostname not in {HOST,"hira.or.kr"} or parts.username or parts.password or parts.port not in (None,443):
        raise ValueError("Only public HTTPS HIRA addresses are supported")
    return url


class OfficialRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return super().redirect_request(req,fp,code,msg,headers,official(newurl))


def fetch(url, referer=None, limit=160*1024*1024):
    headers={"User-Agent":"Mozilla/5.0 (compatible; HIRA public code archive/1.0)","Accept-Language":"ko"}
    if referer:
        headers["Referer"]=official(referer)
    for attempt in range(3):
        try:
            with build_opener(OfficialRedirect()).open(Request(official(url),headers=headers),timeout=35) as r:
                data=r.read(limit+1)
                if not data or len(data)>limit:
                    raise ValueError("Invalid HIRA response size")
                return data
        except OSError:
            if attempt==2:
                raise
            time.sleep(1.5*(attempt+1))


def attachments(page):
    body=html.unescape(page.decode("utf-8","replace"))
    result={}
    for li in LI.findall(body):
        hit=CALL.search(li)
        if not hit:
            continue
        before=re.split(r"<a\b",li,maxsplit=1,flags=re.I)[0]
        name=" ".join(re.sub("<[^>]+>"," ",before).split())
        ext=re.search("icon-file-([a-z0-9]+)",li,re.I)
        result[hit.groups()]=(name,ext[1].lower() if ext else "")
    for hit in CALL.finditer(body):
        result.setdefault(hit.groups(),("첨부파일",""))
    return [(name,ext,BASE+"/bbs/bbsCDownLoad.do?"+urlencode(dict(zip(PARAMS,args))))
            for args,(name,ext) in result.items()]


class Cache:
    def __init__(self, root):
        self.root=root
        self.root.mkdir(parents=True,exist_ok=True)
        self.checked=set()
        self.lock=threading.Lock()

    def locate(self, sha):
        if not re.fullmatch(r"[a-f0-9]{64}",sha):
            raise ValueError("Invalid SHA-256")
        p=self.root/sha[:2]/sha
        if not p.exists():
            return None
        with self.lock:
            if sha not in self.checked:
                if fingerprint(p)!=sha:
                    raise ValueError("Corrupt cached object "+sha)
                self.checked.add(sha)
        return p

    def insert(self,data):
        sha=hashlib.sha256(data).hexdigest()
        path=self.locate(sha)
        if not path:
            path=self.root/sha[:2]/sha
            path.parent.mkdir(parents=True,exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
                f.write(data)
                tmp=Path(f.name)
            os.replace(tmp,path)
            with self.lock:
                self.checked.add(sha)
        return sha,path


def stage(src,dest):
    if dest.exists():
        if not os.path.samefile(src,dest) and fingerprint(src)!=fingerprint(dest):
            raise ValueError("Different originals have the same requested filename: "+dest.name)
        return
    try:
        os.link(src,dest)
    except OSError:
        shutil.copyfile(src,dest)


def pins(snapshot,cache,originals,direct=None):
    files={f["sha"].lower():safe_name(f["file"]) for f in snapshot["files"]}
    matches={}
    for sha in files:
        obj=cache.locate(sha)
        if obj:
            matches[sha]=obj
    trace=[]
    if len(matches)<len(files):
        url=official(snapshot["url"])
        tried=set()
        remarks=[]
        def check(name,ext,link):
            if link in tried:
                return
            tried.add(link)
            if ext in {"pdf","hwp","hwpx","doc","docx","ppt","jpg","png"}:
                return
            try:
                data=fetch(link,url)
            except Exception as exc:
                remarks.append(f"{link}: {exc}")
                return
            sha=hashlib.sha256(data).hexdigest()
            trace.append([name,link,sha])
            if sha not in files:
                remarks.append(f"{link}: {len(data)} bytes, sha256={sha}, magic={data[:8].hex()}")
                return
            _,obj=cache.insert(data)
            matches[sha]=obj
        for sha in files:
            if sha in matches:
                continue
            link=(direct or {}).get(sha)
            if link:
                check("첨부 원본 URL","",link)
        if len(matches)<len(files) and int(snapshot["id"])>=1703:
            # Recent monthly posts in this board conventionally number the public
            # workbook 1; a number is only accepted when its content matches the pin.
            for ordinal in range(1,4):
                args=(ordinal,snapshot["id"],1,59)
                check("최근 게시물 첨부 후보","",BASE+"/bbs/bbsCDownLoad.do?"+urlencode(dict(zip(PARAMS,args))))
                if len(matches)==len(files):
                    break
        if len(matches)<len(files):
            try:
                page=fetch(url,limit=5_000_000)
                items=attachments(page)
                remarks.append(f"detail HTTP body {len(page)} bytes, {len(items)} parsed attachments")
                for name,ext,link in items:
                    check(name,ext,link)
                    if len(matches)==len(files):
                        break
            except Exception as exc:
                remarks.append(f"detail: {exc}")
    if set(matches)!=set(files):
        raise ValueError("게시물 첨부에서 기대 SHA-256 미확인: "+",".join(sorted(set(files)-set(matches)))+"; "+"; ".join(remarks[:5]))
    for sha,obj in matches.items():
        stage(obj,originals/files[sha])
    return dict(id=snapshot["id"],date=snapshot["date"],url=snapshot["url"],hashes=list(files),fetched=trace)


def public_book(path):
    with path.open("rb") as f:
        signature=f.read(8)
    if signature==bytes.fromhex("d0cf11e0a1b11ae1"):
        return ".xls"
    if signature[:2]==b"PK":
        with zipfile.ZipFile(path) as z:
            if "xl/workbook.xml" in z.namelist():
                return ".xlsx"
    return None


def available_books(notice,cache,folder):
    url=official(notice["url"])
    result=[]
    seen=set()
    unreadable=[]
    early_file=TOOLS/"drug-early-official.json"
    recorded=json.loads(early_file.read_bytes()) if early_file.exists() else []
    known=[(n,"etc",u,h) for pid,n,u,h in recorded if str(pid)==str(notice["id"])]
    choices=known or [(n,e,u,None) for n,e,u in attachments(fetch(url,limit=5_000_000))]
    for name,ext,link,expected in choices:
        if ext and ext not in {"xls","xlsx","zip","etc","exe"}:
            continue
        if "인가자용" in name and "비인가자" not in name:
            continue
        obj=cache.locate(expected) if expected else None
        if obj is None:
            data=fetch(link,url)
            if expected and hashlib.sha256(data).hexdigest()!=expected:
                raise ValueError("기대 SHA-256 불일치: "+link)
            sha,obj=cache.insert(data)
        else:
            sha=expected
        if sha in seen:
            continue
        seen.add(sha)
        suffix=public_book(obj)
        items=[]
        if suffix:
            items.append((name,sha,obj,suffix))
        elif zipfile.is_zipfile(obj):
            # Legacy HIRA .exe/.etc files may be ZIPs with a DOS self-extracting
            # prefix. Read spreadsheet members by stream without executing them.
            with zipfile.ZipFile(obj) as archive:
                members=[m for m in archive.infolist() if not m.is_dir() and m.filename.lower().endswith((".xls",".xlsx"))]
                if sum(m.file_size for m in members)>220*1024*1024:
                    raise ValueError("Excel archive exceeds decompression limit")
                for m in members:
                    subsha,subobj=cache.insert(archive.read(m))
                    subsuffix=public_book(subobj)
                    if subsuffix:
                        member=m.filename.replace("\\","/").split("/")[-1]
                        if not (m.flag_bits & 0x800):
                            try:
                                member=member.encode("cp437").decode("cp949")
                            except UnicodeError:
                                pass
                        items.append((name+"_"+member,subsha,subobj,subsuffix))
        if not items:
            if not zipfile.is_zipfile(obj):
                with obj.open("rb") as raw:
                    if raw.read(2)==b"MZ":
                        unreadable.append(sha)
            continue
        prefix=notice.get("effective") or notice.get("posted") or ""
        if not re.fullmatch(r"\d{4}-\d\d-\d\d",prefix):
            raise ValueError("날짜 식별자 없음")
        attachment_id=parse_qs(urlsplit(link).query)["apndNo"][0]
        for inner_name,inner_sha,inner_obj,inner_suffix in items:
            normal=re.sub(r"[\\/:*?\"<>|\x00-\x1f]","_",inner_name).strip().rstrip(".")
            normal=re.sub(r"(?i)\.xlsx?$","",normal)
            while len(normal.encode())>145:
                normal=normal[:-1]
            dest=folder/(prefix+"_"+str(notice["id"])+"_"+attachment_id+"_"+normal+inner_suffix)
            stage(inner_obj,dest)
            result.append((dest,inner_sha,link,sha))
    if not result and unreadable:
        raise ValueError("ZIP 호환성이 없는 구형 실행형 압축파일이므로 표를 읽지 못했습니다. 원본 SHA-256 "+", ".join(unreadable))
    return result


def quick_export(snapshots,root,out,asof):
    products={}
    old={}
    sources=[]
    actions=[]
    for sid,s in enumerate(snapshots):
        f=s["files"][0]
        sh,states,later=read_public_master(root/f["file"],s["date"])
        if sh!=f["sheet"] or len(states)!=s["count"]:
            raise ValueError("Quick master validation failed: "+s["id"])
        sources.append([f["file"],sh,s["url"]])
        actions.append((s["date"],sid,True,states))
        actions.extend((at,sid,False,group) for at,group in later.items())
    for at,sid,full,states in sorted(actions,key=lambda a:(a[0],a[1])):
        if full:
            for code in old.keys()-states.keys():
                p=products[code]
                p["events"].append([at,"delete",sid,None])
                p["active"]=False
        for code,state in states.items():
            p=products.setdefault(code,dict(code=code,scope="drug",aliases=[],events=[],last=None,active=False))
            kind=None
            if not full:
                kind="scheduled" if at>asof else "dated_add"
            elif code not in old:
                kind="baseline" if not old else ("readd" if p["events"] else "add")
            elif old[code]!=state:
                kind="change"
            if kind:
                p["events"].append([at,kind,sid,state])
            if at<=asof:
                p.update(last=at,active=True)
        if full:
            old=dict(states)
        elif at<=asof:
            old.update(states)
    name=out/"drug.jsonl.gz"
    with (out/"drug.tmp.gz").open("wb") as fp,gzip.GzipFile(fileobj=fp,mode="wb",mtime=0,compresslevel=6) as gz:
        for code in sorted(products):
            row=convert_product(products[code])
            gz.write(json.dumps(row,ensure_ascii=False,separators=(",",":")).encode()+b"\n")
    store(out/"drug-sources.json",sources)
    os.replace(out/"drug.tmp.gz",name)
    return len(products),sum(len(p["events"]) for p in products.values())


def manifest_book(snaps,path):
    wb=openpyxl.Workbook()
    ws=wb.active
    ws.title="posts"
    ws.append(["category","적용일","title","post id","source URL"])
    for s in snaps:
        ws.append(["약제",s["date"],s["title"],s["id"],s["url"]])
    wb.save(path)
    wb.close()


def parallel(items,workers,operation,gaps,stage_name):
    results={}
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        futures={pool.submit(operation,item):item for item in items}
        for i,future in enumerate(concurrent.futures.as_completed(futures),1):
            item=futures[future]
            try:
                results[str(item["id"])]=future.result()
            except Exception as exc:
                gaps.append(dict(stage=stage_name,id=str(item["id"]),url=item.get("url"),reason=str(exc)[:1200]))
                if stage_name=="master":
                    print(f"master {item['id']}: {str(exc)[:900]}",flush=True)
            if i%25==0 or i==len(items):
                print(f"{stage_name}: {i}/{len(items)}",flush=True)
    return results


def run(a):
    coverage=json.loads(a.coverage.read_bytes())
    raw=a.register.read_bytes()
    register=json.loads(gzip.decompress(raw) if raw[:2]==b"\x1f\x8b" else raw)
    if not isinstance(register,list):
        raise ValueError("Expected an array of official notices")
    requested=sorted(coverage["snapshots"],key=lambda s:(s["date"],int(s["id"])))
    if a.quick:
        requested=[s for s in requested if s["scope"]=="drug"][-3:]
    asof=a.as_of or coverage.get("asOf") or dt.date.today().isoformat()
    dt.date.fromisoformat(asof)
    out=a.out.resolve()
    out.mkdir(parents=True,exist_ok=True)
    cache=Cache(a.cache or out.parent/".hira-drug-objects")
    gaps=[]
    status=dict(mode="quick" if a.quick else "full",state="started",asOf=asof,
                requestedMasters=len(requested),verifiedMasters=0,notes=[],gapsFile="drug-gaps.json")
    try:
        with tempfile.TemporaryDirectory(prefix="hira-drug-",dir=out.parent) as tmp:
            tmp=Path(tmp)
            masters=tmp/"masters"
            masters.mkdir()
            linkfile=TOOLS/"drug-official-links.json"
            direct=json.loads(linkfile.read_bytes()) if linkfile.is_file() else {}
            verified=parallel(requested,a.workers,lambda s:pins(s,cache,masters,direct),gaps,"master")
            accepted=[s for s in requested if str(s["id"]) in verified]
            status["verifiedMasters"]=len(accepted)
            status["missingMasters"]=len(requested)-len(accepted)
            store(out/"drug-master-verification.json",list(verified.values()))
            if not accepted:
                raise RuntimeError("검증된 공식 전체 목록을 확보하지 못했습니다")
            latest=max(s["date"] for s in accepted)
            status.update(first=accepted[0]["date"],latest=latest)
            if asof<latest:
                raise ValueError("--as-of must be on or after the last selected master")
            early=[s for s in accepted if s["date"]<="2026-10-01"]
            supplement=[s for s in accepted if s["date"]>"2026-10-01"]
            if a.quick:
                codes,events=quick_export(accepted,masters,out,asof)
            else:
                if not any(s["scope"]=="drug" for s in early):
                    raise RuntimeError("과거 전체 목록 확보 실패")
                # Herb delta notices require their preceding full list.
                if any(s["scope"]=="herb" and s not in accepted for s in requested):
                    if any(s["scope"]=="herb" and all("별지" in f["sheet"] for f in s["files"]) for s in accepted):
                        raise RuntimeError("한약제제 부분 개정의 선행 자료 누락: 전체 이력 갱신 보류")
                if not any(s["scope"]=="herb" for s in early):
                    raise RuntimeError("과거 한약제제 전체 목록 확보 실패")
                seed=tmp/"seed"
                subset=tmp/"coverage.json"
                store(subset,{"snapshots":early})
                rebuild(subset,masters,seed,"2026-10-01")
                projected=tmp/"manifest.xlsx"
                manifest_book(supplement,projected)
                export(seed,masters,projected,out,asof)
                final=json.loads((out/"drug-coverage.json").read_bytes())
                codes,events=final["products"],final["events"]
            notes=[f"공식 약제 목록 {len(accepted):,}개를 원본 SHA-256과 대조했습니다. 자료 기준일은 {accepted[0]['date']}부터 {latest}까지입니다.",
                   "목록 추가·변경·제외는 수록본 간 비교입니다. 약가유연계약 약제의 별도 합의금액은 공개자료에서 확인할 수 없습니다."]
            if a.quick:
                notes.append("최근 전체 목록으로 만든 우선 공개본입니다. 첫 목록의 기존 제품은 최초 관측으로 표시합니다.")
            if status["missingMasters"]:
                notes.append(f"확보하지 못한 목록 {status['missingMasters']}개 구간에서는 개별 품목의 실제 변경일 확인이 필요합니다.")
            status.update(state="partial" if status["missingMasters"] else "verified",notes=notes,codes=codes,events=events)
            store(out/"drug-status.json",status)
            store(out/"drug-gaps.json",gaps)
            if not a.quick and not a.no_amendments:
                directory=tmp/"amendments"
                directory.mkdir()
                early_ids={"47233","47235","47242","47247","47250","48036","48372"}
                candidates=[n for n in register if n.get("category")=="약제" and "/rc/" in n.get("url","")
                            and str(n["id"])!="47126"
                            and (str(n["id"]) in early_ids or
                                 ((n.get("attachmentHint") in {"xls","xlsx","zip"} or re.search("약가[파화]일",str(n.get("title"))))
                                  and re.search("급여.{0,5}목록|약가파일|약가화일",str(n.get("title")))))
                            and not re.search("의견조회|행정예고|의견수렴|퇴장방지",str(n.get("title")))]
                candidates.sort(key=lambda n:(str(n["id"]) in early_ids,n.get("posted",""),str(n["id"])),reverse=True)
                total=len(candidates)
                if a.annex_limit:
                    candidates=candidates[:a.annex_limit]
                def acquire(n):
                    books=available_books(n,cache,directory)
                    if not books:
                        raise ValueError("분석 가능한 공개 XLS/XLSX 첨부 미확보")
                    return [[p.name,member_sha,url,archive_sha] for p,member_sha,url,archive_sha in books]
                annex=parallel(candidates,a.workers,acquire,gaps,"amendment")
                register_file=tmp/"notices.json"
                store(register_file,register)
                status.update(annexCandidates=total,annexRequested=len(candidates),annexAcquired=len(annex))
                store(out/"drug-amendment-verification.json",annex)
                if annex:
                    try:
                        build_amendments(directory,register_file,out)
                        facts=json.loads((out/"drug-amendment-coverage.json").read_bytes())
                        status["annexCodes"]=facts["codes"]
                        status["annexDates"]=facts["dates"]
                        status["notes"].append(f"개정자료의 명시적 시행일 및 이전 약가파일의 적용기록 {sum(facts['eventTypes'].values()):,}건을 별도로 추출했습니다.")
                        if facts["dates"]:
                            bounds=list(facts["dates"].values())
                            status["notes"].append(f"추가 고시·약가파일에서 확인한 날짜는 {min(b[0] for b in bounds)}부터 {max(b[1] for b in bounds)}까지이며, 기간 중 자료 공백이 있습니다.")
                    except ValueError as exc:
                        gaps.append(dict(stage="amendment-index",reason=str(exc)))
                if len(annex)<total:
                    status["notes"].append(f"추가 개정자료 후보 {total:,}개 중 {len(annex):,}개 게시물에서 원본 엑셀을 확보했습니다.")
    except Exception as exc:
        status.update(state="failed")
        status["notes"].append("공식 약제 자료를 모두 처리하지 못했습니다. 누락 사유는 drug-gaps.json에서 확인할 수 있습니다.")
        gaps.append(dict(stage="build",reason=str(exc)[:500]))
        raise
    finally:
        status["gapCount"]=len(gaps)
        store(out/"drug-status.json",status)
        store(out/"drug-gaps.json",gaps)
        print(json.dumps(status,ensure_ascii=False),flush=True)


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--register",type=Path,required=True)
    ap.add_argument("--out",type=Path,required=True)
    ap.add_argument("--quick",action="store_true")
    ap.add_argument("--coverage",type=Path,default=TOOLS/"audit"/"drug-coverage.json")
    ap.add_argument("--cache",type=Path)
    ap.add_argument("--workers",type=int,choices=range(1,9),default=3)
    ap.add_argument("--as-of",help="Korean calendar date for future listing flags; defaults to pinned audit asOf.")
    ap.add_argument("--no-amendments",action="store_true")
    ap.add_argument("--annex-limit",type=int,default=0,help="Maximum number of amendment notices; 0 means all.")
    args=ap.parse_args()
    if args.annex_limit<0:
        ap.error("--annex-limit must be nonnegative")
    run(args)
