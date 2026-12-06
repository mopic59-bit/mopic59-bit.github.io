"""Retrieve the five published attachments from the 2026 round-four KHIS notice."""
from hashlib import sha256
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path("health-data-catalog")
SOURCES = ROOT / "sources"
NOTICE = "https://hcdl.mohw.go.kr/notice/detail/1012/1"
FILES = {
    "[안내사항]세부심의절차.pdf": ("review-process.pdf", "20fa30855261f48ae68b97e8acafe29441cdab47fdb836fc8b79937d646a66b1"),
    "[안내사항]서류작성_및_성과물_유의사항.pdf": ("document-guidance.pdf", "1d6b3dfa0f89684d7d68129116b81d9ba42b032c020625b7b3ffe136ae758766"),
    "[참고]26-4_제공가능_데이터_목록_및_기준(용량).pdf": ("criteria.pdf", "63dd65a5ba88c684a733db0ad20a4b5714d461f5ae4ac019e7ea0d79e26487ff"),
    "[양식]26-4_제출서류.zip": ("application-forms.zip", "fea4cef64d496bfda107be3f91370938933a0bf54344573ae10c3a949cc6ab35"),
    "[참고]데이터_카탈로그_('26.12.).zip": ("data-catalog.zip", "1f8b7f3c9b0b4694d3561fdf771d4f2f6554d96ef8ccdcb78b6a07eb6c86009b"),
}
SOURCES.mkdir(parents=True, exist_ok=True)
with sync_playwright() as pw:
    browser = pw.chromium.launch()
    page = browser.new_page(accept_downloads=True, locale="ko-KR")
    page.goto(NOTICE, wait_until="domcontentloaded", timeout=90000)
    attachments = page.get_by_role("textbox", name="첨부된 파일명")
    attachments.first.wait_for(timeout=60000)
    assert attachments.count()==len(FILES)
    received = set()
    for control in attachments.all():
        name = control.input_value()
        target, expected = FILES[name]
        with page.expect_download(timeout=120000) as event:
            control.click()
        path=SOURCES/target
        event.value.save_as(path)
        assert sha256(path.read_bytes()).hexdigest() == expected, target+" digest mismatch"
        print(target, path.stat().st_size, expected, flush=True)
        received.add(name)
    assert received == set(FILES)
    browser.close()
