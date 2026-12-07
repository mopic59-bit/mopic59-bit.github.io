"use strict";
const $ = id => document.getElementById(id);
const node = (tag, text, cls) => {
  const n=document.createElement(tag); if(text!==undefined)n.textContent=text; if(cls)n.className=cls; return n;
};
const button = (text, fn, cls) => {const b=node("button",text,cls);b.type="button";b.onclick=fn;return b;};
const fmt = n => n.toLocaleString("ko-KR");
const labels = {drug:"약제",fee:"행위 · 검사",material:"치료재료",drg:"포괄수가(DRG)"};
const types=["전체","약제","행위","검사","치료재료","포괄수가(DRG)"];
let meta={}, coverage, worker, generation=0,pageNum=1, current, openToken=0, autoOpen="";
const binary = async path => {
  const r=await fetch("data/"+path);
  if(!r.ok)throw new Error("자료를 받을 수 없습니다 ("+r.status+").");
  return new Response(r.body.pipeThrough(new DecompressionStream("gzip"))).json();
};
async function json(path) {
  const r=await fetch("data/"+path,{cache:"no-cache"});
  if(!r.ok)throw new Error("자료 목록을 받을 수 없습니다 ("+r.status+").");
  return r.json();
}
function official(url) {
  try { const u=new URL(url);return ["https:","http:"].includes(u.protocol) && /(^|\.)hira\.or\.kr$/.test(u.hostname)?u.href:null; } catch {return null;}
}
function link(title,url){const a=node("a",title);a.href=url;a.target="_blank";a.rel="noopener";return a;}
function hint(t){$("items").replaceChildren(node("div",t,"hint"));$("pager").replaceChildren();}
function takeQuery(){return {text:$("q").value.trim(),kind:document.querySelector("[name=kind]:checked")?.value||"",field:$("field").value,start:$("start").value,end:$("end").value,label:$("event").value};}
function fieldChoices(selected=""){
  const kind=takeQuery().kind,schema=kind?(FIELD_SCHEMA[kind]||[]):[...new Set(Object.values(FIELD_SCHEMA).flat())];
  $("field").replaceChildren(new Option("모든 항목",""),...schema.map(k=>new Option(k,k)));
  if(schema.includes(selected))$("field").value=selected;
}
function fieldsView(kind,code,values){
  const dl=node("dl",undefined,"source-fields"),schema=FIELD_SCHEMA[kind]||[];
  schema.forEach((label,i)=>{const cell=node("div");cell.append(node("dt",label),node("dd",i===0?code:(values?.[i]||"원문 미기재")));dl.append(cell);});
  return dl;
}
function updateUrl(q, code="") {
  const url=new URL(location.href);url.search="";
  for(const [k,v] of Object.entries({q:q.text,kind:q.kind,field:q.field,from:q.start,to:q.end,event:q.label,code}))if(v)url.searchParams.set(k,v);
  history.replaceState(null,"",url);
}
function run(resetLink=true){
  if(!worker)return;
  if(!$("form").reportValidity())return;
  const q=takeQuery();
  if(q.start && q.end && q.end<q.start){$("end").setCustomValidity("종료일은 시작일 이후여야 합니다.");$("end").reportValidity();return;}
  if(resetLink){autoOpen="";updateUrl(q);}
  generation++;current=null;$("status").textContent="검색 중";hint("선택한 자료의 코드를 대조하고 있습니다.");
  worker.postMessage({type:"search",id:generation,query:q});
}
function renderResults(m) {
  pageNum=m.page;$("status").textContent=fmt(m.total)+"개 코드";
  if(!m.total){hint("해당 조건에 맞는 코드가 없습니다. 명칭 일부 또는 다른 기간으로 검색해 보세요.");return;}
  const query=takeQuery(), drugList=query.kind==="약제", filtered=!!(query.start||query.end||query.label);
  const header=node("div",undefined,drugList?"listHead drug-list-head":"listHead");
  (drugList?["약제 · 제품코드","제품명 · 성분","목록 첫 확인","최근 변경 표기일"]:["분류","코드","대표 명칭","해당 이력","확인 날짜"]).forEach(t=>header.append(node("span",t)));
  $("items").replaceChildren(header);
  m.rows.forEach(r=>{
    const b=button("",()=>openHistory(r),"hit");
    if(drugList && r[11]){
      b.classList.add("drug-hit");
      const id=node("span",r[0],"mono"),product=node("span",undefined,"drug-hit-product");
      product.append(node("strong",r[1]));
      const v=r[9];
      if(v){const subtitle=[v[2],v[3],v[1]].filter(Boolean).join(" · ");if(subtitle)product.append(node("small",subtitle));}
      function dateCell(label,value){
        const cell=node("span",undefined,"drug-hit-date");
        cell.append(node("small",label),node("span",value));return cell;
      }
      b.append(id,product,dateCell("목록 첫 확인",r[11].first||"확인 필요"),dateCell("최근 변경 표기일",r[11].latest||"상세 확인"));
      if(filtered)product.append(node("small","검색 조건 일치　"+r[6]+" · "+r[7],"drug-match"));
    }else{
      [[r[2],"tag"],[r[0],"mono"],[r[1],"name"],[r[7],"badge"],[r[6],"date"]].forEach(([v,c])=>b.append(node("span",v,c)));
    }
    if(!drugList && r[9]){
      const details=fieldsView(r[2],r[0],r[9]);
      const edition=node("div");edition.append(node("dt","항목 판본일"),node("dd",r[9][0]));
      details.append(edition);b.append(details);b.classList.add("with-fields");
    }
    $("items").append(b);
  });
  const max=Math.ceil(m.total/25), goto=p=>worker.postMessage({type:"page",id:generation,page:p});
  const prev=button("이전",()=>goto(pageNum-1)),next=button("다음",()=>goto(pageNum+1));
  prev.disabled=pageNum===1;next.disabled=pageNum===max;
  const csv=button("검색 결과 CSV",()=>{csv.disabled=true;csv.textContent="CSV 준비 중";worker.postMessage({type:"export",id:generation});});
  csv.id="exportResults";$("pager").replaceChildren(prev,node("span",fmt(pageNum)+" / "+fmt(max)),next,csv);
  if(autoOpen){const hit=m.rows.find(r=>r[0]===autoOpen);autoOpen="";if(hit)openHistory(hit);}
}
const sourcesCache={};
let attachmentPromise;
function allAttachments(){
  if(!attachmentPromise)attachmentPromise=(async()=>{
    const out=coverage.attachmentFile?await binary(coverage.attachmentFile).catch(()=>({})):{}; 
    try{
      const response=await fetch("data/audit/drug/drug-master-verification.json.gz");
      if(response.ok){
        const verified=await new Response(response.body.pipeThrough(new DecompressionStream("gzip"))).json();
        for(const entry of verified){
          const key="약제/"+entry.id,choices=(entry.fetched||[]).filter(v=>entry.hashes.includes(v[2])&&official(v[1]));
          if(!choices.length)continue;
          const group=out[key]||(out[key]=["원본 검증",[]]);
          for(const [name,url] of choices)if(!group[1].some(v=>v[2]===url))group[1].push([name||"약제급여목록 원본","",url]);
        }
      }
    }catch{/* The primary HIRA source link remains available for every verified record. */}
    return out;
  })();
  return attachmentPromise;
}
async function openHistory(r){
  const token=++openToken;current=r;$("itemCode").textContent=r[2]+"　"+r[0];$("itemName").textContent=r[1];
  $("hstatus").textContent="이력 불러오는 중";$("timeline").replaceChildren();$("share").textContent="이력 링크 복사";
  $("history").classList.toggle("drug-dialog",r[2]==="약제");
  if(!$("history").open)$("history").showModal();
  $("history").scrollTop=0;
  const g=meta[r[3]];
  try {
    const [bundle,sources,...patches]=await Promise.all([binary(g.histories[r[4]]),sourcesCache[g.key]??binary(g.sources),...(r[8]||[]).map(([file])=>binary(g.overlays[file]))]);
    sourcesCache[g.key]=sources;
    if(token!==openToken)return;
    const [code,baseEvents]=bundle[r[5]];
    if(code!==r[0])throw new Error("색인과 원자료 코드가 다릅니다.");
    const events=[...baseEvents];
    patches.forEach((shard,i)=>{const [patchCode,extra]=shard[r[8][i][1]];if(patchCode!==code)throw new Error("추가 이력의 코드가 다릅니다.");events.push(...extra);});
    events.sort((a,b)=>a[0].localeCompare(b[0]));
    $("hstatus").textContent=fmt(events.length)+"건 · 최신순";
    const q=takeQuery(),within=e=>(!q.start||e[0]>=q.start)&&(!q.end||e[0]<=q.end)&&matchesLabel(q.label,e[1]);
    const isDrug=g.key==="drug";
    if(isDrug){
      $("timeline").replaceChildren(renderDrugHistory(events,r,sources,q));
      $("hstatus").textContent="약제 이력 · 원자료 기록 "+fmt(events.length)+"건";
    }
    const attachments=await allAttachments();
    if(token!==openToken)return;
    const frag=document.createDocumentFragment();
    if(r[9]){
      const show=(v)=>{const section=node("section",undefined,"field-panel");section.append(fieldsView(r[2],r[0],v));
        const source=sources[v[v.length-1]],url=official(source?.[2]);
        section.append(url?link(v[0]+" 판본 · "+source[0],url):node("small",v[0]+" 판본"));return section;};
      frag.append(show(r[9]));
      if(r[10]?.length>1){const variants=node("details");variants.append(node("summary","다른 판본의 항목 보기"));for(const v of r[10])if(v.join()!==r[9].join())variants.append(show(v));frag.append(variants);}
    }
    const namesByDate=new Map();
    for(const e of events){if(!namesByDate.has(e[0]))namesByDate.set(e[0],new Set());namesByDate.get(e[0]).add(e[2]);}
    const sharedSchedule=(r[2]==="행위"||r[2]==="검사")&&[...namesByDate.values()].some(names=>names.size>1);
    if(sharedSchedule)frag.append(node("p","같은 적용일에 서로 다른 명칭이 수록된 코드입니다. 각 행의 원문 시트와 수가 분류를 확인하세요.","hint"));
    for(let i=events.length-1;i>=0;i--){
      const e=events[i],before=events[i-1],prev=before&&before[0]<e[0]&&(!sharedSchedule||before[2]===e[2])?before:null,s=sources[e[5]],article=node("article",undefined,"entry");
      const top=node("div",e[0],"mono");top.append(node("span",e[1],"badge"));
      if(q.start||q.end||q.label)if(within(e))top.append(node("span","선택한 조건","badge"));
      article.append(top,node("h3",e[2]));
      const amount=v=>(["약제","치료재료"].includes(r[2]) && /^\d+(\.\d+)?$/.test(String(v)))?Number(v).toLocaleString("ko-KR")+"원":String(v??"");
      if(e[3]!=="" && e[3]!=null){
        const price=amount(e[3]);
        const closed=x=>x&&(/삭제|급여중지|급여정지|목록 제외/.test(x[1])||/급여구분\s+(?:삭제|중지|급여정지)/.test(x[4]||""));
        const changed=prev && !closed(e) && !closed(prev) && prev[3]!=="" && prev[3]!=null && String(prev[3])!==String(e[3]);
        const prefix=closed(e)?"원문 기재 금액 ":(r[2]==="약제"?"공개 상한금액 ":"");
        article.append(node("p",prefix+(changed?amount(prev[3])+" → ":"")+price,changed?"compare":""));
      }
      if(prev && e[2]!==prev[2]) article.append(node("p","직전 명칭　"+prev[2],"compare"));
      if(e[4])article.append(node("p",String(e[4])));
      if(prev && prev[4] && e[4] && prev[4]!==e[4]){
        const d=node("details");d.append(node("summary","직전 기록과 상세 비교"),node("p","직전　"+prev[4]),node("p","이번　"+e[4]));article.append(d);
      }
      if(s){const div=node("div",undefined,"source");const title=[s[0],s[1]].filter(Boolean).join(" · ");const u=official(s[2]);div.append(u?link(title,u):node("span",title));
        if(u){const id=new URL(u).searchParams.get("brdBltNo"),category=r[2]==="검사"?"행위":r[2],files=attachments[category+"/"+id]?.[1];
          if(files?.length){const box=node("details");box.append(node("summary","이 게시물의 공식 첨부 "+files.length+"개"));
            box.ontoggle=()=>{if(!box.open||box.children.length>1)return;for(const [n,,address] of files){const href=official(address);if(href){const line=node("div");line.append(link(n,href));box.append(line);}}};div.append(box);}
        }article.append(div);}
      frag.append(article);
    }
    if(isDrug){
      const raw=node("details",undefined,"drug-originals");
      raw.append(node("summary","원자료 기록·제품 정보·첨부파일 보기"),frag);$("timeline").append(raw);
    }else $("timeline").replaceChildren(frag);
  }catch(e){if(token===openToken)$("hstatus").textContent=e.message;}
}
async function copyLink(){
  if(!current)return;
  const url=new URL(location.href);url.search="";url.hash="";url.searchParams.set("q",current[0]);url.searchParams.set("kind",current[2]);url.searchParams.set("code",current[0]);
  try{await navigator.clipboard.writeText(url.href);$("share").textContent="링크를 복사했습니다";}catch{prompt("이력 링크",url.href);}
}
let boardLoaded=false;
async function showBoard(){
  if(boardLoaded||!$("board").open)return;boardLoaded=true;
  const root=$("boardData");root.textContent="게시물 목록을 불러오는 중입니다.";
  try{
    const [rows,attachmentIndex]=await Promise.all([binary(coverage.board),allAttachments()]);
    const sel=node("select"),year=node("select"),st=node("select"),inp=node("input"),summary=node("p"),list=node("div"),more=button("더 보기",()=>render(limit+40));
    inp.type="search";inp.placeholder="게시물 제목, 고시번호, 첨부파일명";inp.setAttribute("aria-label","게시물 검색");sel.setAttribute("aria-label","게시물 분류");st.setAttribute("aria-label","첨부 및 원본 상태");
    ["전체 분류","약제","행위","치료재료","포괄수가(DRG)"].forEach((t,i)=>sel.add(new Option(t,i?t:"")));
    year.setAttribute("aria-label","게시 연도");year.add(new Option("게시 연도 전체",""));
    [...new Set(rows.map(r=>r.posted.slice(0,4)).filter(Boolean))].sort().reverse().forEach(y=>year.add(new Option(y+"년",y)));
    ["첨부 및 원본 전체","보유 파일 연결됨","보유 파일 미연결","공식 첨부 링크 있음","보유 파일 미연결 · 공식 첨부 있음","공식 첨부 링크 미수록"].forEach((t,i)=>st.add(new Option(t,String(i))));
    const entry=r=>attachmentIndex[r.category+"/"+r.id];
    const files=r=>entry(r)?.[1]||[];
    const status=r=>files(r).length?"공식 첨부 링크 있음":entry(r)?.[0]==="첨부 미표시"?"원문에 첨부 미표시":"공식 첨부 확인 필요";
    const accepts=(row,filter)=>{
      const local=!!row.localFiles.length,linked=!!files(row).length;
      return [true,local,!local,linked,!local&&linked,!linked][Number(filter)];
    };
    let limit=40,visible=[];
    const download=button("현재 게시물 목록 CSV",()=>{
      const csv=v=>{let s=String(v??"");if(/^[=+@\-\t\r]/.test(s))s="'"+s;return '"'+s.replaceAll('"','""')+'"';};
      const heads=["분류","게시물 ID","제목","게시일","제목상 시행일","근거","연결된 파일","공식 원문","공식 첨부 링크","첨부 확인 상태","공식 첨부 수"];
      const tables=[heads,...visible.map(v=>[v.category,v.id,v.title,v.posted,v.effective,v.ground,v.localFiles.join(" | "),v.url,files(v).map(f=>f[2]).join(" | "),status(v),files(v).length])];
      const data=new Blob(["\uFEFF",tables.map(line=>line.map(csv).join(",")).join("\r\n")],{type:"text/csv;charset=utf-8"});
      const url=URL.createObjectURL(data),a=node("a");a.href=url;a.download="HIRA_notice_register.csv";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
    });
    function render(n){limit=n;const t=inp.value.toLowerCase().trim(),v=sel.value,filter=st.value;
      const hits=rows.filter(r=>(!v||r.category===v)&&(!year.value||r.posted.startsWith(year.value))&&(!t||[r.title,r.ground,r.id,...(r.localFiles||[]),...files(r).map(f=>f[0])].join(" ").toLowerCase().includes(t))&&
        accepts(r,filter));
      visible=hits;download.disabled=!hits.length;
      summary.textContent=fmt(hits.length)+"개 게시물 · 공식 첨부 링크 "+fmt(hits.reduce((n,r)=>n+files(r).length,0))+"개";
      list.replaceChildren();hits.slice(0,n).forEach(r=>{const div=node("div",undefined,"boardrow");const url=official(r.url);div.append(url?link(r.title,url):node("span",r.title));
        div.append(node("small",r.category+" · 게시 "+r.posted+(r.effective?" · 제목상 시행 "+r.effective:"")+" · "+(r.localFiles.length?"기수집 원본 "+r.localFiles.length+"개":"보유 파일 미연결")));
        const set=attachmentIndex[r.category+"/"+r.id];
        if(set?.[1]?.length){
          const det=node("details");det.append(node("summary","공식 첨부 "+set[1].length+"개"));
          for(const [name,,href] of set[1]){const url=official(href);if(url){const line=node("div");line.append(link(name,url));det.append(line);}}
          div.append(det);
        }else div.append(node("small",status(r)));
        list.append(div);});more.hidden=n>=hits.length;}
    sel.onchange=year.onchange=st.onchange=inp.oninput=()=>render(40);root.replaceChildren(sel,year,st,inp,download,summary,list,more);render(40);
  }catch(e){boardLoaded=false;root.textContent=e.message;}
}
const updateClock = new Intl.DateTimeFormat("sv-SE", {
  timeZone:"Asia/Seoul", year:"numeric", month:"2-digit", day:"2-digit", hour:"2-digit", minute:"2-digit", hourCycle:"h23"
});
const metricColumns = ["자료 분류","마지막 업데이트","최근 게시일","게시물 수","검토 파일 수"];

function postedLink(notice) {
  if (!notice) return node("span","확인 필요");
  const url = official(notice.url);
  return url ? link(notice.posted, url) : node("span", notice.posted);
}

async function showCoverageMetrics(groups) {
  const root = $("metrics"), table = node("table", undefined, "coverage-table");
  const caption = node("caption","분류별 급여코드 자료 수록 현황","sr");
  const head = table.createTHead().insertRow();
  for (const label of metricColumns) {
    const th = node("th", label);
    th.scope = "col";
    head.append(th);
  }
  table.prepend(caption);
  const body = table.createTBody();
  let report;
  try { report = await json("coverage-metrics.json"); } catch { /* Search can still use the published indexes. */ }
  for (const meta of groups) {
    const record = report?.board === coverage.board ? report.groups?.[meta.key] : null;
    const stats = record?.codes === meta.codes && record.events === meta.events ? record : null;
    const split = meta.key === "fee";
    for (const kind of split ? ["행위","검사"] : [labels[meta.key]]) {
      const row = body.insertRow(), th = node("th",kind);
      th.scope = "row";
      const specific = split ? stats?.kinds?.[kind] : null;
      const codes = split ? meta.kinds[kind] : meta.codes;
      const events = split ? specific?.events : meta.events;
      let totals = fmt(codes || 0) + "개 코드";
      if (Number.isInteger(events)) totals += " · " + fmt(events) + "건 이력";
      th.append(node("small",totals));
      row.append(th);
      const cells = metricColumns.slice(1).map(label => {
        const cell = row.insertCell();
        cell.dataset.label = label;
        return cell;
      });
      if (!stats) {
        for (const cell of cells) cell.textContent = "집계 대기";
        continue;
      }
      const stamp = node("time",updateClock.format(new Date(stats.updatedAt)));
      stamp.dateTime = stats.updatedAt;
      cells[0].append(stamp);
      cells[1].append(postedLink(stats.latest));
      cells[2].append(fmt(stats.posts) + "건");
      cells[3].append(fmt(stats.reviewed) + "개");
      if (specific) {
        const sub = node("small","코드 출처 ");
        sub.append(postedLink(specific.latest));
        cells[1].append(sub);
        cells[2].append(node("small","코드 출처 " + fmt(specific.posts) + "건"));
        cells[3].append(node("small","코드 출처 " + fmt(specific.files) + "개"));
      } else if (meta.key === "drug") {
        cells[3].append(node("small","원본 해시 대조 확인분"));
      }
    }
  }
  const guide = node("p","업데이트 시각은 한국시간이며, 최근 게시일은 수록된 심평원 게시물의 등록일입니다. 날짜를 누르면 원문이 열립니다.","metric-guide");
  const shared = node("p","행위와 검사는 수가 자료실을 공유합니다. 두 행의 게시일·게시물·검토 파일 첫 줄은 공통 집계입니다. ‘코드 출처’는 각 분류의 코드와 연결된 게시물 및 게시물 대장과 대조된 원본 파일만 셉니다.","metric-guide");
  root.replaceChildren(table,guide);
  if (groups.some(group => group.key === "fee")) root.append(shared);
}

async function init(){
  const p=new URLSearchParams(location.search);
  for(const t of types){const label=node("label"),radio=node("input");radio.type="radio";radio.name="kind";radio.value=t==="전체"?"":t;radio.checked=radio.value===(types.includes(p.get("kind"))?p.get("kind"):"");label.append(radio,document.createTextNode(t));$("types").append(label);}
  fieldChoices(p.get("field")||"");
  $("types").addEventListener("change",()=>{fieldChoices($("field").value);if(worker)run();});
  $("field").addEventListener("change",()=>{if(worker&&$("q").value.trim())run();});
  $("form").addEventListener("reset",()=>setTimeout(()=>fieldChoices(),0));
  $("form").onsubmit=e=>{e.preventDefault();run();};$("end").oninput=$("start").oninput=()=>$("end").setCustomValidity("");
  $("clear").onclick=()=>{$("form").reset();document.querySelector("[name=kind]").checked=true;$("q").value=$("start").value=$("end").value=$("event").value="";$("end").setCustomValidity("");if(worker)worker.postMessage({type:"cancel",id:++generation});updateUrl(takeQuery());hint("코드나 명칭을 입력하거나 기간과 이력 구분을 선택하세요.");$("status").textContent="검색 대기";$("q").focus();};
  $("close").onclick=()=>$("history").close();$("history").onclose=()=>{openToken++;current=null;};$("share").onclick=copyLink;$("board").ontoggle=showBoard;
  for(const [word,kind] of [["rituximab","약제"],["골수","검사"],["Q2861","행위"],["카테터","치료재료"],["G08100","포괄수가(DRG)"]])$("examples").append(button(word,()=>{$("q").value=word;document.querySelector('[name=kind][value="'+kind+'"]').checked=true;fieldChoices();run();}));
  try{
    if(!window.Worker || !window.DecompressionStream)throw new Error("최신 Chrome, Edge, Safari 또는 Firefox에서 열어 주세요.");
    coverage=await json("coverage.json");const groups=await Promise.all(coverage.groups.map(k=>json(k+".json")));
    meta=Object.fromEntries(groups.map(g=>[g.key,g]));$("asof").textContent=coverage.asof+" 자료 점검";
    const kinds=new Set(groups.flatMap(g=>g.labels));
    showCoverageMetrics(groups).catch(()=>{$("metrics").textContent="수록 현황을 표시할 수 없습니다.";});
    [["추가 · 재등재","@add"],["변경 · 정정","@change"],["제외 · 삭제 · 중지","@remove"],["원문에 명시된 예정","@planned"]].forEach(([label,id])=>$("event").add(new Option(label,id)));
    const details=node("optgroup");details.label="원자료 이력 구분";
    [...kinds].sort((a,b)=>a.localeCompare(b,"ko")).forEach(l=>details.append(new Option(l,l)));
    $("event").append(details);
    const ul=node("ul");coverage.notes.forEach(t=>ul.append(node("li",t)));$("notes").replaceChildren(ul);
    if(coverage.edition==="quick"){const progress=node("p");progress.append("현재 우선 공개판입니다. ",link("전체 기간 자료 수집 진행 상황","https://github.com/mopic59-bit/mopic59-bit.github.io/actions/workflows/hira-public-build.yml"));$("notes").prepend(progress);}
    worker=new Worker("search.js?v=drug-history-1");worker.onmessage=({data:m})=>{if(m.id!==generation)return;
      if(m.type==="progress")$("status").textContent="검색 중 "+Math.round(m.completed/m.total*100)+"%";
      if(m.type==="results")renderResults(m);
      if(m.type==="csv"){const url=URL.createObjectURL(m.blob),a=node("a");a.href=url;a.download="HIRA_code_search.csv";a.click();setTimeout(()=>URL.revokeObjectURL(url),2000);const b=$("exportResults");if(b){b.disabled=false;b.textContent="검색 결과 CSV";}}
      if(m.type==="error"){$("status").textContent="검색 오류";hint(m.message+" 다시 검색해 주세요.");}};
    worker.onerror=()=>{hint("검색 프로그램을 시작할 수 없습니다. 페이지를 새로 고쳐 주세요.");$("status").textContent="검색 오류";};
    worker.postMessage({type:"init",meta});
    if($("board").open)showBoard();
    $("q").value=p.get("q")||p.get("code")||"";$("start").value=p.get("from")||"";$("end").value=p.get("to")||"";$("event").value=p.get("event")||"";autoOpen=p.get("code")||"";
    if([...p].length)run(false);else{$("status").textContent="검색 대기";hint("코드나 명칭을 입력하거나 기간과 이력 구분을 선택하세요.");}
  }catch(e){$("status").textContent="자료 로드 오류";hint(e.message);}
}
init();
