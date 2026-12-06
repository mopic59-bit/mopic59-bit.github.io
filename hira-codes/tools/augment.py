"""Merge source-qualified additional events while preserving existing history shards."""
import argparse
from collections import defaultdict
from functools import lru_cache
import gzip
import hashlib
import json
from pathlib import Path
from pack import encode,stable_unique


def merge(root,key,records,source_path,tag):
    manifest=root/(key+".json")
    group=json.loads(manifest.read_bytes())
    if tag in group.get("annexes",{}):
        raise ValueError("This supplement is already included. Rebuild the base before replacing it.")
    def read(name):return json.loads(gzip.decompress((root/name).read_bytes()))
    def save(prefix,value):
        data=gzip.compress(encode(value),compresslevel=6,mtime=0)
        name=f"{key}/{prefix}-{hashlib.sha256(data).hexdigest()[:12]}.bin"
        (root/name).write_bytes(data)
        return name
    sources=read(group["sources"])
    lookup={tuple(s):i for i,s in enumerate(sources)}
    source_ids=[]
    for s in json.loads(source_path.read_bytes()):
        k=tuple(s)
        if k not in lookup:
            lookup[k]=len(sources)
            sources.append(s)
        source_ids.append(lookup[k])
    annex={}
    with gzip.open(records,"rt",encoding="utf8") as stream:
        for line in stream:
            r=json.loads(line)
            if r["code"] in annex:raise ValueError("Duplicate supplemental code "+r["code"])
            for e in r["events"]:e[5]=source_ids[e[5]]
            annex[r["code"]]=r
    dates={s:i for i,s in enumerate(group["dates"])}
    labels={s:i for i,s in enumerate(group["labels"])}
    def periods(events):
        result=[]
        for e in events:
            result.extend([dates.setdefault(e[0],len(dates)),labels.setdefault(e[1],len(labels))])
        return result
    read_history=lru_cache(maxsize=5)(read)
    overlays=group.setdefault("overlays",[])
    added_events=added_codes=0
    for part,filename in enumerate(group["indexes"]):
        index=read(filename);overlay=[]
        for row in index:
            r=annex.pop(row[0],None)
            if not r:continue
            old=list(read_history(group["histories"][row[4]])[row[5]][1])
            for shard,pos in (row[7] if len(row)>7 else []):old.extend(read_history(overlays[shard])[pos][1])
            known={tuple(e) for e in old}
            events=[e for e in r["events"] if tuple(e) not in known]
            if not events:continue
            aliases=stable_unique([row[3],r["name"],*r.get("aliases",[]),*(e[2] for e in events)])
            row[3]=" | ".join(v for v in aliases if v!=row[1])
            if key=="fee":
                newest=max(events,key=lambda e:e[0])
                if newest[0]>=max(e[0] for e in old) and newest[2] and newest[2]!=row[0]:row[1]=newest[2]
            if len(row)==7:row.append([])
            row[7].append([len(overlays),len(overlay)])
            row[6]=periods(sorted(old+events,key=lambda e:e[0]))
            added_events+=len(events);overlay.append([row[0],events])
        if overlay:
            overlays.append(save("annex-history",overlay))
            group["indexes"][part]=save("index",index)
    history=[];index=[]
    def flush():
        if not history:return
        group["histories"].append(save("supp-history",history))
        group["indexes"].append(save("index",index))
        history.clear();index.clear()
    for code,r in annex.items():
        events=sorted(r["events"],key=lambda e:e[0])
        if not events:continue
        aliases=stable_unique([*r.get("aliases",[]),*(e[2] for e in events)])
        index.append([code,r["name"],r["kind"]," | ".join(s for s in aliases if s!=r["name"]),len(group["histories"]),len(history),periods(events)])
        history.append([code,events])
        group["kinds"][r["kind"]]=group["kinds"].get(r["kind"],0)+1
        added_codes+=1;added_events+=len(events)
        if len(history)==1000:flush()
    flush()
    group["codes"]+=added_codes;group["events"]+=added_events
    group["dates"]=list(dates);group["labels"]=list(labels)
    group["sources"]=save("sources",sources)
    group.pop("routes",None);group.pop("routesFormat",None)
    group.setdefault("annexes",{})[tag]={"newCodes":added_codes,"events":added_events}
    manifest.write_bytes(encode(group))
    print(key,tag,added_codes,added_events,flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("key",choices=["drug","fee","material"])
    p.add_argument("records",type=Path)
    p.add_argument("sources",type=Path)
    p.add_argument("tag")
    p.add_argument("--root",type=Path,default=Path(__file__).resolve().parents[1]/"data")
    a=p.parse_args()
    merge(a.root,a.key,a.records,a.sources,a.tag)
