"""Build the public search assets from spreadsheets downloaded by the Actions runner."""
import argparse
from datetime import datetime, timedelta, timezone
import gzip
import json
from pathlib import Path
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
WEB = HERE.parent
GROUPS = {"drug": ("remote_drugs.py", "drug"), "fee": ("remote_fees.py", "fees"),
          "material": ("remote_material.py", "material")}


def call(script, *args):
    subprocess.run([sys.executable, str(HERE / script), *map(str, args)], check=True)


def read(path):
    return json.loads(path.read_bytes())


def group(name, mode, work, register, links):
    work.mkdir(parents=True, exist_ok=True)
    script, records = GROUPS[name]
    argv = ["--out", work, "--register", register]
    if mode == "quick":
        argv.append("--quick")
    if name != "drug" and links and links.is_file():
        argv.extend(["--links", links])
    call(script, *argv)
    data = WEB / "data"
    call("pack.py", name, work / (records + ".jsonl.gz"), work / (name + "-sources.json"))
    amendments = work / "drug-amendments.jsonl.gz"
    if name == "drug" and amendments.is_file():
        call("augment.py", name, amendments, work / "drug-amendment-sources.json", "drug-amendments")
    call("routes.py", name)
    if name != "drug":
        call("current_lists.py", "fetch", name, "--work", work / "current")
    call("normalize.py", name)
    from verify import verify
    verify(data, name)
    status_path = work / ("drug-status.json" if name == "drug" else "remote-status.json")
    status = read(status_path)
    if not isinstance(status.get("notes"),list) or not status["notes"]:
        raise ValueError("Missing public coverage notes for " + name)
    if not read(data / (name + ".json"))["codes"]:
        raise ValueError("Empty category: " + name)
    shutil.copyfile(status_path, data / (name + "-coverage.json"))
    audit = data / "audit" / name
    audit.mkdir(parents=True, exist_ok=True)
    names = {"drug": ["drug-gaps.json","drug-master-verification.json"],
             "fee": ["remote-fee-audit.json"], "material": ["remote-ledger.json.gz"]}
    for filename in names[name]:
        original = work / filename
        if original.is_file():
            if filename.endswith(".gz"):
                shutil.copyfile(original, audit / filename)
            else:
                encoded = gzip.compress(original.read_bytes(),mtime=0)
                (audit / (filename + ".gz")).write_bytes(encoded)


def finish(register, mode):
    data = WEB / "data"
    rows = json.loads(gzip.decompress(register.read_bytes()))
    if len({(r['category'],r['id']) for r in rows}) != len(rows):
        raise ValueError("Duplicate bulletin")
    notes = []
    for name in GROUPS:
        notes.extend(read(data / (name + "-coverage.json"))["notes"])
    notes.append(f"원문 목록은 심평원 게시물 {len(rows):,}건입니다. 코드 검색 범위는 각 분류에 표시된 판본을 기준으로 합니다.")
    notes.append("검사 분류는 의·치과 제2장 검사료를 기준으로 합니다. 다른 장의 영상·기능검사는 전체 분류에서도 검색할 수 있습니다.")
    korea = timezone(timedelta(hours=9))
    coverage = dict(asof=datetime.now(korea).date().isoformat(), groups=list(GROUPS),
        board=register.name, notes=notes, edition=mode)
    if (data / "official-attachments.json").is_file() and (data / "official-attachments.bin").is_file():
        stats = read(data / "official-attachments.json")
        coverage["attachmentFile"] = "official-attachments.bin"
        notes.append(f"공식 게시물 {stats['checked']:,}건을 열어 확인한 첨부 링크 {stats['attachments']:,}개를 제공합니다.")
    (data / "coverage.json").write_text(json.dumps(coverage,ensure_ascii=False,indent=2),encoding="utf8")
    call("verify.py")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("group", choices=[*GROUPS, "finish"])
    parser.add_argument("mode", choices=["quick","full"])
    parser.add_argument("--work", type=Path)
    parser.add_argument("--links", type=Path)
    options = parser.parse_args()
    register = WEB / "data" / read(WEB / "data" / "coverage.json")["board"]
    if options.group == "finish":
        finish(register, options.mode)
    elif options.work:
        group(options.group, options.mode, options.work, register, options.links)
    else:
        parser.error("Use --work to specify an intermediate directory.")
