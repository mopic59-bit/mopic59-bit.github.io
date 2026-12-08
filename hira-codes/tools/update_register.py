"""Add new HIRA notices to the public notice register (data/notices-*.bin).

python tools/update_register.py [--pages 4] [--report data/updates/new-posts.json]

- 자료실(보험인정기준): reads the newest list pages (50 rows a page) until a page holds only
  posts already in the register.
- 약제급여목록표: the board's list page refuses automated requests, so the next post numbers are
  tried directly through their first attachment (the same address pattern as every earlier
  monthly list). A post is added only when its attachment is a 약제급여목록 workbook.

Only notices that belong to the four code groups are added. The register file name carries the
hash of its content, so the old file is removed and coverage.json points to the new one.
Runs on GitHub Actions; hira.or.kr cannot be reached from every network.
"""
import argparse
from datetime import datetime, timedelta, timezone
import gzip
import hashlib
import html
import json
from pathlib import Path
import re
import time
from urllib.error import HTTPError
from urllib.parse import unquote, urlencode
from urllib.request import Request, urlopen

HERE = Path(__file__).resolve().parent
DATA = HERE.parent / "data"
HOST = "https://www.hira.or.kr"
ROOM = HOST + "/rc/insu/insuadtcrtr/InsuAdtCrtrList.do?pgmid=HIRAA030069000410"
VIEW = HOST + "/rc/drug/insuadtcrtr/bbsView.do?pgmid=HIRAA030069000400&brdScnBltNo=4&brdBltNo={}&isPopupYn=Y"
DRUG_VIEW = HOST + "/bbsDummyKR.do?pgmid=HIRAA030014050000&brdScnBltNo=4&brdBltNo={}&pageIndex=1&pageIndex2=1"
DRUG_FILE = HOST + "/bbs/bbsCDownLoad.do?apndNo={}&apndBrdBltNo={}&apndBrdTyNo=1&apndBltNo=59"
UA = "Mozilla/5.0 (compatible; HIRA public code archive/1.0)"
CELL = re.compile(r'<td class="([^"]+)"[^>]*>(.*?)</td>', re.S)


def korea_today():
    return datetime.now(timezone(timedelta(hours=9))).date().isoformat()


def text(value):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", value)).replace("\ufeff", "")).strip()


def request(url, data=None, referer=None, method=None):
    headers = {"User-Agent": UA, "Accept-Language": "ko"}
    if referer:
        headers["Referer"] = referer
    body = urlencode(data).encode() if data else None
    for attempt in range(3):
        try:
            return urlopen(Request(url, data=body, headers=headers, method=method), timeout=60)
        except HTTPError:
            raise
        except OSError:
            if attempt == 2:
                raise
            time.sleep(2 + 3 * attempt)


def room_page(page):
    form = dict(tabGbn="99", pageIndex=str(page), pageUnit="50", decIteTpCd="01", seqListYn="N",
                searchCondition5="TXT13NOT", searchKeyword5="자보")
    with request(ROOM, form, referer=ROOM) as r:
        body = r.read().decode("utf-8", "replace")
    table = body[body.find("<tbody"):body.find("</tbody>")]
    rows = []
    for row in re.findall(r"<tr>(.*?)</tr>", table, re.S):
        post = re.search(r"bbsView\('[^']+','(\d+)'", row)
        if not post:
            continue
        cells = {k: text(v) for k, v in CELL.findall(row)}
        icon = re.search(r'icon-file-([a-z0-9]+)', dict(CELL.findall(row)).get("col-file", ""))
        rows.append(dict(id=post.group(1), gubun=cells.get("col-gubun", ""), ground=cells.get("col-num2", ""),
                         title=cells.get("col-tit", ""), posted=cells.get("col-date", ""),
                         icon=icon.group(1) if icon else ""))
    if not rows:
        raise ValueError(f"자료실 목록 {page}쪽에서 게시물을 찾지 못했습니다. 화면 구조가 바뀌었는지 확인하세요.")
    return rows


def category(row):
    """Map a 자료실 row to a register category, or None for notices outside the code groups."""
    title = row["title"].lstrip("﻿ ")
    prefix = re.match(r"\s*\[([^\]]+)\]", title)
    tag = re.sub(r"\s+", "", prefix.group(1)) if prefix else ""
    if "질병군" in tag:
        return "포괄수가(DRG)"
    if "치료재료" in tag:
        return "치료재료"
    if tag.startswith("약제"):
        return "약제"
    if tag in ("행위", "공상", "호스피스"):
        return "행위"
    if tag == "요양병원" and "목록표" in title:
        return "행위"
    if not tag and row["gubun"] == "약제":
        return "약제"
    if not tag and row["gubun"] in ("행위", "치료재료"):
        return row["gubun"]
    return None


def title_date(title):
    """Effective date written in the title, such as ('27.1.1.) or (2026.12.1. 기준)."""
    for m in re.finditer(r"['‘’]?(\d{2}|\d{4})\s*\.\s*(\d{1,2})\s*\.\s*(\d{1,2})\s*\.?", title):
        year, month, day = (int(x) for x in m.groups())
        year += 2000 if year < 100 else 0
        try:
            return datetime(year, month, day).date().isoformat()
        except ValueError:
            continue
    return ""


def room_notice(row, cat):
    effective = title_date(row["title"])
    return dict(category=cat, id=row["id"], title=row["title"], posted=row["posted"], effective=effective,
                basis="title" if effective else "post", ground=row["ground"], url=VIEW.format(row["id"]),
                board="자료실(보험인정기준)", attachmentHint=row.get("icon", ""), localFiles=[])


def drug_attachment(post):
    """Return (name, number) of the 약제급여목록 workbook attached to a drug-board post, if any."""
    for number in (1, 2, 3):
        url = DRUG_FILE.format(number, post)
        try:
            with request(url, referer=DRUG_VIEW.format(post)) as r:
                disposition = r.headers.get("Content-Disposition", "")
                first = r.read(8)
        except HTTPError:
            continue
        name = re.search(r"filename\*?=(?:UTF-8'')?\"?([^\";]+)", disposition)
        name = unquote(name.group(1)) if name else ""
        try:
            name = name.encode("latin-1").decode("utf-8")
        except (UnicodeDecodeError, UnicodeEncodeError):
            pass
        if first[:2] == b"PK" and "약제급여목록" in name.replace(" ", ""):
            return name, number
    return None


def drug_notices(known, today):
    have = sorted(int(n["id"]) for n in known if n.get("board") == "약제급여목록표")
    if not drug_attachment(have[-1]):
        # The address pattern is checked on the newest known list so that a change is noticed.
        print(f"::warning::약제급여목록표 게시물 {have[-1]}의 첨부를 열 수 없습니다. 첨부 주소 형식을 확인하세요.", flush=True)
    found, post, misses = [], have[-1] + 1, 0
    while misses < 3:
        hit = drug_attachment(post)
        if hit:
            name, _ = hit
            day = title_date(name.split("(", 1)[1] if "(" in name else name)
            title = (f"{day.replace('-', '.')}. 현재 약제급여목록및급여상한금액표" if day
                     else "약제급여목록및급여상한금액표")
            found.append(dict(category="약제", id=str(post), title=title, posted=today, effective=day,
                              basis="title" if day else "post", ground="", url=DRUG_VIEW.format(post),
                              board="약제급여목록표", attachmentHint="xls", localFiles=[], attachment=name))
            misses = 0
        else:
            misses += 1
        post += 1
    return found


def save(rows):
    rows = sorted(rows, key=lambda r: (r["posted"], int(r["id"])), reverse=True)
    data = gzip.compress(json.dumps(rows, ensure_ascii=False, separators=(",", ":")).encode(), mtime=0)
    name = "notices-" + hashlib.sha256(data).hexdigest()[:12] + ".bin"
    coverage_path = DATA / "coverage.json"
    coverage = json.loads(coverage_path.read_bytes())
    old = coverage["board"]
    if name == old:
        return name
    (DATA / name).write_bytes(data)
    coverage["board"] = name
    coverage_path.write_text(json.dumps(coverage, ensure_ascii=False, indent=2), encoding="utf8")
    (DATA / old).unlink(missing_ok=True)
    return name


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--pages", type=int, default=6, help="자료실 목록을 최대 몇 쪽까지 읽을지")
    parser.add_argument("--report", type=Path, default=DATA / "updates" / "new-posts.json")
    args = parser.parse_args()
    coverage = json.loads((DATA / "coverage.json").read_bytes())
    rows = json.loads(gzip.decompress((DATA / coverage["board"]).read_bytes()))
    known = {r["id"] for r in rows}
    today = korea_today()
    added, skipped = [], []
    # Only posts newer than the newest one in the register count as new. Older posts that the
    # register leaves out (심사지침, 의료급여 and similar) were reviewed when it was built.
    newest = max(int(r["id"]) for r in rows if r.get("board") != "약제급여목록표")
    for page in range(1, args.pages + 1):
        fresh, reached = 0, False
        for row in room_page(page):
            if int(row["id"]) <= newest:
                reached = True
                continue
            if row["id"] in known:
                continue
            fresh += 1
            cat = category(row)
            if cat:
                added.append(room_notice(row, cat))
                known.add(row["id"])
            else:
                skipped.append(dict(id=row["id"], title=row["title"], posted=row["posted"], gubun=row["gubun"]))
        print(f"자료실 {page}쪽: 새 게시물 {fresh}건", flush=True)
        if reached:
            break
    drugs = [n for n in drug_notices(rows, today) if n["id"] not in known]
    print(f"약제급여목록표 새 게시물 {len(drugs)}건", flush=True)
    added.extend(drugs)
    for n in added:
        print(" +", n["category"], n["id"], n["posted"], n["effective"] or "-", n["title"][:70], flush=True)
    board = save(rows + [{k: v for k, v in n.items() if k != "attachment"} for n in added]) if added else coverage["board"]
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(dict(checked=today, board=board, added=added, skipped=skipped),
                                      ensure_ascii=False, indent=1), encoding="utf8")
    print(f"게시물 대장: {len(rows) + len(added):,}건 ({len(added)}건 추가, 코드와 무관한 게시물 {len(skipped)}건 제외)")


if __name__ == "__main__":
    main()
