"""Merge source-qualified local HIRA extracts with the published history, one category at a time."""
from collections import defaultdict
from contextlib import ExitStack
from functools import lru_cache
import gzip, hashlib, json, lzma, re, sys, zlib
from pathlib import Path
from urllib.parse import urlsplit

from pack import encode,pack
from routes import build as routes
from verify import verify

def unpack(parts,work):
    files=[]
    for i,entry in enumerate(json.loads((parts/"manifest.json").read_bytes())):
        target=work/(parts.name+str(i)+".gz");digest=hashlib.sha256()
        with target.open("wb") as out:
            for name in entry["parts"]:
                if not re.fullmatch(r"[01]-\d+\.part",name):raise ValueError(name)
                value=(parts/name).read_bytes();out.write(value);digest.update(value)
        if digest.hexdigest()!=entry["sha256"]:raise ValueError("Part integrity check failed")
        files.append(target)
    return files

def published(data,k):
    meta=json.loads((data/(k+".json")).read_bytes())
    @lru_cache(maxsize=5)
    def read(name):return json.loads(gzip.decompress((data/name).read_bytes()))
    def rows():
        for f in meta["indexes"]:
            for r in read(f):
                code,events=read(meta["histories"][r[4]])[r[5]]
                if code!=r[0]:raise ValueError("Invalid historical index")
                events=list(events)
                for i,j in (r[7] if len(r)>7 else []):
                    c,ex=read(meta["overlays"][i])[j]
                    if c!=code:raise ValueError("Invalid historical overlay")
                    events.extend(ex)
                yield dict(code=code,name=r[1],kind=r[2],aliases=r[3].split(" | "),events=events,
                           fields=r[8] if len(r)>8 else [])
    return rows(),read(meta["sources"])

def merge(k,data,inputs,work):
    work.mkdir(parents=True,exist_ok=True)
    srcids={};files=ExitStack()
    with files:
        buckets=[files.enter_context(gzip.open(work/(str(i)+".gz"),"wb",compresslevel=1)) for i in range(96)]
        def put(code,item):buckets[zlib.crc32(code.encode())%len(buckets)].write(encode(item)+b"\n")
        def absorb(rows,src):
            ids={i:srcids.setdefault(tuple(v),len(srcids)) for i,v in enumerate(src)}
            for r in rows:
                for e in r["events"]:e[5]=ids[e[5]]
                for variant in r.get("fields",[]):variant[-1]=ids[variant[-1]]
                put(r["code"],r)
        if (data/(k+".json")).is_file():absorb(*published(data,k))
        groups=[k,"amendments"] if k=="drug" else [k]
        for g in groups:
            records,source=unpack(inputs/g,work)
            with records.open("rb") as raw:codec=lzma if raw.read(6)==b"\xfd7zXZ\x00" else gzip
            with codec.open(records,"rb") as f:absorb(map(json.loads,f),json.loads(gzip.decompress(source.read_bytes())))
        if k!="drg":
            records,fieldsrc=unpack(inputs/("field-"+k),work)
            sources=json.loads(gzip.decompress(fieldsrc.read_bytes()))
            numeric={}
            for i,(day,filename,url) in enumerate(sources):
                if urlsplit(url).hostname!="www.hira.or.kr":raise ValueError("Unexpected source")
                numeric[i]=srcids.setdefault((filename,"",url),len(srcids))
            with gzip.open(records,"rb") as f:
                for line in f:
                    code,fields=json.loads(line)
                    for v in fields:v[-1]=numeric[v[-1]]
                    put(code,dict(code=code,fields=fields))
    source_path=work/"sources.json";source_path.write_bytes(encode(list(srcids)))
    dest=work/"joined.jsonl.gz"
    with gzip.open(dest,"wb",compresslevel=1) as out:
        for i in range(96):
            grouped=defaultdict(list)
            with gzip.open(work/(str(i)+".gz"),"rb") as f:
                for line in f:
                    r=json.loads(line);grouped[r["code"]].append(r)
            for code,parts in sorted(grouped.items()):
                aliases=set();events={};fields=[];kind=None; names=[]
                for p in parts:
                    fields.extend(p.get("fields",[]))
                    if "events" not in p:continue
                    names.append(p["name"]);aliases.update(p.get("aliases",[]))
                    if kind!="검사":kind=p["kind"]
                    for e in p["events"]:
                        # Identical facts in overlapping full editions need one source pointer.
                        ev=tuple(e[:5]);events.setdefault(ev,e)
                fields=[list(f) for f in sorted(set(map(tuple,fields)),reverse=True)]
                if not events:
                    # Field-only fee rows have no verified chapter classification. Avoid guessing exam status.
                    kind={"drug":"약제","fee":"행위","material":"치료재료"}[k]
                    for f in fields:
                        name=f[4] if k=="drug" else f[2] if k=="fee" else f[3]
                        if not name:continue
                        e=[f[0],"원자료 항목 확인",name,"","판본에서 확인한 명칭·분류",f[-1]]
                        events[tuple(e[:5])]=e
                if not events:continue
                ev=sorted(events.values(),key=lambda e:e[0]);name=next((e[2] for e in reversed(ev) if e[2]),code)
                out.write(encode(dict(code=code,kind=kind,name=name,aliases=sorted(aliases|set(names)),fields=fields,events=ev))+b"\n")
    pack(k,dest,source_path,data);routes(data,k);verify(data,k)

if __name__=="__main__":merge(sys.argv[1],Path(sys.argv[2]),Path(sys.argv[3]),Path(sys.argv[4]))
