"""Verify the official HIRA notice links and publish a consistent attachment register."""
from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import parse_qs, urlsplit
from index_attachments import display_filename


def object_sha(data):
    return hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()


def attachment_ids(url):
    address = urlsplit(url)
    if (address.scheme, address.netloc, address.path) != ("https", "www.hira.or.kr", "/bbs/bbsCDownLoad.do"):
        raise ValueError("Unexpected attachment address")
    query = parse_qs(address.query)
    keys = ("apndNo", "apndBrdBltNo", "apndBrdTyNo", "apndBltNo")
    if set(query) != set(keys) or not all(len(query[k]) == 1 and re.fullmatch(r"[0-9]+", query[k][0]) for k in keys):
        raise ValueError("Invalid HIRA attachment identifiers")
    return query["apndBrdBltNo"][0], query["apndNo"][0]


def attach(data):
    coverage = data / "coverage.json"
    catalog = json.loads(coverage.read_bytes())
    board = json.loads(gzip.decompress((data / catalog["board"]).read_bytes()))
    notices = {r["category"] + "/" + r["id"]: r for r in board}
    report = data / "official-attachments.json"
    archive = data / "official-attachments.bin"
    stats = json.loads(report.read_bytes())
    payload = archive.read_bytes()
    links = json.loads(gzip.decompress(payload))
    if object_sha(payload) != stats["sha"] or len(links) != stats["checked"] or not links.keys() <= notices.keys():
        raise ValueError("Official attachment register verification failed")
    by_key = {}
    for key, (_, files) in links.items():
        for item in files:
            item[0] = display_filename(item[0])
        by_key[key] = {f[2] for f in files}
        if len(by_key[key]) != len(files) or any(attachment_ids(url)[0] != notices[key]["id"] for url in by_key[key]):
            raise ValueError("Duplicate attachment or notice mismatch: " + key)
    if sum(map(len, by_key.values())) != stats["attachments"]:
        raise ValueError("Attachment count mismatch")
    pinfile = Path(__file__).with_name("drug-attachment-checksums.json")
    pins = json.loads(pinfile.read_bytes()) if pinfile.exists() else {}
    for url, sha in pins.items():
        post, number = attachment_ids(url)
        key = "약제/" + post
        if key not in notices or not re.fullmatch(r"[a-f0-9]{64}", sha):
            raise ValueError("Invalid drug attachment checksum record")
        _, files = links.setdefault(key, ["원본 검증", []])
        known = by_key.setdefault(key, set())
        if url not in known:
            files.append([notices[key]["title"] + " · 첨부 " + number, "", url])
            known.add(url)
        if all(f[2] in pins for f in files):
            links[key][0] = "원본 검증"
    count = sum(len(group[1]) for group in links.values())
    with_files = sum(bool(group[1]) for group in links.values())
    payload = gzip.compress(json.dumps(links,ensure_ascii=False,separators=(",",":")).encode(),mtime=0)
    stats.update(checked=len(links), statuses=dict(Counter(s for s,_ in links.values())),
                 attachments=count, sha=object_sha(payload), bytes=len(payload),
                 tabular=sum(f[1] in {"xls","xlsx","xlsm","xlsb","csv","zip"} for _,group in links.values() for f in group))
    archive.write_bytes(payload)
    report.write_text(json.dumps(stats,ensure_ascii=False,indent=2),encoding="utf8")
    catalog["attachmentFile"] = archive.name
    catalog["notes"] = [s for s in catalog["notes"] if not ("공식 게시물" in s and "첨부 링크" in s)]
    catalog["notes"].append(f"공식 게시물 {len(links):,}건을 점검해 {with_files:,}건에서 첨부 링크 {count:,}개를 확인했습니다. 약제 원본 {len(pins):,}개의 SHA-256을 다운로드 기록과 대조했습니다.")
    coverage.write_text(json.dumps(catalog,ensure_ascii=False,indent=2),encoding="utf8")
    print(catalog["notes"][-1])


if __name__ == "__main__":
    attach(Path(__file__).resolve().parents[1] / "data")
