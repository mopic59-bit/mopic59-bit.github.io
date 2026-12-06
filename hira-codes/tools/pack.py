"""Package one validated JSONL stream into searchable, immutable browser assets."""
import argparse
from collections import Counter
from datetime import date
import gzip
import hashlib
import json
from pathlib import Path


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()


def stable_unique(items):
    return list(dict.fromkeys(item.strip() for item in items if isinstance(item, str) and item.strip()))


def pack(key, records, sources_path, out):
    dest = out / key
    dest.mkdir(parents=True, exist_ok=True)
    def save(prefix, obj):
        compressed = gzip.compress(encode(obj), compresslevel=6, mtime=0)
        name = f"{prefix}-{hashlib.sha256(compressed).hexdigest()[:12]}.bin"
        (dest / name).write_bytes(compressed)
        return f"{key}/{name}"
    sources = json.loads(sources_path.read_text(encoding="utf-8-sig"))
    meta = dict(key=key, codes=0, events=0, kinds=Counter(), labels=[], dates=[],
                sources=save("sources", sources), indexes=[], histories=[])
    labels, dates = {}, {}
    records_buffer, index_buffer = [], []
    def flush_history():
        if records_buffer:
            meta["histories"].append(save("history", records_buffer))
            records_buffer.clear()
    def flush_index():
        if index_buffer:
            meta["indexes"].append(save("index", index_buffer))
            index_buffer.clear()
    with gzip.open(records, "rt", encoding="utf-8-sig") as stream:
        history_size = 0
        for line in stream:
            row = json.loads(line)
            code, kind, name = row["code"], row["kind"], row["name"]
            events = sorted(row["events"], key=lambda e: e[0])
            if not (isinstance(code, str) and code.strip() and events):
                raise ValueError(f"Empty code or history: {code!r}")
            aliases = row.get("aliases") or []
            if isinstance(aliases, str):
                aliases = [aliases]
            aliases = stable_unique([*aliases, *(e[2] for e in events)])
            periods = []
            for event in events:
                day, label, _, _, _, src = event[:6]
                date.fromisoformat(day)
                if not isinstance(src, int) or not 0 <= src < len(sources):
                    raise ValueError(f"Source index out of range for {code}: {src}")
                i, j = dates.setdefault(day, len(dates)), labels.setdefault(label, len(labels))
                periods.extend((i,j))
            index_buffer.append([code, name, kind, " | ".join(s for s in aliases if s != name),
                                 len(meta["histories"]), len(records_buffer), periods])
            if row.get("fields"):
                index_buffer[-1].extend([[],row["fields"]])
                meta["fieldCodes"] = meta.get("fieldCodes", 0) + 1
            records_buffer.append([code, events])
            history_size += len(line)
            meta["kinds"][kind] += 1
            meta["codes"] += 1
            meta["events"] += len(events)
            if history_size >= 2_000_000:
                flush_history()
                history_size = 0
            if len(index_buffer) == 4200:
                flush_index()
    flush_index()
    flush_history()
    meta["dates"], meta["labels"] = list(dates), list(labels)
    (out / (key + ".json")).write_bytes(encode(meta))
    print(key, meta["codes"], meta["events"], len(meta["histories"]), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("group", choices=["drug","fee","material","drg"])
    parser.add_argument("records", type=Path)
    parser.add_argument("sources", type=Path)
    parser.add_argument("--out", type=Path, default=Path(__file__).resolve().parents[1]/"data")
    args = parser.parse_args()
    pack(args.group,args.records,args.sources,args.out)
