"""Download original HIRA attachments to the category archive folders and resume by URL."""
import argparse
from contextlib import closing
import csv
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile
import time
from urllib.parse import parse_qs, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from index_attachments import display_filename, inspect

FOLDERS = {"약제":"약품급여목록표","행위":"행위 코드","치료재료":"재료 코드","포괄수가(DRG)":"포괄수가(DRG)"}
DATA = Path(__file__).resolve().parents[1] / "data"


def official(url):
    u = urlsplit(url)
    if u.scheme!="https" or u.hostname!="www.hira.or.kr" or u.username or u.password or u.port not in (None,443):
        raise ValueError("심평원 공식 주소 확인 필요")
    return url


class OfficialRedirect(HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        return super().redirect_request(req,fp,code,msg,headers,official(newurl))


OPENER = build_opener(OfficialRedirect())


def signature(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream,"sha256").hexdigest()


def clean(label):
    value = re.sub(r'[\x00-\x1f<>:"/\\|?*]',"_",label).strip(". ")
    return value.encode("utf8")[:155].decode("utf8","ignore").strip(". ") or "첨부"


def download(row,item,folder):
    label,ext,url=item
    u=urlsplit(official(url))
    query=parse_qs(u.query)
    if u.path!="/bbs/bbsCDownLoad.do" or query.get("apndBrdBltNo")!=[row["id"]] or not re.fullmatch(r"\d+",query.get("apndNo",[""])[0]):
        raise ValueError("게시물과 첨부 식별자 불일치")
    original=official(row["url"])
    fd,tmpname=tempfile.mkstemp(prefix=".hira-",suffix=".part",dir=folder)
    os.close(fd)
    tmp=Path(tmpname)
    try:
        req=Request(url,headers={"User-Agent":"HIRA public source archive/1.0","Referer":original})
        digest=hashlib.sha256()
        with OPENER.open(req,timeout=90) as response,tmp.open("wb") as out:
            official(response.geturl())
            if response.headers.get_content_type()=="text/html":
                raise ValueError("HTML 안내 페이지 응답")
            disposition=display_filename(response.headers.get_filename())
            for block in iter(lambda:response.read(1024*1024),b""):
                out.write(block)
                digest.update(block)
            expected=response.headers.get("Content-Length")
        size=tmp.stat().st_size
        with tmp.open("rb") as stream: first=stream.read(1024).lstrip().lower()
        if not size or (expected and int(expected)!=size) or first.startswith((b"<!doctype html",b"<html")):
            raise ValueError("파일 누락 또는 불완전한 첨부")
        sha=digest.hexdigest()
        for existing in folder.glob("*"+row["id"]+"*"):
            if existing.is_file() and existing.stat().st_size==size and signature(existing)==sha:
                return existing,size,sha
        name=clean(disposition or label)
        stamp=row["effective"] or row["posted"]
        target=folder/(stamp+"_"+row["id"]+"_"+query["apndNo"][0]+"_"+name)
        if target.exists():
            target=target.with_name(target.stem+"_"+sha[:12]+target.suffix)
        if target.exists() and signature(target)!=sha:
            raise ValueError("기존 파일 이름 충돌")
        if not target.exists():
            try:
                os.link(tmp,target)
            except FileExistsError:
                if signature(target)!=sha:raise ValueError("동시 다운로드 중 파일 이름 충돌")
            except OSError:
                # Reserve this exact name before replacing it on filesystems without hardlinks.
                with target.open("xb"): pass
                os.replace(tmp,target)
        return target,size,sha
    finally:
        tmp.unlink(missing_ok=True)


def verified_local_original(row, folder, expected_hash):
    if not expected_hash:
        return None
    for name in row.get("localFiles", ()):
        if name != Path(name).name:
            continue
        candidate = folder / name
        if candidate.is_file() and signature(candidate) == expected_hash:
            return candidate
    return None


def run(args):
    root=args.root.resolve()
    root.mkdir(parents=True,exist_ok=True)
    coverage=json.loads((DATA/"coverage.json").read_bytes())
    rows=json.loads(gzip.decompress((DATA/coverage["board"]).read_bytes()))
    pins_file=Path(__file__).with_name("drug-attachment-checksums.json")
    verified_hashes=json.loads(pins_file.read_bytes()) if pins_file.is_file() else {}
    links_path=DATA/coverage.get("attachmentFile","official-attachments.bin")
    links=json.loads(gzip.decompress(links_path.read_bytes())) if links_path.is_file() else {}
    with closing(sqlite3.connect(root/"hira-source-downloads.sqlite",timeout=60)) as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS downloads(url TEXT PRIMARY KEY,id TEXT,category TEXT,name TEXT,path TEXT,bytes INTEGER,sha256 TEXT,status TEXT)")
        count=0
        for row in sorted(rows,key=lambda x:(x["posted"],x["id"])):
            if args.category and row["category"]!=args.category: continue
            if args.from_year and int(row["posted"][:4])<args.from_year: continue
            if args.until_year and int(row["posted"][:4])>args.until_year: continue
            folder=root/FOLDERS[row["category"]]
            folder.mkdir(exist_ok=True)
            status,items=links.get(row["category"]+"/"+row["id"],["",[]])
            if not items and status!="첨부 미표시":
                _,items,status=inspect(row)
            if not items:
                conn.execute("INSERT OR REPLACE INTO downloads VALUES (?,?,?,?,?,?,?,?)",(row["url"],row["id"],row["category"],row["title"],"",0,"",status))
                conn.commit()
            for item in items:
                label,ext,url=item
                old=conn.execute("SELECT path,bytes,sha256 FROM downloads WHERE url=? AND status='완료'",(url,)).fetchone()
                if old:
                    file=root/old[0]
                    if file.is_file() and file.stat().st_size==old[1] and (not args.verify or signature(file)==old[2]):continue
                pinned=verified_hashes.get(url)
                existing=verified_local_original(row,folder,pinned)
                if existing is not None:
                    conn.execute("INSERT OR REPLACE INTO downloads VALUES (?,?,?,?,?,?,?,?)",
                                 (url,row["id"],row["category"],label,existing.relative_to(root).as_posix(),
                                  existing.stat().st_size,pinned,"완료"))
                    conn.commit()
                    continue
                name=""; size=0; sha=""
                for attempt in range(3):
                    try:
                        file,size,sha=download(row,item,folder)
                        name=file.relative_to(root).as_posix()
                        status="완료"
                        break
                    except (ValueError,OSError) as exc:
                        status=f"{type(exc).__name__}: {exc}"
                        if attempt<2:time.sleep(1+attempt)
                conn.execute("INSERT OR REPLACE INTO downloads VALUES (?,?,?,?,?,?,?,?)",(url,row["id"],row["category"],label,name,size,sha,status))
                conn.commit()
                count+=1
                print(row["category"],row["id"],status,label,flush=True)
                if args.limit and count>=args.limit:break
            if args.limit and count>=args.limit:break
        report=root/"hira-source-downloads.csv"
        with report.open("w",encoding="utf-8-sig",newline="") as stream:
            writer=csv.writer(stream)
            writer.writerow(["공식 주소","게시물","분류","첨부","저장 경로","바이트","SHA-256","상태"])
            for line in conn.execute("SELECT * FROM downloads ORDER BY category,id,url"):
                writer.writerow(["'"+v if isinstance(v,str) and v.startswith(("=","@","+","-","\t","\r")) else v for v in line])
        print(report)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("root",type=Path,help="수가 원본 폴더들의 상위 경로")
    p.add_argument("--category",choices=FOLDERS)
    p.add_argument("--from-year",type=int)
    p.add_argument("--until-year",type=int)
    p.add_argument("--limit",type=int,help="이번 실행에서 받을 최대 첨부 수")
    p.add_argument("--verify",action="store_true",help="완료 파일의 SHA-256도 재검증")
    run(p.parse_args())
