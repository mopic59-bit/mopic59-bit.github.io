"""Publish completed groups if one independent historical source reader terminated early."""
from datetime import datetime,timedelta,timezone
import json
from pathlib import Path
import shutil
import sys
from verify import verify
from attach_register import attach


def adopt(downloads,data):
    coverage_path=data/"coverage.json"
    current=json.loads(coverage_path.read_bytes())
    adopted=[]
    for name in current["groups"]:
        folder=downloads/("public-index-"+name)
        summary=folder/(name+".json")
        status=folder/(name+"-coverage.json")
        if not summary.is_file() or not status.is_file():continue
        new=json.loads(summary.read_bytes())
        old=json.loads((data/summary.name).read_bytes())
        if (new["key"]!=name or new["codes"]<old["codes"] or new["events"]<old["events"]
                or new.get("fieldCodes",0)<old.get("fieldCodes",0)):
            print("Retaining current group:",name)
            continue
        verify(folder,name)
        for key in ("sources","routes"):
            if not (folder/new[key]).is_file(): raise ValueError("Missing "+key)
        for member in [new["sources"],new["routes"],*new["histories"],*new["indexes"],*new.get("overlays",[])]:
            path=Path(member)
            if len(path.parts)!=2 or path.parts[0]!=name or path.suffix!=".bin":
                raise ValueError("Invalid generated data path")
            shutil.copyfile(folder/path,data/path)
        for path in (summary,status):shutil.copyfile(path,data/path.name)
        audit=folder/"audit"/name
        if audit.is_dir():shutil.copytree(audit,data/"audit"/name,dirs_exist_ok=True)
        adopted.append(name)
    if not adopted:
        print("No verified categories to update.")
        return
    current["edition"]="partial"
    current["asof"]=datetime.now(timezone(timedelta(hours=9))).date().isoformat()
    notes=[]
    for name in current["groups"]:
        summary=data/(name+"-coverage.json")
        if summary.is_file():notes.extend(json.loads(summary.read_bytes())["notes"])
    current["notes"]=[*notes,"전체 기간 수집에서 검증을 마친 분류를 반영했습니다. 분류마다 수록한 판본과 날짜가 다릅니다."]
    coverage_path.write_text(json.dumps(current,ensure_ascii=False,indent=2),encoding="utf8")
    if (data/"official-attachments.bin").is_file():attach(data)
    print("Published independently verified categories:",adopted)


if __name__=="__main__":
    adopt(Path(sys.argv[1]),Path(__file__).resolve().parents[1]/"data")
