(function () {
  'use strict';

  var labels = {
    ko: {
      sortLabel: '정렬', sortAdded: '홈페이지 게시일순', sortPublication: '출판일순',
      addedOn: '홈페이지 게시일 {date}', addedUnknown: '홈페이지 게시일 미기록',
      sortNoteAdded: '홈페이지에 게시한 날짜가 최신인 순서입니다. 게시일 기록이 없는 기존 자료는 마지막에 표시됩니다.',
      sortNotePublication: '출판연도와 출판날짜가 최신인 순서입니다. 온라인 공개일이 확인되면 이를 우선합니다.',
      all: '전체', allYears: '모든 연도', year: '{year}년', untitled: '제목 미등록',
      count: '선정 논문 {total}편 중 {visible}편 표시', tagCount: '{label} 논문 {count}편',
      countMixed: '선정 자료 {total}건 중 {visible}건 표시 (논문 {papers}편 · 임상시험 등록 {trials}건)', tagCountMixed: '{label} 자료 {count}건',
      yearRecords: '{count}건', yearRecordOne: '{count}건', clinicalTrial: '임상시험 등록', preclinical: '전임상 연구', registryDate: '최초 등록 {date}', registryUpdated: '등록 갱신 {date}', trialLink: '등록 정보 ↗',
      noMatches: '조건에 맞는 논문이 없습니다. 태그, 검색어 또는 연도를 바꿔보세요.',
      papersPending: '선정 자료를 준비 중입니다.', summaryPending: '핵심 요약을 준비 중입니다.',
      onlineDate: '온라인 공개 {date}', publicationDate: '게재일 {date}', issueDate: '정식 게재 {date}', yearCount: '{count}편', yearCountOne: '{count}편', yearMissing: '연도 미상', original: '원문 ↗', newsPending: '선정 뉴스를 준비 중입니다.',
      dateMissing: '날짜 미등록', newsSummaryPending: '기사 요약을 준비 중입니다.', readArticle: '기사 읽기 ↗',
      allSources: '모든 출처', newsCount: '선정 뉴스 {total}건 중 {visible}건 표시',
      noNewsMatches: '조건에 맞는 뉴스가 없습니다. 검색어, 연도 또는 출처를 바꿔보세요.'
    },
    en: {
      sortLabel: 'Sort by', sortAdded: 'Date added', sortPublication: 'Publication date',
      addedOn: 'Added to website {date}', addedUnknown: 'Website added date unrecorded',
      sortNoteAdded: 'Newest website additions first. Earlier records without a recorded added date appear last.',
      sortNotePublication: 'Newest publication year and date first. Online publication date is used when available.',
      all: 'All', allYears: 'All years', year: '{year}', untitled: 'Untitled',
      count: 'Showing {visible} of {total} selected papers', tagCount: '{label}: {count} papers',
      countMixed: 'Showing {visible} of {total} selected records ({papers} publications; clinical trial records: {trials})', tagCountMixed: '{label}: {count} records',
      yearRecords: '{count} records', yearRecordOne: '{count} record', clinicalTrial: 'Clinical trial registration', preclinical: 'Preclinical study', registryDate: 'First posted {date}', registryUpdated: 'Registry updated {date}', trialLink: 'Registry ↗',
      noMatches: 'No papers match these filters. Try another tag, search term, or year.',
      papersPending: 'Selected papers will be added here.', summaryPending: 'A key findings summary will be added here.',
      onlineDate: 'Published online {date}', publicationDate: 'Published {date}', issueDate: 'Journal issue {date}', yearCount: '{count} papers', yearCountOne: '{count} paper', yearMissing: 'Year unavailable', original: 'Full text ↗', newsPending: 'Selected news will be added here.',
      dateMissing: 'Date unavailable', newsSummaryPending: 'An article summary will be added here.', readArticle: 'Read article ↗',
      allSources: 'All sources', newsCount: 'Showing {visible} of {total} selected news articles',
      noNewsMatches: 'No news matches these filters. Try another search term, year, or source.'
    }
  };
  var tagLabelsEn = {
    '림프종': 'Lymphoma', '신경모세포종': 'Neuroblastoma', '뇌종양': 'Brain tumors',
    '기타 고형암': 'Other solid tumors', '비악성 혈액질환': 'Nonmalignant hematology',
    '항체·면역치료': 'Antibody and immunotherapy', '표적치료': 'Targeted therapy',
    '조혈모세포이식': 'HSCT', '지지요법': 'Supportive care'
  };
  function language() { return window.labI18n && window.labI18n.language === 'en' ? 'en' : 'ko'; }
  function t(key, values) {
    var message = labels[language()][key] || key;
    return message.replace(/\{(\w+)\}/g, function (match, name) { return values && values[name] !== undefined ? String(values[name]) : match; });
  }
  function localized(record, key) {
    if (window.labI18n && typeof window.labI18n.record === 'function') return value(window.labI18n.record(record, key));
    return language() === 'en' ? value(record[key + 'En']) || value(record[key]) : value(record[key]);
  }
  function tagLabel(tag) { return language() === 'en' ? tagLabelsEn[tag] || tag : tag; }

  function start() {
    var library = window.researchLibrary || {};
    startPapers(library);
    startNews(library);
  }

  function startPapers(library) {
    var tagList = document.getElementById('topic-tags');
    var searchInput = document.getElementById('topic-search');
    var yearSelect = document.getElementById('topic-year');
    var countNode = document.getElementById('topic-count');
    var paperList = document.getElementById('topic-papers');
    if (!tagList || !searchInput || !yearSelect || !countNode || !paperList) return;
    var defaultTags = ['ALL', 'AML', '림프종', '신경모세포종', '뇌종양', '기타 고형암', '비악성 혈액질환', 'CAR-T', '항체·면역치료', '표적치료', '조혈모세포이식', '지지요법'];
    var papers = (Array.isArray(library.papers) ? library.papers : []).filter(isRecord).map(function (record, index) {
      return {
        id: value(record.id) || 'paper-' + index,
        recordType: record.recordType === 'clinical-trial' ? 'clinical-trial' : record.recordType === 'preclinical' ? 'preclinical' : 'publication',
        title: value(record.title),
        titleEn: value(record.titleEn),
        authors: Array.isArray(record.authors) ? record.authors.map(value).filter(Boolean).join(', ') : value(record.authors),
        authorsEn: Array.isArray(record.authorsEn) ? record.authorsEn.map(value).filter(Boolean).join(', ') : value(record.authorsEn),
        journal: value(record.journal),
        journalEn: value(record.journalEn),
        addedOn: validDate(record.addedOn),
        date: validDate(record.date) || validDate(record.issueDate),
        dateKind: validDate(record.date) ? (['publicationDate', 'registryDate', 'registryUpdated'].indexOf(record.dateKind) >= 0 ? record.dateKind : 'onlineDate') : 'issueDate',
        year: validYear(record.year) || (validDate(record.date) || validDate(record.issueDate)).slice(0, 4),
        doi: value(record.doi),
        url: safeUrl(record.url),
        summary: value(record.summary),
        summaryEn: value(record.summaryEn),
        dateNote: value(record.dateNote),
        dateNoteEn: value(record.dateNoteEn),
        tags: unique(Array.isArray(record.tags) ? record.tags.map(value) : [])
      };
    }).sort(papersNewestFirst);
    var trialCount = papers.filter(function (paper) { return paper.recordType === 'clinical-trial'; }).length;
    var mixedRecords = trialCount > 0;
    var taxonomy = unique(Array.isArray(library.tags) ? library.tags.map(value) : defaultTags);
    var presentTags = unique(papers.reduce(function (all, paper) {
      return all.concat(paper.tags);
    }, []));
    var tags = taxonomy.filter(function (tag) { return presentTags.indexOf(tag) >= 0; }).concat(presentTags.filter(function (tag) {
      return taxonomy.indexOf(tag) < 0;
    }));
    var years = unique(papers.map(function (paper) { return paper.year; })).sort(function (a, b) { return Number(b) - Number(a); });
    var latestAdded = papers.map(function (paper) { return paper.addedOn; }).filter(Boolean).sort().reverse()[0] || '';
    var recentNav = element('p', 'paper-recent-links');
    var recentMount = document.getElementById('paper-recent-controls');
    if (recentMount) recentMount.appendChild(recentNav);
    else tagList.parentNode.insertBefore(recentNav, tagList);
    var state = { tag: '', q: '', year: '', added: '', sort: 'added' };
    var sortPanel = element('div', 'paper-sort');
    var sortControls = element('div', 'paper-sort-controls');
    sortControls.setAttribute('role', 'group');
    var sortLabel = element('span', 'paper-sort-label');
    sortControls.appendChild(sortLabel);
    var sortButtons = {};
    ['added', 'publication'].forEach(function (mode) {
      var button = element('button', 'topic-tag paper-sort-button');
      button.type = 'button';
      button.setAttribute('data-paper-sort', mode);
      button.addEventListener('click', function () {
        state.sort = mode;
        applyFilters();
      });
      sortButtons[mode] = button;
      sortControls.appendChild(button);
    });
    var sortNote = element('p', 'count paper-sort-note');
    sortPanel.appendChild(sortControls);
    sortPanel.appendChild(sortNote);
    var sortMount = document.getElementById('paper-sort-controls');
    if (sortMount) sortMount.appendChild(sortPanel);
    else tagList.parentNode.insertBefore(sortPanel, tagList);

    renderYears();
    readQuery();
    renderPapers();

    searchInput.addEventListener('input', function () {
      state.q = searchInput.value;
      applyFilters();
    });
    yearSelect.addEventListener('change', function () {
      state.year = yearSelect.value;
      applyFilters();
    });
    var resetButton = document.getElementById('topic-reset');
    if (resetButton) resetButton.addEventListener('click', function () {
      state = { tag: '', q: '', year: '', added: '', sort: state.sort };
      searchInput.value = '';
      yearSelect.value = '';
      applyFilters();
    });
    window.addEventListener('popstate', function () {
      readQuery();
      renderPapers();
    });
    window.addEventListener('lab-language-change', function () {
      renderYears();
      renderPapers();
    });

    function renderYears() {
      yearSelect.replaceChildren();
      var allYears = element('option', '', t('allYears'));
      allYears.value = '';
      yearSelect.appendChild(allYears);
      years.forEach(function (year) {
        var option = element('option', '', t('year', { year: year }));
        option.value = year;
        yearSelect.appendChild(option);
      });
      yearSelect.value = state.year;
    }

    function readQuery() {
      var params = new URL(window.location.href).searchParams;
      var tag = params.get('tag') || '';
      var year = params.get('year') || '';
      state = { tag: tags.indexOf(tag) >= 0 ? tag : '', q: params.get('q') || '', year: years.indexOf(year) >= 0 ? year : '', added: papers.some(function (paper) { return paper.addedOn && paper.addedOn === params.get('added'); }) ? params.get('added') : '', sort: params.get('sort') === 'publication' ? 'publication' : 'added' };
      searchInput.value = state.q;
      yearSelect.value = state.year;
    }

    function applyFilters() {
      renderPapers();
      var url = new URL(window.location.href);
      ['tag', 'q', 'year', 'added'].forEach(function (key) {
        if (state[key]) url.searchParams.set(key, state[key]);
        else url.searchParams.delete(key);
      });
      if (state.sort === 'publication') url.searchParams.set('sort', 'publication');
      else url.searchParams.delete('sort');
      url.hash = 'publications';
      try { window.history.replaceState(window.history.state, '', url.href); } catch (error) { /* File previews may restrict history updates. */ }
    }

    function chooseTag(tag) {
      state.tag = tag;
      applyFilters();
      var buttons = tagList.querySelectorAll('button');
      for (var i = 0; i < buttons.length; i++) {
        if (buttons[i].getAttribute('data-topic-tag') === tag) {
          buttons[i].focus({ preventScroll: true });
          break;
        }
      }
    }

    function renderPapers() {
      sortControls.setAttribute('aria-label', t('sortLabel'));
      sortLabel.textContent = t('sortLabel');
      sortButtons.added.textContent = t('sortAdded');
      sortButtons.publication.textContent = t('sortPublication');
      Object.keys(sortButtons).forEach(function (mode) {
        sortButtons[mode].setAttribute('aria-pressed', String(state.sort === mode));
      });
      sortNote.textContent = t(state.sort === 'added' ? 'sortNoteAdded' : 'sortNotePublication');
      recentNav.replaceChildren();
      if (latestAdded) {
        var recentCount = papers.filter(function (paper) { return paper.addedOn === latestAdded; }).length;
        var recentUnit = mixedRecords ? (language() === 'en' ? ' records' : '건') : (language() === 'en' ? ' papers' : '편');
        var recentLink = element('a', 'topic-tag', language() === 'en' ? 'Recently added: ' + recentCount + recentUnit + ' (' + latestAdded + ')' : '최근 추가 ' + recentCount + recentUnit + ' 보기 (' + latestAdded + ')');
        recentLink.href = '?added=' + latestAdded + '&v=recent-' + latestAdded + '-' + recentCount + (state.sort === 'publication' ? '&sort=publication' : '') + '#topic-papers';
        recentNav.appendChild(recentLink);
        recentNav.appendChild(document.createTextNode(' · '));
        var allLink = element('a', '', language() === 'en' ? (mixedRecords ? 'View all records' : 'View all papers') : (mixedRecords ? '전체 자료 보기' : '전체 논문 보기'));
        allLink.href = '?view=all&v=recent-' + latestAdded + '-' + recentCount + (state.sort === 'publication' ? '&sort=publication' : '') + '#topic-papers';
        recentNav.appendChild(allLink);
      }
      var query = state.q.trim().toLocaleLowerCase();
      var matching = papers.filter(function (paper) {
        if (state.added && paper.addedOn !== state.added) return false;
        if (state.year && paper.year !== state.year) return false;
        if (!query) return true;
        return [paper.title, paper.titleEn, paper.authors, paper.authorsEn, paper.journal, paper.journalEn, paper.summary, paper.summaryEn, paper.doi, paper.tags.join(' '), paper.tags.map(function (tag) { return tagLabelsEn[tag] || tag; }).join(' ')].join(' ').toLocaleLowerCase().indexOf(query) >= 0;
      });
      var visible = matching.filter(function (paper) { return !state.tag || paper.tags.indexOf(state.tag) >= 0; });
      visible.sort(state.sort === 'added' ? papersAddedNewestFirst : papersNewestFirst);
      tagList.replaceChildren();
      tagList.appendChild(filterButton('', t('all'), matching.length));
      tags.slice().sort(function (a, b) {
        return tagLabel(a).localeCompare(tagLabel(b), language(), { sensitivity: 'base', numeric: true });
      }).forEach(function (tag) {
        var count = matching.filter(function (paper) { return paper.tags.indexOf(tag) >= 0; }).length;
        tagList.appendChild(filterButton(tag, tagLabel(tag), count));
      });
      countNode.textContent = t(mixedRecords ? 'countMixed' : 'count', { total: papers.length, visible: visible.length, papers: papers.length - trialCount, trials: trialCount });
      paperList.replaceChildren();
      if (!visible.length) {
        paperList.appendChild(element('p', 'empty', t(papers.length ? 'noMatches' : 'papersPending')));
        return;
      }
      var activeGroup = null;
      var paperGroup;
      visible.forEach(function (paper) {
        var groupKey = state.sort === 'added' ? paper.addedOn : paper.year;
        if (groupKey !== activeGroup) {
          activeGroup = groupKey;
          paperGroup = element('section', 'paper-year-group');
          var yearHeading = element('h3', 'paper-year-heading');
          yearHeading.id = 'paper-' + (state.sort === 'added' ? 'added-' : 'year-') + (groupKey || 'undated');
          var groupLabel = state.sort === 'added'
            ? (groupKey ? t('addedOn', { date: formatDate(groupKey) }) : t('addedUnknown'))
            : (groupKey ? t('year', { year: groupKey }) : t('yearMissing'));
          yearHeading.appendChild(element('span', '', groupLabel));
          var yearCount = visible.filter(function (item) { return (state.sort === 'added' ? item.addedOn : item.year) === groupKey; }).length;
          yearHeading.appendChild(element('span', 'paper-year-count', t(mixedRecords ? (yearCount === 1 ? 'yearRecordOne' : 'yearRecords') : (yearCount === 1 ? 'yearCountOne' : 'yearCount'), { count: yearCount })));
          paperGroup.setAttribute('aria-labelledby', yearHeading.id);
          paperGroup.appendChild(yearHeading);
          paperList.appendChild(paperGroup);
        }
        var article = element('article', 'paper');
        article.setAttribute('data-record-type', paper.recordType);
        var displayDate = state.sort === 'added' ? paper.addedOn : paper.date;
        var displayDateKind = state.sort === 'added' ? 'addedOn' : paper.dateKind;
        var dateNode = element(displayDate ? 'time' : 'span', 'paper-date', displayDate ? displayDate.slice(5).replace('-', '.') : '—');
        if (displayDate) {
          dateNode.dateTime = displayDate;
          dateNode.setAttribute('aria-label', t(displayDateKind, { date: formatDate(displayDate) }));
          dateNode.title = t(displayDateKind, { date: formatDate(displayDate) });
        }
        article.appendChild(dateNode);
        var body = element('div', 'paper-content');
        if (paper.recordType === 'clinical-trial' || paper.recordType === 'preclinical') {
          body.appendChild(element('p', 'paper-record-type', t(paper.recordType === 'clinical-trial' ? 'clinicalTrial' : 'preclinical')));
        }
        if (paper.tags.length) {
          var paperTags = element('div', 'paper-tags');
          paper.tags.forEach(function (tag) { paperTags.appendChild(filterButton(tag, tagLabel(tag))); });
          body.appendChild(paperTags);
        }
        var heading = element('h4');
        var doiHref = doiUrl(paper.doi);
        heading.appendChild(linkOrText(localized(paper, 'title') || t('untitled'), paper.url || doiHref));
        body.appendChild(heading);
        var authors = localized(paper, 'authors');
        if (authors) body.appendChild(element('p', 'paper-authors', authors));
        var citation = [localized(paper, 'journal'), paper.date ? t(paper.dateKind, { date: formatDate(paper.date) }) : paper.year].filter(Boolean).join(' · ');
        if (citation) body.appendChild(element('p', 'paper-citation', citation));
        if (paper.addedOn) body.appendChild(element('p', 'paper-added-on', t('addedOn', { date: formatDate(paper.addedOn) })));
        var dateNote = localized(paper, 'dateNote');
        if (dateNote) body.appendChild(element('p', 'paper-date-note', dateNote));
        body.appendChild(element('p', 'paper-summary', localized(paper, 'summary') || t('summaryPending')));
        article.appendChild(body);
        var reference = doiHref || paper.url;
        if (reference) {
          var source = linkOrText(doiHref ? 'DOI ↗' : t(paper.recordType === 'clinical-trial' ? 'trialLink' : 'original'), reference);
          source.className = 'doi';
          article.appendChild(source);
        }
        paperGroup.appendChild(article);
      });
    }

    function filterButton(tag, label, count) {
      var button = element('button', 'topic-tag', tag ? '#' + label : label);
      button.type = 'button';
      button.setAttribute('data-topic-tag', tag);
      button.setAttribute('aria-pressed', String(state.tag === tag));
      if (typeof count === 'number') {
        button.appendChild(element('span', 'tag-count', ' ' + count));
        button.setAttribute('aria-label', t(mixedRecords ? 'tagCountMixed' : 'tagCount', { label: label, count: count }));
      }
      button.addEventListener('click', function () { chooseTag(tag); });
      return button;
    }

  }

  function startNews(library) {
    var newsList = document.getElementById('topic-news');
    if (!newsList) return;
    var searchInput = document.getElementById('news-search');
    var yearSelect = document.getElementById('news-year');
    var sourceSelect = document.getElementById('news-source');
    var countNode = document.getElementById('news-count');
    var news = (Array.isArray(library.news) ? library.news : []).filter(isRecord).map(function (record) {
      var date = validDate(record.date);
      return {
        title: value(record.title),
        titleEn: value(record.titleEn),
        publisher: value(record.publisher) || value(record.source) || value(record.publisherEn) || value(record.sourceEn),
        publisherEn: value(record.publisherEn) || value(record.sourceEn),
        date: date,
        year: validYear(record.year) || date.slice(0, 4),
        summary: value(record.summary),
        summaryEn: value(record.summaryEn),
        url: safeUrl(record.url) || safeUrl(record.link)
      };
    }).sort(newestFirst);
    var years = unique(news.map(function (item) { return item.year; })).sort(function (a, b) { return Number(b) - Number(a); });
    var sources = unique(news.map(function (item) { return item.publisher; }));
    var state = { q: '', year: '', source: '' };

    readQuery();
    renderOptions();
    renderNews();

    if (searchInput) searchInput.addEventListener('input', function () {
      state.q = searchInput.value;
      applyFilters();
    });
    if (yearSelect) yearSelect.addEventListener('change', function () {
      state.year = yearSelect.value;
      applyFilters();
    });
    if (sourceSelect) sourceSelect.addEventListener('change', function () {
      state.source = sourceSelect.value;
      applyFilters();
    });
    var resetButton = document.getElementById('news-reset');
    if (resetButton) resetButton.addEventListener('click', function () {
      state = { q: '', year: '', source: '' };
      syncControls();
      applyFilters();
    });
    window.addEventListener('popstate', function () {
      readQuery();
      renderNews();
    });
    window.addEventListener('lab-language-change', function () {
      renderOptions();
      renderNews();
    });

    function syncControls() {
      if (searchInput) searchInput.value = state.q;
      if (yearSelect) yearSelect.value = state.year;
      if (sourceSelect) sourceSelect.value = state.source;
    }

    function readQuery() {
      var params = new URL(window.location.href).searchParams;
      var year = params.get('year') || '';
      var source = params.get('source') || '';
      state = { q: params.get('q') || '', year: years.indexOf(year) >= 0 ? year : '', source: sources.indexOf(source) >= 0 ? source : '' };
      syncControls();
    }

    function sourceLabel(source) {
      var item = news.find(function (record) { return record.publisher === source; });
      return item ? localized(item, 'publisher') || source : source;
    }

    function renderOptions() {
      if (yearSelect) {
        yearSelect.replaceChildren();
        var allYears = element('option', '', t('allYears'));
        allYears.value = '';
        yearSelect.appendChild(allYears);
        years.forEach(function (year) {
          var option = element('option', '', t('year', { year: year }));
          option.value = year;
          yearSelect.appendChild(option);
        });
      }
      if (sourceSelect) {
        sourceSelect.replaceChildren();
        var allSources = element('option', '', t('allSources'));
        allSources.value = '';
        sourceSelect.appendChild(allSources);
        sources.slice().sort(function (a, b) {
          return sourceLabel(a).localeCompare(sourceLabel(b), language(), { sensitivity: 'base', numeric: true });
        }).forEach(function (source) {
          var option = element('option', '', sourceLabel(source));
          option.value = source;
          sourceSelect.appendChild(option);
        });
      }
      syncControls();
    }

    function applyFilters() {
      renderNews();
      var url = new URL(window.location.href);
      ['q', 'year', 'source'].forEach(function (key) {
        if (state[key]) url.searchParams.set(key, state[key]);
        else url.searchParams.delete(key);
      });
      url.hash = 'news';
      try { window.history.replaceState(window.history.state, '', url.href); } catch (error) { /* File previews may restrict history updates. */ }
    }

    function renderNews() {
      var query = state.q.trim().toLocaleLowerCase();
      var visible = news.filter(function (item) {
        if (state.year && item.year !== state.year) return false;
        if (state.source && item.publisher !== state.source) return false;
        return !query || [item.title, item.titleEn, item.summary, item.summaryEn, item.publisher, item.publisherEn].join(' ').toLocaleLowerCase().indexOf(query) >= 0;
      });
      if (countNode) countNode.textContent = t('newsCount', { total: news.length, visible: visible.length });
      newsList.replaceChildren();
      if (!visible.length) {
        newsList.appendChild(element('p', 'empty news-empty', t(news.length ? 'noNewsMatches' : 'newsPending')));
        return;
      }
      visible.forEach(function (item) {
        var article = element('article', 'news-item');
        var heading = element('h3');
        heading.appendChild(linkOrText(localized(item, 'title') || t('untitled'), item.url));
        article.appendChild(heading);
        var metadata = [localized(item, 'publisher'), item.date ? formatDate(item.date) : t('dateMissing')].filter(Boolean).join(' · ');
        article.appendChild(element('p', 'muted', metadata));
        article.appendChild(element('p', 'news-summary', localized(item, 'summary') || t('newsSummaryPending')));
        if (item.url) article.appendChild(linkOrText(t('readArticle'), item.url));
        newsList.appendChild(article);
      });
    }
  }

  function value(input) { return typeof input === 'string' || typeof input === 'number' ? String(input).trim() : ''; }
  function isRecord(record) { return record !== null && typeof record === 'object' && !Array.isArray(record); }
  function unique(items) { return items.filter(function (item, index) { return item && items.indexOf(item) === index; }); }
  function validYear(input) { var year = value(input); return /^\d{4}$/.test(year) && Number(year) > 0 ? year : ''; }
  function validDate(input) {
    var date = value(input);
    if (!/^\d{4}-\d{2}-\d{2}$/.test(date)) return '';
    var parsed = new Date(date + 'T00:00:00Z');
    return !Number.isNaN(parsed.getTime()) && parsed.toISOString().slice(0, 10) === date ? date : '';
  }
  function papersAddedNewestFirst(a, b) {
    return (a.addedOn === b.addedOn ? 0 : a.addedOn > b.addedOn ? -1 : 1) || papersNewestFirst(a, b);
  }
  function papersNewestFirst(a, b) { return Number(b.year || 0) - Number(a.year || 0) || newestFirst(a, b); }
  function newestFirst(a, b) { return a.date === b.date ? 0 : a.date > b.date ? -1 : 1; }
  function formatDate(date) {
    return new Intl.DateTimeFormat(language() === 'en' ? 'en-US' : 'ko-KR', { year: 'numeric', month: 'short', day: 'numeric', timeZone: 'UTC' }).format(new Date(date + 'T00:00:00Z'));
  }
  function safeUrl(input) {
    try {
      var url = new URL(value(input));
      return (url.protocol === 'https:' || url.protocol === 'http:') && !url.username && !url.password ? url.href : '';
    } catch (error) { return ''; }
  }
  function doiUrl(input) {
    var doi = value(input).replace(/^https?:\/\/(?:dx\.)?doi\.org\//i, '').replace(/^doi:\s*/i, '');
    return /^10\.\d{4,9}\/\S+$/i.test(doi) ? safeUrl('https://doi.org/' + doi.split('/').map(encodeURIComponent).join('/')) : '';
  }
  function element(name, className, text) {
    var node = document.createElement(name);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }
  function linkOrText(text, href) {
    var url = safeUrl(href);
    if (!url) return element('span', '', text);
    var link = element('a', '', text);
    link.href = url;
    link.target = '_blank';
    link.rel = 'noopener noreferrer';
    return link;
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start, { once: true });
  else start();
}());
