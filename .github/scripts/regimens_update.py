"""Check the HIRA 허가초과 항암요법 attachment and apply a new version to clinical-tools/regimens.

Exit codes: 0 = checked (unchanged or updated), 0 with held=true in summary = kept old data for review.
Writes a Korean summary to $SUMMARY (markdown) and key=value lines to $GITHUB_OUTPUT.
"""
import base64
import hashlib
import html
import json
import os
import re
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import unquote, urlencode
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parent))
import regimens_parse as P  # noqa: E402

ROOT = Path(__file__).resolve().parents[2] / "clinical-tools" / "regimens"
HOST = "https://www.hira.or.kr"
BOARD = HOST + "/bbsDummy.do?brdBltNo=8&brdScnBltNo=4&pgmid=HIRAA030023030000"
DOWN = HOST + "/bbs/bbsCDownLoad.do?"
CALL = re.compile(r"""downLoadBbs\(\s*['"](\d+)['"]\s*,\s*['"](\d+)['"]\s*,\s*['"](\d+)['"]\s*,\s*['"](\d+)['"]\s*\)""", re.I)
UA = "Mozilla/5.0 (compatible; regimen reference updater/1.0; +https://mopic59-bit.github.io/clinical-tools/regimens/)"
FIELDS = ["code", "disease", "subtype", "regimen", "eligibility", "line", "purpose", "reimbursement", "dose", "notes", "reason"]
NOW = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.") + f"{datetime.now(timezone.utc).microsecond // 1000:03d}Z"


def get(url, referer=None):
    headers = {"User-Agent": UA, "Accept-Language": "ko"}
    if referer:
        headers["Referer"] = referer
    last = None
    for attempt in range(4):
        try:
            with urlopen(Request(url, headers=headers), timeout=90) as r:
                return r.read(), r.headers
        except HTTPError as e:
            last = e
            if e.code in (400, 403, 404, 410):
                raise
        except OSError as e:
            last = e
        time.sleep(5 + 10 * attempt)
    raise last


def file_name(headers):
    disp = headers.get("Content-Disposition", "")
    m = re.search(r"filename\*=UTF-8''([^;]+)", disp, re.I) or re.search(r'filename="?([^";]+)', disp, re.I)
    name = unquote(m.group(1)) if m else ""
    try:
        name = name.encode("latin-1").decode("utf-8")
    except (UnicodeDecodeError, UnicodeEncodeError):
        pass
    return name.strip()


def fetch_official():
    """Return (bytes, filename) of the 사전신청요법·불승인요법 workbook attached to the board post."""
    body, _ = get(BOARD, referer=HOST)
    page = html.unescape(body.decode("utf-8", "replace"))
    calls = list(dict.fromkeys(CALL.findall(page)))
    if not calls:
        raise RuntimeError("게시판 화면에서 첨부파일 링크(downLoadBbs)를 찾지 못했습니다. 화면 구조가 바뀌었는지 확인이 필요합니다.")
    seen = []
    for args in calls[:15]:
        url = DOWN + urlencode(dict(zip(("apndNo", "apndBrdBltNo", "apndBrdTyNo", "apndBltNo"), args)))
        try:
            data, headers = get(url, referer=BOARD)
        except HTTPError as e:
            seen.append(f"{args}: HTTP {e.code}")
            continue
        name = file_name(headers)
        seen.append(name or str(args))
        compact = name.replace(" ", "")
        if data[:2] == b"PK" and ("사전신청요법" in compact or "불승인요법" in compact):
            return data, name, url
    raise RuntimeError("공식 첨부 중 사전신청요법·불승인요법 Excel을 찾지 못했습니다. 확인한 첨부: " + "; ".join(seen))


def norm(text):
    return re.sub(r"\s+", " ", text or "").strip()


def pick(r):
    return {k: r.get(k, "") for k in FIELDS}


def diff(old, new):
    """Return (changes, ambiguous_groups). Matching ignores row moves and whitespace-only edits."""
    changes, ambiguous = [], []
    for status in ("recognized", "rejected", "pending"):
        a = [r for r in old if r["status"] == status]
        b = [r for r in new if r["status"] == status]
        if status == "recognized":
            key = lambda r: r["code"]
        else:
            key = lambda r: norm(r["disease"]) + "|" + norm(r["regimen"])
        ga, gb = {}, {}
        for r in a:
            ga.setdefault(key(r), []).append(r)
        for r in b:
            gb.setdefault(key(r), []).append(r)
        for k in list(dict.fromkeys(list(ga) + list(gb))):
            xa, xb = ga.get(k, []), gb.get(k, [])
            if len(xa) == 1 and len(xb) == 1:
                x, y = xa[0], xb[0]
                fields = [f for f in FIELDS if x.get(f, "") != y.get(f, "")]
                if any(norm(x.get(f, "")) != norm(y.get(f, "")) for f in fields):
                    changes.append(dict(type="modified", before=x, after=y, fields=fields))
                continue
            # rows that are identical (apart from row position) on both sides cancel out
            rest_b = list(xb)
            rest_a = []
            for x in xa:
                same = next((y for y in rest_b if all(norm(x.get(f, "")) == norm(y.get(f, "")) for f in FIELDS)), None)
                if same:
                    rest_b.remove(same)
                else:
                    rest_a.append(x)
            if not rest_a and not rest_b:
                continue
            group = f"{status}|{k}"
            if status == "recognized" and k and (len(xa) > 1 or len(xb) > 1):
                ambiguous.append(group)
            for x in rest_a:
                c = dict(type="removed", before=x)
                if len(xa) > 1 or len(xb) > 1:
                    c["reviewGroup"] = group
                changes.append(c)
            for y in rest_b:
                c = dict(type="added", after=y)
                if len(xa) > 1 or len(xb) > 1:
                    c["reviewGroup"] = group
                changes.append(c)
    return changes, ambiguous


def sanity(old_meta, new_meta):
    problems = []
    o, n = old_meta["counts"], new_meta["counts"]
    for k in ("recognizedRows", "rejected"):
        if n[k] < o[k] * 0.9:
            problems.append(f"{k} 건수 급감 {o[k]} → {n[k]}")
    if n["recognizedRows"] < 500 or n["rejected"] < 500:
        problems.append(f"필수 내용 부족: 인정 {n['recognizedRows']}행, 불승인 {n['rejected']}행")
    return problems


def write_json(path, obj, compact=False):
    text = json.dumps(obj, ensure_ascii=False, separators=(",", ":") if compact else None)
    path.write_text(text, encoding="utf-8")


def label(r):
    tag = {"recognized": "인정", "rejected": "불승인", "pending": "검토 중"}[r["status"]]
    code = f"#{r['code']} " if r.get("code") else ""
    return f"[{tag}] {code}{norm(r['regimen'])[:120]} — {norm(r['disease'])}"


def main():
    force = os.environ.get("FORCE_APPLY_AMBIGUOUS") == "true"
    data_p, state_p, orig_p = ROOT / "data.json", ROOT / "state.json", ROOT / "originals.json"
    data = json.loads(data_p.read_text("utf-8"))
    state = json.loads(state_p.read_text("utf-8"))
    originals = json.loads(orig_p.read_text("utf-8"))
    out = dict(changed="false", held="false", failed="false", title="")
    lines = []

    def check(status, message, **extra):
        state["checks"].insert(0, dict(time=NOW, status=status, message=message, sourceUrl=BOARD, **extra))

    try:
        blob, name, url = fetch_official()
    except Exception as e:  # network, page structure, 410 ...
        msg = f"업데이트 보류: 공식 첨부 확보 실패 ({str(e)[:300]}). 기존 자료 유지."
        check("failed", msg)
        write_json(state_p, state)
        out.update(failed="true", title="허가초과 항암요법: 공식 첨부 확인 실패")
        lines += [msg, "", f"공식 게시판: {BOARD}"]
        return finish(out, lines)

    sha = hashlib.sha256(blob).hexdigest()
    current_file = originals["aliases"].get(originals["current"], originals["current"])
    if sha == current_file:
        msg = f"공식 첨부 {name} 확인: 현재 적용 원본과 바이트 동일, 변경 없음."
        check("unchanged", msg, fileName=name, fileHash=sha)
        write_json(state_p, state)
        lines.append(msg)
        return finish(out, lines)

    with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as t:
        t.write(blob)
    try:
        new = P.build(t.name, name)
    except P.FormatChanged as e:
        msg = f"업데이트 보류: 새 원본 {name}의 형식이 바뀌었습니다 ({e}). 기존 자료 유지, 확인 필요."
        check("failed", msg, fileName=name, fileHash=sha)
        store_original(originals, sha, blob)
        write_json(state_p, state); write_json(orig_p, originals, compact=True)
        out.update(held="true", title=f"허가초과 항암요법: 새 원본 형식 변경 확인 필요 ({name})")
        return finish(out, [msg])

    changes, ambiguous = diff(data["records"], new["records"])
    history_changed = data["history"] != new["history"]
    problems = sanity(data["metadata"], new["metadata"])
    store_original(originals, sha, blob)

    if not changes and not history_changed:
        msg = f"공식 첨부 {name} 확인: 파일은 새로 저장됐으나 요법 내용 변경 없음(날짜 자동계산·문서 속성만 다름)."
        check("unchanged", msg, fileName=name, fileHash=sha)
        write_json(state_p, state); write_json(orig_p, originals, compact=True)
        lines.append(msg)
        return finish(out, lines)

    summary = summarize(changes, history_changed)
    if problems or (ambiguous and not force):
        why = "; ".join(problems + ([f"동일 코드 복수 행 대응 불명확: {', '.join(g.split('|')[1] for g in ambiguous)}"] if ambiguous else []))
        msg = f"업데이트 보류: 공식 첨부 {name} 검증 완료, 반영 전 확인 필요 ({why}). 검색 자료는 기존판 유지."
        check("failed", msg, fileName=name, fileHash=sha)
        write_json(state_p, state); write_json(orig_p, originals, compact=True)
        out.update(held="true", title=f"허가초과 항암요법: 새 원본 {name} 반영 전 확인 필요")
        lines += [msg, "", "### 감지된 변경", *summary,
                  "", "확인 후 그대로 반영하려면 Actions의 이 워크플로를 `apply_ambiguous=true`로 수동 실행하세요."]
        return finish(out, lines)

    prev = state["currentHash"]
    state["versions"].insert(0, dict(hash=sha, previousHash=prev, time=NOW, fileName=name, sourceUrl=BOARD,
                                     changes=changes, historyChanged=history_changed,
                                     counts=dict(added=sum(c["type"] == "added" for c in changes),
                                                 removed=sum(c["type"] == "removed" for c in changes),
                                                 modified=sum(c["type"] == "modified" for c in changes))))
    state["currentHash"] = sha
    originals["current"] = sha
    c = state["versions"][0]["counts"]
    msg = (f"공식 첨부 {name} 자동 다운로드·원본 검증 후 반영: 추가 {c['added']} / 삭제 {c['removed']} / 수정 {c['modified']}"
           + (", 원문 변경대비표 변경" if history_changed else "") + ("" if not ambiguous else " (사용자 승인으로 복수 행 코드 반영)") + ".")
    check("updated", msg, fileName=name, fileHash=sha)
    write_json(data_p, new)
    write_json(state_p, state)
    write_json(orig_p, originals, compact=True)
    out.update(changed="true", title=f"허가초과 항암요법 갱신: {name}", token=new["metadata"]["filenameDateToken"])
    lines += [msg, "", "### 변경 내용", *summary]
    return finish(out, lines)


def store_original(originals, sha, blob):
    originals["files"].setdefault(sha, base64.b64encode(blob).decode())
    originals["aliases"][sha] = sha


def summarize(changes, history_changed):
    names = {"added": "추가", "removed": "삭제", "modified": "수정"}
    rows = []
    for c in changes:
        r = c.get("after") or c.get("before")
        extra = f" (변경 항목: {', '.join(c['fields'])})" if c["type"] == "modified" else ""
        rows.append(f"- {names[c['type']]} · {label(r)}{extra}")
    if history_changed:
        rows.append("- 원문 ‘허가초과 항암요법 변경대비표’ 시트 내용 변경")
    return rows


def finish(out, lines):
    out.setdefault("token", "")
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
            for k, v in out.items():
                f.write(f"{k}={v}\n")
    body = "\n".join(lines + ["", "사이트: https://mopic59-bit.github.io/clinical-tools/regimens/updates.html"])
    if os.environ.get("SUMMARY"):
        Path(os.environ["SUMMARY"]).write_text(body, encoding="utf-8")
    print(body)
    return 0


if __name__ == "__main__":
    sys.exit(main())
