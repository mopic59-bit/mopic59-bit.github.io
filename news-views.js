/* News page: three views (by date, by topic, list) over window.researchLibrary.news. Shares the lit-* styles with the literature page. */
(function () {
  'use strict';

  var L = {
    ko: {
      date: '날짜별', topic: '주제별', list: '목록', views: '보기 방식',
      search: '뉴스 제목·요약·매체 검색', allYears: '모든 연도', year: '{y}년', allSources: '모든 매체',
      count: '{total}건 중 {n}건', reset: '필터 초기화', empty: '조건에 맞는 뉴스가 없습니다. 검색어나 주제를 바꿔 보세요.',
      today: '최근 기사', items: '{n}건', moreDay: '이날 {n}건 더 보기 ↓', expand: '펼치기 ▾', collapse: '접기 ▴',
      others: '{t} 외 {n}건', one: '{t}', moreDays: '이전 날짜 더 보기', undated: '날짜 미기록',
      summary: '요약 ▾', close: '접기 ▴', recent: '최근 2주 +{n}', newBadge: 'NEW', seeAll: '{g} 전체 보기 →', back: '← 주제 보드로',
      th: ['날짜', '제목', '매체', '주제'], read: '기사 읽기 ↗', related: '관련 기사 ↗', noSummary: '요약을 준비 중입니다.'
    },
    en: {
      date: 'By date', topic: 'By topic', list: 'List', views: 'View',
      search: 'Search headlines, summaries or sources', allYears: 'All years', year: '{y}', allSources: 'All sources',
      count: '{n} of {total} articles', reset: 'Reset filters', empty: 'No news matches. Try another search term or topic.',
      today: 'Latest', items: '{n} articles', moreDay: 'Show {n} more from this day ↓', expand: 'Expand ▾', collapse: 'Collapse ▴',
      others: '{t} and {n} more', one: '{t}', moreDays: 'Show earlier dates', undated: 'Date unrecorded',
      summary: 'Summary ▾', close: 'Close ▴', recent: 'Last 2 weeks +{n}', newBadge: 'NEW', seeAll: 'All {g} →', back: '← Back to topic board',
      th: ['Date', 'Headline', 'Source', 'Topic'], read: 'Read article ↗', related: 'Related article ↗', noSummary: 'Summary pending.'
    }
  };
  var WD = { ko: ['일요일', '월요일', '화요일', '수요일', '목요일', '금요일', '토요일'], en: ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'] };
  // Topic groups, matched in this order against the Korean headline and summary.
  var GROUPS = [
    ['donation', '기부·사회', 'Donations & society', /기부|후원|기탁|성금|팬클럽|나눔/],
    ['workforce', '전공의·인력', 'Residents & workforce', /전공의|레지던트|지원율|수련|전문의\s*(수|부족|인력)|인력|정원|의대생/],
    ['payment', '수가·급여·신약', 'Payment, coverage & drugs', /수가|급여|보험|신약|허가|약가|심평원|본인부담|산정특례/],
    ['policy', '진료체계·정책', 'Care system & policy', /정책|복지부|보건복지|법률|법령|시행령|공공|진료체계|거점|달빛|지역|응급|완화의료|시범|국회|예산/],
    ['care', '소아암·치료·기술', 'Pediatric cancer & treatment', /소아암|백혈병|종양|치료|CAR|이식|임상|기술|연구|진단/],
    ['other', '기타', 'Other', /.^/]
  ];

  function lang() { return window.labI18n && window.labI18n.language === 'en' ? 'en' : 'ko'; }
  function t(k, v) { var s = L[lang()][k]; if (typeof s !== 'string') return s; return s.replace(/\{(\w+)\}/g, function (m, n) { return v && v[n] !== undefined ? v[n] : m; }); }
  function val(x) { return typeof x === 'string' || typeof x === 'number' ? String(x).trim() : ''; }
  function vdate(x) { x = val(x); var m = x.match(/^(\d{4}-\d{2}-\d{2})/); return m ? m[1] : ''; }
  function loc(n, k) { return lang() === 'en' ? (n[k + 'En'] || n[k]) : (n[k] || n[k + 'En']); }
  function el(tag, cls, text) { var n = document.createElement(tag); if (cls) n.className = cls; if (text !== undefined) n.textContent = text; return n; }
  function safe(u) { try { var x = new URL(val(u)); return (x.protocol === 'https:' || x.protocol === 'http:') && !x.username ? x.href : ''; } catch (e) { return ''; } }
  function link(text, href, cls) { var u = safe(href); if (!u) return el('span', cls || '', text); var a = el('a', cls || '', text); a.href = u; a.target = '_blank'; a.rel = 'noopener noreferrer'; return a; }
  function md(d) { return d ? d.slice(5).replace('-', '.') : '—'; }
  function wd(d) { return WD[lang()][new Date(d + 'T00:00:00Z').getUTCDay()]; }
  function groupName(id) { for (var i = 0; i < GROUPS.length; i++) if (GROUPS[i][0] === id) return lang() === 'en' ? GROUPS[i][2] : GROUPS[i][1]; return id; }
  function gist(n) {
    var s = loc(n, 'summary') || '';
    var m = lang() === 'en' ? s.match(/^(.+?\.)(\s|$)/) : s.match(/^(.+?[다요]\.)(\s|$)/);
    return m ? m[1] : s;
  }

  function start() {
    var root = document.getElementById('news-app');
    if (!root) return;
    var lib = window.researchLibrary || {};
    var items = (Array.isArray(lib.news) ? lib.news : []).filter(function (r) { return r && typeof r === 'object'; }).map(function (r, i) {
      var n = {
        id: val(r.id) || 'news-' + i, title: val(r.title), titleEn: val(r.titleEn), summary: val(r.summary), summaryEn: val(r.summaryEn),
        publisher: val(r.publisher), publisherEn: val(r.publisherEn), url: safe(r.url), relatedUrl: safe(r.relatedUrl),
        date: vdate(r.date) || vdate(r.publishedAt) || vdate(r.addedOn), addedOn: vdate(r.addedOn)
      };
      n.year = n.date.slice(0, 4);
      var text = n.title + ' ' + n.summary;
      n.group = 'other';
      for (var g = 0; g < GROUPS.length - 1; g++) if (GROUPS[g][3].test(text)) { n.group = GROUPS[g][0]; break; }
      n.hay = [n.title, n.titleEn, n.summary, n.summaryEn, n.publisher, n.publisherEn].join(' ').toLowerCase();
      return n;
    });
    items.sort(function (a, b) { return (b.date || '0').localeCompare(a.date || '0') || (b.addedOn || '').localeCompare(a.addedOn || ''); });
    var latest = items.length ? items[0].date : '';
    var cutoff = latest ? new Date(Date.parse(latest + 'T00:00:00Z') - 13 * 864e5).toISOString().slice(0, 10) : '';
    var groupCount = {}; items.forEach(function (n) { groupCount[n.group] = (groupCount[n.group] || 0) + 1; });
    var sources = []; items.forEach(function (n) { if (n.publisher && sources.indexOf(n.publisher) < 0) sources.push(n.publisher); });
    var years = []; items.forEach(function (n) { if (n.year && years.indexOf(n.year) < 0) years.push(n.year); }); years.sort().reverse();

    var S = { view: 'date', q: '', topic: '', source: '', year: '', group: '', days: 10, open: {}, dayOpen: {} };
    try { var saved = localStorage.getItem('news-view'); if (['date', 'topic', 'list'].indexOf(saved) >= 0) S.view = saved; } catch (e) {}
    readUrl();

    var viewBar = document.getElementById('news-views');
    var bar = el('div', 'lit-bar');
    var row1 = el('div', 'lit-row');
    var search = el('input', 'lit-search'); search.type = 'search';
    var srcSel = el('select', 'lit-select'), yearSel = el('select', 'lit-select');
    row1.append(search, srcSel, yearSel);
    var row2 = el('div', 'lit-chips');
    bar.append(row1, row2);
    var info = el('div', 'lit-info'); var countNode = el('p', 'lit-count'); countNode.setAttribute('role', 'status'); var resetBtn = el('button', 'lit-reset'); resetBtn.type = 'button';
    info.append(countNode, resetBtn);
    var out = el('div', 'lit-out');
    root.append(bar, info, out);

    search.addEventListener('input', function () { S.q = search.value; update(); });
    srcSel.addEventListener('change', function () { S.source = srcSel.value; update(); });
    yearSel.addEventListener('change', function () { S.year = yearSel.value; update(); });
    resetBtn.addEventListener('click', function () { S.q = ''; S.topic = ''; S.source = ''; S.year = ''; S.group = ''; search.value = ''; update(); });
    window.addEventListener('lab-language-change', renderAll);
    search.value = S.q;
    renderAll();

    function readUrl() {
      var u = new URL(location.href).searchParams;
      var v = u.get('view'); if (['date', 'topic', 'list'].indexOf(v) >= 0) S.view = v;
      S.q = u.get('q') || ''; S.topic = u.get('topic') || ''; S.source = u.get('source') || ''; S.year = u.get('year') || ''; S.group = u.get('group') || '';
    }
    function writeUrl() {
      try {
        var u = new URL(location.href);
        ['q', 'topic', 'source', 'year', 'group'].forEach(function (k) { if (S[k]) u.searchParams.set(k, S[k]); else u.searchParams.delete(k); });
        u.searchParams.set('view', S.view);
        history.replaceState(history.state, '', u.href);
        localStorage.setItem('news-view', S.view);
      } catch (e) {}
    }
    function update() { writeUrl(); renderControls(); renderOut(); }
    function renderAll() { renderViews(); renderControls(); renderOut(); }

    function renderViews() {
      if (!viewBar) return;
      viewBar.replaceChildren(); viewBar.setAttribute('aria-label', t('views'));
      ['date', 'topic', 'list'].forEach(function (v) {
        var b = el('button', 'lit-view', t(v)); b.type = 'button'; b.setAttribute('aria-pressed', String(S.view === v));
        b.addEventListener('click', function () { S.view = v; S.group = ''; S.days = 10; renderViews(); update(); });
        viewBar.appendChild(b);
      });
    }
    function topicChip(id, count, small) {
      var b = el('button', 'lit-chip' + (small ? ' sm' : ''), groupName(id)); b.type = 'button'; b.setAttribute('aria-pressed', String(S.topic === id));
      if (count !== undefined) b.appendChild(el('span', 'n', ' ' + count));
      b.addEventListener('click', function (e) { e.stopPropagation(); S.topic = S.topic === id ? '' : id; update(); });
      return b;
    }
    function fill(sel, opts, v) { sel.replaceChildren(); opts.forEach(function (o) { var x = el('option', '', o[1]); x.value = o[0]; sel.appendChild(x); }); sel.value = v; }
    function renderControls() {
      search.placeholder = t('search'); search.setAttribute('aria-label', t('search'));
      fill(srcSel, [['', t('allSources')]].concat(sources.map(function (s) {
        var en = (items.filter(function (n) { return n.publisher === s; })[0] || {}).publisherEn;
        return [s, lang() === 'en' && en ? en : s];
      })), S.source);
      fill(yearSel, [['', t('allYears')]].concat(years.map(function (y) { return [y, t('year', { y: y })]; })), S.year);
      root.setAttribute('data-view', S.view);
      row2.replaceChildren();
      GROUPS.forEach(function (g) { if (groupCount[g[0]]) row2.appendChild(topicChip(g[0], groupCount[g[0]])); });
      resetBtn.textContent = t('reset');
      resetBtn.hidden = !(S.q || S.topic || S.source || S.year || S.group);
    }

    function filtered() {
      var q = S.q.trim().toLowerCase();
      return items.filter(function (n) {
        if (S.topic && n.group !== S.topic) return false;
        if (S.source && n.publisher !== S.source) return false;
        if (S.year && n.year !== S.year) return false;
        if (q && n.hay.indexOf(q) < 0) return false;
        return true;
      });
    }
    function filtering() { return !!(S.q.trim() || S.topic || S.source || S.year); }

    function renderOut() {
      var F = filtered();
      countNode.textContent = t('count', { n: F.length, total: items.length });
      out.replaceChildren();
      if (!F.length) { out.appendChild(el('p', 'lit-empty', t('empty'))); return; }
      if (S.view === 'topic') renderTopic(F); else if (S.view === 'list') renderList(F); else renderDate(F);
    }

    function meta(n) {
      var m = el('p', 'lit-meta');
      var parts = [document.createTextNode([loc(n, 'publisher'), n.date ? n.date.replace(/-/g, '.') : ''].filter(Boolean).join(' · '))];
      if (n.url) parts.push(link(t('read'), n.url));
      if (n.relatedUrl) parts.push(link(t('related'), n.relatedUrl));
      parts.forEach(function (x, i) { if (i) m.appendChild(document.createTextNode(' · ')); m.appendChild(x); });
      return m;
    }
    function card(n) {
      var open = !!S.open[n.id];
      var a = el('article', 'lit-card' + (open ? ' open' : ''));
      var top = el('div', 'lit-card-top');
      top.appendChild(topicChip(n.group, undefined, true));
      if (n.publisher) top.appendChild(el('span', 'lit-type', loc(n, 'publisher')));
      var tg = el('button', 'lit-toggle', open ? t('close') : t('summary')); tg.type = 'button'; tg.setAttribute('aria-expanded', String(open));
      tg.addEventListener('click', function () { S.open[n.id] = !open; a.replaceWith(card(n)); });
      top.appendChild(tg);
      a.appendChild(top);
      var h = el('h3', 'lit-title'); h.appendChild(link(loc(n, 'title'), n.url)); a.appendChild(h);
      if (open) {
        a.appendChild(el('p', 'lit-sum', loc(n, 'summary') || t('noSummary')));
        if (lang() === 'ko' && n.titleEn) a.appendChild(el('p', 'lit-en', n.titleEn));
      } else a.appendChild(el('p', 'lit-gist', gist(n) || t('noSummary')));
      a.appendChild(meta(n));
      return a;
    }

    function renderDate(F) {
      var groups = [], idx = {};
      F.forEach(function (n) { var k = n.date || 'none'; if (!(k in idx)) { idx[k] = groups.length; groups.push({ k: k, items: [] }); } groups[idx[k]].items.push(n); });
      var all = filtering();
      var wrap = el('div', 'lit-days');
      groups.slice(0, all ? groups.length : S.days).forEach(function (g, gi) {
        var dl = el('div', 'lit-day-label' + (gi > 2 && !all ? ' old' : ''));
        if (g.k === 'none') dl.appendChild(el('b', 'sm', t('undated')));
        else { dl.appendChild(el('b', '', md(g.k))); dl.appendChild(el('span', '', wd(g.k) + ' · ' + t('items', { n: g.items.length }))); }
        if (g.k === latest) dl.appendChild(el('em', 'lit-today', t('today')));
        var body = el('div', 'lit-day-body');
        // News is sparse: the three most recent days start open, older days start folded.
        var mode = all ? 'all' : S.dayOpen[g.k] || (gi < 3 ? 'some' : 'closed');
        if (mode === 'closed') {
          var row = el('button', 'lit-folded'); row.type = 'button';
          row.appendChild(el('span', 'tx', g.items.length > 1 ? t('others', { t: loc(g.items[0], 'title'), n: g.items.length - 1 }) : t('one', { t: loc(g.items[0], 'title') })));
          row.appendChild(el('span', 'go', t('expand')));
          row.addEventListener('click', function () { S.dayOpen[g.k] = 'all'; renderOut(); });
          body.appendChild(row);
        } else {
          var list = mode === 'some' ? g.items.slice(0, 4) : g.items;
          list.forEach(function (n) { body.appendChild(card(n)); });
          if (mode === 'some' && g.items.length > 4) {
            var mb = el('button', 'lit-link', t('moreDay', { n: g.items.length - 4 })); mb.type = 'button';
            mb.addEventListener('click', function () { S.dayOpen[g.k] = 'all'; renderOut(); }); body.appendChild(mb);
          } else if (!all && gi > 2) {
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

    function renderTopic(F) {
      if (S.group) {
        var back = el('button', 'lit-link lit-back', t('back')); back.type = 'button';
        back.addEventListener('click', function () { S.group = ''; update(); });
        out.appendChild(back);
        out.appendChild(el('h2', 'lit-group-h', groupName(S.group)));
        var list = el('div', 'lit-group-list');
        F.filter(function (n) { return n.group === S.group; }).forEach(function (n) { list.appendChild(card(n)); });
        out.appendChild(list);
        return;
      }
      var board = el('div', 'lit-board');
      GROUPS.forEach(function (g) {
        var G = F.filter(function (n) { return n.group === g[0]; });
        if (!G.length) return;
        var box = el('section', 'lit-box');
        var h = el('div', 'lit-box-h'); h.appendChild(el('b', '', groupName(g[0])));
        var rc = G.filter(function (n) { return n.date && n.date >= cutoff; }).length;
        var c = el('span', '', t('items', { n: G.length }));
        if (rc) { c.appendChild(document.createTextNode(' · ')); c.appendChild(el('strong', '', t('recent', { n: rc }))); }
        h.appendChild(c); box.appendChild(h);
        G.slice(0, 4).forEach(function (n) {
          var it = el('div', 'lit-item');
          var m = el('div', 'lit-item-m'); m.appendChild(el('b', '', md(n.date)));
          if (n.publisher) m.appendChild(el('span', 'lit-type', loc(n, 'publisher')));
          if (n.date && n.date === latest) m.appendChild(el('span', 'lit-new', t('newBadge')));
          it.appendChild(m);
          var tt = el('div', 'lit-item-t'); tt.appendChild(link(loc(n, 'title'), n.url)); it.appendChild(tt);
          box.appendChild(it);
        });
        if (G.length > 4) {
          var all = el('button', 'lit-link lit-box-all', t('seeAll', { g: groupName(g[0]) })); all.type = 'button';
          all.addEventListener('click', function () { S.group = g[0]; update(); });
          box.appendChild(all);
        }
        board.appendChild(box);
      });
      out.appendChild(board);
    }

    function renderList(F) {
      var table = el('table', 'lit-table news-table');
      var thead = el('thead'), tr = el('tr');
      t('th').forEach(function (x, i) { var th = el('th', 'c' + i, x); th.scope = 'col'; tr.appendChild(th); });
      thead.appendChild(tr); table.appendChild(thead);
      var tb = el('tbody');
      F.forEach(function (n) {
        var open = !!S.open[n.id];
        var r = el('tr', 'lit-r' + (open ? ' open' : '')); r.tabIndex = 0; r.setAttribute('aria-expanded', String(open));
        r.appendChild(el('td', 'c0', (open ? '▾ ' : '▸ ') + (n.date ? n.date.slice(2).replace(/-/g, '.') : '—')));
        var tdT = el('td', 'c1'); tdT.appendChild(el('div', 'tt', loc(n, 'title')));
        if (open) {
          tdT.appendChild(el('p', 'lit-sum', loc(n, 'summary') || t('noSummary')));
          var m = el('p', 'lit-meta');
          if (n.url) m.appendChild(link(t('read'), n.url));
          if (n.relatedUrl) { m.appendChild(document.createTextNode(' · ')); m.appendChild(link(t('related'), n.relatedUrl)); }
          tdT.appendChild(m);
        }
        r.appendChild(tdT);
        r.appendChild(el('td', 'c2', loc(n, 'publisher')));
        var tdg = el('td', 'c3'); tdg.appendChild(topicChip(n.group, undefined, true)); r.appendChild(tdg);
        var tog = function (e) { if (e.target.closest('a,button')) return; S.open[n.id] = !open; renderOut(); };
        r.addEventListener('click', tog);
        r.addEventListener('keydown', function (e) { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); tog(e); } });
        tb.appendChild(r);
      });
      table.appendChild(tb);
      var sc = el('div', 'lit-table-wrap'); sc.appendChild(table); out.appendChild(sc);
    }
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start, { once: true }); else start();
}());
