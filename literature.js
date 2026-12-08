/* Latest literature page: three views (by date, by topic, list) over window.researchLibrary.papers. */
(function () {
  'use strict';

  var L = {
    ko: {
      date: '날짜별', topic: '주제별', list: '목록', views: '보기 방식',
      search: '제목·저널·저자·요약·태그 검색', allYears: '모든 연도', year: '{y}년', allTypes: '모든 연구유형',
      sortAdded: '게시일순', sortPub: '출판일순', allTags: '모든 태그', hideTags: '태그 접기',
      count: '{total}편 중 {n}편', reset: '필터 초기화', empty: '조건에 맞는 논문이 없습니다. 검색어나 태그를 바꿔 보세요.',
      today: '최근 추가', papers: '{n}편', moreDay: '이날 {n}편 더 보기 ↓', expand: '펼치기 ▾', collapse: '접기 ▴',
      others: '{t} 외 {n}편', moreDays: '이전 날짜 더 보기', undated: '게시일 미기록',
      summary: '요약 ▾', close: '접기 ▴', recent: '최근 5일 +{n}', newBadge: 'NEW', seeAll: '{g} 전체 보기 →', back: '← 주제 보드로',
      th: ['게시일', '제목', '저널', '연구유형', '태그'], moreRows: '{n}편 더 보기', etAl: ' 외', untitled: '제목 미등록',
      noSummary: '요약을 준비 중입니다.', trial: '등록 정보 ↗', groupYear: '{y}년 출판'
    },
    en: {
      date: 'By date', topic: 'By topic', list: 'List', views: 'View',
      search: 'Search titles, journals, authors, summaries or tags', allYears: 'All years', year: '{y}', allTypes: 'All study types',
      sortAdded: 'Date added', sortPub: 'Publication date', allTags: 'All tags', hideTags: 'Hide tags',
      count: '{n} of {total} papers', reset: 'Reset filters', empty: 'No papers match. Try another search term or tag.',
      today: 'Latest', papers: '{n} papers', moreDay: 'Show {n} more from this day ↓', expand: 'Expand ▾', collapse: 'Collapse ▴',
      others: '{t} and {n} more', moreDays: 'Show earlier dates', undated: 'Added date unrecorded',
      summary: 'Summary ▾', close: 'Close ▴', recent: 'Last 5 days +{n}', newBadge: 'NEW', seeAll: 'All {g} →', back: '← Back to topic board',
      th: ['Added', 'Title', 'Journal', 'Study type', 'Tags'], moreRows: 'Show {n} more', etAl: ' et al.', untitled: 'Untitled',
      noSummary: 'Summary pending.', trial: 'Registry ↗', groupYear: 'Published {y}'
    }
  };
  var WD = { ko: ['일요일', '월요일', '화요일', '수요일', '목요일', '금요일', '토요일'], en: ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'] };
  var TYPES = [
    ['clinical-trial', '임상시험 등록', 'Trial registration'], ['meta-analysis', '메타분석', 'Meta-analysis'], ['systematic', '체계적 고찰', 'Systematic review'],
    ['guideline', '진료지침', 'Guideline'], ['consensus', '전문가 합의', 'Consensus'], ['randomi', '무작위 시험', 'Randomized trial'],
    ['phase', '전향 임상시험', 'Prospective trial'], ['trial', '전향 임상시험', 'Prospective trial'], ['prospective', '전향 코호트', 'Prospective cohort'],
    ['registry', '등록 코호트', 'Registry cohort'], ['population', '인구 기반', 'Population-based'], ['retrospective', '후향 코호트', 'Retrospective cohort'],
    ['cohort', '코호트', 'Cohort'], ['case', '증례', 'Case report/series'], ['survey', '설문', 'Survey'], ['cross-sectional', '단면 연구', 'Cross-sectional'],
    ['model', '모델링', 'Modeling'], ['review', '종설', 'Review'], ['genetic', '유전체', 'Genomic'], ['genom', '유전체', 'Genomic'],
    ['single-cell', '기초·전임상', 'Preclinical'], ['preclinical', '기초·전임상', 'Preclinical'], ['experimental', '기초·전임상', 'Preclinical'],
    ['in vitro', '기초·전임상', 'Preclinical'], ['mouse', '기초·전임상', 'Preclinical'], ['qualitative', '질적 연구', 'Qualitative']
  ];
  var GROUPS = [
    ['leukemia', '급성백혈병', 'Acute leukemia', ['ALL', 'AML', 'MPAL', 'KMT2A', 'blinatumomab', 'MRD', 'infant', 'ALAL', 'APL', 'AMKL', 'methotrexate', 'asparaginase', 'inotuzumab', 'Ph-like', 'Down syndrome', 'leukemia', 'JMML', 'CML', 'MDS']],
    ['lymphoma', '림프종', 'Lymphoma', ['림프종', 'Hodgkin lymphoma', 'Burkitt lymphoma', 'ALCL', 'lymphoma', 'PTLD']],
    ['solid', '고형암·뇌종양', 'Solid & brain tumors', ['신경모세포종', 'neuroblastoma', '뇌종양', 'Brain tumors', 'medulloblastoma', 'pLGG', 'ATRT', 'rhabdoid tumor', 'sarcoma', 'osteosarcoma', 'rhabdomyosarcoma', 'Ewing sarcoma', '기타 고형암', 'solid tumors', 'Wilms tumor', 'germ cell tumor', 'retinoblastoma', 'hepatoblastoma', 'MIBG', 'radiotherapy']],
    ['transplant', '이식·세포치료', 'Transplant & cell therapy', ['HSCT', '조혈모세포이식', 'PTCy', 'GVHD', 'CAR-T', 'CAR-NK', 'cord blood', 'NK cells']],
    ['benign', '비악성 혈액·혈전', 'Benign hematology & thrombosis', ['비악성 혈액질환', 'HLH', 'LCH', 'histiocytosis', 'aplastic anemia', 'bone marrow failure', 'haemophilia', 'hemophilia', 'von Willebrand disease', 'desmopressin', 'thrombosis', 'anticoagulation', 'bleeding', 'AIHA', 'ITP', 'ALPS', 'pyruvate kinase deficiency', 'sickle cell disease', 'thalassemia']],
    ['supportive', '지지요법·후기합병증', 'Supportive care & survivorship', ['지지요법', 'late effects', 'survivorship', 'palliative care', 'infection', 'antifungal prophylaxis', 'antibiotic prophylaxis', 'bloodstream infection', 'neurotoxicity', 'fertility preservation', 'AYA', 'psychosocial', 'nutrition']],
    ['other', '기타·공통', 'Other & cross-cutting', []]
  ];
  var HIDE_TAGS = ['소아혈액종양'];

  function lang() { return window.labI18n && window.labI18n.language === 'en' ? 'en' : 'ko'; }
  function t(k, v) { var s = L[lang()][k]; if (typeof s !== 'string') return s; return s.replace(/\{(\w+)\}/g, function (m, n) { return v && v[n] !== undefined ? v[n] : m; }); }
  function val(x) { return typeof x === 'string' || typeof x === 'number' ? String(x).trim() : ''; }
  function vdate(x) { x = val(x); return /^\d{4}-\d{2}-\d{2}$/.test(x) ? x : ''; }
  function loc(p, k) { return lang() === 'en' ? (p[k + 'En'] || p[k]) : (p[k] || p[k + 'En']); }
  function hasKo(s) { return /[가-힣]/.test(s || ''); }
  function el(tag, cls, text) { var n = document.createElement(tag); if (cls) n.className = cls; if (text !== undefined) n.textContent = text; return n; }
  function safe(u) { try { var x = new URL(val(u)); return (x.protocol === 'https:' || x.protocol === 'http:') && !x.username ? x.href : ''; } catch (e) { return ''; } }
  function doiUrl(d) { d = val(d).replace(/^https?:\/\/(?:dx\.)?doi\.org\//i, '').replace(/^doi:\s*/i, ''); return /^10\.\d{4,9}\/\S+$/i.test(d) ? safe('https://doi.org/' + d.split('/').map(encodeURIComponent).join('/')) : ''; }
  function link(text, href, cls) { var u = safe(href); if (!u) return el('span', cls || '', text); var a = el('a', cls || '', text); a.href = u; a.target = '_blank'; a.rel = 'noopener noreferrer'; return a; }
  function md(d) { return d ? d.slice(5).replace('-', '.') : '—'; }
  function wd(d) { return WD[lang()][new Date(d + 'T00:00:00Z').getUTCDay()]; }

  function studyType(p) {
    if (p.recordType === 'clinical-trial') return TYPES[0];
    var s = (p.studyType + ' ' + p.articleType).toLowerCase();
    for (var i = 1; i < TYPES.length; i++) if (s.indexOf(TYPES[i][0]) >= 0) return TYPES[i];
    return ['other', '기타 연구', 'Other study'];
  }
  function typeLabel(p) { var x = studyType(p); return lang() === 'en' ? x[2] : x[1]; }
  function groupOf(p) {
    for (var i = 0; i < GROUPS.length - 1; i++) for (var j = 0; j < p.tags.length; j++) if (GROUPS[i][3].indexOf(p.tags[j]) >= 0) return GROUPS[i][0];
    return 'other';
  }
  function groupName(id) { for (var i = 0; i < GROUPS.length; i++) if (GROUPS[i][0] === id) return lang() === 'en' ? GROUPS[i][2] : GROUPS[i][1]; return id; }
  function shownTags(p, n) { return p.tags.filter(function (x) { return HIDE_TAGS.indexOf(x) < 0 && !/^ALL Hub/.test(x); }).slice(0, n || 99); }
  function gist(p) {
    var s = loc(p, 'summary') || '';
    var m = lang() === 'en' ? s.match(/^(.+?\.)(\s|$)/) : s.match(/^(.+?[다요]\.)(\s|$)/);
    return m ? m[1] : s;
  }
  function firstAuthor(p) { var a = loc(p, 'authors') || ''; a = a.split(',')[0].replace(/\s*(외|et al\.?)\s*$/, '').trim(); return a ? a + t('etAl') : ''; }

  function start() {
    var root = document.getElementById('lit-app');
    if (!root) return;
    var lib = window.researchLibrary || {};
    var papers = (Array.isArray(lib.papers) ? lib.papers : []).filter(function (r) { return r && typeof r === 'object'; }).map(function (r, i) {
      var date = vdate(r.date) || vdate(r.issueDate);
      var p = {
        id: val(r.id) || 'paper-' + i, recordType: val(r.recordType),
        title: val(r.title), titleEn: val(r.titleEn), titleKo: val(r.titleKo),
        authors: Array.isArray(r.authors) ? r.authors.join(', ') : val(r.authors), authorsEn: Array.isArray(r.authorsEn) ? r.authorsEn.join(', ') : val(r.authorsEn),
        journal: val(r.journal), journalEn: val(r.journalEn), summary: val(r.summary), summaryEn: val(r.summaryEn),
        studyType: val(r.studyType), articleType: val(r.articleType),
        addedOn: vdate(r.addedOn), date: date, year: val(r.year) || date.slice(0, 4),
        doi: val(r.doi), url: safe(r.url), pubmed: safe(r.pubmedUrl), tags: Array.isArray(r.tags) ? r.tags.map(val).filter(Boolean) : []
      };
      if (p.titleKo) p.title = p.titleKo;
      if (!hasKo(p.title) && !p.titleEn) p.titleEn = p.title;
      p.group = groupOf(p);
      p.hay = [p.title, p.titleEn, p.authors, p.authorsEn, p.journal, p.summary, p.summaryEn, p.doi, p.tags.join(' '), p.studyType].join(' ').toLowerCase();
      return p;
    });
    var byAdded = function (a, b) { return (b.addedOn || '0').localeCompare(a.addedOn || '0') || (b.date || b.year).localeCompare(a.date || a.year); };
    var byPub = function (a, b) { return (b.date || b.year).localeCompare(a.date || a.year); };
    papers.sort(byAdded);
    var days = []; papers.forEach(function (p) { if (p.addedOn && days.indexOf(p.addedOn) < 0) days.push(p.addedOn); });
    var latest = days[0] || '', recentDays = days.slice(0, 5);
    var tagCount = {}; papers.forEach(function (p) { shownTags(p).forEach(function (x) { tagCount[x] = (tagCount[x] || 0) + 1; }); });
    var allTags = Object.keys(tagCount).sort(function (a, b) { return tagCount[b] - tagCount[a] || a.localeCompare(b); });
    var quickTags = allTags.slice(0, 8);
    var years = []; papers.forEach(function (p) { if (p.year && years.indexOf(p.year) < 0) years.push(p.year); }); years.sort().reverse();
    var typeIds = []; papers.forEach(function (p) { var x = studyType(p); if (!typeIds.some(function (y) { return y[1] === x[1]; })) typeIds.push(x); });

    var S = { view: 'date', q: '', tag: '', year: '', type: '', sort: 'added', group: '', added: '', tagsOpen: false, days: 10, rows: 60, open: {}, dayOpen: {} };
    try { var saved = localStorage.getItem('lit-view'); if (['date', 'topic', 'list'].indexOf(saved) >= 0) S.view = saved; } catch (e) {}
    readUrl();

    // ---------- static frame ----------
    var viewBar = document.getElementById('lit-views');
    var bar = el('div', 'lit-bar');
    var row1 = el('div', 'lit-row');
    var search = el('input', 'lit-search'); search.type = 'search'; search.id = 'lit-search';
    var yearSel = el('select', 'lit-select'), typeSel = el('select', 'lit-select lit-only-list'), sortSel = el('select', 'lit-select lit-only-list');
    row1.append(search, yearSel, typeSel, sortSel);
    var row2 = el('div', 'lit-chips');
    var tagPanel = el('div', 'lit-alltags'); tagPanel.hidden = true;
    var info = el('div', 'lit-info'); var countNode = el('p', 'lit-count'); countNode.setAttribute('role', 'status'); var resetBtn = el('button', 'lit-reset'); resetBtn.type = 'button';
    info.append(countNode, resetBtn);
    bar.append(row1, row2, tagPanel);
    var out = el('div', 'lit-out');
    root.append(bar, info, out);

    search.addEventListener('input', function () { S.q = search.value; S.days = 10; S.rows = 60; update(); });
    yearSel.addEventListener('change', function () { S.year = yearSel.value; update(); });
    typeSel.addEventListener('change', function () { S.type = typeSel.value; update(); });
    sortSel.addEventListener('change', function () { S.sort = sortSel.value; update(); });
    resetBtn.addEventListener('click', function () { S.q = ''; S.tag = ''; S.year = ''; S.type = ''; S.group = ''; S.added = ''; S.days = 10; S.rows = 60; search.value = ''; update(); });
    window.addEventListener('lab-language-change', function () { renderAll(); });
    window.addEventListener('popstate', function () { readUrl(); search.value = S.q; renderAll(); });
    search.value = S.q;
    renderAll();

    function readUrl() {
      var u = new URL(location.href).searchParams;
      var v = u.get('view'); if (['date', 'topic', 'list'].indexOf(v) >= 0) S.view = v;
      if (u.get('sort') === 'publication') { S.sort = 'publication'; if (!v) S.view = 'list'; }
      S.q = u.get('q') || ''; S.tag = u.get('tag') || ''; S.year = u.get('year') || ''; S.type = u.get('type') || ''; S.group = u.get('group') || ''; S.added = vdate(u.get('added'));
    }
    function writeUrl() {
      try {
        var u = new URL(location.href);
        ['q', 'tag', 'year', 'type', 'group', 'added'].forEach(function (k) { if (S[k]) u.searchParams.set(k, S[k]); else u.searchParams.delete(k); });
        u.searchParams.set('view', S.view);
        if (S.view === 'list' && S.sort === 'publication') u.searchParams.set('sort', 'publication'); else u.searchParams.delete('sort');
        history.replaceState(history.state, '', u.href);
        localStorage.setItem('lit-view', S.view);
      } catch (e) {}
    }
    function update() { writeUrl(); renderControls(); renderOut(); }
    function renderAll() { renderViews(); renderControls(); renderOut(); }

    function renderViews() {
      if (!viewBar) return;
      viewBar.replaceChildren(); viewBar.setAttribute('aria-label', t('views'));
      ['date', 'topic', 'list'].forEach(function (v) {
        var b = el('button', 'lit-view', t(v)); b.type = 'button'; b.setAttribute('aria-pressed', String(S.view === v));
        b.addEventListener('click', function () { S.view = v; S.group = ''; S.days = 10; S.rows = 60; renderViews(); update(); });
        viewBar.appendChild(b);
      });
    }
    function chip(tag, count, extra) {
      var b = el('button', 'lit-chip' + (extra || ''), tag); b.type = 'button'; b.setAttribute('aria-pressed', String(S.tag === tag));
      if (count !== undefined) b.appendChild(el('span', 'n', ' ' + count));
      b.addEventListener('click', function (e) { e.stopPropagation(); S.tag = S.tag === tag ? '' : tag; S.days = 10; S.rows = 60; update(); var top = root.getBoundingClientRect().top + scrollY - 20; if (scrollY > top) scrollTo({ top: top }); });
      return b;
    }
    function renderControls() {
      search.placeholder = t('search'); search.setAttribute('aria-label', t('search'));
      fill(yearSel, [['', t('allYears')]].concat(years.map(function (y) { return [y, t('year', { y: y })]; })), S.year);
      fill(typeSel, [['', t('allTypes')]].concat(typeIds.map(function (x) { return [x[1], lang() === 'en' ? x[2] : x[1]]; })), S.type);
      fill(sortSel, [['added', t('sortAdded')], ['publication', t('sortPub')]], S.sort);
      root.setAttribute('data-view', S.view);
      row2.replaceChildren();
      var q = quickTags.slice(); if (S.tag && q.indexOf(S.tag) < 0) q.unshift(S.tag);
      q.forEach(function (x) { row2.appendChild(chip(x, tagCount[x])); });
      var more = el('button', 'lit-chip lit-more-tags', S.tagsOpen ? t('hideTags') : t('allTags') + ' +'); more.type = 'button'; more.setAttribute('aria-expanded', String(S.tagsOpen));
      more.addEventListener('click', function () { S.tagsOpen = !S.tagsOpen; renderControls(); });
      row2.appendChild(more);
      tagPanel.hidden = !S.tagsOpen;
      if (S.tagsOpen) { tagPanel.replaceChildren(); allTags.forEach(function (x) { tagPanel.appendChild(chip(x, tagCount[x], ' sm')); }); }
      resetBtn.textContent = t('reset');
      resetBtn.hidden = !(S.q || S.tag || S.year || S.type || S.group || S.added);
    }
    function fill(sel, opts, v) { sel.replaceChildren(); opts.forEach(function (o) { var x = el('option', '', o[1]); x.value = o[0]; sel.appendChild(x); }); sel.value = v; }

    function filtered() {
      var q = S.q.trim().toLowerCase();
      return papers.filter(function (p) {
        if (S.tag && p.tags.indexOf(S.tag) < 0) return false;
        if (S.year && p.year !== S.year) return false;
        if (S.added && p.addedOn !== S.added) return false;
        if (S.view === 'list' && S.type && studyType(p)[1] !== S.type) return false;
        if (q && p.hay.indexOf(q) < 0) return false;
        return true;
      });
    }
    function filtering() { return !!(S.q.trim() || S.tag || S.year || S.added || (S.view === 'list' && S.type)); }

    function renderOut() {
      var F = filtered();
      countNode.textContent = t('count', { n: F.length, total: papers.length });
      out.replaceChildren();
      if (!F.length) { out.appendChild(el('p', 'lit-empty', t('empty'))); return; }
      if (S.view === 'topic') renderTopic(F); else if (S.view === 'list') renderList(F); else renderDate(F);
    }

    // ---------- card (date & topic detail) ----------
    function card(p) {
      var open = !!S.open[p.id];
      var a = el('article', 'lit-card' + (open ? ' open' : ''));
      var top = el('div', 'lit-card-top');
      shownTags(p, 2).forEach(function (x) { top.appendChild(chip(x, undefined, ' sm')); });
      top.appendChild(el('span', 'lit-type', typeLabel(p)));
      var tg = el('button', 'lit-toggle', open ? t('close') : t('summary')); tg.type = 'button'; tg.setAttribute('aria-expanded', String(open));
      tg.addEventListener('click', function () { S.open[p.id] = !open; a.replaceWith(card(p)); });
      top.appendChild(tg);
      a.appendChild(top);
      var h = el('h3', 'lit-title'); h.appendChild(link(loc(p, 'title') || t('untitled'), p.url || doiUrl(p.doi))); a.appendChild(h);
      if (open) {
        a.appendChild(el('p', 'lit-sum', loc(p, 'summary') || t('noSummary')));
        if (lang() === 'ko' && p.titleEn && p.titleEn !== p.title) a.appendChild(el('p', 'lit-en', p.titleEn));
      } else a.appendChild(el('p', 'lit-gist', gist(p) || t('noSummary')));
      a.appendChild(meta(p, true));
      return a;
    }
    function meta(p, withJournal) {
      var m = el('p', 'lit-meta');
      var parts = [];
      if (withJournal && loc(p, 'journal')) parts.push(document.createTextNode(loc(p, 'journal')));
      if (firstAuthor(p)) parts.push(document.createTextNode(firstAuthor(p)));
      if (p.pubmed) parts.push(link('PubMed', p.pubmed));
      var d = doiUrl(p.doi); if (d) parts.push(link('DOI', d)); else if (p.url && p.recordType === 'clinical-trial') parts.push(link(t('trial'), p.url));
      parts.forEach(function (x, i) { if (i) m.appendChild(document.createTextNode(' · ')); m.appendChild(x); });
      return m;
    }

    // ---------- date view ----------
    function renderDate(F) {
      var groups = [], idx = {};
      F.forEach(function (p) { var k = p.addedOn || 'none'; if (!(k in idx)) { idx[k] = groups.length; groups.push({ k: k, items: [] }); } groups[idx[k]].items.push(p); });
      var all = filtering();
      var wrap = el('div', 'lit-days');
      groups.slice(0, all ? groups.length : S.days).forEach(function (g, gi) {
        var dl = el('div', 'lit-day-label' + (gi && !all ? ' old' : ''));
        if (g.k === 'none') dl.appendChild(el('b', 'sm', t('undated')));
        else { dl.appendChild(el('b', '', md(g.k))); dl.appendChild(el('span', '', (lang() === 'en' ? wd(g.k) + ' · ' : wd(g.k) + ' · ') + t('papers', { n: g.items.length }))); }
        if (g.k === latest) dl.appendChild(el('em', 'lit-today', t('today')));
        var body = el('div', 'lit-day-body');
        var state = S.dayOpen[g.k];
        var mode = all ? 'all' : state || (gi === 0 ? 'some' : 'closed');
        if (mode === 'closed') {
          var row = el('button', 'lit-folded'); row.type = 'button';
          row.appendChild(el('span', 'tx', t('others', { t: loc(g.items[0], 'title'), n: g.items.length - 1 })));
          row.appendChild(el('span', 'go', t('expand')));
          row.addEventListener('click', function () { S.dayOpen[g.k] = 'all'; renderOut(); });
          body.appendChild(row);
        } else {
          var list = mode === 'some' ? g.items.slice(0, 4) : g.items;
          list.forEach(function (p) { body.appendChild(card(p)); });
          if (mode === 'some' && g.items.length > 4) {
            var mb = el('button', 'lit-link', t('moreDay', { n: g.items.length - 4 })); mb.type = 'button';
            mb.addEventListener('click', function () { S.dayOpen[g.k] = 'all'; renderOut(); }); body.appendChild(mb);
          } else if (!all && gi > 0) {
            var cb = el('button', 'lit-link', t('collapse')); cb.type = 'button';
            cb.addEventListener('click', function () { S.dayOpen[g.k] = 'closed'; renderOut(); }); body.appendChild(cb);
          }
        }
        wrap.append(dl, body);
      });
      out.appendChild(wrap);
      if (!all && groups.length > S.days) {
        var more = el('button', 'lit-link lit-more-days', t('moreDays') + ' (' + (groups.length - S.days) + ')'); more.type = 'button';
        more.addEventListener('click', function () { S.days += 10; renderOut(); }); out.appendChild(more);
      }
    }

    // ---------- topic view ----------
    function renderTopic(F) {
      if (S.group) {
        var back = el('button', 'lit-link lit-back', t('back')); back.type = 'button';
        back.addEventListener('click', function () { S.group = ''; update(); });
        out.appendChild(back);
        out.appendChild(el('h2', 'lit-group-h', groupName(S.group)));
        var list = el('div', 'lit-group-list');
        F.filter(function (p) { return p.group === S.group; }).forEach(function (p) { list.appendChild(card(p)); });
        if (!list.childNodes.length) list.appendChild(el('p', 'lit-empty', t('empty')));
        out.appendChild(list);
        return;
      }
      var board = el('div', 'lit-board');
      GROUPS.forEach(function (g) {
        var items = F.filter(function (p) { return p.group === g[0]; });
        if (!items.length) return;
        var box = el('section', 'lit-box');
        var h = el('div', 'lit-box-h');
        h.appendChild(el('b', '', lang() === 'en' ? g[2] : g[1]));
        var rc = items.filter(function (p) { return recentDays.indexOf(p.addedOn) >= 0; }).length;
        var c = el('span', '', t('papers', { n: items.length }));
        if (rc) { c.appendChild(document.createTextNode(' · ')); c.appendChild(el('strong', '', t('recent', { n: rc }))); }
        h.appendChild(c); box.appendChild(h);
        items.slice(0, 4).forEach(function (p) {
          var it = el('div', 'lit-item');
          var m = el('div', 'lit-item-m'); m.appendChild(el('b', '', md(p.addedOn || p.date))); m.appendChild(el('span', 'lit-type', typeLabel(p)));
          if (p.addedOn && p.addedOn === latest) m.appendChild(el('span', 'lit-new', t('newBadge')));
          it.appendChild(m);
          var tt = el('div', 'lit-item-t'); tt.appendChild(link(loc(p, 'title') || t('untitled'), p.url || doiUrl(p.doi))); it.appendChild(tt);
          it.appendChild(el('div', 'lit-item-j', loc(p, 'journal')));
          box.appendChild(it);
        });
        var all = el('button', 'lit-link lit-box-all', t('seeAll', { g: lang() === 'en' ? g[2] : g[1] })); all.type = 'button';
        all.addEventListener('click', function () { S.group = g[0]; update(); var top = root.getBoundingClientRect().top + scrollY - 20; scrollTo({ top: top }); });
        box.appendChild(all);
        board.appendChild(box);
      });
      out.appendChild(board);
    }

    // ---------- list view ----------
    function renderList(F) {
      F = F.slice().sort(S.sort === 'publication' ? byPub : byAdded);
      var table = el('table', 'lit-table');
      var thead = el('thead'), tr = el('tr');
      t('th').forEach(function (x, i) { var th = el('th', 'c' + i, i === 0 && S.sort === 'publication' ? (lang() === 'en' ? 'Published' : '출판일') : x); th.scope = 'col'; tr.appendChild(th); });
      thead.appendChild(tr); table.appendChild(thead);
      var tb = el('tbody'); var last = null;
      F.slice(0, S.rows).forEach(function (p) {
        var key = S.sort === 'publication' ? p.year : (p.addedOn || 'none');
        if (key !== last) {
          last = key;
          var n = F.filter(function (x) { return (S.sort === 'publication' ? x.year : (x.addedOn || 'none')) === key; }).length;
          var gr = el('tr', 'lit-grp'); var gd = el('td', '', S.sort === 'publication' ? t('groupYear', { y: key }) + ' · ' + t('papers', { n: n }) : key === 'none' ? t('undated') : md(key) + ' ' + wd(key) + ' · ' + t('papers', { n: n }));
          gd.colSpan = 5; gr.appendChild(gd); tb.appendChild(gr);
        }
        var open = !!S.open[p.id];
        var r = el('tr', 'lit-r' + (open ? ' open' : '')); r.tabIndex = 0; r.setAttribute('aria-expanded', String(open));
        var d = S.sort === 'publication' ? p.date || p.year : p.addedOn;
        r.appendChild(el('td', 'c0', (open ? '▾ ' : '▸ ') + (d && d.length === 10 ? (S.sort === 'publication' ? d.slice(2).replace(/-/g, '.') : md(d)) : d || '—')));
        var tdT = el('td', 'c1'); tdT.appendChild(el('div', 'tt', loc(p, 'title') || t('untitled')));
        if (open) {
          tdT.appendChild(el('p', 'lit-sum', loc(p, 'summary') || t('noSummary')));
          if (lang() === 'ko' && p.titleEn && p.titleEn !== p.title) tdT.appendChild(el('p', 'lit-en', p.titleEn));
          tdT.appendChild(meta(p, false));
        }
        r.appendChild(tdT);
        r.appendChild(el('td', 'c2', loc(p, 'journal')));
        var tdy = el('td', 'c3'); tdy.appendChild(el('span', 'lit-type', typeLabel(p))); r.appendChild(tdy);
        var tdg = el('td', 'c4'); shownTags(p, 2).forEach(function (x) { tdg.appendChild(chip(x, undefined, ' sm')); }); r.appendChild(tdg);
        var tog = function (e) { if (e.target.closest('a,button')) return; S.open[p.id] = !open; renderOut(); };
        r.addEventListener('click', tog);
        r.addEventListener('keydown', function (e) { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); tog(e); } });
        tb.appendChild(r);
      });
      table.appendChild(tb);
      var sc = el('div', 'lit-table-wrap'); sc.appendChild(table); out.appendChild(sc);
      if (F.length > S.rows) {
        var mb = el('button', 'lit-link lit-more-days', t('moreRows', { n: Math.min(60, F.length - S.rows) })); mb.type = 'button';
        mb.addEventListener('click', function () { S.rows += 60; renderOut(); }); out.appendChild(mb);
      }
    }
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start, { once: true }); else start();
}());
