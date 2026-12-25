/* 辽望 · 辽宁招聘公告监测 — front-end */
(function () {
  'use strict';

  const FIELD_ORDER = ['signup', 'headcount', 'education', 'major', 'age', 'method', 'exam', 'other'];
  const FIELD_LABELS = {
    signup: '报名时间', headcount: '招聘人数', education: '学历要求', major: '专业要求',
    age: '年龄要求', method: '报名方式', exam: '考试时间', other: '其他条件'
  };
  const WEEKDAYS = ['日', '一', '二', '三', '四', '五', '六'];
  const ICON_SEARCH = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true"><circle cx="11" cy="11" r="6.2"></circle><path d="M15.8 15.8 20.5 20.5"></path></svg>';
  const ICON_EXTERNAL = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M7 17 17 7"></path><path d="M9 7h8v8"></path></svg>';

  const state = {
    meta: null, channelDoc: null, categories: [], channelMap: new Map(), channelStats: new Map(),
    index: [], indexById: new Map(), geo: null,
    searchItems: null, searchPromise: null,
    currentYear: 2026, today: '', navActive: 'home', routeToken: 0,
    catView: null, searchView: null, channelCountsByYear: new Map(), categoryCountsByYear: new Map()
  };

  /* ---------- utilities ---------- */
  function pad(n) { return n < 10 ? '0' + n : '' + n; }
  function cstParts(ms) {
    const d = new Date((ms || Date.now()) + 8 * 3600000);
    return { y: d.getUTCFullYear(), m: d.getUTCMonth() + 1, d: d.getUTCDate(), h: d.getUTCHours(), mi: d.getUTCMinutes(), s: d.getUTCSeconds(), wd: d.getUTCDay() };
  }
  function cstToday(ms) { const p = cstParts(ms); return p.y + '-' + pad(p.m) + '-' + pad(p.d); }
  function parseCstString(s) {
    const m = String(s || '').match(/^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2})(?::(\d{2}))?/);
    if (!m) return 0;
    return Date.UTC(+m[1], +m[2] - 1, +m[3], +m[4], +m[5], +(m[6] || 0)) - 8 * 3600000;
  }
  function escapeHTML(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function escapeRegExp(s) { return String(s).replace(/[.*+?^${}()|[\]\\]/g, '\\$&'); }
  function safeHttpUrl(u) { return /^https?:\/\//i.test(String(u || '')) ? String(u) : ''; }
  function setTitle(title) { document.title = title ? title + ' · 辽望' : '辽望 · 辽宁招聘公告监测'; }
  function debounce(fn, ms) {
    let t = null;
    return function () {
      const args = arguments, self = this;
      clearTimeout(t);
      t = setTimeout(function () { fn.apply(self, args); }, ms);
    };
  }
  function tokenize(q) {
    return String(q || '').toLowerCase().trim().split(/[\s,，、;；]+/).filter(Boolean);
  }
  function nodeQuery(sel, root) { return (root || document).querySelector(sel); }
  function nodeQueryAll(sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); }
  function setMain(html) { nodeQuery('#main').innerHTML = html; }
  function navigate(hash) { if (location.hash === hash) { handleRoute(); } else { location.hash = hash; } }
  function icon(name) { return name === 'external' ? ICON_EXTERNAL : ICON_SEARCH; }

  function highlight(text, tokens) {
    const raw = String(text == null ? '' : text);
    if (!tokens || !tokens.length) return escapeHTML(raw);
    const pat = tokens.slice().sort(function (a, b) { return b.length - a.length; }).map(escapeRegExp).join('|');
    if (!pat) return escapeHTML(raw);
    let re;
    try { re = new RegExp(pat, 'gi'); } catch (e) { return escapeHTML(raw); }
    let out = '', last = 0, m;
    while ((m = re.exec(raw))) {
      if (m.index === re.lastIndex) re.lastIndex++;
      out += escapeHTML(raw.slice(last, m.index)) + '<mark>' + escapeHTML(m[0]) + '</mark>';
      last = m.index + m[0].length;
    }
    return out + escapeHTML(raw.slice(last));
  }

  /* ---------- time ---------- */
  function nextUpdate(nowMs) {
    const now = nowMs || Date.now();
    const p = cstParts(now);
    for (let add = 0; add <= 2; add++) {
      const base = Date.UTC(p.y, p.m - 1, p.d + add, 0, 0, 0);
      for (const hm of [[8, 30], [13, 0]]) {
        const t = base + (hm[0] * 60 + hm[1]) * 60000 - 8 * 3600000;
        if (t > now + 1000) return t;
      }
    }
    return now + 4 * 3600000;
  }
  function countdownText(ms) {
    const s = Math.max(0, Math.floor(ms / 1000));
    return pad(Math.floor(s / 3600)) + ':' + pad(Math.floor((s % 3600) / 60)) + ':' + pad(s % 60);
  }
  function nextUpdateLabel(nowMs) {
    const now = nowMs || Date.now();
    const next = nextUpdate(now);
    const a = cstParts(now), b = cstParts(next);
    const hhmm = pad(b.h) + ':' + pad(b.mi);
    if (a.y === b.y && a.m === b.m && a.d === b.d) return '今天 ' + hhmm;
    const dayDiff = Math.round((Date.UTC(b.y, b.m - 1, b.d) - Date.UTC(a.y, a.m - 1, a.d)) / 86400000);
    if (dayDiff === 1) return '明天 ' + hhmm;
    return b.m + '月' + b.d + '日 ' + hhmm;
  }
  function currentDateCN(ms) {
    const p = cstParts(ms || Date.now());
    return p.y + '年' + p.m + '月' + p.d + '日 · 星期' + WEEKDAYS[p.wd];
  }
  function relativeSync(ms) {
    const now = Date.now();
    const a = cstParts(now), b = cstParts(ms);
    const hhmm = pad(b.h) + ':' + pad(b.mi);
    if (a.y === b.y && a.m === b.m && a.d === b.d) return '今天 ' + hhmm;
    const diff = Math.round((Date.UTC(a.y, a.m - 1, a.d) - Date.UTC(b.y, b.m - 1, b.d)) / 86400000);
    if (diff === 1) return '昨天 ' + hhmm;
    return b.m + '-' + b.d + ' ' + hhmm;
  }
  function splitDate(s) {
    const m = String(s || '').match(/^(\d{4})-(\d{2})-(\d{2})/);
    return m ? { y: m[1], m: String(+m[2]), d: String(+m[3]), full: m[0] } : { y: '', m: '', d: '', full: '' };
  }
  function dateCN(s) { const p = splitDate(s); return p.full ? p.y + '年' + p.m + '月' + p.d + '日' : '日期未知'; }

  /* ---------- data helpers ---------- */
  function itemYear(it) { return Number(it.year || (it.date ? it.date.slice(0, 4) : 0)); }
  function catName(key) { const c = state.categoryMap.get(key); return c ? c.name : key; }
  function catColor(key) { const c = state.categoryMap.get(key); return c ? c.color : '#211c16'; }
  function channelShort(id) { const c = state.channelMap.get(id); return c ? (c.short || c.name) : id; }
  function channelDoc(id) { return state.channelMap.get(id) || null; }
  function channelStats(id) { return state.channelStats.get(id) || null; }
  function currentYearCount(year) { const map = state.categoryCountsByYear.get(Number(year)); if (!map) return 0; let n = 0; map.forEach(function (v) { n += v; }); return n; }
  function categoryCount(year, key) { const map = state.categoryCountsByYear.get(Number(year)); return map ? (map.get(key) || 0) : 0; }
  function channelYearCount(year, id) { const map = state.channelCountsByYear.get(Number(year)); return map ? (map.get(id) || 0) : 0; }

  function buildCaches() {
    state.categories = state.channelDoc.categories || [];
    state.categoryMap = new Map(state.categories.map(function (c) { return [c.key, c]; }));
    state.channelMap = new Map((state.channelDoc.channels || []).map(function (c) { return [c.id, c]; }));
    state.channelStats = new Map((state.meta.channels || []).map(function (c) { return [c.id, c]; }));
    state.index = (state.indexJson && state.indexJson.items) || [];
    state.indexById = new Map(state.index.map(function (it) { return [it.id, it]; }));
    state.channelCountsByYear = new Map();
    state.categoryCountsByYear = new Map();
    state.index.forEach(function (it) {
      const y = itemYear(it);
      if (!state.channelCountsByYear.has(y)) state.channelCountsByYear.set(y, new Map());
      if (!state.categoryCountsByYear.has(y)) state.categoryCountsByYear.set(y, new Map());
      const cm = state.categoryCountsByYear.get(y), hm = state.channelCountsByYear.get(y);
      (it.categories || []).forEach(function (k) { cm.set(k, (cm.get(k) || 0) + 1); });
      (it.channels || []).forEach(function (id) { hm.set(id, (hm.get(id) || 0) + 1); });
    });
    state.index.forEach(function (it) {
      const t = (it.title || '').toLowerCase();
      const hay = [it.title, it.summary, it.kind, (it.categories || []).map(catName).join(' '), (it.channels || []).map(channelShort).join(' ')]
        .concat(Object.keys(it.fields || {}).map(function (k) { return it.fields[k]; })).join(' ').toLowerCase();
      it._title = t; it._hay = hay;
    });
  }
  function availableYears() {
    const set = new Set();
    (state.meta && state.meta.years || []).forEach(function (y) { set.add(Number(y)); });
    state.index.forEach(function (it) { set.add(itemYear(it)); });
    set.add(state.currentYear);
    return Array.from(set).filter(function (y) { return y >= 2000 && y <= 2100; }).sort(function (a, b) { return b - a; });
  }
  function normalizeYear(v) {
    const n = parseInt(v, 10);
    const years = availableYears();
    if (Number.isFinite(n) && years.indexOf(n) >= 0) return n;
    return state.currentYear;
  }
  function syncInfo() {
    const meta = state.meta;
    if (!meta) return { stale: true, cls: 'is-error', text: '尚未同步', detail: '尚未同步' };
    const gen = parseCstString(meta.generatedAt) || (meta.generatedAtUtc ? Date.parse(meta.generatedAtUtc) : 0);
    const ageH = gen ? (Date.now() - gen) / 3600000 : 999;
    const failed = (meta.failedFeeds || []).length;
    const stale = ageH > 16;
    const cls = (stale || failed) ? 'is-stale' : '';
    const text = stale ? '数据待更新' : (failed ? '已同步 · ' + failed + ' 源待恢复' : '已同步 ' + relativeSync(gen));
    const detail = '最近同步：' + (meta.generatedAt || '未知') + '（北京时间）' + (failed ? '；有 ' + failed + ' 个采集源失败' : '');
    return { stale: stale, cls: cls, text: text, detail: detail };
  }
  function yearSelect(id, year) {
    return '<label class="sr-only" for="' + id + '">选择年份</label><select class="select" id="' + id + '">' +
      availableYears().map(function (y) { return '<option value="' + y + '"' + (Number(y) === Number(year) ? ' selected' : '') + '>' + y + ' 年</option>'; }).join('') +
      '</select>';
  }
  function queryString(obj) {
    const p = new URLSearchParams();
    Object.keys(obj || {}).forEach(function (k) {
      const v = obj[k];
      if (v !== '' && v !== null && v !== undefined) p.set(k, v);
    });
    const s = p.toString();
    return s ? '?' + s : '';
  }
  function categoryHref(key, opts) { return '#/c/' + encodeURIComponent(key) + queryString(opts || {}); }
  function searchHref(q, year, cat) {
    const opts = {};
    if (q) opts.q = q;
    if (year && String(year) !== String(state.currentYear)) opts.year = year;
    if (cat && cat !== 'all') opts.cat = cat;
    return '#/search' + queryString(opts);
  }

  /* ---------- chrome ---------- */
  function renderHeader() {
    const header = nodeQuery('#site-header');
    if (!header) return;
    const navActive = state.navActive || 'home';
    const navItems = [
      ['home', '首页', '#/'],
      ['categories', '九类招聘', '#/?scroll=categories'],
      ['latest', '最新公告', '#/?scroll=latest'],
      ['sources', '官方渠道', '#/sources']
    ];
    const nav = navItems.map(function (n) {
      return '<a href="' + n[2] + '"' + (navActive === n[0] ? ' aria-current="page"' : '') + '>' + n[1] + '</a>';
    }).join('');
    const sync = syncInfo();
    const stale = sync.stale ? '<div class="stale-banner">' + escapeHTML('数据可能不是最新：' + (state.meta ? state.meta.generatedAt : '尚未同步') + '（北京时间）。下一次定时更新后会自动恢复。') + '</div>' : '';
    header.innerHTML = stale +
      '<div class="frame header-inner">' +
        '<a class="brand" href="#/" aria-label="辽望首页">' +
          '<span class="brand-seal" aria-hidden="true">辽<br>望</span>' +
          '<span class="brand-text"><strong>辽望</strong><small>LIAONING WATCH</small></span>' +
        '</a>' +
        '<nav class="primary-nav" id="primary-nav" aria-label="主导航">' + nav + '</nav>' +
        '<div class="header-tools">' +
          '<span class="sync-pill" title="' + escapeHTML(sync.detail) + '"><i class="sync-dot ' + sync.cls + '"></i>' + escapeHTML(sync.text) + '</span>' +
          '<a class="icon-link" href="#/search" aria-label="搜索公告" title="搜索公告">' + ICON_SEARCH + '</a>' +
          '<button class="nav-toggle" type="button" aria-label="打开导航" aria-controls="primary-nav" aria-expanded="false" data-nav-toggle><span></span></button>' +
        '</div>' +
      '</div>';
  }

  function renderFooter() {
    const footer = nodeQuery('#site-footer');
    if (!footer) return;
    const meta = state.meta;
    const chCount = state.channelDoc ? state.channelDoc.channels.length : 0;
    const autoCount = state.channelDoc ? state.channelDoc.channels.filter(function (c) { return channelStats(c.id) && channelStats(c.id).has_feed; }).length : 0;
    const total = state.index.length;
    const lastSync = meta ? relativeSync(parseCstString(meta.generatedAt) || 0) : '尚未同步';
    footer.innerHTML = '<div class="frame footer-inner">' +
      '<div class="footer-top">' +
        '<div class="footer-brand"><span class="brand-seal" aria-hidden="true">辽<br>望</span><div><strong>辽望</strong><small>LIAONING WATCH</small><p>把辽宁九类招聘公告放到一处。标题来自官方渠道，关键信息由网页整理，原文链接始终保留。</p></div></div>' +
        '<div class="footer-col"><h4>站内</h4><a href="#/">首页</a><a href="#/?scroll=categories">九类招聘</a><a href="#/sources">官方渠道</a><a href="#/search">搜索公告</a></div>' +
        '<div class="footer-col"><h4>更新</h4><span>每日 08:30 / 13:00</span><span>北京时间</span><span>最近同步 ' + escapeHTML(lastSync) + '</span><span>' + chCount + ' 个官方渠道 · ' + autoCount + ' 个自动监测</span></div>' +
        '<div class="footer-col"><h4>说明</h4><p>本站为非官方信息汇总，不替代官方发布。公告内容、报名条件与时间以原发布单位为准。关键信息由程序抽取，仅供快速定位。</p></div>' +
      '</div>' +
      '<div class="footer-note"><span>© ' + state.currentYear + ' 辽望 · 辽宁招聘公告监测</span><span>底图数据：阿里云 DataV.GeoAtlas</span><span>收录 ' + total + ' 条公告</span></div>' +
      '</div><div class="footer-ghost" aria-hidden="true">辽望</div>';
  }

  /* ---------- shared display ---------- */
  function catTag(key) {
    const name = catName(key), color = catColor(key);
    return '<span class="tag tag-cat" style="--cat:' + escapeHTML(color) + '">' + escapeHTML(name) + '</span>';
  }
  function kindTag(kind) {
    return kind ? '<span class="tag">' + escapeHTML(kind) + '</span>' : '';
  }
  function detailTags(it) {
    return (it.categories || []).map(catTag).join('') + kindTag(it.kind) + (it.pdf ? '<span class="tag tag-accent">PDF</span>' : '');
  }
  function sourceNames(it, limit) {
    const ids = it.channels || [];
    const names = ids.map(channelShort).filter(Boolean);
    if (!names.length) return '';
    if (limit && names.length > limit) return names.slice(0, limit).join(' · ') + ' 等 ' + names.length + ' 源';
    return names.join(' · ');
  }
  function cleanField(value) {
    return String(value || '').replace(/^(报名时间|报名日期|报名方式|招聘人数|招录人数|学历要求|专业要求|年龄要求|笔试时间|考试时间|其他条件)[：:]\s*/, '').replace(/^[（(][一二三四五六七八九十]+[）)]\s*/, '').trim();
  }
  function clip(s, n) {
    s = String(s || '').replace(/\s+/g, ' ').trim();
    return s.length > n ? s.slice(0, n - 1).replace(/[，,、；;：:]$/, '') + '…' : s;
  }
  function factChips(it) {
    const fields = it.fields || {};
    const defs = [['signup', '报名'], ['headcount', '人数'], ['education', '学历']];
    const out = [];
    defs.forEach(function (d) {
      const v = fields[d[0]] ? cleanField(fields[d[0]]) : '';
      if (v && out.length < 2) {
        const short = clip(v, 25);
        out.push('<span class="fact-chip" title="' + escapeHTML(FIELD_LABELS[d[0]] + '：' + v) + '"><b>' + d[1] + '</b> ' + escapeHTML(short) + '</span>');
      }
    });
    return out.length ? '<div class="fact-row">' + out.join('') + '</div>' : '';
  }
  function noticeItemHTML(it, opts) {
    opts = opts || {};
    const d = splitDate(it.date);
    return '<a class="notice-item" href="#/n/' + encodeURIComponent(it.id) + '">' +
      '<div class="date-rail"><span class="date-day">' + escapeHTML(d.d || '--') + '</span><span class="date-month">' + escapeHTML(d.m || '--') + '月<br>' + escapeHTML(d.y) + '</span></div>' +
      '<div class="notice-body">' +
        '<h3 class="notice-title">' + escapeHTML(it.title) + '</h3>' +
        '<div class="notice-meta">' + detailTags(it) + '<span>' + escapeHTML(sourceNames(it, 2)) + '</span>' + (it.hasError ? '<span class="tag tag-accent">原文待核对</span>' : '') + '</div>' +
        (opts.summary && it.summary ? '<p class="notice-summary">' + escapeHTML(it.summary) + '</p>' : '') +
        factChips(it) +
      '</div>' +
    '</a>';
  }
  function emptyState(title, body) {
    return '<div class="empty-state"><strong>' + escapeHTML(title) + '</strong>' + escapeHTML(body || '') + '</div>';
  }
  function yearSelectHTML(id, year) { return yearSelect(id, year); }
  function sourceGroupsHTML(year) {
    let html = '';
    state.categories.forEach(function (cat) {
      const channels = state.channelDoc.channels.filter(function (c) { return c.category === cat.key; });
      const rows = channels.map(function (c) {
        const st = channelStats(c.id) || {};
        const hasFeed = !!st.has_feed;
        const ok = st.ok !== false;
        const dot = !hasFeed ? 'is-manual' : (ok ? '' : 'is-error');
        const mode = !hasFeed ? '直达' : (ok ? '自动' : '异常');
        const cnt = channelYearCount(year, c.id);
        return '<div class="source-row ' + (hasFeed && !ok ? 'is-error' : '') + '">' +
          '<span class="status-dot ' + dot + '"></span>' +
          '<a href="' + escapeHTML(safeHttpUrl(c.url) || '#') + '" target="_blank" rel="noopener noreferrer" title="' + escapeHTML(c.note || c.name) + '">' + escapeHTML(c.short || c.name) + '</a>' +
          '<span class="source-mode">' + mode + (cnt ? ' · ' + cnt : '') + '</span>' +
        '</div>';
      }).join('');
      html += '<div class="source-group">' +
        '<div class="source-group-head" style="--cat:' + escapeHTML(cat.color) + '">' +
          '<span class="mini-seal">' + escapeHTML(cat.seal) + '</span><h3>' + escapeHTML(cat.name) + '</h3><span>' + channels.length + ' 个</span>' +
        '</div>' + rows + '</div>';
    });
    return html;
  }
  function heroSearchForm(id, q, buttonText) {
    return '<form class="search-form" id="' + id + '" role="search" autocomplete="off">' +
      '<label class="sr-only" for="' + id + '-q">搜索招聘公告</label>' +
      '<input id="' + id + '-q" name="q" type="search" value="' + escapeHTML(q || '') + '" placeholder="搜索单位、岗位、专业… 如：教师 招聘" autocomplete="off" spellcheck="false">' +
      '<button type="submit" aria-label="搜索">' + ICON_SEARCH + '<span>' + escapeHTML(buttonText || '搜公告') + '</span></button>' +
    '</form>';
  }

  /* ---------- geo map ---------- */
  function flattenCoords(geometry) {
    const out = [];
    function walk(x) {
      if (!x) return;
      if (typeof x[0] === 'number' && typeof x[1] === 'number') { out.push(x); return; }
      if (Array.isArray(x)) x.forEach(walk);
    }
    walk(geometry.coordinates);
    return out;
  }
  function renderGeoMap(container) {
    if (!container) return;
    if (!state.geo || !state.geo.features) { container.innerHTML = ''; return; }
    const features = state.geo.features;
    let minLon = Infinity, maxLon = -Infinity, minLat = Infinity, maxLat = -Infinity;
    features.forEach(function (f) {
      flattenCoords(f.geometry).forEach(function (p) {
        minLon = Math.min(minLon, p[0]); maxLon = Math.max(maxLon, p[0]);
        minLat = Math.min(minLat, p[1]); maxLat = Math.max(maxLat, p[1]);
      });
    });
    if (!Number.isFinite(minLon)) { container.innerHTML = ''; return; }
    const W = 560, PAD = 24;
    const scale = (W - 2 * PAD) / (maxLon - minLon);
    const H = Math.round((maxLat - minLat) * scale + 2 * PAD);
    function project(lon, lat) { return [PAD + (lon - minLon) * scale, PAD + (maxLat - lat) * scale]; }
    let paths = '';
    const labels = [];
    features.forEach(function (f) {
      const name = f.properties && f.properties.name || '';
      const polys = (f.geometry && f.geometry.coordinates) || [];
      let d = '';
      polys.forEach(function (poly) {
        poly.forEach(function (ring) {
          if (!ring || !ring.length) return;
          d += 'M' + ring.map(function (p) { const q = project(p[0], p[1]); return q[0].toFixed(1) + ',' + q[1].toFixed(1); }).join('L') + 'Z';
        });
      });
      paths += '<path class="map-city' + (name.indexOf('沈阳') >= 0 ? ' is-cap' : '') + '" d="' + d + '" fill-rule="evenodd"><title>' + escapeHTML(name) + '</title></path>';
      let c = f.properties && f.properties.center;
      if (!c || c.length < 2) {
        const pts = flattenCoords(f.geometry);
        let x = 0, y = 0; pts.forEach(function (p) { x += p[0]; y += p[1]; });
        c = [x / pts.length, y / pts.length];
      }
      const q = project(c[0], c[1]);
      labels.push({ x: q[0], y: q[1] + 3, name: name.replace(/市$/, ''), cap: name.indexOf('沈阳') >= 0 });
    });
    const labelHtml = labels.map(function (l) {
      return '<text class="map-label' + (l.cap ? ' is-cap' : '') + '" x="' + l.x.toFixed(1) + '" y="' + l.y.toFixed(1) + '" text-anchor="middle">' + escapeHTML(l.name) + '</text>' +
        (l.cap ? '<circle class="map-cap" cx="' + l.x.toFixed(1) + '" cy="' + (l.y - 9).toFixed(1) + '" r="2.2"></circle>' : '');
    }).join('');
    container.innerHTML = '<svg viewBox="0 0 ' + W + ' ' + H + '" role="img" aria-label="辽宁省地图">' +
      '<text class="map-note" x="' + PAD + '" y="15">LIAONING · 14 市</text>' +
      paths + labelHtml + '</svg>';
  }

  /* ---------- home ---------- */
  function renderHome(params) {
    const year = normalizeYear(params && params.get('year'));
    const itemsYear = state.index.filter(function (it) { return itemYear(it) === year; });
    const latest = itemsYear.slice(0, 10);
    const todayNew = state.index.filter(function (it) { return it.date === state.today; }).length;
    const meta = state.meta || {};
    const feedTotal = (meta.feeds || []).length;
    const okFeeds = meta.okFeeds || 0;
    const autoCount = state.channelDoc.channels.filter(function (c) { const s = channelStats(c.id); return s && s.has_feed; }).length;
    const failedChannels = (meta.channels || []).filter(function (c) { return c.has_feed && c.ok === false; });
    const next = nextUpdate();
    const docket = '<aside class="docket" aria-label="监测台">' +
      '<div class="docket-head"><div><span class="eyebrow">MONITOR DESK</span><h2>监测台</h2></div><div class="stamp">每日<br>两次</div></div>' +
      '<div class="docket-date"><span>' + escapeHTML(currentDateCN()) + '</span><span>北京时间</span></div>' +
      '<div class="clock-wrap"><div class="clock-label">距下次更新</div><div class="clock" data-countdown>' + countdownText(next - Date.now()) + '</div></div>' +
      '<div class="docket-rows">' +
        '<div class="docket-row"><span>最近同步</span><span>' + escapeHTML(meta.generatedAt ? relativeSync(parseCstString(meta.generatedAt)) : '尚未同步') + '</span></div>' +
        '<div class="docket-row"><span>下次自动更新</span><span>' + escapeHTML(nextUpdateLabel()) + '</span></div>' +
        '<div class="docket-row"><span>采集源</span><span>' + okFeeds + ' / ' + feedTotal + ' 正常</span></div>' +
        '<div class="docket-row"><span>' + (year === state.currentYear ? '今年公告' : year + ' 年公告') + '</span><span>' + itemsYear.length + ' 条</span></div>' +
        '<div class="docket-row"><span>今日新增</span><span>' + (year === state.currentYear ? todayNew : 0) + ' 条</span></div>' +
      '</div>' +
      '<div class="docket-foot">每日 08:30 / 13:00 自动同步 · 公告原文链接始终保留</div>' +
    '</aside>';

    const hot = ['教师 招聘', '事业编', '护理', '选调生', '银行'].map(function (w) {
      return '<a href="' + searchHref(w, state.currentYear, 'all') + '">' + escapeHTML(w) + '</a>';
    }).join('');

    const cats = state.categories.map(function (cat) {
      const count = categoryCount(year, cat.key);
      const latestDate = itemsYear.filter(function (it) { return (it.categories || []).indexOf(cat.key) >= 0; }).map(function (it) { return it.date; }).sort().pop() || '';
      return '<a class="cat-card" href="' + categoryHref(cat.key, { year: year }) + '" style="--cat:' + escapeHTML(cat.color) + '">' +
        '<div class="cat-top"><span class="cat-seal" aria-hidden="true">' + escapeHTML(cat.seal) + '</span><span class="cat-arrow" aria-hidden="true">↗</span></div>' +
        '<span class="cat-name">' + escapeHTML(cat.name) + '</span>' +
        '<span class="cat-desc">' + escapeHTML(cat.desc) + '</span>' +
        '<div class="cat-foot"><span class="cat-count">' + count + '<small>条</small></span><span class="cat-latest">' + (latestDate ? '最近 ' + escapeHTML(latestDate.slice(5)) : '暂无公告') + '</span></div>' +
      '</a>';
    }).join('');

    const bars = state.categories.map(function (cat) {
      const count = categoryCount(year, cat.key);
      return '<a class="bar-row" href="' + categoryHref(cat.key, { year: year }) + '"><span class="bar-name">' + escapeHTML(cat.name) + '</span><span class="bar-track"><span class="bar-fill" style="width:' + Math.max(count ? 4 : 0, Math.round(count / Math.max(1, itemsYear.length) * 100)) + '%;--cat:' + escapeHTML(cat.color) + '"></span></span><span class="bar-num">' + count + '</span></a>';
    }).join('');

    const barsCard = '<div class="side-card"><h3>' + (year === state.currentYear ? '今年' : year + ' 年') + '各分类</h3><p class="side-sub">按公告分类统计 · 一条公告可能归入多个分类</p>' + bars + '</div>';
    const statusCard = '<div class="side-card"><h3>监测状态</h3><p class="side-sub">采集源最近一次运行</p>' +
      '<div class="docket-rows" style="margin-top:0;padding-top:0;border-top:0">' +
        '<div class="docket-row"><span>采集源正常</span><span>' + okFeeds + ' / ' + feedTotal + '</span></div>' +
        '<div class="docket-row"><span>自动监测渠道</span><span>' + autoCount + ' 个</span></div>' +
        '<div class="docket-row"><span>仅直达渠道</span><span>' + (state.channelDoc.channels.length - autoCount) + ' 个</span></div>' +
      '</div>' +
      (failedChannels.length ? '<p class="side-note" style="margin-top:14px"><strong>待恢复：</strong>' + escapeHTML(failedChannels.map(function (c) { return channelShort(c.id); }).join('、')) + '</p>' : '<p class="side-note" style="margin-top:14px"><strong>全部正常。</strong> 定时任务下一次会自动重试。</p>') +
    '</div>';

    const latestHtml = latest.length ? '<div class="notice-list">' + latest.map(function (it) { return noticeItemHTML(it, { summary: true }); }).join('') + '</div>' +
      '<div style="margin-top:16px"><a class="link-arrow" href="' + searchHref('', year, 'all') + '">按关键词查找全部公告</a></div>' :
      emptyState('这一年份暂无公告', '可以切换年份查看存档，或等待下一次自动同步。');

    setTitle('');
    setMain(
      '<section class="hero"><div class="frame hero-grid">' +
        '<div class="hero-copy">' +
          '<p class="kicker">辽宁省招聘公告监测</p>' +
          '<h1>盯住官方<br><em>公告</em>不漏</h1>' +
          '<p class="lede">汇总九类招聘、' + state.channelDoc.channels.length + ' 个官方渠道；每天 08:30 与 13:00 自动同步。标题之外，把报名时间、学历、专业等关键要求整理出来，并保留原文链接。</p>' +
          '<div class="hero-search">' +
            heroSearchForm('hero-search', '', '搜公告') +
            '<div class="search-suggest" id="hero-suggest" hidden></div>' +
            '<div class="hot-words"><span>大家在看</span>' + hot + '</div>' +
          '</div>' +
          '<div class="hero-stats">' +
            '<div class="stat"><div class="stat-num">' + itemsYear.length + '</div><div class="stat-label">' + (year === state.currentYear ? '今年公告' : year + ' 年公告') + '</div></div>' +
            '<div class="stat"><div class="stat-num">' + state.channelDoc.channels.length + '</div><div class="stat-label">官方渠道</div></div>' +
            '<div class="stat"><div class="stat-num">' + autoCount + '</div><div class="stat-label">自动监测</div></div>' +
            '<div class="stat"><div class="stat-num">2<span style="font-family:var(--font-sans);font-size:12px;margin-left:4px">次</span></div><div class="stat-label">每日更新</div></div>' +
          '</div>' +
        '</div>' +
        '<div class="hero-visual"><div class="map-stage" id="hero-map" aria-hidden="true"></div>' + docket + '</div>' +
      '</div></section>' +

      '<section class="section" id="categories"><div class="frame">' +
        '<div class="section-head"><div class="section-head-main"><span class="section-no">01 / CATEGORIES</span><h2>九类招聘，一屏看全</h2><p>按官方渠道的公告类别整理。默认只显示今年已发布的公告；可切换年份查看存档。</p></div><div class="section-actions">' + yearSelectHTML('home-year', year) + '</div></div>' +
        '<div class="cat-grid">' + cats + '</div>' +
      '</div></section>' +

      '<section class="section" id="latest"><div class="frame">' +
        '<div class="section-head"><div class="section-head-main"><span class="section-no">02 / LATEST</span><h2>最新发布</h2><p>按发布日期从近到远排列。标题进入详情页，可查看整理后的关键要求与官方原文。</p></div><div class="section-actions"><a class="link-arrow" href="#/?scroll=categories">按分类查看</a></div></div>' +
        '<div class="latest-grid"><div>' + latestHtml + '</div><aside class="side-col">' + barsCard + statusCard + '</aside></div>' +
      '</div></section>' +

      '<section class="section" id="sources"><div class="frame">' +
        '<div class="section-head"><div class="section-head-main"><span class="section-no">03 / SOURCES</span><h2>官方渠道总表</h2><p>全部 ' + state.channelDoc.channels.length + ' 个入口来自你提供的《辽宁省招聘公告官方发布渠道汇总》，按九类分组。</p></div><div class="section-actions"><a class="link-arrow" href="#/sources">打开渠道页</a></div></div>' +
        '<div class="source-note"><span><i class="status-dot" style="display:inline-block;width:6px;height:6px;border-radius:50%;background:var(--green);margin-right:6px"></i><strong>自动</strong>＝每日自动抓取公告</span><span><i class="status-dot is-manual" style="display:inline-block;width:6px;height:6px;border-radius:50%;border:1px solid var(--ink-3);margin-right:6px"></i><strong>直达</strong>＝仅提供官网入口（页面需登录或由脚本动态加载）</span><span><i style="display:inline-block;width:6px;height:6px;border-radius:50%;background:var(--red);margin-right:6px"></i><strong>异常</strong>＝本次抓取失败，保留上次数据</span><span>带数字为 ' + year + ' 年该渠道收录条数</span></div>' +
        '<div class="source-groups">' + sourceGroupsHTML(year) + '</div>' +
      '</div></section>'
    );

    const yearSel = nodeQuery('#home-year');
    if (yearSel) yearSel.addEventListener('change', function () {
      location.hash = '#/?year=' + encodeURIComponent(yearSel.value) + '&scroll=categories';
    });
    const mapBox = nodeQuery('#hero-map');
    if (mapBox) renderGeoMap(mapBox);
    bindHeroSearch();
    const scroll = params && params.get('scroll');
    if (scroll === 'categories' || scroll === 'latest' || scroll === 'sources') {
      requestAnimationFrame(function () {
        const el = document.getElementById(scroll);
        if (el) el.scrollIntoView({ behavior: 'smooth', block: 'start' });
      });
    }
  }

  function bindHeroSearch() {
    const form = nodeQuery('#hero-search');
    const input = nodeQuery('#hero-search-q');
    const panel = nodeQuery('#hero-suggest');
    if (!form || !input || !panel) return;
    function hide() { panel.hidden = true; panel.innerHTML = ''; }
    function renderSuggest() {
      const q = input.value.trim();
      const tokens = tokenize(q);
      if (!tokens.length) { hide(); return; }
      const all = state.index.filter(function (it) {
        return tokens.every(function (t) { return it._hay.indexOf(t) >= 0; });
      }).sort(function (a, b) {
        const sa = tokens.reduce(function (n, t) { return n + (a._title.indexOf(t) >= 0 ? 10 : 1); }, 0);
        const sb = tokens.reduce(function (n, t) { return n + (b._title.indexOf(t) >= 0 ? 10 : 1); }, 0);
        return sb - sa || (a.date < b.date ? 1 : -1);
      });
      const items = all.slice(0, 6);
      let html = '<div class="suggest-head"><span>标题 / 摘要匹配</span><span>' + (q ? '共 ' + all.length + ' 条，显示前 ' + Math.min(all.length, 6) + ' 条' : '') + '</span></div>';
      if (!items.length) {
        html += '<div class="suggest-item"><span class="suggest-title">没有直接匹配的公告</span><span class="suggest-meta">换个关键词，或到搜索页查看全部年份</span></div>';
      } else {
        html += items.map(function (it) {
          return '<a class="suggest-item" href="#/n/' + encodeURIComponent(it.id) + '"><span class="suggest-title">' + highlight(it.title, tokens) + '</span><span class="suggest-meta"><span>' + escapeHTML((it.categories || []).map(catName).join(' / ')) + '</span><span>·</span><span>' + escapeHTML(it.date) + '</span><span>·</span><span>' + escapeHTML(sourceNames(it, 1)) + '</span></span></a>';
        }).join('');
      }
      html += '<a class="suggest-all" href="' + searchHref(q, 'all', 'all') + '">用“' + escapeHTML(clip(q, 16)) + '”搜索全部公告 →</a>';
      panel.innerHTML = html;
      panel.hidden = false;
    }
    input.addEventListener('input', debounce(renderSuggest, 90));
    input.addEventListener('focus', function () { if (input.value.trim()) renderSuggest(); });
    input.addEventListener('keydown', function (e) { if (e.key === 'Escape') hide(); });
    form.addEventListener('submit', function (e) {
      e.preventDefault();
      const q = input.value.trim();
      if (!q) { input.focus(); return; }
      hide();
      navigate(searchHref(q, state.currentYear, 'all'));
    });
  }

  /* ---------- category page ---------- */
  function renderCategory(key, params) {
    const cat = state.categoryMap.get(key);
    if (!cat) { renderNotFound(); return; }
    const year = normalizeYear(params && params.get('year'));
    const baseItems = state.index.filter(function (it) { return itemYear(it) === year && (it.categories || []).indexOf(key) >= 0; });
    const channels = state.channelDoc.channels.filter(function (c) { return c.category === key; });
    const src = params && params.get('src') ? params.get('src') : 'all';
    const q = params && params.get('q') ? params.get('q') : '';
    const chanCounts = new Map();
    baseItems.forEach(function (it) { (it.channels || []).forEach(function (id) { chanCounts.set(id, (chanCounts.get(id) || 0) + 1); }); });
    state.catView = { key: key, year: year, src: channels.some(function (c) { return c.id === src; }) ? src : 'all', q: q, items: baseItems, chanCounts: chanCounts };
    const v = state.catView;
    const latestDate = baseItems.map(function (it) { return it.date; }).sort().pop() || '';
    const autoCount = channels.filter(function (c) { const s = channelStats(c.id); return s && s.has_feed; }).length;
    setTitle(cat.name);
    const crumbs = '<div class="frame"><nav class="breadcrumbs" aria-label="面包屑"><a href="#/">首页</a><span class="sep">/</span><a href="#/?scroll=categories">九类招聘</a><span class="sep">/</span><span>' + escapeHTML(cat.name) + '</span></nav></div>';
    const chips = '<button class="chip' + (v.src === 'all' ? ' is-active' : '') + '" type="button" data-cat-src="all" aria-pressed="' + (v.src === 'all') + '">全部渠道 <span class="c">' + baseItems.length + '</span></button>' +
      channels.map(function (c) {
        return '<button class="chip' + (v.src === c.id ? ' is-active' : '') + '" type="button" data-cat-src="' + escapeHTML(c.id) + '" aria-pressed="' + (v.src === c.id) + '">' + escapeHTML(c.short || c.name) + ' <span class="c">' + (chanCounts.get(c.id) || 0) + '</span></button>';
      }).join('');
    const sourceCards = channels.map(function (c) {
      const st = channelStats(c.id) || {};
      const mode = !st.has_feed ? '直达' : (st.ok === false ? '异常' : '自动');
      return '<div class="source-card"><a href="' + escapeHTML(safeHttpUrl(c.url) || '#') + '" target="_blank" rel="noopener noreferrer" title="' + escapeHTML(c.note || c.name) + '">' + escapeHTML(c.short || c.name) + '</a><div class="sc-meta"><span>' + (mode === '自动' ? '自动监测' : mode === '异常' ? '采集异常' : '仅直达') + '</span><span>· 今年 ' + channelYearCount(year, c.id) + ' 条</span><span class="sc-mode">' + mode + '</span></div></div>';
    }).join('');
    setMain(
      crumbs +
      '<section class="cat-band" style="--cat:' + escapeHTML(cat.color) + '">' +
        '<div class="frame cat-band-inner">' +
          '<div class="cat-band-seal" aria-hidden="true">' + escapeHTML(cat.seal) + '</div>' +
          '<div><div class="band-kicker">CATEGORY · ' + year + '</div><h1>' + escapeHTML(cat.name) + '</h1><p>' + escapeHTML(cat.desc) + ' · ' + year + ' 年已发布 ' + baseItems.length + ' 条公告</p></div>' +
          '<div class="cat-band-stats">' +
            '<div class="cat-band-stat"><span class="n">' + baseItems.length + '</span><span class="l">' + (year === state.currentYear ? '今年公告' : year + ' 年公告') + '</span></div>' +
            '<div class="cat-band-stat"><span class="n">' + channels.length + '</span><span class="l">官方渠道</span></div>' +
            '<div class="cat-band-stat"><span class="n">' + autoCount + '</span><span class="l">自动监测</span></div>' +
            '<div class="cat-band-stat"><span class="n">' + (latestDate ? escapeHTML(latestDate.slice(5)) : '—') + '</span><span class="l">最近发布</span></div>' +
          '</div>' +
        '</div><div class="cat-band-ghost" aria-hidden="true">' + escapeHTML(cat.seal) + '</div>' +
      '</section>' +
      '<div class="frame"><div class="cat-layout">' +
        '<div>' +
          '<div class="list-controls">' +
            '<form class="inline-search" id="cat-search" role="search" autocomplete="off"><label class="sr-only" for="cat-q">在本分类中检索</label><input id="cat-q" type="search" value="' + escapeHTML(q) + '" placeholder="在本分类中检索标题、专业、学历…" autocomplete="off"><button type="submit" aria-label="检索">' + ICON_SEARCH + '</button></form>' +
            '<div class="control-count" id="cat-count"></div>' +
            '<div>' + yearSelect('cat-year', year) + '</div>' +
          '</div>' +
          '<div class="chip-row" id="cat-chips" role="group" aria-label="按渠道筛选">' + chips + '</div>' +
          '<div class="notice-list cat-list" id="cat-list"></div>' +
        '</div>' +
        '<aside class="cat-side"><div class="side-sticky">' +
          '<div class="side-card"><div class="side-title"><span>该分类官方渠道</span><small>' + channels.length + ' 个入口</small></div><div class="source-cards">' + sourceCards + '</div></div>' +
          '<div class="about-box"><h3>阅读提示</h3><p>本页只显示所选年份发布的公告，标题来自官方渠道。</p><ul class="about-list"><li>点击标题进入详情，查看关键要求与官方原文。</li><li>“自动”表示每天自动抓取；“直达”需前往官网查看。</li><li>信息由程序整理，最终以官方原文为准。</li></ul></div>' +
        '</div></aside>' +
      '</div></div>'
    );
    bindCategoryEvents();
    renderCategoryList();
  }

  function renderCategoryList() {
    const v = state.catView;
    if (!v) return;
    const listEl = nodeQuery('#cat-list');
    const countEl = nodeQuery('#cat-count');
    if (!listEl || !countEl) return;
    const tokens = tokenize(v.q);
    let items = v.items.filter(function (it) {
      if (v.src !== 'all' && (it.channels || []).indexOf(v.src) < 0) return false;
      if (!tokens.length) return true;
      const hay = [it.title, it.summary, it.kind, (it.channels || []).map(channelShort).join(' '), (it.fields ? Object.keys(it.fields).map(function (k) { return it.fields[k]; }).join(' ') : '')].join(' ').toLowerCase();
      return tokens.every(function (t) { return hay.indexOf(t) >= 0; });
    });
    countEl.textContent = (v.src !== 'all' || tokens.length) ? '筛选 ' + items.length + ' / ' + v.items.length + ' 条' : '共 ' + v.items.length + ' 条';
    if (!items.length) {
      listEl.innerHTML = v.items.length
        ? emptyState('没有匹配的公告', '换个关键词，或恢复“全部渠道”再试。')
        : emptyState('这一年份暂无公告', '可以切换年份查看存档，或等待下一次自动同步。');
    } else {
      listEl.innerHTML = items.map(function (it) { return noticeItemHTML(it, { summary: false }); }).join('');
    }
    updateCategoryURL();
  }

  function updateCategoryURL() {
    const v = state.catView;
    if (!v) return;
    const opts = {};
    if (v.year !== state.currentYear) opts.year = v.year;
    if (v.src !== 'all') opts.src = v.src;
    if (v.q) opts.q = v.q;
    const hash = '#/c/' + encodeURIComponent(v.key) + queryString(opts);
    if (location.hash !== hash) history.replaceState(null, '', hash);
  }

  function bindCategoryEvents() {
    const v = state.catView;
    if (!v) return;
    const form = nodeQuery('#cat-search');
    const input = nodeQuery('#cat-q');
    if (form && input) {
      const apply = function () { v.q = input.value.trim(); renderCategoryList(); };
      input.addEventListener('input', debounce(apply, 130));
      form.addEventListener('submit', function (e) { e.preventDefault(); apply(); });
    }
    const chips = nodeQuery('#cat-chips');
    if (chips) {
      chips.addEventListener('click', function (e) {
        const btn = e.target.closest('[data-cat-src]');
        if (!btn) return;
        v.src = btn.getAttribute('data-cat-src');
        nodeQueryAll('.chip', chips).forEach(function (b) {
          const active = b.getAttribute('data-cat-src') === v.src;
          b.classList.toggle('is-active', active);
          b.setAttribute('aria-pressed', active ? 'true' : 'false');
        });
        renderCategoryList();
      });
    }
    const yearSel = nodeQuery('#cat-year');
    if (yearSel) yearSel.addEventListener('change', function () {
      const opts = { year: yearSel.value };
      if (v.src !== 'all') opts.src = v.src;
      if (v.q) opts.q = v.q;
      location.hash = categoryHref(v.key, opts);
    });
  }

  /* ---------- sources page ---------- */
  function renderSources() {
    const year = state.currentYear;
    const meta = state.meta || {};
    const chs = state.channelDoc.channels;
    const auto = chs.filter(function (c) { const s = channelStats(c.id); return s && s.has_feed; });
    const manual = chs.length - auto.length;
    const failed = (meta.failedFeeds || []).length;
    setTitle('官方渠道');
    setMain(
      '<div class="frame"><div class="search-page-head" style="border-bottom:0;padding-bottom:18px">' +
        '<p class="kicker">OFFICIAL SOURCES</p>' +
        '<h1>官方渠道</h1>' +
        '<p>' + chs.length + ' 个入口，来自《辽宁省招聘公告官方发布渠道汇总》。' + auto.length + ' 个渠道接入自动监测，' + manual + ' 个仅提供直达入口；采集源最近一次运行有 ' + (meta.okFeeds || 0) + ' / ' + (meta.feeds || []).length + ' 个正常。</p>' +
      '</div>' +
      '<div class="source-note"><span><strong>自动</strong>＝每日自动抓取公告</span><span><strong>直达</strong>＝仅提供官网入口（页面需登录或由脚本动态加载）</span><span><strong>异常</strong>＝本次抓取失败，保留上次数据</span><span>数字为 ' + year + ' 年该渠道收录条数</span></div>' +
      '<div class="source-groups source-groups-2">' + sourceGroupsHTML(year) + '</div>' +
      '<p class="disclaimer" style="margin:20px 0 46px;max-width:80ch">官方渠道的招考信息可能随时调整；请以各渠道页面当前显示为准。本站只汇总公开信息，不代替官方发布，也不提供报名服务。</p>' +
      '</div>'
    );
  }

  /* ---------- detail page ---------- */
  async function renderDetail(id, token) {
    setMain('<div class="loading">正在整理公告…</div>');
    let d;
    try {
      d = await fetchJSON('data/n/' + encodeURIComponent(id) + '.json');
    } catch (e) {
      if (token === state.routeToken) setMain('<div class="frame">' + emptyState('没有找到这条公告', '链接可能已失效，请返回分类页重新选择。') + '</div>');
      return;
    }
    if (token !== state.routeToken) return;
    const fields = d.fields || {};
    const present = FIELD_ORDER.filter(function (k) { return fields[k]; });
    const keyItems = present.map(function (k) {
      return '<div class="key-item' + (k === 'other' ? ' key-wide' : '') + '"><dt>' + escapeHTML(FIELD_LABELS[k] || k) + '</dt><dd>' + escapeHTML(fields[k]) + '</dd></div>';
    }).join('');
    const keyHtml = present.length
      ? '<dl class="key-grid">' + keyItems + '</dl>'
      : '<div class="key-empty">' + (d.pdf ? '这条公告以 PDF 原文发布，暂未自动抽取岗位条件；请点击右侧“查看官方原文”阅读完整要求。' : '公告正文可能以图片或附件形式发布，自动整理没有识别到文字岗位条件。请点击“查看官方原文”查看完整要求。') + '</div>';
    const attachments = (d.attachments || []).filter(function (a) { return safeHttpUrl(a.url); });
    const attachHtml = attachments.length ? '<div class="detail-section"><h2 class="detail-section-title">附件 <small>' + attachments.length + ' 个文件</small></h2><ul class="attach-list">' + attachments.map(function (a) {
      const fromName = String(a.name || '').match(/\.([A-Za-z0-9]{1,5})$/);
      const fromUrl = (String(a.url || '').split('?')[0].split('.').pop() || '');
      let ext = String(fromName ? fromName[1] : fromUrl).toUpperCase();
      if (ext.length > 5 || ext.indexOf('/') >= 0) ext = 'FILE';
      return '<li><a href="' + escapeHTML(a.url) + '" target="_blank" rel="noopener noreferrer"><span class="attach-ext">' + escapeHTML(ext) + '</span><span class="attach-name">' + escapeHTML(a.name || '附件') + '</span><span class="attach-arrow" aria-hidden="true">↗</span></a></li>';
    }).join('') + '</ul></div>' : '';
    const rawHtml = d.body ? '<div class="detail-section"><h2 class="detail-section-title">公告原文摘录 <small>自动采集，完整内容以官方页面为准</small></h2><details class="raw-body"><summary>展开查看原文摘录</summary><div class="raw-text">' + escapeHTML(d.body) + '</div></details></div>' : '';
    const primaryCat = (d.categories || [])[0] || '';
    const year = d.year || (d.date ? Number(d.date.slice(0, 4)) : state.currentYear);
    const sourceLinks = (d.channels || []).map(function (cid) {
      const c = channelDoc(cid);
      if (!c) return '';
      return '<a href="' + escapeHTML(safeHttpUrl(c.url) || '#') + '" target="_blank" rel="noopener noreferrer">' + escapeHTML(c.short || c.name) + '<small>' + escapeHTML(c.name) + '</small></a>';
    }).join('');
    const related = state.index.filter(function (it) {
      return it.id !== d.id && itemYear(it) === year && (d.categories || []).some(function (c) { return (it.categories || []).indexOf(c) >= 0; });
    }).slice(0, 4).map(function (it) {
      return '<div class="source-card"><a href="#/n/' + encodeURIComponent(it.id) + '">' + escapeHTML(it.title) + '</a><div class="sc-meta"><span>' + escapeHTML(it.date) + '</span><span class="sc-mode">' + escapeHTML(it.kind || '公告') + '</span></div></div>';
    }).join('');
    const errBanner = d.detailError ? '<div class="detail-error">自动整理失败：' + escapeHTML(d.detailError) + '。请以官方原文为准。</div>' : '';
    setTitle(d.title);
    setMain(
      '<div class="frame"><nav class="breadcrumbs" aria-label="面包屑"><a href="#/">首页</a><span class="sep">/</span><a href="#/?scroll=categories">九类招聘</a>' + (primaryCat ? '<span class="sep">/</span><a href="' + categoryHref(primaryCat, { year: year }) + '">' + escapeHTML(catName(primaryCat)) + '</a>' : '') + '<span class="sep">/</span><span>公告</span></nav></div>' +
      '<div class="frame detail-shell">' +
        '<article>' +
          '<header class="detail-head">' +
            '<div class="detail-tags">' + detailTags(d) + '</div>' +
            '<h1>' + escapeHTML(d.title) + '</h1>' +
            '<div class="detail-meta"><span>' + escapeHTML(dateCN(d.date)) + '</span><span class="dot-sep"></span><span>' + escapeHTML(sourceNames(d)) + '</span>' + (d.fetchedAt ? '<span class="dot-sep"></span><span>整理于 ' + escapeHTML(d.fetchedAt.slice(5, 16)) + '</span>' : '') + '</div>' +
            '<div class="detail-actions">' +
              (safeHttpUrl(d.url) ? '<a class="btn btn-red" href="' + escapeHTML(d.url) + '" target="_blank" rel="noopener noreferrer">' + ICON_EXTERNAL + '查看官方原文</a>' : '') +
              '<a class="btn btn-ghost" href="' + (primaryCat ? categoryHref(primaryCat, { year: year }) : '#/?scroll=categories') + '">返回分类</a>' +
            '</div>' +
            errBanner +
          '</header>' +
          '<section class="detail-section"><div class="key-card">' +
            '<div class="key-card-head"><div><h2>关键信息</h2><p>从公告原文中抽取，用来看清门槛与时间。</p></div><span class="auto-stamp">自动抽取</span></div>' +
            (d.summary ? '<p class="key-summary">' + escapeHTML(d.summary) + '</p>' : '') +
            keyHtml +
            '<p class="key-foot">以上字段由程序按公告原文抽取，可能不完整或与原文表述有差异；报名条件、时间与资格以官方原文为准。</p>' +
          '</div></section>' +
          attachHtml +
          rawHtml +
        '</article>' +
        '<aside class="detail-side"><div class="side-sticky">' +
          '<div class="link-card"><h3>官方原文</h3><p>完整公告、附件和最新变更都在原发布页面。建议报名前再核对一次。</p>' +
            (safeHttpUrl(d.url) ? '<a class="btn btn-red" href="' + escapeHTML(d.url) + '" target="_blank" rel="noopener noreferrer">' + ICON_EXTERNAL + '打开原发布页</a>' : '') +
            '<div class="detail-source">' + sourceLinks + '</div>' +
          '</div>' +
          (related ? '<div class="side-card"><div class="side-title"><span>同类最新</span><small>' + (primaryCat ? escapeHTML(catName(primaryCat)) : '') + '</small></div><div class="source-cards">' + related + '</div></div>' : '') +
          '<p class="disclaimer">本页是信息整理，不是官方发布。若原文与本页不一致，以官方原文为准。</p>' +
        '</div></aside>' +
      '</div>'
    );
  }

  /* ---------- search page ---------- */
  function loadSearchIndex() {
    if (state.searchItems) return Promise.resolve(state.searchItems);
    if (!state.searchPromise) {
      state.searchPromise = fetchJSON('data/search.json').then(function (d) {
        state.searchItems = (d.items || []).map(function (it) {
          const cats = (it.categories || []).map(catName).join(' ');
          const chs = (it.channels || []).map(channelShort).join(' ');
          const hay = [it.title, it.text, cats, chs].join(' ').toLowerCase();
          return Object.assign({}, it, { _hay: hay, _title: (it.title || '').toLowerCase() });
        });
        return state.searchItems;
      }).catch(function (e) { state.searchPromise = null; throw e; });
    }
    return state.searchPromise;
  }

  async function renderSearch(params, token) {
    const q0 = params && params.get('q') ? params.get('q') : '';
    let year0 = params && params.get('year') ? params.get('year') : String(state.currentYear);
    if (year0 !== 'all') year0 = String(normalizeYear(year0));
    const cat0 = params && params.get('cat') && state.categoryMap.has(params.get('cat')) ? params.get('cat') : 'all';
    setTitle('搜索公告');
    setMain('<div class="loading">正在载入搜索索引…</div>');
    try { await loadSearchIndex(); } catch (e) { if (token === state.routeToken) setMain('<div class="frame">' + emptyState('搜索索引载入失败', '请刷新页面重试。') + '</div>'); return; }
    if (token !== state.routeToken) return;
    state.searchView = { q: q0, year: year0, cat: cat0 };
    const years = availableYears();
    const options = ['<option value="all"' + (year0 === 'all' ? ' selected' : '') + '>全部年份</option>'].concat(years.map(function (y) {
      return '<option value="' + y + '"' + (String(y) === year0 ? ' selected' : '') + '>' + (y === state.currentYear ? '今年（' + y + '）' : y + ' 年') + '</option>';
    })).join('');
    const chipButtons = ['<button class="chip' + (cat0 === 'all' ? ' is-active' : '') + '" type="button" data-search-cat="all" aria-pressed="' + (cat0 === 'all') + '">全部 <span class="c"></span></button>'].concat(state.categories.map(function (c) {
      return '<button class="chip' + (cat0 === c.key ? ' is-active' : '') + '" type="button" data-search-cat="' + escapeHTML(c.key) + '" aria-pressed="' + (cat0 === c.key) + '">' + escapeHTML(c.name) + ' <span class="c"></span></button>';
    })).join('');
    setMain(
      '<div class="frame"><div class="search-page-head">' +
        '<p class="kicker">SEARCH</p>' +
        '<h1>搜公告</h1>' +
        '<p>按标题、单位、专业、学历及正文关键词检索。多个关键词用空格隔开，需同时匹配。</p>' +
        '<div class="search-page-form">' + heroSearchForm('search-form', q0, '搜索') + '</div>' +
        '<div class="hot-words" style="margin-top:14px"><span>试试</span>' + ['教师', '事业编', '护理', '计算机', '选调生', '银行'].map(function (w) { return '<button type="button" data-search-term="' + escapeHTML(w) + '">' + escapeHTML(w) + '</button>'; }).join('') + '</div>' +
      '</div>' +
      '<div class="search-page-tools">' +
        '<div class="chip-row" id="search-chips" role="group" aria-label="按分类筛选">' + chipButtons + '</div>' +
        '<div style="margin-left:auto"><label class="sr-only" for="search-year">年份</label><select class="select" id="search-year">' + options + '</select></div>' +
      '</div>' +
      '<div id="search-results"></div>' +
      '</div>'
    );
    bindSearchEvents();
    updateSearchChips();
    renderSearchResults();
  }

  function searchUrl() {
    const v = state.searchView;
    const opts = {};
    if (v.q) opts.q = v.q;
    if (v.year !== String(state.currentYear)) opts.year = v.year;
    if (v.cat !== 'all') opts.cat = v.cat;
    return '#/search' + queryString(opts);
  }
  function applySearchUrl() {
    const h = searchUrl();
    if (location.hash !== h) history.replaceState(null, '', h);
  }
  function updateSearchChips() {
    const v = state.searchView;
    if (!v || !state.searchItems) return;
    const tokens = tokenize(v.q);
    const base = state.searchItems.filter(function (it) {
      if (v.year !== 'all' && String(it.year) !== v.year) return false;
      if (!tokens.length) return true;
      return tokens.every(function (t) { return it._hay.indexOf(t) >= 0; });
    });
    const counts = { all: base.length };
    state.categories.forEach(function (c) { counts[c.key] = 0; });
    base.forEach(function (it) { (it.categories || []).forEach(function (c) { if (counts[c] !== undefined) counts[c]++; }); });
    nodeQueryAll('#search-chips [data-search-cat]').forEach(function (btn) {
      const key = btn.getAttribute('data-search-cat');
      const span = btn.querySelector('.c');
      if (span) span.textContent = counts[key] || 0;
      const active = key === v.cat;
      btn.classList.toggle('is-active', active);
      btn.setAttribute('aria-pressed', active ? 'true' : 'false');
    });
  }
  function resultScore(it, tokens) {
    let s = 0;
    tokens.forEach(function (t) {
      if (it._title.indexOf(t) >= 0) s += 10;
      else if (it._hay.indexOf(t) >= 0) s += 2;
    });
    return s;
  }
  function makeSnippet(it, tokens) {
    const title = it.title || '';
    let text = String(it.text || '').replace(/\s+/g, ' ').trim();
    if (!text) return '';
    if (tokens.length) {
      const lower = text.toLowerCase();
      let pos = -1;
      for (const t of tokens) { const p = lower.indexOf(t); if (p >= 0 && (pos < 0 || p < pos)) pos = p; }
      if (pos > title.length + 20) text = text.slice(Math.max(0, pos - 60), pos + 150);
      else text = text.slice(0, 200);
    } else {
      text = text.slice(0, 200);
    }
    return clip(text, 190);
  }
  function renderSearchResults() {
    const v = state.searchView;
    const box = nodeQuery('#search-results');
    if (!v || !box || !state.searchItems) return;
    const tokens = tokenize(v.q);
    let results = state.searchItems.filter(function (it) {
      if (v.year !== 'all' && String(it.year) !== v.year) return false;
      if (v.cat !== 'all' && (it.categories || []).indexOf(v.cat) < 0) return false;
      if (!tokens.length) return true;
      return tokens.every(function (t) { return it._hay.indexOf(t) >= 0; });
    });
    if (tokens.length) {
      results.sort(function (a, b) {
        return resultScore(b, tokens) - resultScore(a, tokens) || (a.date < b.date ? 1 : -1);
      });
    }
    if (!tokens.length) {
      const browse = results.slice(0, 8);
      box.innerHTML = '<div class="result-head"><h2>先看最新公告</h2><span class="result-count">输入关键词即可精确检索</span></div>' +
        (browse.length ? '<div class="notice-list">' + browse.map(function (it) {
          const idx = state.indexById.get(it.id);
          return idx ? noticeItemHTML(idx, { summary: true }) : '';
        }).join('') + '</div>' : emptyState('暂无公告', '可以切换年份或分类再试。'));
      return;
    }
    if (!results.length) {
      box.innerHTML = '<div class="result-head"><h2>搜索结果</h2><span class="result-count">0 条</span></div>' +
        emptyState('没有找到匹配的公告', '换一个关键词，或把年份改为“全部年份”再试。');
      return;
    }
    const shown = results.slice(0, 100);
    box.innerHTML = '<div class="result-head"><h2>搜索结果</h2><span class="result-count">共 ' + results.length + ' 条' + (results.length > shown.length ? '，显示前 ' + shown.length + ' 条' : '') + '</span></div>' +
      '<div class="notice-list">' + shown.map(function (it) {
        const idx = state.indexById.get(it.id);
        if (!idx) return '';
        const date = splitDate(it.date);
        return '<a class="notice-item" href="#/n/' + encodeURIComponent(it.id) + '">' +
          '<div class="date-rail"><span class="date-day">' + escapeHTML(date.d || '--') + '</span><span class="date-month">' + escapeHTML(date.m || '--') + '月<br>' + escapeHTML(date.y) + '</span></div>' +
          '<div class="notice-body">' +
            '<h3 class="notice-title">' + highlight(it.title, tokens) + '</h3>' +
            '<div class="notice-meta">' + detailTags(idx) + '<span>' + escapeHTML(sourceNames(idx, 2)) + '</span></div>' +
            '<p class="result-snip">' + highlight(makeSnippet(it, tokens), tokens) + '</p>' +
            factChips(idx) +
          '</div>' +
        '</a>';
      }).join('') + '</div>';
  }
  function bindSearchEvents() {
    const form = nodeQuery('#search-form');
    const input = nodeQuery('#search-form-q');
    const yearSel = nodeQuery('#search-year');
    const chips = nodeQuery('#search-chips');
    if (form && input) {
      const apply = function () {
        state.searchView.q = input.value.trim();
        updateSearchChips();
        renderSearchResults();
        applySearchUrl();
      };
      input.addEventListener('input', debounce(apply, 150));
      form.addEventListener('submit', function (e) { e.preventDefault(); apply(); input.focus(); });
    }
    if (yearSel) yearSel.addEventListener('change', function () {
      state.searchView.year = yearSel.value;
      updateSearchChips();
      renderSearchResults();
      applySearchUrl();
    });
    if (chips) chips.addEventListener('click', function (e) {
      const btn = e.target.closest('[data-search-cat]');
      if (!btn) return;
      state.searchView.cat = btn.getAttribute('data-search-cat');
      updateSearchChips();
      renderSearchResults();
      applySearchUrl();
    });
    nodeQueryAll('[data-search-term]').forEach(function (btn) {
      btn.addEventListener('click', function () {
        const q = btn.getAttribute('data-search-term');
        if (input) { input.value = q; input.focus(); }
        state.searchView.q = q;
        updateSearchChips();
        renderSearchResults();
        applySearchUrl();
      });
    });
  }

  /* ---------- 404 / errors ---------- */
  function renderNotFound() {
    setTitle('页面不存在');
    setMain('<div class="frame" style="padding-top:60px;padding-bottom:80px">' + emptyState('页面不存在', '请返回首页，或从九类招聘重新进入。') + '<p style="text-align:center;margin-top:18px"><a class="link-arrow" href="#/">回首页</a></p></div>');
  }

  /* ---------- routing ---------- */
  function parseHash() {
    const raw = String(location.hash || '').replace(/^#\/?/, '');
    const idx = raw.indexOf('?');
    const path = (idx >= 0 ? raw.slice(0, idx) : raw);
    const query = idx >= 0 ? raw.slice(idx + 1) : '';
    return { path: path, params: new URLSearchParams(query) };
  }

  function handleRoute() {
    const parsed = parseHash();
    const path = parsed.path;
    const params = parsed.params;
    const token = ++state.routeToken;
    closeMobileNav();
    let active = 'home';
    if (path === 'sources') active = 'sources';
    else if (path === 'search') active = 'search';
    else if (path.charAt(0) === 'c' || path.charAt(0) === 'n') active = 'categories';
    else if (path === '') {
      const scroll = params.get('scroll');
      if (scroll === 'latest') active = 'latest';
      else if (scroll === 'categories' || scroll === 'sources') active = 'categories';
    }
    state.navActive = active;
    renderHeader();
    if (path === '') {
      window.scrollTo({ top: 0, behavior: 'auto' });
      renderHome(params);
      if (!params.get('scroll')) window.scrollTo(0, 0);
    } else if (path === 'sources') {
      window.scrollTo(0, 0);
      renderSources();
    } else if (path === 'search') {
      window.scrollTo(0, 0);
      renderSearch(params, token);
    } else if (path.indexOf('c/') === 0) {
      window.scrollTo(0, 0);
      renderCategory(decodeURIComponent(path.slice(2)), params);
    } else if (path.indexOf('n/') === 0) {
      window.scrollTo(0, 0);
      renderDetail(decodeURIComponent(path.slice(2)), token);
    } else {
      renderNotFound();
    }
    if (token === state.routeToken) renderFooter();
  }

  function closeMobileNav() {
    const nav = nodeQuery('#primary-nav');
    const btn = nodeQuery('[data-nav-toggle]');
    if (nav) nav.classList.remove('is-open');
    if (btn) btn.setAttribute('aria-expanded', 'false');
  }

  /* ---------- boot ---------- */
  function fetchJSON(url) {
    return fetch(url, { cache: 'no-cache' }).then(function (r) {
      if (!r.ok) throw new Error('HTTP ' + r.status);
      return r.json();
    });
  }

  async function boot() {
    const p = cstParts(Date.now());
    state.currentYear = p.y;
    state.today = cstToday(Date.now());
    renderHeader();
    setMain('<div class="loading">正在载入公告数据…</div>');
    try {
      const results = await Promise.all([
        fetchJSON('data/meta.json'),
        fetchJSON('data/channels.json'),
        fetchJSON('data/index.json'),
        fetchJSON('assets/liaoning.geo.json').catch(function () { return null; })
      ]);
      state.meta = results[0];
      state.channelDoc = results[1];
      state.indexJson = results[2];
      state.geo = results[3];
      buildCaches();
      window.addEventListener('hashchange', handleRoute);
      document.addEventListener('click', function (e) {
        if (!e.target.closest('.hero-search')) {
          const panel = document.querySelector('#hero-suggest');
          if (panel && !panel.hidden) { panel.hidden = true; panel.innerHTML = ''; }
        }
        if (!e.target.closest('.site-header')) closeMobileNav();
        const toggle = e.target.closest('[data-nav-toggle]');
        if (toggle) {
          const nav = document.querySelector('#primary-nav');
          if (nav) {
            const open = nav.classList.toggle('is-open');
            toggle.setAttribute('aria-expanded', open ? 'true' : 'false');
            toggle.setAttribute('aria-label', open ? '关闭导航' : '打开导航');
          }
        }
      });
      document.addEventListener('keydown', function (e) {
        if (e.key === 'Escape') {
          closeMobileNav();
          const panel = document.querySelector('#hero-suggest');
          if (panel) { panel.hidden = true; panel.innerHTML = ''; }
        }
      });
      setInterval(function () {
        const now = Date.now();
        const next = nextUpdate(now);
        const cd = countdownText(next - now);
        nodeQueryAll('[data-countdown]').forEach(function (el) { el.textContent = cd; });
      }, 1000);
      if (!location.hash) history.replaceState(null, '', '#/');
      handleRoute();
    } catch (e) {
      setMain('<div class="frame" style="padding-top:60px;padding-bottom:80px">' + emptyState('数据载入失败', '请检查网络后刷新页面。页面数据位于 data/ 目录。') + '<p style="text-align:center;margin-top:18px;color:var(--ink-3);font-size:12px">' + escapeHTML(String(e && e.message || e)) + '</p></div>');
      renderFooter();
    }
  }

  boot();
})();
