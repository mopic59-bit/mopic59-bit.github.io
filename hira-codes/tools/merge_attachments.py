"""Merge distinct notice partitions and record their byte-exact repository object."""
from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path
import sys

def merge(parts,register,dest):
    rows=json.loads(gzip.decompress(register.read_bytes()))
    required={r["category"]+"/"+r["id"] for r in rows}
    links={}
    for p in sorted(parts.rglob("links-*.bin")):
        records=json.loads(gzip.decompress(p.read_bytes()))
        if records.keys() & links.keys():raise ValueError("Duplicated partition")
        links.update(records)
    if required!=links.keys():raise ValueError("Notice coverage mismatch")
    statuses=Counter(v[0] for v in links.values())
    packed=gzip.compress(json.dumps(links,ensure_ascii=False,separators=(",",":")).encode(),mtime=0)
    dest.mkdir(parents=True,exist_ok=True)
    (dest/"official-attachments.bin").write_bytes(packed)
    sha=hashlib.sha1(b"blob "+str(len(packed)).encode()+b"\0"+packed).hexdigest()
    stats=dict(checked=len(links),statuses=statuses,attachments=sum(len(v[1]) for v in links.values()),
               tabular=sum(a[1] in ("xls","xlsx","xlsm","xlsb","csv","zip") for v in links.values() for a in v[1]),
               sha=sha,bytes=len(packed))
    (dest/"official-attachments.json").write_text(json.dumps(stats,ensure_ascii=False,indent=2),encoding="utf8")
    print(stats,flush=True)

if __name__=="__main__":
    merge(*map(Path,sys.argv[1:4]))
