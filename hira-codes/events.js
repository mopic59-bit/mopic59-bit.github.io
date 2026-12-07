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
