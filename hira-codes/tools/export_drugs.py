"""Convert the historical HIRA drug site seed and append newer complete public lists.

Usage: python export_drugs.py --seed PATH/TO/public/seed --sources DRUG_FOLDER
       --manifest HIRA_manifest.xlsx --output OUTPUT_DIRECTORY
Only rows from verified complete lists are used to infer additions or absences.
The original Excel files and source site are opened read-only.
"""
import argparse
import collections
import datetime
import gzip
import hashlib
import json
import re
import unicodedata
from pathlib import Path

import openpyxl


LABELS = {
    "baseline": "최초 관측", "add": "목록 추가", "readd": "재수록",
    "change": "목록 변경", "delete": "목록 제외", "note":"비고 확인",
    "dated_add":"등재일 명시", "scheduled":"등재 예정",
}
FIELDS = ["식약분류", "주성분코드", "주성분명", "제품명", "업체명",
          "규격", "단위", "상한금액", "투여", "전문/일반"]
DETAIL_FIELDS = [2, 1, 4, 5, 6, 8, 9, 0]


def clean(value):
    if value is None:
        return ""
    if isinstance(value, (int, float)):
        return str(int(value)) if value == int(value) else format(value, ".12g")
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", str(value))).strip()


def json_bytes(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf8")


def read_json_gz(path):
    with gzip.open(path, "rt", encoding="utf8") as fp:
        return json.load(fp)


def load_future_lists(root, manifest, cutoff):
    workbook = openpyxl.load_workbook(manifest, read_only=True, data_only=True)
    try:
        posts = list(workbook["posts"].values)
    finally:
        workbook.close()
    header = list(posts[0])
    def col(row, name):
        return row[header.index(name)]
    found = []
    for row in posts[1:]:
        if col(row, "category") != "약제":
            continue
        at = str(col(row, "적용일") or "")[:10]
        if at <= cutoff or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", at):
            continue
        title = str(col(row, "title") or "")
        if "현재" not in title or "약제급여목록" not in re.sub(r"\s", "", title):
            continue
        post_id = str(col(row, "post id"))
        paths = [p for p in root.glob("*.xlsx")
                 if post_id in re.findall(r"(?<!\d)\d{4}(?!\d)", p.name)
                 and "공개" in p.name and "약제급여목록" in p.name.replace(" ", "")]
        if len(paths) != 1:
            raise ValueError(f"{at} ({post_id}): expected one public master, found {len(paths)}")
        source_url = str(col(row, "source URL"))
        if not source_url.startswith("https://www.hira.or.kr/"):
            raise ValueError(f"Missing official notice: {at}")
        found.append((at, post_id, title, source_url, paths[0]))
    return sorted(found)


def read_public_master(path, at):
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        sheets = [s for s in wb.worksheets if "공개" in s.title and "인가자" in s.title]
        if len(sheets) != 1:
            raise ValueError(f"Ambiguous public master in {path.name}")
        sheet = sheets[0]
        tm = re.search(r"(\d{4})년\s*(\d{1,2})월\s*(\d{1,2})일", sheet.title)
        if not tm or datetime.date(*map(int, tm.groups())).isoformat() != at:
            raise ValueError(f"Date disagrees with official notice: {sheet.title}")
        rows = iter(sheet.values)
        keys = [re.sub(r"\s+", "", str(v or "")) for v in next(rows)]
        columns = [keys.index(x) for x in
                   ("식약분류", "주성분코드", "주성분명", "제품명", "업체명", "규격", "단위",
                    "상한금액표금액", "투여", "전일")]
        code_col = keys.index("제품코드")
        states = {}
        later = collections.defaultdict(dict)
        note_col = keys.index("비고")
        known_codes = set()
        for row in rows:
            code = clean(row[code_col])
            if not code:
                continue
            if not re.fullmatch("[0-9A-Za-z]{8,9}",code):
                raise ValueError(f"{sheet.title}: invalid code {code}")
            state = [clean(row[i]) for i in columns] + [clean(row[note_col])]
            if not state[3] or code in known_codes:
                raise ValueError(f"{sheet.title}: empty product name or duplicate code {code}")
            known_codes.add(code)
            match = re.fullmatch(r"['’]?(\d{2,4})\.\s*(\d{1,2})\.\s*(\d{1,2})\.?\s*등재", state[-1])
            effective = at
            if match:
                year, month, day = map(int, match.groups())
                effective = datetime.date(year+2000 if year<100 else year,month,day).isoformat()
            if effective > at:
                later[effective][code] = state
            else:
                states[code] = state
        count = re.search(r"\(([0-9,]+)\)", sheet.title)
        if not count or len(states) != int(count[1].replace(",", "")):
            raise ValueError(f"{sheet.title}: code count differs from master title ({len(states)})")
        return sheet.title, states, later
    finally:
        wb.close()


def convert_product(product):
    aliases = set(product.get("aliases", []))
    events = []
    previous = None
    for at, kind, source, state in product["events"]:
        if state is None:
            if previous is None or kind != "delete":
                raise ValueError(f"{product['code']}: missing prior listing")
            events.append([at, LABELS[kind], previous[3], "", "직전 목록에 수록되었으나 이번 목록에서 확인되지 않음", source])
            continue
        for idx in [0, 1, 2, 3, 4]:
            if state[idx]:
                aliases.add(state[idx])
        detail = " · ".join(f"{FIELDS[i]} {state[i]}" for i in DETAIL_FIELDS if state[i])
        if len(state)>10 and state[10]:
            detail += " · 비고 " + state[10]
        events.append([at, LABELS[kind], state[3], state[7], detail, source])
        previous = state
    if previous is None:
        raise ValueError("No listing for " + product["code"])
    aliases.discard(previous[3])
    aliases.discard(product["code"])
    return {"code":product["code"], "name":previous[3], "kind":"약제", "aliases":sorted(aliases),
            "events":events, "scope":product["scope"], "lastSeen":product["last"],
            "activeInLastList":product["active"]}


def legacy_shared_codes(root, snapshots):
    """The 2009 herbal list assigned one code to multiple manufacturer rows."""
    import xlrd
    notice = next((s for s in snapshots if s["id"]=="1483" and s["scope"]=="herb"), None)
    if not notice:
        return {}, None
    by_code = collections.defaultdict(list)
    for item in notice["files"]:
        path = root / item["file"]
        if hashlib.sha256(path.read_bytes()).hexdigest().upper()!=item["sha"].upper():
            raise ValueError(f"Changed original: {path.name}")
        workbook = xlrd.open_workbook(str(path),on_demand=True)
        try:
            sheet=workbook.sheet_by_name(item["sheet"])
            for index in range(1,sheet.nrows):
                row=sheet.row_values(index)
                code, name, maker=map(clean,row[1:4])
                if re.fullmatch(r"[AB]\d{7}",code) and name:
                    by_code[code].append((name,maker,clean(row[4]),clean(row[6])))
        finally:
            workbook.release_resources()
    if len(by_code)!=notice["count"]:
        raise ValueError("Legacy herbal code count failed reconciliation")
    return {c:r for c,r in by_code.items() if len(r)>1},notice["date"]


def annotate_shared_code(value, variants, at):
    names = list(dict.fromkeys(v[0] for v in variants))
    title = names[0] if len(names)==1 else f"{names[0]} 외 {len(names)-1}개 품명"
    prices = {v[3] for v in variants}
    price = prices.pop() if len(prices)==1 else "업체별 상이"
    details = " / ".join(f"{maker} {name} ({dose} g, {price}원)" for name,maker,dose,price in variants)
    aliases = set(value["aliases"])
    aliases.update(names)
    aliases.update(v[1] for v in variants)
    for event in value["events"]:
        if event[0]==at and event[1]=="최초 관측":
            event[2:5] = [title,price,f"공통코드 · 업체별 원본 {len(variants)}행 · "+details]
        elif event[1]=="목록 제외":
            event[2] = title
        else:
            break
    if all(e[0]==at or e[1]=="목록 제외" for e in value["events"]):
        value["name"]=title
    value["aliases"]=sorted(aliases-{value["name"],value["code"]})


def annotate_price_variants(value, product, variants, snapshots):
    """Report concurrent rows under the same insurance code without implying a single price."""
    events = {event[0]:event for event in value["events"]}
    states = {event[0]:event[3] for event in product["events"]}
    last_state = None
    previous_rows = None
    aliases = set(value["aliases"])
    for source,snapshot in enumerate(snapshots):
        if snapshot["scope"]!="drug":
            continue
        date = snapshot["date"]
        if date in states:
            last_state = states[date]
        rows = variants.get(snapshot["id"])
        if rows:
            key = sorted(tuple(row) for row in rows)
            if key!=previous_rows or date in events:
                names = list(dict.fromkeys(row[3] for row in rows))
                prices = set(row[7] for row in rows)
                title = names[0] if len(names)==1 else " / ".join(names)
                price = next(iter(prices)) if len(prices)==1 else "원본에 복수 금액"
                parts = []
                for row in rows:
                    aliases.update(v for v in row[:5] if v)
                    desc = " · ".join(f"{FIELDS[i]} {row[i]}" for i in DETAIL_FIELDS if row[i])
                    parts.append(f"{row[3]} ({row[7]}원) · {desc}")
                label = events[date][1] if date in events else "원본 복수 항목"
                events[date]=[date,label,title,price,"같은 제품코드의 원본 행별 기재 · "+" / ".join(parts),source]
            previous_rows=key
        elif previous_rows is not None:
            if date not in events and last_state:
                desc=" · ".join(f"{FIELDS[i]} {last_state[i]}" for i in DETAIL_FIELDS if last_state[i])
                events[date]=[date,"목록 변경",last_state[3],last_state[7],desc,source]
            previous_rows=None
    value["aliases"]=sorted(aliases-{value["name"],value["code"]})
    value["events"]=sorted(events.values(),key=lambda e:e[0])


def export(seed, root, manifest, out, asof):
    out.mkdir(parents=True, exist_ok=True)
    base = json.loads((seed / "meta.json").read_bytes())
    if base.get("schema") != 1 or base.get("fields") != FIELDS:
        raise ValueError("Unsupported seed format")
    snapshots = list(base["snapshots"])
    shared_codes, shared_date = legacy_shared_codes(root, snapshots)
    variant_file = seed / "drug-variants.json"
    if not variant_file.exists():
        variant_file = Path(__file__).with_name("drug-variants.json")
    by_code = collections.defaultdict(dict)
    if variant_file.exists():
        for post_id,group in json.loads(variant_file.read_bytes()).items():
            for code,rows in group.items():
                by_code[code][post_id] = rows
    additions = []
    for at, post, title, url, path in load_future_lists(root, manifest, base["latestDate"]):
        sheet, current, later = read_public_master(path, at)
        idx = len(snapshots)
        snapshots.append({"id":post, "date":at, "title":title, "url":url, "scope":"drug",
                          "count":len(current), "추가등재일":{d:len(v) for d,v in later.items()},
                          "files":[{"file":path.name,"sheet":sheet,
                                    "sha":hashlib.sha256(path.read_bytes()).hexdigest().upper()}]})
        additions.append((at, idx, current, True))
        additions.extend((d, idx, states, False) for d, states in sorted(later.items()))
        print(at, sheet, len(current), flush=True)

    sources = []
    for s in snapshots:
        names = list(dict.fromkeys(f["file"] for f in s["files"]))
        sheets = [f["sheet"] for f in s["files"]]
        sources.append([" / ".join(names), " / ".join(sheets), s["url"]])

    counts = collections.Counter()
    seen = set()
    maxdates = {s["scope"]:s["date"] for s in snapshots}
    def append_product(product, stream):
        code = product["code"]
        if code in seen:
            raise ValueError(f"Duplicate code {code}")
        seen.add(code)
        if product["scope"] == "drug":
            for at, source, lookup, full in additions:
                state = lookup.get(code)
                if state is None:
                    if not full:
                        continue
                    if product["active"]:
                        product["events"].append([at, "delete", source, None])
                    product["active"] = False
                    continue
                kind = None
                if not full:
                    kind = "scheduled" if at > asof else "dated_add"
                elif not product["active"]:
                    kind = "readd" if product["events"] else "add"
                elif state[:10] != product["state"][:10]:
                    kind = "change"
                elif state[10:] != product["state"][10:] and (state[10] or len(product["state"])>10):
                    kind = "note" if len(product["state"]) == 10 else "change"
                if kind:
                    product["events"].append([at, kind, source, state])
                if at <= asof:
                    product.update(active=True, state=state, last=at)
        value = convert_product(product)
        if code in shared_codes:
            annotate_shared_code(value, shared_codes[code], shared_date)
        if code in by_code:
            annotate_price_variants(value, product, by_code[code], snapshots)
        counts["products"] += 1
        counts["events"] += len(value["events"])
        if product["active"] and product["scope"]=="drug":
            counts["activeDrugProducts"] += 1
        stream.write(json_bytes(value) + b"\n")

    tmp = out / "drug.jsonl.tmp.gz"
    with open(tmp, "wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0, compresslevel=6) as gz:
        for shard in sorted((seed / "history").glob("*.json.gz")):
            for product in read_json_gz(shard).values():
                append_product(product, gz)
        if len(seen) != base["productCount"]:
            raise ValueError("Incomplete historical catalog")
        for _, _, lookup, _ in additions:
            for code in lookup:
                if code not in seen:
                    append_product({"code":code, "scope":"drug", "events":[], "active":False,
                                    "state":None,"last":None}, gz)
    latest = [s for s in snapshots if s["scope"]=="drug"][-1]
    expected = latest["count"] + sum(n for d,n in latest.get("추가등재일",{}).items() if d<=asof)
    if counts["activeDrugProducts"] != expected:
        raise ValueError("Active product count failed reconciliation")
    coverage = dict(counts,first=base["firstDate"],latest=maxdates["drug"],herbLatest=maxdates["herb"],
                    snapshotCount=len(snapshots),snapshots=snapshots,asOf=asof)
    (out / "drug-sources.json").write_bytes(json_bytes(sources))
    (out / "drug-coverage.json").write_bytes(json_bytes(coverage))
    tmp.replace(out / "drug.jsonl.gz")
    print("Verified",dict(counts),"snapshots",len(snapshots), "latest", maxdates, flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    for key in ["seed","sources","manifest","output"]:
        ap.add_argument("--"+key,type=Path,required=True)
    ap.add_argument("--as-of", default=datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9))).date().isoformat())
    options=ap.parse_args()
    export(options.seed,options.sources,options.manifest,options.output, options.as_of)
