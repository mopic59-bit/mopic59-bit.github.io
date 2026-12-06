"""Index the attachment links shown in the official HIRA notice register."""
import argparse
import concurrent.futures as futures
import gzip
import html
import hashlib
import json
import re
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import Request, urlopen

HOST="www.hira.or.kr"
CALL=re.compile(r"""downLoadBbs\(\s*['"](\d+)['"]\s*,\s*['"](\d+)['"]\s*,\s*['"](\d+)['"]\s*,\s*['"](\d+)['"]\s*\)""",re.I)
KINDS={"zip","xls","xlsx","xlsm","xlsb","csv"}
LI=re.compile(r"<li\b[^>]*>(?:(?!<li\b).)*?</li>",re.S|re.I)
TAGS=re.compile(r"<[^>]+>")


def display_filename(name):
    if name and not name.isascii():
        try:
            corrected = name.encode("latin1").decode("utf8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            return name
        if re.search(r"[가-힣]", corrected):
            return corrected
    return name


def extract(body):
    items=[]
    content=body.decode("utf-8","replace")
    for li in LI.findall(content):
        call=CALL.search(html.unescape(li))
        if not call:continue
        icon=re.search(r"icon-file-([a-z0-9]+)",li,re.I)
        ext=icon.group(1).lower() if icon else ""
        before=re.split(r"<a\s",li,maxsplit=1,flags=re.I)[0]
        name=" ".join(html.unescape(TAGS.sub(" ",before)).split())
        if ext and ext != "etc" and not name.lower().endswith("."+ext):name+="."+ext
        args=dict(zip(("apndNo","apndBrdBltNo","apndBrdTyNo","apndBltNo"),call.groups()))
        url="https://"+HOST+"/bbs/bbsCDownLoad.do?"+urlencode(args)
        items.append([name or "첨부파일",ext,url])
    return items, "보험인정기준 상세내용" in content or "첨부파일" in content


def inspect(notice):
    key=notice["category"]+"/"+notice["id"]
    if urlsplit(notice["url"]).hostname!=HOST:return key,[],"공식 주소 확인 필요"
    for attempt in range(3):
        try:
            with urlopen(Request(notice["url"],headers={"User-Agent":"HIRA code history archive/1.0","Accept-Language":"ko"}),timeout=25) as response:
                result,valid=extract(response.read(4_000_000))
            return key,result,"확인" if result else ("첨부 미표시" if valid else "페이지 확인 필요")
        except Exception as exc:
            if isinstance(exc,HTTPError) and exc.code in (400,403,404):return key,[],f"HTTP {exc.code}"
            if attempt==2:return key,[],str(exc)[:100]
            time.sleep(1+attempt)


def indexed_notice(row, prior, pins):
    key = row["category"] + "/" + row["id"]
    previous = prior.get(key)
    if previous and (previous[1] or previous[0] == "첨부 미표시"):
        for item in previous[1]:
            if item[1] == "etc" and item[0].endswith(".etc"):
                item[0] = item[0][:-4] or "첨부파일"
        return key, previous[1], previous[0]
    files = []
    if row["category"] == "약제":
        for digest, link in pins.get(row["id"], []):
            try:
                req = Request(link, headers={"User-Agent":"HIRA public source check/1.0","Referer":row["url"]})
                with urlopen(req, timeout=40) as response:
                    if urlsplit(response.geturl()).netloc != HOST:
                        raise ValueError("Unexpected attachment host")
                    name = display_filename(response.headers.get_filename())
                    sha = hashlib.sha256()
                    for block in iter(lambda: response.read(256 * 1024), b""):
                        sha.update(block)
                if sha.hexdigest() == digest:
                    label = name or row["title"]
                    ext = Path(label).suffix.lower().lstrip(".")
                    files.append([label,ext,link])
            except (ValueError, OSError):
                continue
    if files:
        return key, files, "원본 검증"
    result = inspect(row)
    if not result[1] and result[2] == "HTTP 400" and "/bbsDummyKR.do?" in row["url"]:
        retry = inspect({**row,"url":row["url"].replace("/bbsDummyKR.do?","/bbsDummy.do?")})
        if retry[1]:
            return retry
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("register",type=Path)
    p.add_argument("out",type=Path)
    p.add_argument("--workers",type=int,default=3)
    p.add_argument("--slice",type=int,default=0)
    p.add_argument("--parts",type=int,default=1)
    p.add_argument("--reuse",type=Path)
    p.add_argument("--drug-pins",type=Path)
    p.add_argument("--drug-audit",type=Path)
    a=p.parse_args()
    if a.parts<1 or not 0<=a.slice<a.parts:p.error("Invalid partition")
    notices=json.loads(gzip.decompress(a.register.read_bytes()))[a.slice::a.parts]
    a.out.mkdir(parents=True,exist_ok=True)
    prior=json.loads(gzip.decompress(a.reuse.read_bytes())) if a.reuse else {}
    direct=json.loads(a.drug_pins.read_bytes()) if a.drug_pins else {}
    if a.drug_audit:
        for r in json.loads(gzip.decompress(a.drug_audit.read_bytes())):
            for _,url,sha in r["fetched"]:
                if sha in r["hashes"]:
                    direct[sha]=url
    pins={}
    for sha,link in direct.items():
        u=urlsplit(link)
        if (u.scheme,u.netloc,u.path)!=("https",HOST,"/bbs/bbsCDownLoad.do"):
            raise ValueError("Invalid official attachment URL")
        post=parse_qs(u.query)["apndBrdBltNo"][0]
        pins.setdefault(post,[]).append((sha,link))
    collected={}
    with futures.ThreadPoolExecutor(max_workers=a.workers) as pool:
        for idx,(key,items,status) in enumerate(pool.map(lambda row:indexed_notice(row,prior,pins),notices),1):
            collected[key]=[status,items]
            if idx%100==0:print(f"Notices checked: {idx}/{len(notices)}",flush=True)
    arr=json.dumps(collected,ensure_ascii=False,separators=(",",":")).encode()
    (a.out/f"links-{a.slice}.bin").write_bytes(gzip.compress(arr,mtime=0))
    stats=Counter(status for status,_ in collected.values())
    summary=dict(checked=len(collected),withFiles=sum(bool(x[1]) for x in collected.values()),
        files=sum(len(x[1]) for x in collected.values()),tables=sum(f[1] in KINDS for x in collected.values() for f in x[1]),
        statuses=dict(stats),checkedAt=datetime.now(timezone.utc).isoformat())
    (a.out/f"check-{a.slice}.json").write_text(json.dumps(summary,ensure_ascii=False),encoding="utf8")
    print(summary,flush=True)


if __name__=="__main__":
    main()
