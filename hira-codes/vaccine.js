"use strict";
// 예방접종 백신: 의약품 표준코드(비급여 포함)와 질병관리청 접종일정·최소 접종간격을 연결합니다.
// 약제급여목록에는 예방 목적 백신이 거의 없어서 별도 자료(data/vaccines.json)로 검색합니다.
const Vaccine = (() => {
  let data = null, loading = null;
  const norm = s => String(s ?? "").normalize("NFKC").toLocaleLowerCase().replace(/[\s·ㆍ_\-.,()[\]]+/g, "");
  const el = (tag, text, cls) => { const n = document.createElement(tag); if (text !== undefined) n.textContent = text; if (cls) n.className = cls; return n; };
  const btn = (text, fn, cls) => { const b = el("button", text, cls); b.type = "button"; b.onclick = fn; return b; };
  const ext = (text, url) => { const a = el("a", text); a.href = url; a.target = "_blank"; a.rel = "noopener"; return a; };
  const P = {rep: 0, name: 1, co: 2, spec: 3, item: 4, appr: 5, cancel: 6, atc: 7, gn: 8, pc: 9, std: 10, groups: 11, market: 12};
  const BROAD = new Set(["백신", "예방접종", "vaccine", "vaccines", "접종", "j07"]);

  async function load() {
    if (data) return data;
    if (!loading) loading = fetch("data/vaccines.json", {cache: "no-cache"}).then(r => { if (!r.ok) throw new Error("백신 자료를 받을 수 없습니다 (" + r.status + ")."); return r.json(); })
      .then(d => {
        for (const p of d.products) {
          const gs = p[P.groups].map(k => d.groups[k]).filter(Boolean);
          p.hay = norm([p[P.rep], p[P.name], p[P.co], p[P.item], p[P.atc], p[P.gn], p[P.pc], ...p[P.std], p[P.market]?.[0] || "",
            ...gs.flatMap(g => [g.name, g.abbr])].join("|"));
        }
        return data = d;
      });
    return loading;
  }

  function find(text) {
    const terms = text.trim().split(/\s+/).map(norm).filter(Boolean);
    if (!terms.length) return [];
    const broad = terms.every(t => BROAD.has(t));
    const rows = data.products.filter(p => broad || terms.every(t => p.hay.includes(t)));
    const exact = p => terms.length === 1 && [p[P.rep], p[P.item], p[P.pc], ...p[P.std]].some(c => norm(c) === terms[0]);
    return rows.map(p => [p, exact(p) ? 0 : p[P.cancel] ? 3 : p[P.market] ? 1 : 2]).sort((a, b) => a[1] - b[1]).map(x => x[0]);
  }

  function state(p) {
    if (p[P.cancel]) return ["취소 " + p[P.cancel], "pill-ended"];
    if (p[P.market]) return [(p[P.market][1] === "국가" ? "국가예방접종 유통" : "기타 예방접종 유통"), "pill-listed"];
    return ["표준코드 수록", "pill-absent"];
  }

  function row(p) {
    const b = btn("", () => open(p), "vrow");
    const code = el("span", undefined, "vcode"); code.append(el("b", p[P.rep]), el("small", "품목 " + p[P.item]));
    const name = el("span", undefined, "vname");
    const [label, cls] = state(p);
    const top = el("span", undefined, "mtop"); top.append(el("span", label, "pill " + cls), el("strong", p[P.name]));
    name.append(top, el("small", [p[P.co], p[P.spec], p[P.atc]].filter(Boolean).join(" · "), "msub"));
    const tags = el("span", undefined, "vtags");
    for (const k of p[P.groups]) { const g = data.groups[k]; if (g) tags.append(el("span", g.abbr || g.name, "vtag")); }
    b.append(code, name, tags);
    return b;
  }

  // 검색 결과 위에 붙는 백신 블록. full=true면 백신 분류 단독 검색.
  async function render(q, box, full) {
    box.replaceChildren();
    if (!full && !q.text) return 0;
    try { await load(); } catch (e) { if (full) box.append(el("p", e.message, "hint")); return 0; }
    if (full && !q.text) { box.append(overview()); return 0; }
    const hits = find(q.text);
    if (!hits.length) { if (full) box.append(el("p", "해당하는 백신이 없습니다. 제품명, 업체명, 대표코드(880…), 감염병 이름이나 DTaP·MMR 같은 약어로 검색해 보세요.", "hint")); return 0; }
    const cap = el("div", undefined, "result-section vsec");
    cap.append(el("strong", "예방접종 백신"), el("span", hits.length.toLocaleString("ko-KR") + "개 · 의약품 표준코드(비급여 포함, " + dateText(data.asof) + ") · 누르면 접종 일정과 최소 간격"));
    box.append(cap);
    let shown = full ? 40 : 5;
    const list = el("div", undefined, "vlist"); box.append(list);
    const more = el("div", undefined, "vmore");
    const draw = () => {
      list.replaceChildren(...hits.slice(0, shown).map(row));
      more.replaceChildren();
      if (hits.length > shown) more.append(full ? btn("더 보기 (" + (hits.length - shown) + "개 남음)", () => { shown += 60; draw(); }, "textbtn")
        : btn("백신 " + hits.length + "개 모두 보기", () => window.searchVaccines?.(q.text), "textbtn"));
    };
    draw(); box.append(more);
    return hits.length;
  }

  function dateText(s) { return /^\d{8}$/.test(s) ? s.slice(0, 4) + "." + s.slice(4, 6) + "." + s.slice(6) : s; }

  // 검색어 없이 백신 분류를 고르면: 표준예방접종일정표(2026)를 감염병별로
  function overview() {
    const wrap = el("div", undefined, "vover");
    wrap.append(el("h3", "어린이 표준예방접종일정표(2026) · 감염병을 누르면 해당 백신과 최소 접종간격"));
    const t = el("table", undefined, "vsched"), head = t.insertRow();
    head.append(el("th", "감염병"), ...data.ages.map(a => el("th", a)));
    const order = ["bcg", "hepb", "dtap", "ipv", "hib", "pcv", "ppsv23", "rota", "mmr", "var", "hepa", "je_inact", "je_live", "hpv", "flu"];
    for (const k of order) {
      const g = data.groups[k], tr = t.insertRow(), th = el("th");
      th.append(btn(g.name + (g.abbr ? " (" + g.abbr + ")" : ""), () => window.searchVaccines?.(g.abbr || g.name), "textbtn"));
      tr.append(th);
      const cells = Object.fromEntries(g.child);
      for (const a of data.ages) tr.append(el("td", cells[a] || "", cells[a] ? "on" : ""));
    }
    const sc = el("div", undefined, "vscroll"); sc.append(t); wrap.append(sc);
    const extra = el("p", undefined, "vnote");
    extra.append("고위험군·기타 접종: ");
    for (const k of ["typhoid", "hfrs", "tdap", "td", "zoster", "mening", "covid", "rsv"]) { const g = data.groups[k]; extra.append(btn(g.name, () => window.searchVaccines?.(g.abbr || g.name), "textbtn")); }
    wrap.append(extra, sources(["child", "kd", "market"]));
    return wrap;
  }

  function sources(keys) {
    const p = el("p", undefined, "vsrc"); p.append("출처 ");
    keys.forEach((k, i) => { const s = data.sources[k]; if (i) p.append(" · "); p.append(ext(s.title, s.url)); });
    return p;
  }

  function groupView(k) {
    const g = data.groups[k], sec = el("section", undefined, "vgroup");
    sec.append(el("h3", g.name + (g.abbr ? " · " + g.abbr : "")));
    if (g.nip) sec.append(el("p", g.nip, "vnip"));
    if (g.child?.length) {
      const chips = el("div", undefined, "vchips");
      chips.append(el("span", "어린이 표준일정", "vlab"));
      for (const [age, dose] of g.child) { const c = el("span", undefined, "vchip"); c.append(el("b", age), el("small", dose)); chips.append(c); }
      sec.append(chips);
    }
    if (g.intervals?.length) {
      const t = el("table", undefined, "vint"), h = t.insertRow();
      ["접종차수", "권장 시기", "최소 연령", "다음 접종 간격", "최소 간격"].forEach(x => h.append(el("th", x)));
      for (const r of g.intervals) { const tr = t.insertRow(); r.forEach(x => tr.append(el("td", x || "–"))); }
      sec.append(t);
    }
    if (g.notes?.length) { const ul = el("ul", undefined, "vnotes"); g.notes.forEach(n => ul.append(el("li", n))); sec.append(ul); }
    const dl = el("dl", undefined, "vadult");
    for (const [label, v] of [["성인(2018 안내서)", g.adult], ["성인 위험군", g.adultRisk], ["금기", g.contra]]) if (v) { const d = el("div"); d.append(el("dt", label), el("dd", v)); dl.append(d); }
    if (dl.children.length) sec.append(dl);
    sec.append(btn("이 감염병 백신 모두 보기", () => window.searchVaccines?.(g.abbr || g.name), "textbtn"));
    return sec;
  }

  function open(p) {
    const d = document.getElementById("vaccineDlg");
    document.getElementById("vName").textContent = p[P.name];
    document.getElementById("vCode").textContent = p[P.rep];
    const body = document.getElementById("vBody"); body.replaceChildren();
    const [label, cls] = state(p);
    const card = el("div", undefined, "status-card"), top = el("div", undefined, "status-top");
    top.append(el("span", label, "pill " + cls), el("small", p[P.market] ? "예방접종도우미 국내 유통 백신 현황(2025.12) · " + p[P.market][0] : "건강보험 약제급여목록 대상이 아닌 백신은 대부분 비급여입니다"));
    card.append(top);
    const grid = el("dl", undefined, "status-grid");
    const f = [["업체명", p[P.co]], ["규격", p[P.spec]], ["품목기준코드", p[P.item]], ["품목허가일자", p[P.appr]], ["ATC", p[P.atc]], ["일반명코드", p[P.gn]], ["제품코드(보험)", p[P.pc]], ["취소일자", p[P.cancel]]];
    for (const [k, v] of f) if (v) { const c = el("div"); c.append(el("dt", k), el("dd", v)); grid.append(c); }
    card.append(grid);
    if (p[P.std].length) card.append(el("p", "포장 단위 표준코드 " + p[P.std].join(", "), "status-source"));
    const links = el("p", undefined, "status-source");
    links.append(ext("의약품안전나라 제품 정보", "https://nedrug.mfds.go.kr/pbp/CCBBB01/getItemDetail?itemSeq=" + encodeURIComponent(p[P.item])), " · ",
      ext("국내 예방접종 백신 현황", data.sources.market.url));
    if (p[P.pc]) links.append(" · ", btn("급여 약제 이력에서 보기", () => { d.close(); window.searchFor?.(p[P.pc], "약제"); }, "textbtn"));
    card.append(links);
    body.append(card);
    for (const k of p[P.groups]) if (data.groups[k] && (data.groups[k].child?.length || data.groups[k].intervals?.length || data.groups[k].adult || data.groups[k].nip)) body.append(groupView(k));
    if (p[P.groups].length > 1) card.after(el("p", "혼합백신: 구성 백신 중 가장 높은 최소 접종연령과 가장 긴 최소 접종간격을 따릅니다.", "vnip"));
    body.append(sources(["child", "interval", "adult", "kd"]));
    if (!d.open) d.showModal();
    d.scrollTop = 0;
  }

  return {render, load};
})();
