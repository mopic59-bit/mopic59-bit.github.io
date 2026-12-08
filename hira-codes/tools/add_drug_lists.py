"""Compare each new monthly 약제급여목록및급여상한금액표 with the previous one.

python tools/add_drug_lists.py --work /tmp/drug-add

For every 약제급여목록표 post in the register that is newer than the lists already in the data,
the public (비인가자용) workbook and the one before it are downloaded and compared:
new codes become '목록 추가' (or '재수록' when the code was listed before), changed rows
'목록 변경', missing codes '목록 제외', and rows marked for a later listing date '등재 예정'.
The result goes to data/pending/drug-<post>.json.gz; normalize.py drug merges it.
"""
import argparse
import gzip
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
DATA = HERE.parent / "data"
sys.path.insert(0, str(HERE))

from export_drugs import DETAIL_FIELDS, FIELDS, read_public_master  # noqa: E402
from update_register import DRUG_FILE, DRUG_VIEW, request  # noqa: E402

POST = re.compile(r"brdBltNo=(\d+)")


def register():
    board = json.loads((DATA / "coverage.json").read_bytes())["board"]
    return json.loads(gzip.decompress((DATA / board).read_bytes()))


def published():
    meta = json.loads((DATA / "drug.json").read_bytes())
    sources = json.loads(gzip.decompress((DATA / meta["sources"]).read_bytes()))
    posts = {m.group(1) for s in sources if "HIRAA030014050000" in (s[2] or "") and (m := POST.search(s[2]))}
    for path in (DATA / "pending").glob("drug-*.json.gz"):
        posts.add(json.loads(gzip.decompress(path.read_bytes()))["post"])
    codes = set()
    for part in meta["indexes"]:
        codes.update(row[0] for row in json.loads(gzip.decompress((DATA / part).read_bytes())))
    return posts, codes


def download(post, work):
    """Return (path, name) of the public workbook attached to a drug-board post."""
    for number in (1, 2, 3):
        try:
            with request(DRUG_FILE.format(number, post), referer=DRUG_VIEW.format(post)) as r:
                data = r.read()
                disposition = r.headers.get("Content-Disposition", "")
        except OSError:
            continue
        name = re.search(r"filename\*?=(?:UTF-8'')?\"?([^\";]+)", disposition)
        from urllib.parse import unquote
        name = unquote(name.group(1)) if name else f"{post}-{number}.xlsx"
        try:
            name = name.encode("latin-1").decode("utf-8")
        except (UnicodeDecodeError, UnicodeEncodeError):
            pass
        if data[:2] == b"PK" and "공개" in name:
            path = work / f"{post}-{number}.xlsx"
            path.write_bytes(data)
            return path, name
    raise ValueError(f"게시물 {post}에서 공개용 약제급여목록 파일을 찾지 못했습니다.")


def sheet_date(path):
    import openpyxl
    wb = openpyxl.load_workbook(path, read_only=True)
    try:
        for title in wb.sheetnames:
            m = re.search(r"(\d{4})년\s*(\d{1,2})월\s*(\d{1,2})일", title)
            if m and "공개" in title:
                y, mo, d = map(int, m.groups())
                return f"{y:04d}-{mo:02d}-{d:02d}"
    finally:
        wb.close()
    raise ValueError(f"{path.name}: 공개용 시트의 기준일을 찾지 못했습니다.")


def detail(state):
    text = " · ".join(f"{FIELDS[i]} {state[i]}" for i in DETAIL_FIELDS if state[i])
    if len(state) > 10 and state[10]:
        text += " · 비고 " + state[10]
    return text


def compare(old, new, later, at, listed_before):
    records = {}
    def add(code, event):
        records.setdefault(code, {"kind": "약제", "events": []})["events"].append(event)
    for code, state in new.items():
        if code not in old:
            add(code, [at, "재수록" if code in listed_before else "목록 추가", state[3], state[7], detail(state), 0])
        elif old[code][:10] != state[:10]:
            add(code, [at, "목록 변경", state[3], state[7], detail(state), 0])
    for code, state in old.items():
        if code not in new and not any(code in group for group in later.values()):
            add(code, [at, "목록 제외", state[3], "", "직전 목록에 수록되었으나 이번 목록에서 확인되지 않음", 0])
    for day, group in later.items():
        for code, state in group.items():
            add(code, [day, "등재 예정", state[3], state[7], detail(state), 0])
    return records


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--work", type=Path, required=True)
    args = parser.parse_args()
    args.work.mkdir(parents=True, exist_ok=True)
    have, codes = published()
    lists = sorted((n for n in register() if n.get("board") == "약제급여목록표"), key=lambda n: int(n["id"]))
    latest = max(int(p) for p in have)
    fresh = [n for n in lists if int(n["id"]) > latest]
    if not fresh:
        print("새 약제급여목록표가 없습니다.")
        return
    previous = next(n for n in lists if int(n["id"]) == latest)
    old_path, _ = download(previous["id"], args.work)
    old_at = sheet_date(old_path)
    _, old, old_later = read_public_master(old_path, old_at)
    for later in old_later.values():
        old.update(later)  # rows already announced for a later date count as listed
    for notice in fresh:
        path, name = download(notice["id"], args.work)
        at = sheet_date(path)
        sheet, new, later = read_public_master(path, at)
        records = compare(old, new, later, at, codes)
        labels = {}
        for rec in records.values():
            for e in rec["events"]:
                labels[e[1]] = labels.get(e[1], 0) + 1
        print(f"약제 {notice['id']} ({at}, {len(new):,}품목): {labels}", flush=True)
        out = dict(post=notice["id"], title=notice.get("title", ""), effective=at,
                   sources=[[name, sheet, notice["url"]]], records=records)
        folder = DATA / "pending"
        folder.mkdir(exist_ok=True)
        (folder / f"drug-{notice['id']}.json.gz").write_bytes(
            gzip.compress(json.dumps(out, ensure_ascii=False, separators=(",", ":")).encode(), mtime=0))
        old = dict(new)
        for group in later.values():
            old.update(group)
        codes.update(new)


if __name__ == "__main__":
    main()
