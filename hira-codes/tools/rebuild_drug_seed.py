"""Rebuild historical product history from the public worksheets pinned in drug-coverage.json.

python rebuild_drug_seed.py --coverage drug-coverage.json --sources ORIGINAL_DRUG_FOLDER
    --output rebuilt-seed [--through 2026-10-01]
Requires openpyxl and xlrd. Then run export_drugs.py with the rebuilt seed, originals and
the notices manifest. The coverage file records the exact workbook, sheet and SHA-256.
"""
import argparse
import collections
import gzip
import hashlib
import io
import json
import re
import zipfile
from pathlib import Path

import openpyxl
import xlrd
from export_drugs import FIELDS, clean, json_bytes


def excel_data(path):
    if path.suffix.lower() != ".zip":
        yield path.read_bytes()
        return
    with zipfile.ZipFile(path) as archive:
        for member in archive.infolist():
            if member.filename.lower().endswith((".xls", ".xlsx")):
                yield archive.read(member)


def sheet_rows(data, title):
    if data.startswith(b"PK"):
        book = openpyxl.load_workbook(io.BytesIO(data),read_only=True,data_only=True)
        try:
            if title in book.sheetnames:
                yield book[title].values
        finally:
            book.close()
    else:
        book = xlrd.open_workbook(file_contents=data,on_demand=True)
        try:
            if title in book.sheet_names():
                sheet = book.sheet_by_name(title)
                yield (sheet.row_values(index) for index in range(sheet.nrows))
        finally:
            book.release_resources()


def extract_rows(rows, herbal):
    rows = iter(rows)
    for _ in range(14):
        keys = [re.sub(r"\s+","",clean(v)) for v in next(rows, ())]
        if set(keys).intersection(("제품코드","신코드","표준코드")) and set(keys).intersection(("제품명","품명")):
            break
    else:
        raise ValueError("Missing product code/name headers")

    def column(*names):
        return next((keys.index(n) for n in names if n in keys), None)
    fields = [column("식약분류","분류"),column("주성분코드","성분코드"),column("주성분명"),
              column("제품명","품명"),column("업체명","업소명","제약사명"),column("규격","단위(g)"),
              column("단위"),column("상한금액표금액","상한금액","상한금액(원)"),column("투여"),column("전일")]
    product_col = column("제품코드","신코드","표준코드")
    old_col = column("구코드","목록정비전코드")
    states, aliases, ingredients, variants = {}, {}, {}, {}
    section = ""
    code_pattern = re.compile(r"[A-Za-z0-9]{8,9}")
    for row in rows:
        def get(index):
            return clean(row[index]) if index is not None and index < len(row) else ""
        code = get(product_col)
        ingredient_code = get(fields[1])
        if not get(fields[3]):
            if code and not code_pattern.fullmatch(code):
                section = code
                if ingredient_code:
                    ingredients[ingredient_code] = code
            continue
        if not code_pattern.fullmatch(code):
            continue
        state = [get(index) for index in fields]
        if fields[2] is None:
            state[2] = ingredients.get(ingredient_code, section if not ingredient_code else "")
        if herbal:
            state[0],state[1],state[6],state[8] = "","","g","내복"
        if code in states and states[code] != state:
            existing = variants.setdefault(code,[states[code]])
            if state not in existing:
                existing.append(state)
        states[code] = state
        if code_pattern.fullmatch(get(old_col)):
            aliases[code] = get(old_col)
    observed_columns = {i for i, idx in enumerate(fields) if idx is not None}
    if ingredients:
        observed_columns.add(2)
    return states, aliases, observed_columns, variants


def load_selection(root, item, herbal):
    path = root / item["file"]
    with path.open("rb") as stream:
        if hashlib.file_digest(stream,"sha256").hexdigest().lower() != item["sha"].lower():
            raise ValueError(f"Original changed: {path.name}")
    for data in excel_data(path):
        for rows in sheet_rows(data,item["sheet"]):
            return extract_rows(rows,herbal)
    raise ValueError(f"Missing sheet {item['sheet']} in {path.name}")


def rebuild(coverage, root, output, through):
    metadata = json.loads(coverage.read_bytes())
    snapshots = [s for s in metadata["snapshots"] if s["date"]<=through]
    if not snapshots:
        raise ValueError("No source worksheets in interval")
    products, last, aliases, variants_by_post = {}, {"drug":{}, "herb":{}}, {}, {}
    for sid, snapshot in enumerate(snapshots):
        scope = snapshot["scope"]
        date = snapshot["date"]
        old = last[scope]
        delta = all("별지" in item["sheet"] for item in snapshot["files"]) and scope == "herb"
        states = dict(old) if delta else {}
        for item in snapshot["files"]:
            parsed, partners, columns, variants = load_selection(root,item,scope=="herb")
            if scope=="drug" and variants:
                variants_by_post.setdefault(snapshot["id"],{}).update(variants)
            aliases.update(partners)
            if delta and "삭제" in item["sheet"]:
                continue
            for code,state in parsed.items():
                if code in old:
                    state = [v if v or i in columns else old[code][i] for i,v in enumerate(state)]
                states[code] = state
        if len(states) != snapshot["count"]:
            raise ValueError(f"{date}: expected {snapshot['count']} codes, found {len(states)}")
        for code,state in states.items():
            product = products.setdefault(code, {"code":code,"scope":scope,"events":[]})
            if code not in old:
                label = "baseline" if not old else "readd" if product["events"] else "add"
                product["events"].append([date,label,sid,state])
            elif state != old[code]:
                product["events"].append([date,"change",sid,state])
            product.update(active=True, last=date, state=state)
        for code in old.keys()-states.keys():
            products[code]["active"] = False
            products[code]["events"].append([date,"delete",sid,None])
        last[scope] = states
        print(date,scope,len(states),flush=True)

    shards = collections.defaultdict(dict)
    for code,product in products.items():
        product["aliases"] = [aliases[code]] if code in aliases else []
        shard_id = int(hashlib.sha256(code.encode()).hexdigest()[:8],16)%64
        shards[shard_id][code] = product
    history = output/"history"
    history.mkdir(parents=True,exist_ok=True)
    for i in range(64):
        (history/f"{i}.json.gz").write_bytes(gzip.compress(json_bytes(shards[i]),mtime=0))
    meta = {"schema":1, "fields":FIELDS, "firstDate":snapshots[0]["date"],
            "latestDate":max(s["date"] for s in snapshots if s["scope"]=="drug"),
            "productCount":len(products),"snapshots":snapshots}
    (output/"meta.json").write_bytes(json_bytes(meta))
    (output/"drug-variants.json").write_bytes(json_bytes(variants_by_post))
    print("Verified source snapshots",len(snapshots),"unique codes",len(products),flush=True)


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    for key in ("coverage","sources","output"):
        args.add_argument("--"+key,required=True,type=Path)
    args.add_argument("--through",default="2026-10-01")
    opt = args.parse_args()
    rebuild(opt.coverage,opt.sources,opt.output,opt.through)
