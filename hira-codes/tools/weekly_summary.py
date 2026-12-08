"""Summarize one weekly update for the site ('최근 변경') and for the GitHub notification.

python tools/weekly_summary.py pending --out WORK/pending.json   # before normalize.py
python tools/weekly_summary.py report --pending WORK/pending.json --markdown WORK/summary.md

'pending' lists the posts in data/pending/ that are not yet part of the published data.
'report' runs after normalize.py: it collects the history rows that came from those posts,
writes data/updates/<date>.json, keeps the last 52 runs in data/updates/index.json, and
writes a Markdown summary. It prints CHANGED=1 when there is anything to report.
"""
import argparse
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
import gzip
import json
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
DATA = HERE.parent / "data"
SITE = "https://mopic59-bit.github.io/hira-codes/"
GROUPS = {"fee": "행위·검사", "material": "치료재료", "drug": "약제"}
POST = re.compile(r"brdBltNo=(\d+)")
ORDER = ["신규·재등재", "금액 변경", "명칭 변경", "변경", "삭제·중지", "시행 예정"]
SAMPLE = 40


def read(name):
    return json.loads(gzip.decompress((DATA / name).read_bytes()))


def meta(key):
    return json.loads((DATA / (key + ".json")).read_bytes())


def kind_of(label):
    if "예정" in label:
        return "시행 예정"
    if re.search(r"삭제|제외|중지|정지|종료", label):
        return "삭제·중지"
    if re.search(r"신설|추가|재수록|등재|신규", label):
        return "신규·재등재"
    if re.search(r"금액|상한|점수|단가", label):
        return "금액 변경"
    if re.search(r"품명|명칭", label):
        return "명칭 변경"
    return "변경"


def unmerged():
    found = {}
    for key in GROUPS:
        sources = read(meta(key)["sources"])
        have = {m.group(1) for s in sources if (m := POST.search(s[2] or ""))}
        for path in sorted((DATA / "pending").glob(f"{key}-*.json.gz")):
            add = json.loads(gzip.decompress(path.read_bytes()))
            posts = add.get("posts") or [add["post"]]
            if not all(p in have for p in posts):
                found.setdefault(key, []).extend(posts)
    return found


def rows_from(key, posts):
    """History rows whose source is one of the given posts, after normalize.py merged them."""
    m = meta(key)
    sources = read(m["sources"])
    wanted = {i for i, s in enumerate(sources) if (p := POST.search(s[2] or "")) and p.group(1) in posts}
    counts, samples, codes = Counter(), defaultdict(list), defaultdict(set)
    new_codes = 0
    shard_no, shard = -1, None
    for part in m["indexes"]:
        for row in read(part):
            if row[4] != shard_no:
                shard_no, shard = row[4], read(m["histories"][row[4]])
            code, events = shard[row[5]]
            hits = [e for e in events if e[5] in wanted]
            if not hits:
                continue
            if len(hits) == len(events):
                new_codes += 1
            for e in hits:
                k = "신규·재등재" if len(hits) == len(events) and kind_of(e[1]) in ("변경", "금액 변경", "명칭 변경") else kind_of(e[1])
                if code in codes[k]:
                    continue
                codes[k].add(code)
                counts[k] += 1
                if len(samples[k]) < SAMPLE:
                    samples[k].append([code, e[2] or row[1], e[1], e[3], e[0]])
    return dict(counts={k: counts[k] for k in ORDER if counts[k]}, samples={k: samples[k] for k in ORDER if samples[k]},
                newCodes=new_codes)


def report(args):
    pending = json.loads(args.pending.read_text("utf8")) if args.pending and args.pending.is_file() else {}
    posts_report = DATA / "updates" / "new-posts.json"
    posts = json.loads(posts_report.read_text("utf8")) if posts_report.is_file() else {"added": []}
    today = datetime.now(timezone(timedelta(hours=9))).date().isoformat()
    groups = {}
    for key, ids in pending.items():
        groups[key] = dict(label=GROUPS[key], posts=ids, **rows_from(key, set(ids)))
    current = {}
    for key in ("fee", "material"):
        cur = meta(key).get("current")
        if cur:
            current[key] = cur
    added = [dict(category=n["category"], id=n["id"], title=n["title"], posted=n["posted"],
                  effective=n.get("effective", ""), url=n["url"]) for n in posts.get("added", [])]
    entry = dict(date=today, posts=added, groups=groups, current=current)
    folder = DATA / "updates"
    folder.mkdir(exist_ok=True)
    (folder / f"{today}.json").write_text(json.dumps(entry, ensure_ascii=False, indent=1), encoding="utf8")
    index_path = folder / "index.json"
    index = json.loads(index_path.read_text("utf8")) if index_path.is_file() else []
    brief = dict(date=today, file=f"updates/{today}.json", posts=len(added),
                 changes={k: sum(g["counts"].values()) for k, g in groups.items()})
    index = [brief] + [i for i in index if i["date"] != today]
    for old in index[52:]:
        (DATA / old["file"]).unlink(missing_ok=True)
    index_path.write_text(json.dumps(index[:52], ensure_ascii=False, indent=1), encoding="utf8")
    changed = bool(added or any(g["counts"] for g in groups.values()))
    lines = [f"# 심평원 코드 주간 업데이트 ({today})", ""]
    if not changed:
        lines.append("이번 주에는 새 게시물과 코드 변경이 없습니다.")
    if added:
        lines += [f"## 새 게시물 {len(added)}건", ""]
        for n in added:
            title = n["title"].replace("[", "\\[").replace("]", "\\]")
            lines.append(f"- {n['category']} · [{title}]({n['url']}) · 게시 {n['posted']}"
                         + (f" · 시행 {n['effective']}" if n["effective"] else ""))
        lines.append("")
    for key, g in groups.items():
        total = sum(g["counts"].values())
        lines += [f"## {g['label']}: 코드 {total:,}건 변경 (게시물 {', '.join(g['posts'])})", ""]
        lines.append(" · ".join(f"{k} {v:,}" for k, v in g["counts"].items()) or "반영된 변경 없음")
        lines.append("")
        for k, rows in g["samples"].items():
            shown = rows[:10]
            lines.append(f"**{k}** " + ", ".join(
                f"[{c}]({SITE}?q={c}&code={c}) {name[:30]}" + (f" ({amount})" if amount else "") for c, name, _, amount, _ in shown)
                + (f" 외 {g['counts'][k] - len(shown):,}건" if g["counts"][k] > len(shown) else ""))
            lines.append("")
    for key, cur in current.items():
        lines.append(f"- {GROUPS[key]} 현행 목록 대조: {cur['effective']} 시행 전체 목록 (게시물 {cur['post']}, 코드 {cur['count']:,}개)")
    groups_without = [n for n in added if n["category"] == "포괄수가(DRG)"]
    if groups_without:
        lines += ["", "포괄수가(DRG) 게시물은 게시물 목록에만 추가했습니다. 코드 이력 반영은 원문 확인 후 진행합니다."]
    lines += ["", f"사이트: {SITE}"]
    args.markdown.write_text("\n".join(lines) + "\n", encoding="utf8")
    print("CHANGED=" + ("1" if changed else "0"))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("step", choices=["pending", "report"])
    parser.add_argument("--out", type=Path)
    parser.add_argument("--pending", type=Path)
    parser.add_argument("--markdown", type=Path)
    args = parser.parse_args()
    if args.step == "pending":
        found = unmerged()
        args.out.write_text(json.dumps(found, ensure_ascii=False), encoding="utf8")
        print("반영 대기 게시물:", found or "없음")
    else:
        report(args)


if __name__ == "__main__":
    main()
