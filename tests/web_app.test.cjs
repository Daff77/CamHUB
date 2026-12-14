const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

function createHarness() {
  const source = fs.readFileSync(path.join(__dirname, '..', 'web', 'app.js'), 'utf8');
  const fetchCalls = [];
  const docListeners = {};
  const winListeners = {};
  const elements = new Map();

  function makeEl(id, tag = 'DIV') {
    const attrs = {};
    const cls = new Set();
    const listeners = {};
    const el = {
      id,
      tagName: tag,
      hidden: id !== 'v-live',
      innerHTML: '',
      textContent: '',
      value: '',
      _src: '',
      naturalWidth: 0,
      complete: true,
      dataset: {},
      style: { setProperty() {}, removeProperty() {} },
      children: [],
      firstElementChild: null,
      open: false,
      isConnected: true,
      get src() { return this._src; },
      set src(v) { this._src = String(v); attrs.src = this._src; },
      classList: {
        add: (...c) => c.forEach((x) => cls.add(x)),
        remove: (...c) => c.forEach((x) => cls.delete(x)),
        toggle: (c) => (cls.has(c) ? cls.delete(c) : cls.add(c)),
        contains: (c) => cls.has(c),
      },
      setAttribute(k, v) { attrs[k] = String(v); if (k === 'id') id = v; },
      getAttribute(k) { return attrs[k] ?? null; },
      removeAttribute(k) { delete attrs[k]; },
      querySelectorAll: () => [],
      querySelector: () => null,
      closest: (sel) => (sel === '[hidden]' && el.hidden ? el : null),
      getBoundingClientRect: () => ({ width: 80, height: 24, left: 0, top: 0 }),
      addEventListener: (ev, fn) => { listeners[ev] = listeners[ev] || []; listeners[ev].push(fn); },
      showModal() { this.open = true; },
      close() {
        this.open = false;
        (listeners.close || []).forEach((fn) => fn({ target: el }));
      },
    };
    if (id) elements.set(`#${id}`, el);
    return el;
  }

  ['v-live', 'v-dash', 'stage', 'cams', 'dash-recent-events', 'ev-count', 'tp-subs', 'tp-fps', 'tp-lat', 'tp-bw', 'tg-token', 'tg-chat', 'telegram-dialog', 'sbf-role', 'dock-role-txt', 'toast', 'title', 'sentence', 'ptz-panel'].forEach((id) => makeEl(id));

  let fakeNow = 1700000000000;
  function FakeDate(...args) {
    if (args.length === 0) return new Date(fakeNow);
    return new Date(...args);
  }
  FakeDate.now = () => fakeNow;
  FakeDate.UTC = Date.UTC;
  FakeDate.parse = Date.parse;

  let hooks = null;
  let fetchHandler = async (url, opts) => ({
    ok: true,
    status: 200,
    json: async () => ({ authenticated: false, setupRequired: false, events: [], cameras: [] }),
  });

  function collectStageImages() {
    const stage = elements.get('#stage');
    if (!stage || stage.hidden) return [];
    const html = stage.innerHTML || '';
    const imgs = [];
    const re = /<img\b[^>]*class="mjpeg-stream"[^>]*>/g;
    let m;
    while ((m = re.exec(html)) !== null) {
      const tag = m[0];
      const cidMatch = tag.match(/data-cid="([^"]*)"/);
      const srcMatch = tag.match(/data-stream-src="([^"]*)"/);
      const img = makeEl('', 'IMG');
      img.dataset = { cid: cidMatch ? cidMatch[1] : '', streamSrc: srcMatch ? srcMatch[1] : '' };
      img.closest = (sel) => (sel === '[hidden]' ? (stage.hidden ? stage : null) : null);
      imgs.push(img);
    }
    return imgs;
  }

  let cachedImgsHtml = null;
  let cachedImgs = [];
  function getMjpegImgs() {
    const stage = elements.get('#stage');
    const html = stage?.innerHTML || '';
    if (html !== cachedImgsHtml) {
      cachedImgsHtml = html;
      cachedImgs = collectStageImages();
    }
    return cachedImgs;
  }

  const windowObj = {
    location: { origin: 'http://127.0.0.1:3000', protocol: 'http:', host: '127.0.0.1:3000' },
    matchMedia: () => ({ matches: false }),
    scrollTo() {},
    __CAMHUB_TEST_HOOK__: (h) => { hooks = h; },
    addEventListener(ev, fn) { winListeners[ev] = winListeners[ev] || []; winListeners[ev].push(fn); },
  };
  const documentObj = {
    body: makeEl('body', 'BODY'),
    documentElement: makeEl('html', 'HTML'),
    activeElement: null,
    readyState: 'complete',
    querySelector: (sel) => elements.get(sel) || null,
    querySelectorAll: (sel) => (sel === 'img.mjpeg-stream' ? getMjpegImgs() : []),
    addEventListener(ev, fn) { docListeners[ev] = docListeners[ev] || []; docListeners[ev].push(fn); },
  };
  documentObj.body.dataset = {};

  const context = {
    window: windowObj,
    document: documentObj,
    localStorage: { getItem: () => null, setItem() {} },
    navigator: {},
    URL,
    Date: FakeDate,
    Math,
    JSON,
    Set,
    Map,
    Array,
    Object,
    String,
    Number,
    Boolean,
    Promise,
    Error,
    confirm: () => true,
    setTimeout: () => 0,
    clearTimeout: () => {},
    setInterval: () => 0,
    clearInterval: () => {},
    fetch: async (url, opts = {}) => {
      fetchCalls.push({ url, opts });
      return fetchHandler(url, opts);
    },
    console,
  };
  context.globalThis = context;
  vm.runInNewContext(source, context);

  return {
    hooks,
    fetchCalls,
    docListeners,
    winListeners,
    elements,
    advanceNow(ms) { fakeNow += ms; },
    setFetchHandler(fn) { fetchHandler = fn; },
    dispatchDoc(ev, payload) { (docListeners[ev] || []).forEach((fn) => fn(payload)); },
    dispatchWin(ev, payload) { (winListeners[ev] || []).forEach((fn) => fn(payload)); },
  };
}

test('isCameraPtzSupported rejects fixed O-Kam lenses and accepts motorized ones', () => {
  const { hooks } = createHarness();
  assert.equal(hooks.isCameraPtzSupported({ id: 'okam_1', ptzSupported: false }), false);
  assert.equal(hooks.isCameraPtzSupported({ id: 'okam_3', ptzSupported: false }), false);
  assert.equal(hooks.isCameraPtzSupported({ id: 'okam_2', ptzSupported: true }), true);
  assert.equal(hooks.isCameraPtzSupported({ id: 'v380-1' }), true);
});

test('buildCacheBustedStreamUrl preserves existing query parameters', () => {
  const { hooks } = createHarness();
  const out = hooks.buildCacheBustedStreamUrl('/proxy/stream/okam_1?token=secret123&_r=10', 9999);
  assert.match(out, /^\/proxy\/stream\/okam_1\?/);
  assert.ok(out.includes('token=secret123'));
  assert.ok(out.includes('_r=9999'));
  assert.ok(!out.includes('_r=10'));
});

test('msg derives offline message from live health status rather than hardcoded v380-2', () => {
  const { hooks } = createHarness();
  const offlineOkam = hooks.msg({ id: 'okam_1', n: 'O-Kam 1', ip: '192.168.1.50', s: 'offline', checks: { portListening: false } });
  const degradedGarage = hooks.msg({ id: 'v380-2', n: 'Camera 2 · Garage', ip: '192.168.1.4', s: 'degraded', checks: { portListening: true } });
  assert.match(offlineOkam, /O-Kam 1 Offline/);
  assert.doesNotMatch(degradedGarage, /Offline/);
});

test('PTZ keyboard shortcuts require admin + open panel + supported camera and stop target camera on blur', async () => {
  const h = createHarness();
  const ptzCalls = [];
  h.setFetchHandler(async (url, opts) => {
    if (url.startsWith('/api/ptz/')) {
      ptzCalls.push({ url, body: opts?.body ? JSON.parse(opts.body) : null });
    }
    return { ok: true, status: 200, json: async () => ({ presets: [], success: true }) };
  });

  // Unauthenticated or viewer must not send PTZ commands
  h.hooks.applyServerRole('viewer', 'viewer1', true);
  const vLive = h.elements.get('#v-live');
  vLive.hidden = false;

  h.dispatchWin('keydown', { key: 'ArrowLeft', preventDefault() {}, ctrlKey: false, metaKey: false, altKey: false });
  assert.equal(ptzCalls.length, 0);

  // Admin on fixed lens okam_1 (index 2) must not trigger PTZ shortcuts even if panel toggle clicked
  h.hooks.applyServerRole('admin', 'admin1', true);
  h.dispatchDoc('click', { target: { closest: (sel) => (sel === '[data-thumb]' ? { dataset: { thumb: '2' } } : null) } });
  assert.equal(h.hooks.getState().okamLensMode, 'single');
  h.dispatchDoc('click', { target: { closest: (sel) => (sel === '[data-act]' ? { dataset: { act: 'toggle-ptz', cid: 'okam_1' } } : null) } });
  assert.equal(h.hooks.getState().ptzPanelOpen, false);

  // Switch to PTZ camera okam_2 (index 3), toggle panel open, press ArrowLeft then blur
  h.dispatchDoc('click', { target: { closest: (sel) => (sel === '[data-thumb]' ? { dataset: { thumb: '3' } } : null) } });
  h.dispatchDoc('click', { target: { closest: (sel) => (sel === '[data-act]' ? { dataset: { act: 'toggle-ptz', cid: 'okam_2' } } : null) } });
  assert.equal(h.hooks.getState().ptzPanelOpen, true);

  h.dispatchWin('keydown', { key: 'ArrowLeft', preventDefault() {}, ctrlKey: false, metaKey: false, altKey: false });
  assert.ok(ptzCalls.some((c) => c.url === '/api/ptz/move' && c.body?.id === 'okam_2' && c.body?.dir === 'left'));
  h.dispatchWin('blur', {});
  assert.ok(ptzCalls.some((c) => c.url === '/api/ptz/stop' && c.body?.id === 'okam_2'));
});

test('Three Screens renders live camera URLs and clearAllNotifications passes all=true', async () => {
  const h = createHarness();
  let calls = [];
  h.setFetchHandler(async (url, opts) => {
    calls.push({ url, opts });
    return {
      ok: true,
      status: 200,
      json: async () => ({ events: [{ id: 'ev1', cameraId: 'okam_1', score: 42, timestamp: Date.now() }] }),
    };
  });

  h.hooks.applyServerRole('admin', 'admin1', true);
  const state = h.hooks.getState();
  state.cams.find((c) => c.id === 'okam_1').streamUrl = '/proxy/stream/custom_1?token=ok';
  h.dispatchDoc('click', { target: { closest: (sel) => (sel === '[data-thumb]' ? { dataset: { thumb: '2' } } : null) } });
  h.dispatchDoc('click', { target: { closest: (sel) => (sel === '[data-okam-focus-lens]' ? { dataset: { okamFocusLens: 'split' } } : null) } });
  const html = h.elements.get('#stage').innerHTML;
  assert.ok(html.includes('/proxy/stream/custom_1?token=ok'));
  assert.ok(html.includes('data-split-cid="okam_2"'));
  assert.ok(html.includes('id="ptz-panel" data-cid="okam_2"'));

  // Dashboard in-flight dedup & sign-out clear
  await Promise.all([h.hooks.updateDashEvents(true), h.hooks.updateDashEvents(false)]);
  const eventFetches = calls.filter((c) => c.url === '/api/events?limit=6');
  assert.equal(eventFetches.length, 1);

  h.hooks.applyServerRole(null, null, false);
  assert.equal(h.hooks.getState().dashEventsCache.length, 0);

  await h.hooks.clearAllNotifications();
  const delCall = calls.find((c) => c.url === '/api/notifications?all=true' && c.opts.method === 'DELETE');
  assert.ok(delCall);
});

test('Phase 12 UI contracts: keyup release, independent Three Screens status, webSubs counts, dashboard 15s cadence, and Telegram input clear', async () => {
  const h = createHarness();
  const ptzCalls = [];
  let dashEventBatch = [];
  let eventFetchCount = 0;
  h.setFetchHandler(async (url, opts) => {
    if (url.startsWith('/api/ptz/')) {
      ptzCalls.push({ url, body: opts?.body ? JSON.parse(opts.body) : null });
      return { ok: true, status: 200, json: async () => ({ presets: [], success: true }) };
    }
    if (url === '/api/events?limit=6') {
      eventFetchCount++;
      return { ok: true, status: 200, json: async () => ({ events: dashEventBatch }) };
    }
    if (url === '/api/health') {
      return {
        ok: true,
        status: 200,
        json: async () => ({
          uptimeSeconds: 120,
          cameras: {
            okam_1: { status: 'HEALTHY', checks: { feedAlive: true, portListening: true }, metrics: { fps: 12, latencyMs: 40 } },
            okam_2: { status: 'OFFLINE', checks: { feedAlive: false, portListening: false }, metrics: { fps: 0, latencyMs: 0 } },
            okam_3: { status: 'DEGRADED', checks: { feedAlive: false, portListening: true }, metrics: { fps: 0, latencyMs: 0 } },
          },
        }),
      };
    }
    return { ok: true, status: 200, json: async () => ({}) };
  });

  // Flush startup syncAuthSession microtasks before mutating auth state in tests
  await new Promise((r) => setImmediate(r));

  // 1. Closed PTZ panel ignores ArrowLeft even for admin on motorized camera
  h.hooks.applyServerRole('admin', 'admin1', true);
  h.elements.get('#v-live').hidden = false;
  h.dispatchDoc('click', { target: { closest: (sel) => (sel === '[data-thumb]' ? { dataset: { thumb: '3' } } : null) } });
  assert.equal(h.hooks.getState().ptzPanelOpen, false);
  h.dispatchWin('keydown', { key: 'ArrowLeft', preventDefault() {}, ctrlKey: false, metaKey: false, altKey: false });
  assert.equal(ptzCalls.length, 0);

  // Open PTZ panel, hold ArrowRight, then keyup releases original camera okam_2
  h.dispatchDoc('click', { target: { closest: (sel) => (sel === '[data-act]' ? { dataset: { act: 'toggle-ptz', cid: 'okam_2' } } : null) } });
  h.dispatchWin('keydown', { key: 'ArrowRight', preventDefault() {}, ctrlKey: false, metaKey: false, altKey: false });
  assert.ok(ptzCalls.some((c) => c.url === '/api/ptz/move' && c.body?.id === 'okam_2' && c.body?.dir === 'right'));
  h.dispatchWin('keyup', { key: 'ArrowRight', preventDefault() {} });
  assert.ok(ptzCalls.some((c) => c.url === '/api/ptz/stop' && c.body?.id === 'okam_2'));

  // 2. Single view (1 attached stream) vs Three Screens (3 attached streams) & independent statuses
  const state = h.hooks.getState();
  state.cams.find((c) => c.id === 'okam_1').s = 'healthy';
  state.cams.find((c) => c.id === 'okam_1').checks = { feedAlive: true, portListening: true };
  state.cams.find((c) => c.id === 'okam_2').s = 'offline';
  state.cams.find((c) => c.id === 'okam_2').checks = { feedAlive: false, portListening: false };
  state.cams.find((c) => c.id === 'okam_3').s = 'degraded';
  state.cams.find((c) => c.id === 'okam_3').checks = { feedAlive: false, portListening: true };

  // Switch to okam_1 single mode -> 1 active stream
  h.dispatchDoc('click', { target: { closest: (sel) => (sel === '[data-thumb]' ? { dataset: { thumb: '2' } } : null) } });
  await h.hooks.pollBackendHealth();
  assert.match(h.elements.get('#tp-subs').textContent, /1 Web$/);

  // Switch to Three Screens -> 3 attached mjpeg-stream elements and independent status dots
  h.dispatchDoc('click', { target: { closest: (sel) => (sel === '[data-okam-focus-lens]' ? { dataset: { okamFocusLens: 'split' } } : null) } });
  const splitHtml = h.elements.get('#stage').innerHTML;
  assert.match(splitHtml, /data-split-cid="okam_1"[\s\S]*?dot good-t/);
  assert.match(splitHtml, /data-split-cid="okam_2"[\s\S]*?dot bad-t/);
  assert.match(splitHtml, /data-split-cid="okam_3"[\s\S]*?dot warn-t/);
  await h.hooks.pollBackendHealth();
  assert.match(h.elements.get('#tp-subs').textContent, /3 Web$/);

  // Split-to-single transition
  h.dispatchDoc('click', { target: { closest: (sel) => (sel === '[data-okam-switch-lens]' ? { dataset: { okamSwitchLens: '1' } } : null) } });
  assert.equal(h.hooks.getState().okamLensMode, 'single');
  assert.equal(h.hooks.getState().cams[h.hooks.getState().sel].id, 'okam_1');

  // Leaving Live View reports 0 Web subscribers
  h.hooks.go(1);
  await h.hooks.pollBackendHealth();
  assert.match(h.elements.get('#tp-subs').textContent, /0 Web$/);

  // 3. Dashboard events: empty refresh, 15s cadence while visible, populated refresh, and stale post-logout discard
  assert.equal(eventFetchCount, 1); // triggered on go(1)
  await h.hooks.pollBackendHealth(); // < 15s -> no new fetch
  assert.equal(eventFetchCount, 1);

  dashEventBatch = [{ id: 'ev_new', cameraId: 'okam_2', score: 88, timestamp: 1700000010000 }];
  h.advanceNow(16000);
  await h.hooks.pollBackendHealth();
  await new Promise((r) => setImmediate(r));
  assert.equal(eventFetchCount, 2);
  assert.match(h.elements.get('#dash-recent-events').innerHTML, /ev_new/);

  // Sign out while an events fetch is still in-flight -> stale response must NOT repopulate dashEventsCache
  let resolveSlowDash;
  const prevHandler = async (url, opts) => {
    if (url === '/api/events?limit=6') {
      return new Promise((resolve) => { resolveSlowDash = resolve; });
    }
    return { ok: true, status: 200, json: async () => ({}) };
  };
  h.setFetchHandler(prevHandler);
  const inflight = h.hooks.updateDashEvents(true);
  h.hooks.applyServerRole(null, null, false);
  resolveSlowDash({ ok: true, status: 200, json: async () => ({ events: [{ id: 'ev_stale', cameraId: 'okam_1', score: 90, timestamp: 1700000020000 }] }) });
  await inflight;
  assert.equal(h.hooks.getState().dashEventsCache.length, 0);

  // 4. Healthy Garage overlay copy (non-offline)
  const garageCopy = h.hooks.msg({ id: 'v380-2', n: 'Camera 2 · Garage', ip: '192.168.1.4', s: 'healthy', checks: { portListening: true } });
  assert.match(garageCopy, /Menghubungkan ke Camera 2/);
  assert.doesNotMatch(garageCopy, /Offline/);

  // 5. Telegram dialog close clears token input
  const tgToken = h.elements.get('#tg-token');
  const tgDlg = h.elements.get('#telegram-dialog');
  tgToken.value = '123456:SECRET_TEST_TOKEN';
  tgDlg.close();
  assert.equal(tgToken.value, '');
});
