"""Add newly posted 행위 수가파일 notices to the published history without a full rebuild.

python tools/add_fee_posts.py --work /tmp/add 53251
python tools/add_fee_posts.py --work /tmp/add --new      # 행위 notices newer than the newest one in the data

Downloads the official attachments, reads the 신설·변경·삭제·정정 sheets (전체판 sheets are
left to current_lists.py) and writes data/pending/fee-<post>.json.gz. normalize.py fee merges
those files into the history and skips posts that are already part of it.
"""
import argparse
from contextlib import closing
import gzip
import json
from pathlib import Path
import re
import sqlite3
import sys

HERE = Path(__file__).resolve().parent
DATA = HERE.parent / "data"
sys.path.insert(0, str(HERE))

import remote_fees  # noqa: E402

POST = re.compile(r"brdBltNo=(\d+)")


def register():
    board = json.loads((DATA / "coverage.json").read_bytes())["board"]
    return json.loads(gzip.decompress((DATA / board).read_bytes()))


def known_posts():
    meta = json.loads((DATA / "fee.json").read_bytes())
    sources = json.loads(gzip.decompress((DATA / meta["sources"]).read_bytes()))
    posts = {m.group(1) for s in sources if (m := POST.search(s[2] or ""))}
    posts.update(p.stem.split("-")[1].split(".")[0] for p in (DATA / "pending").glob("fee-*.json.gz"))
    return posts


def add(notice, work):
    work.mkdir(parents=True, exist_ok=True)
    db = work / f"fee-{notice['id']}.sqlite"
    db.unlink(missing_ok=True)
    with closing(sqlite3.connect(db)) as conn:
        remote_fees.init_db(conn)
        report = remote_fees.process(conn, notice, {}, work)
        sources, index = [], {}
        for sid, name, sheet, url in conn.execute("SELECT id,name,sheet,url FROM sources ORDER BY id"):
            if "전체" in (sheet or ""):
                continue
            index[sid] = len(sources)
            sources.append([name, sheet, url])
        records = {}
        for code, day, label, name, price, detail, source, kind in conn.execute(
                "SELECT code,date,label,name,price,detail,source,kind FROM events ORDER BY code,date"):
            if source not in index:
                continue
            rec = records.setdefault(code, {"kind": kind, "events": []})
            if kind == "검사":
                rec["kind"] = "검사"
            event = [day, label, name, price, detail, index[source]]
            if event not in rec["events"]:
                rec["events"].append(event)
    from collections import Counter
    print(notice["id"], "시트별 코드 행:", json.dumps([f.get("sheets") for f in report["files"]], ensure_ascii=False)[:3000], flush=True)
    print(notice["id"], "구분별 이력:", dict(Counter(e[1] for r in records.values() for e in r["events"])), flush=True)
    if report["errors"]:
        print(notice["id"], "확인 필요:", json.dumps(report["errors"], ensure_ascii=False)[:2000], flush=True)
    if not records:
        print(f"{notice['id']}: 신설·변경·삭제 코드 행을 찾지 못했습니다.", flush=True)
        return False
    out = dict(post=str(notice["id"]), title=notice.get("title", ""), effective=notice.get("effective", ""),
               sources=sources, records=records)
    folder = DATA / "pending"
    folder.mkdir(exist_ok=True)
    (folder / f"fee-{notice['id']}.json.gz").write_bytes(
        gzip.compress(json.dumps(out, ensure_ascii=False, separators=(",", ":")).encode(), mtime=0))
    print(notice["id"], f"추가 준비 - 코드 {len(records):,}개, 이력 {sum(len(r['events']) for r in records.values()):,}건", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("posts", nargs="*")
    parser.add_argument("--new", action="store_true", help="아직 반영되지 않은 행위 게시물 전체")
    parser.add_argument("--work", type=Path, required=True)
    args = parser.parse_args()
    notices = {str(n["id"]): n for n in register() if n["category"] == "행위"}
    known = known_posts()
    # --new: only posts newer than the newest post already reflected (older gaps were checked before).
    latest = max((int(p) for p in known if p.isdigit()), default=0)
    wanted = args.posts or ([p for p in sorted(notices, key=int) if int(p) > latest and notices[p].get("attachmentHint") in ("xls", "zip")]
                            if args.new else [])
    if not wanted:
        print("추가할 행위 게시물이 없습니다.")
    for post in wanted:
        if post not in notices:
            raise SystemExit(f"게시물 {post}이 게시물 대장에 없습니다.")
        if post in known and not args.posts:
            continue
        try:
            add(notices[post], args.work)
        except Exception as exc:  # one unreadable notice must not stop the others
            print(post, "실패:", type(exc).__name__, exc, flush=True)
