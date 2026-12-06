"use strict";
function matchesLabel(choice, label) {
  if (!choice) return true;
  if (choice === "@add") return /목록 추가|재수록|등재일 명시|최초등재일|신설|신규/.test(label);
  if (choice === "@change") return /변경|정정/.test(label);
  if (choice === "@remove") return !label.includes("예정") && /제외|삭제|중지|종료|정지/.test(label);
  if (choice === "@planned") return label.includes("예정");
  return choice === label;
}
