"""Validate official HIRA attachment identity and activate the links on the live site."""
import gzip
import hashlib
import json
from pathlib import Path
from urllib.parse import parse_qs,urlsplit

def attach(data):
    coverage=data/"coverage.json"
    catalog=json.loads(coverage.read_bytes())
    archived=json.loads(gzip.decompress((data/catalog["board"]).read_bytes()))
    known={row["category"]+"/"+row["id"] for row in archived}
    stats=json.loads((data/"official-attachments.json").read_bytes())
    payload=(data/"official-attachments.bin").read_bytes()
    digest=hashlib.sha1(b"blob "+str(len(payload)).encode()+b"\0"+payload).hexdigest()
    links=json.loads(gzip.decompress(payload))
    if digest!=stats["sha"] or len(links)!=stats["checked"] or not set(links).issubset(known):
        raise ValueError("Official attachment register verification failed")
    count=0
    for key,(_,items) in links.items():
        for _,_,url in items:
            u=urlsplit(url)
            if u.scheme!="https" or u.netloc!="www.hira.or.kr" or u.path!="/bbs/bbsCDownLoad.do" or parse_qs(u.query).get("apndBrdBltNo")!=[key.split("/")[-1]]:
                raise ValueError("Unverified source link: "+url)
            count+=1
    if count!=stats["attachments"]:raise ValueError("Attachment count mismatch")
    catalog["attachmentFile"]="official-attachments.bin"
    catalog["notes"]=[s for s in catalog["notes"] if not s.startswith("공식 게시물의 첨부 링크") and not ("공식 게시물" in s and "첨부 링크" in s)]
    catalog["notes"].append(f"공식 게시물의 첨부 링크 {count:,}개를 수록했습니다. 게시물 {len(links):,}건을 점검했으며, 첨부가 표시되는 게시물은 {sum(bool(v[1]) for v in links.values()):,}건입니다.")
    coverage.write_text(json.dumps(catalog,ensure_ascii=False,indent=2),encoding="utf8")
    print(catalog["notes"][-1])

if __name__=="__main__":attach(Path(__file__).resolve().parents[1]/"data")
