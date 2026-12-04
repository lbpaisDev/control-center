/*
 * Control Center client.
 * ES5 ONLY: it must run on iOS 9 Safari (e.g. an iPad 2). No let/const, arrow functions,
 * template strings, fetch, classes, Element.closest or Intl.
 *
 * Layout: pages in index.html (<section class="page">) sit side by side in a
 * swipeable track. Each widget is a renderer in WIDGETS below that gets the
 * whole /api/state object and fills its own card. To add a widget: add a card
 * (in an existing page or a new <section class="page">) and a WIDGETS entry.
 */
(function () {
  'use strict';

  var POLL_MS = 2000;
  var RETURN_HOME_MS = 120000;   // go back to page 1 after 2 min without touches
  var DAYS = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];
  var DAYS_SHORT = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
  var MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July',
    'August', 'September', 'October', 'November', 'December'];
  var MONTHS_SHORT = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  var PRINT_STATES = {
    RUNNING: 'Printing', PAUSE: 'Paused', FINISH: 'Finished', FAILED: 'Failed',
    IDLE: 'Idle', PREPARE: 'Preparing', SLICING: 'Slicing'
  };
  var COLORS = { blue: '#5b9cff', green: '#1ed760', amber: '#ffb547', red: '#ff6b6b', purple: '#a58bff' };

  var ICONS = {
    play: '<svg viewBox="0 0 24 24"><path d="M8 5v14l11-7z"/></svg>',
    pause: '<svg viewBox="0 0 24 24"><path d="M6 5h4v14H6zM14 5h4v14h-4z"/></svg>',
    next: '<svg viewBox="0 0 24 24"><path d="M5 6l9 6-9 6zM16 6h2.5v12H16z"/></svg>',
    prev: '<svg viewBox="0 0 24 24"><path d="M19 6l-9 6 9 6zM5.5 6H8v12H5.5z"/></svg>',
    shuffle: '<svg viewBox="0 0 24 24"><path d="M10.6 9.2L5.4 4 4 5.4l5.2 5.2zM14.5 4l2 2L4 18.6 5.4 20 18 7.5l2 2V4zm.3 9.4l-1.4 1.4 3.1 3.1-2 2.1H20v-5.5l-2 2z"/></svg>',
    repeat: '<svg viewBox="0 0 24 24"><path d="M7 7h10v3l4-4-4-4v3H5v6h2zm10 10H7v-3l-4 4 4 4v-3h12v-6h-2z"/></svg>',
    repeatOne: '<svg viewBox="0 0 24 24"><path d="M7 7h10v3l4-4-4-4v3H5v6h2zm10 10H7v-3l-4 4 4 4v-3h12v-6h-2zm-4-2V9h-1l-2 1v1h1.5v4z"/></svg>',
    volDown: '<svg viewBox="0 0 24 24"><path d="M5 9v6h4l5 5V4L9 9zm11.5 3A4.5 4.5 0 0 0 14 8v8a4.5 4.5 0 0 0 2.5-4z"/></svg>',
    volUp: '<svg viewBox="0 0 24 24"><path d="M3 9v6h4l5 5V4L7 9zm13.5 3A4.5 4.5 0 0 0 14 8v8a4.5 4.5 0 0 0 2.5-4zM14 3.2v2.1a7 7 0 0 1 0 13.4v2.1a9 9 0 0 0 0-17.6z"/></svg>',
    devices: '<svg viewBox="0 0 24 24"><path d="M17 2H7a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V4a2 2 0 0 0-2-2zm-5 2a2 2 0 1 1 0 4 2 2 0 0 1 0-4zm0 16a4.5 4.5 0 1 1 0-9 4.5 4.5 0 0 1 0 9zm0-7a2.5 2.5 0 1 0 0 5 2.5 2.5 0 0 0 0-5z"/></svg>',
    list: '<svg viewBox="0 0 24 24"><path d="M3 6h14v2H3zm0 4h14v2H3zm0 4h10v2H3zm14 0v6l5-3z"/></svg>',
    note: '<svg viewBox="0 0 24 24"><path d="M12 3v10.6A4 4 0 1 0 14 17V7h4V3z"/></svg>'
  };

  // Weather icons are drawn as inline SVG: iOS 9 lacks most weather emoji (they show as boxes).
  var W_CLOUD = '<path d="M20 48h26a10 10 0 0 0 0-20 14 14 0 0 0-27-3 12 12 0 0 0 1 23z" fill="#cfd6df"/>';
  var W_CLOUD_DARK = '<path d="M20 48h26a10 10 0 0 0 0-20 14 14 0 0 0-27-3 12 12 0 0 0 1 23z" fill="#9aa5b1"/>';
  var W_SUN = '<circle cx="32" cy="32" r="12" fill="#ffc83d"/>' +
    '<path d="M32 6v6M32 52v6M6 32h6M52 32h6M13.6 13.6l4.3 4.3M46.1 46.1l4.3 4.3M13.6 50.4l4.3-4.3M46.1 17.9l4.3-4.3" ' +
    'stroke="#ffc83d" stroke-width="4" stroke-linecap="round" fill="none"/>';
  function wsvg(body) { return '<svg viewBox="0 0 64 64">' + body + '</svg>'; }
  function cloudUp(cloud) { return '<g transform="translate(0,-8)">' + cloud + '</g>'; }
  var WEATHER_ICONS = {
    sun: wsvg(W_SUN),
    moon: wsvg('<path d="M38 8a24 24 0 1 0 18 38A20 20 0 0 1 38 8z" fill="#f2e7b5"/>'),
    partly: wsvg('<g transform="translate(-6,-8) scale(0.85)">' + W_SUN + '</g><g transform="translate(4,8)">' + W_CLOUD + '</g>'),
    cloud: wsvg('<g transform="translate(0,4)">' + W_CLOUD + '</g>'),
    fog: wsvg('<path d="M12 22h40M8 32h48M14 42h36M20 52h24" stroke="#aab4bf" stroke-width="5" stroke-linecap="round"/>'),
    drizzle: wsvg(cloudUp(W_CLOUD) + '<path d="M24 46l-2 6M34 46l-2 6M44 46l-2 6" stroke="#6fa8ff" stroke-width="3" stroke-linecap="round"/>'),
    rain: wsvg(cloudUp(W_CLOUD) + '<path d="M24 45l-4 12M34 45l-4 12M44 45l-4 12" stroke="#4f8cff" stroke-width="4" stroke-linecap="round"/>'),
    snow: wsvg(cloudUp(W_CLOUD) + '<g fill="#ffffff"><circle cx="22" cy="49" r="3"/><circle cx="34" cy="51" r="3"/>' +
      '<circle cx="46" cy="49" r="3"/><circle cx="28" cy="58" r="3"/><circle cx="40" cy="58" r="3"/></g>'),
    storm: wsvg(cloudUp(W_CLOUD_DARK) + '<path d="M35 40l-9 12h7l-3 10 11-14h-7l4-8z" fill="#ffc83d"/>')
  };

  var state = null;          // last /api/state
  var clockOffset = 0;       // server clock minus device clock
  var version = null;
  var failures = 0;
  var lastCmdAt = 0;         // ignore polls sent before the last Spotify command
  var wakeUntil = 0;         // night mode: woken by a tap until this time
  var lastTouch = Date.now();
  var lastHtml = {};
  var toastTimer = null;

  // ---------------------------------------------------------------- helpers

  function $(id) { return document.getElementById(id); }

  function esc(s) {
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }

  function pad2(n) { return n < 10 ? '0' + n : '' + n; }
  function now() { return Date.now() + clockOffset; }
  function clamp(v, a, b) { return Math.max(a, Math.min(b, v)); }

  function setHtml(id, html) {
    if (lastHtml[id] !== html) {
      $(id).innerHTML = html;
      lastHtml[id] = html;
    }
  }

  function setText(id, text) {
    var el = $(id);
    text = text == null ? '' : String(text);
    if (el.textContent !== text) el.textContent = text;
  }

  function show(id, on) {
    var el = $(id);
    var v = on ? '' : 'none';
    if (el.style.display !== v) el.style.display = v;
  }

  function setTransform(el, value, transition) {
    el.style.webkitTransition = transition ? '-webkit-transform ' + transition : 'none';
    el.style.transition = transition ? 'transform ' + transition : 'none';
    el.style.webkitTransform = value;
    el.style.transform = value;
  }

  function request(method, url, body, cb) {
    var r = new XMLHttpRequest();
    var done = false;
    function finish(err, data) {
      if (done) return;
      done = true;
      if (cb) cb(err, data);
    }
    r.open(method, url, true);
    r.timeout = 30000;
    r.ontimeout = function () { finish('Request timed out', null); };
    r.onerror = function () { finish('Cannot reach the PC', null); };
    r.onload = function () {
      var data = null;
      try { data = JSON.parse(r.responseText); } catch (e) { data = null; }
      if (r.status >= 200 && r.status < 300) finish(null, data);
      else finish((data && data.error) || ('HTTP ' + r.status), data);
    };
    if (body != null) {
      r.setRequestHeader('Content-Type', 'application/json');
      r.send(JSON.stringify(body));
    } else {
      r.send(null);
    }
  }

  function toast(msg) {
    var el = $('toast');
    el.textContent = msg;
    el.style.display = '';
    if (toastTimer) clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { el.style.display = 'none'; }, 5000);
  }

  function fmtTime(d) { return pad2(d.getHours()) + ':' + pad2(d.getMinutes()); }

  function fmtDur(ms) {
    var s = Math.max(0, Math.floor(ms / 1000));
    return Math.floor(s / 60) + ':' + pad2(s % 60);
  }

  function fmtMinutes(min) {
    var h = Math.floor(min / 60);
    var m = min % 60;
    return h ? h + 'h ' + pad2(m) + 'm' : m + ' min';
  }

  function fmtRate(b) {
    if (b == null) return '–';
    if (b >= 1e6) return (b / 1e6).toFixed(1) + ' MB/s';
    if (b >= 1e3) return Math.round(b / 1e3) + ' KB/s';
    return Math.round(b) + ' B/s';
  }

  function fmtUptime(s) {
    var d = Math.floor(s / 86400);
    var h = Math.floor((s % 86400) / 3600);
    return d ? d + 'd ' + h + 'h' : h + 'h ' + Math.floor((s % 3600) / 60) + 'm';
  }

  function startOfDay(t) {
    var d = new Date(t);
    d.setHours(0, 0, 0, 0);
    return d.getTime();
  }

  function dayDiff(a, b) {
    return Math.round((startOfDay(a) - startOfDay(b)) / 86400000);
  }

  function parseDate(s) { // "YYYY-MM-DD" as a local date (Safari 9 would read it as UTC)
    var p = String(s).split('-');
    return new Date(+p[0], +p[1] - 1, +p[2]).getTime();
  }

  function dayLabel(t, today) {
    var diff = dayDiff(t, today);
    if (diff === 0) return 'Today';
    if (diff === 1) return 'Tomorrow';
    var d = new Date(t);
    return DAYS[d.getDay()] + ' ' + d.getDate() + ' ' + MONTHS_SHORT[d.getMonth()];
  }

  function toMinutes(hhmm) {
    var p = String(hhmm).split(':');
    return (+p[0]) * 60 + (+p[1] || 0);
  }

  function weatherIcon(name) { return WEATHER_ICONS[name] || WEATHER_ICONS.cloud; }

  /** SVG progress ring, 0-100. */
  function ring(pct, color, width) {
    var r = 44;
    var c = 2 * Math.PI * r;
    var off = c * (1 - clamp(pct || 0, 0, 100) / 100);
    width = width || 8;
    return '<svg viewBox="0 0 100 100"><circle class="ring-bg" cx="50" cy="50" r="' + r + '" stroke-width="' + width + '"/>' +
      '<circle class="ring-fg" cx="50" cy="50" r="' + r + '" stroke-width="' + width + '" stroke="' + color + '"' +
      ' stroke-dasharray="' + c.toFixed(2) + '" stroke-dashoffset="' + off.toFixed(2) + '" transform="rotate(-90 50 50)"/></svg>';
  }

  function loadColor(pct) {
    if (pct >= 85) return COLORS.red;
    if (pct >= 65) return COLORS.amber;
    return null;
  }

  // ---------------------------------------------------------------- pages (swipe slider)

  var pager = { el: null, pages: [], index: 0, width: 0, drag: null, suppressClickUntil: 0 };

  function layoutPages() {
    var vp = $('viewport');
    pager.el = $('track');
    pager.pages = pager.el.querySelectorAll('.page:not(.off)'); // .off: page of another machine
    pager.width = vp.offsetWidth;
    pager.el.style.width = (pager.width * pager.pages.length) + 'px';
    for (var i = 0; i < pager.pages.length; i++) pager.pages[i].style.width = pager.width + 'px';
    goTo(pager.index, false);
  }

  function goTo(i, animate) {
    pager.index = clamp(i, 0, pager.pages.length - 1);
    setTransform(pager.el, 'translate3d(' + (-pager.index * pager.width) + 'px,0,0)',
      animate ? '0.42s cubic-bezier(0.2, 0.8, 0.2, 1)' : null);
    renderDots();
  }

  /** A page number, or the id of a <section class="page">. */
  function pageIndexOf(arg) {
    if (/^\d+$/.test(String(arg))) return +arg;
    for (var i = 0; i < pager.pages.length; i++) {
      if (pager.pages[i].id === arg) return i;
    }
    return pager.index;
  }

  function renderDots() {
    var html = '';
    if (pager.pages.length > 1) {
      for (var i = 0; i < pager.pages.length; i++) {
        html += '<span class="dot-hit" data-cmd="page" data-arg="' + i + '"><span class="dot-nav' +
          (i === pager.index ? ' on' : '') + '"></span></span>';
      }
    }
    setHtml('dots', html);
  }

  function inScrollable(el) {
    while (el && el.nodeType === 1) {
      if (el.className && String(el.className).indexOf('scrollable') >= 0) return true;
      el = el.parentNode;
    }
    return false;
  }

  function initSwipe() {
    var vp = $('viewport');
    vp.addEventListener('touchstart', function (e) {
      if (e.touches.length !== 1) return;
      var t = e.touches[0];
      pager.drag = { x: t.clientX, y: t.clientY, at: Date.now(), dir: null, dx: 0 };
    }, false);
    vp.addEventListener('touchmove', function (e) {
      var d = pager.drag;
      if (!d) return;
      var t = e.touches[0];
      d.dx = t.clientX - d.x;
      var dy = t.clientY - d.y;
      if (!d.dir && (Math.abs(d.dx) > 8 || Math.abs(dy) > 8)) {
        d.dir = Math.abs(d.dx) > Math.abs(dy) ? 'h' : 'v';
      }
      if (d.dir !== 'h' || pager.pages.length < 2) return;
      e.preventDefault();
      var dx = d.dx;
      var atEdge = (pager.index === 0 && dx > 0) || (pager.index === pager.pages.length - 1 && dx < 0);
      if (atEdge) dx = dx / 3; // rubber band at the ends
      setTransform(pager.el, 'translate3d(' + (-pager.index * pager.width + dx) + 'px,0,0)', null);
    }, false);
    vp.addEventListener('touchend', function () {
      var d = pager.drag;
      pager.drag = null;
      if (!d || d.dir !== 'h') return;
      var fast = Date.now() - d.at < 300 && Math.abs(d.dx) > 40;
      var target = pager.index;
      if (d.dx < -pager.width * 0.2 || (fast && d.dx < 0)) target++;
      else if (d.dx > pager.width * 0.2 || (fast && d.dx > 0)) target--;
      goTo(target, true);
      pager.suppressClickUntil = Date.now() + 400;
    }, false);

    // Kiosk: stop the whole page from rubber-banding, except inside scroll areas.
    document.addEventListener('touchmove', function (e) {
      if (!inScrollable(e.target)) e.preventDefault();
    }, false);
    document.addEventListener('touchstart', function () { lastTouch = Date.now(); }, false);

    // Desktop testing: arrow keys.
    document.addEventListener('keydown', function (e) {
      if (e.keyCode === 37) goTo(pager.index - 1, true);
      if (e.keyCode === 39) goTo(pager.index + 1, true);
    }, false);
    window.addEventListener('resize', layoutPages, false);
    window.addEventListener('orientationchange', function () { setTimeout(layoutPages, 300); }, false);
  }

  // ---------------------------------------------------------------- clock + night

  function renderClock() {
    var d = new Date(now());
    var dateText = DAYS[d.getDay()] + ', ' + d.getDate() + ' ' + MONTHS[d.getMonth()];
    setText('time', fmtTime(d));
    setText('date', dateText);
    setText('ov-time', fmtTime(d));
    setText('ov-date', dateText);
    var night = isNight(d);
    show('night', night);
    if (night) {
      setText('night-time', fmtTime(d));
      setText('night-date', dateText);
      setHtml('night-extra', nightExtra());
    }
    if (pager.index !== 0 && !pager.drag && Date.now() - lastTouch > RETURN_HOME_MS &&
        $('overlay').style.display === 'none') {
      goTo(0, true);
    }
  }

  function isNight(d) {
    var cfg = state && state.config && state.config.night;
    if (!cfg || !cfg.start || !cfg.end || Date.now() < wakeUntil) return false;
    var m = d.getHours() * 60 + d.getMinutes();
    var s = toMinutes(cfg.start);
    var e = toMinutes(cfg.end);
    return s < e ? (m >= s && m < e) : (m >= s || m < e);
  }

  function nightExtra() {
    var parts = [];
    var p = state && state.printer;
    if (p && (p.state === 'RUNNING' || p.state === 'PAUSE')) {
      parts.push(PRINT_STATES[p.state] + ' ' + p.percent + '% · done ' +
        fmtTime(new Date(now() + p.remaining_min * 60000)));
    }
    var c = claudeSummary();
    if (c) parts.push('<span class="' + c.cls + '">' + esc(c.text) + '</span>');
    return parts.join('<br>');
  }

  // ---------------------------------------------------------------- widget: weather

  function renderWeather(s) {
    var w = s.weather;
    if (!w || w.status !== 'ok') {
      var msg = 'Loading weather…';
      if (w && w.status === 'no_location') msg = 'Waiting for location…';
      else if (w && w.error) msg = w.error;
      setHtml('weather-now', '<div class="wn-sub">' + esc(msg) + '</div>');
      setHtml('ov-weather-now', '<div class="wn-sub">' + esc(msg) + '</div>');
      setHtml('weather-days', '');
      setHtml('ov-weather-days', '');
      return;
    }
    var nowHtml = '<div class="wn-top">' + weatherIcon(w.icon) + '<span class="wn-temp">' + w.temp + '°</span></div>' +
      '<div class="wn-desc">' + esc(w.label) + ' · feels ' + w.feels + '°</div>' +
      '<div class="wn-sub">' + esc(w.place || '') + '</div>';
    setHtml('weather-now', nowHtml);
    setHtml('ov-weather-now', nowHtml);
    var days = '';
    for (var i = 0; i < w.days.length && i < 5; i++) {
      var x = w.days[i];
      var name = i === 0 ? 'Today' : DAYS_SHORT[new Date(parseDate(x.date)).getDay()];
      days += '<div class="wday"><div class="name">' + name + '</div>' + weatherIcon(x.icon) +
        '<div><span class="hi">' + x.max + '°</span> <span class="lo">' + x.min + '°</span></div>' +
        '<div class="rain">' + (x.rain ? x.rain + '%' : '&nbsp;') + '</div></div>';
    }
    setHtml('weather-days', days);
    setHtml('ov-weather-days', days);

    var hours = '';
    for (var j = 0; j < (w.hours || []).length; j++) {
      var h = w.hours[j];
      hours += '<div class="hr' + (j === 0 ? ' now' : '') + '"><div class="h">' + (j === 0 ? 'Now' : h.hour + 'h') + '</div>' +
        weatherIcon(h.icon) + '<div class="t">' + h.temp + '°' +
        (h.rain ? '<span class="r">' + h.rain + '%</span>' : '') + '</div></div>';
    }
    setHtml('hours', hours || '<div class="muted">No hourly forecast.</div>');
  }

  // ---------------------------------------------------------------- widget: spotify

  function spotify() { return state && state.spotify; }

  function spotifyProgress(sp) {
    var p = sp.progress_ms || 0;
    if (sp.is_playing) p += (sp.age_ms || 0) + (Date.now() - sp._recv);
    return Math.min(p, sp.duration_ms || p);
  }

  function setSpotify(sp) {
    if (!state || !sp) return;
    sp._recv = Date.now();
    state.spotify = sp;
    renderSpotify();
  }

  var SP_STATE_ICONS = {
    wait: '<svg viewBox="0 0 24 24"><path d="M6 2h12v2h-1v3.2a5 5 0 0 1-2.4 4.3L13.4 12l1.2.5A5 5 0 0 1 17 16.8V20h1v2H6v-2h1v-3.2a5 5 0 0 1 2.4-4.3l1.2-.5-1.2-.5A5 5 0 0 1 7 7.2V4H6zm3 2v3.2c0 1 .6 2 1.5 2.4L12 10.3l1.5-.7c.9-.4 1.5-1.4 1.5-2.4V4zm3 9.7l-1.5.7c-.9.4-1.5 1.4-1.5 2.4V20h6v-3.2c0-1-.6-2-1.5-2.4z"/></svg>',
    alert: '<svg viewBox="0 0 24 24"><path d="M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20zm-1 5h2v7h-2zm0 9h2v2h-2z"/></svg>',
    key: '<svg viewBox="0 0 24 24"><path d="M7 10V7a5 5 0 0 1 10 0v3h1v12H6V10zm2 0h6V7a3 3 0 0 0-6 0zm2 4v4h2v-4z"/></svg>',
    note: ICONS.note
  };

  function fmtWait(ms) {
    var m = Math.max(1, Math.ceil(ms / 60000));
    if (m < 60) return m + ' min';
    var h = Math.floor(m / 60);
    return h + ' h' + (m % 60 ? ' ' + (m % 60) + ' min' : '');
  }

  function spState(icon, cls, title, text, pill) {
    return '<div class="sp-state ' + cls + '"><div class="sp-state-icon">' + SP_STATE_ICONS[icon] + '</div>' +
      '<div class="sp-state-title">' + title + '</div>' +
      (text ? '<div class="sp-state-text">' + text + '</div>' : '') +
      (pill ? '<div class="sp-state-pill">' + pill + '</div>' : '') + '</div>';
  }

  /** The card's content when there is no player to show. */
  function spotifyState(sp) {
    if (!sp) return spState('note', 'loading', 'Connecting to Spotify…', '', '');
    if (sp.status === 'rate_limited') {
      return spState('wait', 'wait', 'Spotify needs a short break',
        'The dashboard asked too often. Music keeps playing on your devices; ' +
        'the controls come back here at ' + fmtTime(new Date(sp.until)) + '.',
        'Back in ' + fmtWait(sp.until - now()));
    }
    if (sp.status === 'not_configured') {
      return spState('key', 'setup', 'Spotify isn\'t set up yet',
        'Add your app\'s <code>client_id</code> and <code>client_secret</code> to <code>config.json</code>, then restart the server.', '');
    }
    if (sp.status === 'login_needed') {
      return spState('key', 'setup', 'Log in to Spotify', 'On the PC, open <code>' + esc(sp.login_url) + '</code> once.', '');
    }
    return spState('alert', 'error', 'Can\'t reach Spotify', esc(sp.error || 'Trying again shortly.'), '');
  }

  function spPausedChip(until) {
    return '<span class="sp-paused-chip">' + SP_STATE_ICONS.wait + 'Updates paused · back ' + fmtTime(new Date(until)) + '</span>';
  }

  function renderSpotify() {
    var sp = spotify();
    var usable = sp && (sp.status === 'ok' || sp.status === 'idle');
    show('sp-player', usable);
    show('sp-msg', !usable);
    show('ov-sp-player', usable);
    show('ov-sp-msg', !usable);
    if (!usable) {
      var msg = spotifyState(sp);
      setHtml('sp-msg', msg);
      setHtml('ov-sp-msg', msg);
      return;
    }
    setHtml('sp-paused', sp.paused_until ? spPausedChip(sp.paused_until) : '');
    setHtml('ov-sp-paused', sp.paused_until ? spPausedChip(sp.paused_until) : '');
    var playing = sp.status === 'ok';
    var src = playing && sp.art ? '/api/art?u=' + encodeURIComponent(sp.art) : '';
    var img = $('sp-art');
    if (img.getAttribute('data-src') !== src) {
      img.setAttribute('data-src', src);
      if (src) { img.src = src; $('ov-sp-art').src = src; } else { img.removeAttribute('src'); $('ov-sp-art').removeAttribute('src'); }
      show('sp-art', !!src);
      show('sp-art-empty', !src);
      show('ov-sp-art', !!src);
      show('ov-sp-art-empty', !src);
      $('sp-bg').style.backgroundImage = src ? 'url("' + src + '")' : 'none';
    }
    var title = playing ? sp.title : 'Nothing playing';
    var artist = playing ? sp.artist : 'Tap play to start on the PC';
    var device = sp.device && sp.device.name ? '● ' + sp.device.name : '';
    var playIcon = sp.is_playing ? ICONS.pause : ICONS.play;
    setText('sp-title', title);
    setText('ov-sp-title', title);
    setText('sp-artist', artist);
    setText('ov-sp-artist', artist);
    setText('sp-device', device);
    setText('ov-sp-device', device);
    setHtml('sp-play', playIcon);
    setHtml('ov-sp-play', playIcon);
    $('sp-shuffle').className = 'btn ghost' + (sp.shuffle ? ' on' : '');
    $('sp-repeat').className = 'btn ghost' + (sp.repeat && sp.repeat !== 'off' ? ' on' : '');
    setHtml('sp-repeat', sp.repeat === 'track' ? ICONS.repeatOne : ICONS.repeat);
    var vol = sp.device && sp.device.volume != null ? sp.device.volume : 0;
    $('sp-vol-fill').style.width = vol + '%';
    renderSpotifyProgress();
  }

  function renderSpotifyProgress() {
    var sp = spotify();
    var ok = sp && sp.status === 'ok';
    var p = ok ? spotifyProgress(sp) : 0;
    var d = ok ? sp.duration_ms || 0 : 0;
    var width = (d ? Math.min(100, p / d * 100) : 0) + '%';
    var prefixes = ['', 'ov-'];
    for (var i = 0; i < prefixes.length; i++) {
      $(prefixes[i] + 'sp-fill').style.width = width;
      setText(prefixes[i] + 'sp-pos', ok ? fmtDur(p) : '');
      setText(prefixes[i] + 'sp-dur', ok ? fmtDur(d) : '');
    }
  }

  function spotifyCmd(action, arg) {
    lastCmdAt = Date.now();
    request('POST', '/api/spotify/cmd', { action: action, arg: arg }, function (err, data) {
      lastCmdAt = Date.now();
      if (data && data.spotify) setSpotify(data.spotify);
      if (err) toast(err);
    });
  }

  function handleSpotify(cmd, el, ev) {
    var sp = spotify() || {};
    var vol = sp.device && sp.device.volume != null ? sp.device.volume : 50;
    if (cmd === 'toggle') {
      if (sp.status === 'ok') { // optimistic: flip right away, the server confirms
        sp.progress_ms = spotifyProgress(sp);
        sp.age_ms = 0;
        sp._recv = Date.now();
        sp.is_playing = !sp.is_playing;
        renderSpotify();
        spotifyCmd(sp.is_playing ? 'play' : 'pause');
      } else {
        spotifyCmd('play');
      }
    } else if (cmd === 'next' || cmd === 'prev') {
      spotifyCmd(cmd);
    } else if (cmd === 'shuffle') {
      spotifyCmd('shuffle', !sp.shuffle);
    } else if (cmd === 'repeat') {
      var order = { off: 'context', context: 'track', track: 'off' };
      spotifyCmd('repeat', order[sp.repeat || 'off'] || 'off');
    } else if (cmd === 'vol-down' || cmd === 'vol-up') {
      var v = clamp(vol + (cmd === 'vol-up' ? 10 : -10), 0, 100);
      if (sp.device) sp.device.volume = v;
      $('sp-vol-fill').style.width = v + '%';
      spotifyCmd('volume', v);
    } else if (cmd === 'seek') {
      if (sp.status !== 'ok' || !sp.duration_ms) return;
      var rect = el.getBoundingClientRect();
      var pos = Math.round(clamp((ev.clientX - rect.left) / rect.width, 0, 1) * sp.duration_ms);
      sp.progress_ms = pos;
      sp.age_ms = 0;
      sp._recv = Date.now();
      renderSpotifyProgress();
      spotifyCmd('seek', pos);
    } else if (cmd === 'devices') {
      openDevices();
    } else if (cmd === 'playlists') {
      openPlaylists();
    }
  }

  function openSheet(title, html) {
    setText('sheet-title', title);
    $('sheet-body').innerHTML = html;
    $('sheet-body').scrollTop = 0;
    show('overlay', true);
  }

  function closeSheet() { show('overlay', false); }

  function openDevices() {
    openSheet('Play on', '<div class="muted">Loading devices…</div>');
    request('GET', '/api/spotify/devices', null, function (err, data) {
      if (err) { $('sheet-body').innerHTML = '<div class="err">' + esc(err) + '</div>'; return; }
      var html = '';
      var list = data.devices || [];
      for (var i = 0; i < list.length; i++) {
        var d = list[i];
        html += '<button class="list-item' + (d.active ? ' active' : '') + '" data-cmd="transfer" data-arg="' +
          esc(d.id) + '">' + esc(d.name) + '<span class="muted">' + esc(d.type) +
          (d.active ? ' · playing' : '') + '</span></button>';
      }
      if (!list.length) html = '<div class="muted">No devices found. Open Spotify on the PC.</div>';
      $('sheet-body').innerHTML = html;
    });
  }

  function openPlaylists() {
    openSheet('Playlists', '<div class="muted">Loading playlists…</div>');
    request('GET', '/api/spotify/playlists', null, function (err, data) {
      if (err) { $('sheet-body').innerHTML = '<div class="err">' + esc(err) + '</div>'; return; }
      var html = '<div class="ptiles">';
      var list = data.playlists || [];
      for (var i = 0; i < list.length; i++) {
        var p = list[i];
        var img = p.image ? '<img src="/api/art?u=' + encodeURIComponent(p.image) + '" alt="">' :
          '<div class="noimg"></div>';
        html += '<button class="ptile" data-cmd="playctx" data-arg="' + esc(p.uri) + '">' + img +
          '<span>' + esc(p.name) + '</span></button>';
      }
      html += '</div>';
      if (!list.length) html = '<div class="muted">No playlists found.</div>';
      $('sheet-body').innerHTML = html;
    });
  }

  // ---------------------------------------------------------------- widget: agenda

  function renderCalendar(s) {
    var c = s.calendar;
    if (!c) return;
    setHtml('cal', calendarHtml(c, 25));
    setHtml('ov-cal', calendarHtml(c, 8));
  }

  function calendarHtml(c, max) {
    if (c.status === 'not_configured') {
      return '<div class="muted">Add your Google Calendar\'s secret iCal address to config.json.</div>';
    }
    if (c.status === 'error') return '<div class="err">' + esc(c.error) + '</div>';
    // Only today and tomorrow, each with its own heading even when it's empty.
    var t = now();
    var today = startOfDay(t);
    var tomorrow = startOfDay(today + 36 * 3600000);
    var dayAfter = startOfDay(tomorrow + 36 * 3600000);
    var events = c.events || [];
    var buckets = [[], []]; // today (incl. ongoing multi-day events), tomorrow
    for (var i = 0; i < events.length; i++) {
      var ev = events[i];
      if (ev.end <= t) continue;
      if (ev.start < tomorrow) buckets[0].push(ev);
      else if (ev.start < dayAfter) buckets[1].push(ev);
    }
    var html = '';
    var nextMarked = false;
    var shown = 0;
    for (var d = 0; d < 2; d++) {
      html += '<div class="cal-day">' + dayLabel(d ? tomorrow : today, t) + '</div>';
      for (var j = 0; j < buckets[d].length && shown < max; j++, shown++) {
        var e = buckets[d][j];
        var isNow = !e.all_day && e.start <= t && e.end > t;
        var isNext = !isNow && !nextMarked && !e.all_day && e.start > t;
        if (isNext) nextMarked = true;
        var badge = isNow ? 'now' : (isNext && e.start - t < 3 * 3600000 ? 'in ' + fmtMinutes(Math.round((e.start - t) / 60000)) : '');
        html += '<div class="cal-ev' + (isNow ? ' now' : isNext ? ' next' : '') + '">' +
          '<span class="cal-dot" style="background:' + esc(e.color) + '"></span>' +
          '<span class="cal-time">' + (e.all_day ? 'all day' : fmtTime(new Date(e.start))) + '</span>' +
          '<span class="cal-title">' + esc(e.title) + '</span>' +
          (badge ? '<span class="cal-badge">' + badge + '</span>' : '') + '</div>';
      }
      if (!buckets[d].length) html += '<div class="muted cal-empty">' + (d ? 'Nothing tomorrow' : 'Nothing else today') + '</div>';
    }
    if (c.errors && c.errors.length) html += '<div class="err">' + esc(c.errors.join('; ')) + '</div>';
    return html;
  }

  // ---------------------------------------------------------------- widget: printer

  function tile(key, value, extraClass) {
    return '<div class="tile' + (extraClass ? ' ' + extraClass : '') + '"><div class="k">' + key +
      '</div><div class="v">' + value + '</div></div>';
  }

  function temp(cur, target) {
    if (cur == null) return '–';
    return cur + '°' + (target ? ' <small>/ ' + target + '°</small>' : '');
  }

  function renderPrinter(s) {
    var p = s.printer;
    if (!p) return;
    if (p.status === 'not_configured') {
      setHtml('printer', '<div class="muted">Add the printer\'s IP, serial number and access code to config.json.</div>');
      return;
    }
    if (p.status === 'connecting') {
      setHtml('printer', '<div class="muted">Connecting to the printer…</div>' +
        (p.error ? '<div class="err">' + esc(p.error) + '</div>' : ''));
      return;
    }
    var st = p.state || 'IDLE';
    var active = st === 'RUNNING' || st === 'PAUSE' || st === 'PREPARE';
    var color = st === 'PAUSE' ? COLORS.amber : st === 'FAILED' ? COLORS.red : st === 'FINISH' ? COLORS.blue : COLORS.green;
    var pct = active || st === 'FINISH' ? (st === 'FINISH' ? 100 : p.percent) : 0;
    var sub = active ? fmtMinutes(p.remaining_min) + ' left' : (PRINT_STATES[st] || st);
    var html = '<div class="pr-head"><span class="badge ' + st.toLowerCase() + '">' + esc(PRINT_STATES[st] || st) +
      '</span><span class="pr-job">' + esc(String(p.job).replace(/\.gcode(\.3mf)?$/i, '')) + '</span></div>' +
      '<div class="pr-ring">' + ring(pct, color, 7) + '<div class="inner"><div class="pct">' + pct +
      '<span style="font-size:24px">%</span></div><div class="sub">' + sub + '</div></div></div>' +
      '<div class="pr-meta">' + (active ? 'Done at ' + fmtTime(new Date(now() + p.remaining_min * 60000)) +
        (p.total_layers ? ' · layer ' + p.layer + ' / ' + p.total_layers : '') : '&nbsp;') + '</div>';
    html += '<div class="tiles">' + tile('Nozzle', temp(p.nozzle, p.nozzle_target)) + tile('Bed', temp(p.bed, p.bed_target)) +
      (p.chamber != null ? tile('Chamber', temp(p.chamber)) : '') + '</div>';
    if (p.ams && p.ams.length) {
      html += '<div class="tiles">';
      for (var i = 0; i < p.ams.length && i < 4; i++) {
        var t = p.ams[i];
        var remain = t.remain != null && t.remain >= 0 ? t.remain + '%' : '';
        html += '<div class="tile ams-slot' + (t.active ? ' active' : '') + '">' +
          '<div class="ams-swatch" style="background:' + esc(t.color || 'transparent') + '"></div>' +
          '<div class="k">' + esc(t.type || 'Empty') + '</div><div class="r">' + (remain || '&nbsp;') + '</div></div>';
      }
      html += '</div>';
    }
    if (p.error_code) html += '<div class="err">Printer error ' + esc(p.error_code) + '</div>';
    if (p.status === 'offline') html += '<div class="err">Offline. ' + esc(p.error || '') + '</div>';
    setHtml('printer', html);
  }

  function printerColor(st) {
    return st === 'PAUSE' ? COLORS.amber : st === 'FAILED' ? COLORS.red : st === 'FINISH' ? COLORS.blue : COLORS.green;
  }

  /** Compact printer card for the overview page. */
  function renderPrinterMini(s) {
    var p = s.printer;
    if (!p) return;
    if (p.status === 'not_configured' || p.status === 'connecting') {
      setHtml('ov-printer', '<div class="muted">' + (p.status === 'connecting' ? 'Connecting…' : 'Not set up') + '</div>');
      return;
    }
    var st = p.state || 'IDLE';
    var active = st === 'RUNNING' || st === 'PAUSE' || st === 'PREPARE';
    var pct = st === 'FINISH' ? 100 : active ? p.percent : 0;
    var temps = 'Nozzle ' + (p.nozzle != null ? p.nozzle + '°' : '–') +
      ' · Bed ' + (p.bed != null ? p.bed + '°' : '–');
    var html = '<div class="pm"><div class="pm-ring">' + ring(pct, printerColor(st), 8) +
      '<div class="pm-pct">' + pct + '<span style="font-size:13px">%</span></div></div><div class="pm-info">' +
      '<span class="badge ' + st.toLowerCase() + '">' + esc(PRINT_STATES[st] || st) + '</span>' +
      '<div class="pm-job">' + esc(String(p.job).replace(/\.gcode(\.3mf)?$/i, '')) + '</div>' +
      (active ? '<div class="pm-line">' + fmtMinutes(p.remaining_min) + ' left · done ' +
        fmtTime(new Date(now() + p.remaining_min * 60000)) + '</div>' : '') +
      '<div class="pm-line">' + (p.status === 'offline' ? 'Offline' : temps) + '</div>';
    if (p.ams && p.ams.length) {
      html += '<div class="mini-dots">';
      for (var i = 0; i < p.ams.length && i < 4; i++) {
        html += '<span class="ams-swatch' + (p.ams[i].active ? ' active' : '') + '" style="background:' +
          esc(p.ams[i].color || 'transparent') + '"></span>';
      }
      html += '</div>';
    }
    setHtml('ov-printer', html + '</div></div>');
  }

  /** Compact PC card for the overview page: one bar per metric, a column per machine. */
  function renderPCMini(s) {
    var ms = s.shown || [];
    function bar(name, pct, detail, color) {
      pct = clamp(pct || 0, 0, 100);
      return '<div class="mbar"><div class="mbar-head"><b>' + name + '</b><span class="muted">' + detail +
        '</span></div><div class="mbar-track"><div class="mbar-fill" style="width:' + Math.round(pct) +
        '%;background:' + (loadColor(pct) || color) + '"></div></div></div>';
    }
    var html = '';
    for (var i = 0; i < ms.length; i++) {
      var pc = ms[i].pc;
      var h = s.multi ? '<div class="mini-host">' + esc(ms[i].label) + '</div>' : '';
      if (pc.status !== 'ok') {
        h += '<div class="muted" style="font-size:13px">' + esc(pc.error || 'No data') + '</div>';
      } else {
        h += bar('CPU', pc.cpu, Math.round(pc.cpu) + '%', COLORS.blue) +
          bar('RAM', pc.ram, Math.round(pc.ram) + '%', COLORS.purple);
        if (pc.gpu) h += bar('GPU', pc.gpu.util, Math.round(pc.gpu.util || 0) + '%' + (s.multi ? '' : ' · ' + Math.round(pc.gpu.temp || 0) + '°C'), COLORS.green);
        if (pc.disks && pc.disks.length) h += bar('DISK', pc.disks[0].percent, s.multi ? Math.round(pc.disks[0].percent) + '%' : pc.disks[0].free_gb + ' GB free', COLORS.amber);
      }
      html += s.multi ? '<div class="mini-col">' + h + '</div>' : h;
    }
    setHtml('ov-pc', s.multi ? '<div class="mini-cols">' + html + '</div>' : html || '<div class="muted">No data</div>');
  }

  // ---------------------------------------------------------------- widget: PC

  function gauge(name, pct, valueText, detail, color) {
    return '<div class="gauge"><div class="ring-wrap">' + ring(pct, loadColor(pct) || color, 8) +
      '<div class="val">' + valueText + '</div></div><div class="name">' + name + '</div>' +
      '<div class="det">' + detail + '</div></div>';
  }

  /** Gauges and network line of one machine. */
  function pcHtml(pc) {
    if (pc.status !== 'ok') return '<div class="muted">' + esc(pc.error || 'No data') + '</div>';
    var pctTag = '<small>%</small>';
    var html = '<div class="gauges">' +
      gauge('CPU', pc.cpu, Math.round(pc.cpu) + pctTag, '&nbsp;', COLORS.blue) +
      gauge('RAM', pc.ram, Math.round(pc.ram) + pctTag, pc.ram_used + ' / ' + pc.ram_total + ' GB', COLORS.purple);
    if (pc.gpu) {
      var g = pc.gpu;
      html += gauge('GPU', g.util, Math.round(g.util || 0) + pctTag,
        Math.round(g.temp || 0) + '°C · ' + (g.mem_used / 1024).toFixed(1) + ' GB' +
        (g.power ? ' · ' + Math.round(g.power) + ' W' : ''), COLORS.green);
    }
    if (pc.disks && pc.disks.length) {
      var d = pc.disks[0];
      html += gauge(/^disk$/i.test(d.name) ? 'Disk' : 'Disk ' + esc(d.name), d.percent, Math.round(d.percent) + pctTag, d.free_gb + ' GB free', COLORS.amber);
    }
    return html + '</div><div class="pc-foot"><span>↓ ' + fmtRate(pc.rx) + '</span><span>↑ ' + fmtRate(pc.tx) +
      '</span><span>up ' + fmtUptime(pc.uptime) + '</span></div>';
  }

  function renderPC(s) {
    var ms = s.shown || [];
    if (!ms.length) return;
    if (!s.multi) {
      setText('pc-title', ms[0].pc.host || ms[0].label);
      setHtml('pc', pcHtml(ms[0].pc));
      return;
    }
    var names = [];
    var html = '';
    for (var i = 0; i < ms.length; i++) {
      names.push(ms[i].label);
      html += '<div class="pc-machine"><div class="cl-sub">' + esc(ms[i].label) +
        (ms[i].pc.host && ms[i].pc.host !== ms[i].label ? ' · ' + esc(ms[i].pc.host) : '') + '</div>' + pcHtml(ms[i].pc) + '</div>';
    }
    setText('pc-title', names.join(' & '));
    setHtml('pc', '<div class="pc-multi">' + html + '</div>');
  }

  // ---------------------------------------------------------------- bottom bar

  /** Bottom-bar chip: anything waiting on you, else what finished/started in the last 30 min. */
  function claudeSummary() {
    var list = (state && state.claude) || [];
    var waiting = [];
    var done = [];
    var working = [];
    var t = now();
    function add(arr, name) { if (arr.indexOf(name) < 0) arr.push(name); }
    for (var i = 0; i < list.length; i++) {
      var s = list[i];
      var recent = t - s.at < 30 * 60000;
      var name = s.name || s.project;
      if (machineIds().length > 1 && s.machine) name = (machineLabel(s.machine) || s.machine) + ': ' + name;
      if (s.state === 'waiting') add(waiting, name);
      else if (s.state === 'done' && recent) add(done, name);
      else if (s.state === 'working' && recent) add(working, name);
    }
    if (waiting.length) return { cls: 'waiting', text: 'Claude needs you · ' + waiting.join(', ') };
    if (done.length) return { cls: 'done', text: 'Claude finished · ' + done.join(', ') };
    if (working.length) return { cls: 'working', text: 'Claude working · ' + working.join(', ') };
    return null;
  }

  // ---------------------------------------------------------------- widget: Claude (brief + conversations)

  var BRIEF_ICONS = {
    calendar: { color: COLORS.blue, path: 'M7 2v2H5a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2V6a2 2 0 0 0-2-2h-2V2h-2v2H9V2zM5 9h14v10H5z' },
    mail: { color: COLORS.amber, path: 'M2 5h20v14H2zM4 9.2V17h16V9.2l-8 5zM4 7l8 5 8-5z' },
    claude: { color: '#d97757', path: 'M12 2l2.2 7.8L22 12l-7.8 2.2L12 22l-2.2-7.8L2 12l7.8-2.2z' },
    printer: { color: COLORS.green, path: 'M6 2h12v5H6zM3 8h18v9h-3v5H6v-5H3zM8 15v5h8v-5z' },
    tasks: { color: COLORS.purple, path: 'M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20zm-1.5 14.2L6 11.7l1.4-1.4 3.1 3.1 6.1-6.1L18 8.7z' },
    info: { color: '#8b93a1', path: 'M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20zm-1 5h2v2h-2zm0 4h2v6h-2z' }
  };

  function briefIcon(name) {
    var ic = BRIEF_ICONS[name] || BRIEF_ICONS.info;
    return '<svg viewBox="0 0 24 24" fill-rule="evenodd"><path fill="' + ic.color + '" d="' + ic.path + '"/></svg>';
  }

  function ago(ms) {
    var m = Math.round(ms / 60000);
    if (m < 1) return 'now';
    if (m < 60) return m + ' min';
    var h = Math.floor(m / 60);
    return h < 24 ? h + 'h' : Math.floor(h / 24) + 'd';
  }

  var CONVO_STATES = {
    waiting: { label: 'Needs you', color: COLORS.amber, text: 'Waiting for you' },
    done: { label: 'Finished · your turn', color: COLORS.green, text: 'Finished, waiting for your reply' },
    working: { label: 'Working', color: COLORS.blue, text: 'Working…' }
  };

  /** Conversations grouped waiting > done > working, newest first. */
  function convoGroups() {
    var list = (state && state.claude) || [];
    var groups = { waiting: [], done: [], working: [] };
    for (var i = 0; i < list.length; i++) {
      if (groups[list[i].state]) groups[list[i].state].push(list[i]);
    }
    return groups;
  }

  function convoName(s) { return s.name || s.project; }

  /** Folder name, shown under the title when the title doesn't already say it. */
  function convoFolder(s) {
    return s.name && s.name !== s.project ? s.project + ' · ' : '';
  }

  /** Machine ids in server order (this PC first); a badge only shows when there are several. */
  function machineIds() {
    var ids = [];
    var ms = (state && state.machines) || {};
    for (var id in ms) if (ms.hasOwnProperty(id)) ids.push(id);
    return ids;
  }

  /** Coloured PC / Mac badge for a conversation; '' with a single machine. */
  function machineTag(id) {
    var ids = machineIds();
    if (ids.length < 2 || !id) return '';
    var i = ids.indexOf(id);
    return '<span class="mtag mtag-' + (i < 0 ? 9 : i % 4) + '">' + esc(machineLabel(id) || id) + '</span>';
  }

  function briefIsToday(b) {
    if (!b || !b.date) return false;
    var d = new Date(now());
    return b.date === d.getFullYear() + '-' + pad2(d.getMonth() + 1) + '-' + pad2(d.getDate());
  }

  /** Sections of one brief. */
  function briefHtml(b) {
    var bh = '';
    if (b.headline) bh += '<div class="brief-headline">' + esc(b.headline) + '</div>';
    for (var i = 0; i < b.sections.length; i++) {
      var sec = b.sections[i];
      if (!sec.items.length) continue;
      bh += '<div class="brief-sec"><div class="brief-sec-title">' + briefIcon(sec.icon) + esc(sec.title) + '</div>';
      for (var j = 0; j < sec.items.length; j++) {
        bh += '<div class="brief-item' + (sec.items[j].urgent ? ' urgent' : '') + '">' + esc(sec.items[j].text) + '</div>';
      }
      bh += '</div>';
    }
    return bh;
  }

  function briefWhen(b) { return (briefIsToday(b) ? 'today' : b.date) + ' · ' + fmtTime(new Date(b.generated_at)); }

  var briefTab = null; // machine id picked on the brief card's PC/Mac tabs

  function briefUrgent(b) {
    if (!briefIsToday(b)) return false;
    for (var i = 0; i < b.sections.length; i++) {
      for (var j = 0; j < b.sections[i].items.length; j++) if (b.sections[i].items[j].urgent) return true;
    }
    return false;
  }

  function renderClaude(s) {
    var briefs = [];
    for (var bi = 0; bi < (s.shown || []).length; bi++) {
      if (s.shown[bi].brief) briefs.push({ id: s.shown[bi].id, label: s.shown[bi].label, b: s.shown[bi].brief });
    }
    var g = convoGroups();
    var order = ['waiting', 'done', 'working'];

    // --- full page: brief. One per machine: with several, PC / Mac tabs in the card
    // header show one at a time (a dot marks urgent items on the other); the body scrolls.
    var bh = '';
    var th = '';
    if (!briefs.length) {
      bh = '<div class="muted">No brief yet. It\'s written every morning at 07:00.</div>';
      setText('brief-when', '');
    } else {
      var sel = briefs[0];
      for (var bs = 0; bs < briefs.length; bs++) if (briefs[bs].id === briefTab) sel = briefs[bs];
      if (briefs.length > 1) {
        var ids = machineIds();
        for (var bt = 0; bt < briefs.length; bt++) {
          var mi = ids.indexOf(briefs[bt].id);
          th += '<span class="btab mtag-' + (mi < 0 ? 9 : mi % 4) + (briefs[bt] === sel ? ' on' : '') +
            '" data-cmd="brief-tab" data-arg="' + esc(briefs[bt].id) + '">' + esc(briefs[bt].label) +
            (briefs[bt] !== sel && briefUrgent(briefs[bt].b) ? '<i class="btab-dot"></i>' : '') + '</span>';
        }
      }
      var b = sel.b;
      setText('brief-when', briefWhen(b));
      bh = (briefs.length === 1 && machineTag(sel.id) ? '<div class="brief-mtag">' + machineTag(sel.id) + '</div>' : '') + briefHtml(b);
      if (!briefIsToday(b)) bh = '<div class="muted" style="margin-bottom:12px">Today\'s brief arrives at 07:00. Showing ' + esc(b.date) + '.</div>' + bh;
    }
    setHtml('brief-tabs', th);
    setHtml('brief', bh);

    // --- full page: spotlight (first one that needs you, else the most recent), then the rest
    var ch = '';
    var t = now();
    var list = (state && state.claude) || [];
    var top = g.waiting[0] || list[0];
    if (top) {
      var tm = CONVO_STATES[top.state] || CONVO_STATES.done;
      ch += '<div class="spot ' + top.state + '">' +
        '<div class="spot-head"><span><span class="spot-pill" style="background:' + tm.color + '">' + tm.label + '</span>' + machineTag(top.machine) + '</span>' +
        '<span class="convo-ago">' + (ago(t - top.at) === 'now' ? 'just now' : ago(t - top.at) + ' ago') + '</span></div>' +
        '<div class="spot-name">' + esc(convoName(top)) + '</div>' +
        (convoFolder(top) ? '<div class="spot-folder">' + esc(convoFolder(top).replace(/ · $/, '')) + '</div>' : '') +
        (top.message ? '<div class="spot-msg">' + esc(top.message) + '</div>' : '') +
        (top.reply ? '<div class="spot-reply">' + esc(top.reply) + '</div>'
          : (!top.message ? '<div class="spot-msg">' + tm.text + '</div>' : '')) +
        '</div>';
    }
    for (var k = 0; k < order.length; k++) {
      var items = [];
      for (var n = 0; n < g[order[k]].length; n++) if (g[order[k]][n] !== top) items.push(g[order[k]][n]);
      if (!items.length) continue;
      var meta = CONVO_STATES[order[k]];
      ch += '<div class="cl-sub">' + meta.label + '</div>';
      for (var m = 0; m < items.length; m++) {
        var it = items[m];
        ch += '<div class="convo ' + order[k] + '"><span class="convo-dot" style="background:' + meta.color + '"></span>' +
          '<div class="convo-main"><div class="convo-proj">' + machineTag(it.machine) + esc(convoName(it)) + '</div>' +
          '<div class="convo-msg">' + esc(convoFolder(it) + (it.message || meta.text)) + '</div></div>' +
          '<span class="convo-ago">' + ago(t - it.at) + '</span></div>';
      }
    }
    setHtml('convos', ch || '<div class="muted">No Claude Code activity in the last few hours.</div>');

    // --- overview card: what needs you first, then the brief's top lines
    var oh = '';
    var shown = 0;
    for (var w = 0; w < g.waiting.length && shown < 3; w++, shown++) {
      oh += '<div class="cl-item waiting"><div class="cl-proj">' + machineTag(g.waiting[w].machine) + esc(convoName(g.waiting[w])) + '</div>' +
        '<div class="cl-msg">' + esc(g.waiting[w].message || 'Waiting for you') + '</div></div>';
    }
    for (var d = 0; d < g.done.length && shown < 3; d++, shown++) {
      oh += '<div class="cl-item done"><div class="cl-proj">' + machineTag(g.done[d].machine) + esc(convoName(g.done[d])) + '</div>' +
        '<div class="cl-msg">Finished · ' + (ago(t - g.done[d].at) === 'now' ? 'just now' : ago(t - g.done[d].at) + ' ago') + '</div></div>';
    }
    var today = [];
    for (var tb = 0; tb < briefs.length; tb++) if (briefIsToday(briefs[tb].b)) today.push(briefs[tb]);
    if (today.length) {
      oh += '<div class="cl-sub" style="margin-top:' + (shown ? 12 : 0) + 'px">Today</div>';
      var bullets = [];
      for (var q = 0; q < today.length; q++) {
        var tbb = today[q].b;
        if (tbb.headline) oh += '<div class="cl-headline">' + machineTag(today[q].id) + esc(tbb.headline) + '</div>';
        for (var x = 0; x < tbb.sections.length; x++) {
          for (var y = 0; y < tbb.sections[x].items.length; y++) bullets.push(tbb.sections[x].items[y]);
        }
      }
      bullets.sort(function (p, q2) { return (q2.urgent ? 1 : 0) - (p.urgent ? 1 : 0); });
      for (var z = 0; z < bullets.length && z < 5; z++) {
        oh += '<div class="cl-bullet' + (bullets[z].urgent ? ' urgent' : '') + '">' + esc(bullets[z].text) + '</div>';
      }
    } else if (!shown) {
      oh += '<div class="muted" style="font-size:14px">Nothing needs you. The morning brief arrives at 07:00.</div>';
    }
    setHtml('ov-claude', oh);
  }

  function renderBar(s) {
    var parts = [];
    var cds = (s.config && s.config.countdowns) || [];
    var t = now();
    for (var i = 0; i < cds.length; i++) {
      var c = cds[i];
      var days = dayDiff(parseDate(c.date), t);
      if (days < 0 || days > (c.show_within_days || 60)) continue;
      var when = days === 0 ? '<b>today!</b>' : days === 1 ? '<b>tomorrow</b>' : 'in <b>' + days + '</b> days';
      parts.push('<span class="chip">' + esc(c.emoji ? c.emoji + ' ' : '') + esc(c.label) + ' ' + when + '</span>');
    }
    var f = s.forms;
    if (f && f.status === 'ok') {
      for (var j = 0; j < f.items.length; j++) {
        var it = f.items[j];
        if (it.error) { parts.push('<span class="chip">' + esc(it.label) + ': error</span>'); continue; }
        var tally = [];
        for (var k in it.tally) {
          if (it.tally.hasOwnProperty(k)) tally.push(esc(k) + ' ' + it.tally[k]);
        }
        parts.push('<span class="chip">' + esc(it.label) + ' <b>' + it.count + '</b>' +
          (tally.length ? ' <span class="muted">' + tally.join(' · ') + '</span>' : '') + '</span>');
      }
    }
    setHtml('bar-left', parts.join(''));
    var cs = claudeSummary();
    setHtml('claude', cs ? '<span class="chip ' + cs.cls + '">' + esc(cs.text) + '</span>' : '');
  }

  function renderConn() {
    var el = $('conn');
    var cls = 'conn' + (failures > 2 ? ' bad' : '');
    if (el.className !== cls) el.className = cls;
  }

  // ---------------------------------------------------------------- machines (PC / Mac)

  // Every machine that is online shows at once: the PC card, the briefs and the
  // conversations cover all of them, each labelled when there is more than one.

  var rawState = null; // /api/state as received; `state` adds the per-machine lists below

  /** Adds s.shown (online machines: {id, label, pc, brief}) and s.multi to the state. */
  function applyMachines(raw) {
    var s = {};
    for (var k in raw) if (raw.hasOwnProperty(k)) s[k] = raw[k];
    var ms = s.machines || {};
    s.shown = [];
    for (var id in ms) {
      if (!ms.hasOwnProperty(id) || !ms[id].online) continue;
      s.shown.push({ id: id, label: ms[id].label, brief: ms[id].brief || null,
        pc: ms[id].pc || { status: 'offline', error: ms[id].label + ' is offline or asleep' } });
    }
    s.multi = s.shown.length > 1;
    var ids = [];
    for (var i = 0; i < s.shown.length; i++) ids.push(s.shown[i].id);
    var all = s.claude || [];
    s.claude = [];
    for (var j = 0; j < all.length; j++) if (!all[j].machine || ids.indexOf(all[j].machine) >= 0) s.claude.push(all[j]);
    filterPages(ids);
    return s;
  }

  /** Label of a machine id, for tagging conversations when several machines show. */
  function machineLabel(id) {
    var m = id && state && state.machines && state.machines[id];
    return m ? m.label : '';
  }

  /** Pages with data-machines="mac" (space-separated ids) only show while one of them is online. */
  var pagesFor = null;
  function filterPages(ids) {
    var key = ids.join(' ');
    if (pagesFor === key) return;
    pagesFor = key;
    var secs = $('track').querySelectorAll('.page');
    for (var i = 0; i < secs.length; i++) {
      var only = secs[i].getAttribute('data-machines');
      var off = !!only;
      for (var j = 0; off && j < ids.length; j++) if ((' ' + only + ' ').indexOf(' ' + ids[j] + ' ') >= 0) off = false;
      secs[i].className = secs[i].className.replace(/\s*\boff\b/g, '') + (off ? ' off' : '');
    }
    layoutPages();
  }

  // ---------------------------------------------------------------- widget registry

  // Each entry fills its own card from the /api/state object.
  var WIDGETS = [
    renderWeather,
    function () { renderSpotify(); },
    renderCalendar,
    renderPrinter,
    renderPrinterMini,
    renderPC,
    renderPCMini,
    renderClaude,
    renderBar
  ];

  function render() {
    for (var i = 0; i < WIDGETS.length; i++) {
      try { WIDGETS[i](state); } catch (e) { /* one broken widget must not blank the rest */ }
    }
    renderClock();
  }

  function poll() {
    var sentAt = Date.now();
    request('GET', '/api/state', null, function (err, data) {
      if (!err && data) {
        failures = 0;
        if (version && data.version !== version) { location.reload(); return; }
        version = data.version;
        clockOffset = data.server_time - Date.now();
        if (sentAt < lastCmdAt && state && state.spotify) {
          data.spotify = state.spotify; // a command answered after this poll left: keep its state
        } else if (data.spotify) {
          data.spotify._recv = Date.now();
        }
        rawState = data;
        state = applyMachines(data);
        render();
      } else {
        failures++;
      }
      renderConn();
      setTimeout(poll, failures > 2 ? 5000 : POLL_MS);
    });
  }

  function sendLocation() {
    if (!navigator.geolocation) return;
    navigator.geolocation.getCurrentPosition(function (pos) {
      request('POST', '/api/location', { lat: pos.coords.latitude, lon: pos.coords.longitude }, null);
    }, function () { /* denied or unavailable: the server uses config or IP */ },
    { enableHighAccuracy: false, timeout: 30000, maximumAge: 3600000 });
  }

  // ---------------------------------------------------------------- input

  function onClick(e) {
    lastTouch = Date.now();
    if (Date.now() < pager.suppressClickUntil) return;
    var el = e.target;
    while (el && el.nodeType === 1) {
      var cmd = el.getAttribute('data-cmd');
      if (cmd) {
        handle(cmd, el.getAttribute('data-arg'), el, e);
        return;
      }
      el = el.parentNode;
    }
    if (e.target === $('overlay')) closeSheet();
  }

  function handle(cmd, arg, el, ev) {
    if (cmd === 'wake') {
      var secs = (state && state.config && state.config.night && state.config.night.wake_seconds) || 120;
      wakeUntil = Date.now() + secs * 1000;
      renderClock();
    } else if (cmd === 'page') {
      goTo(pageIndexOf(arg), true);
    } else if (cmd === 'brief-tab') {
      briefTab = arg;
      $('brief').scrollTop = 0;
      renderClaude(state);
    } else if (cmd === 'sheet-close') {
      closeSheet();
    } else if (cmd === 'transfer') {
      closeSheet();
      spotifyCmd('transfer', arg);
    } else if (cmd === 'playctx') {
      closeSheet();
      spotifyCmd('play', arg);
    } else {
      handleSpotify(cmd, el, ev);
    }
  }

  function init() {
    var iconEls = document.querySelectorAll('[data-icon]');
    for (var i = 0; i < iconEls.length; i++) {
      iconEls[i].innerHTML = ICONS[iconEls[i].getAttribute('data-icon')] || '';
    }
    $('sp-art-empty').innerHTML = ICONS.note;
    $('ov-sp-art-empty').innerHTML = ICONS.note;
    layoutPages();
    initSwipe();
    document.addEventListener('click', onClick, false);
    renderClock();
    setInterval(function () {
      renderClock();
      renderSpotifyProgress();
    }, 1000);
    poll();
    sendLocation();
    setInterval(sendLocation, 3 * 3600000);
    setTimeout(function () { location.reload(); }, 12 * 3600000); // old Safari leaks memory over days
  }

  init();
})();
