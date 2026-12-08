# 허가초과 항암요법 조회

Public read-only clinical reference, extracted from the source workbook.

- Site: https://mopic59-bit.github.io/clinical-tools/regimens/
- Official source: https://www.hira.or.kr/bbsDummy.do?brdBltNo=8&brdScnBltNo=4&pgmid=HIRAA030023030000
- Source version: see data.json metadata.fileName and state.json (current: 261118).
- Counts are computed from data.json at page load.
- No clinical recommendation, patient information, or prescribing calculator.
- Original byte-identical workbook is encoded in originals.json and offered as an Excel download.
- This static publication has no write API. Administrative updates occur separately; publication files contain no credentials.
- Checked on the 1st and 15th of each month by `.github/workflows/hira-regimens.yml` (downloads the official attachment, verifies, diffs, applies or holds for review). Results appear on updates.html.
