"use strict";
function matchesLabel(choice, label) {
  if (!choice) return true;
  if (choice === "@add") return /목록 추가|재수록|등재일 명시|최초등재일|신설|신규/.test(label);
  if (choice === "@change") return /변경|정정/.test(label);
  if (choice === "@remove") return !label.includes("예정") && /제외|삭제|중지|종료|정지/.test(label);
  if (choice === "@planned") return label.includes("예정");
  return choice === label;
}

const DRUG_LIST_ROWS = new Set(["최초 관측","목록 추가","목록 변경","재수록","등재일 명시","비고 확인"]);
const DRUG_NEW_NOTICE = new Set(["고시 신설","한시급여 신설","최초등재일 명시","등재일 명시"]);
function drugRecordDates(records, today) {
  const past = records.filter(([day,label]) => day <= today && !label.includes("예정"));
  const known = past.filter(([,label]) => DRUG_LIST_ROWS.has(label) || DRUG_NEW_NOTICE.has(label) || label === "급여 지속 고시");
  const first = known.reduce((day,[at]) => !day || at < day ? at : day, "");
  const same = known.filter(([day]) => day === first);
  const earlier = past.some(([day]) => day < first);
  const formal = !earlier && same.some(([,label]) => DRUG_NEW_NOTICE.has(label));
  const changes = past.filter(([day,label]) => /변경|정정|제외|삭제|급여중지|비고 확인/.test(label) ||
    (day !== first && /재수록|목록 추가|고시 신설|등재일 명시/.test(label)));
  return {first, formal, latest:changes.reduce((last,[day]) => day > last ? day : last, "")};
}
function koreaDay() {
  return new Date(Date.now() + 9 * 3600000).toISOString().slice(0,10);
}

function scheduleLabel(label) {
  if (/예정/.test(label)) return "planned";
  if (/종료 목록 수록|중지·삭제 목록 수록|동일자 원문 수록/.test(label)) return "reference";
  if (/삭제|종료|중지|정지|제외/.test(label)) return "end";
  if (/최초등재일|신설|신규/.test(label)) return "start";
  if (/변경|정정/.test(label)) return "change";
  return "observed";
}

// The compact search index carries labels and dates, not the underlying field values.
function scheduleDates(records,today) {
  let first="",latest="";
  for(const [day,label] of records){
    const type=scheduleLabel(label);
    if(day>today||type==="planned")continue;
    if(type!=="end"&&type!=="reference"&&(!first||day<first))first=day;
  }
  for(const [day,label] of records){
    const type=scheduleLabel(label);
    if(day<=today && day>latest && (type==="change"||type==="end"||(type==="start" && day!==first)))latest=day;
  }
  return {first,latest};
}

// ----- 화면 표시용 공통 규칙 -----
// 원문 이력 구분(분류마다 15~17종)을 몇 가지 변화 유형으로 묶습니다. 원문 구분은 그대로 함께 표시합니다.
function unifiedLabel(label) {
  if (/예정/.test(label)) return "시행 예정";
  if (label === "현행 목록 제외 확인") return "현행 목록에 없음";
  if (/재수록|재등재|현행 목록 수록 확인/.test(label)) return "재등재";
  if (scheduleLabel(label) === "end") return "삭제·중지";
  if (/신설|신규|목록 추가|최초등재일|등재일 명시/.test(label)) return "신설";
  if (/금액|단가|약가/.test(label) && /변경|인하|인상|조정/.test(label)) return "금액 변경";
  if (/품명|명칭|성분|업체/.test(label) && /변경|정정/.test(label)) return "명칭·내용 변경";
  if (/변경|정정|대비표/.test(label)) return "변경";
  return "수록 확인";
}

// records: [[날짜, 원문 구분], ...]. 기준일(day) 시점의 상태를 돌려줍니다.
function codeStatus(records, day) {
  let first = "", last = "", lastLabels = [], planned = null;
  for (const [d, label] of records) {
    if (d > day || /예정/.test(label)) {
      if (label === "현행 목록 제외 확인") continue;
      if (d >= day && (!planned || d < planned[0])) planned = [d, label];
      continue;
    }
    const type = scheduleLabel(label);
    if (type !== "end" && type !== "reference" && label !== "현행 목록 제외 확인" && (!first || d < first)) first = d;
    if (d > last) { last = d; lastLabels = [label]; }
    else if (d === last) lastLabels.push(label);
  }
  let state = "none";
  if (last) {
    if (lastLabels.includes("현행 목록 제외 확인")) state = "absent";
    else if (lastLabels.some(l => scheduleLabel(l) === "end") && !lastLabels.some(l => /재수록|재등재|현행 목록 수록 확인/.test(l))) state = "ended";
    else state = first ? "listed" : "ended";
  }
  return {state, first, since: last, planned};
}
const STATUS_TEXT = {listed: "현재 수록", ended: "삭제·중지", absent: "현행 목록에 없음", none: "시행 전"};

// 급여 목록에 있던 기간: [[시작일, 끝난 날 또는 "", 끝난 방식("end"|"absent"|"")], ...]
// '현행 목록 제외 확인'은 실제 삭제일을 모르므로 마지막 수록 기록에서 끝난 것으로 그립니다.
function listedSpans(records) {
  const sorted = [...records].sort((a, b) => a[0].localeCompare(b[0]));
  const spans = [];
  let open = null, lastSeen = "";
  for (const [day, label] of sorted) {
    if (/예정/.test(label)) continue;
    if (label === "현행 목록 제외 확인") {
      if (open) { open[1] = lastSeen || day; open[2] = "absent"; spans.push(open); open = null; }
      continue;
    }
    const type = scheduleLabel(label);
    if (type === "reference") continue;
    if (type === "end") {
      if (open) { open[1] = day; open[2] = "end"; spans.push(open); open = null; }
      continue;
    }
    if (!open) open = [day, "", ""];
    lastSeen = day;
  }
  if (open) spans.push(open);
  return spans;
}
function listedDuring(spans, from, to) {
  return spans.some(([s, e]) => (!to || s <= to) && (!from || !e || e >= from));
}
function changeDays(records) {
  const out = new Set();
  for (const [day, label] of records) {
    const u = unifiedLabel(label);
    if (u === "금액 변경" || u === "명칭·내용 변경" || u === "변경") out.add(day);
  }
  return [...out].sort();
}
