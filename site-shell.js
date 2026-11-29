(function () {
  'use strict';

  function init() {
    var page = document.body.getAttribute('data-page') || 'home';
    var sidebar = document.getElementById('site-sidebar');
    var toggle = document.getElementById('sidebar-toggle');
    var overlay = document.getElementById('sidebar-overlay');
    var mobile = window.matchMedia('(max-width: 900px)');
    var open = false;
    var scrollScheduled = false;
    var links = Array.prototype.slice.call(document.querySelectorAll('.sidebar-link[data-section]'));
    var homeSections = ['home', 'about', 'special-issue', 'clinical-tools', 'links'];

    function text(key, fallback) {
      return window.labI18n ? window.labI18n.t(key) : fallback;
    }

    function homeUrl(url) {
      return /(?:^|\/)index\.html$/.test(url.pathname) || /\/$/.test(url.pathname);
    }

    function legacyDestination(url) {
      if (url.origin !== window.location.origin || !homeUrl(url)) return null;
      var target = url.hash === '#publications' ? 'publications.html' : url.hash === '#news' ? 'news.html' : null;
      if (target) {
        var destination = new URL(target, url);
        destination.search = url.search;
        return destination;
      }
      if (url.hash === '#tools') {
        var clinical = new URL(url.href);
        clinical.hash = 'clinical-tools';
        return clinical;
      }
      return null;
    }

    function redirectLegacyHash() {
      if (page !== 'home') return false;
      var url = new URL(window.location.href);
      if (url.hash === '#tools' && document.getElementById('tools')) return false;
      var destination = legacyDestination(url);
      if (!destination) return false;
      var changesPage = destination.pathname !== url.pathname || destination.search !== url.search;
      window.location.replace(destination.href);
      return changesPage;
    }

    function updateLegacyLinks() {
      document.querySelectorAll('a[href]').forEach(function (link) {
        try {
          var url = new URL(link.getAttribute('href'), window.location.href);
          var destination = legacyDestination(url);
          if (destination) link.setAttribute('href', destination.href);
        } catch (error) { /* Leave non-URL links unchanged. */ }
      });
    }

    function markCurrent(section) {
      links.forEach(function (link) {
        if (link.getAttribute('data-section') === section) {
          link.setAttribute('aria-current', page === 'home' ? 'location' : 'page');
        } else {
          link.removeAttribute('aria-current');
        }
      });
    }

    function updateCurrent() {
      if (page !== 'home') {
        markCurrent(page);
        return;
      }
      var current = 'home';
      var nearest = -Infinity;
      var threshold = 110;
      homeSections.forEach(function (id) {
        var section = document.getElementById(id);
        if (!section) return;
        var top = section.getBoundingClientRect().top;
        if (top <= threshold && top > nearest) {
          current = id;
          nearest = top;
        }
      });
      if (window.scrollY > 0 && window.innerHeight + window.scrollY >= document.documentElement.scrollHeight - 4) {
        for (var i = homeSections.length - 1; i >= 0; i -= 1) {
          if (document.getElementById(homeSections[i])) {
            current = homeSections[i];
            break;
          }
        }
      }
      markCurrent(current);
    }

    function scheduleCurrent() {
      if (scrollScheduled) return;
      scrollScheduled = true;
      window.requestAnimationFrame(function () {
        scrollScheduled = false;
        updateCurrent();
      });
    }

    function updateLabels() {
      if (!toggle) return;
      var key = open ? 'sidebar.close' : 'sidebar.open';
      toggle.setAttribute('data-i18n-aria-label', key);
      toggle.setAttribute('aria-label', text(key, open ? 'Close menu' : 'Open menu'));
    }

    function setOpen(next, restoreFocus) {
      open = Boolean(next && mobile.matches && sidebar && toggle);
      if (!open && restoreFocus && toggle) toggle.focus();
      document.body.classList.toggle('sidebar-open', open);
      if (toggle) toggle.setAttribute('aria-expanded', String(open));
      if (sidebar) {
        sidebar.inert = mobile.matches && !open;
        if (mobile.matches) sidebar.setAttribute('aria-hidden', String(!open));
        else sidebar.removeAttribute('aria-hidden');
      }
      if (overlay) overlay.hidden = !open;
      updateLabels();
      if (open) {
        var first = sidebar.querySelector('a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), [tabindex="0"]');
        if (first) first.focus();
      }
    }

    if (redirectLegacyHash()) return;
    updateLegacyLinks();
    setOpen(false, false);
    updateCurrent();
    scheduleCurrent();

    if (toggle) toggle.addEventListener('click', function () { setOpen(!open, open); });
    if (overlay) overlay.addEventListener('click', function () { setOpen(false, true); });
    if (sidebar) sidebar.addEventListener('click', function (event) {
      var link = event.target.closest('a[href]');
      if (link && sidebar.contains(link) && open) setOpen(false, true);
    });
    document.addEventListener('keydown', function (event) {
      if (event.key === 'Escape' && open) {
        event.preventDefault();
        setOpen(false, true);
      }
    });
    document.addEventListener('focusin', function (event) {
      // Tab may leave the menu normally; closing it keeps the next focus visible.
      if (open && !sidebar.contains(event.target) && event.target !== toggle && event.target !== overlay) setOpen(false, false);
    });
    function onMediaChange() {
      var focusInside = sidebar && sidebar.contains(document.activeElement);
      setOpen(false, mobile.matches && focusInside);
      scheduleCurrent();
    }
    if (mobile.addEventListener) mobile.addEventListener('change', onMediaChange);
    else mobile.addListener(onMediaChange);
    window.addEventListener('scroll', scheduleCurrent, { passive: true });
    window.addEventListener('resize', scheduleCurrent);
    window.addEventListener('load', scheduleCurrent);
    window.addEventListener('hashchange', function () {
      if (!redirectLegacyHash()) scheduleCurrent();
    });
    window.addEventListener('popstate', function () {
      if (!redirectLegacyHash()) scheduleCurrent();
    });
    window.addEventListener('lab-language-change', function () {
      updateLabels();
      updateLegacyLinks();
      scheduleCurrent();
    });
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init, { once: true });
  else init();
}());
