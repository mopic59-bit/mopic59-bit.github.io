// Homepage: today's update, latest news, my recent publications and clinical tool update dates.
(function () {
  function lang() { return window.labI18n && window.labI18n.language === 'en' ? 'en' : 'ko'; }
  function el(tag, cls, text) { var n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; }
  function pick(r, k) { return lang() === 'en' ? (r[k + 'En'] || r[k]) : (r[k] || r[k + 'En']); }
  function safe(u) { return /^https:\/\//.test(u || '') ? u : ''; }
  function link(text, href) { var a = el(href ? 'a' : 'span', '', text); if (href) { a.href = href; if (/^https:/.test(href)) { a.target = '_blank'; a.rel = 'noopener noreferrer'; } } return a; }
  function dot(d) { return d ? d.slice(5).replace('-', '.') : ''; }

  function today() {
    var lib = window.researchLibrary; if (!lib) return;
    var papers = (lib.papers || []).filter(function (p) { return p.addedOn; });
    var news = lib.news || [];
    var day = papers.map(function (p) { return p.addedOn; }).concat(news.map(function (n) { return n.addedOn || n.date; })).filter(Boolean).sort().pop();
    if (!day) return;
    var P = papers.filter(function (p) { return p.addedOn === day; });
    var N = news.filter(function (n) { return (n.addedOn || n.date) === day; });
    document.getElementById('today-date').textContent = day.replace(/-/g, '.');
    document.getElementById('today-papers').textContent = P.length;
    document.getElementById('today-news').textContent = N.length;
    var list = document.getElementById('today-list'); list.replaceChildren();
    var nn = Math.min(N.length, 2);
    P.slice(0, 6 - nn).forEach(function (p) {
      var li = el('li'); li.appendChild(link(pick(p, 'title'), safe(p.pubmedUrl) || safe(p.url)));
      li.appendChild(el('small', '', ' · ' + (pick(p, 'journal') || ''))); list.appendChild(li);
    });
    N.slice(0, 6 - Math.min(P.length, 6 - nn)).forEach(function (n) {
      var li = el('li'); li.appendChild(link('[' + (pick(n, 'publisher') || '') + '] ' + pick(n, 'title'), safe(n.url))); list.appendChild(li);
    });
    if (!list.children.length) list.appendChild(el('li', '', lang() === 'en' ? 'No items yet today.' : '오늘 추가된 항목이 없습니다.'));
    var newsList = document.getElementById('home-news'); newsList.replaceChildren();
    news.slice().sort(function (a, b) { return (b.date || '').localeCompare(a.date || ''); }).slice(0, 4).forEach(function (n) {
      var li = el('li'); var t = el('time', '', dot(n.date)); t.dateTime = n.date || ''; li.appendChild(t);
      var d = el('div'); d.appendChild(link(pick(n, 'title'), safe(n.url))); d.appendChild(el('small', '', ' · ' + (pick(n, 'publisher') || ''))); li.appendChild(d); newsList.appendChild(li);
    });
  }
  // Same source and order as personal.html (orcid-live.js): ORCID record, then publisher-only papers from papers.js.
  var ORCID = '0000-0001-6822-1051', orcidKey = 'orcid-' + ORCID, orcidPapers = null;
  try { var c = JSON.parse(localStorage.getItem(orcidKey)); if (c && Array.isArray(c.papers)) orcidPapers = c.papers; } catch (e) {}
  function dateKey(p) { var s = (p.date || String(p.year || 0)).split('-'); return Number(s[0] || 0) * 10000 + Number(s[1] || 0) * 100 + Number(s[2] || 0); }
  function myPapers() {
    var base = typeof publications === 'undefined' ? [] : publications;
    if (!orcidPapers) return base.slice();
    var dois = {}; orcidPapers.forEach(function (p) { if (p.doi) dois[p.doi.toLowerCase()] = 1; });
    return orcidPapers.concat(base.filter(function (p) { return p.publisher && p.doi && !dois[p.doi.toLowerCase()]; }));
  }
  function loadOrcid() {
    fetch('https://pub.orcid.org/v3.0/' + ORCID + '/works', { headers: { Accept: 'application/json' }, cache: 'no-store' }).then(function (r) { return r.ok ? r.json() : null; }).then(function (data) {
      if (!data || !Array.isArray(data.group)) return;
      var old = orcidPapers || [];
      orcidPapers = data.group.map(function (g) {
        var s = g['work-summary'].slice().sort(function (a, b) { return Number(b['display-index']) - Number(a['display-index']); })[0];
        var d = s['publication-date'] || {}, parts = ['year', 'month', 'day'].map(function (k) { return (d[k] && d[k].value) || ''; });
        var ids = (g['external-ids'] && g['external-ids']['external-id']) || [];
        var doi = (ids.filter(function (i) { return i['external-id-type'] === 'doi'; })[0] || {})['external-id-value'] || '';
        var prev = old.filter(function (p) { return p.putCode === s['put-code'] || (doi && (p.doi || '').toLowerCase() === doi.toLowerCase()); })[0];
        return { year: Number(parts[0]), date: parts.filter(Boolean).map(function (x) { return x.padStart(2, '0'); }).join('-'), title: s.title.title.value, authors: (prev && prev.authors) || '', journal: (s['journal-title'] && s['journal-title'].value) || '', doi: doi, putCode: s['put-code'], type: s.type };
      });
      mine();
    }).catch(function () {});
  }
  function mine() {
    var list = document.getElementById('home-mine'); if (!list) return;
    list.replaceChildren();
    myPapers().sort(function (a, b) { return dateKey(b) - dateKey(a) || (a.title || '').localeCompare(b.title || ''); }).slice(0, 4).forEach(function (p) {
      var li = el('li'); li.appendChild(el('time', '', String(p.year || '')));
      var d = el('div'); var doi = p.doi ? 'https://doi.org/' + p.doi : '';
      d.appendChild(link(p.title, safe(doi) || safe(p.publisher))); d.appendChild(el('small', '', ' · ' + (p.journal || '').split(/\s\d/)[0])); li.appendChild(d); list.appendChild(li);
    });
  }
  function statuses() {
    function set(k, ko, en) { var n = document.querySelector('[data-tool-status="' + k + '"]'); if (n) { n.dataset.ko = ko; n.dataset.en = en; n.textContent = lang() === 'en' ? en : ko; } }
    fetch('/clinical-tools/coverage/revision/latest-check.json', { cache: 'no-store' }).then(function (r) { return r.ok ? r.json() : null; }).then(function (d) {
      if (!d || !d.checkedAt) return; var day = d.checkedAt.slice(0, 10).replace(/-/g, '.');
      set('coverage', '확인 ' + day + (d.applied ? ' · 제' + d.applied + '호 반영' : ''), 'Checked ' + day + (d.applied ? ' · notice ' + d.applied : ''));
    }).catch(function () {});
    fetch('/clinical-tools/regimens/state.json', { cache: 'no-store' }).then(function (r) { return r.ok ? r.json() : null; }).then(function (d) {
      var v = d && d.versions && d.versions[0]; if (!v || !v.time) return; var day = v.time.slice(0, 10).replace(/-/g, '.');
      set('regimens', '최근 반영 ' + day, 'Last updated ' + day);
    }).catch(function () {});
  }
  function relang() { document.querySelectorAll('[data-tool-status]').forEach(function (n) { if (n.dataset.ko) n.textContent = lang() === 'en' ? n.dataset.en : n.dataset.ko; }); today(); mine(); }
  function start() { today(); mine(); statuses(); loadOrcid(); }
  window.addEventListener('lab-language-change', relang);
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
})();
