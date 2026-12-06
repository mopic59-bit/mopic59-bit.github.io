"""Create per-shard search hints. A shard can be skipped only if a term cannot match."""
from pathlib import Path
import base64
import gzip
import hashlib
import json
import re
import sys
import unicodedata


def build(root, group):
    path = root / (group + ".json")
    meta = json.loads(path.read_bytes())
    hints = []
    for filename in meta["indexes"]:
        rows = json.loads(gzip.decompress((root / filename).read_bytes()))
        pairs, kinds, chars = set(), set(), set()
        for row in rows:
            kinds.add(row[2])
            values=[v for fields in (row[8] if len(row)>8 else []) for v in fields[1:-1]]
            text = unicodedata.normalize("NFKC", " | ".join([row[0],row[1],row[3],*values])).lower()
            text = re.sub(r"[\s·ㆍ_\-]+","",text)
            chars.update(text)
            pairs.update(a+b for a,b in zip(text,text[1:]))
        bits=bytearray(4096)
        for a,b in pairs:
            bit=(ord(a)*40503+ord(b)*34283)&32767
            bits[bit>>3]|=1<<(bit&7)
        hints.append([sorted(kinds),"".join(sorted(chars)),base64.b64encode(bits).decode("ascii")])
    payload = gzip.compress(json.dumps(hints,ensure_ascii=False,separators=(",",":")).encode(),mtime=0)
    name=f"{group}/routes-{hashlib.sha256(payload).hexdigest()[:12]}.bin"
    (root/name).write_bytes(payload)
    meta["routes"]=name
    meta["routesFormat"]=2
    path.write_text(json.dumps(meta,ensure_ascii=False,separators=(",",":")),encoding="utf8")
    print(group, len(hints), len(payload),flush=True)


if __name__=="__main__":
    build(Path(__file__).resolve().parents[1]/"data",sys.argv[1])
