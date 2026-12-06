"""Build a public notice index from the downloaded HIRA notice workbook and local originals."""
import argparse
import collections
import csv
import datetime as dt
import gzip
import json
import re
import unicodedata
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from openpyxl import load_workbook


FOLDERS = {"행위": "행위 코드", "약제": "약품급여목록표", "치료재료": "재료 코드", "포괄수가(DRG)": "포괄수가(DRG)"}
FILE_TYPES = {".xls", ".xlsx", ".xlsb", ".xlsm", ".zip", ".hwp", ".hwpx", ".pdf"}
TABLE_TYPES = {".xls", ".xlsx", ".xlsb", ".xlsm", ".zip"}
DATED_ID = re.compile(r"^\d{4}-\d{2}-\d{2}_(\d+)_")
DRUG_ID = re.compile(r"^(\d{4})_")


def canonical(name):
    return unicodedata.normalize("NFC", name).casefold()


def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def attachment_names(path):
    by_name = collections.defaultdict(set)
    if path and path.is_file():
        for key, (_, files) in json.loads(gzip.decompress(path.read_bytes())).items():
            category, post = key.rsplit("/", 1)
            for name, extension, url in files:
                address = urlsplit(url)
                if ((address.scheme, address.netloc, address.path) != ("https", "www.hira.or.kr", "/bbs/bbsCDownLoad.do")
                        or parse_qs(address.query).get("apndBrdBltNo") != [post]):
                    raise ValueError("Official attachment does not match notice " + post)
                base = canonical(name)
                suffix = Path(base).suffix
                if suffix in FILE_TYPES or suffix == ".etc":
                    base = base[:-len(suffix)]
                by_name[category,base].add(post)
    return by_name


def build(root, manifest, output, drug_seed=None, attachments=None):
    official_names = attachment_names(attachments or Path(__file__).resolve().parents[1]/"data"/"official-attachments.bin")
    book = load_workbook(manifest, read_only=True, data_only=True)
    notices = {}
    for cat, date, basis, posted, title, ground, icon, status, url, post, board in list(book["posts"].values)[1:]:
        if cat not in FOLDERS:
            continue
        if urlsplit(url).hostname != "www.hira.or.kr" or urlsplit(url).scheme != "https":
            raise ValueError(f"Unexpected notice host for {post}")
        key = (cat, str(post))
        if key in notices:
            raise ValueError(f"Duplicate notice key {key}")
        notices[key] = dict(category=cat, id=str(post), title=title, posted=posted,
                            effective=date if basis == "title" else "", basis=basis, ground=ground or "",
                            url=url, board=board, attachmentHint=icon or "", localFiles=[])
    names = collections.defaultdict(set)
    for cat, _, name, size, status, post, _ in list(book["files_on_box"].values)[1:]:
        if status == "OK" and (cat, str(post)) in notices:
            names[(cat, canonical(name), int(size))].add(str(post))
    book.close()
    sources = []
    if drug_seed:
        sources += json.loads(drug_seed.read_text(encoding="utf-8-sig"))
    csv_path = root / FOLDERS["약제"] / "다운로드_목록.csv"
    if csv_path.is_file():
        with csv_path.open(encoding="utf-8-sig", newline="") as file:
            sources += list(csv.DictReader(file))
    for row in sources:
        if row.get("상태") == "완료" and row.get("크기") and row.get("파일명"):
            names[("약제", canonical(row["파일명"]), int(row["크기"]))].add(str(row["게시물번호"]))
    output.mkdir(parents=True, exist_ok=True)
    summary = {"observedAt": dt.datetime.now(dt.timezone.utc).astimezone(dt.timezone(dt.timedelta(hours=9))).isoformat(timespec="seconds"), "categories": {}}
    for cat, folder in FOLDERS.items():
        missing_folder = not (root / folder).is_dir()
        unmatched = []
        count = tables = 0
        for file in sorted((root / folder).rglob("*")):
            if not file.is_file() or file.name.startswith('~$') or file.suffix.lower() not in FILE_TYPES or file.resolve()==manifest.resolve():
                continue
            count += 1
            tables += file.suffix.lower() in TABLE_TYPES
            if file.stat().st_size <= 0:
                unmatched.append(file.name)
                continue
            numbered = DATED_ID.match(file.name) or (DRUG_ID.match(file.name) if cat == "약제" else None)
            candidates = names[(cat, canonical(file.name), file.stat().st_size)]
            post = numbered[1] if numbered else next(iter(candidates)) if len(candidates) == 1 else None
            if not post:
                official = official_names[cat, canonical(file.stem)]
                if len(official) == 1:
                    post = next(iter(official))
            if (cat, post) in notices:
                notices[(cat, post)]["localFiles"].append(file.name)
            else:
                unmatched.append(file.name)
        entries = [r for r in notices.values() if r["category"] == cat]
        with_files = [r for r in entries if r["localFiles"]]
        without_tables = [r for r in entries if not any(Path(f).suffix.lower() in TABLE_TYPES for f in r["localFiles"])]
        candidates = sum(r["attachmentHint"] not in ("hwp", "pdf") for r in without_tables)
        summary["categories"][cat] = dict(notices=len(entries), firstPosted=min(r["posted"] for r in entries if r["posted"]),
            lastPosted=max(r["posted"] for r in entries if r["posted"]), archiveFiles=count, tableOrZipFiles=tables,
            folderMissing=missing_folder, matchedFiles=count-len(unmatched), unmatchedFiles=unmatched,
            noticesWithLocalFile=len(with_files), noticesWithoutLocalFile=len(entries)-len(with_files),
            noticesWithoutLocalTableCandidate=candidates, documentIconAndNoLocalTable=len(without_tables)-candidates)
    rows = sorted(notices.values(), key=lambda r: (r["posted"], int(r["id"])), reverse=True)
    write_json(output/"notices.json", rows)
    write_json(output/"coverage.json", summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True, help="Parent of the original data directories")
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--drug-seed", type=Path)
    parser.add_argument("--attachments", type=Path, help="Official attachment register for matching original filenames")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    build(args.root, args.manifest, args.out, args.drug_seed, args.attachments)
