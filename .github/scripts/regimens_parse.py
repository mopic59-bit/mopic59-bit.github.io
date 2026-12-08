"""Parse the HIRA 허가초과 항암요법 workbook into the data.json schema used by clinical-tools/regimens.

Cell text is kept exactly as written in the workbook (no trimming, no rewording).
"""
import hashlib
import json
import re
from datetime import datetime

import openpyxl

SHEET_GUIDE = "안내"
SHEET_PENDING = "검토중인 허가초과 항암요법"
SHEET_RECOGNIZED = "인정되고 있는 허가초과 항암요법(용법용량포함)"
SHEET_REJECTED = "불승인 요법"
SHEET_HISTORY = "허가초과 항암요법 변경대비표"
REQUIRED = [SHEET_GUIDE, SHEET_PENDING, SHEET_RECOGNIZED, SHEET_REJECTED, SHEET_HISTORY]
EMPTY = dict(code="", disease="", subtype="", regimen="", eligibility="", line="", purpose="",
             reimbursement="", dose="", notes="", reason="")
RECOGNIZED_HEADER = ["요법코드", "암종", "세부암종", "항암화학요법", "투여대상", "투여단계", "투여요법", "급여상세사항"]
REJECTED_HEADER = ["연번", "암 종", "항암화학요법", "불인정 사유", "비고"]
PENDING_HEADER = ["연번", "암종", "항암요법"]


class FormatChanged(Exception):
    """The workbook no longer has the layout this parser was checked against."""


def s(value):
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if isinstance(value, datetime):
        return str(value)
    return str(value)


def raw(value):
    if isinstance(value, datetime):
        return str(value)
    return value


def is_formula(value):
    return isinstance(value, str) and value.startswith("=")


def merged_value(ws, row, col):
    """Value of a cell, taking it from the top-left cell when it sits inside a merged range."""
    for rng in ws.merged_cells.ranges:
        if rng.min_row <= row <= rng.max_row and rng.min_col <= col <= rng.max_col:
            return ws.cell(rng.min_row, rng.min_col).value, (rng.min_row, rng.min_col) != (row, col)
    return ws.cell(row, col).value, False


def header(ws, row, cols):
    return [re.sub(r"\s+", " ", s(ws.cell(row, c).value)).strip() for c in cols]


def parse(path):
    wb = openpyxl.load_workbook(path)  # formulas kept as text
    missing = [n for n in REQUIRED if n not in wb.sheetnames]
    if missing:
        raise FormatChanged(f"시트 없음: {missing}")
    cached = openpyxl.load_workbook(path, data_only=True)
    records, history = [], []

    # 인정 요법
    ws = wb[SHEET_RECOGNIZED]
    got = header(ws, 2, range(2, 10))
    if got != RECOGNIZED_HEADER:
        raise FormatChanged(f"인정 요법 머리글 변경: {got}")
    for row in range(3, ws.max_row + 1):
        vals = [ws.cell(row, c).value for c in range(2, 13)]
        if all(v is None or s(v).strip() == "" for v in vals):
            continue
        code, disease, subtype, regimen, elig, line, purpose, reimb, dose, notes = (s(v) for v in vals[:10])
        records.append(dict(id=f"recognized-{row}", status="recognized", code=code, disease=disease,
                            subtype=subtype, regimen=regimen, eligibility=elig, line=line, purpose=purpose,
                            reimbursement=reimb, dose=dose, notes=notes, reason="", sourceSheet=SHEET_RECOGNIZED,
                            sourceRow=row, requiresReimbursementReview=reimbursement_review(reimb),
                            duplicateCode=False))
    counts = {}
    for r in records:
        counts[r["code"]] = counts.get(r["code"], 0) + 1
    for r in records:
        r["duplicateCode"] = bool(r["code"]) and counts[r["code"]] > 1

    # 불승인 요법
    ws = wb[SHEET_REJECTED]
    got = header(ws, 3, range(1, 6))
    if got != REJECTED_HEADER:
        raise FormatChanged(f"불승인 머리글 변경: {got}")
    for row in range(4, ws.max_row + 1):
        disease = ws.cell(row, 2).value
        regimen = ws.cell(row, 3).value
        if (disease is None or s(disease).strip() == "") and (regimen is None or s(regimen).strip() == ""):
            continue
        reason, from_merge = merged_value(ws, row, 4)
        seq = ws.cell(row, 1).value
        seq = str(row - 3) if is_formula(seq) and s(seq).replace(" ", "").upper() == "=ROW()-3" else s(seq)
        rec = dict(EMPTY, id=f"rejected-{row}", status="rejected", disease=s(disease), regimen=s(regimen),
                   notes=s(ws.cell(row, 5).value), reason=s(reason), sourceSheet=SHEET_REJECTED, sourceRow=row,
                   sequence=seq, reasonFromMergedCell=from_merge)
        later = re.search(r"(\d{4})\s*승인요법으로\s*변경", rec["notes"])
        if later:
            rec["laterRecognizedCode"] = later.group(1)
        records.append(rec)

    # 검토 중
    ws = wb[SHEET_PENDING]
    got = header(ws, 4, range(1, 4))
    if got != PENDING_HEADER:
        raise FormatChanged(f"검토 중 머리글 변경: {got}")
    for row in range(5, ws.max_row + 1):
        vals = [ws.cell(row, c).value for c in range(1, 4)]
        if vals[2] is None or s(vals[2]).strip() == "":
            continue
        records.append(dict(EMPTY, id=f"pending-{row}", status="pending", disease=s(vals[1]),
                            regimen=s(vals[2]), sourceSheet=SHEET_PENDING, sourceRow=row, sequence=s(vals[0])))

    # 변경대비표
    ws = wb[SHEET_HISTORY]
    for row in range(5, ws.max_row + 1):
        cells = {c: ws.cell(row, c).value for c in range(2, 16)}
        if cells[2] is None and cells[3] is None:
            continue
        side = lambda a: dict(code=s(cells[a]), regimen=s(cells[a + 1]), eligibility=s(cells[a + 2]),
                              line=s(cells[a + 3]), dose=s(cells[a + 4]))
        rawcells = {f"{openpyxl.utils.get_column_letter(c)}{row}": raw(v) for c, v in cells.items()}
        history.append(dict(id=f"change-{row}", sourceSheet=SHEET_HISTORY, sourceRow=row,
                            source=dict(sheet=SHEET_HISTORY, row=row), sequence=s(cells[2]),
                            changeType=s(cells[3]), effectiveDateRaw=s(cells[4]), before=side(5), after=side(10),
                            reason=s(merged_value(ws, row, 15)[0]), rawCells=rawcells))

    # 안내
    ws = wb[SHEET_GUIDE]
    rawg = {f"A{r}": ws.cell(r, 1).value for r in range(1, ws.max_row + 1) if ws.cell(r, 1).value not in (None, "")}
    texts = list(rawg.values())
    guide = dict(general=texts[0] if texts else "",
                 rituximab=next((t for t in texts[1:] if "rituximab" in t), ""),
                 recognizedHeader=s(wb[SHEET_RECOGNIZED].cell(1, 2).value),
                 pendingHeader=s(wb[SHEET_PENDING].cell(1, 1).value), rawCells=rawg)

    cached_today = []
    for sheet in REQUIRED[1:]:
        for row in wb[sheet].iter_rows(min_row=1, max_row=3):
            for c in row:
                if isinstance(c.value, str) and c.value.replace(" ", "").upper() == "=TODAY()":
                    v = cached[sheet][c.coordinate].value
                    cached_today.append(dict(sheet=sheet, cell=c.coordinate, cachedValue=s(v)))
    return records, history, guide, cached_today, wb.properties


def reimbursement_review(text):
    """Flag 본인부담 ratios whose denominator is not 100 (likely a typo in the source)."""
    return any(b != "100" for _, b in re.findall(r"(\d+)\s*/\s*(\d+)", text))


def semantic_hash(records, history):
    payload = json.dumps(dict(records=records, history=history), ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def build(path, file_name):
    records, history, guide, cached_today, props = parse(path)
    token = re.search(r"_(\d{6})\.xlsx?$", file_name)
    st = lambda k: sum(1 for r in records if r["status"] == k)
    rec = [r for r in records if r["status"] == "recognized"]
    meta = dict(fileName=file_name, sourceDateUnverified=True, filenameDateToken=token.group(1) if token else "",
                cachedTodayFormulaValues=cached_today,
                modifiedMetadata=str(props.modified) if props.modified else "",
                counts=dict(recognizedRows=len(rec), recognizedUniqueCodes=len({r["code"] for r in rec}),
                            rejected=st("rejected"), pending=st("pending"), changes=len(history)),
                note="원문 파일 기준. TODAY() 날짜는 공식 내용 기준일로 확정할 수 없음.",
                semanticHash=semantic_hash(records, history))
    return dict(metadata=meta, records=records, history=history, guide=guide, note=meta["note"])
