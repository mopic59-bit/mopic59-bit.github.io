"""Verify all browser index pointers, dates, event types and source references."""
import gzip
import hashlib
import json
from datetime import date
from pathlib import Path
from functools import lru_cache


def verify(root,key):
    info=json.loads((root/(key+".json")).read_bytes())
    def read(name):
        b=(root/name).read_bytes()
        if hashlib.sha256(b).hexdigest()[:12] not in name:
            raise ValueError("Content hash mismatch: "+name)
        return json.loads(gzip.decompress(b))
    sources=read(info["sources"])
    fetch_patch=lru_cache(maxsize=4)(read)
    last,rows=-1,[]
    count,changes=0,0
    field_codes=0
    seen=set()
    for part in info["indexes"]:
        for row in read(part):
            code,name,kind,_,shard,offset,periods=row[:7]
            if len(row)>8 and row[8]:
                field_codes+=1
                for variant in row[8]:
                    if len(variant)!={"drug":6,"fee":5,"material":5}[key]:
                        raise ValueError("Unexpected field count: "+code)
                    date.fromisoformat(variant[0])
                    if not isinstance(variant[-1],int) or not 0<=variant[-1]<len(sources):
                        raise ValueError("Unknown field source: "+code)
            if last!=shard:
                rows=read(info["histories"][shard])
                last=shard
            target,events=rows[offset]
            if len(row)>7:
                events=list(events)
                for i,pos in row[7]:
                    other,added=fetch_patch(info["overlays"][i])[pos]
                    if other!=code:raise ValueError("Supplement pointer mismatch: "+code)
                    events.extend(added)
                events.sort(key=lambda e:e[0])
            if code in seen or target!=code or len(periods)!=2*len(events):
                raise ValueError("Code pointer mismatch: "+code)
            seen.add(code)
            for index,e in enumerate(events):
                if info["dates"][periods[index*2]]!=e[0] or info["labels"][periods[index*2+1]]!=e[1] or not 0<=e[5]<len(sources):
                    raise ValueError("Period or source mismatch: "+code)
            count+=1
            changes+=len(events)
    if (count,changes)!=(info["codes"],info["events"]):raise ValueError(key+" totals mismatch")
    if field_codes!=info.get("fieldCodes",0):raise ValueError(key+" field count mismatch")
    print(key,count,changes,"OK",flush=True)


if __name__=="__main__":
    data=Path(__file__).resolve().parents[1]/"data"
    for group in json.loads((data/"coverage.json").read_bytes())["groups"]:
        verify(data,group)
