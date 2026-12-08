"""Correct the published code histories after a build.

python tools/normalize.py drug fee material drg

- 약제: drop '최초 관측' rows that come after earlier records of the same code, and
  '목록 변경' rows that differ from the previous row only in spacing.
- 행위·검사, 치료재료: compare with the latest full lists in data/current/ (current_lists.py).
  A code missing from the current list without a deletion record gets '현행 목록 제외 확인';
  a code in the current list whose last record is a deletion gets '현행 목록 수록 확인'.
- 포괄수가(DRG): keep 질병군 and DRG-only items. Fee and material codes that appear only as
  별도보상·응급가산·질병군 목록 items move to data/drg-links-*.bin, keyed by code.

- 새 게시물: data/pending/<group>-*.json.gz (add_fee_posts.py, add_material_posts.py,
  add_drug_lists.py) are merged once; posts already in the sources are skipped.

Each run starts from the data as published, so running it twice gives the same result.
"""
import argparse
from collections import defaultdict
import gzip
import hashlib
import json
from pathlib import Path
import re
import sys
import tempfile

HERE = Path(__file__).resolve().parent
DATA = HERE.parent / "data"
sys.path.insert(0, str(HERE))

from pack import pack  # noqa: E402
import routes  # noqa: E402
from verify import verify  # noqa: E402

END = re.compile(r"삭제|종료|중지|정지|제외")
REFERENCE = re.compile(r"종료 목록 수록|중지·삭제 목록 수록|동일자 원문 수록")
SPACES = re.compile(r"\s+")
ADDED = ("현행 목록 제외 확인", "현행 목록 수록 확인")


def read(name):
    return json.loads(gzip.decompress((DATA / name).read_bytes()))


def records(key):
    """Yield code records in published order, as pack.py expects them."""
    meta = json.loads((DATA / (key + ".json")).read_bytes())
    shard_no, shard = -1, None
    for part in meta["indexes"]:
        for row in read(part):
            if row[4] != shard_no:
                shard_no, shard = row[4], read(meta["histories"][row[4]])
            code, events = shard[row[5]]
            if code != row[0]:
                raise ValueError("색인과 이력의 코드가 다릅니다: " + code)
            if len(row) > 7 and row[7]:
                raise ValueError("추가 이력 파일은 지원하지 않습니다: " + code)
            rec = dict(code=code, name=row[1], kind=row[2], aliases=[a for a in row[3].split(" | ") if a],
                       events=[e for e in events if e[1] not in ADDED])
            if len(row) > 8 and row[8]:
                rec["fields"] = row[8]
            yield rec
    return meta


def is_end(label):
    return "예정" not in label and not REFERENCE.search(label) and bool(END.search(label))


# ----- 약제 -----
def fix_drug(rec, stats):
    events = sorted(rec["events"], key=lambda e: e[0])
    first = events[0][0]
    out, prev = [], None
    for e in events:
        if e[1] == "최초 관측" and e[0] > first:
            stats["최초 관측 중복 제거"] += 1
            continue
        if e[1] == "목록 변경" and prev and prev[0] < e[0] and \
                [SPACES.sub("", str(v)) for v in prev[2:5]] == [SPACES.sub("", str(v)) for v in e[2:5]]:
            stats["띄어쓰기만 다른 목록 변경 제거"] += 1
            continue
        out.append(e)
        prev = e
    rec["events"] = out
    return rec


# ----- 행위·검사, 치료재료 -----
def current(key):
    path = DATA / "current" / (key + ".json.gz")
    if not path.is_file():
        print(f"{key}: data/current/{key}.json.gz 없음 - 현행 목록 대조를 건너뜁니다.", flush=True)
        return None
    return json.loads(gzip.decompress(path.read_bytes()))


def mark_current(rec, cur, source, stats):
    asof = cur["effective"]
    events = sorted(rec["events"], key=lambda e: e[0])
    past = [e for e in events if e[0] <= asof and "예정" not in e[1]]
    if not past:
        return rec
    last_day = past[-1][0]
    ended = any(is_end(e[1]) for e in past if e[0] == last_day)
    name = past[-1][2]
    tags = cur["codes"].get(rec["code"])
    if tags is not None and all(cur["tags"][i] == "중지·삭제 목록" for i in tags):
        return rec  # 원문 중지·삭제(예정) 목록에 있음: 기존 기록이 상태를 나타냄
    when = cur["effective"].replace("-", ".")
    if tags is None and not ended:
        rec["events"].append([asof, "현행 목록 제외 확인", name, "",
                              f"{when} 시행 전체 목록에 이 코드가 없습니다 · 마지막 수록 기록 {last_day} · "
                              f"실제 삭제일은 그 사이이며 원문 확인 필요", source])
        stats["현행 목록 제외 확인 추가"] += 1
    elif tags is not None and ended:
        listed = "·".join(cur["tags"][i] for i in tags if cur["tags"][i] != "중지·삭제 목록")
        rec["events"].append([asof, "현행 목록 수록 확인", name, "",
                              f"{when} 시행 {listed} 목록에 수록 · 이전 기록 {last_day} 이후 현재 목록에 있음", source])
        stats["현행 목록 수록 확인 추가"] += 1
    return rec


# ----- 새 게시물 추가분 (add_fee_posts.py, add_material_posts.py, add_drug_lists.py) -----
def pending(key, sources):
    """Read data/pending/<key>-*.json.gz and append their sources. Returns {code: (kind, name, events)}."""
    have = {m.group(1) for s in sources if (m := re.search(r"brdBltNo=(\d+)", s[2] or ""))}
    extra = {}
    for path in sorted((DATA / "pending").glob(f"{key}-*.json.gz")):
        add = json.loads(gzip.decompress(path.read_bytes()))
        posts = add.get("posts") or [add["post"]]
        if all(p in have for p in posts):
            print(f"{key}: 게시물 {', '.join(posts)}은 이미 반영되어 있어 건너뜁니다.", flush=True)
            continue
        base = len(sources)
        sources.extend(add["sources"])
        for code, rec in add["records"].items():
            events = [[*e[:5], e[5] + base] for e in rec["events"]]
            kind, name, old = extra.get(code, (rec["kind"], "", []))
            name = next((e[2] for e in reversed(events) if e[2]), name)
            extra[code] = ("검사" if "검사" in (kind, rec["kind"]) else kind, name, old + events)
        print(f"{key}: 게시물 {', '.join(posts)} 추가 - 코드 {len(add['records']):,}개", flush=True)
    return extra


LISTED = ("적용 내역", "기준일 수록", "게시자료 수록", "동일자 원문 수록")


def same_name(a, b):
    return SPACES.sub("", a or "").casefold() == SPACES.sub("", b or "").casefold()


def relabel_material(rec, events, stats):
    """A full-list row that repeats the code's last name and price adds nothing; others are changes."""
    out = []
    for e in sorted(events, key=lambda e: e[0]):
        if e[1] in LISTED:
            prior = [x for x in rec["events"] + out if x[0] <= e[0] and x[3] and not is_end(x[1])]
            if prior:
                last = prior[-1]
                if last[3] == e[3] and same_name(last[2], e[2]):
                    stats["새 게시물 중복 행 제외"] += 1
                    continue
                e = [e[0], "상한금액 변경" if last[3] != e[3] else "품명 기재 변경", *e[2:]]
        out.append(e)
    return out


def merge(key, rec, extra, stats):
    kind, name, events = extra
    if key == "material":
        events = relabel_material(rec, events, stats)
    have = {json.dumps(e[:5], ensure_ascii=False) for e in rec["events"]}
    new = [e for e in events if json.dumps(e[:5], ensure_ascii=False) not in have]
    rec["events"].extend(new)
    rec["events"].sort(key=lambda e: e[0])
    if new and key == "drug":
        rec["name"] = next((e[2] for e in reversed(rec["events"]) if e[2]), rec["name"])
    stats["새 게시물 이력 추가"] += len(new)
    return rec


def drug_current(sources):
    """The newest public drug list: its sheet title carries the date and the number of products."""
    best = None
    for name, sheet, url in sources:
        m = re.match(r"(\d{4})년(\d{2})월(\d{2})일_\(([\d,]+)\)_공개", str(sheet or ""))
        post = re.search(r"brdBltNo=(\d+)", url or "")
        if m and post:
            day = f"{m[1]}-{m[2]}-{m[3]}"
            if not best or day > best["effective"]:
                best = dict(effective=day, post=post[1], count=int(m[4].replace(",", "")))
    return best


# ----- 포괄수가(DRG) -----
def drg_link(events):
    kinds = defaultdict(lambda: {"on": [], "off": []})
    for e in events:
        label = e[1]
        kind = "별도보상" if "별도보상" in label else "응급가산" if "응급가산" in label else \
            "비급여" if "비급여" in label else "질병군 목록"
        kinds[kind]["off" if is_end(label) or "종료" in label else "on"].append(e[0])
    out = []
    for kind, v in sorted(kinds.items()):
        start = min(v["on"] or v["off"])
        seen = max(v["on"] or v["off"])
        end = max(v["off"]) if v["off"] and max(v["off"]) >= seen else ""
        out.append([kind, start, seen, end])
    return out


def other_codes():
    codes = set()
    for key in ("fee", "material"):
        meta = json.loads((DATA / (key + ".json")).read_bytes())
        for part in meta["indexes"]:
            codes.update(row[0] for row in read(part))
    return codes


def save_blob(prefix, obj):
    payload = gzip.compress(json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode(), mtime=0)
    name = f"{prefix}-{hashlib.sha256(payload).hexdigest()[:12]}.bin"
    (DATA / name).write_bytes(payload)
    return name


# ----- common -----
def referenced(key):
    meta = json.loads((DATA / (key + ".json")).read_bytes())
    names = {meta["sources"], meta.get("routes", ""), *meta["indexes"], *meta["histories"]}
    return {n.split("/", 1)[1] for n in names if n}


def run(key):
    stats = defaultdict(int)
    meta = json.loads((DATA / (key + ".json")).read_bytes())
    sources = read(meta["sources"])
    cur = current(key) if key in ("fee", "material") else None
    source = None
    if cur:
        # Reuse the slot from an earlier run so that other source numbers never shift.
        entry = [" · ".join(cur["files"]), f"현행 목록 대조 ({cur['effective']} 시행, 게시물 {cur['post']})", cur["url"]]
        source = next((i for i, s in enumerate(sources) if len(s) > 1 and str(s[1]).startswith("현행 목록 대조")), len(sources))
        if source == len(sources):
            sources.append(entry)
        else:
            sources[source] = entry
    others = other_codes() if key == "drg" else None
    extra = pending(key, sources) if key in ("fee", "material", "drug") else {}
    links = {}
    with tempfile.TemporaryDirectory() as tmp:
        stream = Path(tmp) / "records.jsonl.gz"
        with gzip.open(stream, "wt", encoding="utf-8") as out:
            def stream_records():
                for rec in records(key):
                    if rec["code"] in extra:
                        rec = merge(key, rec, extra.pop(rec["code"]), stats)
                    yield rec
                for code, (kind, name, events) in sorted(extra.items()):
                    stats["새 게시물 신규 코드"] += 1
                    stats["새 게시물 이력 추가"] += len(events)
                    yield dict(code=code, name=name or code, kind=kind, aliases=[], events=events)
            for rec in stream_records():
                if key == "drug":
                    rec = fix_drug(rec, stats)
                elif cur:
                    rec = mark_current(rec, cur, source, stats)
                elif key == "drg" and rec["code"] in others and not any(
                        e[1] in ("질병군 분류 수록", "질병군 일자별 수가 수록") for e in rec["events"]):
                    links[rec["code"]] = drg_link(rec["events"])
                    stats["행위·치료재료 코드를 DRG 연결 정보로 이동"] += 1
                    continue
                out.write(json.dumps(rec, ensure_ascii=False) + "\n")
        src_path = Path(tmp) / "sources.json"
        src_path.write_text(json.dumps(sources, ensure_ascii=False), encoding="utf-8")
        old = referenced(key)
        pack(key, stream, src_path, DATA)
    new_meta = json.loads((DATA / (key + ".json")).read_bytes())
    if key == "drg":
        new_meta["links"] = save_blob("drg-links", links)
        new_meta["linkCodes"] = len(links)
    if cur:
        new_meta["current"] = dict(effective=cur["effective"], post=cur["post"], count=cur["count"], checked=cur["checked"])
    if key == "drug":
        new_meta.pop("current", None)
        if (latest := drug_current(sources)):
            new_meta["current"] = latest
    (DATA / (key + ".json")).write_text(json.dumps(new_meta, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    routes.build(DATA, key)
    for stale in old - referenced(key):
        (DATA / key / stale).unlink(missing_ok=True)
    verify(DATA, key)
    for k, v in stats.items():
        print(f"  {k}: {v:,}", flush=True)
    return dict(stats)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("groups", nargs="+", choices=["drug", "fee", "material", "drg"])
    report = {g: run(g) for g in parser.parse_args().groups}
    (DATA / "audit" / "normalize.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
