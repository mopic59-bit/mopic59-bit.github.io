"""Index the attachment links shown in the official HIRA notice register."""
import argparse
import concurrent.futures as futures
import gzip
import html
import json
import re
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

HOST="www.hira.or.kr"
CALL=re.compile(r"""downLoadBbs\(\s*['"](\d+)['"]\s*,\s*['"](\d+)['"]\s*,\s*['"](\d+)['"]\s*,\s*['"](\d+)['"]\s*\)""",re.I)
KINDS={"zip","xls","xlsx","xlsm","xlsb","csv"}
LI=re.compile(r"<li\b[^>]*>(?:(?!<li\b).)*?</li>",re.S|re.I)
TAGS=re.compile(r"<[^>]+>")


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
        if ext and not name.lower().endswith("."+ext):name+="."+ext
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


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("register",type=Path)
    p.add_argument("out",type=Path)
    p.add_argument("--workers",type=int,default=3)
    p.add_argument("--slice",type=int,default=0)
    p.add_argument("--parts",type=int,default=1)
    a=p.parse_args()
    if a.parts<1 or not 0<=a.slice<a.parts:p.error("Invalid partition")
    notices=json.loads(gzip.decompress(a.register.read_bytes()))[a.slice::a.parts]
    a.out.mkdir(parents=True,exist_ok=True)
    collected={}
    with futures.ThreadPoolExecutor(max_workers=a.workers) as pool:
        for idx,(key,items,status) in enumerate(pool.map(inspect,notices),1):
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
