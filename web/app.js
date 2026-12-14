// CamHub Command Center — Core Frontend Application (v5.0)
// Pure black floating HUD architecture with sliding pill navigation and full Agent 1-10 integration.

(function () {
  'use strict';

  // --- Server-Verified Session State (Agent 7 RBAC: Admin vs Viewer) ---
  let currentUserRole = 'viewer'; // 'admin' | 'viewer'
  let authUsername = null;
  let isAuthenticated = false;
  let authSetupRequired = false;
  let recordingFilterCid = '';
  let activeTabIndex = 0;
  let dashboardPreviewUpdatedAt = 0;
  let editingCamId = null;

  // --- Core State & Camera Fleet Definition ---
  const cams = [
    {
      id: 'v380-1',
      n: 'Camera 1, Indoor',
      shortName: 'Cam 1',
      ip: '192.168.100.24',
      p: '8080',
      d: 'ID 124095217 · Port 8080',
      streamUrl: '/proxy/stream/v380-1',
      snapshotUrl: '/proxy/snapshot/v380-1',
      metricsUrl: '/api/cameras/v380-1/metrics',
      directStreamUrl: 'http://127.0.0.1:8080/stream.mjpg',
      w: 1,
      s: 'degraded',
      fps: 0.0,
      targetFps: 15.0,
      latencyMs: 0,
      aspect: '16:27',
      resolution: '1920×3240',
      aspectRatio: '16 / 27',
      aspectVal: 0.5926,
      ptzSupported: true,
      queue: '0 / 0',
      decodeErrors: 0,
      lastFrame: '--',
      stage: 'Camera source',
      running: true,
      circuitBreakerTripped: false,
      recording: false,
      recordStartTime: null,
      checks: { portListening: true, feedAlive: false, streamFrozen: false, fpsAdequate: false }
    },
    {
      id: 'v380-2',
      n: 'Camera 2, Garage',
      shortName: 'Cam 2',
      ip: '192.168.100.4',
      p: '8081',
      d: 'ID 97357757 · Port 8081',
      streamUrl: '/proxy/stream/v380-2',
      snapshotUrl: '/proxy/snapshot/v380-2',
      metricsUrl: '/api/cameras/v380-2/metrics',
      directStreamUrl: 'http://127.0.0.1:8081/stream.mjpg',
      w: 1,
      s: 'degraded',
      fps: 0.0,
      targetFps: 15.0,
      latencyMs: 0,
      aspect: '16:9',
      resolution: '1920×1080',
      aspectRatio: '16 / 9',
      aspectVal: 1.7778,
      ptzSupported: true,
      queue: '0 / 0',
      decodeErrors: 0,
      lastFrame: '--',
      stage: 'Camera source',
      running: true,
      circuitBreakerTripped: false,
      recording: false,
      recordStartTime: null,
      checks: { portListening: true, feedAlive: false, streamFrozen: false, fpsAdequate: false }
    },
    {
      id: 'okam_1',
      n: 'O-Kam 1 · Panoramic Main (Sensor Tetap)',
      shortName: 'O-Kam 1',
      ip: '192.168.100.6',
      p: '8082',
      d: 'RTSP 10554/av0_0 · Port 8082',
      streamUrl: '/api/cameras/okam_1/stream.mjpg',
      snapshotUrl: '/api/cameras/okam_1/snapshot',
      metricsUrl: '/api/cameras/okam_1/metrics',
      directStreamUrl: 'http://127.0.0.1:8082/api/cameras/okam_1/stream.mjpg',
      w: 1,
      s: 'degraded',
      fps: 0.0,
      targetFps: 15.0,
      latencyMs: 0,
      aspect: '16:9',
      resolution: '1920×1080',
      aspectRatio: '16 / 9',
      aspectVal: 1.7778,
      ptzSupported: false,
      queue: '0 / 0',
      decodeErrors: 0,
      lastFrame: '--',
      stage: 'Camera source',
      running: true,
      circuitBreakerTripped: false,
      recording: false,
      recordStartTime: null,
      checks: { portListening: true, feedAlive: false, streamFrozen: false, fpsAdequate: false }
    },
    {
      id: 'okam_2',
      n: 'O-Kam 2 · PTZ Motorik (Area Teras & Pintu)',
      shortName: 'O-Kam 2',
      ip: '192.168.100.6',
      p: '8082',
      d: 'RTSP 10555/av0_0 · Port 8082',
      streamUrl: '/api/cameras/okam_2/stream.mjpg',
      snapshotUrl: '/api/cameras/okam_2/snapshot',
      metricsUrl: '/api/cameras/okam_2/metrics',
      directStreamUrl: 'http://127.0.0.1:8082/api/cameras/okam_2/stream.mjpg',
      w: 1,
      s: 'degraded',
      fps: 0.0,
      targetFps: 15.0,
      latencyMs: 0,
      aspect: '16:9',
      resolution: '1920×1080',
      aspectRatio: '16 / 9',
      aspectVal: 1.7778,
      ptzSupported: true,
      queue: '0 / 0',
      decodeErrors: 0,
      lastFrame: '--',
      stage: 'Camera source',
      running: true,
      circuitBreakerTripped: false,
      recording: false,
      recordStartTime: null,
      checks: { portListening: true, feedAlive: false, streamFrozen: false, fpsAdequate: false }
    },
    {
      id: 'okam_3',
      n: 'O-Kam 3 · Sub-Stream Sensor (Wide Aux)',
      shortName: 'O-Kam 3',
      ip: '192.168.100.6',
      p: '8082',
      d: 'RTSP 10554/av0_1 · Port 8082',
      streamUrl: '/api/cameras/okam_3/stream.mjpg',
      snapshotUrl: '/api/cameras/okam_3/snapshot',
      metricsUrl: '/api/cameras/okam_3/metrics',
      directStreamUrl: 'http://127.0.0.1:8082/api/cameras/okam_3/stream.mjpg',
      w: 1,
      s: 'degraded',
      fps: 0.0,
      targetFps: 15.0,
      latencyMs: 0,
      aspect: '7:4',
      resolution: '448×256',
      aspectRatio: '7 / 4',
      aspectVal: 1.75,
      ptzSupported: false,
      queue: '0 / 0',
      decodeErrors: 0,
      lastFrame: '--',
      stage: 'Camera source',
      running: true,
      circuitBreakerTripped: false,
      recording: false,
      recordStartTime: null,
      checks: { portListening: true, feedAlive: false, streamFrozen: false, fpsAdequate: false }
    }
  ];

  const ST = {
    healthy: ['Healthy', 'good-t', 'Live'],
    recovering: ['Healthy', 'good-t', 'Live'],
    degraded: ['Degraded', 'warn-t', 'No signal'],
    offline: ['Offline', 'bad-t', 'Offline']
  };

  const tabs = [
    ['Live View', 'v-live'],
    ['Dashboard', 'v-dash'],
    ['Playback', 'v-playback'],
    ['Events & AI', 'v-events', 0],
    ['Storage & Retention', 'v-storage'],
    ['Diagnostics', 'v-diagnostics'],
    ['Notifications', 'v-notif', 0],
    ['Setup & Security', 'v-setup']
  ];

  const sentences = [
    'Watch every camera in one place. Select a camera to focus on it.',
    '0 of 5 cameras connected. Waiting for camera frames.',
    'Local MP4 recording archives and stream playback.',
    'Motion detection and edge neural vision events.',
    'Predictable storage management and policy pruning.',
    'One-click diagnostics, port health checks, and log export bundle.',
    'System alerts, camera offline notices, and fault timeline.',
    'Zero-cloud local camera bridge and remote access setup.'
  ];

  const col = ['#f2f2f2', '#6aa9e8', '#3be8b0', '#f5a623', '#b88cff', '#8c8c8c'];
  const fpsHistory = { 'v380-1': [], 'v380-2': [], 'okam_1': [], 'okam_2': [], 'okam_3': [], 'okam-3': [] };

  const $ = (s) => document.querySelector(s);
  const $$ = (s) => document.querySelectorAll(s);
  const p2 = (n) => String(n).padStart(2, '0');
  const cnt = (k) => cams.filter((c) => c.s === k).length;

  let sel = 0, pick = 0, pend = '';
  let zoomLevel = 1.0;
  let panX = 0;
  let panY = 0;
  let isDragging = false;
  let dragStartX = 0;
  let dragStartY = 0;
  let dragStartPanX = 0;
  let dragStartPanY = 0;
  let chartRange = '1m';
  let eventFilterCid = '';
  let notifFilterSev = '';
  let eventsCache = [];
  let dashEventsCache = [];
  let dashEventsLoadedAt = 0;
  let dashEventsInFlight = null;
  let authEpoch = 0;
  let dashEventsMutationGen = 0;
  let t0 = Date.now() - 4069e3;

  function escapeHtml(str) {
    if (str === null || str === undefined) return '';
    return String(str)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function sanitizeStreamUrl(url, fallback = '') {
    if (!url || typeof url !== 'string') return fallback;
    const trimmed = url.trim();
    if (!trimmed || /[\s"'<>\\]/.test(trimmed)) return fallback;
    if (trimmed.startsWith('/') && !trimmed.startsWith('//')) return trimmed;
    try {
      const parsed = new URL(trimmed, window.location.origin);
      if (parsed.protocol === 'http:' || parsed.protocol === 'https:') {
        return trimmed;
      }
    } catch (_) {}
    return fallback;
  }

  function formatBytes(bytes) {
    if (bytes === 0 || !bytes) return '0 B';
    const k = 1024;
    const sizes = ['B', 'KB', 'MB', 'GB', 'TB'];
    const i = Math.floor(Math.log(bytes) / Math.log(k));
    return (bytes / Math.pow(k, i)).toFixed(1) + ' ' + sizes[i];
  }

  function formatDuration(sec) {
    if (!sec || isNaN(sec)) return '0s';
    const h = Math.floor(sec / 3600);
    const m = Math.floor((sec % 3600) / 60);
    const s = Math.floor(sec % 60);
    if (h > 0) return `${h}h ${p2(m)}m ${p2(s)}s`;
    if (m > 0) return `${m}m ${p2(s)}s`;
    return `${s}s`;
  }

  function formatDateTime(isoStrOrMs) {
    if (!isoStrOrMs) return '--';
    const d = new Date(isoStrOrMs);
    if (isNaN(d.getTime())) return '--';
    return `${d.getFullYear()}-${p2(d.getMonth() + 1)}-${p2(d.getDate())} ${p2(d.getHours())}:${p2(d.getMinutes())}:${p2(d.getSeconds())}`;
  }

  function toast(m) {
    const t = $('#toast');
    if (!t) return;
    t.textContent = m;
    t.classList.add('on');
    clearTimeout(t._h);
    t._h = setTimeout(() => t.classList.remove('on'), 2600);
  }

  const D = (n) => ({
    restart: [
      `Restart all ${n} cameras?`,
      'Live feeds disconnect while the camera processes restart.',
      'Restart cameras',
      `Restarting all ${n} cameras…`
    ],
    stop: [
      `Stop all ${n} cameras?`,
      'This stops every running camera decoder. Feeds stay offline until you press Run all.',
      'Stop cameras',
      `Stopping all ${n} cameras…`
    ]
  });

  function ask(k) {
    pend = k;
    const d = D(cams.length)[k];
    $('#dt').textContent = d[0];
    $('#dp').textContent = d[1];
    $('#yes').textContent = d[2];
    $('#dlg').showModal();
  }

  function isCameraPtzSupported(cam) {
    if (!cam) return false;
    if (typeof cam.ptzSupported === 'boolean') return cam.ptzSupported;
    return cam.id === 'v380-1' || cam.id === 'v380-2' || cam.id === 'okam_2';
  }

  let activeKeyboardPtz = null;

  function stopActiveKeyboardPtz(onlyIfMatch = null) {
    if (!activeKeyboardPtz) return;
    if (onlyIfMatch && activeKeyboardPtz.key !== onlyIfMatch) return;
    const targetCid = activeKeyboardPtz.cid;
    const startedMode = activeKeyboardPtz.mode || ptzMode;
    activeKeyboardPtz = null;
    $$('.ptz-btn').forEach((b) => b.classList.remove('active'));
    if (startedMode === 'continuous' && isAuthenticated && currentUserRole === 'admin') {
      sendPtzStop(targetCid);
    }
  }

  function applyServerRole(role, username, authenticated) {
    const nextAuthed = !!authenticated;
    const nextUser = username || null;
    if (isAuthenticated !== nextAuthed || authUsername !== nextUser) {
      authEpoch += 1;
      dashEventsMutationGen += 1;
    }
    isAuthenticated = nextAuthed;
    authUsername = nextUser;
    currentUserRole = authenticated && role === 'admin' ? 'admin' : 'viewer';
    document.body.dataset.role = currentUserRole;
    if (currentUserRole !== 'admin' || !isAuthenticated) {
      stopActiveKeyboardPtz();
      if (ptzPanelOpen) {
        ptzPanelOpen = false;
        $('#ptz-panel')?.classList.add('hidden');
      }
    }
    if (!isAuthenticated) {
      eventsCache = [];
      dashEventsCache = [];
      dashEventsLoadedAt = 0;
      dashEventsInFlight = null;
      const recentBox = $('#dash-recent-events');
      if (recentBox) recentBox.innerHTML = '<div class="empty" style="padding:14px;"><p>Sign in to view events</p></div>';
      if ($('#ev-count')) $('#ev-count').textContent = '0 recent';
    }
    const roleTxt = !isAuthenticated
      ? 'Sign in'
      : `${authUsername || currentUserRole} (${currentUserRole === 'admin' ? 'Admin' : 'Viewer'})`;
    if ($('#sbf-role')) $('#sbf-role').textContent = roleTxt;
    if ($('#dock-role-txt')) $('#dock-role-txt').textContent = currentUserRole === 'admin' ? 'Admin' : 'Viewer';
  }

  async function syncCameraFleetFromServer() {
    if (!isAuthenticated) return;
    try {
      const res = await fetch('/api/cameras', { credentials: 'same-origin' });
      if (!res.ok) return;
      const data = await res.json();
      (data.cameras || []).forEach((sc) => {
        const local = cams.find((c) => c.id === sc.id);
        if (local) {
          if (sc.name) local.n = sc.name;
          if (sc.ip) local.ip = sc.ip;
          if (typeof sc.ptzSupported === 'boolean') local.ptzSupported = sc.ptzSupported;
          if (sc.uiStreamUrl && sanitizeStreamUrl(sc.uiStreamUrl)) {
            local.streamUrl = sanitizeStreamUrl(sc.uiStreamUrl, local.streamUrl);
          }
        }
      });
    } catch (_) {}
  }

  function openAuthDialog() {
    const dlg = $('#auth-dialog');
    if (!dlg) return;
    const errEl = $('#auth-error-msg');
    if (errEl) {
      errEl.style.display = 'none';
      errEl.textContent = '';
    }
    const bootGroup = $('#auth-bootstrap-group');
    const viewerGroup = $('#auth-viewer-pw-group');
    const logoutBtn = $('#auth-logout-btn');
    const titleEl = $('#auth-dlg-title');
    const subEl = $('#auth-dlg-sub');
    const submitBtn = $('#auth-submit-btn');

    if (authSetupRequired) {
      if (titleEl) titleEl.textContent = 'Initial CamHUB Admin Setup';
      if (subEl) subEl.textContent = 'Enter the host bootstrap token and choose an Admin password (min 8 chars).';
      if (bootGroup) bootGroup.style.display = 'block';
      if (viewerGroup) viewerGroup.style.display = 'block';
      if (submitBtn) submitBtn.textContent = 'Complete Setup';
      if (logoutBtn) logoutBtn.style.display = 'none';
    } else {
      if (titleEl) titleEl.textContent = isAuthenticated ? `Signed in as ${authUsername}` : 'CamHUB Sign In';
      if (subEl) {
        subEl.textContent = isAuthenticated
          ? `Current server role: ${currentUserRole.toUpperCase()}. Sign in as another user or sign out.`
          : 'Authenticate with your server-verified Admin or Viewer account.';
      }
      if (bootGroup) bootGroup.style.display = 'none';
      if (viewerGroup) viewerGroup.style.display = 'none';
      if (submitBtn) submitBtn.textContent = 'Sign In';
      if (logoutBtn) logoutBtn.style.display = isAuthenticated ? 'inline-flex' : 'none';
    }
    if (!dlg.open) dlg.showModal();
  }

  async function syncAuthSession(promptIfUnauth = false) {
    try {
      const res = await fetch('/api/auth/session', { credentials: 'same-origin' });
      if (!res.ok) return false;
      const data = await res.json();
      authSetupRequired = !!data.setupRequired;
      applyServerRole(data.role, data.username, data.authenticated);
      if (!data.authenticated && promptIfUnauth) {
        openAuthDialog();
      }
      return !!data.authenticated;
    } catch (_) {
      return false;
    }
  }

  function toggleRole() {
    openAuthDialog();
  }

  // Action button template
  const A = (c, a, t, x = '') => `<button class="btn ${x}" data-act="${escapeHtml(a)}" data-cid="${escapeHtml(c.id)}">${escapeHtml(t)}</button>`;
  const bar = (c, s) => `<div class="vbar"><span><i class="dot ${s[1]}"></i>${escapeHtml(c.n)}</span><em>${escapeHtml(s[2])}</em></div>`;
  const msg = (c, id) => {
    const isOfflineDevice = c.s === 'offline' || (c.checks && c.checks.portListening === false);
    const safeMsgId = escapeHtml(id || `msg-${c.id}`);
    const safeIp = escapeHtml(c.ip || '');
    const camShort = escapeHtml(String(c.n || c.id || 'Camera').split(',')[0].split('·')[0].trim());
    return `
      <div id="${safeMsgId}" class="msg-box" style="display:none;">
        <svg class="ico nosig" style="width:36px;height:36px;opacity:.55;margin-bottom:8px;"><use href="#i-cam"/></svg>
        <b>${isOfflineDevice ? `${camShort} Offline` : `Menghubungkan ke ${escapeHtml(String(c.n || '').split(',')[0])}`}</b>
        <p>${isOfflineDevice ? `Perangkat ${safeIp} sedang offline atau port decoder tidak merespons. Periksa layanan dan konektivitas kamera.` : `Menunggu aliran frame dari ${safeIp}. Sambungan otomatis mencoba ulang setiap beberapa detik.`}</p>
        ${A(c, 'restart-cam', 'Sambungkan Ulang', 'sm adm')}
      </div>
    `;
  };

  // --- Dynamic Aspect Ratio & Fit Mode ---
  let fitMode = 'contain';
  try {
    fitMode = localStorage.getItem('camhub_fit_mode') || 'contain';
  } catch (_) {}

  let cam1LensMode = 'all';
  try {
    cam1LensMode = localStorage.getItem('camhub_cam1_lens') || 'all';
  } catch (_) {}

  let cam1GridLens = '1';
  try {
    cam1GridLens = localStorage.getItem('camhub_cam1_grid_lens') || '1';
  } catch (_) {}

  let okamLensMode = 'single';

  const okamLenses = {
    '1': {
      id: '1',
      camId: 'okam_1',
      name: 'O-Kam 1 · Panoramic Main (Sensor Tetap)',
      short: 'O-Kam 1',
      streamUrl: '/api/cameras/okam_1/stream.mjpg',
      snapshotUrl: '/api/cameras/okam_1/snapshot',
      res: '1920×1080 (16:9)',
      aspect: '16:9',
      aspectRatio: '16 / 9',
      aspectVal: 1.7778,
      cssClass: ''
    },
    '2': {
      id: '2',
      camId: 'okam_2',
      name: 'O-Kam 2 · PTZ Motorik (Area Teras & Pintu)',
      short: 'O-Kam 2',
      streamUrl: '/api/cameras/okam_2/stream.mjpg',
      snapshotUrl: '/api/cameras/okam_2/snapshot',
      res: '1920×1080 (PTZ)',
      aspect: '16:9',
      aspectRatio: '16 / 9',
      aspectVal: 1.7778,
      cssClass: ''
    },
    '3': {
      id: '3',
      camId: 'okam_3',
      name: 'O-Kam 3 · Sub-Stream Sensor (Wide Aux)',
      short: 'O-Kam 3',
      streamUrl: '/api/cameras/okam_3/stream.mjpg',
      snapshotUrl: '/api/cameras/okam_3/snapshot',
      res: '448×256 (16:9)',
      aspect: '16:9',
      aspectRatio: '16 / 9',
      aspectVal: 1.75,
      cssClass: ''
    }
  };

  // PTZ Controller State
  let ptzPanelOpen = false;
  let ptzSpeed = 0.5;
  let ptzMode = 'continuous'; // 'continuous' or 'step'
  let ptzStepMs = 400;
  let activePtzDir = null;
  let activePresetId = 1;
  let ptzPresetsCache = {};

  const BLANK_STREAM_PIXEL = 'data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7';

  // Each visible player gets one request until its first frame, error, or timeout.
  function detachStreamImg(img) {
    clearTimeout(img._retryTimer);
    clearTimeout(img._streamLoadTimer);
    img._retryTimer = null;
    img._streamLoadTimer = null;
    if (!isBlankStreamSrc(img.getAttribute('src'))) img.src = BLANK_STREAM_PIXEL;
  }

  function isActiveStreamImg(img) {
    return img.isConnected && isAuthenticated && activeTabIndex === 0 && !img.closest('[hidden]');
  }

  function buildCacheBustedStreamUrl(base, requestTime = Date.now()) {
    if (!base || typeof base !== 'string') return '';
    try {
      const parsed = new URL(base, window.location.origin);
      parsed.searchParams.set('_r', String(requestTime));
      if (base.startsWith('/')) {
        return `${parsed.pathname}${parsed.search}${parsed.hash}`;
      }
      return parsed.toString();
    } catch (_) {
      const sep = base.includes('?') ? '&' : '?';
      return `${base}${sep}_r=${requestTime}`;
    }
  }

  function attachStreamImg(img, forceBust = false, requestTime = Date.now()) {
    if (!img || !isActiveStreamImg(img)) return;
    const base = img.dataset.streamSrc;
    if (!base) return;
    if (!forceBust && (img._retryTimer || !isBlankStreamSrc(img.getAttribute('src')))) return;

    detachStreamImg(img);
    if (img.naturalWidth <= 1) setStreamFrameVisible(img, false);
    img.src = buildCacheBustedStreamUrl(base, requestTime);
    img._streamLoadTimer = setTimeout(() => {
      img._streamLoadTimer = null;
      if (img.currentSrc !== img.src || img.naturalWidth <= 1) handleStreamFailure(img);
    }, 8000);
  }

  function syncActiveStreams(forceBust = false, targetCid = null) {
    const images = $$('img.mjpeg-stream');
    const requestTime = Date.now();
    // Release the previous layout's sockets before opening the next layout's feeds.
    images.forEach((img) => {
      if (!isActiveStreamImg(img)) detachStreamImg(img);
    });
    images.forEach((img) => {
      if (!targetCid || img.dataset.cid === targetCid) attachStreamImg(img, forceBust, requestTime);
    });
  }

  function isBlankStreamSrc(src) {
    return !src || src === BLANK_STREAM_PIXEL;
  }

  function setStreamFrameVisible(img, visible) {
    img.style.display = visible ? 'block' : 'none';
    const message = img.parentElement?.querySelector('.msg-box');
    if (message) message.style.display = visible ? 'none' : 'flex';
  }

  function handleStreamFailure(img) {
    if (!isActiveStreamImg(img) || isBlankStreamSrc(img.getAttribute('src'))) return;
    detachStreamImg(img);
    setStreamFrameVisible(img, false);
    const cam = cams.find((c) => c.id === img.dataset.cid);
    if (cam && (cam.checks?.feedAlive || cam.s === 'healthy' || cam.s === 'recovering')) {
      img._retryTimer = setTimeout(() => {
        img._retryTimer = null;
        attachStreamImg(img);
      }, 3500);
    }
  }

  window.handleStreamError = handleStreamFailure;

  window.handleStreamLoad = function(img, cid) {
    if (!isActiveStreamImg(img) || isBlankStreamSrc(img.getAttribute('src')) ||
        img.currentSrc !== img.src || img.naturalWidth <= 1) return;
    clearTimeout(img._streamLoadTimer);
    img._streamLoadTimer = null;
    setStreamFrameVisible(img, true);
    if (window.applyCameraRatio) window.applyCameraRatio(img, cid);
  };

  function gcd(a, b) {
    return b === 0 ? a : gcd(b, a % b);
  }

  function calcRatio(w, h) {
    if (!w || !h) return { text: '16:9', css: '16 / 9', val: 1.7778 };
    const d = gcd(w, h);
    const rw = Math.round(w / d);
    const rh = Math.round(h / d);
    return { text: `${rw}:${rh}`, css: `${rw} / ${rh}`, val: w / h };
  }

  window.applyCameraRatio = function(img, cid) {
    if (!img) return;
    const w = img.naturalWidth;
    const h = img.naturalHeight;
    if (!w || !h || w < 20 || h < 20) return;
    const ratio = calcRatio(w, h);
    const cam = cams.find((x) => x.id === cid);
    if (cam) {
      cam.aspect = ratio.text;
      cam.aspectRatio = ratio.css;
      cam.aspectVal = ratio.val;
      cam.resolution = `${w}×${h}`;
    }
    const video = img.closest('.video');
    if (video && !video.closest('.thumb')) {
      video.style.setProperty('--cam-aspect', ratio.css);
      video.style.setProperty('--cam-ratio', String(ratio.val));
    }
    const card = img.closest('.card');
    if (card) {
      const res = card.querySelector('.res-tag');
      if (res) res.textContent = `${w}×${h}`;
      const rat = card.querySelector('.ratio-val');
      if (rat) rat.textContent = ratio.text;
    }
  };

  function applyFitMode(mode) {
    fitMode = mode;
    try { localStorage.setItem('camhub_fit_mode', mode); } catch (_) {}
    document.querySelectorAll('.video').forEach((v) => {
      if (mode === 'cover') {
        v.classList.add('fill');
      } else {
        v.classList.remove('fill');
      }
    });
    const fitButtons = document.querySelectorAll('#fit-modes button');
    fitButtons.forEach((b) => {
      b.setAttribute('aria-pressed', b.dataset.fit === mode ? 'true' : 'false');
    });
  }

  const stats = (c) => `<div class="stats"><div><b>${c.fps.toFixed(1)} / 15</b><span>fps</span></div><div><b>${c.latencyMs} ms</b><span>latency</span></div><div><b class="ratio-val">${escapeHtml(c.aspect)}</b><span>ratio</span></div><div><b>${c.w}</b><span>web</span></div></div>`;
  const acts = (c, f) => {
    const ptzBtn = isCameraPtzSupported(c) ? `<button class="btn sm adm${ptzPanelOpen ? ' primary' : ''}" data-act="toggle-ptz" data-cid="${escapeHtml(c.id)}" title="Toggle PTZ Controller"><svg class="ico"><use href="#i-ptz"/></svg><span>PTZ</span></button>` : '';
    return `<div class="acts">${ptzBtn}${A(c, 'record', c.recording ? 'Stop' : 'Record', 'sm rec adm')}${A(c, 'restart-cam', 'Reload', 'sm adm')}${A(c, c.running ? 'stop-cam' : 'start-cam', c.running ? 'Stop' : 'Start', 'sm adm')}${A(c, 'config', 'Configure', 'sm adm')}${f}</div>`;
  };

  const card = (c, i) => {
    const s = ST[c.s] || ST.degraded;
    const isHealthy = isAuthenticated && (c.s === 'healthy' || (c.checks && c.checks.feedAlive));
    const fillCls = fitMode === 'cover' ? ' fill' : '';
    const isCam1 = c.id === 'v380-1';
    const lensCls = isCam1 && cam1GridLens !== 'all' ? ` lens-${cam1GridLens}` : '';
    const cardAspect = isCam1 && cam1GridLens === 'all' ? (c.aspectRatio || '16 / 27') : (c.aspectRatio || '16 / 9');
    const cardRatioVal = isCam1 && cam1GridLens === 'all' ? 0.5926 : (c.aspectVal || 1.7778);
    const cardRes = isCam1 && cam1GridLens !== 'all' ? '1920×1080 (16:9)' : (c.resolution || '1920×1080');
    const safeStreamUrl = sanitizeStreamUrl(c.streamUrl, `/proxy/stream/${c.id}`);
    const safeCid = escapeHtml(c.id);

    const lensPill = isCam1 ? `
      <div style="display:flex;align-items:center;gap:8px;margin:8px 0 4px;">
        <span style="font-size:11px;color:var(--muted);font-weight:600;">Lensa:</span>
        <div class="lens-pill">
          <button data-cam1-lens="all" aria-pressed="${cam1GridLens === 'all'}">3-in-1</button>
          <button data-cam1-lens="1" aria-pressed="${cam1GridLens === '1'}">L1 Atas</button>
          <button data-cam1-lens="2" aria-pressed="${cam1GridLens === '2'}">L2 Tengah</button>
          <button data-cam1-lens="3" aria-pressed="${cam1GridLens === '3'}">L3 Bawah</button>
        </div>
      </div>
    ` : '';

    return `
      <article class="card cam">
        <div class="video${fillCls}${lensCls}" id="feed-${safeCid}" style="--cam-aspect: ${cardAspect}; --cam-ratio: ${cardRatioVal};">
          ${bar(c, s)}
          <img class="mjpeg-stream" id="stream-img-${safeCid}" data-cid="${safeCid}" data-stream-src="${escapeHtml(safeStreamUrl)}" alt="${escapeHtml(c.n)}" 
            onerror="window.handleStreamError && window.handleStreamError(this, '${safeCid}', 'msg-${safeCid}');" 
            onload="window.handleStreamLoad && window.handleStreamLoad(this, '${safeCid}', 'msg-${safeCid}');" 
            style="${isHealthy ? 'display:block;' : 'display:none;'}">
          ${msg(c, `msg-${c.id}`)}
        </div>
        <div class="cmeta">
          <div class="ip">${escapeHtml(c.ip)} · ${escapeHtml(c.d)} <span class="res-tag">${escapeHtml(cardRes)}</span></div>
          ${lensPill}
          ${stats(c)}
          ${acts(c, `<button class="btn sm" data-focus="${i}">Focus</button>`)}
        </div>
      </article>
    `;
  };

  const mini = (c, i) => {
    const s = ST[c.s] || ST.degraded;
    const snapUrl = sanitizeStreamUrl(c.snapshotUrl || `/proxy/snapshot/${c.id}`, `/proxy/snapshot/${c.id}`);
    const isCam1 = c.id === 'v380-1';
    const thumbStyle = isCam1 ? 'position:absolute; inset:0; width:100% !important; height:100% !important; object-fit:cover !important; object-position:top center !important;' : 'position:absolute; inset:0; width:100% !important; height:100% !important; object-fit:cover !important; object-position:center !important;';
    const imgMarkup = isAuthenticated ? `
        <img class="thumb-snap" data-cid="${escapeHtml(c.id)}" data-snap-src="${escapeHtml(snapUrl)}" loading="lazy" src="${escapeHtml(snapUrl)}?t=${Date.now()}" alt="${escapeHtml(c.n)}"
          style="${thumbStyle}"
          onerror="this.style.display='none'; if(this.nextElementSibling) this.nextElementSibling.style.display='block';" 
          onload="this.style.display='block'; if(this.nextElementSibling) this.nextElementSibling.style.display='none';" />
        <svg class="ico nosig" style="width:30px;height:30px;opacity:.45;display:none;"><use href="#i-cam"/></svg>
    ` : `<svg class="ico nosig" style="width:30px;height:30px;opacity:.45;"><use href="#i-cam"/></svg>`;
    return `
      <div class="video" style="aspect-ratio: 16 / 9; width: 100%; overflow: hidden; background: #0a0a0a;">
        <div class="vbar">
          <span><i class="dot ${s[1]}"></i>CAM ${p2(i + 1)}</span>
          <em>${escapeHtml(s[2])}</em>
        </div>
        ${imgMarkup}
      </div>
      <div class="tl">
        <b>${escapeHtml(c.n)}</b>
        <span class="${s[1]}"><i class="dot"></i>${escapeHtml(s[0])}</span>
      </div>
    `;
  };

  const thumb = (c, i, a, k) => `<button class="thumb" ${k}="${i}"${a === null ? '' : ` aria-pressed="${a}"`} aria-label="${escapeHtml(c.n)}, ${escapeHtml((ST[c.s] || ST.degraded)[0])}">${mini(c, i)}</button>`;

  // --- PTZ Controller Operations & Rendering ---
  function renderPTZController(c) {
    const isCam1 = c.id === 'v380-1';
    if (!isCameraPtzSupported(c)) return '';

    const lens3Badge = isCam1 ? '<span class="res-tag" style="background:rgba(106,169,232,0.12);color:var(--good);border-color:rgba(106,169,232,0.25);">Lensa 3 · Motorized PTZ Base</span>' : '';

    return `
      <div class="ptz-container${ptzPanelOpen ? '' : ' hidden'}" id="ptz-panel" data-cid="${c.id}">
        <div class="ptz-header">
          <div class="ptz-title-wrap">
            <svg class="ico"><use href="#i-ptz"/></svg>
            <span class="ptz-title">PTZ Tactical Controller (ONVIF Profile S)</span>
            ${lens3Badge}
            <span class="ptz-status-badge" id="ptz-active-badge">Idle</span>
          </div>
          <div style="display:flex;align-items:center;gap:10px;">
            <div class="seg" id="ptz-mode-seg" role="group" aria-label="PTZ Movement Mode">
              <button class="btn sm" data-ptz-mode="continuous" aria-pressed="${ptzMode === 'continuous'}">Continuous</button>
              <button class="btn sm" data-ptz-mode="step" aria-pressed="${ptzMode === 'step'}">Step (Pulse)</button>
            </div>
            <button class="btn sm" id="btn-close-ptz" aria-label="Close PTZ controller">Close</button>
          </div>
        </div>

        <div class="ptz-controls-grid">
          <!-- 8-Way D-Pad -->
          <div class="ptz-dpad-wrapper">
            <div class="ptz-dpad" id="ptz-dpad" role="group" aria-label="Directional Controls">
              <button class="ptz-btn diag" data-ptz-dir="upleft" title="Up-Left (Diagonal)"><svg class="ico"><use href="#i-arrow-upleft"/></svg></button>
              <button class="ptz-btn" data-ptz-dir="up" title="Tilt Up"><svg class="ico"><use href="#i-arrow-up"/></svg></button>
              <button class="ptz-btn diag" data-ptz-dir="upright" title="Up-Right (Diagonal)"><svg class="ico"><use href="#i-arrow-upright"/></svg></button>
              <button class="ptz-btn" data-ptz-dir="left" title="Pan Left"><svg class="ico"><use href="#i-arrow-left"/></svg></button>
              <button class="ptz-btn center-stop" data-ptz-dir="stop" title="Emergency Stop"><svg class="ico"><use href="#i-stop"/></svg></button>
              <button class="ptz-btn" data-ptz-dir="right" title="Pan Right"><svg class="ico"><use href="#i-arrow-right"/></svg></button>
              <button class="ptz-btn diag" data-ptz-dir="downleft" title="Down-Left (Diagonal)"><svg class="ico"><use href="#i-arrow-downleft"/></svg></button>
              <button class="ptz-btn" data-ptz-dir="down" title="Tilt Down"><svg class="ico"><use href="#i-arrow-down"/></svg></button>
              <button class="ptz-btn diag" data-ptz-dir="downright" title="Down-Right (Diagonal)"><svg class="ico"><use href="#i-arrow-downright"/></svg></button>
            </div>
          </div>

          <!-- Right Section: Speed, Presets, Aux -->
          <div class="ptz-settings-panel">
            <!-- Speed Slider & Zoom -->
            <div class="ptz-setting-row">
              <span class="ptz-setting-label">Speed & Slew</span>
              <div class="ptz-speed-control">
                <input type="range" class="ptz-speed-slider" id="ptz-speed-range" min="0.1" max="1.0" step="0.05" value="${ptzSpeed}">
                <span class="ptz-speed-val" id="ptz-speed-val">${(ptzSpeed * 100).toFixed(0)}%</span>
              </div>
              <div class="seg" role="group" aria-label="Zoom Controls">
                <button class="btn sm" data-ptz-zoom="in" title="Zoom In"><svg class="ico"><use href="#i-zoom-in"/></svg> <span>Zoom +</span></button>
                <button class="btn sm" data-ptz-zoom="out" title="Zoom Out"><svg class="ico"><use href="#i-zoom-out"/></svg> <span>Zoom −</span></button>
              </div>
            </div>

            <!-- Presets Strip -->
            <div class="ptz-setting-row">
              <span class="ptz-setting-label">Preset Slots</span>
              <div class="ptz-presets-strip" id="ptz-presets-strip">
                <button class="ptz-preset-btn configured${activePresetId === 1 ? ' active' : ''}" data-preset="1" title="Preset 1 · Center / Home">1</button>
                <button class="ptz-preset-btn configured${activePresetId === 2 ? ' active' : ''}" data-preset="2" title="Preset 2 · Pintu Masuk">2</button>
                <button class="ptz-preset-btn configured${activePresetId === 3 ? ' active' : ''}" data-preset="3" title="Preset 3 · Lorong Utama">3</button>
                <button class="ptz-preset-btn${activePresetId === 4 ? ' active' : ''}" data-preset="4" title="Preset 4 (Empty)">4</button>
                <button class="ptz-preset-btn${activePresetId === 5 ? ' active' : ''}" data-preset="5" title="Preset 5 (Empty)">5</button>
              </div>
              <div style="display:flex;gap:6px;">
                <button class="btn sm adm" id="btn-save-preset" title="Save current position to selected preset"><svg class="ico"><use href="#i-bookmark"/></svg><span>Save Slot</span></button>
                <button class="btn sm adm" id="btn-clear-preset" title="Clear selected preset"><svg class="ico"><use href="#i-trash"/></svg><span>Clear</span></button>
              </div>
            </div>

            <!-- Auxiliary Light & Image Controls -->
            ${isCam1 ? `
            <div class="ptz-setting-row">
              <span class="ptz-setting-label">Auxiliary / IR</span>
              <div class="ptz-aux-group">
                <button class="btn sm" data-ptz-aux="light_auto" title="Set IR Light Auto"><svg class="ico"><use href="#i-bulb"/></svg><span>IR Auto</span></button>
                <button class="btn sm" data-ptz-aux="light_on" title="Force IR Light On">IR On</button>
                <button class="btn sm" data-ptz-aux="light_off" title="Force IR Light Off">IR Off</button>
                <button class="btn sm" data-ptz-aux="image_flip" title="Flip Image 180°"><svg class="ico"><use href="#i-flip"/></svg><span>Flip 180°</span></button>
              </div>
            </div>
            ` : ''}

            <!-- Monospace Keyboard Hints -->
            <div class="ptz-kbd-hints">
              <svg class="ico" style="width:14px;height:14px;"><use href="#i-kb"/></svg>
              <span>Tactical Keys: <kbd>↑</kbd><kbd>↓</kbd><kbd>←</kbd><kbd>→</kbd> Move &middot; <kbd>Space</kbd> Stop &middot; <kbd>+</kbd><kbd>−</kbd> Zoom &middot; <kbd>1-5</kbd> Presets</span>
            </div>
          </div>
        </div>
      </div>
    `;
  }

  async function sendPtzMove(cid, dir, speed, durationMs, mode) {
    activePtzDir = dir;
    updatePtzBadge(`Moving: ${dir.toUpperCase()}`, true);
    try {
      const res = await fetch('/api/ptz/move', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'same-origin',
        body: JSON.stringify({ id: cid, dir, speed, duration: durationMs, mode })
      });
      if (res.status === 401) { updatePtzBadge('Idle', false); return openAuthDialog(); }
      const data = await res.json().catch(() => ({}));
      if (res.status === 403 || !data.success) {
        toast(`PTZ: ${data.error || data.message || 'Failed'}`);
        updatePtzBadge('Idle', false);
      }
    } catch (e) {
      console.warn('PTZ move err:', e);
      updatePtzBadge('Idle', false);
    }
  }

  async function sendPtzStop(cid) {
    activePtzDir = null;
    updatePtzBadge('Idle', false);
    $$('.ptz-btn').forEach(b => b.classList.remove('active'));
    try {
      await fetch('/api/ptz/stop', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'same-origin',
        body: JSON.stringify({ id: cid })
      });
    } catch (e) {
      console.warn('PTZ stop err:', e);
    }
  }

  async function sendPtzZoom(cid, action, speed) {
    updatePtzBadge(`Zoom ${action.toUpperCase()}`, true);
    try {
      const res = await fetch('/api/ptz/zoom', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'same-origin',
        body: JSON.stringify({ id: cid, action, speed })
      });
      if (res.status === 401) return openAuthDialog();
      const data = await res.json().catch(() => ({}));
      toast(data.message || data.error || `Zoom ${action}`);
    } catch (e) {
      toast(`Zoom error: ${e.message}`);
    } finally {
      setTimeout(() => updatePtzBadge('Idle', false), 800);
    }
  }

  async function sendPtzPreset(cid, action, presetId, name) {
    activePresetId = presetId;
    updatePtzBadge(`Preset ${presetId}`, true);
    try {
      const res = await fetch('/api/ptz/preset', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'same-origin',
        body: JSON.stringify({ id: cid, action, preset: presetId, name })
      });
      if (res.status === 401) return openAuthDialog();
      const data = await res.json().catch(() => ({}));
      if (data.success) {
        toast(data.message);
        if (data.presets) refreshPresetPills(data.presets);
      } else {
        toast(`Preset: ${data.error || data.message || 'Failed'}`);
      }
    } catch (e) {
      toast(`Preset error: ${e.message}`);
    } finally {
      setTimeout(() => updatePtzBadge('Idle', false), 1000);
    }
  }

  async function sendPtzAux(cid, cmd) {
    try {
      const res = await fetch('/api/ptz/aux', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'same-origin',
        body: JSON.stringify({ id: cid, cmd })
      });
      if (res.status === 401) return openAuthDialog();
      const data = await res.json().catch(() => ({}));
      toast(data.message || data.error || `Command ${cmd} sent`);
    } catch (e) {
      toast(`Aux error: ${e.message}`);
    }
  }

  function updatePtzBadge(text, isMoving) {
    const badge = $('#ptz-active-badge');
    if (badge) {
      badge.textContent = text;
      if (isMoving) badge.classList.add('moving');
      else badge.classList.remove('moving');
    }
  }

  function refreshPresetPills(presets) {
    if (!Array.isArray(presets)) return;
    $$('.ptz-preset-btn').forEach(btn => {
      const pid = parseInt(btn.dataset.preset, 10);
      const p = presets.find(x => x.id === pid);
      if (p && p.configured) {
        btn.classList.add('configured');
        btn.title = p.name || `Preset ${pid}`;
      } else {
        btn.classList.remove('configured');
        btn.title = `Preset ${pid} (Empty)`;
      }
      if (pid === activePresetId) {
        btn.classList.add('active');
      } else {
        btn.classList.remove('active');
      }
    });
  }

  function bindPTZControls() {
    const ptzPanel = $('#ptz-panel');
    if (!ptzPanel) return;
    const cid = ptzPanel.dataset.cid;

    // Speed slider
    const speedRange = $('#ptz-speed-range');
    if (speedRange) {
      speedRange.oninput = (e) => {
        ptzSpeed = parseFloat(e.target.value);
        const valEl = $('#ptz-speed-val');
        if (valEl) valEl.textContent = `${(ptzSpeed * 100).toFixed(0)}%`;
      };
    }

    // 8-Way D-Pad Pointer Events
    $$('#ptz-dpad .ptz-btn').forEach(btn => {
      const dir = btn.dataset.ptzDir;
      btn.onpointerdown = (e) => {
        e.preventDefault();
        try { btn.setPointerCapture(e.pointerId); } catch (_) {}
        btn.classList.add('active');
        if (dir === 'stop') {
          sendPtzStop(cid);
        } else {
          sendPtzMove(cid, dir, ptzSpeed, ptzMode === 'step' ? ptzStepMs : null, ptzMode);
        }
      };
      btn.onpointerup = (e) => {
        btn.classList.remove('active');
        if (dir !== 'stop' && ptzMode === 'continuous') {
          sendPtzStop(cid);
        }
      };
      btn.onpointercancel = (e) => {
        btn.classList.remove('active');
        if (dir !== 'stop' && ptzMode === 'continuous') {
          sendPtzStop(cid);
        }
      };
    });

    // Preset Buttons
    $$('.ptz-preset-btn').forEach(btn => {
      btn.onclick = () => {
        const pid = parseInt(btn.dataset.preset, 10);
        activePresetId = pid;
        $$('.ptz-preset-btn').forEach(b => b.classList.remove('active'));
        btn.classList.add('active');
        sendPtzPreset(cid, 'goto', pid);
      };
    });

    // Save Preset
    const saveBtn = $('#btn-save-preset');
    if (saveBtn) {
      saveBtn.onclick = () => {
        const pName = prompt(`Enter a label for Preset ${activePresetId}:`, `Preset ${activePresetId}`);
        if (pName !== null) {
          sendPtzPreset(cid, 'set', activePresetId, pName);
        }
      };
    }

    // Clear Preset
    const clearBtn = $('#btn-clear-preset');
    if (clearBtn) {
      clearBtn.onclick = () => {
        sendPtzPreset(cid, 'clear', activePresetId);
      };
    }

    // Zoom Buttons
    $$('[data-ptz-zoom]').forEach(btn => {
      btn.onclick = () => {
        sendPtzZoom(cid, btn.dataset.ptzZoom, ptzSpeed);
      };
    });

    // Aux Buttons
    $$('[data-ptz-aux]').forEach(btn => {
      btn.onclick = () => {
        sendPtzAux(cid, btn.dataset.ptzAux);
      };
    });

    // Mode Toggle
    $$('[data-ptz-mode]').forEach(btn => {
      btn.onclick = () => {
        ptzMode = btn.dataset.ptzMode;
        $$('[data-ptz-mode]').forEach(b => b.setAttribute('aria-pressed', b.dataset.ptzMode === ptzMode ? 'true' : 'false'));
        toast(`PTZ Mode: ${ptzMode === 'continuous' ? 'Continuous (Hold to Move)' : 'Step (Pulse 400ms)'}`);
      };
    });

    // Close Button
    const closeBtn = $('#btn-close-ptz');
    if (closeBtn) {
      closeBtn.onclick = () => {
        stopActiveKeyboardPtz();
        ptzPanelOpen = false;
        ptzPanel.classList.add('hidden');
        const tBtn = $('#btn-toggle-ptz');
        if (tBtn) tBtn.classList.remove('active');
      };
    }

    // Fetch initial presets from server only when authenticated and PTZ panel is open
    if (isAuthenticated && ptzPanelOpen) {
      fetch(`/api/ptz/presets?id=${encodeURIComponent(cid)}`, { credentials: 'same-origin' })
        .then(r => (r.ok ? r.json() : null))
        .then(d => {
          if (d && d.presets) refreshPresetPills(d.presets);
        })
        .catch(() => {});
    }
  }

  // --- Digital Zoom & Pan Stage Controller ---
  function applyZoomTransform() {
    const stage = $('#video-zoom-stage');
    if (!stage) return;
    if (zoomLevel <= 1.0) {
      zoomLevel = 1.0;
      panX = 0;
      panY = 0;
    } else {
      const vp = $('#video-viewport');
      if (vp) {
        const rect = vp.getBoundingClientRect();
        const maxPanX = Math.max(0, (rect.width * (zoomLevel - 1)) / 2);
        const maxPanY = Math.max(0, (rect.height * (zoomLevel - 1)) / 2);
        panX = Math.max(-maxPanX, Math.min(maxPanX, panX));
        panY = Math.max(-maxPanY, Math.min(maxPanY, panY));
      }
    }
    stage.style.transform = `translate(${panX}px, ${panY}px) scale(${zoomLevel})`;

    const resetBtn = document.querySelector('[data-zoom="reset"]');
    if (resetBtn) resetBtn.textContent = `${zoomLevel.toFixed(1)}x`;

    const vp = $('#video-viewport');
    if (vp) {
      vp.style.cursor = zoomLevel > 1.0 ? (isDragging ? 'grabbing' : 'grab') : 'default';
    }
  }

  function setZoom(targetLevel) {
    zoomLevel = Math.max(1.0, Math.min(4.0, Math.round(targetLevel * 100) / 100));
    if (zoomLevel === 1.0) {
      panX = 0;
      panY = 0;
    }
    applyZoomTransform();
  }

  function bindVideoZoomAndPan() {
    const vp = $('#video-viewport');
    if (!vp) return;

    // Mouse wheel zoom
    vp.onwheel = (e) => {
      e.preventDefault();
      const delta = e.deltaY < 0 ? 0.25 : -0.25;
      setZoom(zoomLevel + delta);
    };

    // Double click to toggle zoom 1.0x <-> 2.0x
    vp.ondblclick = (e) => {
      e.preventDefault();
      setZoom(zoomLevel > 1.0 ? 1.0 : 2.0);
    };

    // Drag to pan when zoomed
    vp.onpointerdown = (e) => {
      if (zoomLevel <= 1.0 || e.button !== 0) return;
      isDragging = true;
      dragStartX = e.clientX;
      dragStartY = e.clientY;
      dragStartPanX = panX;
      dragStartPanY = panY;
      vp.classList.add('is-dragging');
      vp.style.cursor = 'grabbing';
      try { vp.setPointerCapture(e.pointerId); } catch (_) {}
    };

    vp.onpointermove = (e) => {
      if (!isDragging) return;
      panX = dragStartPanX + (e.clientX - dragStartX);
      panY = dragStartPanY + (e.clientY - dragStartY);
      applyZoomTransform();
    };

    const endDrag = (e) => {
      if (!isDragging) return;
      isDragging = false;
      vp.classList.remove('is-dragging');
      try { vp.releasePointerCapture(e.pointerId); } catch (_) {}
      applyZoomTransform();
    };

    vp.onpointerup = endDrag;
    vp.onpointercancel = endDrag;
  }

  // --- Fullscreen Controller ---
  function isPlayerFullscreen() {
    return Boolean(
      document.fullscreenElement ||
      document.webkitFullscreenElement ||
      document.mozFullScreenElement ||
      document.msFullscreenElement ||
      $('#mc')?.classList.contains('is-fullscreen')
    );
  }

  function updateFsButton() {
    const fsBtn = document.querySelector('[data-fs]');
    if (!fsBtn) return;
    const isFs = isPlayerFullscreen();
    fsBtn.textContent = isFs ? '⤡' : '⤢';
    fsBtn.setAttribute('title', isFs ? 'Keluar Layar Penuh (Esc / F)' : 'Layar Penuh (F)');
    fsBtn.setAttribute('aria-label', isFs ? 'Exit full screen' : 'Full screen');
  }

  function toggleFullscreen() {
    const mc = $('#mc');
    if (!mc) return;

    if (isPlayerFullscreen()) {
      if (document.exitFullscreen) {
        document.exitFullscreen().catch(() => {});
      } else if (document.webkitExitFullscreen) {
        document.webkitExitFullscreen();
      } else if (document.mozCancelFullScreen) {
        document.mozCancelFullScreen();
      }
      mc.classList.remove('is-fullscreen');
    } else {
      const reqFs = mc.requestFullscreen || mc.webkitRequestFullscreen || mc.mozRequestFullScreen || mc.msRequestFullscreen;
      if (reqFs) {
        reqFs.call(mc).catch(() => {
          mc.classList.add('is-fullscreen');
          updateFsButton();
        });
      } else {
        mc.classList.add('is-fullscreen');
      }
    }
    updateFsButton();
  }

  function renderSplitOtherCard(c, i) {
    const s = ST[c.s] || ST.degraded;
    const fillCls = fitMode === 'cover' ? ' fill' : '';
    const isPTZCapable = isCameraPtzSupported(c);
    const locText = c.d && c.d.toLowerCase().includes('port') ? `${c.ip} · ${c.d}` : `${c.ip} · ${c.d} · Port ${c.p}`;
    const safeSnapUrl = sanitizeStreamUrl(c.snapshotUrl || `/proxy/snapshot/${c.id}`, `/proxy/snapshot/${c.id}`);
    const safeCid = escapeHtml(c.id);
    const snapMarkup = isAuthenticated ? `
          <img class="thumb-snap" data-cid="${safeCid}" data-snap-src="${escapeHtml(safeSnapUrl)}" loading="lazy" src="${escapeHtml(safeSnapUrl)}?t=${Date.now()}" alt="${escapeHtml(c.n)}"
            style="position:absolute; inset:0; width:100%; height:100%; object-fit:cover;"
            onerror="this.style.display='none'; if(this.nextElementSibling) this.nextElementSibling.style.display='flex';"
            onload="this.style.display='block'; if(this.nextElementSibling) this.nextElementSibling.style.display='none';">
          <div class="msg-box" style="display:none;">
            <svg class="ico nosig" style="width:30px;height:30px;opacity:.5;"><use href="#i-cam"/></svg>
            <b>${escapeHtml(c.n)}</b>
          </div>` : `
          <div class="msg-box" style="display:flex;">
            <svg class="ico nosig" style="width:30px;height:30px;opacity:.5;"><use href="#i-cam"/></svg>
            <b>Sign in to view snapshot</b>
          </div>`;

    return `
      <article class="card cam split-other-card" id="card-${safeCid}">
        <div class="video${fillCls}" id="feed-${safeCid}" data-focus="${i}" style="--cam-aspect: 16 / 9; --cam-ratio: 1.7778; aspect-ratio: 16 / 9; width: 100%; cursor: pointer;" title="Klik untuk fokus ke ${escapeHtml(c.n)}">
          ${bar(c, s)}
          ${snapMarkup}
        </div>
        <div class="cmeta">
          <div class="mrow" style="margin-bottom:10px; gap:12px;">
            <div>
              <b class="nm" style="font-size:14.5px; line-height:1.2;">${escapeHtml(c.n)}</b>
              <div class="ip" style="margin-top:4px;">${escapeHtml(locText)} <span class="res-tag">${escapeHtml(c.resolution || '1920×1080 (16:9)')}</span></div>
            </div>
            <div style="display:flex;gap:8px;align-items:center;">
              ${isPTZCapable ? `<button class="btn sm adm" data-focus="${i}" title="Buka Kamera dan Kontroler PTZ"><svg class="ico"><use href="#i-ptz"/></svg><span>PTZ</span></button>` : ''}
              <button class="btn sm primary" data-focus="${i}" title="Tampilkan kamera ini sebagai fokus utama">
                <svg class="ico"><use href="#i-live"/></svg><span>Fokus Kamera</span>
              </button>
            </div>
          </div>
          ${stats(c)}
          <div class="acts" style="margin-top:4px;">
            ${A(c, 'record', c.recording ? 'Stop' : 'Record', 'sm rec adm')}
            ${A(c, 'restart-cam', 'Reload', 'sm adm')}
            ${A(c, c.running ? 'stop-cam' : 'start-cam', c.running ? 'Stop' : 'Start', 'sm adm')}
            ${A(c, 'config', 'Configure', 'sm adm')}
          </div>
        </div>
      </article>
    `;
  }

  // --- Live View Rendering ---
  function live() {
    $$('img.mjpeg-stream').forEach(detachStreamImg);
    const c = cams[sel] || cams[0], s = ST[c.s] || ST.degraded;
    const stage = $('#stage');
    const isHealthy = isAuthenticated && (c.s === 'healthy' || (c.checks && c.checks.feedAlive));
    const fillCls = fitMode === 'cover' ? ' fill' : '';
    const isCam1 = c.id === 'v380-1';
    const isOkam = c.id === 'okam-3' || c.id.startsWith('okam');
    const isSplit = (isCam1 && cam1LensMode === 'split') || (isOkam && okamLensMode === 'split');
    const safeMainUrl = sanitizeStreamUrl(c.streamUrl, `/proxy/stream/${c.id}`);
    const safeCid = escapeHtml(c.id);

    if (stage) {
      if (isSplit) {
        stage.classList.add('is-split');
        const otherCams = cams.map((x, i) => ({ cam: x, idx: i })).filter((item) => {
          if (isOkam) {
            return !['okam_1', 'okam_2', 'okam_3', 'okam-3'].includes(item.cam.id);
          }
          return item.cam.id !== c.id;
        });

        let splitHeaderHtml = '';
        let splitCardsHtml = '';

        if (isCam1) {
          splitHeaderHtml = `
            <div class="lens-bar">
              <span class="lens-bar-label">Sudut Pandang Lensa (Camera 1 · 3-in-1 Hardware):</span>
              <div class="seg" id="lens-selector" role="group" aria-label="Pilih Lensa Kamera 1">
                <button class="btn sm" data-lens="all" aria-pressed="false">Semua (3-in-1)</button>
                <button class="btn sm" data-lens="1" aria-pressed="false">Lensa 1 · Atas</button>
                <button class="btn sm" data-lens="2" aria-pressed="false">Lensa 2 · Tengah</button>
                <button class="btn sm" data-lens="3" aria-pressed="false">Lensa 3 · Bawah</button>
                <button class="btn sm" data-lens="split" aria-pressed="true">Split 3 Lensa</button>
              </div>
            </div>
          `;
          splitCardsHtml = `
            <div class="lens-split-grid">
              <div class="cam-split-card">
                <div class="video lens-1${fillCls}" style="aspect-ratio:16/9;">
                  <div class="vbar"><span><i class="dot ${s[1]}"></i>Lensa 1 · Atas (Panoramic)</span><em>Live · 1920×1080</em></div>
                  <img class="mjpeg-stream" data-cid="${safeCid}" data-stream-src="${escapeHtml(safeMainUrl)}" alt="Lensa 1" 
                    onerror="window.handleStreamError && window.handleStreamError(this, '${safeCid}', 'msg-lens-1');" 
                    onload="window.handleStreamLoad && window.handleStreamLoad(this, '${safeCid}', 'msg-lens-1');">
                  ${msg(c, 'msg-lens-1')}
                </div>
                <div class="cmeta" style="padding:10px 4px 2px;">
                  <div class="mrow">
                    <b>Lensa 1 · Panoramic Wide (Atas)</b>
                    <button class="btn sm" data-switch-lens="1">Perbesar Lensa 1</button>
                  </div>
                  <div class="ip">Sensor Utama · 1920×1080 · 16:9 widescreen</div>
                </div>
              </div>
              <div class="cam-split-card">
                <div class="video lens-2${fillCls}" style="aspect-ratio:16/9;">
                  <div class="vbar"><span><i class="dot ${s[1]}"></i>Lensa 2 · Tengah (Fixed Tele)</span><em>Live · 1920×1080</em></div>
                  <img class="mjpeg-stream" data-cid="${safeCid}" data-stream-src="${escapeHtml(safeMainUrl)}" alt="Lensa 2" 
                    onerror="window.handleStreamError && window.handleStreamError(this, '${safeCid}', 'msg-lens-2');" 
                    onload="window.handleStreamLoad && window.handleStreamLoad(this, '${safeCid}', 'msg-lens-2');">
                  ${msg(c, 'msg-lens-2')}
                </div>
                <div class="cmeta" style="padding:10px 4px 2px;">
                  <div class="mrow">
                    <b>Lensa 2 · Fixed Tele (Tengah)</b>
                    <button class="btn sm" data-switch-lens="2">Perbesar Lensa 2</button>
                  </div>
                  <div class="ip">Sensor Sekunder · 1920×1080 · 16:9 widescreen</div>
                </div>
              </div>
              <div class="cam-split-card">
                <div class="video lens-3${fillCls}" style="aspect-ratio:16/9;">
                  <div class="vbar"><span><i class="dot ${s[1]}"></i>Lensa 3 · Bawah (PTZ Rotasi)</span><em>Live · 1920×1080</em></div>
                  <img class="mjpeg-stream" data-cid="${safeCid}" data-stream-src="${escapeHtml(safeMainUrl)}" alt="Lensa 3" 
                    onerror="window.handleStreamError && window.handleStreamError(this, '${safeCid}', 'msg-lens-3');" 
                    onload="window.handleStreamLoad && window.handleStreamLoad(this, '${safeCid}', 'msg-lens-3');">
                  ${msg(c, 'msg-lens-3')}
                </div>
                <div class="cmeta" style="padding:10px 4px 2px;">
                  <div class="mrow">
                    <b>Lensa 3 · PTZ Rotasi (Bawah)</b>
                    <div style="display:flex;gap:6px;">
                      <button class="btn sm primary adm" data-open-ptz="v380-1"><svg class="ico"><use href="#i-ptz"/></svg> <span>PTZ</span></button>
                      <button class="btn sm" data-switch-lens="3">Perbesar Lensa 3</button>
                    </div>
                  </div>
                  <div class="ip">Sensor Gerak PTZ · 1920×1080 · 16:9 widescreen</div>
                </div>
              </div>
            </div>
          `;
        } else {
          // O-Kam Pro Multi-Camera Three Screens Mode (3 Independent Streams)
          if (!ptzPanelOpen && currentUserRole === 'admin') ptzPanelOpen = true;
          const o1 = cams.find((x) => x.id === 'okam_1') || { id: 'okam_1', n: 'O-Kam 1 · Panoramic Main', ip: c.ip, s: c.s, resolution: '1920×1080', streamUrl: '/proxy/stream/okam_1' };
          const o2 = cams.find((x) => x.id === 'okam_2') || { id: 'okam_2', n: 'O-Kam 2 · PTZ Motorik', ip: c.ip, s: c.s, resolution: '1920×1080', streamUrl: '/proxy/stream/okam_2', ptzSupported: true };
          const o3 = cams.find((x) => x.id === 'okam_3') || { id: 'okam_3', n: 'O-Kam 3 · Sub-Stream Sensor', ip: c.ip, s: c.s, resolution: '448×256', streamUrl: '/proxy/stream/okam_3' };
          const s1 = ST[o1.s] || ST.degraded;
          const s2 = ST[o2.s] || ST.degraded;
          const s3 = ST[o3.s] || ST.degraded;
          const u1 = sanitizeStreamUrl(o1.streamUrl, '/proxy/stream/okam_1');
          const u2 = sanitizeStreamUrl(o2.streamUrl, '/proxy/stream/okam_2');
          const u3 = sanitizeStreamUrl(o3.streamUrl, '/proxy/stream/okam_3');
          splitHeaderHtml = `
            <div class="lens-bar">
              <span class="lens-bar-label">Mode Tampilan O-Kam Pro (3 Kamera Independen):</span>
              <div class="seg" id="okam-lens-selector" role="group" aria-label="Pilih Kamera O-Kam">
                <button class="btn sm" data-okam-focus-lens="1" aria-pressed="false">O-Kam 1 · Panoramic</button>
                <button class="btn sm" data-okam-focus-lens="2" aria-pressed="false">O-Kam 2 · PTZ Motorik</button>
                <button class="btn sm" data-okam-focus-lens="3" aria-pressed="false">O-Kam 3 · Sub-Stream</button>
                <button class="btn sm" data-okam-focus-lens="split" aria-pressed="true">
                  <svg class="ico" style="width:14px;height:14px;margin-right:4px;"><use href="#i-grid"/></svg>
                  Three Screens (3 Kamera Sinkron)
                </button>
              </div>
            </div>
          `;
          splitCardsHtml = `
            <div class="okam-vertical-stack">
              <!-- O-Kam 1: Panoramic Main (10554/tcp/av0_0) -->
              <div class="okam-screen-card" data-split-cid="okam_1">
                <div class="video${fillCls}" style="aspect-ratio:16/9;">
                  <div class="vbar">
                    <span><i class="dot ${s1[1]}"></i>${escapeHtml(o1.n)}</span>
                    <em>${escapeHtml(s1[2])} · ${escapeHtml(o1.resolution || '1920×1080')}</em>
                  </div>
                  <img class="mjpeg-stream" data-cid="okam_1" data-stream-src="${escapeHtml(u1)}" alt="${escapeHtml(o1.n)}"
                    onerror="window.handleStreamError && window.handleStreamError(this, 'okam_1', 'msg-okam-1');" 
                    onload="window.handleStreamLoad && window.handleStreamLoad(this, 'okam_1', 'msg-okam-1');">
                  ${msg(o1, 'msg-okam-1')}
                </div>
                <div class="cmeta" style="padding:10px 14px 10px;">
                  <div class="mrow">
                    <div>
                      <b style="font-size:14px;">${escapeHtml(o1.n)}</b>
                      <div class="ip" style="font-size:12px;margin-top:2px;">RTSP Port 10554 (/tcp/av0_0) · <span class="res-tag">${escapeHtml(o1.resolution || '1920×1080')}</span> · 16:9 Widescreen</div>
                    </div>
                    <button class="btn sm" data-okam-switch-lens="1" title="Fokus ke O-Kam 1">Fokus O-Kam 1</button>
                  </div>
                </div>
              </div>

              <!-- O-Kam 2: PTZ Motorik (10555/tcp/av0_0) -->
              <div class="okam-screen-card is-active-ptz" data-split-cid="okam_2">
                <div class="video${fillCls}" style="aspect-ratio:16/9;">
                  <div class="vbar">
                    <span><i class="dot ${s2[1]}"></i>${escapeHtml(o2.n)}</span>
                    <em>${escapeHtml(s2[2])} · ${escapeHtml(o2.resolution || '1920×1080')}</em>
                  </div>
                  <img class="mjpeg-stream" data-cid="okam_2" data-stream-src="${escapeHtml(u2)}" alt="${escapeHtml(o2.n)}"
                    onerror="window.handleStreamError && window.handleStreamError(this, 'okam_2', 'msg-okam-2');" 
                    onload="window.handleStreamLoad && window.handleStreamLoad(this, 'okam_2', 'msg-okam-2');">
                  ${msg(o2, 'msg-okam-2')}
                </div>
                <div class="cmeta" style="padding:12px 14px 10px;">
                  <div class="mrow">
                    <div>
                      <b style="font-size:14px;" class="good-t">${escapeHtml(o2.n)}</b>
                      <div class="ip" style="font-size:12px;margin-top:2px;">RTSP Port 10555 (/tcp/av0_0) · <span class="res-tag">${escapeHtml(o2.resolution || '1920×1080')}</span> · Terhubung ke Kontroler PTZ</div>
                    </div>
                    <div style="display:flex;gap:6px;">
                      <button class="btn sm primary adm" data-open-ptz="okam_2"><svg class="ico"><use href="#i-ptz"/></svg> <span>Kontrol PTZ</span></button>
                      <button class="btn sm" data-okam-switch-lens="2" title="Fokus ke O-Kam 2">Fokus O-Kam 2</button>
                    </div>
                  </div>
                </div>
              </div>

              <!-- O-Kam 3: Sub-Stream Sensor (10554/tcp/av0_1) -->
              <div class="okam-screen-card" data-split-cid="okam_3">
                <div class="video${fillCls}" style="aspect-ratio:16/9;">
                  <div class="vbar">
                    <span><i class="dot ${s3[1]}"></i>${escapeHtml(o3.n)}</span>
                    <em>${escapeHtml(s3[2])} · ${escapeHtml(o3.resolution || '448×256')}</em>
                  </div>
                  <img class="mjpeg-stream" data-cid="okam_3" data-stream-src="${escapeHtml(u3)}" alt="${escapeHtml(o3.n)}"
                    onerror="window.handleStreamError && window.handleStreamError(this, 'okam_3', 'msg-okam-3');" 
                    onload="window.handleStreamLoad && window.handleStreamLoad(this, 'okam_3', 'msg-okam-3');">
                  ${msg(o3, 'msg-okam-3')}
                </div>
                <div class="cmeta" style="padding:10px 14px 10px;">
                  <div class="mrow">
                    <div>
                      <b style="font-size:14px;">${escapeHtml(o3.n)}</b>
                      <div class="ip" style="font-size:12px;margin-top:2px;">RTSP Port 10554 (/tcp/av0_1) · <span class="res-tag">${escapeHtml(o3.resolution || '448×256')}</span> · Independent Worker</div>
                    </div>
                    <button class="btn sm" data-okam-switch-lens="3" title="Fokus ke O-Kam 3">Fokus O-Kam 3</button>
                  </div>
                </div>
              </div>
            </div>
          `;
        }

        const splitTargetCam = isOkam ? (cams.find((x) => x.id === 'okam_2') || c) : c;
        stage.innerHTML = `
          <div class="card cam">
            ${splitHeaderHtml}
            ${splitCardsHtml}
            ${renderPTZController(splitTargetCam)}
            <div class="cmeta" style="margin-top:14px;">
              <div class="mrow">
                <div>
                  <b class="nm">${escapeHtml(c.n)} (3 Kamera Aktif Simultan)</b>
                  <div class="ip">${escapeHtml(c.ip)} · ${escapeHtml(c.d)} · Port ${escapeHtml(c.p)} <span class="res-tag">3 Stream Independen</span></div>
                </div>
                ${acts(splitTargetCam, '')}
              </div>
              ${stats(c)}
              <div class="signal-checks">
                <div class="signal-check"><i class="dot ${c.checks.portListening ? 'good-t' : 'bad-t'}"></i>Port :${escapeHtml(c.p)}</div>
                <div class="signal-check"><i class="dot ${c.checks.feedAlive ? 'good-t' : 'warn-t'}"></i>Feed Stream</div>
                <div class="signal-check"><i class="dot ${!c.checks.streamFrozen ? 'good-t' : 'bad-t'}"></i>Freeze Detector</div>
                <div class="signal-check"><i class="dot ${c.checks.fpsAdequate ? 'good-t' : 'warn-t'}"></i>FPS Quality</div>
              </div>
              ${c.circuitBreakerTripped ? `<div class="alert" style="margin-top:10px;"><svg class="ico"><use href="#i-warn"/></svg><p><b>Circuit Breaker Tripped</b><span>Camera exceeded restart limits. <button class="btn sm adm" data-act="reset-cb" data-cid="${safeCid}" style="margin-left:8px;">Reset Breaker</button></span></p></div>` : ''}
            </div>
          </div>
          <section class="split-fleet-section">
            <div class="split-fleet-header">
              <div class="split-fleet-title">
                <svg class="ico"><use href="#i-grid"/></svg>
                <span>Kamera Armada Lainnya</span>
                <span class="split-fleet-badge">${otherCams.length} Kamera Terhubung</span>
              </div>
              <span class="split-fleet-hint">Klik kartu atau tombol "Fokus Kamera" untuk menampilkan kamera sebagai tampilan utama</span>
            </div>
            <div class="split-fleet-grid">
              ${otherCams.map(item => renderSplitOtherCard(item.cam, item.idx)).join('')}
            </div>
          </section>
        `;
      } else {
        stage.classList.remove('is-split');
        const lensCls = isCam1 && cam1LensMode !== 'all' ? ` lens-${cam1LensMode}` : '';
        const stageAspect = isCam1 && cam1LensMode !== 'all' ? '16 / 9' : (c.aspectRatio || '16 / 9');
        const stageRatioVal = isCam1 && cam1LensMode !== 'all' ? 1.7778 : (c.aspectVal || 1.7778);
        const stageRes = isCam1 && cam1LensMode !== 'all' ? '1920×1080 (16:9)' : (c.resolution || '1920×1080');
        const lensTitle = isCam1 && cam1LensMode === '1' ? 'Camera 1 · Lensa 1 (Atas - Panoramic)' : (isCam1 && cam1LensMode === '2' ? 'Camera 1 · Lensa 2 (Tengah - Fixed Tele)' : (isCam1 && cam1LensMode === '3' ? 'Camera 1 · Lensa 3 (Bawah - PTZ Rotasi)' : c.n));

        const lensBar = isCam1 ? `
          <div class="lens-bar">
            <span class="lens-bar-label">Sudut Pandang Lensa (3-in-1 Hardware):</span>
            <div class="seg" id="lens-selector" role="group" aria-label="Pilih Lensa Kamera 1">
              <button class="btn sm" data-lens="all" aria-pressed="${cam1LensMode === 'all'}">Semua (3-in-1)</button>
              <button class="btn sm" data-lens="1" aria-pressed="${cam1LensMode === '1'}">Lensa 1 · Atas</button>
              <button class="btn sm" data-lens="2" aria-pressed="${cam1LensMode === '2'}">Lensa 2 · Tengah</button>
              <button class="btn sm" data-lens="3" aria-pressed="${cam1LensMode === '3'}">Lensa 3 · Bawah</button>
              <button class="btn sm" data-lens="split" aria-pressed="false">Split 3 Lensa</button>
            </div>
          </div>
        ` : (isOkam ? `
          <div class="lens-bar">
            <span class="lens-bar-label">Pilih Kamera O-Kam Pro (Multi-Camera):</span>
            <div class="seg" id="okam-lens-selector" role="group" aria-label="Pilih Kamera O-Kam">
              <button class="btn sm" data-okam-focus-lens="1" aria-pressed="${c.id === 'okam_1' && okamLensMode !== 'split'}">O-Kam 1 · Panoramic</button>
              <button class="btn sm" data-okam-focus-lens="2" aria-pressed="${c.id === 'okam_2' && okamLensMode !== 'split'}">O-Kam 2 · PTZ Motorik</button>
              <button class="btn sm" data-okam-focus-lens="3" aria-pressed="${c.id === 'okam_3' && okamLensMode !== 'split'}">O-Kam 3 · Sub-Stream</button>
              <button class="btn sm" data-okam-focus-lens="split" aria-pressed="${okamLensMode === 'split'}">Three Screens (3 Kamera)</button>
            </div>
          </div>
        ` : '');

        stage.innerHTML = `
          <div class="card cam">
            ${lensBar}
            <div class="video big${fillCls}${lensCls}" id="mc" style="--cam-aspect: ${stageAspect}; --cam-ratio: ${stageRatioVal};">
              ${bar(c, s)}
              <div class="video-viewport" id="video-viewport" title="Scroll untuk Zoom · Drag untuk Pan · Double-click untuk Reset/Toggle">
                <div class="video-zoom-stage" id="video-zoom-stage">
                  <img class="mjpeg-stream" id="stream-img-main" data-cid="${safeCid}" data-stream-src="${escapeHtml(safeMainUrl)}" alt="${escapeHtml(c.n)}" 
                    onerror="window.handleStreamError && window.handleStreamError(this, '${safeCid}', 'msg-main');" 
                    onload="window.handleStreamLoad && window.handleStreamLoad(this, '${safeCid}', 'msg-main');"
                    style="${isHealthy ? 'display:block;' : 'display:none;'}">
                  ${msg(c, 'msg-main')}
                </div>
              </div>
              <div class="vfoot">
                <span class="ts"></span>
                <span class="res-tag">${escapeHtml(stageRes)}</span>
                <div class="zoom">
                  ${isCameraPtzSupported(c) ? `
                  <button class="btn ptz-toggle-btn adm${ptzPanelOpen ? ' active' : ''}" id="btn-toggle-ptz" title="Toggle PTZ Tactical Controller">
                    <svg class="ico"><use href="#i-ptz"/></svg><span>PTZ</span>
                  </button>
                  ` : ''}
                  <button class="btn" data-zoom="in" title="Perbesar (Zoom In)" aria-label="Zoom in">+</button>
                  <button class="btn" data-zoom="reset" title="Kembalikan Zoom (1.0x)" aria-label="Reset zoom">${zoomLevel.toFixed(1)}x</button>
                  <button class="btn" data-zoom="out" title="Perkecil (Zoom Out)" aria-label="Zoom out">−</button>
                  <button class="btn" data-fs title="Layar Penuh (F)" aria-label="Full screen">⤢</button>
                </div>
              </div>
            </div>
            ${renderPTZController(c)}
            <div class="cmeta">
              <div class="mrow">
                <div>
                  <b class="nm">${escapeHtml(lensTitle)}</b>
                  <div class="ip">${escapeHtml(c.ip)} · ${escapeHtml(c.d)} · Port ${escapeHtml(c.p)} <span class="res-tag">${escapeHtml(stageRes)}</span></div>
                </div>
                ${acts(c, '')}
              </div>
              ${stats(c)}
              <div class="signal-checks">
                <div class="signal-check"><i class="dot ${c.checks.portListening ? 'good-t' : 'bad-t'}"></i>Port :${escapeHtml(c.p)}</div>
                <div class="signal-check"><i class="dot ${c.checks.feedAlive ? 'good-t' : 'warn-t'}"></i>Feed Stream</div>
                <div class="signal-check"><i class="dot ${!c.checks.streamFrozen ? 'good-t' : 'bad-t'}"></i>Freeze Detector</div>
                <div class="signal-check"><i class="dot ${c.checks.fpsAdequate ? 'good-t' : 'warn-t'}"></i>FPS Quality</div>
              </div>
              ${c.circuitBreakerTripped ? `<div class="alert" style="margin-top:10px;"><svg class="ico"><use href="#i-warn"/></svg><p><b>Circuit Breaker Tripped</b><span>Camera exceeded restart limits. <button class="btn sm adm" data-act="reset-cb" data-cid="${safeCid}" style="margin-left:8px;">Reset Breaker</button></span></p></div>` : ''}
            </div>
          </div>
          <div class="side">
            ${cams.map((x, i) => thumb(x, i, i === sel, 'data-thumb')).join('')}
          </div>
        `;
      }
    }

    const camsGrid = $('#cams');
    if (camsGrid) camsGrid.innerHTML = cams.map(card).join('');

    // Ensure layout visibility and active stream sockets are strictly synchronized
    const isGrid = $('#layouts button[data-l="grid"]')?.getAttribute('aria-pressed') === 'true';
    layout(isGrid ? 'grid' : 'focus');

    bindPTZControls();
    bindVideoZoomAndPan();
    applyZoomTransform();
    updateFsButton();
    applyFitMode(fitMode);
    tick();
  }

  function reloadAllStreams(targetCid) {
    syncActiveStreams(true, targetCid || null);
  }

  function updateLiveStats() {
    const c = cams[sel] || cams[0];
    const s = ST[c.s] || ST.degraded;
    const isGrid = $('#layouts button[data-l="grid"]')?.getAttribute('aria-pressed') === 'true';

    if (isAuthenticated && activeTabIndex === 0) {
      const requestTime = Date.now();
      $$('img.mjpeg-stream').forEach((img) => {
        const cam = cams.find((item) => item.id === img.dataset.cid);
        if (cam && (cam.checks?.feedAlive || cam.s === 'healthy' || cam.s === 'recovering')) {
          attachStreamImg(img, false, requestTime);
        }
      });
    }

    if (isAuthenticated && activeTabIndex === 0 && !isGrid) {
      $$('.side .thumb-snap').forEach((img) => {
        const cam = cams.find((item) => item.id === img.dataset.cid);
        if (cam?.checks?.feedAlive && img.complete && img.naturalWidth === 0) {
          img.src = `${img.dataset.snapSrc}?t=${Date.now()}`;
        }
      });
    }

    // Update main stage OSD bar & stats
    const mainBar = $('#mc .vbar');
    if (mainBar) {
      mainBar.innerHTML = `<span><i class="dot ${s[1]}"></i>${escapeHtml(c.n)}</span><em>${escapeHtml(s[2])}</em>`;
    }
    const stageMeta = $('#stage .cmeta');
    if (stageMeta) {
      const statsBox = stageMeta.querySelector('.stats');
      if (statsBox) {
        statsBox.innerHTML = `<div><b>${c.fps.toFixed(1)} / 15</b><span>fps</span></div><div><b>${c.latencyMs} ms</b><span>latency</span></div><div><b class="ratio-val">${escapeHtml(c.aspect)}</b><span>ratio</span></div><div><b>${c.w}</b><span>web</span></div>`;
      }
      const resTag = stageMeta.querySelector('.res-tag');
      if (resTag && c.resolution) resTag.textContent = c.resolution;
      const checksBox = stageMeta.querySelector('.signal-checks');
      if (checksBox) {
        checksBox.innerHTML = `
          <div class="signal-check"><i class="dot ${c.checks.portListening ? 'good-t' : 'bad-t'}"></i>Port :${escapeHtml(c.p)}</div>
          <div class="signal-check"><i class="dot ${c.checks.feedAlive ? 'good-t' : 'warn-t'}"></i>Feed Stream</div>
          <div class="signal-check"><i class="dot ${!c.checks.streamFrozen ? 'good-t' : 'bad-t'}"></i>Freeze Detector</div>
          <div class="signal-check"><i class="dot ${c.checks.fpsAdequate ? 'good-t' : 'warn-t'}"></i>FPS Quality</div>
        `;
      }
    }

    // Update split cards in Three Screens mode
    $$('.okam-screen-card[data-split-cid]').forEach((cardEl) => {
      const scid = cardEl.dataset.splitCid;
      const cam = cams.find((item) => item.id === scid);
      if (cam) {
        const cs = ST[cam.s] || ST.degraded;
        const vbar = cardEl.querySelector('.vbar');
        if (vbar) {
          vbar.innerHTML = `<span><i class="dot ${cs[1]}"></i>${escapeHtml(cam.n)}</span><em>${escapeHtml(cs[2])} · ${escapeHtml(cam.resolution || '1920×1080')}</em>`;
        }
        const resTag = cardEl.querySelector('.res-tag');
        if (resTag && cam.resolution) resTag.textContent = cam.resolution;
      }
    });

    // Update grid cards ONLY when in Grid mode on Live View
    cams.forEach((cam) => {
      const cardEl = $(`#feed-${cam.id}`)?.closest('.card');
      if (cardEl) {
        const cs = ST[cam.s] || ST.degraded;
        const vbar = cardEl.querySelector('.vbar');
        if (vbar) vbar.innerHTML = `<span><i class="dot ${cs[1]}"></i>${escapeHtml(cam.n)}</span><em>${escapeHtml(cs[2])}</em>`;
        const statsBox = cardEl.querySelector('.stats');
        if (statsBox) {
          statsBox.innerHTML = `<div><b>${cam.fps.toFixed(1)} / 15</b><span>fps</span></div><div><b>${cam.latencyMs} ms</b><span>latency</span></div><div><b class="ratio-val">${escapeHtml(cam.aspect)}</b><span>ratio</span></div><div><b>${cam.w}</b><span>web</span></div>`;
        }
        const resTag = cardEl.querySelector('.res-tag');
        if (resTag && cam.resolution) resTag.textContent = cam.resolution;
      }
    });
  }

  // --- Dashboard Rendering ---
  function dash() {
    const n = cams.length, h = cnt('healthy') + cnt('recovering'), d = cnt('degraded'), o = cnt('offline');
    if ($('#fleet-total')) $('#fleet-total').textContent = n;
    if ($('#fleet-healthy')) $('#fleet-healthy').textContent = h;
    if ($('#fleet-degraded')) $('#fleet-degraded').textContent = d;
    if ($('#fleet-offline')) $('#fleet-offline').textContent = o;

    const nowTime = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
    const mon = h === n
      ? `${h} of ${n} cameras connected and streaming normally. Checked ${nowTime}.`
      : `${h} of ${n} cameras connected.${d ? ` ${d} degraded and waiting for frames.` : ''}${o ? ` ${o} offline.` : ''}`;
    sentences[1] = mon;
    if (activeTabIndex === 1 && $('#sentence')) {
      $('#sentence').textContent = mon;
    }
    if ($('#hcount')) $('#hcount').innerHTML = `<i class="dot ${d || o ? 'warn-t' : 'good-t'}"></i>${h} healthy · ${d} degraded · ${o} offline`;

    const prev = $('#prev');
    if (prev && activeTabIndex === 1) {
      const previewKey = JSON.stringify([isAuthenticated, cams.map((c) => [c.id, c.n, c.s, c.snapshotUrl])]);
      const now = Date.now();
      const refreshDue = now - dashboardPreviewUpdatedAt >= 10000 &&
        [...prev.querySelectorAll('.thumb-snap')].every((img) => img.complete);
      if (prev.dataset.previewKey !== previewKey || refreshDue) {
        prev.dataset.previewKey = previewKey;
        dashboardPreviewUpdatedAt = now;
        prev.innerHTML = cams.map((c, i) => thumb(c, i, null, 'data-prev')).join('');
      }
    }

    const pickEl = $('#pick');
    if (pickEl && pickEl.children.length === 0) {
      pickEl.innerHTML = cams.map((c, i) => `<button aria-pressed="${i === pick}" data-i="${i}">${escapeHtml(c.shortName || `Cam ${i + 1}`)}</button>`).join('');
    }

    path();
    drawFps();
    if (activeTabIndex === 1 && isAuthenticated) updateDashEvents();
  }

  function renderDashRecentEvents(recentBox) {
    if (!recentBox) return;
    if (!dashEventsCache || dashEventsCache.length === 0) {
      recentBox.innerHTML = '<div class="empty" style="padding:14px;"><p>No recent events captured</p></div>';
      if ($('#ev-count')) $('#ev-count').textContent = '0 recent';
      return;
    }
    if ($('#ev-count')) $('#ev-count').textContent = `${dashEventsCache.length} recent`;
    recentBox.innerHTML = dashEventsCache.slice(0, 3).map((ev) => {
      const cid = ev.cameraId || ev.camera_id || '';
      const camName = ev.cameraName || ev.camera_name || (cams.find((c) => c.id === cid)?.n) || cid || 'Camera';
      const isAi = !!(ev.primaryClass || (ev.detectedObjects && ev.detectedObjects.length > 0));
      const label = ev.primaryClass
        ? `${ev.primaryClass.charAt(0).toUpperCase() + ev.primaryClass.slice(1)} detected`
        : `Motion detected (${Math.round(ev.score || 0)}%)`;
      return `
        <div class="ev" style="cursor:pointer;" data-ev-snap="${escapeHtml(ev.id)}">
          <span class="dot ${isAi ? 'good-t' : 'warn-t'}"></span>
          <div style="flex:1;min-width:0;">
            <b>${escapeHtml(camName)}</b>
            <span>${escapeHtml(label)} · ${formatDateTime(ev.timestamp)}</span>
          </div>
        </div>
      `;
    }).join('');
  }

  async function updateDashEvents(force = false) {
    const recentBox = $('#dash-recent-events');
    if (!recentBox || !isAuthenticated) return;

    renderDashRecentEvents(recentBox);

    const isStale = dashEventsLoadedAt === 0 || (Date.now() - dashEventsLoadedAt) >= 15000;
    if (!force && !isStale) return;

    if (!dashEventsInFlight) {
      const reqAuthEpoch = authEpoch;
      const reqMutGen = dashEventsMutationGen;
      dashEventsInFlight = (async () => {
        try {
          const res = await fetch('/api/events?limit=6', { credentials: 'same-origin' });
          if (res.ok) {
            const data = await res.json();
            if (isAuthenticated && reqAuthEpoch === authEpoch && reqMutGen === dashEventsMutationGen) {
              dashEventsCache = data.events || [];
              dashEventsLoadedAt = Date.now();
            }
          }
        } catch (e) {
        } finally {
          dashEventsInFlight = null;
        }
      })();
    }
    await dashEventsInFlight;
    if (isAuthenticated) renderDashRecentEvents($('#dash-recent-events'));
  }

  // --- AGENT 2: Pipeline Inspector ---
  function path() {
    const c = cams[pick] || cams[0];
    if ($('#pcam')) $('#pcam').textContent = c.shortName || `Camera ${pick + 1}`;
    const isHealthy = (c.s === 'healthy' || c.s === 'recovering') && c.fps > 0;
    const noteEl = $('#path-note');
    if (noteEl) {
      noteEl.className = isHealthy ? 'alert good' : 'alert';
      const useEl = noteEl.querySelector('use');
      if (useEl) useEl.setAttribute('href', isHealthy ? '#i-check' : '#i-warn');
    }
    if ($('#path-note-title')) {
      $('#path-note-title').textContent = isHealthy ? 'Pipeline nominal' : 'Bottleneck detected';
    }
    if ($('#path-note-msg')) {
      $('#path-note-msg').textContent = isHealthy
        ? `Streaming smoothly at ${c.fps.toFixed(1)} fps (${c.resolution || '1920×1080'}) with ${c.latencyMs} ms latency.`
        : `Tidak ada frame diterima dari sumber kamera. Pastikan kamera terhubung di IP ${c.ip}.`;
    }
    if ($('#dl-last-frame')) $('#dl-last-frame').textContent = isHealthy ? 'Live (< 0.2s)' : (c.lastFrame || '--');
    if ($('#dl-queue')) $('#dl-queue').textContent = c.queue || '0 / 0';
    if ($('#dl-errors')) $('#dl-errors').textContent = String(c.decodeErrors || 0);
    if ($('#dl-stage')) $('#dl-stage').textContent = isHealthy ? 'Nominal' : (c.stage || 'Camera source');
    if ($('#dl-port')) $('#dl-port').textContent = `${c.p} · ${c.checks?.portListening ? 'Listening' : 'Closed'}`;

    const isDegraded = !isHealthy;
    const flow = $('#flow');
    if (flow) {
      const nodes = [
        { label: 'Source', fps: `${c.fps.toFixed(1)} fps`, bad: isDegraded },
        { label: 'LAN', fps: `${c.fps.toFixed(1)} fps`, bad: false },
        { label: 'Decoder', fps: `${c.fps.toFixed(1)} fps`, bad: false },
        { label: 'MJPEG', fps: `${c.fps.toFixed(1)} fps`, bad: false },
        { label: 'Browser', fps: `${c.fps.toFixed(1)} fps`, bad: false }
      ];

      flow.innerHTML = nodes
        .map(
          (n, i) => `
        ${i ? '<svg class="ico"><use href="#i-arrow"/></svg>' : ''}
        <div class="node ${n.bad ? 'bad' : ''}">
          <b>${n.label}</b>
          <span>${n.fps}</span>
        </div>
      `
        )
        .join('');
    }
  }

  // --- Canvas FPS History Chart ---
  function drawFps() {
    const cv = $('#fps-chart-canvas');
    if (!cv) return;
    const r = cv.getBoundingClientRect();
    if (!r.width) return;
    const d = window.devicePixelRatio || 1;
    const x = cv.getContext('2d');
    const T = 12, B = r.height - 8;
    const isLight = getTheme() === 'light';

    cv.width = r.width * d;
    cv.height = r.height * d;
    x.scale(d, d);

    x.font = '11px Urbanist, system-ui, sans-serif';
    x.fillStyle = isLight ? '#5b6064' : '#6f6f6f';
    x.strokeStyle = isLight ? 'rgba(22, 26, 30, 0.12)' : 'rgba(255, 255, 255, 0.1)';
    x.lineWidth = 1;

    [[T, '15'], [B, '0']].forEach(([y, l]) => {
      x.beginPath();
      x.moveTo(24, y);
      x.lineTo(r.width, y);
      x.stroke();
      x.fillText(l, 0, y + 4);
    });

    cams.forEach((c, i) => {
      const history = fpsHistory[c.id] || [];
      const val = c.fps || 0;
      const y = B - (val / 15) * (B - T);

      x.strokeStyle = i === 0 ? (isLight ? '#16191d' : '#f2f2f2') : col[i];
      x.lineWidth = 2.5;

      if (history.length > 1) {
        x.beginPath();
        const step = (r.width - 24) / Math.max(history.length - 1, 1);
        history.forEach((pt, idx) => {
          const ptY = B - (Math.min(pt, 15) / 15) * (B - T);
          if (idx === 0) x.moveTo(24, ptY);
          else x.lineTo(24 + idx * step, ptY);
        });
        x.stroke();
      } else {
        x.setLineDash([5, 10]);
        x.lineDashOffset = -i * 5;
        x.beginPath();
        x.moveTo(24, y);
        x.lineTo(r.width, y);
        x.stroke();
        x.setLineDash([]);
      }

      const fpsValEl = $(`#fps-val-${i + 1}`);
      if (fpsValEl) fpsValEl.textContent = `${val.toFixed(1)} fps`;
    });

    const hasAnyFps = cams.some((c) => c.fps > 0);
    const emptyEl = $('#fps-empty');
    if (emptyEl) emptyEl.hidden = hasAnyFps;
  }

  // --- Clock & Uptime Tick ---
  function tick() {
    const d = new Date();
    const t = `${d.getFullYear()}-${p2(d.getMonth() + 1)}-${p2(d.getDate())} ${p2(d.getHours())}:${p2(d.getMinutes())}:${p2(d.getSeconds())}`;
    $$('.ts').forEach((e) => { e.textContent = t; });

    const u = Math.floor((Date.now() - t0) / 1000);
    const uptimeStr = `${Math.floor(u / 3600)}h ${p2(Math.floor((u % 3600) / 60))}m ${p2(u % 60)}s`;
    if ($('#sbf-uptime')) $('#sbf-uptime').textContent = `Uptime ${uptimeStr}`;

    cams.forEach((c) => {
      if (c.recording && c.recordStartTime) {
        const el = $(`#rec-timer-${c.id}`);
        if (el) el.textContent = formatDuration(Math.floor((Date.now() - c.recordStartTime) / 1000));
      }
    });
  }
  setInterval(tick, 1000);

  // --- Sliding Pill Navigation Tabs ---
  const track = $('#track');

  function syncTopTabsState(i) {
    if (!track) return;
    track.querySelectorAll('.tab[data-go]').forEach((t) => {
      if (+t.dataset.go === i) t.setAttribute('aria-current', 'page');
      else t.removeAttribute('aria-current');
    });

    const moreBtn = $('#tab-more-btn');
    const moreLabel = $('#tab-more-label');
    const moreItems = track.querySelectorAll('.tab-more-item');

    moreItems.forEach((it) => {
      if (+it.dataset.go === i) it.setAttribute('aria-current', 'page');
      else it.removeAttribute('aria-current');
    });

    if (i >= 4 && i <= 7) {
      if (moreBtn) moreBtn.setAttribute('aria-current', 'page');
      if (moreLabel) {
        const shortNames = { 4: 'Storage', 5: 'Diagnostics', 6: 'Alerts', 7: 'Setup' };
        moreLabel.textContent = shortNames[i] || tabs[i][0];
      }
    } else {
      if (moreBtn) moreBtn.removeAttribute('aria-current');
      if (moreLabel) moreLabel.textContent = 'More';
    }
  }

  function initTabs() {
    if (!track) return;
    const primaryHtml = tabs.slice(0, 4).map((t, i) =>
      `<button class="tab" data-go="${i}">${t[0]}${t[2] !== undefined ? `<i>${t[2]}</i>` : ''}</button>`
    ).join('');

    const notifItem = tabs[6];
    const notifCount = notifItem && notifItem[2] ? notifItem[2] : 0;

    const moreHtml = `
      <div class="tab-more-wrap" id="tab-more-wrap">
        <button type="button" class="tab tab-more-btn" id="tab-more-btn" aria-haspopup="menu" aria-expanded="false">
          <span id="tab-more-label">More</span>
          <svg class="ico sm" style="width:14px;height:14px"><use href="#i-arrow-down"/></svg>
        </button>
        <div class="tab-more-menu" id="tab-more-menu" role="menu">
          <button type="button" class="tab-more-item" data-go="4" role="menuitem">
            <svg class="ico"><use href="#i-db"/></svg>
            <span>Storage &amp; Retention</span>
          </button>
          <button type="button" class="tab-more-item" data-go="5" role="menuitem">
            <svg class="ico"><use href="#i-pulse"/></svg>
            <span>Diagnostics</span>
          </button>
          <button type="button" class="tab-more-item" data-go="6" role="menuitem">
            <svg class="ico"><use href="#i-bell"/></svg>
            <span>Notifications</span>
            <i id="more-notif-cnt" style="${notifCount > 0 ? '' : 'display:none'}">${notifCount}</i>
          </button>
          <button type="button" class="tab-more-item" data-go="7" role="menuitem">
            <svg class="ico"><use href="#i-gear"/></svg>
            <span>Setup &amp; Security</span>
          </button>
        </div>
      </div>
    `;

    track.innerHTML = '<span class="pill" id="pill"></span>' + primaryHtml + moreHtml;
    syncTopTabsState(activeTabIndex);
  }

  function move() {
    const p = $('#pill');
    const a = track ? track.querySelector('.tab[aria-current="page"]') : null;
    if (!p || !track) return;
    if (a) {
      const tr = track.getBoundingClientRect();
      const ar = a.getBoundingClientRect();
      const x = Math.round((ar.left - tr.left) * 10) / 10;
      const y = Math.round((ar.top - tr.top) * 10) / 10;
      p.style.opacity = '1';
      p.style.width = `${ar.width}px`;
      p.style.height = `${ar.height}px`;
      p.style.transform = `translate(${x}px, ${y}px)`;
    } else {
      p.style.opacity = '0';
    }
  }

  function go(i) {
    activeTabIndex = i;
    syncTopTabsState(i);

    // Close more dropdown if open
    $('#tab-more-wrap')?.classList.remove('open');
    $('#tab-more-btn')?.setAttribute('aria-expanded', 'false');

    // Synchronize active indicator on left dock
    document.querySelectorAll('.dock [data-go]').forEach((t) => {
      if (+t.dataset.go === i) t.setAttribute('aria-current', 'page');
      else t.removeAttribute('aria-current');
    });

    tabs.forEach((t, k) => {
      const v = $(`#${t[1]}`);
      if (v) v.hidden = k !== i;
    });

    if ($('#title')) $('#title').textContent = tabs[i][0];
    if ($('#sentence')) $('#sentence').textContent = sentences[i] || '';

    move();

    // Release MJPEG sockets & halt keyboard PTZ immediately when leaving Live View
    if (i !== 0) {
      stopActiveKeyboardPtz();
      syncActiveStreams(false, null);
    }

    if (i === 0) {
      if ($('#stage')?.firstElementChild) syncActiveStreams();
      else live();
    }
    if (i === 1) { dash(); if (isAuthenticated) updateDashEvents(true); setTimeout(drawFps, 100); }
    if (i === 2 && isAuthenticated) loadRecordings();
    if (i === 3 && isAuthenticated) loadEvents();
    if (i === 4 && isAuthenticated) loadStoragePage();
    if (i === 5 && isAuthenticated) loadDiagnostics();
    if (i === 6 && isAuthenticated) loadNotifications();

    window.scrollTo({ top: 0, behavior: 'smooth' });
  }

  function seg(s, fn) {
    const el = $(s);
    if (!el) return;
    el.addEventListener('click', (e) => {
      const b = e.target.closest('button');
      if (!b) return;
      [...el.children].forEach((x) => x.setAttribute('aria-pressed', x === b));
      if (fn) fn(b);
    });
  }

  function layout(l) {
    const g = l === 'grid';
    const stageEl = $('#stage');
    const camsEl = $('#cams');
    if (stageEl) {
      stageEl.hidden = g;
      if (g) {
        stageEl.setAttribute('hidden', '');
        stageEl.style.setProperty('display', 'none', 'important');
      } else {
        stageEl.removeAttribute('hidden');
        stageEl.style.removeProperty('display');
      }
    }
    if (camsEl) {
      camsEl.hidden = !g;
      if (!g) {
        camsEl.setAttribute('hidden', '');
        camsEl.style.setProperty('display', 'none', 'important');
      } else {
        camsEl.removeAttribute('hidden');
        camsEl.style.removeProperty('display');
      }
    }
    $$('#layouts button').forEach((x) => x.setAttribute('aria-pressed', x.dataset.l === l));
    syncActiveStreams(false, null);
  }

  // --- AGENT 1: Service Operations ---
  async function servicePost(url, successMsg, targetCid) {
    try {
      const res = await fetch(url, { method: 'POST', credentials: 'same-origin' });
      if (res.status === 401) {
        applyServerRole(null, null, false);
        openAuthDialog();
        toast('Silakan login sebagai Admin terlebih dahulu.');
        return;
      }
      const data = await res.json().catch(() => ({}));
      if (res.status === 403) {
        toast(data.error || 'Akses ditolak: membutuhkan akun Admin.');
        return;
      }
      if (res.ok) {
        toast(successMsg);
        if (url.includes('/start') || url.includes('/restart')) {
          cams.forEach((cam) => {
            if (!targetCid || cam.id === targetCid) {
              cam.running = true;
            }
          });
        }
        setTimeout(() => {
          pollBackendHealth();
          reloadAllStreams(targetCid || null);
        }, 1500);
        setTimeout(() => {
          pollBackendHealth();
          reloadAllStreams(targetCid || null);
        }, 4000);
      } else {
        toast(`Notice: ${data.message || data.error || 'Operation failed'}`);
      }
    } catch (err) {
      toast(`Error: ${err.message}`);
    }
  }

  async function runAllCameras() {
    toast(`Starting all ${cams.length} cameras…`);
    await servicePost('/api/services/start-all', 'All camera decoders started successfully.', null);
  }

  async function stopAllCameras() {
    toast(`Stopping all ${cams.length} cameras…`);
    try {
      const res = await fetch('/api/services/stop-all', { method: 'POST', credentials: 'same-origin' });
      if (res.status === 401) return openAuthDialog();
      const data = await res.json().catch(() => ({}));
      if (res.ok) {
        toast('All camera decoders stopped.');
        setTimeout(pollBackendHealth, 1000);
      } else {
        toast(`Stop notice: ${data.message || data.error || 'Failed'}`);
      }
    } catch (err) {
      toast(`Error: ${err.message}`);
    }
  }

  async function restartAllCameras() {
    toast(`Restarting all ${cams.length} cameras…`);
    await servicePost('/api/services/restart-all', 'All camera decoders restarted successfully.', null);
  }

  async function startCamera(cid) {
    await servicePost(`/api/services/start?id=${encodeURIComponent(cid)}`, `Started decoder for ${cid}`, cid);
  }

  async function stopCamera(cid) {
    try {
      const res = await fetch(`/api/services/stop?id=${encodeURIComponent(cid)}`, { method: 'POST', credentials: 'same-origin' });
      if (res.status === 401) return openAuthDialog();
      const data = await res.json().catch(() => ({}));
      if (res.ok) {
        toast(`Stopped decoder for ${cid}`);
        setTimeout(pollBackendHealth, 1000);
      } else {
        toast(`Stop error: ${data.message || data.error || 'Failed'}`);
      }
    } catch (err) {
      toast(`Stop error: ${err.message}`);
    }
  }

  async function restartCamera(cid) {
    await servicePost(`/api/services/restart?id=${encodeURIComponent(cid)}`, `Restarted decoder for ${cid}`, cid);
  }

  async function resetCircuitBreaker(cid) {
    await servicePost(`/api/recovery/reset?id=${encodeURIComponent(cid)}`, `Circuit breaker reset for ${cid}. Ready to start.`, cid);
  }

  // --- AGENT 4: Local Recording & Playback ---
  let recordingsCache = [];

  function resolveCameraDisplayName(cid, fallbackName = '') {
    if (fallbackName) return fallbackName;
    if (!cid) return 'Camera';
    const found = cams.find((c) => c.id === cid || (cid === 'okam-3' && c.id === 'okam_1'));
    return found ? found.n : cid;
  }

  async function loadRecordings() {
    renderManualRecordingControls();
    const listEl = $('#recordings-list');
    if (!listEl) return;

    try {
      const recUrl = recordingFilterCid
        ? `/api/recordings?cameraId=${encodeURIComponent(recordingFilterCid)}`
        : '/api/recordings';
      const res = await fetch(recUrl, { credentials: 'same-origin' });
      if (res.status === 401) {
        applyServerRole(null, null, false);
        openAuthDialog();
        return;
      }
      const data = await res.json();
      recordingsCache = data.recordings || [];

      if (recordingsCache.length === 0) {
        listEl.innerHTML = `
          <div class="empty">
            <p>No recorded MP4 segments found on disk.<br>Trigger manual recording or test motion to create archives.</p>
          </div>
        `;
        return;
      }

      listEl.innerHTML = recordingsCache
        .map(
          (rec) => {
            const cid = rec.cameraId || rec.camera_id || '';
            const camName = resolveCameraDisplayName(cid, rec.cameraName || rec.camera_name);
            const startTime = rec.startTime || rec.start_time || rec.created_at || rec.timestamp;
            const fileSize = rec.fileSizeBytes || rec.file_size || rec.size_bytes || 0;
            const duration = rec.durationSeconds || rec.duration_seconds || rec.duration || 0;
            return `
        <div class="rec-item" data-rec-id="${escapeHtml(rec.id)}">
          <div class="rec-meta">
            <b>${escapeHtml(camName)}</b>
            <span>${formatDateTime(startTime)} · ${formatBytes(fileSize)} · ${formatDuration(duration)}</span>
          </div>
          <div class="acts">
            <button class="btn sq sm" data-rec-play="${escapeHtml(rec.id)}" aria-label="Play video" title="Play video">
              <svg class="ico"><use href="#i-play"/></svg>
            </button>
            <a class="btn sq sm" href="/api/recordings/download?id=${encodeURIComponent(rec.id)}" download="" aria-label="Download MP4" title="Download MP4">
              <svg class="ico"><use href="#i-dl"/></svg>
            </a>
            <button class="btn sq sm adm" data-rec-del="${escapeHtml(rec.id)}" aria-label="Delete archive" title="Delete archive">
              <svg class="ico"><use href="#i-trash"/></svg>
            </button>
          </div>
        </div>
      `;
          }
        )
        .join('');
    } catch (err) {
      listEl.innerHTML = `<div class="empty"><p>Error loading recordings: ${escapeHtml(err.message)}</p></div>`;
    }
  }

  function renderManualRecordingControls() {
    const strip = $('#rec-status-strip');
    if (!strip) return;

    strip.innerHTML = cams
      .map(
        (cam) => `
      <div class="rec-status-card">
        <div>
          <b>${escapeHtml(cam.shortName)}</b>
          <div class="sub">
            <span class="tag ${cam.recording ? 'bad' : 'good'}">${cam.recording ? 'RECORDING' : 'IDLE'}</span>
            <span id="rec-timer-${escapeHtml(cam.id)}" style="margin-left:6px;font-family:var(--mono);">${cam.recording ? 'LIVE' : '--'}</span>
          </div>
        </div>
        <button class="btn sm ${cam.recording ? 'dng' : 'primary'} adm" data-act="record" data-cid="${escapeHtml(cam.id)}">
          <svg class="ico"><use href="${cam.recording ? '#i-cross' : '#i-play'}"/></svg>
          <span>${cam.recording ? 'Stop' : 'Record'}</span>
        </button>
      </div>
    `
      )
      .join('');
  }

  async function toggleRecording(cid) {
    const cam = cams.find((c) => c.id === cid);
    if (!cam) return;

    if (!cam.recording) {
      try {
        const res = await fetch('/api/recordings/start', {
          method: 'POST',
          credentials: 'same-origin',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ cameraId: cid, duration: 300 })
        });
        if (res.status === 401) return openAuthDialog();
        const data = await res.json().catch(() => ({}));
        if (res.status === 403) return toast(data.error || 'Admin access required.');
        if (res.ok && data.status === 'ok') {
          cam.recording = true;
          cam.recordStartTime = Date.now();
          toast(`Recording started on ${cam.shortName}`);
        } else {
          toast(`Recording notice: ${data.message || data.error || 'Decoder is offline'}`);
        }
      } catch (err) {
        toast(`Error: ${err.message}`);
      }
    } else {
      try {
        const res = await fetch('/api/recordings/stop', {
          method: 'POST',
          credentials: 'same-origin',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ cameraId: cid })
        });
        if (res.status === 401) return openAuthDialog();
        const data = await res.json().catch(() => ({}));
        if (res.status === 403) return toast(data.error || 'Admin access required.');
        cam.recording = false;
        cam.recordStartTime = null;
        toast(`Recording stopped on ${cam.shortName}`);
        setTimeout(loadRecordings, 1500);
      } catch (err) {
        toast(`Error: ${err.message}`);
      }
    }

    renderManualRecordingControls();
    live();
  }

  async function triggerTestMotionRecording() {
    const targetCid = recordingFilterCid || 'v380-1';
    toast(`Triggering automated test motion recording (${targetCid})…`);
    try {
      const res = await fetch(`/api/recordings/trigger-motion?cameraId=${encodeURIComponent(targetCid)}&duration=10`, {
        method: 'POST',
        credentials: 'same-origin'
      });
      if (res.status === 401) return openAuthDialog();
      const data = await res.json().catch(() => ({}));
      if (res.status === 403) return toast(data.error || 'Admin access required.');
      if (res.ok) {
        toast('Test motion recording generated (10s segment).');
        setTimeout(loadRecordings, 2000);
      } else {
        toast(`Notice: ${data.message || data.error || 'Unable to trigger recording'}`);
      }
    } catch (err) {
      toast(`Error: ${err.message}`);
    }
  }

  function playRecording(id) {
    const rec = recordingsCache.find((r) => r.id === id);
    if (!rec) return;

    const video = $('#video-player');
    const dlBtn = $('#player-download-btn');
    const info = $('#player-clip-info');
    const tag = $('#player-status-tag');

    if (video) {
      video.src = `/api/recordings/stream?id=${encodeURIComponent(id)}`;
      video.load();
      video.play().catch(() => {});
    }

    if (dlBtn) {
      dlBtn.href = `/api/recordings/download?id=${encodeURIComponent(id)}`;
      dlBtn.download = rec.fileName || rec.filename || `${id}.mp4`;
      dlBtn.style.display = 'inline-flex';
    }

    if (info) {
      const cid = rec.cameraId || rec.camera_id || '';
      const camName = resolveCameraDisplayName(cid, rec.cameraName || rec.camera_name);
      const startTime = rec.startTime || rec.start_time || rec.created_at || rec.timestamp;
      const duration = rec.durationSeconds || rec.duration_seconds || rec.duration || 0;
      info.textContent = `Streaming ${camName} · Recorded ${formatDateTime(startTime)} (${formatDuration(duration)})`;
    }

    if (tag) {
      tag.textContent = 'Playing';
      tag.className = 'tag good';
    }

    $$('.rec-item').forEach((item) => {
      item.classList.toggle('active', item.dataset.recId === id);
    });
  }

  async function deleteRecording(id) {
    if (!confirm('Permanently delete this recording archive?')) return;
    try {
      const res = await fetch(`/api/recordings?id=${encodeURIComponent(id)}`, {
        method: 'DELETE',
        credentials: 'same-origin'
      });
      if (res.status === 401) return openAuthDialog();
      const data = await res.json().catch(() => ({}));
      if (res.status === 403) return toast(data.error || 'Admin access required.');
      if (res.ok) {
        toast('Recording deleted');
        loadRecordings();
      } else {
        toast(`Delete failed: ${data.message || data.error || 'File protected by active lock'}`);
      }
    } catch (err) {
      toast(`Delete failed: ${err.message}`);
    }
  }

  // --- AGENT 5 & 6: Events & Edge AI Object Detection ---

  function normalizeEventCid(ev) {
    const raw = ev.cameraId || ev.camera_id || '';
    return raw === 'okam-3' ? 'okam_1' : raw;
  }

  function updateEventCounters() {
    const c1 = eventsCache.filter((e) => normalizeEventCid(e) === 'v380-1').length;
    const c2 = eventsCache.filter((e) => normalizeEventCid(e) === 'v380-2').length;
    const c3 = eventsCache.filter((e) => normalizeEventCid(e) === 'okam_1').length;
    const c4 = eventsCache.filter((e) => normalizeEventCid(e) === 'okam_2').length;
    const c5 = eventsCache.filter((e) => normalizeEventCid(e) === 'okam_3').length;

    if ($('#cnt-ev-all')) $('#cnt-ev-all').textContent = eventsCache.length;
    if ($('#cnt-ev-1')) $('#cnt-ev-1').textContent = c1;
    if ($('#cnt-ev-2')) $('#cnt-ev-2').textContent = c2;
    if ($('#cnt-ev-3')) $('#cnt-ev-3').textContent = c3;
    if ($('#cnt-ev-4')) $('#cnt-ev-4').textContent = c4;
    if ($('#cnt-ev-5')) $('#cnt-ev-5').textContent = c5;

    if ($('#card-cnt-v380-1')) $('#card-cnt-v380-1').textContent = `${c1} Events`;
    if ($('#card-cnt-v380-2')) $('#card-cnt-v380-2').textContent = `${c2} Events`;
    if ($('#card-cnt-okam_1')) $('#card-cnt-okam_1').textContent = `${c3} Events`;
    if ($('#card-cnt-okam_2')) $('#card-cnt-okam_2').textContent = `${c4} Events`;
    if ($('#card-cnt-okam_3')) $('#card-cnt-okam_3').textContent = `${c5} Events`;

    const tabItem = tabs.find((t) => t[1] === 'v-events');
    if (tabItem) tabItem[2] = eventsCache.length;
    const dockEvDot = $('#dock-events-dot');
    if (dockEvDot) dockEvDot.style.display = eventsCache.length > 0 ? 'block' : 'none';
    initTabs();
    move();
  }

  async function loadEvents() {
    const list = $('#events-list');
    if (!list) return;

    try {
      const [evRes, aiRes] = await Promise.all([
        fetch('/api/events?limit=200', { credentials: 'same-origin' }),
        fetch('/api/ai/status', { credentials: 'same-origin' }).catch(() => null)
      ]);
      if (evRes.status === 401) {
        applyServerRole(null, null, false);
        openAuthDialog();
        return;
      }
      const data = await evRes.json();
      eventsCache = data.events || [];

      if (aiRes && aiRes.ok) {
        const aiData = await aiRes.json().catch(() => null);
        const aiTag = $('#ai-engine-tag');
        if (aiTag && aiData) {
          const prov = String(aiData.worker?.provider || aiData.configuredProvider || '').toLowerCase();
          if (!aiData.enabled) {
            aiTag.textContent = 'AI Disabled';
            aiTag.className = 'tag warn';
          } else if (prov.includes('dml') || prov.includes('directml')) {
            aiTag.textContent = 'DirectML GPU Active';
            aiTag.className = 'tag good';
          } else if (prov.includes('mock')) {
            aiTag.textContent = 'Fallback Vision Active';
            aiTag.className = 'tag warn';
          } else {
            aiTag.textContent = 'ONNX CPU Active';
            aiTag.className = 'tag good';
          }
        }
      }

      updateEventCounters();
      renderEventsList();
      dash();
    } catch (err) {
      list.innerHTML = `<div class="empty"><p>Error loading events: ${escapeHtml(err.message)}</p></div>`;
    }
  }

  function renderEventsList() {
    const list = $('#events-list');
    if (!list) return;

    let filtered = eventsCache;
    if (eventFilterCid) {
      filtered = filtered.filter((ev) => normalizeEventCid(ev) === eventFilterCid);
    }

    if (filtered.length === 0) {
      list.innerHTML = `
        <div class="empty" style="grid-column: 1 / -1">
          <p>No activity events found for this filter.<br>Camera motion triggers and AI detections will be captured here.</p>
        </div>
      `;
      return;
    }

    list.innerHTML = filtered
      .map(
        (ev) => {
          const cid = normalizeEventCid(ev);
          const camName = resolveCameraDisplayName(cid, ev.cameraName || ev.camera_name);
          let tagText = 'Motion';
          let tagClass = 'warn';

          if (ev.primaryClass) {
            const cls = ev.primaryClass.charAt(0).toUpperCase() + ev.primaryClass.slice(1);
            const conf = ev.primaryConfidence ? ` ${Math.round(ev.primaryConfidence * 100)}%` : '';
            tagText = `${cls}${conf}`;
            tagClass = 'good';
          } else if (ev.detectedObjects && ev.detectedObjects.length > 0) {
            const d = ev.detectedObjects[0];
            const cls = d.class.charAt(0).toUpperCase() + d.class.slice(1);
            const conf = d.confidence ? ` ${Math.round(d.confidence * 100)}%` : '';
            tagText = `${cls}${conf}`;
            tagClass = 'good';
          } else if (ev.score != null) {
            tagText = `Motion ${Math.round(ev.score)}%`;
          }

          return `
      <div class="event-card">
        <div class="event-snap" data-ev-snap="${escapeHtml(ev.id)}">
          <img src="/api/events/snapshot?id=${encodeURIComponent(ev.id)}" alt="Event Snapshot" loading="lazy" onerror="this.src='data:image/svg+xml,%3Csvg xmlns=\\'http://www.w3.org/2000/svg\\' viewBox=\\'0 0 24 24\\'%3E%3Ctext x=\\'50%\\' y=\\'50%\\' fill=\\'%23666\\' text-anchor=\\'middle\\'%3ENo Snapshot%3C/text%3E%3C/svg%3E';" />
          <span class="tag ${tagClass}">
            ${escapeHtml(tagText)}
          </span>
        </div>
        <div class="event-info">
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:4px">
            <b>${escapeHtml(camName)}</b>
            <button class="btn sq sm adm" data-ev-del="${escapeHtml(ev.id)}" aria-label="Delete event" title="Delete Event">
              <svg class="ico"><use href="#i-trash"/></svg>
            </button>
          </div>
          <span>${formatDateTime(ev.timestamp)}</span>
        </div>
      </div>
    `;
        }
      )
      .join('');
  }

  function drawEventBoundingBoxes(ev, imgEl, canvasEl) {
    if (!canvasEl || !imgEl) return;
    const dpr = window.devicePixelRatio || 1;
    const cw = canvasEl.clientWidth || 640;
    const ch = canvasEl.clientHeight || 360;
    canvasEl.width = Math.round(cw * dpr);
    canvasEl.height = Math.round(ch * dpr);
    const ctx = canvasEl.getContext('2d');
    if (!ctx) return;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, cw, ch);

    const boxes = [];
    if (Array.isArray(ev.detectedObjects) && ev.detectedObjects.length > 0) {
      ev.detectedObjects.forEach((d) => {
        if (d && d.box) {
          boxes.push({
            box: d.box,
            label: `${d.class || 'object'}${d.confidence != null ? ` ${Math.round(d.confidence * 100)}%` : ''}`,
            color: '#38d996'
          });
        }
      });
    } else if (ev.boundingBox && typeof ev.boundingBox.width === 'number') {
      boxes.push({
        box: ev.boundingBox,
        label: `motion${ev.score != null ? ` ${Math.round(ev.score)}%` : ''}`,
        color: '#f5a623'
      });
    }
    if (!boxes.length) return;

    const natW = imgEl.naturalWidth || cw;
    const natH = imgEl.naturalHeight || ch;
    const scale = Math.min(cw / natW, ch / natH);
    const drawW = natW * scale;
    const drawH = natH * scale;
    const offsetX = (cw - drawW) / 2;
    const offsetY = (ch - drawH) / 2;

    ctx.font = '600 12px Urbanist, system-ui, sans-serif';
    boxes.forEach(({ box, label, color }) => {
      const bx = offsetX + (Number(box.x) || 0) * drawW;
      const by = offsetY + (Number(box.y) || 0) * drawH;
      const bw = Math.max(8, (Number(box.width) || 0) * drawW);
      const bh = Math.max(8, (Number(box.height) || 0) * drawH);

      ctx.strokeStyle = color;
      ctx.lineWidth = 2;
      ctx.strokeRect(bx, by, bw, bh);

      const textW = ctx.measureText(label).width + 10;
      const pillY = Math.max(2, by - 22);
      ctx.fillStyle = 'rgba(10, 12, 16, 0.85)';
      ctx.fillRect(bx, pillY, textW, 20);
      ctx.fillStyle = color;
      ctx.fillText(label, bx + 5, pillY + 14);
    });
  }

  function openEventLightbox(id) {
    const ev = eventsCache.find((e) => e.id === id);
    if (!ev) return;

    const dlg = $('#event-dialog');
    const img = $('#lightbox-img');
    const canvas = $('#lightbox-canvas');
    const details = $('#lightbox-details');
    const title = $('#lightbox-title');

    const cid = normalizeEventCid(ev);
    const camName = resolveCameraDisplayName(cid, ev.cameraName || ev.camera_name);
    const tagText = ev.primaryClass
      ? ev.primaryClass.charAt(0).toUpperCase() + ev.primaryClass.slice(1)
      : (ev.detectedObjects?.[0]?.class ? ev.detectedObjects[0].class.charAt(0).toUpperCase() + ev.detectedObjects[0].class.slice(1) : 'Motion');
    const confStr = ev.primaryConfidence != null
      ? `${(ev.primaryConfidence * 100).toFixed(1)}%`
      : (ev.score != null ? `${Number(ev.score).toFixed(1)}% motion` : 'N/A');

    if (title) title.textContent = `${camName} — ${tagText}`;
    if (canvas) {
      const ctx = canvas.getContext('2d');
      if (ctx) ctx.clearRect(0, 0, canvas.width, canvas.height);
    }
    if (details) {
      details.textContent = `Camera: ${camName} (${cid}) | Detection: ${tagText} | Confidence/Score: ${confStr} | Time: ${formatDateTime(ev.timestamp)} | ID: ${ev.id}`;
    }

    if (dlg && !dlg.open) dlg.showModal();

    if (img) {
      img.onload = () => drawEventBoundingBoxes(ev, img, canvas);
      img.src = `/api/events/snapshot?id=${encodeURIComponent(id)}`;
      if (img.complete && img.naturalWidth > 0) {
        requestAnimationFrame(() => drawEventBoundingBoxes(ev, img, canvas));
      }
    }
  }

  async function deleteEvent(id) {
    try {
      const res = await fetch(`/api/events?id=${encodeURIComponent(id)}`, {
        method: 'DELETE',
        credentials: 'same-origin'
      });
      if (res.status === 401) return openAuthDialog();
      const data = await res.json().catch(() => ({}));
      if (res.status === 403) return toast(data.error || 'Admin access required.');
      if (res.ok) {
        eventsCache = eventsCache.filter((e) => e.id !== id);
        dashEventsCache = dashEventsCache.filter((e) => e.id !== id);
        dashEventsLoadedAt = 0;
        dashEventsMutationGen += 1;
        updateEventCounters();
        renderEventsList();
        dash();
        toast('Event removed');
      } else {
        toast(`Delete notice: ${data.error || data.message || 'Failed'}`);
      }
    } catch (err) {
      toast(`Delete error: ${err.message}`);
    }
  }

  async function clearAllEvents() {
    if (!confirm('Clear all motion and AI detection events?')) return;
    try {
      const res = await fetch('/api/events?all=true', {
        method: 'DELETE',
        credentials: 'same-origin'
      });
      if (res.status === 401) return openAuthDialog();
      const data = await res.json().catch(() => ({}));
      if (res.status === 403) return toast(data.error || 'Admin access required.');
      if (res.ok) {
        eventsCache = [];
        dashEventsCache = [];
        dashEventsLoadedAt = 0;
        dashEventsMutationGen += 1;
        updateEventCounters();
        renderEventsList();
        dash();
        toast(`Cleared ${data.clearedCount ?? 'all'} events`);
      } else {
        toast(`Clear notice: ${data.error || data.message || 'Failed'}`);
      }
    } catch (err) {
      toast(`Clear error: ${err.message}`);
    }
  }

  async function runAiBenchmark() {
    toast('Running DirectML / CPU AI inference benchmark (5 iterations)…');
    try {
      const res = await fetch('/api/ai/benchmark?runs=5', {
        method: 'POST',
        credentials: 'same-origin'
      });
      if (res.status === 401) return openAuthDialog();
      const data = await res.json().catch(() => ({}));
      if (res.status === 403) return toast(data.error || 'Admin access required.');
      if (res.ok && data.results) {
        const dml = data.results['DirectML (GPU)'] || data.results.DirectML || null;
        const cpu = data.results.CPU || null;
        const mock = data.results.mock || null;
        const aiTag = $('#ai-engine-tag');
        if (dml && (dml.avgLatencyMs != null || dml.latencyMs != null)) {
          const lat = dml.avgLatencyMs ?? dml.latencyMs;
          const cpuLat = cpu ? (cpu.avgLatencyMs ?? cpu.latencyMs ?? '--') : '--';
          if (aiTag) {
            aiTag.textContent = `DirectML ${lat}ms (${dml.fpsCapacity || '--'} fps)`;
            aiTag.className = 'tag good';
          }
          toast(`Benchmark: DirectML ${lat}ms · CPU ${cpuLat}ms`);
        } else if (cpu && (cpu.avgLatencyMs != null || cpu.latencyMs != null)) {
          const lat = cpu.avgLatencyMs ?? cpu.latencyMs;
          if (aiTag) {
            aiTag.textContent = `CPU ${lat}ms (${cpu.fpsCapacity || '--'} fps)`;
            aiTag.className = 'tag good';
          }
          toast(`Benchmark: ONNX CPU ${lat}ms (${cpu.fpsCapacity || '--'} fps)`);
        } else if (mock) {
          if (aiTag) {
            aiTag.textContent = `Fallback ${mock.latencyMs}ms`;
            aiTag.className = 'tag warn';
          }
          toast(`Benchmark (fallback mode): ${mock.latencyMs}ms`);
        } else {
          toast('AI Benchmark completed.');
        }
      } else {
        toast(`AI notice: ${data.error || data.message || 'Benchmark unavailable'}`);
      }
    } catch (err) {
      toast(`Benchmark error: ${err.message}`);
    }
  }

  // --- AGENT 8: Storage & Retention Manager ---
  async function loadStoragePage() {
    try {
      const res = await fetch('/api/storage/status', { credentials: 'same-origin' });
      if (res.status === 401) {
        applyServerRole(null, null, false);
        openAuthDialog();
        return;
      }
      if (!res.ok) return;
      const data = await res.json();

      if (data.disk) {
        const totalVal = data.disk.totalGb != null ? data.disk.totalGb : (data.disk.totalBytes || data.disk.total_bytes || 0) / 1e9;
        const usedVal = data.disk.usedGb != null ? data.disk.usedGb : (data.disk.usedBytes || data.disk.used_bytes || 0) / 1e9;
        const freeVal = data.disk.freeGb != null ? data.disk.freeGb : (data.disk.freeBytes || data.disk.free_bytes || 0) / 1e9;
        const pct = Math.round(data.disk.usedPercent ?? data.disk.percent_used ?? 0);

        if ($('#st-disk-total')) $('#st-disk-total').textContent = `${Number(totalVal).toFixed(1)} GB`;
        if ($('#st-disk-used')) $('#st-disk-used').textContent = `${Number(usedVal).toFixed(1)} GB`;
        if ($('#st-disk-free')) $('#st-disk-free').textContent = `${Number(freeVal).toFixed(1)} GB`;

        if ($('#storage-page-percent')) $('#storage-page-percent').innerHTML = `${pct}%<small>used</small>`;
        if ($('#storage-page-ring')) $('#storage-page-ring').style.setProperty('--ring-fill', `${pct}%`);

        if ($('#alert-80')) $('#alert-80').className = `threshold-card${pct >= 80 ? ' warn-t' : ''}`;
        if ($('#alert-90')) $('#alert-90').className = `threshold-card${pct >= 90 ? ' bad-t' : ''}`;
        if ($('#alert-95')) $('#alert-95').className = `threshold-card${pct >= 95 ? ' bad-t' : ''}`;
      }

      if (data.forecasting && $('#st-growth-rate')) {
        const mbPerDay = data.forecasting.growthRateGbPerDay != null
          ? (Number(data.forecasting.growthRateGbPerDay) * 1024).toFixed(1)
          : data.forecasting.growthRateMbPerHour != null
            ? (Number(data.forecasting.growthRateMbPerHour) * 24).toFixed(1)
            : (((data.forecasting.growth_rate_bytes_per_sec || 0) * 86400) / 1e6).toFixed(1);
        $('#st-growth-rate').textContent = `+${mbPerDay} MB/day`;
      }
    } catch (err) {
      console.warn('Storage status load error:', err);
    }
  }

  async function dryRunCleanup() {
    toast('Evaluating retention policies (Dry-Run)…');
    try {
      const res = await fetch('/api/storage/cleanup?dryRun=true', {
        method: 'POST',
        credentials: 'same-origin'
      });
      if (res.status === 401) return openAuthDialog();
      const data = await res.json().catch(() => ({}));
      if (res.status === 403) return toast(data.error || 'Admin access required.');
      if (res.ok) {
        const count = data.filesToDeleteCount ?? data.recordings_purged?.length ?? 0;
        const mb = data.mbToFree != null ? ` (${data.mbToFree} MB)` : '';
        toast(`Dry-Run Complete: ${count} items eligible for purge${mb}. No files deleted.`);
      } else {
        toast(`Dry-run notice: ${data.error || data.message || 'Failed'}`);
      }
    } catch (err) {
      toast(`Dry-run error: ${err.message}`);
    }
  }

  async function executeRetentionCleanup() {
    if (!confirm('Execute retention cleanup and purge expired recordings? Files with active playback or recording locks will be preserved.')) return;
    try {
      const res = await fetch('/api/storage/cleanup?dryRun=false', {
        method: 'POST',
        credentials: 'same-origin'
      });
      if (res.status === 401) return openAuthDialog();
      const data = await res.json().catch(() => ({}));
      if (res.status === 403) return toast(data.error || 'Admin access required.');
      if (res.ok) {
        const count = data.filesDeletedCount ?? data.recordings_purged?.length ?? 0;
        toast(`Retention purge executed: ${count} expired files deleted.`);
        loadStoragePage();
      } else {
        toast(`Purge notice: ${data.error || data.message || 'Failed'}`);
      }
    } catch (err) {
      toast(`Purge error: ${err.message}`);
    }
  }

  async function reindexStorage() {
    toast('Reconciling on-disk files with metadata index…');
    try {
      const res = await fetch('/api/storage/reindex', {
        method: 'POST',
        credentials: 'same-origin'
      });
      if (res.status === 401) return openAuthDialog();
      const data = await res.json().catch(() => ({}));
      if (res.status === 403) return toast(data.error || 'Admin access required.');
      if (res.ok) {
        toast('Storage index rebuilt and repaired successfully.');
        loadStoragePage();
      } else {
        toast(`Reindex notice: ${data.error || data.message || 'Failed'}`);
      }
    } catch (err) {
      toast(`Reindex error: ${err.message}`);
    }
  }

  // --- AGENT 10: Diagnostics & Export Report ---
  async function loadDiagnostics() {
    try {
      const res = await fetch('/api/diagnostics/summary', { credentials: 'same-origin' });
      if (res.status === 401) {
        applyServerRole(null, null, false);
        openAuthDialog();
        return;
      }
      if (res.status === 403) {
        if ($('#diag-log-box')) {
          $('#diag-log-box').textContent = '[RBAC] Diagnostics & system environment details require Administrator privileges.';
        }
        ['diag-py-ver', 'diag-dotnet-ver', 'diag-ffmpeg-ver', 'diag-uptime-val'].forEach((id) => {
          if ($(`#${id}`)) $(`#${id}`).textContent = 'Admin only';
        });
        return;
      }
      if (!res.ok) return;
      const data = await res.json();

      if (data.software) {
        if ($('#diag-app-ver') && data.software.app) $('#diag-app-ver').textContent = data.software.app;
        const pyVer = typeof data.software.python === 'object' ? data.software.python?.version : data.software.python;
        const dnVer = typeof data.software.dotnet === 'object' ? data.software.dotnet?.version : data.software.dotnet;
        const rawFf = typeof data.software.ffmpeg === 'object' ? data.software.ffmpeg?.version : data.software.ffmpeg;
        const ffVer = rawFf
          ? String(rawFf).replace(/^ffmpeg version\s+/i, '').replace(/\s+Copyright.*$/i, '').slice(0, 28)
          : 'Not found';

        if ($('#diag-py-ver')) $('#diag-py-ver').textContent = pyVer || 'Unknown';
        if ($('#diag-dotnet-ver')) $('#diag-dotnet-ver').textContent = dnVer || 'Not found';
        if ($('#diag-ffmpeg-ver')) $('#diag-ffmpeg-ver').textContent = ffVer || 'Not found';
      }

      const upSec = data.uptimeSeconds ?? data.resources?.uptimeSeconds;
      if (upSec != null && $('#diag-uptime-val')) {
        $('#diag-uptime-val').textContent = formatDuration(upSec);
      }

      if (data.aiProvider && $('#diag-ai-device')) {
        const prov = String(data.aiProvider);
        $('#diag-ai-device').textContent = prov === 'disabled' ? 'Disabled' : prov;
      }

      if (data.ports) {
        const setPort = (id, isOpen) => {
          const el = $(`#${id}`);
          if (!el) return;
          el.textContent = isOpen ? 'LISTENING' : 'OFFLINE';
          el.className = isOpen ? 'good-t' : 'bad-t';
        };
        const camPorts = data.ports.cameras || {};
        setPort('diag-p3000', data.ports.dashboard ? data.ports.dashboard.status === 'OPEN' : true);
        setPort('diag-p8080', camPorts['v380-1'] ? camPorts['v380-1']?.http?.status === 'OPEN' : !!data.ports['8080']);
        setPort('diag-p8081', camPorts['v380-2'] ? camPorts['v380-2']?.http?.status === 'OPEN' : !!data.ports['8081']);
        const okamPort = camPorts.okam_1 || camPorts['okam-3'];
        setPort('diag-p8082', okamPort ? okamPort?.http?.status === 'OPEN' : !!data.ports['8082']);
      }

      if (data.bundles && $('#diag-bundles-list')) {
        const list = $('#diag-bundles-list');
        if (data.bundles.length === 0) {
          list.innerHTML = `<div class="empty"><p>No diagnostic bundles generated yet.</p></div>`;
        } else {
          list.innerHTML = data.bundles
            .slice(0, 5)
            .map(
              (b) => `
            <div class="bundle-item">
              <div>
                <b>${escapeHtml(b.filename)}</b>
                <div class="sub">${formatDateTime(b.createdAt)} · ${formatBytes(b.sizeBytes)}</div>
              </div>
              <div style="display:flex;gap:6px;align-items:center;">
                <a class="btn sq sm" href="/api/diagnostics/download?file=${encodeURIComponent(b.filename)}" download="" aria-label="Download bundle" title="Download Bundle">
                  <svg class="ico"><use href="#i-dl"/></svg>
                </a>
                <button class="btn sq sm adm" data-diag-del="${escapeHtml(b.filename)}" aria-label="Delete bundle" title="Delete Bundle">
                  <svg class="ico"><use href="#i-trash"/></svg>
                </button>
              </div>
            </div>
          `
            )
            .join('');
        }
      }

      if ($('#diag-log-box')) {
        if (Array.isArray(data.recentLogs) && data.recentLogs.length > 0) {
          $('#diag-log-box').textContent = data.recentLogs.join('\n');
        } else {
          $('#diag-log-box').textContent = '[INFO] CamHUB Diagnostics ready. No warning or error events logged.';
        }
      }
    } catch (err) {
      console.warn('Diagnostics load error:', err);
    }
  }

  async function generateDiagnosticBundle() {
    const prog = $('#bundle-progress');
    const btn = $('#btn-generate-bundle');
    if (prog) prog.style.display = 'block';
    if (btn) btn.disabled = true;

    try {
      const res = await fetch('/api/diagnostics/generate', {
        method: 'POST',
        credentials: 'same-origin'
      });
      if (res.status === 401) return openAuthDialog();
      const data = await res.json().catch(() => ({}));
      if (res.status === 403) {
        toast(data.error || 'Admin access required.');
        return;
      }
      if (res.ok && (data.status === 'ok' || data.success)) {
        toast('Sanitized diagnostic bundle (.ZIP) generated!');
        loadDiagnostics();
      } else {
        toast(`Bundle notice: ${data.message || data.error || 'Generation failed'}`);
      }
    } catch (err) {
      toast(`Export failed: ${err.message}`);
    } finally {
      if (prog) prog.style.display = 'none';
      if (btn) btn.disabled = false;
    }
  }

  async function deleteDiagnosticBundle(filename) {
    if (!filename || !confirm(`Delete diagnostic archive "${filename}"?`)) return;
    try {
      const res = await fetch(`/api/diagnostics?file=${encodeURIComponent(filename)}`, {
        method: 'DELETE',
        credentials: 'same-origin'
      });
      if (res.status === 401) return openAuthDialog();
      const data = await res.json().catch(() => ({}));
      if (res.status === 403) return toast(data.error || 'Admin access required.');
      if (res.ok) {
        toast('Diagnostic bundle deleted');
        loadDiagnostics();
      } else {
        toast(`Delete failed: ${data.message || data.error || 'Bundle not found'}`);
      }
    } catch (err) {
      toast(`Delete error: ${err.message}`);
    }
  }

  // --- AGENT 9: Notifications Center ---
  let notificationsCache = [];

  function updateNotificationBadges() {
    const unreadCount = notificationsCache.filter((n) => !n.acknowledged).length;
    const tabItem = tabs.find((t) => t[1] === 'v-notif');
    if (tabItem) tabItem[2] = unreadCount;
    const dockNotifDot = $('#dock-notif-dot');
    if (dockNotifDot) dockNotifDot.style.display = unreadCount > 0 ? 'block' : 'none';
    initTabs();
    move();
  }

  async function loadNotifications() {
    const list = $('#notif-list');
    if (!list) return;

    try {
      const res = await fetch('/api/notifications', { credentials: 'same-origin' });
      if (res.status === 401) {
        applyServerRole(null, null, false);
        openAuthDialog();
        return;
      }
      const data = await res.json();
      notificationsCache = data.notifications || [];
      renderNotificationsList();
      updateNotificationBadges();
    } catch (err) {
      list.innerHTML = `<div class="empty"><p>Error loading notifications: ${escapeHtml(err.message)}</p></div>`;
    }
  }

  function renderNotificationsList() {
    const list = $('#notif-list');
    if (!list) return;

    let filtered = notificationsCache;
    if (notifFilterSev) {
      filtered = filtered.filter((n) => n.severity === notifFilterSev);
    }

    if (filtered.length === 0) {
      list.innerHTML = `
        <div class="empty">
          <p>No notifications captured.<br>Camera offline alerts and fault notices will be listed here.</p>
        </div>
      `;
      return;
    }

    list.innerHTML = filtered
      .map((n) => {
        const dotClass = n.severity === 'critical' ? 'bad-t' : n.severity === 'warning' ? 'warn-t' : 'good-t';
        const camLabel = n.cameraName || n.camera || n.cameraId || 'System';
        return `
        <div class="notif-item ${n.acknowledged ? '' : 'unread'}">
          <i class="dot ${dotClass}" style="margin-top:5px"></i>
          <div class="notif-main">
            <b>${escapeHtml(n.title)}</b>
            <p>${escapeHtml(n.message)}</p>
            <span class="notif-time">${formatDateTime(n.timestamp)} · ${escapeHtml(camLabel)}</span>
          </div>
          ${
            !n.acknowledged
              ? `<button class="btn sq sm adm" data-notif-ack="${escapeHtml(n.id)}" aria-label="Acknowledge notification" title="Acknowledge">
                  <svg class="ico"><use href="#i-check"/></svg>
                </button>`
              : ''
          }
        </div>
      `;
      })
      .join('');
  }

  async function acknowledgeNotification(id) {
    try {
      const res = await fetch('/api/notifications/ack', {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ id })
      });
      if (res.status === 401) return openAuthDialog();
      if (res.status === 403) return toast('Admin access required.');
      if (res.ok) {
        toast('Notification acknowledged');
        loadNotifications();
      }
    } catch (err) {
      toast(`Error: ${err.message}`);
    }
  }

  async function acknowledgeAllNotifications() {
    try {
      const res = await fetch('/api/notifications/ack', {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ all: true })
      });
      if (res.status === 401) return openAuthDialog();
      if (res.status === 403) return toast('Admin access required.');
      if (res.ok) {
        toast('All notifications acknowledged');
        loadNotifications();
      }
    } catch (err) {
      toast(`Error: ${err.message}`);
    }
  }

  async function clearAllNotifications() {
    if (!confirm('Clear all notification alerts?')) return;
    try {
      const res = await fetch('/api/notifications?all=true', {
        method: 'DELETE',
        credentials: 'same-origin'
      });
      if (res.status === 401) return openAuthDialog();
      if (res.status === 403) return toast('Admin access required.');
      if (res.ok) {
        notificationsCache = [];
        renderNotificationsList();
        updateNotificationBadges();
        toast('Notifications cleared');
      }
    } catch (err) {
      toast(`Error: ${err.message}`);
    }
  }

  async function simulateNotification() {
    try {
      const res = await fetch('/api/notifications/simulate', {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          category: 'low_fps',
          severity: 'warning',
          cameraId: 'v380-2',
          cameraName: 'Camera 2, Garage',
          message: 'Framerate dropped below 5.0 fps threshold (Simulated alert).'
        })
      });
      if (res.status === 401) return openAuthDialog();
      if (res.status === 403) return toast('Admin access required.');
      if (res.ok) {
        toast('Simulated notification dispatched');
        loadNotifications();
      }
    } catch (err) {
      toast(`Simulation failed: ${err.message}`);
    }
  }

  async function testTelegramBot() {
    const token = $('#tg-token')?.value?.trim();
    const chat = $('#tg-chat')?.value?.trim();
    if (!token || !chat) {
      toast('Please provide Bot Token and Chat ID.');
      return;
    }
    toast('Testing Telegram Bot connection…');
    try {
      const res = await fetch('/api/notifications/test-telegram', {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ botToken: token, chatId: chat })
      });
      if (res.status === 401) return openAuthDialog();
      const data = await res.json().catch(() => ({}));
      if (res.status === 403) return toast(data.error || 'Admin access required.');
      if (res.ok && data.success) {
        toast('Telegram message sent successfully!');
        if ($('#tg-token')) $('#tg-token').value = '';
        $('#telegram-dialog')?.close();
      } else {
        toast(`Telegram notice: ${data.message || data.error || 'Connection failed'}`);
      }
    } catch (err) {
      toast(`Telegram test failed: ${err.message}`);
    }
  }

  // --- Background Telemetry Polling Loop ---
  async function pollBackendHealth() {
    try {
      const healthResp = await fetch('/api/health', { credentials: 'same-origin' });
      if (healthResp.status === 401) {
        applyServerRole(null, null, false);
        syncActiveStreams(false, null);
        openAuthDialog();
        return;
      }
      const [healthRes, storageRes, servicesRes] = await Promise.all([
        healthResp.ok ? healthResp.json() : null,
        fetch('/api/storage/status', { credentials: 'same-origin' }).then((r) => (r.ok ? r.json() : null)),
        fetch('/api/services/status', { credentials: 'same-origin' }).then((r) => (r.ok ? r.json() : null))
      ]);

      if (healthRes && healthRes.cameras) {
        if (typeof healthRes.uptimeSeconds === 'number' && healthRes.uptimeSeconds >= 0) {
          t0 = Date.now() - Math.round(healthRes.uptimeSeconds * 1000);
        }

        if (Array.isArray(healthRes.activeRecordingCameras)) {
          const activeSet = new Set(healthRes.activeRecordingCameras);
          cams.forEach((c) => {
            c.recording = activeSet.has(c.id);
          });
          if (activeTabIndex === 2) renderManualRecordingControls();
        }

        Object.entries(healthRes.cameras).forEach(([cid, camData]) => {
          let localCam = cams.find((c) => c.id === cid);
          if (!localCam && cid === 'okam-3') {
            localCam = cams.find((c) => c.id === 'okam_1');
          }
          if (localCam) {
            localCam.s = (camData.status || 'degraded').toLowerCase();
            if (camData.checks) localCam.checks = camData.checks;
            if (camData.metrics) {
              localCam.fps = camData.metrics.fps || 0.0;
              localCam.latencyMs = Math.round(camData.metrics.latencyMs || 0);
              localCam.queue = `${camData.metrics.queueDepth || 0} / 0`;
              localCam.decodeErrors = camData.metrics.decodeErrors || 0;
              if (camData.metrics.lastFrameAgeSeconds != null && camData.metrics.lastFrameAgeSeconds < 3600) {
                localCam.lastFrame = `${Number(camData.metrics.lastFrameAgeSeconds).toFixed(1)}s ago`;
              } else {
                localCam.lastFrame = localCam.fps > 0 ? '< 1.0s ago' : '--';
              }
              if (camData.metrics.resolution && camData.metrics.resolution !== 'unknown') {
                localCam.resolution = String(camData.metrics.resolution).replace('x', '×');
              }
            }
            localCam.stage = localCam.s === 'healthy'
              ? 'Nominal pipeline'
              : (localCam.checks && localCam.checks.portListening === false ? 'Decoder port' : 'Camera source');

            const historyKey = localCam.id;
            if (!fpsHistory[historyKey]) fpsHistory[historyKey] = [];
            fpsHistory[historyKey].push(localCam.fps);
            if (fpsHistory[historyKey].length > 30) fpsHistory[historyKey].shift();
          }
        });

        if (servicesRes && servicesRes.services) {
          Object.entries(servicesRes.services).forEach(([cid, sData]) => {
            let localCam = cams.find((c) => c.id === cid);
            if (!localCam && cid === 'okam-3') {
              localCam = cams.find((c) => c.id === 'okam_1');
            }
            if (localCam) {
              localCam.running = sData.running;
              localCam.circuitBreakerTripped = sData.circuitBreakerTripped || false;
            }
          });
        }

        const totalFps = cams.reduce((acc, c) => acc + (c.fps || 0), 0);
        const activeCams = cams.filter((c) => c.fps > 0);
        const avgLat = activeCams.length
          ? Math.round(activeCams.reduce((acc, c) => acc + (c.latencyMs || 0), 0) / activeCams.length)
          : 0;
        const webSubs = isAuthenticated && activeTabIndex === 0
          ? Array.from($$('img.mjpeg-stream')).filter((img) => isActiveStreamImg(img) && !isBlankStreamSrc(img.getAttribute('src'))).length
          : 0;
        const mbpsIn = (totalFps * 0.12).toFixed(1);
        const mbpsOut = (webSubs > 0 ? (totalFps * 0.12 * (webSubs / Math.max(1, cams.length))) : 0).toFixed(1);
        if ($('#tp-fps')) $('#tp-fps').textContent = `${totalFps.toFixed(1)} fps`;
        if ($('#tp-lat')) $('#tp-lat').textContent = `${avgLat} ms`;
        if ($('#tp-bw')) $('#tp-bw').textContent = `${mbpsIn} / ${mbpsOut} Mbps`;
        if ($('#tp-subs')) $('#tp-subs').textContent = `${activeCams.length} RTSP · ${webSubs} Web`;

        if (healthRes.system) {
          const cpu = Math.round(healthRes.system.cpu?.percent ?? healthRes.system.cpu_percent ?? 0);
          const memObj = healthRes.system.memory || {};
          const mem = Math.round(memObj.percent ?? 0);
          if ($('#res-cpu-val')) $('#res-cpu-val').textContent = `${cpu}%`;
          if ($('#res-cpu-bar')) $('#res-cpu-bar').style.setProperty('--w', `${cpu}%`);
          if ($('#res-mem-val')) {
            $('#res-mem-val').textContent = memObj.usedGb != null && memObj.totalGb != null
              ? `${Number(memObj.usedGb).toFixed(1)} / ${Number(memObj.totalGb).toFixed(1)} GB (${mem}%)`
              : `${mem}%`;
          }
          if ($('#res-mem-bar')) $('#res-mem-bar').style.setProperty('--w', `${mem}%`);
        }

        if (healthRes.ai) {
          const aiLat = Number(healthRes.ai.avgLatencyMs || healthRes.ai.lastLatencyMs || 0);
          const aiPct = Math.min(100, Math.max(2, Math.round(aiLat > 0 ? aiLat * 1.2 : 4)));
          if ($('#res-ai-val')) $('#res-ai-val').textContent = `${aiPct}%`;
          if ($('#res-ai-bar')) $('#res-ai-bar').style.setProperty('--w', `${aiPct}%`);
        }

        dash();
        updateLiveStats();
      }

      // Storage status (camelCase schema from CamHubStorageManager.get_storage_overview)
      if (storageRes && storageRes.disk) {
        const usedGb = Number(storageRes.disk.usedGb ?? (storageRes.disk.usedBytes || storageRes.disk.used_bytes || 0) / 1e9).toFixed(0);
        const freeGb = Number(storageRes.disk.freeGb ?? (storageRes.disk.freeBytes || storageRes.disk.free_bytes || 0) / 1e9).toFixed(0);
        const percent = Math.round(storageRes.disk.usedPercent ?? storageRes.disk.percent_used ?? 0);
        const recMbNum = Number(storageRes.recordings?.totalMb ?? (storageRes.recordings?.totalBytes || storageRes.recordings?.total_bytes || 0) / 1e6);
        const snapMbNum = Number(storageRes.events?.totalMb ?? (storageRes.events?.totalBytes || storageRes.events?.total_bytes || 0) / 1e6);
        const dataMbNum = Number(storageRes.camhub?.totalMb ?? (recMbNum + snapMbNum));
        const daysRem = storageRes.forecasting?.estimatedDaysRemaining ?? storageRes.forecasting?.estimated_days_remaining;
        const forecast = daysRem != null && daysRem < 365
          ? `${Math.round(daysRem)} days left`
          : 'Over 30 days left';

        if ($('#store-percent')) $('#store-percent').innerHTML = `${percent}%<small>used</small>`;
        if ($('#store-used')) $('#store-used').textContent = `${usedGb} GB`;
        if ($('#store-free')) $('#store-free').textContent = `${freeGb} GB`;
        if ($('#store-data')) $('#store-data').textContent = `${dataMbNum.toFixed(1)} MB`;
        if ($('#store-recs')) $('#store-recs').textContent = `${recMbNum.toFixed(1)} MB`;
        if ($('#store-snaps')) $('#store-snaps').textContent = `${snapMbNum.toFixed(1)} MB`;
        if ($('#store-forecast')) $('#store-forecast').textContent = forecast;
        if ($('#store-ring')) $('#store-ring').style.setProperty('--ring-fill', `${percent}%`);
      }
    } catch (err) {
      console.warn('Telemetry poll notice:', err);
    }
  }

  function openCameraConfigModal(targetCam) {
    const cam = targetCam || cams[sel] || cams[0];
    if (!cam) return;
    if (currentUserRole !== 'admin') {
      toast('Administrator privileges required to configure cameras.');
      return;
    }
    editingCamId = cam.id;
    if ($('#config-cam-name')) $('#config-cam-name').textContent = `${cam.n} (${cam.id})`;
    if ($('#cfg-name')) $('#cfg-name').value = cam.n;
    if ($('#cfg-url')) $('#cfg-url').value = cam.streamUrl;
    if ($('#cfg-location')) $('#cfg-location').value = cam.ip;
    $('#config-dialog')?.showModal();
    $('#cfg-name')?.focus();
  }

  async function hydrateInitialWorkspaceData() {
    await syncCameraFleetFromServer();
    live();
    await pollBackendHealth();
    loadEvents().catch(() => {});
    loadNotifications().catch(() => {});
    if (activeTabIndex === 2) loadRecordings();
    if (activeTabIndex === 4) loadStoragePage();
    if (activeTabIndex === 5) loadDiagnostics();
  }

  // --- Global Event Listeners Delegation ---
  document.addEventListener('click', (e) => {
    const c = (s) => e.target.closest(s);
    let m;

    const moreBtn = c('#tab-more-btn');
    if (moreBtn) {
      const wrap = $('#tab-more-wrap');
      if (wrap) {
        const isOpen = wrap.classList.toggle('open');
        moreBtn.setAttribute('aria-expanded', isOpen);
      }
      return;
    }
    if (!c('#tab-more-wrap')) {
      $('#tab-more-wrap')?.classList.remove('open');
      $('#tab-more-btn')?.setAttribute('aria-expanded', 'false');
    }

    if ((m = c('[data-go]'))) return go(+m.dataset.go);

    if ((m = c('[data-act]'))) {
      const act = m.dataset.act;
      const cid = m.dataset.cid;
      const targetCam = cams.find((x) => x.id === cid) || cams[sel];

      if (act === 'toggle-ptz') {
        if (!isAuthenticated || currentUserRole !== 'admin') return;
        const ptzCam = targetCam || cams[sel];
        if (!isCameraPtzSupported(ptzCam)) return;
        stopActiveKeyboardPtz();
        ptzPanelOpen = !ptzPanelOpen;
        return live();
      }
      if (act === 'quick-search') return openQuickSearch();
      if (act === 'theme') return toggleTheme(e);
      if (act === 'add-cam') return openCameraConfigModal(targetCam);
      if (act === 'record') return toggleRecording(cid);
      if (act === 'start-cam') return startCamera(cid);
      if (act === 'stop-cam') return stopCamera(cid);
      if (act === 'restart-cam') return restartCamera(cid);
      if (act === 'reset-cb') return resetCircuitBreaker(cid);
      if (act === 'config') return openCameraConfigModal(targetCam);
      return;
    }

    if ((m = c('[data-focus]') || c('[data-prev]'))) {
      stopActiveKeyboardPtz();
      okamLensMode = 'single';
      sel = +(m.dataset.focus ?? m.dataset.prev);
      zoomLevel = 1.0;
      panX = 0;
      panY = 0;
      live();
      layout('focus');
      return go(0);
    }

    if ((m = c('[data-thumb]'))) {
      stopActiveKeyboardPtz();
      okamLensMode = 'single';
      sel = +m.dataset.thumb;
      zoomLevel = 1.0;
      panX = 0;
      panY = 0;
      return live();
    }

    // Camera 1 & Camera 3 Multi-Lens selection
    if ((m = c('[data-lens]'))) {
      cam1LensMode = m.dataset.lens;
      try { localStorage.setItem('camhub_cam1_lens', cam1LensMode); } catch (_) {}
      return live();
    }
    if ((m = c('[data-switch-lens]'))) {
      cam1LensMode = m.dataset.switchLens;
      try { localStorage.setItem('camhub_cam1_lens', cam1LensMode); } catch (_) {}
      return live();
    }
    if ((m = c('[data-okam-focus-lens]')) || (m = c('[data-okam-switch-lens]'))) {
      stopActiveKeyboardPtz();
      const target = m.dataset.okamFocusLens || m.dataset.okamSwitchLens;
      if (target === 'split') {
        okamLensMode = 'split';
      } else {
        okamLensMode = 'single';
        const targetCid = `okam_${target}`;
        const idx = cams.findIndex((x) => x.id === targetCid);
        if (idx >= 0) sel = idx;
      }
      return live();
    }
    if ((m = c('[data-open-ptz]'))) {
      stopActiveKeyboardPtz();
      const targetCid = m.dataset.openPtz;
      if (targetCid === 'okam-3' || targetCid?.startsWith('okam')) {
        okamLensMode = 'single';
        const idx = cams.findIndex((x) => x.id === 'okam_2');
        if (idx >= 0) sel = idx;
      } else {
        cam1LensMode = '3';
        try { localStorage.setItem('camhub_cam1_lens', cam1LensMode); } catch (_) {}
      }
      ptzPanelOpen = true;
      return live();
    }
    if (c('#btn-toggle-ptz') || (m = c('[data-act="toggle-ptz"]'))) {
      if (!isAuthenticated || currentUserRole !== 'admin') return;
      if (!isCameraPtzSupported(cams[sel])) return;
      stopActiveKeyboardPtz();
      ptzPanelOpen = !ptzPanelOpen;
      return live();
    }
    if ((m = c('[data-cam1-lens]'))) {
      cam1GridLens = m.dataset.cam1Lens;
      try { localStorage.setItem('camhub_cam1_grid_lens', cam1GridLens); } catch (_) {}
      const feed1 = $('#feed-v380-1');
      if (feed1) {
        feed1.className = `video${fitMode === 'cover' ? ' fill' : ''}${cam1GridLens !== 'all' ? ` lens-${cam1GridLens}` : ''}`;
        if (cam1GridLens !== 'all') {
          feed1.style.setProperty('--cam-aspect', '16 / 9');
          feed1.style.setProperty('--cam-ratio', '1.7778');
        } else {
          feed1.style.setProperty('--cam-aspect', '16 / 27');
          feed1.style.setProperty('--cam-ratio', '0.5926');
        }
      }
      document.querySelectorAll('[data-cam1-lens]').forEach((b) => {
        b.setAttribute('aria-pressed', b.dataset.cam1Lens === cam1GridLens ? 'true' : 'false');
      });
      return;
    }

    // Digital Zoom controls
    const zoomBtn = c('[data-zoom]');
    if (zoomBtn) {
      const type = zoomBtn.dataset.zoom;
      if (type === 'in') setZoom(zoomLevel + 0.25);
      else if (type === 'out') setZoom(zoomLevel - 0.25);
      else if (type === 'reset') setZoom(1.0);
      return;
    }

    if (c('[data-fs]')) {
      toggleFullscreen();
      return;
    }

    if (c('#refresh')) {
      pollBackendHealth();
      if (activeTabIndex === 0) syncActiveStreams(true, null);
      return toast('Feeds & telemetry refreshed');
    }

    if (c('#restart') || c('#dock-power')) return ask('restart');
    if (c('#btn-stop-all')) return ask('stop');
    if (c('#btn-run-all')) return runAllCameras();
    if (c('#btn-toggle-role') || c('#dock-role')) return toggleRole();
    if (c('#btn-theme') || c('#dock-theme')) return toggleTheme(e);

    // Dialog handlers
    if (c('#no')) return $('#dlg')?.close();
    if (c('#yes')) {
      $('#dlg')?.close();
      if (pend === 'restart') return restartAllCameras();
      if (pend === 'stop') return stopAllCameras();
      return;
    }

    // Playback actions
    if ((m = c('[data-rec-play]'))) return playRecording(m.dataset.recPlay);
    if ((m = c('[data-rec-del]'))) return deleteRecording(m.dataset.recDel);
    if (c('#refresh-recordings')) {
      loadRecordings();
      return toast('Recordings list refreshed');
    }
    if (c('#btn-trigger-motion')) return triggerTestMotionRecording();

    // Events actions
    if ((m = c('[data-filter-cid]'))) {
      const targetCid = m.dataset.filterCid;
      eventFilterCid = targetCid;
      $$('#events-cam-filter button').forEach((btn) => {
        btn.setAttribute('aria-pressed', btn.dataset.cid === targetCid ? 'true' : 'false');
      });
      renderEventsList();
      return;
    }
    if ((m = c('[data-ev-snap]'))) return openEventLightbox(m.dataset.evSnap);
    if ((m = c('[data-ev-del]'))) return deleteEvent(m.dataset.evDel);
    if (c('#clear-events-btn')) return clearAllEvents();
    if (c('#btn-ai-benchmark')) return runAiBenchmark();
    if (c('#lightbox-close')) return $('#event-dialog')?.close();

    // Storage actions
    if (c('#btn-dry-run-cleanup')) return dryRunCleanup();
    if (c('#btn-exec-cleanup')) return executeRetentionCleanup();
    if (c('#btn-reindex-storage')) return reindexStorage();

    // Diagnostics actions
    if (c('#btn-generate-bundle')) return generateDiagnosticBundle();
    if ((m = c('[data-diag-del]'))) return deleteDiagnosticBundle(m.dataset.diagDel);

    // Notifications actions
    if ((m = c('[data-notif-ack]'))) return acknowledgeNotification(m.dataset.notifAck);
    if (c('#notif-ack-all')) return acknowledgeAllNotifications();
    if (c('#notif-clear-all')) return clearAllNotifications();
    if (c('#notif-simulate')) return simulateNotification();
    if (c('#btn-telegram-settings')) return $('#telegram-dialog')?.showModal();
    if (c('#tg-cancel')) {
      if ($('#tg-token')) $('#tg-token').value = '';
      return $('#telegram-dialog')?.close();
    }
    if (c('#tg-test')) return testTelegramBot();

    // Config dialog cancel
    if (c('#cfg-cancel')) return $('#config-dialog')?.close();
    if (c('#auth-cancel-btn')) return $('#auth-dialog')?.close();
  });

  $('#auth-form')?.addEventListener('submit', async (e) => {
    e.preventDefault();
    const errEl = $('#auth-error-msg');
    if (errEl) errEl.style.display = 'none';
    const username = $('#auth-username')?.value?.trim() || 'admin';
    const password = $('#auth-password')?.value || '';

    try {
      let res;
      if (authSetupRequired) {
        const bootstrapToken = $('#auth-bootstrap')?.value?.trim() || '';
        const viewerPassword = $('#auth-viewer-password')?.value || '';
        res = await fetch('/api/auth/setup', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          credentials: 'same-origin',
          body: JSON.stringify({
            bootstrapToken,
            adminUsername: username,
            adminPassword: password,
            viewerPassword: viewerPassword || undefined
          })
        });
      } else {
        res = await fetch('/api/auth/login', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          credentials: 'same-origin',
          body: JSON.stringify({ username, password })
        });
      }
      const data = await res.json();
      if (res.ok && data.authenticated) {
        authSetupRequired = false;
        applyServerRole(data.role, data.username, true);
        if ($('#auth-password')) $('#auth-password').value = '';
        $('#auth-dialog')?.close();
        toast(`Signed in as ${data.username} (${data.role})`);
        await hydrateInitialWorkspaceData();
      } else if (errEl) {
        errEl.textContent = data.error || 'Authentication failed';
        errEl.style.display = 'block';
      }
    } catch (err) {
      if (errEl) {
        errEl.textContent = err.message;
        errEl.style.display = 'block';
      }
    }
  });

  $('#auth-logout-btn')?.addEventListener('click', async () => {
    try {
      await fetch('/api/auth/logout', { method: 'POST', credentials: 'same-origin' });
    } catch (_) {}
    applyServerRole(null, null, false);
    syncActiveStreams(false, null);
    $('#auth-dialog')?.close();
    toast('Signed out');
    openAuthDialog();
  });

  // Config form submit (persisted to server via POST /api/cameras/config)
  $('#config-form')?.addEventListener('submit', async (e) => {
    e.preventDefault();
    const cam = cams.find((c) => c.id === editingCamId) || cams[sel];
    if (!cam) {
      $('#config-dialog')?.close();
      return;
    }

    const newName = ($('#cfg-name')?.value || '').trim() || cam.n;
    const rawUrl = ($('#cfg-url')?.value || '').trim() || cam.streamUrl;
    const cleanUrl = sanitizeStreamUrl(rawUrl, '');
    if (!cleanUrl) {
      toast('Invalid stream URL. Use a relative /path or http(s):// URL.');
      return;
    }
    const newIp = ($('#cfg-location')?.value || '').trim() || cam.ip;

    try {
      const res = await fetch('/api/cameras/config', {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          cameraId: cam.id,
          name: newName,
          ip: newIp,
          streamUrl: cleanUrl
        })
      });
      if (res.status === 401) return openAuthDialog();
      const data = await res.json().catch(() => ({}));
      if (res.status === 403) {
        toast(data.error || 'Admin access required.');
        return;
      }
      if (!res.ok) {
        toast(data.error || 'Failed to save camera configuration.');
        return;
      }
    } catch (err) {
      toast(`Save error: ${err.message}`);
      return;
    }

    cam.n = newName;
    cam.streamUrl = cleanUrl;
    cam.ip = newIp;
    $('#config-dialog')?.close();
    toast(`Saved configuration for ${cam.n}`);
    live();
    dash();
  });

  // --- Light & Dark Theme Toggle with Circular Reveal Animation ---
  function getTheme() {
    return document.documentElement.getAttribute('data-theme') || 'dark';
  }

  function applyThemeState(newTheme) {
    if (newTheme === 'light') {
      document.documentElement.setAttribute('data-theme', 'light');
    } else {
      document.documentElement.removeAttribute('data-theme');
    }
    try {
      localStorage.setItem('camhub_theme', newTheme);
    } catch (_) {}

    // Update tooltips and titles
    const dockThemeTip = $('#dock-theme .dock__tip');
    if (dockThemeTip) {
      dockThemeTip.innerHTML = `${newTheme === 'light' ? 'Dark' : 'Light'} Mode <kbd>T</kbd>`;
    }
    const btnTheme = $('#btn-theme');
    if (btnTheme) {
      btnTheme.title = `Switch to ${newTheme === 'light' ? 'dark' : 'light'} theme`;
    }
    drawFps();
  }

  function toggleTheme(event) {
    const currentTheme = getTheme();
    const newTheme = currentTheme === 'light' ? 'dark' : 'light';

    if (window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
      applyThemeState(newTheme);
      return;
    }

    // Get origin coordinates from click event or fallback to button center
    let x = window.innerWidth / 2;
    let y = window.innerHeight / 2;

    if (event && (event.clientX || event.clientY)) {
      x = event.clientX;
      y = event.clientY;
    } else {
      const btn = $('#dock-theme') || $('#btn-theme');
      if (btn) {
        const rect = btn.getBoundingClientRect();
        x = rect.left + rect.width / 2;
        y = rect.top + rect.height / 2;
      }
    }

    // Distance to furthest screen corner
    const endRadius = Math.hypot(
      Math.max(x, window.innerWidth - x),
      Math.max(y, window.innerHeight - y)
    );

    // 1. Modern View Transitions API with CSS Circular Reveal Animation
    if (document.startViewTransition) {
      const transition = document.startViewTransition(() => {
        applyThemeState(newTheme);
      });

      transition.ready.then(() => {
        document.documentElement.animate(
          {
            clipPath: [
              `circle(0px at ${x}px ${y}px)`,
              `circle(${endRadius}px at ${x}px ${y}px)`
            ]
          },
          {
            duration: 520,
            easing: 'cubic-bezier(0.2, 0.8, 0.2, 1)',
            pseudoElement: '::view-transition-new(root)'
          }
        );
      });
      return;
    }

    // 2. High-performance Fallback circular reveal overlay
    const overlay = document.createElement('div');
    overlay.className = 'theme-reveal-overlay';
    overlay.style.background = newTheme === 'light' ? '#f1f2ef' : '#000000';
    overlay.style.clipPath = `circle(0px at ${x}px ${y}px)`;
    document.body.appendChild(overlay);

    overlay.offsetHeight; // force reflow

    overlay.style.clipPath = `circle(${endRadius}px at ${x}px ${y}px)`;
    setTimeout(() => {
      applyThemeState(newTheme);
      setTimeout(() => {
        overlay.style.opacity = '0';
        overlay.style.transition = 'opacity 150ms ease';
        setTimeout(() => overlay.remove(), 160);
      }, 50);
    }, 480);
  }

  // --- Quick Finder / Command Palette (Murmura Style) ---
  const finderDlg = $('#finder-dialog');
  const finderInput = $('#finder-input');
  const finderResults = $('#finder-results');
  let finderIndex = 0;

  function buildFinderItems() {
    const list = [];
    // Cameras
    cams.forEach((c, idx) => {
      list.push({
        type: 'camera',
        title: `${c.n}`,
        subtitle: `Focus live stream · ${c.ip}`,
        icon: 'i-cam',
        badge: `Camera ${idx + 1}`,
        action: () => {
          stopActiveKeyboardPtz();
          okamLensMode = 'single';
          sel = idx;
          zoomLevel = 1.0;
          panX = 0;
          panY = 0;
          live();
          layout('focus');
          go(0);
        }
      });
    });

    // Navigation Tabs
    const tabIcons = ['i-live', 'i-grid', 'i-play', 'i-spark', 'i-db', 'i-pulse', 'i-bell', 'i-gear'];
    tabs.forEach((t, idx) => {
      list.push({
        type: 'tab',
        title: t[0],
        subtitle: sentences[idx] || `Switch to ${t[0]}`,
        icon: tabIcons[idx] || 'i-live',
        badge: `Tab ${idx + 1}`,
        action: () => go(idx)
      });
    });

    // Quick Actions
    if (currentUserRole === 'admin') {
      list.push({
        type: 'action',
        title: 'Configure Selected Camera',
        subtitle: 'Edit camera display name, stream URL, and IP address',
        icon: 'i-plus',
        badge: 'Config',
        action: () => openCameraConfigModal(cams[sel] || cams[0])
      });
      list.push({
        type: 'action',
        title: 'Restart All Cameras',
        subtitle: 'Gracefully restart camera worker decoders',
        icon: 'i-pwr',
        badge: 'Action',
        action: () => ask('restart')
      });
      list.push({
        type: 'action',
        title: 'Run All Cameras',
        subtitle: 'Start all camera decoders',
        icon: 'i-play',
        badge: 'Action',
        action: () => runAllCameras()
      });
      list.push({
        type: 'action',
        title: 'Stop All Cameras',
        subtitle: 'Halt all camera streaming and decoding processes',
        icon: 'i-stop',
        badge: 'Action',
        action: () => ask('stop')
      });
    }
    list.push({
      type: 'action',
      title: `Account & Session (${isAuthenticated ? `${authUsername} · ${currentUserRole}` : 'Sign in'})`,
      subtitle: 'Open server authentication & account switcher dialog',
      icon: 'i-shield',
      badge: 'Account',
      action: () => toggleRole()
    });
    list.push({
      type: 'action',
      title: `Toggle Theme (Switch to ${getTheme() === 'light' ? 'Dark' : 'Light'} Mode)`,
      subtitle: 'Circular reveal light and dark mode transition',
      icon: getTheme() === 'light' ? 'i-moon' : 'i-sun',
      badge: 'Theme',
      action: () => toggleTheme()
    });

    return list;
  }

  function renderFinderResults(query = '') {
    if (!finderResults) return;
    const q = query.trim().toLowerCase();
    const all = buildFinderItems();
    const filtered = q
      ? all.filter(it => it.title.toLowerCase().includes(q) || it.subtitle.toLowerCase().includes(q) || it.badge.toLowerCase().includes(q))
      : all;

    finderIndex = Math.min(finderIndex, Math.max(0, filtered.length - 1));

    if (!filtered.length) {
      finderResults.innerHTML = `<div class="empty" style="padding:28px 16px;text-align:center;"><p style="color:var(--muted)">No matching items found for "${escapeHtml(query)}"</p></div>`;
      return;
    }

    finderResults.innerHTML = filtered.map((it, idx) => `
      <div class="finder-item ${idx === finderIndex ? 'active' : ''}" data-finder-idx="${idx}">
        <svg class="ico"><use href="#${it.icon}"/></svg>
        <div class="finder-item-txt">
          <b>${escapeHtml(it.title)}</b>
          <small>${escapeHtml(it.subtitle)}</small>
        </div>
        <span class="finder-item-badge">${escapeHtml(it.badge)}</span>
      </div>
    `).join('');

    finderResults.querySelectorAll('.finder-item').forEach((el, idx) => {
      el.addEventListener('click', () => {
        finderDlg?.close();
        filtered[idx].action();
      });
      el.addEventListener('mouseenter', () => {
        finderResults.querySelectorAll('.finder-item').forEach(x => x.classList.remove('active'));
        el.classList.add('active');
        finderIndex = idx;
      });
    });
  }

  function openQuickSearch() {
    if (!finderDlg) return;
    finderIndex = 0;
    if (finderInput) finderInput.value = '';
    renderFinderResults();
    finderDlg.showModal();
    finderInput?.focus();
  }

  if (finderInput) {
    finderInput.addEventListener('input', (e) => {
      finderIndex = 0;
      renderFinderResults(e.target.value);
    });
    finderInput.addEventListener('keydown', (e) => {
      const items = finderResults ? finderResults.querySelectorAll('.finder-item') : [];
      if (e.key === 'ArrowDown') {
        e.preventDefault();
        if (items.length) {
          finderIndex = (finderIndex + 1) % items.length;
          items.forEach((x, k) => x.classList.toggle('active', k === finderIndex));
          items[finderIndex]?.scrollIntoView({ block: 'nearest' });
        }
      } else if (e.key === 'ArrowUp') {
        e.preventDefault();
        if (items.length) {
          finderIndex = (finderIndex - 1 + items.length) % items.length;
          items.forEach((x, k) => x.classList.toggle('active', k === finderIndex));
          items[finderIndex]?.scrollIntoView({ block: 'nearest' });
        }
      } else if (e.key === 'Enter') {
        e.preventDefault();
        const active = items[finderIndex];
        if (active) active.click();
      }
    });
  }
  if ($('#finder-close')) {
    $('#finder-close').addEventListener('click', () => finderDlg?.close());
  }
  if (finderDlg) {
    finderDlg.addEventListener('click', (e) => {
      if (e.target === finderDlg) finderDlg.close();
    });
  }

  // --- Tactical Keyboard Listener for PTZ, Zoom & Fullscreen ---
  window.addEventListener('keydown', (e) => {
    if (['INPUT', 'TEXTAREA', 'SELECT'].includes(document.activeElement?.tagName)) return;

    // Global Shortcuts (Murmura style):
    if ((e.ctrlKey || e.metaKey) && (e.key === 'k' || e.key === 'K')) {
      e.preventDefault();
      openQuickSearch();
      return;
    }
    if ((e.key === 'n' || e.key === 'N') && !e.ctrlKey && !e.metaKey && !e.altKey) {
      e.preventDefault();
      if (currentUserRole === 'admin') {
        openCameraConfigModal(cams[sel] || cams[0]);
      } else {
        go(7);
      }
      return;
    }
    // Theme toggle shortcut: T or t
    if ((e.key === 't' || e.key === 'T') && !e.ctrlKey && !e.metaKey && !e.altKey) {
      e.preventDefault();
      toggleTheme();
      return;
    }

    const vLive = $('#v-live');
    const c = cams[sel] || cams[0];
    const activePtzTargetCam = (c && (c.id === 'okam-3' || c.id.startsWith('okam')) && okamLensMode === 'split')
      ? (cams.find((x) => x.id === 'okam_2') || c)
      : c;
    const isPtzActive = isAuthenticated && currentUserRole === 'admin' && activeTabIndex === 0 && vLive && !vLive.hidden && ptzPanelOpen && isCameraPtzSupported(activePtzTargetCam);
    if (!isPtzActive && !e.ctrlKey && !e.metaKey && !e.altKey && e.key >= '1' && e.key <= '8') {
      const targetIdx = parseInt(e.key, 10) - 1;
      if (targetIdx >= 0 && targetIdx < tabs.length) {
        e.preventDefault();
        go(targetIdx);
        return;
      }
    }

    if (activeTabIndex !== 0 || !vLive || vLive.hidden) return;

    // Fullscreen toggle
    if (e.key === 'f' || e.key === 'F') {
      e.preventDefault();
      toggleFullscreen();
      return;
    }

    // Digital Zoom / PTZ Zoom
    if (e.key === '+' || e.key === '=') {
      e.preventDefault();
      if (isPtzActive) {
        sendPtzZoom(activePtzTargetCam.id, 'in', ptzSpeed);
      } else {
        setZoom(zoomLevel + 0.25);
      }
      return;
    } else if (e.key === '-' || e.key === '_') {
      e.preventDefault();
      if (isPtzActive) {
        sendPtzZoom(activePtzTargetCam.id, 'out', ptzSpeed);
      } else {
        setZoom(zoomLevel - 0.25);
      }
      return;
    } else if (e.key === '0') {
      e.preventDefault();
      setZoom(1.0);
      return;
    }

    if (!isPtzActive) return;

    let dir = null;
    if (e.key === 'ArrowUp') dir = 'up';
    else if (e.key === 'ArrowDown') dir = 'down';
    else if (e.key === 'ArrowLeft') dir = 'left';
    else if (e.key === 'ArrowRight') dir = 'right';
    else if (e.key === ' ') {
      e.preventDefault();
      stopActiveKeyboardPtz();
      sendPtzStop(activePtzTargetCam.id);
      return;
    } else if (['1', '2', '3', '4', '5'].includes(e.key)) {
      sendPtzPreset(activePtzTargetCam.id, 'goto', parseInt(e.key, 10));
      return;
    }

    if (dir && (!activeKeyboardPtz || activeKeyboardPtz.key !== e.key || activeKeyboardPtz.cid !== activePtzTargetCam.id)) {
      e.preventDefault();
      const btn = $(`[data-ptz-dir="${dir}"]`);
      if (btn) btn.classList.add('active');
      activeKeyboardPtz = { key: e.key, cid: activePtzTargetCam.id, mode: ptzMode };
      sendPtzMove(activePtzTargetCam.id, dir, ptzSpeed, ptzMode === 'step' ? ptzStepMs : null, ptzMode);
    }
  });

  // Fullscreen state listener (for Esc key & native exit)
  ['fullscreenchange', 'webkitfullscreenchange', 'mozfullscreenchange', 'MSFullscreenChange'].forEach(ev => {
    document.addEventListener(ev, () => {
      const mc = $('#mc');
      if (!isPlayerFullscreen() && mc) {
        mc.classList.remove('is-fullscreen');
      }
      updateFsButton();
      applyZoomTransform();
    });
  });

  window.addEventListener('keyup', (e) => {
    if (['ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight'].includes(e.key)) {
      if (activeKeyboardPtz && activeKeyboardPtz.key === e.key) {
        e.preventDefault();
        stopActiveKeyboardPtz(e.key);
      }
    }
  });

  window.addEventListener('blur', () => {
    stopActiveKeyboardPtz();
  });

  $('#telegram-dialog')?.addEventListener('close', () => {
    if ($('#tg-token')) $('#tg-token').value = '';
  });

  // --- Initialization ---
  window.addEventListener('resize', () => {
    move();
    drawFps();
  });

  initTabs();
  seg('#layouts', (b) => layout(b.dataset.l));
  seg('#fit-modes', (b) => applyFitMode(b.dataset.fit));
  seg('#pick', (b) => {
    pick = +b.dataset.i;
    path();
  });
  seg('#range', (b) => {
    chartRange = b.dataset.range || '1m';
    drawFps();
  });
  seg('#recordings-cam-filter', (b) => {
    recordingFilterCid = b.dataset.recCid || '';
    loadRecordings();
  });
  seg('#events-cam-filter', (b) => {
    eventFilterCid = b.dataset.cid || '';
    renderEventsList();
  });
  seg('#notif-sev-filter', (b) => {
    notifFilterSev = b.dataset.sev || '';
    renderNotificationsList();
  });

  // Initialize theme from localStorage or system preference
  try {
    const savedTheme = localStorage.getItem('camhub_theme');
    if (savedTheme === 'light') {
      applyThemeState('light');
    } else if (!savedTheme && window.matchMedia && window.matchMedia('(prefers-color-scheme: light)').matches) {
      applyThemeState('light');
    }
  } catch (_) {}

  dash();
  go(0); // Renders Live View once (go(0) invokes live())

  if (document.fonts && document.fonts.ready) {
    document.fonts.ready.then(move);
  }

  // Verify server session first, then hydrate streams & start periodic polling
  syncAuthSession(true).then((authed) => {
    if (authed) hydrateInitialWorkspaceData();
  });
  setInterval(() => {
    if (isAuthenticated) pollBackendHealth();
  }, 3000);

  if (typeof window !== 'undefined' && typeof window.__CAMHUB_TEST_HOOK__ === 'function') {
    window.__CAMHUB_TEST_HOOK__({
      isCameraPtzSupported,
      buildCacheBustedStreamUrl,
      msg,
      updateDashEvents,
      pollBackendHealth,
      clearAllNotifications,
      go,
      live,
      applyServerRole,
      getState: () => ({
        isAuthenticated,
        currentUserRole,
        ptzPanelOpen,
        okamLensMode,
        sel,
        activeTabIndex,
        activeKeyboardPtz,
        dashEventsCache,
        dashEventsLoadedAt,
        cams,
      }),
    });
  }
})();
