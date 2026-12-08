// 최근 업데이트 요약: state.json의 가장 최근 반영 버전과 마지막 확인 기록을 화면 위쪽에 보여준다.
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const day = s => new Date(s).toLocaleDateString('ko-KR', {timeZone:'Asia/Seoul', year:'numeric', month:'long', day:'numeric'});
const names = {added:'추가', removed:'삭제', modified:'수정'};
const statusName = {recognized:'인정', rejected:'불승인', pending:'검토 중'};
const checkName = {updated:'변경 반영', unchanged:'변경 없음', failed:'확인 실패·보류', checked:'출처 확인'};
const SHOW = 6;

function item(c) {
  const r = c.after || c.before;
  const label = `<span class="chg ${c.type}">${names[c.type]}</span>`;
  const what = `<b>${esc(r.regimen.replace(/\s+/g, ' ').slice(0, 110))}</b><span class="lu-meta">${esc(statusName[r.status] || '')}${r.code ? ' · #' + esc(r.code) : ''} · ${esc(r.disease)}${c.type === 'modified' && c.fields ? ' · ' + esc(fieldNames(c.fields)) + ' 변경' : ''}</span>`;
  // 현재 자료에 있는 행은 검색 화면에서 바로 열고, 삭제된 행은 기록 페이지로 보낸다.
  const href = c.type === 'removed' ? 'updates.html' : '?id=' + encodeURIComponent(r.id);
  return `<li><a href="${href}">${label}<span class="lu-text">${what}</span></a></li>`;
}

function fieldNames(fields) {
  const k = {code:'코드', disease:'암종', subtype:'세부암종', regimen:'요법명', eligibility:'투여대상', line:'투여단계', purpose:'투여목적', reimbursement:'부담률', dose:'용법·용량', notes:'비고', reason:'사유'};
  return fields.map(f => k[f] || f).join('·');
}

try {
  const s = await (await fetch('state.json', {cache: 'no-cache'})).json();
  const v = s.versions[0];
  const last = s.checks[0];
  const box = document.getElementById('latestUpdate');
  if (box && (v || last)) {
    let html = '';
    if (v) {
      const n = v.counts;
      const token = (v.fileName.match(/_(\d{6})\.xlsx?$/) || [])[1] || '';
      html += `<div class="lu-head"><div><span class="lu-kicker">최근 업데이트</span>
        <h2>${day(v.time)} 반영${token ? ` <small>· ${esc(token)} 원본</small>` : ''}</h2></div>
        <div class="lu-counts"><span class="chg added">추가 ${n.added}</span><span class="chg removed">삭제 ${n.removed}</span><span class="chg modified">수정 ${n.modified}</span></div></div>`;
      const list = v.changes.slice(0, SHOW).map(item).join('');
      const more = v.changes.length > SHOW ? `<a class="lu-more" href="updates.html">외 ${v.changes.length - SHOW}건 전체 보기 →</a>` : '';
      html += list ? `<ul class="lu-list">${list}</ul>${more}` : '';
      const prev = s.versions.slice(1, 3).map(p => `${day(p.time)} (추가 ${p.counts.added}·삭제 ${p.counts.removed}·수정 ${p.counts.modified})`);
      if (prev.length) html += `<p class="lu-prev">이전 업데이트: ${prev.map(esc).join(', ')}</p>`;
    }
    if (last) {
      html += `<p class="lu-foot">마지막 원본 확인 ${day(last.time)} · ${esc(checkName[last.status] || last.status)}
        <a href="updates.html">업데이트 기록 전체 보기 →</a></p>`;
    }
    box.innerHTML = html;
    box.hidden = false;
  }
  const dot = document.getElementById('updateLinkDate');
  if (dot && v) dot.textContent = new Date(v.time).toLocaleDateString('ko-KR', {timeZone:'Asia/Seoul', month:'numeric', day:'numeric'}).replace(/\.\s*/g, '.').replace(/\.$/, '');
} catch (e) {
  console.error(e);
}
