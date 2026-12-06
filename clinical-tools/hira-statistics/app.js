const el=id=>document.getElementById(id);
const ops={sexage:'getDissByGenderAgeStats1',care:'getDissByHsptlzFrgnStats1',facility:'getDissByClassesStats1',region:'getDissByAreaStats1'};
const names={year:'연도',sickCd:'상병코드',sickNm:'진단명',sex:'성별',age:'연령군',inpatOpat:'입원·외래',grade:'의료기관 종별',lcName:'지역',ptntCnt:'환자 수(명)'};
const create=(tag,value)=>{const n=document.createElement(tag);if(value!==undefined)n.textContent=value;return n};
const fmt=n=>n===null?'—':n.toLocaleString('ko-KR');
let transient='',selected=null,searchReaders=[],searchToken=0,controller=null,records=[];
el('to').value=new Date().getFullYear()-1;el('from').value=Number(el('to').value)-5;
const shared=document.documentElement.dataset.backend==='shared';
const official='https://apis.data.go.kr/B551182/diseaseInfoService1/';
let publicKeyReady=false;
function showKeyPanel(){
  el('connection').hidden=shared&&publicKeyReady&&!transient;
  el('forget').hidden=!transient;
  el('connection-title').textContent=transient?'이 탭에 개인 인증키가 설정되었습니다.':'심평원 인증키 연결';
  el('connection-info').textContent=shared?'공용키가 연결되기 전에는 개인 인증키로 조회할 수 있습니다.':transient?'조회할 때 인증키를 심평원 공공데이터 API로 직접 전송합니다.':'공공데이터포털에서 질병정보서비스 활용 승인을 받은 인증키를 입력하세요. 이 페이지는 심평원 API를 직접 호출합니다.';
}
if(shared){
  el('footer-link').href='/manage';el('footer-link').textContent='운영자 설정';
  fetch('/api/status',{cache:'no-store'}).then(r=>r.json()).then(data=>{publicKeyReady=Boolean(data.configured);showKeyPanel()}).catch(showKeyPanel);
}else{showKeyPanel()}
el('personal-form').onsubmit=e=>{
  e.preventDefault();let key=el('personal-key').value.trim();
  try{if(key.includes('%'))key=decodeURIComponent(key)}catch{key=''}
  if(!/^[A-Za-z0-9+/_=-]{8,256}$/.test(key)){el('connection-title').textContent='인증키 형식을 확인하세요.';return}
  transient=key;el('personal-key').value='';el('personal').open=false;showKeyPanel();el('query').focus();
};
el('forget').onclick=()=>{transient='';el('personal-key').value='';el('personal').open=true;showKeyPanel()};
async function api(op,params,signal){
  if(!shared&&!transient){el('personal').open=true;el('personal-key').focus();throw Error('먼저 개인 인증키를 입력하세요.')}
  const url=new URL(shared?'/api/hira/'+op:official+op,location.origin);
  url.search=new URLSearchParams(params).toString();
  if(!shared)url.searchParams.set('serviceKey',transient);
  const options={referrerPolicy:'no-referrer',cache:'no-store',redirect:'error',credentials:shared?'same-origin':'omit',signal:signal?AbortSignal.any([signal,AbortSignal.timeout(20000)]):AbortSignal.timeout(20000)};
  if(shared&&transient)options.headers={'X-Hira-Key':transient};
  let r;
  try{r=await fetch(url,options)}catch(err){
    if(signal?.aborted)throw err;
    throw Error(err.name==='TimeoutError'?'심평원 응답 시간이 초과되었습니다.':'심평원 API에 연결할 수 없습니다. 네트워크 또는 브라우저의 외부 요청 허용 상태를 확인하세요.');
  }
  if(!r.ok){
    if([401,403].includes(r.status)){el('connection').hidden=false;el('personal').open=true;throw Error('인증키 및 질병정보서비스 활용 승인 상태를 확인하세요.')}
    if(r.status===429)throw Error('심평원 호출 한도에 도달했습니다.');
    const e=shared?await r.json().catch(()=>({})):{};
    throw Error(e.message||'심평원 응답 오류 (HTTP '+r.status+')');
  }
  const xml=new DOMParser().parseFromString(await r.text(),'application/xml');
  if(xml.querySelector('parsererror'))throw Error('심평원 응답 형식을 확인할 수 없습니다.');
  const code=xml.querySelector('returnReasonCode,resultCode')?.textContent.trim();
  if(code&&!['0','00','0000'].includes(code)){if(['20','30','31','32'].includes(code)){el('connection').hidden=false;el('personal').open=true;throw Error('심평원 인증키 및 활용 승인 상태를 확인하세요.')}if(code==='22')throw Error('심평원 호출 한도에 도달했습니다.');throw Error('심평원 응답 오류 '+(/^\d{1,4}$/.test(code)?code:'')+' · 조회 조건을 확인하세요.');}
  if(!xml.querySelector('body'))throw Error('심평원에서 통계 본문을 제공하지 않았습니다.');
  const rows=Array.from(xml.querySelectorAll('items > item'),n=>Object.fromEntries(Array.from(n.children,v=>[v.tagName,v.textContent.trim()])));
  return {rows,total:Number(xml.querySelector('totalCount')?.textContent??rows.length),page:Number(xml.querySelector('pageNo')?.textContent??params.pageNo)};
}
function stopStats(){if(controller)controller.abort();controller=null;el('cancel').hidden=true}
function resetStats(){stopStats();el('result').hidden=true;records=[]}
function choose(item,spec,button){
  resetStats();selected={code:item.sickCd,name:item.sickNm,level:spec.sickType,med:spec.medTp};
  for(const n of el('matches').children)n.setAttribute('aria-pressed',String(n===button));
  el('selected').textContent=selected.code+' · '+selected.name+' · '+(selected.level==='1'?'3단':'4단')+' 상병';el('stats-controls').disabled=false;
}
async function searchPage(){
  const token=searchToken;el('more').disabled=true;el('search-status').textContent='심평원에 조회 중입니다…';
  const notes=[];
  for(const reader of searchReaders.filter(r=>r.more)){
    try{const page=reader.page+1;const data=await api('getDissNameCodeList1',{...reader.spec,pageNo:page,numOfRows:20});if(token!==searchToken)return;
      reader.page=page;reader.more=data.rows.length>0&&page*20<data.total;
      for(const row of data.rows){if(!row.sickCd)continue;const b=create('button');b.type='button';b.className='match';b.append(create('b',row.sickCd),document.createTextNode((row.sickNm||'명칭 미제공')+' · '+(reader.spec.sickType==='1'?'3단':'4단')));b.onclick=()=>choose(row,reader.spec,b);el('matches').append(b);}
    }catch(e){if(token!==searchToken)return;notes.push(e.message);break;}
  }
  el('search-status').textContent=[el('matches').children.length?el('matches').children.length+'건 표시':notes.length?'':'검색 결과가 없습니다.',...notes].filter(Boolean).join(' · ');
  el('more').disabled=false;el('more').hidden=!searchReaders.some(r=>r.more)||(!el('matches').children.length&&notes.length>0);
}
el('more').onclick=searchPage;
el('search-form').onsubmit=e=>{e.preventDefault();const q=el('query').value.trim();if(!q)return;searchToken++;resetStats();selected=null;el('matches').replaceChildren();el('selected').textContent='검색 결과에서 진단을 선택하세요.';el('stats-controls').disabled=true;el('more').hidden=true;
  const norm=q.toUpperCase().replaceAll('.','');const isCode=/^[A-Z][0-9][0-9A-Z]{0,5}$/.test(norm);const chosen=el('level').value;
  const levels=chosen==='auto'?(isCode&&norm.length>=3?[norm.length===3?'1':'2']:['1','2']):[chosen];
  searchReaders=levels.map(sickType=>({spec:{sickType,medTp:el('med').value,diseaseType:isCode?'SICK_CD':'SICK_NM',searchText:isCode?norm:q},page:0,more:true}));searchPage();
};
const patient=n=>{const s=String(n??'').replaceAll(',','').trim();return /^\d+$/.test(s)&&Number.isSafeInteger(Number(s))?Number(s):null};
function group(r){return [r.age,r.inpatOpat,r.grade,r.lcName,r.sex].filter(Boolean).join(' · ')||'전체'}
function table(box,headers,rows){box.replaceChildren();if(!rows.length)return;const scroll=create('div');scroll.className='scroll';const t=create('table');const head=create('thead'),h=create('tr');headers.forEach(x=>h.append(create('th',x)));head.append(h);t.append(head);const body=create('tbody');for(const row of rows){const tr=create('tr');row.forEach(v=>tr.append(create('td',v)));body.append(tr)}t.append(body);scroll.append(t);box.append(scroll)}
function render(){
  const groups=Array.from(new Set(records.flatMap(rec=>rec.rows.map(group)))).sort((a,b)=>a.localeCompare(b,'ko',{numeric:true}));
  const keep=el('stratum').value;el('stratum').replaceChildren(...groups.map(g=>new Option(g,g)));if(groups.includes(keep))el('stratum').value=keep;el('filters').hidden=!groups.length;
  const current=el('stratum').value;
  const series=records.map(rec=>{const rows=rec.rows.filter(r=>group(r)===current);return {year:rec.year,value:rows.length===1?patient(rows[0].ptntCnt):null,status:rows.length>1?'복수 행 · 원자료 확인':rec.rows.length&&!rows.length?'해당 구간 없음':rec.status}});
  const max=Math.max(1,...series.map(r=>r.value??0));el('chart').replaceChildren();
  if(groups.length){for(const r of series){const line=create('div');line.className='trend';const track=create('span');track.className='bar';const bar=create('i');bar.style.width=(r.value===null?0:100*r.value/max)+'%';track.append(bar);const val=create('span',fmt(r.value));val.className='value';line.append(create('span',r.year+'년'),track,val);el('chart').append(line)}}
  table(el('summary'),['연도','환자 수(명)','조회 상태'],series.map(r=>[r.year,fmt(r.value),r.status]));
  const raw=records.flatMap(rec=>rec.rows.map(row=>({...row,year:rec.year})));const keys=Object.keys(names).filter(k=>raw.some(r=>r[k]!==undefined));table(el('raw-data'),keys.map(k=>names[k]),raw.map(r=>keys.map(k=>r[k]??'—')));el('raw').hidden=!raw.length;
}
el('stratum').onchange=render;
el('cancel').onclick=()=>{stopStats();el('progress').textContent='조회가 중단되었습니다. 완료된 연도만 표시합니다.'};
el('stats-form').onsubmit=async e=>{
  e.preventDefault();if(!selected)return;const from=Number(el('from').value),to=Number(el('to').value);if(from>to||to-from>24){el('from').setCustomValidity('시작 연도부터 종료 연도까지 최대 25년을 선택하세요.');el('from').reportValidity();el('from').setCustomValidity('');return}
  stopStats();const own=new AbortController();controller=own;const target={...selected};const operation=ops[el('op').value];records=[];el('cancel').hidden=false;el('result').hidden=false;el('result-title').textContent=target.code+' · '+target.name;el('stratum').replaceChildren();render();
  for(let year=from;year<=to;year++){
    el('progress').textContent=year+'년 조회 중 · '+records.length+' / '+(to-from+1)+'년 완료';
    try{let rows=[],total=null;for(let page=1;page<=10;page++){
      const data=await api(operation,{year,sickCd:target.code,sickType:target.level,medTp:target.med,pageNo:page,numOfRows:100},own.signal);
      if(data.page!==page||(total!==null&&total!==data.total)||!Number.isSafeInteger(data.total)||data.total<0)throw Error('페이지 정보 불일치');
      if(data.rows.some(r=>(r.year&&String(year)!==r.year)||(r.sickCd&&r.sickCd.replaceAll('.','')!==target.code.replaceAll('.',''))))throw Error('응답의 연도 또는 코드 불일치');
      total=data.total;rows.push(...data.rows);if(rows.length===total)break;if(!data.rows.length||page===10||rows.length>total)throw Error('원자료의 일부만 수신');
    }if(own.signal.aborted)return;records.push({year,rows,status:rows.length?'조회 완료':'제공된 행 없음'});
    }catch(err){if(own.signal.aborted)return;records.push({year,rows:[],status:err.message});if(/인증키|응답 오류 (20|22|30|31)|호출 한도/.test(err.message))break;}render();
  }if(own.signal.aborted)return;render();el('cancel').hidden=true;controller=null;el('progress').textContent=records.length+' / '+(to-from+1)+'년 처리 · 자료 수신 '+records.filter(r=>r.rows.length).length+'년';
};
