"""Record which codes are in the latest full HIRA lists (행위 전체판, 치료재료 급여·비급여·정액수가).

The search history records a code when it first appears or changes, so it cannot tell
whether an old code is still listed today. This tool reads the latest full lists and
writes data/current/<group>.json.gz, which normalize.py uses to mark current status.

Download from the official notices (GitHub Actions runner):
    python tools/current_lists.py fetch fee --work /tmp/current
Use files already on disk (for example the Dropbox folder on a PC):
    python tools/current_lists.py files material --post 53233 --effective 2026-12-01 a.xlsx b.xlsx
"""
import argparse
from datetime import date, datetime, timedelta, timezone
import gzip
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
DATA = HERE.parent / "data"
sys.path.insert(0, str(HERE))

from extract_materials import members, tidy  # noqa: E402

CATEGORY = {"fee": "행위", "material": "치료재료"}
FEE_HEADERS = ("수가코드", "EDI코드", "수가코드번호", "코드")
MATERIAL_HEADERS = ("코드", "신코드", "치료재료코드", "재료코드", "품목코드", "EDI코드", "보험코드", "코드번호")
FEE_CODE = re.compile(r"[A-Z0-9]{3,12}")
MATERIAL_CODE = re.compile(r"[A-Z][A-Z0-9]{6,10}")
SPACE = re.compile(r"[\s_()·]")


def korea_today():
    return datetime.now(timezone(timedelta(hours=9))).date().isoformat()


def fee_tag(sheet):
    # 전체판 sheets: 의치과_급여_전체, 의치과_비급여_전체, 의치과_100대100_전체, 한방_..., 약국_급여_전체
    if not sheet.replace(" ", "").endswith("전체"):
        return None
    for tag in ("비급여", "100대100", "급여"):
        if tag in sheet:
            return tag
    return "급여"


def material_tag(book, sheet):
    text = book + " " + sheet
    for needle, tag in (("비급여", "비급여"), ("정액", "정액수가"), ("급여", "급여")):
        if needle in text:
            return tag
    return None


def read_book(group, name, data, codes, report):
    for member, sheets in members(data, name):
        for sheet, rows, _ in sheets:
            tag = fee_tag(sheet) if group == "fee" else material_tag(member, sheet)
            if tag and group == "material" and re.search(r"변경|대비", sheet):
                tag = None
            elif tag and group == "material" and re.search(r"삭제|중지|정지|종료", sheet):
                tag = "중지·삭제 목록"  # 이미 끝났거나 끝날 예정인 품목: 현행 판정에서 제외
            if not tag:
                report.append([member, sheet, 0, "제외(전체 목록 아님)"])
                continue
            column, found = None, 0
            pattern = FEE_CODE if group == "fee" else MATERIAL_CODE
            for i, row in enumerate(rows):
                if column is None:
                    heads = {SPACE.sub("", tidy(v)): j for j, v in enumerate(row) if v}
                    column = next((heads[k] for k in (FEE_HEADERS if group == "fee" else MATERIAL_HEADERS) if k in heads), None)
                    if column is None and i > 40:
                        break
                    continue
                code = tidy(row[column]).upper() if column < len(row) else ""
                if pattern.fullmatch(code):
                    codes.setdefault(code, set()).add(tag)
                    found += 1
            report.append([member, sheet, found, tag if column is not None else "코드 열 없음"])


def write(group, notice, files, codes, report):
    for line in report:
        print("  ", *line, flush=True)
    if not codes:
        raise ValueError("현행 목록에서 코드를 찾지 못했습니다: " + ", ".join(files))
    minimum = {"fee": 300_000, "material": 20_000}[group]
    if len(codes) < minimum:
        raise ValueError(f"현행 목록 코드 수가 너무 적습니다({len(codes):,}개). 파일 구성을 확인하세요.")
    tags = sorted({t for v in codes.values() for t in v})
    out = dict(group=group, category=CATEGORY[group], effective=notice["effective"], post=str(notice["id"]),
               title=notice.get("title", ""), url=notice.get("url", ""), files=files, checked=korea_today(),
               tags=tags, sheets=report, count=len(codes),
               codes={c: sorted(tags.index(t) for t in v) for c, v in sorted(codes.items())})
    folder = DATA / "current"
    folder.mkdir(parents=True, exist_ok=True)
    payload = gzip.compress(json.dumps(out, ensure_ascii=False, separators=(",", ":")).encode(), mtime=0)
    (folder / f"{group}.json.gz").write_bytes(payload)
    print(group, notice["id"], notice["effective"], f"{len(codes):,} codes", flush=True)


def register():
    board = json.loads((DATA / "coverage.json").read_bytes())["board"]
    return json.loads(gzip.decompress((DATA / board).read_bytes()))


def wanted(group, name):
    n = name.replace(" ", "")
    # Attachment names on the notice page often carry no extension; the bytes are checked when read.
    if re.search(r"\.(pdf|hwp|hwpx|docx?)$", n.lower()):
        return False
    if group == "fee":
        return "전체판" in n
    # 재료대 파일: "..._파일(급여)", "..._파일(비급여)", "..._파일(정액수가)"
    return bool(re.search(r"파일\((급여|비급여|정액수가)\)", n))


def fetch(group, work, asof):
    from remote_fees import get, official_url
    from index_attachments import extract, display_filename
    notices = [n for n in register() if n["category"] == CATEGORY[group]
               and re.fullmatch(r"\d{4}-\d\d-\d\d", n.get("effective") or "") and n["effective"] <= asof]
    notices.sort(key=lambda n: (n["effective"], n["posted"], int(n["id"])), reverse=True)
    for notice in notices[:40]:
        items, _ = extract(get(official_url(notice["url"])))
        names = [display_filename(name) for name, _, _ in items]
        print(f"{group}: 게시물 {notice['id']} ({notice['effective']}) 첨부 {names}", flush=True)
        chosen = [(display_filename(name), url) for name, _, url in items if wanted(group, display_filename(name))]
        if group == "material" and not any("비급여" in n for n, _ in chosen):
            continue
        if not chosen:
            continue
        work.mkdir(parents=True, exist_ok=True)
        codes, report, files = {}, [], []
        for i, (name, url) in enumerate(chosen):
            path = work / f"{group}-{notice['id']}-{i}{Path(name).suffix.lower()}"
            get(url, path, notice["url"])
            read_book(group, name, path.read_bytes(), codes, report)
            files.append(name)
        write(group, notice, files, codes, report)
        return
    raise SystemExit(f"{group}: 시행일 {asof} 이전의 전체 목록 게시물을 찾지 못했습니다.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="mode", required=True)
    f = sub.add_parser("fetch")
    f.add_argument("group", choices=list(CATEGORY))
    f.add_argument("--work", type=Path, required=True)
    f.add_argument("--asof", default=korea_today(), help="이 날짜까지 시행된 목록을 현행으로 봅니다")
    l = sub.add_parser("files")
    l.add_argument("group", choices=list(CATEGORY))
    l.add_argument("--post", required=True)
    l.add_argument("--effective", required=True, type=date.fromisoformat)
    l.add_argument("paths", nargs="+", type=Path)
    a = parser.parse_args()
    if a.mode == "fetch":
        fetch(a.group, a.work, a.asof)
    else:
        notice = next((n for n in register() if str(n["id"]) == a.post), {"id": a.post})
        notice = {**notice, "effective": a.effective.isoformat()}
        codes, report = {}, []
        for p in a.paths:
            read_book(a.group, p.name, p.read_bytes(), codes, report)
        write(a.group, notice, [p.name for p in a.paths], codes, report)
