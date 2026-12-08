import {revisionStatus, unappliedNotice, daysSinceAttempt} from './revision-state.js';
const box = document.getElementById('revision-status');
export function renderStatus(s, target = box) {
 const date = value => value ? new Intl.DateTimeFormat('ko-KR', {dateStyle:'medium', timeStyle:'short', timeZone:'Asia/Seoul'}).format(new Date(value))+' (한국시간)' : '성공한 확인 기록 없음';
 const node = (tag,text) => {const e=document.createElement(tag);e.textContent=text;return e;};
 target.replaceChildren(node('h2','공식 기준 확인 현황'));
 const grid=node('div','');grid.className='revision-grid';
 const row=(label,value)=>{let d=node('div','');d.append(node('small',label),node('strong',value));grid.append(d);};
 row('이 사이트에 반영된 고시',`보건복지부고시 제${s.applied.notice}호`);
 row('반영 기준 시행일',s.applied.effectiveDate);
 row('마지막 공식 원문 확인',date(s.lastSuccessfulCheckAt));
 const fail=s.checkState!=='success';const pending=s.revisionState==='pending';
 const unapplied=unappliedNotice(s),stale=daysSinceAttempt(s);
 row('새 개정 여부',unapplied?.inForce?`제${unapplied.notice}호 시행 중 · 사이트 미반영`:pending?(s.pending?.governingChange===false?'관련자료 변경·승인 대기':'개정 발견·승인 대기'):fail?'확인 실패 · 변경 여부 미확정':'확인 범위 내 변경 없음');
 target.append(grid);
 if(unapplied?.inForce){const alert=node('p','');alert.className='revision-alert';const sections=(unapplied.changedSections||[]).join(', ');alert.append(node('strong',`보건복지부고시 제${unapplied.notice}호가 ${unapplied.effectiveDate}부터 시행 중입니다.`),document.createTextNode(` 이 사이트의 검색·표는 아직 제${s.applied.notice}호(${s.applied.effectiveDate} 시행) 기준입니다.${sections?` 개정된 부분(${sections})은 `:' 개정 부분은 '}공식 원문으로 확인하세요. `));if(unapplied.sourceUrl){const a=node('a','개정 고시 원문 ↗');a.href=unapplied.sourceUrl;a.target='_blank';a.rel='noopener';alert.append(a)}target.append(alert)}
 if(stale!==null&&stale>=3){const p=node('p',`자동 확인이 ${stale}일째 실행되지 않았습니다. 마지막 시도(${date(s.lastAttemptAt)}) 이후의 개정 여부는 확인되지 않았습니다.`);p.className='revision-alert';target.append(p)}
 if(fail) target.append(node('p',(pending&&s.checkState==='partial'?'국가법령정보센터 확인 미완료: ':'최근 확인 실패: ')+(s.lastError||'확인 결과를 읽을 수 없습니다.')+' 마지막 성공한 확인일과 반영 기준을 유지합니다.'));
 if(pending && s.pending?.governingChange===false) target.append(node('p','질의응답·지침 또는 행정예고의 변경입니다. 적용 고시의 개정으로 간주하지 않으며 승인 전에는 검색·표를 바꾸지 않습니다.'));
 if(pending&&!unapplied?.inForce) target.append(node('p',`관측 고시: 제${s.observed?.notice||'미확인'}호 · 시행 ${s.observed?.effectiveDate||'미확인'}. 새 자료는 검토 대기 중이며, 승인 전에는 검색·표·반영 기준을 바꾸지 않습니다.`));
 target.append(node('p',`최근 확인 시도: ${date(s.lastAttemptAt)} · 국가법령정보센터 현행 고시 메타데이터와 부속서 원본 SHA-256 비교. 개별 적용 여부는 원문 확인이 필요합니다.`));
 if(s.secondary) target.append(node('p',s.secondary.summary));
 const links=node('div','');links.className='revision-links';
 const link=(label,url)=>{const a=node('a',label);a.href=url;links.append(a);};
 link('반영 고시 공식 원문',s.applied.sourceUrl);link('확인 이력','revision/check-history.json');link('원본 비교 기준 다운로드','revision/applied.json');
 if(s.pending)link('승인 대기 변경 내역',s.pending.reportPath);
 for(const [label,tab] of [['판본·수집 현황','history'],['원문 다운로드','files']]) {const b=node('button',label);b.type='button';b.addEventListener('click',()=>{document.querySelector(`nav [data-tab="${tab}"]`)?.click();document.getElementById(tab+'-view')?.scrollIntoView({block:'start',behavior:'smooth'});});links.append(b);}
 target.append(links);target.dataset.state=unapplied?.inForce?'unapplied':pending?'pending':fail?'failed':'unchanged';
}
const pill=document.getElementById('rev-pill');
function shortDate(v){try{return new Intl.DateTimeFormat('ko-KR',{month:'long',day:'numeric',timeZone:'Asia/Seoul'}).format(new Date(v))}catch{return ''}}
export function renderPill(s){if(!pill)return;const st=box?.dataset.state||'unchanged';const notice=`제${s.applied.notice}호`;
 const long=st==='unchanged'?`${notice} 반영 · ${shortDate(s.lastSuccessfulCheckAt)} 확인`:st==='unapplied'?`${notice} 기준 · 새 고시 미반영`:st==='pending'?`${notice} 기준 · 개정 검토 중`:`${notice} 기준 · 확인 필요`;const short=st==='unchanged'?`${s.applied.notice.split('-').pop()}호 반영 ✓`:'확인 필요';
 pill.replaceChildren(Object.assign(document.createElement('span'),{className:'long',textContent:long}),Object.assign(document.createElement('span'),{className:'short',textContent:short}));pill.title=long;
 pill.dataset.state=st;if(st!=='unchanged'&&box){box.hidden=false;pill.setAttribute('aria-expanded','true')}}
pill?.addEventListener('click',()=>{if(!box)return;box.hidden=!box.hidden;pill.setAttribute('aria-expanded',String(!box.hidden));if(!box.hidden)box.scrollIntoView({block:'nearest',behavior:'smooth'})});
if (box) revisionStatus.then(s=>{renderStatus(s);renderPill(s)}).catch(()=>{box.textContent='공식 확인 기록을 불러오지 못했습니다. 변경 없음으로 판단하지 마세요. 기존 검색 자료는 유지됩니다.';box.dataset.state='failed';box.hidden=false;if(pill){pill.textContent='기준 확인 기록 없음';pill.dataset.state='failed'}});
