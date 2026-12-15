"""Save the attachments of newly found HIRA posts into the matching Dropbox folders.

python tools/save_to_dropbox.py --report data/updates/new-posts.json [--root "/200_심평원빅데이터신청"]

Reads the posts that tools/update_register.py found, downloads every official attachment and
uploads it to <root>/<분류 폴더>/ with the names already used there:
  자료실 게시물      YYYY-MM-DD_<게시물번호>_<첨부 이름>   (적용일이 제목에 있으면 적용일, 없으면 게시일)
  약제급여목록표     <게시물번호>_<첨부 이름>
A file whose content is already in the folder (same Dropbox content hash) is skipped, so the
job can run again safely. Needs DROPBOX_APP_KEY, DROPBOX_APP_SECRET and DROPBOX_REFRESH_TOKEN.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import time
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parent))
from download_originals import FOLDERS, download  # noqa: E402
from index_attachments import inspect  # noqa: E402
from update_register import DRUG_FILE, drug_attachment  # noqa: E402

API = "https://api.dropboxapi.com"
CONTENT = "https://content.dropboxapi.com"
CHUNK = 64 * 1024 * 1024


class Dropbox:
    def __init__(self, key, secret, refresh):
        body = urlencode(dict(grant_type="refresh_token", refresh_token=refresh, client_id=key, client_secret=secret)).encode()
        with urlopen(Request(API + "/oauth2/token", data=body), timeout=60) as r:
            self.token = json.load(r)["access_token"]

    def call(self, path, args, host=API, data=None):
        headers = {"Authorization": "Bearer " + self.token}
        if data is None:
            headers["Content-Type"] = "application/json"
            payload = json.dumps(args).encode()
        else:
            headers["Content-Type"] = "application/octet-stream"
            headers["Dropbox-API-Arg"] = json.dumps(args, ensure_ascii=True)
            payload = data
        for attempt in range(4):
            try:
                with urlopen(Request(host + path, data=payload, headers=headers), timeout=300) as r:
                    text = r.read()
                    return json.loads(text) if text else {}
            except HTTPError as exc:
                if exc.code == 429 or exc.code >= 500:
                    time.sleep(int(exc.headers.get("Retry-After") or 5 * (attempt + 1)))
                    continue
                raise RuntimeError(f"Dropbox {path} {exc.code}: {exc.read()[:300].decode('utf8', 'replace')}") from exc
        raise RuntimeError(f"Dropbox {path}: 재시도 후에도 실패")

    def listing(self, folder):
        out = self.call("/2/files/list_folder", {"path": folder, "limit": 2000})
        entries = out["entries"]
        while out.get("has_more"):
            out = self.call("/2/files/list_folder/continue", {"cursor": out["cursor"]})
            entries += out["entries"]
        return [e for e in entries if e[".tag"] == "file"]

    def upload(self, path, file):
        size = file.stat().st_size
        with file.open("rb") as stream:
            if size <= CHUNK:
                return self.call("/2/files/upload", {"path": path, "mode": "add", "autorename": False}, CONTENT, stream.read())
            session = self.call("/2/files/upload_session/start", {"close": False}, CONTENT, stream.read(CHUNK))["session_id"]
            offset = CHUNK
            while size - offset > CHUNK:
                self.call("/2/files/upload_session/append_v2", {"cursor": {"session_id": session, "offset": offset}, "close": False}, CONTENT, stream.read(CHUNK))
                offset += CHUNK
            return self.call("/2/files/upload_session/finish", {"cursor": {"session_id": session, "offset": offset},
                             "commit": {"path": path, "mode": "add", "autorename": False}}, CONTENT, stream.read())


class DryRun:
    """Stand-in used before Dropbox is connected: downloads are checked, nothing is uploaded."""
    def listing(self, folder):
        return []

    def upload(self, path, file):
        print(" (저장 안 함)", path, file.stat().st_size, "bytes", flush=True)
        return {"name": path.rsplit("/", 1)[1] + " (연결 전, 저장 안 함)"}


def content_hash(file):
    """Dropbox content hash: SHA-256 over the SHA-256 of each 4 MB block."""
    blocks = hashlib.sha256()
    with file.open("rb") as stream:
        for block in iter(lambda: stream.read(4 * 1024 * 1024), b""):
            blocks.update(hashlib.sha256(block).digest())
    return blocks.hexdigest()


def clean(name):
    name = re.sub(r'[\x00-\x1f<>:"/\\|?*]', "_", name).strip(". ")
    return name.encode("utf8")[:180].decode("utf8", "ignore").strip(". ") or "첨부"


def attachments(post):
    """[(label, ext, url)] for one post."""
    if post.get("board") == "약제급여목록표":
        hit = drug_attachment(post["id"])
        if not hit:
            return [], "첨부 확인 실패"
        name, number = hit
        return [(name, Path(name).suffix.lstrip("."), DRUG_FILE.format(number, post["id"]))], "확인"
    _, items, status = inspect(post)
    return items, status


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--report", type=Path, required=True)
    p.add_argument("--root", default="/200_심평원빅데이터신청")
    p.add_argument("--summary", type=Path, help="저장 결과를 덧붙일 마크다운 파일")
    args = p.parse_args()
    env = [os.environ.get(k, "").strip() for k in ("DROPBOX_APP_KEY", "DROPBOX_APP_SECRET", "DROPBOX_REFRESH_TOKEN")]
    dry = not all(env)
    if dry:
        print("::warning::Dropbox 연결 정보가 없어 다운로드만 확인하고 저장은 건너뜁니다. 'Dropbox 연결' 작업을 먼저 실행하세요.")
    posts = json.loads(args.report.read_text("utf8")).get("added", [])
    print(f"새 게시물 {len(posts)}건")
    if not posts:
        return
    box = DryRun() if dry else Dropbox(*env)
    listings, saved, skipped, failed = {}, [], [], []
    with tempfile.TemporaryDirectory() as work:
        for post in posts:
            folder_name = FOLDERS.get(post["category"])
            if not folder_name:
                continue
            folder = args.root.rstrip("/") + "/" + folder_name
            if folder not in listings:
                listings[folder] = box.listing(folder)
            have = {e["content_hash"] for e in listings[folder]}
            names = {e["name"].lower() for e in listings[folder]}
            try:
                items, status = attachments(post)
            except OSError as exc:
                items, status = [], f"게시물 확인 실패: {exc}"
            if not items:
                failed.append(f"{post['id']} {post['title'][:60]} — 첨부 없음 ({status})")
                continue
            local = Path(work) / post["id"]
            local.mkdir(exist_ok=True)
            row = dict(post, effective=post.get("effective") or "", posted=post.get("posted") or "")
            for item in items:
                try:
                    file, _, _ = download(row, list(item), local)
                except (ValueError, OSError) as exc:
                    failed.append(f"{post['id']} {item[0]} — 다운로드 실패 ({exc})")
                    continue
                digest = content_hash(file)
                if digest in have:
                    skipped.append(f"{folder_name}/{item[0]}")
                    continue
                original = file.name.split("_", 3)[-1]  # download() names files stamp_id_apndNo_name
                if "+" in original and " " not in original:  # HIRA sends form-encoded names (공백 → +)
                    original = original.replace("+", " ")
                if post.get("board") == "약제급여목록표":
                    name = clean(f"{post['id']}_{original}")
                else:
                    name = clean(f"{post.get('effective') or post['posted']}_{post['id']}_{original}")
                if name.lower() in names:
                    stem, dot, ext = name.rpartition(".")
                    name = f"{stem}_{digest[:8]}.{ext}" if dot else f"{name}_{digest[:8]}"
                try:
                    meta = box.upload(f"{folder}/{name}", file)
                except RuntimeError as exc:
                    failed.append(f"{post['id']} {name} — Dropbox 저장 실패 ({exc})")
                    continue
                have.add(digest)
                names.add(name.lower())
                listings[folder].append({"name": name, "content_hash": digest})
                saved.append(f"{folder_name}/{meta.get('name', name)}")
                print(" 저장", folder_name, meta.get("name", name), flush=True)
    if dry:
        lines = ["## Dropbox 연결 전 확인 (저장하지 않음)", ""] + [f"- 받을 파일: {x.replace(' (연결 전, 저장 안 함)', '')}" for x in saved]
        lines += [f"- 확인 필요: {x}" for x in failed]
        print("\n".join(lines))
        if args.summary:
            args.summary.write_text("\n".join(lines) + "\n", encoding="utf8")
        print("SAVED=0")
        print(f"FAILED={len(failed)}")
        return
    lines = [f"## Dropbox 저장 ({args.root})", ""]
    lines += [f"- 저장: {s}" for s in saved] or ["- 새로 저장한 파일 없음"]
    lines += [f"- 이미 있음: {s}" for s in skipped]
    lines += [f"- 확인 필요: {s}" for s in failed]
    text = "\n".join(lines) + "\n"
    print(text)
    if args.summary:
        with args.summary.open("a", encoding="utf8") as out:
            out.write(text)
    print(f"SAVED={len(saved)}")
    print(f"FAILED={len(failed)}")


if __name__ == "__main__":
    main()
