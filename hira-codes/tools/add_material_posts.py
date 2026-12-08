"""Prepare newly posted 치료재료 notices for the published history without a full rebuild.

python tools/add_material_posts.py --work /tmp/material-add          # posts newer than the data
python tools/add_material_posts.py --work /tmp/material-add 53260   # chosen posts

Runs remote_material.py on the chosen notices only and writes
data/pending/material-<posts>.json.gz. normalize.py material merges it: rows that repeat the
code's existing name and price are dropped, and the rest are labelled as price or name changes.
"""
import argparse
import gzip
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
DATA = HERE.parent / "data"
POST = re.compile(r"brdBltNo=(\d+)")


def register():
    board = json.loads((DATA / "coverage.json").read_bytes())["board"]
    return json.loads(gzip.decompress((DATA / board).read_bytes()))


def known_posts():
    meta = json.loads((DATA / "material.json").read_bytes())
    sources = json.loads(gzip.decompress((DATA / meta["sources"]).read_bytes()))
    posts = {m.group(1) for s in sources if (m := POST.search(s[2] or ""))}
    for path in (DATA / "pending").glob("material-*.json.gz"):
        posts.update(json.loads(gzip.decompress(path.read_bytes()))["posts"])
    return posts


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("posts", nargs="*")
    parser.add_argument("--work", type=Path, required=True)
    args = parser.parse_args()
    notices = {n["id"]: n for n in register() if n["category"] == "치료재료"}
    known = known_posts()
    latest = max((int(p) for p in known if p.isdigit()), default=0)
    wanted = args.posts or [p for p in sorted(notices, key=int)
                            if int(p) > latest and notices[p].get("attachmentHint") in ("xls", "zip")]
    if not wanted:
        print("추가할 치료재료 게시물이 없습니다.")
        return
    missing = [p for p in wanted if p not in notices]
    if missing:
        raise SystemExit("게시물 대장에 없는 치료재료 게시물: " + ", ".join(missing))
    print("치료재료 게시물 처리:", ", ".join(wanted), flush=True)
    args.work.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        sub = Path(tmp) / "register.bin"
        sub.write_bytes(gzip.compress(json.dumps([notices[p] for p in wanted], ensure_ascii=False).encode(), mtime=0))
        try:
            subprocess.run([sys.executable, str(HERE / "remote_material.py"), "--register", str(sub),
                            "--out", str(args.work), "--workers", "2"], check=True)
        except subprocess.CalledProcessError as exc:
            print("치료재료 원문 처리 실패:", exc, flush=True)
            return
    sources = json.loads((args.work / "material-sources.json").read_text("utf8"))
    records = {}
    with gzip.open(args.work / "material.jsonl.gz", "rt", encoding="utf8") as stream:
        for line in stream:
            rec = json.loads(line)
            records[rec["code"]] = {"kind": rec.get("kind", "치료재료"),
                                    "events": [e for e in rec["events"] if e[1] != "최초등재일"]}
    records = {c: r for c, r in records.items() if r["events"]}
    if not records:
        print("새 게시물에서 코드 행을 찾지 못했습니다.", flush=True)
        return
    first = notices[wanted[0]]
    out = dict(posts=wanted, post=wanted[-1], title=first.get("title", ""), effective=first.get("effective", ""),
               sources=sources, records=records)
    folder = DATA / "pending"
    folder.mkdir(exist_ok=True)
    (folder / f"material-{wanted[-1]}.json.gz").write_bytes(
        gzip.compress(json.dumps(out, ensure_ascii=False, separators=(",", ":")).encode(), mtime=0))
    print(f"치료재료 추가 준비 - 게시물 {len(wanted)}건, 코드 {len(records):,}개, "
          f"이력 {sum(len(r['events']) for r in records.values()):,}건", flush=True)


if __name__ == "__main__":
    main()
