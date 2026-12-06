'use strict';
const el = id => document.getElementById(id);
const number = value => value.toLocaleString('ko-KR');
const norm = value => String(value).normalize('NFKC').toLocaleLowerCase('ko-KR').replace(/\s+/g, '');
const safe = value => String(value).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'})[c]);
const tables = CATALOG.flatMap(a => a.tables.map(t => ({a, t})));
const counts = new Map(CATALOG.map(a => [a.id, a.tables.length]));
const totalRows = tables.reduce((n, entry) => n + entry.t.count, 0);
el('sA').textContent = number(CATALOG.length);
el('sT').textContent = number(tables.length);
el('sR').textContent = number(totalRows);

for (const {a,t} of tables) {
  t.searchKey = norm([a.name,a.id,a.aliases,t.code,t.name,t.years].join(' '));
  t.rowKeys = t.rows.map(row => norm(row.join(' ')));
}
const params = new URLSearchParams(location.search);
let org = counts.has(params.get('org')) ? params.get('org') : '';
let selected = tables.some(({a,t}) => t.code===params.get('table') && (!org || a.id===org)) ? params.get('table') : '';
el('search').value = params.get('q') || '';
function nav() {
  const entries = [{id:'',name:'전체 기관'}, ...CATALOG];
  el('agencyNav').innerHTML = entries.map(a => `<button type="button" data-org="${a.id}" aria-pressed="${org===a.id}"><span>${safe(a.name)}</span><span>${a.id ? counts.get(a.id) : tables.length}</span></button>`).join('');
  el('agencySelect').replaceChildren(...entries.map(a => new Option(a.name,a.id)));
  el('agencySelect').value = org;
}
function options() {
  const select = el('dataset');
  select.replaceChildren(new Option('전체 데이터셋',''));
  CATALOG.filter(a => !org || org===a.id).forEach(a => {
    const group = document.createElement('optgroup');
    group.label = a.name;
    a.tables.forEach(t => group.append(new Option(t.name+' · '+t.code,t.code)));
    select.append(group);
  });
  select.value = selected;
}
function displayRow(row) {
  const [col, name, example, supplement] = row;
  const extra = supplement ? `<div class="supp">${safe(supplement)}</div>` : '';
  return `<div class="gridrow" role="row"><div class="fieldcode" role="cell">${safe(col)}</div><div class="fieldname" role="cell">${safe(name) || '원문 미기재'}</div><div role="cell"><span class="ex${example ? '' : ' muted'}">${example ? safe(example) : '원문 미기재'}</span>${extra}</div></div>`;
}
function datasetHTML(a,t,rows) {
  const chunkSize=40, chunks=[];
  for(let i=0;i<rows.length;i+=chunkSize) {
    const slice=rows.slice(i,i+chunkSize);
    chunks.push(`<div class="chunk" role="rowgroup" style="--size:${slice.length*46}px">${slice.map(displayRow).join('')}</div>`);
  }
  const matched=rows.length===t.count ? '' : ' · 일치 '+number(rows.length)+'개';
  const note=t.listCount ? ` · 엑셀 목록 ${number(t.listCount)}개, 세부 행·제공 기준 ${number(t.count)}개` : '';
  const fileLabel=t.sheet ? t.sheet+' 시트' : '데이터셋변수(항목)정보 시트';
  return `<section class="dataset" id="ds-${t.code}" aria-labelledby="title-${t.code}"><div role="table" aria-labelledby="title-${t.code}" aria-colcount="3"><div class="tablehead"><div class="tableinfo"><div><div class="tabletitle"><h3 id="title-${t.code}">${safe(t.name)}</h3><span class="tablecode">${safe(t.code)}</span></div><div class="tablemeta">${safe(a.name)} · ${safe(t.years)} · 변수 ${number(t.count)}개${matched}${note}</div></div><a class="sourceLink" href="https://hcdl.mohw.go.kr/notice/detail/1012/1" target="_blank" rel="noopener noreferrer" title="${safe(a.name+' · '+fileLabel)}">공식 공지 · 카탈로그</a></div><div class="gridhead" role="row"><span role="columnheader">변수 (컬럼명)</span><span role="columnheader">변수명 (컬럼 한글명)</span><span role="columnheader">변수값 설명 · 예시</span></div></div>${chunks.join('')}</div></section>`;
}
const agencyNotes = {
  CDM:'부산대·전남대·경북대 통합 제공 기준입니다. 통합 카탈로그에 기재된 부산대·양산부산대·전남대·화순전남대·경북대·칠곡경북대병원의 공통 구조를 표시합니다.',
  MMA:'변수값 예시는 원문에 명시된 2023년도 검사 기준입니다. 상·하단 범위는 최댓값·최솟값과 다를 수 있습니다.'
};
function render() {
  const query = el('search').value.trim();
  const terms = query.split(/\s+/).filter(Boolean).map(norm);
  let hits=0, tableCount=0;
  const sections=[];
  for (const a of CATALOG) {
    if (org && org!==a.id) continue;
    const parts=[];
    for (const t of a.tables) {
      if (selected && t.code!==selected) continue;
      const toMatch=terms.filter(term=>!t.searchKey.includes(term));
      const rows=toMatch.length ? t.rows.filter((_,i)=>toMatch.every(term=>t.rowKeys[i].includes(term))) : t.rows;
      if (!rows.length) continue;
      hits+=rows.length;
      tableCount++;
      parts.push(datasetHTML(a,t,rows));
    }
    if (parts.length) sections.push(`<section class="agency" aria-label="${safe(a.name)}"><div class="agencyhead"><h2>${safe(a.name)}<small>${a.id}</small></h2><span class="agencyyears">${safe(a.years)}</span></div>${agencyNotes[a.id] ? '<p class="agencynote">'+agencyNotes[a.id]+'</p>' : ''}${parts.join('')}</section>`);
  }
  el('resultTitle').textContent=query ? '검색 결과' : selected ? '선택한 데이터셋' : org ? CATALOG.find(a=>a.id===org).name+' 데이터셋' : '전체 데이터셋';
  el('status').textContent='테이블 '+number(tableCount)+'개 · 변수 '+number(hits)+'개';
  el('listing').innerHTML=sections.join('') || '<div class="empty"><strong>일치하는 변수가 없습니다.</strong><p>기관이나 데이터셋을 전체로 바꾸거나 다른 검색어를 입력하세요.</p><button type="button" class="clearbtn" id="reset">전체 보기</button></div>';
  el('listing').setAttribute('aria-busy','false');
  if (!sections.length) el('reset').addEventListener('click',()=>{org='';selected='';el('search').value='';nav();options();render();el('search').focus();});
  const url = new URL(location.href);
  for(const [k,v] of Object.entries({org,table:selected,q:query})) v ? url.searchParams.set(k,v) : url.searchParams.delete(k);
  if (url.href!==location.href && location.protocol!=='file:') history.replaceState(null,'',url);
}
function changeOrg(id) {
  org=id;selected='';options();
  el('agencySelect').value=id;
  for(const button of el('agencyNav').querySelectorAll('button')) button.setAttribute('aria-pressed',String(button.dataset.org===id));
  render();
  if(el('resultTitle').getBoundingClientRect().top<0) el('resultTitle').scrollIntoView({block:'start'});
}
el('agencyNav').addEventListener('click',event=>{const b=event.target.closest('button[data-org]');if(b)changeOrg(b.dataset.org);});
el('agencySelect').addEventListener('change',e=>changeOrg(e.target.value));
el('dataset').addEventListener('change',e=>{selected=e.target.value;render();});
let typing;
el('search').addEventListener('input',()=>{clearTimeout(typing);typing=setTimeout(render,110);});
document.addEventListener('keydown',e=>{if(e.key==='/'&&!e.ctrlKey&&!e.metaKey&&!e.altKey&&!['INPUT','SELECT','TEXTAREA'].includes(document.activeElement.tagName)&&!el('sourceDialog').open){e.preventDefault();el('search').focus();}});
el('sourcesBtn').addEventListener('click',()=>el('sourceDialog').showModal());
el('closeDialog').addEventListener('click',()=>el('sourceDialog').close());
el('sourceDialog').addEventListener('click',e=>{if(e.target===el('sourceDialog')){const r=e.target.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)e.target.close();}});
nav();options();render();

const guideDocs = {"review-process": {"title": "세부 심의 절차", "filename": "[안내사항]세부심의절차.pdf", "pages": ["2026년 4차 접수 일정과 제출서류", "연구자 신청·사전 컨설팅과 선정 심의", "기관 검토·IRB·데이터 결합·반출 적정성 심의"], "summary": ["접수 기간은 2026년 12월 14일 오전 9시부터 2027년 1월 13일 오후 5시까지입니다.", "플랫폼에서 데이터 이용을 신청하고, 참여 연구자 전원이 개인정보 동의와 보안각서 동의를 완료해야 합니다.", "선정 심의 후 기관 검토와 NECA IRB 심의를 거쳐 데이터 결합·가명처리, 반출 적정성 심의, 분석센터 이용 순으로 진행됩니다."]}, "document-guidance": {"title": "서류 작성 및 성과물 유의사항", "filename": "[안내사항]서류작성_및_성과물_유의사항.pdf", "pages": ["연구요약서·연구계획서 작성", "연구성과물 제출 정책", "신청기관 수·제공 일정·수수료·기각 사유·분석센터", "데이터 결합과 서류 제출 전 확인사항"], "summary": ["연구요약서에 결합 모형과 기관별 추출 조건을 명시하고, 카탈로그의 제공 표시(Y)와 신청 변수를 대조하세요.", "분석센터 이용 종료일부터 2년 이내에 연구성과물을 제출해야 합니다. 보고서는 연구 종료일 이내에 제출합니다.", "데이터 제공에는 6~8개월이 소요될 수 있습니다. 접수 마감 후에는 제공 연도와 데이터 카탈로그를 수정할 수 없습니다."]}, "criteria": {"title": "제공 가능 데이터 목록 및 기준(용량)", "filename": "[참고]26-4_제공가능_데이터_목록_및_기준(용량).pdf", "pages": ["제공기관별 데이터셋·기간·변수 수", "건강보험심사평가원", "국립암센터", "국민건강보험공단", "질병관리청", "국가데이터처(통계청)·국립장기조직혈액관리원·국립재활원", "국립중앙의료원·국민건강보험공단 일산병원", "병무청·국립대병원"], "summary": ["1쪽에서 제공기관별 데이터셋과 제공 기간을 확인할 수 있습니다. 2~8쪽에는 기관별 테이블과 변수 수, 제공 조건이 있습니다.", "건강보험심사평가원은 300GB 미만, 국민건강보험공단은 300GB 내외를 기준으로 안내합니다.", "국립대병원 자료는 부산대·전남대·경북대 3개소 통합 제공이 원칙이며, 병원 구분자는 사유를 제출한 뒤 심의를 거칩니다."]}};
const reader = el('guideReader');
const resourcePath = path => globalThis.catalogResource?.(path) || path;
function showGuide(key) {
  const doc=guideDocs[key];
  if (!doc) return;
  el('guideTitle').textContent=doc.title;
  el('guideSummary').replaceChildren(...doc.summary.map(text=>{const li=document.createElement('li');li.textContent=text;return li;}));
  el('guideDownload').href="https://hcdl.mohw.go.kr/notice/detail/1012/1";
  const link=el('guideDownload');link.removeAttribute('download');link.target='_blank';link.rel='noopener noreferrer';link.title=doc.filename;
  el('guidePage').replaceChildren(...doc.pages.map((title,i)=>new Option((i+1)+'쪽 · '+title,i)));
  el('guidePages').replaceChildren(...doc.pages.map((title,i)=>{
    const fig=document.createElement('figure'),cap=document.createElement('figcaption'),img=document.createElement('img');
    cap.textContent=(i+1)+' / '+doc.pages.length+'쪽 · '+title;
    img.alt=doc.title+' '+(i+1)+'쪽. '+title;
    img.loading=i===0?'eager':'lazy';
    img.src=resourcePath('guides/'+key+'/'+(i+1)+'.webp');
    fig.append(cap,img);return fig;
  }));
  reader.classList.remove('zoomed');el('guideZoom').setAttribute('aria-pressed','false');el('guideZoom').textContent='확대';
  reader.showModal();reader.querySelector('.readerBody').scrollTop=0;el('guideClose').focus({preventScroll:true});
}
document.querySelectorAll('[data-guide]').forEach(b=>b.addEventListener('click',()=>showGuide(b.dataset.guide)));
el('guideClose').addEventListener('click',()=>reader.close());
el('guidePage').addEventListener('change',e=>el('guidePages').children[Number(e.target.value)]?.scrollIntoView({block:'start'}));
el('guideZoom').addEventListener('click',()=>{const on=reader.classList.toggle('zoomed');el('guideZoom').setAttribute('aria-pressed',String(on));el('guideZoom').textContent=on?'화면에 맞춤':'확대';});
