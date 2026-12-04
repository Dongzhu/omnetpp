/* Aether Web 4.0 control plane — vanilla JS SPA. */
(() => {
  'use strict';

  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
  const view = $('#view');
  const modalRoot = $('#modal-root');
  const charts = window.Charts;

  const ICONS = {
    overview: '<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="4" rx="1.2"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="11" width="7" height="10" rx="1.5"/>',
    lab: '<circle cx="5" cy="6" r="2.2"/><circle cx="19" cy="6" r="2.2"/><circle cx="12" cy="18" r="2.2"/><path d="M7.2 6h9.6M6 8l4.8 8.2M18 8l-4.8 8.2"/>',
    agents: '<rect x="7" y="7" width="10" height="10" rx="2.5"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3M5 5l2 2M17 17l2 2M19 5l-2 2M7 17l-2 2"/>',
    chain: '<path d="M12 2l8 4.5v9L12 20l-8-4.5v-9z"/><path d="M12 2v9l8 4.5M12 11L4 15.5"/>',
    assets: '<path d="M12 3l9 5-9 5-9-5z"/><path d="M3 13l9 5 9-5"/><path d="M3 17.5l9 5 9-5"/>',
    exchange: '<path d="M4 20V9M10 20V4M16 20v-7M22 20V7"/>',
    data: '<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v6c0 1.7 3.6 3 8 3s8-1.3 8-3V5"/><path d="M4 11v6c0 1.7 3.6 3 8 3s8-1.3 8-3v-6"/>',
    quality: '<path d="M12 3l8 3v5c0 5-3.5 8.5-8 10-4.5-1.5-8-5-8-10V6z"/><path d="M8.5 12l2.5 2.5L16 9.5"/>',
    play: '<path d="M8 5l11 7-11 7z"/>',
    close: '<path d="M6 6l12 12M18 6L6 18"/>',
    arrow: '<path d="M5 12h14M14 7l5 5-5 5"/>',
    check: '<path d="M4 12l5 5L20 6"/>',
    alert: '<path d="M12 3l10 18H2z"/><path d="M12 9v5M12 17v.5"/>',
    cpu: '<rect x="6" y="6" width="12" height="12" rx="2"/><rect x="9" y="9" width="6" height="6"/><path d="M9 2v3M15 2v3M9 19v3M15 19v3M2 9h3M2 15h3M19 9h3M19 15h3"/>',
    shield: '<path d="M12 3l8 3v5c0 5-3.5 8.5-8 10-4.5-1.5-8-5-8-10V6z"/>',
    eye: '<path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
    chart: '<path d="M4 19V5M4 19h16"/><path d="M7 15l4-5 3 2 4-7"/>',
    search: '<circle cx="10.5" cy="10.5" r="6.5"/><path d="M15.5 15.5L21 21"/>',
    database: '<ellipse cx="12" cy="5" rx="7" ry="3"/><path d="M5 5v7c0 1.6 3.1 3 7 3s7-1.4 7-3V5"/><path d="M5 12v7c0 1.6 3.1 3 7 3s7-1.4 7-3v-7"/>',
    wallet: '<rect x="3" y="6" width="18" height="13" rx="2.5"/><path d="M3 9h18M16 14h2"/>',
    cube: '<path d="M12 2l9 5v10l-9 5-9-5V7z"/><path d="M12 12l9-5M12 12v10M12 12L3 7"/>',
    plus: '<path d="M12 5v14M5 12h14"/>',
    hash: '<path d="M9 3L7 21M17 3l-2 18M4 9h17M3 15h17"/>',
    link: '<path d="M10 14a5 5 0 007 0l2-2a5 5 0 00-7-7l-1 1"/><path d="M14 10a5 5 0 00-7 0l-2 2a5 5 0 007 7l1-1"/>',
    refresh: '<path d="M3 12a9 9 0 0115.5-6.5L21 8"/><path d="M21 3v5h-5"/><path d="M21 12a9 9 0 01-15.5 6.5L3 16"/><path d="M3 21v-5h5"/>',
  };

  const NODE_COLORS = {
    client: '#5f8bff', edge: '#38e8ff', relay: '#8b5cf6', validator: '#3ddc97',
    oracle: '#ffb454', storage: '#f472b6', agent: '#a78bfa', exchange: '#61e6b0', registry: '#94a3b8',
  };
  const AGENT_ICON = { router: 'lab', risk: 'shield', oracle: 'eye', 'market-maker': 'chart', auditor: 'search', 'data-broker': 'database' };
  const KIND_ICON = { model: 'cpu', dataset: 'database', scenario: 'lab', design: 'cube', compute: 'cpu', agent: 'agents' };

  const state = {
    route: 'overview', user: 'alice', wallets: [], overview: null,
    labRun: null, labConfig: null, topologies: [],
    assetFilter: 'all', dataFilter: 'all',
    exchangeSide: 'buy', exchangeType: 'limit', pricePrefill: null,
    tradeSide: 'buy',
  };

  const USER_CYCLE = ['alice', 'bob', 'carol', 'dave', 'creator', 'publisher', 'mm'];

  // ------------------------------------------------------------------ utils
  const esc = (v) => String(v ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const num = (v, d = 2) => {
    if (v === null || v === undefined || Number.isNaN(Number(v))) return '—';
    const n = Number(v);
    if (Math.abs(n) >= 1e9) return (n / 1e9).toFixed(2) + 'B';
    if (Math.abs(n) >= 1e6) return (n / 1e6).toFixed(2) + 'M';
    if (Math.abs(n) >= 1e3) return (n / 1e3).toFixed(1) + 'K';
    return n.toLocaleString(undefined, { maximumFractionDigits: d, minimumFractionDigits: 0 });
  };
  const price = (v) => '$' + Number(v || 0).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 4 });
  const shortAddr = (a) => (a && a.length > 12 ? a.slice(0, 6) + '…' + a.slice(-4) : (a || '—'));
  const shortHash = (h) => (h ? h.slice(0, 10) + '…' + h.slice(-6) : '—');
  const clockOf = (ts) => {
    if (!ts) return '—';
    const d = new Date(Number(ts));
    return d.toISOString().slice(11, 19);
  };
  const dateOf = (ts) => (ts ? new Date(Number(ts)).toISOString().slice(0, 10) : '—');
  const icon = (name, size = 18) => `<svg viewBox="0 0 24 24" width="${size}" height="${size}" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[name] || ICONS.cube}</svg>`;
  const pill = (text, tone = '') => `<span class="badge ${tone}">${esc(text)}</span>`;
  const progress = (pct, tone = '') => `<div class="progress ${tone}"><i style="width:${Math.max(0, Math.min(100, pct))}%"></i></div>`;

  function svgRing(score, size = 200, thickness = 12) {
    const r = (size - thickness) / 2;
    const c = 2 * Math.PI * r;
    const id = 'rg' + Math.random().toString(36).slice(2, 7);
    return `<svg width="${size}" height="${size}" viewBox="0 0 ${size} ${size}">
      <defs><linearGradient id="${id}" x1="0" y1="0" x2="1" y2="1">
        <stop stop-color="#38e8ff"/><stop offset=".55" stop-color="#5f8bff"/><stop offset="1" stop-color="#8b5cf6"/>
      </linearGradient></defs>
      <circle cx="${size / 2}" cy="${size / 2}" r="${r}" fill="none" stroke="rgba(122,160,255,.12)" stroke-width="${thickness}"/>
      <circle cx="${size / 2}" cy="${size / 2}" r="${r}" fill="none" stroke="url(#${id})" stroke-width="${thickness}"
        stroke-linecap="round" stroke-dasharray="${c}" stroke-dashoffset="${c * (1 - Math.max(0, Math.min(100, score)) / 100)}"
        style="transition:stroke-dashoffset .9s cubic-bezier(.2,.8,.2,1)"/>
    </svg>`;
  }

  function toast(message, sub = '', type = '') {
    const box = $('#toasts');
    const el = document.createElement('div');
    el.className = 'toast ' + type;
    el.innerHTML = `<div class="toast-msg">${esc(message)}${sub ? `<div class="toast-sub">${esc(sub)}</div>` : ''}</div>`;
    box.appendChild(el);
    setTimeout(() => { el.style.opacity = '0'; el.style.transform = 'translateX(12px)'; el.style.transition = '.3s'; }, 3800);
    setTimeout(() => el.remove(), 4200);
  }

  async function api(path, options = {}) {
    const opts = { method: options.method || 'GET', headers: { 'Content-Type': 'application/json' } };
    if (options.body !== undefined) opts.body = JSON.stringify(options.body);
    const res = await fetch(path, opts);
    let data = null;
    try { data = await res.json(); } catch (err) { data = { error: 'invalid server response' }; }
    if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
    return data;
  }

  function pageHead(eyebrow, title, sub, actions = '') {
    return `<div class="page-head fade-up">
      <div>
        <div class="eyebrow">${esc(eyebrow)}</div>
        <h1 class="page-title">${title}</h1>
        <p class="page-sub">${sub}</p>
      </div>
      <div class="inline">${actions}</div>
    </div>`;
  }

  function kpi(label, value, delta = '', tone = '') {
    return `<div class="kpi fade-up">
      <div class="kpi-label">${label}</div>
      <div class="kpi-value">${value}</div>
      <div class="kpi-delta ${tone}">${delta}</div>
    </div>`;
  }

  function panel(title, sub, body, { iconName = '', actions = '', cls = '' } = {}) {
    return `<section class="panel ${cls}">
      <div class="panel-head">
        <div>
          <div class="panel-title">${iconName ? `<span class="mini-icon">${icon(iconName, 15)}</span>` : ''}${title}</div>
          ${sub ? `<div class="panel-sub">${sub}</div>` : ''}
        </div>
        ${actions ? `<div class="inline">${actions}</div>` : ''}
      </div>
      <div class="panel-body">${body}</div>
    </section>`;
  }

  function emptyState(title, sub = '') {
    return `<div class="empty-state"><b>${esc(title)}</b>${sub ? esc(sub) : ''}</div>`;
  }

  // ------------------------------------------------------------------ modal
  function openModal({ title, sub = '', body = '', foot = '', wide = false }) {
    modalRoot.innerHTML = `<div class="modal-backdrop" data-close></div>
      <div class="modal ${wide ? 'wide' : ''}" role="dialog" aria-modal="true">
        <div class="modal-head"><div><div class="modal-title">${title}</div>${sub ? `<div class="modal-sub">${sub}</div>` : ''}</div>
        <button class="modal-close" data-close aria-label="Close">${icon('close', 16)}</button></div>
        <div class="modal-body">${body}</div>
        ${foot ? `<div class="modal-foot">${foot}</div>` : ''}
      </div>`;
    modalRoot.hidden = false;
    $$('[data-close]', modalRoot).forEach((el) => el.addEventListener('click', closeModal));
    const first = modalRoot.querySelector('input,select,textarea,button.btn-primary');
    if (first) setTimeout(() => first.focus(), 60);
  }
  function closeModal() { modalRoot.hidden = true; modalRoot.innerHTML = ''; }

  // ------------------------------------------------------------------ topology
  function destroyTopologies() {
    state.topologies.forEach((t) => t.stop());
    state.topologies = [];
  }

  function mountTopology(canvas, topo, opts = {}) {
    if (!canvas || !topo || !topo.nodes) return;
    const wrap = canvas.closest('.topology-wrap');
    if (!wrap) return;
    let angle = opts.angle ?? 0.35;
    let speed = opts.speed ?? 0.00022;
    let running = true;
    let hover = null;
    let raf = null;
    const tip = document.createElement('div');
    tip.className = 'topo-tooltip';
    tip.hidden = true;
    wrap.appendChild(tip);

    function project(node, width, height) {
      const ca = Math.cos(angle), sa = Math.sin(angle);
      const tilt = -0.34;
      const rx = node.x - 500, ry = node.y - 310, rz = node.z || 0;
      let x = rx * ca - rz * sa;
      let z = rx * sa + rz * ca;
      let y = ry * Math.cos(tilt) - z * Math.sin(tilt);
      let zz = ry * Math.sin(tilt) + z * Math.cos(tilt);
      const scale = Math.min(width / 980, height / 610) * 1.02;
      const persp = 1 / (1 + zz / 1600);
      return { x: width / 2 + x * scale * persp, y: height / 2 + y * scale * persp, depth: zz, persp };
    }

    function draw(ts) {
      const rect = canvas.getBoundingClientRect();
      const width = Math.max(200, rect.width);
      const height = Math.max(160, rect.height);
      const dpr = window.devicePixelRatio || 1;
      if (canvas.width !== Math.round(width * dpr) || canvas.height !== Math.round(height * dpr)) {
        canvas.width = Math.round(width * dpr);
        canvas.height = Math.round(height * dpr);
      }
      const ctx = canvas.getContext('2d');
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, width, height);
      const bg = ctx.createRadialGradient(width / 2, height / 2, 20, width / 2, height / 2, Math.max(width, height) * 0.65);
      bg.addColorStop(0, 'rgba(24,44,86,.32)');
      bg.addColorStop(1, 'rgba(3,6,12,0)');
      ctx.fillStyle = bg;
      ctx.fillRect(0, 0, width, height);
      ctx.strokeStyle = 'rgba(56,232,255,.06)';
      ctx.lineWidth = 1;
      for (let r = 90; r < Math.max(width, height) * 0.55; r += 90) {
        ctx.beginPath();
        ctx.ellipse(width / 2, height / 2, r, r * 0.34, 0, 0, Math.PI * 2);
        ctx.stroke();
      }
      const positions = new Map();
      topo.nodes.forEach((n) => positions.set(n.id, project(n, width, height)));
      const linkStats = topo.links || [];
      linkStats.forEach((link, i) => {
        const a = positions.get(link.src), b = positions.get(link.dst);
        if (!a || !b) return;
        const util = link.utilization || 0;
        ctx.strokeStyle = util > 45 ? 'rgba(255,180,84,.35)' : 'rgba(95,139,255,.17)';
        ctx.lineWidth = util > 45 ? 1.5 : 0.8;
        ctx.beginPath(); ctx.moveTo(a.x, a.y); ctx.lineTo(b.x, b.y); ctx.stroke();
        const phase = ((ts || 0) / 2400 + i * 0.37) % 1;
        const px = a.x + (b.x - a.x) * phase;
        const py = a.y + (b.y - a.y) * phase;
        ctx.beginPath(); ctx.arc(px, py, util > 45 ? 1.8 : 1.2, 0, Math.PI * 2);
        ctx.fillStyle = util > 45 ? 'rgba(255,180,84,.85)' : 'rgba(56,232,255,.6)';
        ctx.fill();
      });
      const nodes = [...topo.nodes].sort((a, b) => (positions.get(b.id).depth) - (positions.get(a.id).depth));
      nodes.forEach((n) => {
        const p = positions.get(n.id);
        const color = NODE_COLORS[n.kind] || '#94a3b8';
        const radius = n.kind === 'validator' || n.kind === 'exchange' ? 6.2 : n.kind === 'client' ? 3.8 : 4.7;
        const r = Math.max(2.6, radius * p.persp);
        n._p = p;
        if (n.down) {
          ctx.strokeStyle = 'rgba(255,92,122,.7)';
          ctx.lineWidth = 1.4;
          ctx.beginPath(); ctx.moveTo(p.x - r, p.y - r); ctx.lineTo(p.x + r, p.y + r); ctx.moveTo(p.x + r, p.y - r); ctx.lineTo(p.x - r, p.y + r); ctx.stroke();
          return;
        }
        ctx.shadowColor = color;
        ctx.shadowBlur = n.kind === 'validator' || n.kind === 'exchange' ? 12 : 4;
        ctx.beginPath(); ctx.arc(p.x, p.y, r, 0, Math.PI * 2);
        ctx.fillStyle = color;
        ctx.globalAlpha = 0.9;
        ctx.fill();
        ctx.globalAlpha = 1;
        ctx.shadowBlur = 0;
        if (hover === n.id) {
          ctx.beginPath(); ctx.arc(p.x, p.y, r + 5, 0, Math.PI * 2);
          ctx.strokeStyle = '#fff'; ctx.lineWidth = 1; ctx.stroke();
        }
        if (width > 620 && ['validator', 'exchange', 'edge', 'agent'].includes(n.kind)) {
          ctx.fillStyle = 'rgba(190,210,240,.6)';
          ctx.font = '8.5px "JetBrains Mono", monospace';
          ctx.textAlign = 'center';
          ctx.fillText(n.label || n.id, p.x, p.y + r + 11);
        }
      });
      if (opts.badge) {
        ctx.fillStyle = 'rgba(139,155,184,.55)';
        ctx.font = '9px "JetBrains Mono", monospace';
        ctx.textAlign = 'left';
        ctx.fillText(opts.badge, 12, height - 12);
      }
    }

    function loop(ts) {
      if (!running) return;
      if (speed > 0) angle += speed;
      draw(ts);
      raf = requestAnimationFrame(loop);
    }

    function onMove(e) {
      const rect = canvas.getBoundingClientRect();
      const mx = e.clientX - rect.left;
      const my = e.clientY - rect.top;
      let best = null, bestD = 14;
      topo.nodes.forEach((n) => {
        if (!n._p) return;
        const d = Math.hypot(n._p.x - mx, n._p.y - my);
        if (d < bestD) { bestD = d; best = n; }
      });
      hover = best ? best.id : null;
      if (best) {
        tip.hidden = false;
        tip.style.left = mx + 'px';
        tip.style.top = my + 'px';
        tip.innerHTML = `${esc(best.label || best.id)}<br><span style="color:#8b9bb8">${esc(best.kind)} · ${esc(best.region)}${best.stake ? ' · stake ' + num(best.stake) : ''}</span>`;
        canvas.style.cursor = 'pointer';
      } else {
        tip.hidden = true;
        canvas.style.cursor = 'default';
      }
    }
    function onLeave() { hover = null; tip.hidden = true; }
    canvas.addEventListener('mousemove', onMove);
    canvas.addEventListener('mouseleave', onLeave);
    const observer = new ResizeObserver(() => draw(performance.now()));
    observer.observe(wrap);
    raf = requestAnimationFrame(loop);
    const obj = {
      setSpeed(v) { speed = v; },
      stop() {
        running = false;
        if (raf) cancelAnimationFrame(raf);
        observer.disconnect();
        canvas.removeEventListener('mousemove', onMove);
        canvas.removeEventListener('mouseleave', onLeave);
        tip.remove();
      },
    };
    state.topologies.push(obj);
    return obj;
  }

  // ------------------------------------------------------------------ chrome
  function updateWalletChip() {
    const wallet = state.wallets.find((w) => w.name.toLowerCase() === state.user || w.address === state.user);
    const chip = $('#wallet-chip');
    if (!chip) return;
    if (!wallet) {
      chip.innerHTML = `<span class="wallet-avatar">?</span><span class="wallet-name">${esc(state.user)}</span>`;
      return;
    }
    chip.innerHTML = `<span class="wallet-avatar">${esc(wallet.name[0] || 'W')}</span><span class="wallet-name">${esc(wallet.name)}</span><span class="wallet-bal mono">${num(wallet.balance)} W4T</span>`;
  }

  async function loadWallets(force = false) {
    if (state.wallets.length && !force) return state.wallets;
    const data = await api('/api/wallets');
    state.wallets = data.items || [];
    return state.wallets;
  }

  function walletOptions(selected) {
    const target = String(selected || '').toLowerCase();
    return state.wallets.map((w) => `<option value="${esc(w.address)}" ${w.name.toLowerCase() === target ? 'selected' : ''}>${esc(w.name)} · ${esc(shortAddr(w.address))} · ${num(w.balance)} W4T</option>`).join('');
  }

  function userAddress(name) {
    const w = state.wallets.find((x) => x.name.toLowerCase() === String(name).toLowerCase());
    return w ? w.address : name;
  }

  function buildNav() {
    $$('[data-icon]').forEach((el) => { el.innerHTML = icon(el.dataset.icon, 18); });
  }

  function setActiveNav(route) {
    $$('.nav-item').forEach((el) => el.classList.toggle('active', el.dataset.route === route));
    const meta = {
      overview: ['Overview', 'OVERVIEW'],
      lab: ['Network Lab', 'NETWORK LAB'],
      agents: ['AI Agents', 'AI AGENTS'],
      chain: ['Blockchain', 'BLOCKCHAIN'],
      assets: ['Digital Assets', 'DIGITAL ASSETS'],
      exchange: ['Exchange', 'EXCHANGE'],
      data: ['Data Exchange', 'DATA EXCHANGE'],
      quality: ['Quality Loop', 'QUALITY LOOP'],
    }[route] || ['Overview', 'OVERVIEW'];
    $('#crumb').textContent = meta[0];
    document.title = `AETHER · ${meta[1]}`;
  }

  function loading() {
    view.innerHTML = `<div class="loading-wrap"><span class="spinner"></span><span>Loading ${esc(state.route)} module…</span></div>`;
  }

  async function navigate() {
    const route = (location.hash.split('/')[1] || 'overview').replace(/[^a-z]/g, '');
    if (!ROUTES[route]) { location.hash = '#/overview'; return; }
    state.route = route;
    setActiveNav(route);
    destroyTopologies();
    charts.reset();
    loading();
    try {
      await ROUTES[route]();
    } catch (err) {
      console.error(err);
      view.innerHTML = `<div class="panel panel-pad"><div class="empty-state"><b>Module unavailable</b>${esc(err.message)}</div></div>`;
      toast('Failed to load module', err.message, 'error');
    }
  }

  // ================================================================== OVERVIEW
  async function renderOverview() {
    const [d, candleData] = await Promise.all([api('/api/overview'), api('/api/exchange/candles?limit=40')]);
    state.overview = d;
    const k = d.kpis;
    const q = d.quality;
    const metrics = d.sim.metrics || {};
    const gates = q.gates || [];
    const topo = d.sim.topology || {};
    view.innerHTML = `
      ${pageHead('WEB 4.0 CONTROL PLANE', 'The network, the agents and the market — one live loop.',
        'A discrete-event protocol laboratory fused with a proof-of-authority chain, autonomous agents, digital assets and a data marketplace.',
        `<a class="btn btn-ghost btn-sm" href="#/quality">${icon('quality', 15)} Quality ${q.score}/100</a>
         <a class="btn btn-primary btn-sm" href="#/lab">${icon('lab', 15)} Open lab</a>`)}

      <div class="kpi-grid stagger">
        ${kpi('Block height', num(k.block_height, 0), `${d.chain.tx_total} transactions · ${d.chain.validators.length} validators`)}
        ${kpi('W4T / USDC', price(k.last_price), `${k.change_pct >= 0 ? '▲' : '▼'} ${Math.abs(k.change_pct).toFixed(2)}% · vol ${num(k.volume)}`, k.change_pct >= 0 ? 'up' : 'down')}
        ${kpi('Test-loop score', `${q.score}<small>/100</small>`, `${gates.filter((g) => g.status === 'pass').length}/${gates.length} gates green`, 'up')}
        ${kpi('Agents online', num(k.agents_online, 0), `${d.agents.decisions} decisions recorded`)}
        ${kpi('Simulation p95', `${num(k.p95_ms, 1)}<small>ms</small>`, `delivery ${(k.delivery * 100).toFixed(1)}% · ${k.drop_events} drops`)}
        ${kpi('Data marketplace', num(k.data_products, 0), `${num(k.data_rows)} rows · ${k.licenses} licences`)}
      </div>

      <div class="grid cols-3 mt-2">
        <section class="panel span-2">
          <div class="panel-head">
            <div><div class="panel-title"><span class="mini-icon">${icon('lab', 15)}</span>Global mesh · ${esc(topo.name || 'web4-global')}</div>
            <div class="panel-sub">${metrics.attempts || 0} flows · seed ${esc(d.sim.config?.seed ?? '—')} · trace ${esc((d.sim.trace || []).length)} events</div></div>
            <div class="inline">${pill('3D topology', 'cyan')}${pill('live', 'green')}</div>
          </div>
          <div class="panel-body">
            <div class="topology-wrap small" id="overview-topo-wrap">
              <canvas id="overview-topo"></canvas>
              <div class="topo-overlay">
                <span class="topo-tag">NODES ${topo.stats?.nodes || 0}</span>
                <span class="topo-tag">LINKS ${topo.stats?.links || 0}</span>
                <span class="topo-tag">STAKE ${num(topo.stats?.total_stake)}</span>
              </div>
            </div>
            <div class="legend mt-2">
              ${Object.entries(NODE_COLORS).map(([kind, color]) => `<span><i style="background:${color}"></i>${kind}</span>`).join('')}
            </div>
            <div class="metric-row mt-1"><span>Quorum finality</span><strong>${num(metrics.finality_avg_ms, 1)} ms</strong></div>
            <div class="metric-row"><span>Throughput</span><strong>${num(metrics.throughput_rps)} req/s</strong></div>
            <div class="metric-row"><span>Energy estimate</span><strong>${num(metrics.energy_kwh, 5)} kWh</strong></div>
          </div>
        </section>

        <section class="panel">
          <div class="panel-head"><div><div class="panel-title">${icon('quality', 15)} Test-loop integrity</div><div class="panel-sub">Weighted gates · live invariants</div></div>${pill(q.score === 100 ? 'GREEN' : 'ATTENTION', q.score === 100 ? 'green' : 'amber')}</div>
          <div class="panel-body">
            <div style="display:grid;place-items:center;position:relative;margin:4px 0 10px">
              <div style="width:170px;height:170px;position:relative;display:grid;place-items:center">
                ${svgRing(q.score, 170, 11)}
                <div style="position:absolute;text-align:center"><div class="score-big" style="font-size:38px">${q.score}</div><div class="score-label">SCORE</div></div>
              </div>
            </div>
            ${gates.map((g) => `<div class="metric-row"><span>${esc(g.name)}</span><strong class="${g.status === 'pass' ? 'green' : 'red'}">${g.status === 'pass' ? 'PASS' : 'FAIL'} · ${g.weight}%</strong></div>`).join('')}
            <a class="btn btn-ghost btn-sm btn-block mt-2" href="#/quality">Open quality console ${icon('arrow', 14)}</a>
          </div>
        </section>
      </div>

      <div class="grid cols-3 mt-2">
        <section class="panel span-2">
          <div class="panel-head"><div><div class="panel-title">${icon('chart', 15)} W4T market flow</div><div class="panel-sub">Candles from order-book and AMM trades · ${d.market.trades} prints</div></div><div class="inline">${pill('W4T/USDC', 'violet')}<span class="mono small ${k.change_pct >= 0 ? 'green' : 'red'}">${k.change_pct >= 0 ? '+' : ''}${k.change_pct.toFixed(2)}%</span></div></div>
          <div class="panel-body"><canvas class="chart-canvas tall" id="overview-candle"></canvas></div>
        </section>
        <section class="panel">
          <div class="panel-head"><div><div class="panel-title">Live activity</div><div class="panel-sub">Simulation, agents, chain and marketplace</div></div></div>
          <div class="panel-body scroll"><div class="feed">
            ${(d.activity || []).map((a) => `<div class="feed-item"><div class="feed-dot">${icon(a.kind === 'agent' ? 'agents' : a.kind === 'chain' ? 'chain' : a.kind === 'simulation' ? 'lab' : a.kind === 'data' ? 'database' : 'cube', 11)}</div>
              <div class="feed-body"><div class="feed-msg">${esc(a.message)}</div><div class="feed-meta"><span>${esc(a.id)}</span><span>${clockOf(a.at)}</span></div></div></div>`).join('')}
          </div></div>
        </section>
      </div>

      <div class="grid cols-4 mt-2 stagger">
        ${moduleCard('Network Lab', 'lab', `${num(metrics.event_budget || metrics.events_processed || 0, 0)} events`, 'Protocol flows, failure injection, NED import and 3D topology.', '#/lab')}
        ${moduleCard('AI Agents', 'agents', `${d.agents.agents} agents`, `${num(d.agents.decisions, 0)} decisions · reputation ${d.agents.reputation}`, '#/agents')}
        ${moduleCard('Digital Assets', 'assets', `${d.assets.assets} assets`, `${d.assets.licenses} licences · ${num(d.assets.revenue)} W4T revenue`, '#/assets')}
        ${moduleCard('Data Exchange', 'data', `${d.data.products} datasets`, `${num(d.data.rows)} rows · quality ${d.data.avg_quality}%`, '#/data')}
      </div>
    `;
    mountTopology($('#overview-topo'), topo, { angle: 0.3, speed: 0.00018, badge: 'AETHER · LIVE MESH' });
    charts.candles($('#overview-candle'), candleData.items || [], { height: 260 });
  }

  function moduleCard(title, iconName, value, sub, href) {
    return `<a class="panel panel-pad fade-up" href="${href}" style="display:block">
      <div class="inline between"><div class="panel-title">${icon(iconName, 16)} ${title}</div><span class="dim">${icon('arrow', 14)}</span></div>
      <div class="kpi-value" style="font-size:20px;margin-top:10px">${value}</div>
      <div class="panel-sub">${sub}</div>
    </a>`;
  }

  // ================================================================== NETWORK LAB
  async function renderLab() {
    if (!state.labRun) {
      const runs = await api('/api/sim/runs');
      if (runs.items && runs.items.length) {
        const detail = await api(`/api/sim/runs/${runs.items[0].id}`);
        state.labRun = detail.run;
      }
    }
    const [scenarios, runs] = await Promise.all([api('/api/sim/scenarios'), api('/api/sim/runs')]);
    const run = state.labRun;
    const cfg = state.labConfig || run?.config || { preset: 'web4-global', seed: 42, requests: 36, transactions: 24, data_fetches: 14, duration_ms: 4000, failure: 'none' };
    const m = run?.metrics || {};
    const topo = run?.topology || {};
    destroyTopologies();
    charts.reset();

    view.innerHTML = `
      ${pageHead('PROTOCOL EXPERIMENT ENGINE', 'Network Lab',
        'Drive a deterministic discrete-event simulation across DID handshakes, data retrieval, transaction gossip and validator quorum.',
        `${pill('kernel · deterministic', 'cyan')}${pill('OMNeT++ compatible', 'violet')}`)}

      <div class="split-lab">
        <section class="panel">
          <div class="panel-head"><div><div class="panel-title">${icon('lab', 15)} Experiment config</div><div class="panel-sub">All parameters are seeded and replayable</div></div></div>
          <div class="panel-body form-stack">
            <div class="field"><label>Topology preset</label><select id="lab-preset">${scenarios.presets.map((p) => `<option value="${esc(p.id)}" ${cfg.preset === p.id ? 'selected' : ''}>${esc(p.label)}</option>`).join('')}</select><div class="help">${scenarios.presets.length} meshes · 3D orbital included</div></div>
            <div class="field-row">
              <div class="field"><label>Seed</label><input id="lab-seed" type="number" value="${esc(cfg.seed)}"></div>
              <div class="field"><label>Duration (ms)</label><input id="lab-duration" type="number" value="${esc(cfg.duration_ms)}"></div>
            </div>
            <div class="field-row">
              <div class="field"><label>Requests</label><input id="lab-requests" type="number" value="${esc(cfg.requests)}"></div>
              <div class="field"><label>Transactions</label><input id="lab-tx" type="number" value="${esc(cfg.transactions)}"></div>
            </div>
            <div class="field-row">
              <div class="field"><label>Data fetches</label><input id="lab-data" type="number" value="${esc(cfg.data_fetches)}"></div>
              <div class="field"><label>Failure injection</label><select id="lab-failure">${scenarios.failures.map((f) => `<option value="${esc(f.id)}" ${cfg.failure === f.id ? 'selected' : ''}>${esc(f.label)}</option>`).join('')}</select></div>
            </div>
            <button class="btn btn-primary btn-block" id="run-sim">${icon('play', 15)} Run experiment</button>
            <div class="field"><label>Run history</label><select id="lab-runs">${(runs.items || []).map((r) => `<option value="${esc(r.id)}" ${run?.id === r.id ? 'selected' : ''}>${esc(r.id)} · ${esc(r.config.preset)} · seed ${esc(r.config.seed)} · p95 ${num(r.metrics.latency_p95_ms, 0)}ms</option>`).join('')}</select></div>
            <div class="help">Trace hash <span class="code">${esc(shortHash(run?.trace_hash))}</span></div>
          </div>
          <div class="panel-foot"><span class="small dim">${esc((run?.failure_notes || []).join(' · ') || 'Nominal conditions')}</span><span class="badge green">${esc(run?.id || '—')}</span></div>
        </section>

        <div class="flex col gap-2">
          <section class="panel">
            <div class="panel-head"><div><div class="panel-title">${icon('cube', 15)} Spatial topology</div><div class="panel-sub">${esc(topo.name || cfg.preset)} · ${topo.stats?.nodes || 0} nodes · ${topo.stats?.links || 0} links</div></div><div class="inline">${pill('3D rotate', 'cyan')}${pill((cfg.failure || 'none').toUpperCase(), cfg.failure === 'none' ? 'green' : 'amber')}</div></div>
            <div class="panel-body">
              <div class="topology-wrap large">
                <canvas id="lab-topo"></canvas>
                <div class="topo-overlay">
                  <span class="topo-tag">SEED ${esc(cfg.seed)}</span>
                  <span class="topo-tag">VALIDATORS ${topo.stats?.validators || 0}</span>
                  <span class="topo-tag">P95 ${num(m.latency_p95_ms, 1)} MS</span>
                </div>
                <div class="orbit-controls"><label>ORBIT</label><input type="range" id="lab-orbit" min="0" max="100" value="30"><button class="btn btn-xs" id="lab-orbit-toggle">pause</button></div>
              </div>
            </div>
          </section>

          <div class="kpi-grid" style="grid-template-columns:repeat(auto-fit,minmax(124px,1fr))">
            ${kpi('Delivery', `<span class="${m.delivery_ratio >= 0.95 ? 'green' : 'amber'}">${((m.delivery_ratio || 0) * 100).toFixed(1)}<small>%</small></span>`, `${m.completed || 0}/${m.attempts || 0} flows`)}
            ${kpi('Latency p95', `${num(m.latency_p95_ms, 1)}<small>ms</small>`, `p99 ${num(m.latency_p99_ms, 1)} ms`)}
            ${kpi('Throughput', `${num(m.throughput_rps)}<small>rps</small>`, `${num(m.bytes_mb, 1)} MB moved`)}
            ${kpi('Consensus', `${num(m.finality_avg_ms, 1)}<small>ms</small>`, `${m.consensus_rounds || 0} rounds`)}
            ${kpi('Drops', `${num(m.drop_events, 0)}`, `${m.failed || 0} failed flows`, m.drop_events ? 'down' : 'up')}
            ${kpi('Events', num(m.events_processed, 0), `${num(m.energy_kwh, 5)} kWh`)}
          </div>
        </div>
      </div>

      <div class="grid cols-3 mt-2">
        <section class="panel"><div class="panel-head"><div class="panel-title">Latency distribution</div><div class="panel-sub">ms · ${m.completed || 0} completed flows</div></div><div class="panel-body"><canvas class="chart-canvas" id="lab-hist"></canvas></div></section>
        <section class="panel"><div class="panel-head"><div class="panel-title">Flow completion timeline</div><div class="panel-sub">flows per ${Math.round((cfg.duration_ms || 4000) / 12000 * 10) / 10}s bin</div></div><div class="panel-body"><canvas class="chart-canvas" id="lab-timeline"></canvas></div></section>
        <section class="panel"><div class="panel-head"><div class="panel-title">Link pressure</div><div class="panel-sub">Normalised to the busiest segment</div></div><div class="panel-body">
          ${(run?.links || []).slice(0, 5).map((l) => `<div class="mb-2"><div class="inline between small"><span class="mono">${esc(l.id)}</span><span class="mono ${l.pressure > 60 ? 'amber' : 'muted'}">${(l.pressure ?? 0).toFixed(1)}%</span></div>${progress(l.pressure ?? 0, l.pressure > 75 ? 'red' : l.pressure > 45 ? 'amber' : 'green')}<div class="help">${l.utilization}% absolute · ${l.packets} packets · ${l.dropped} dropped</div></div>`).join('') || emptyState('No link pressure', 'Run an experiment to collect utilisation.')}
        </div></section>
      </div>

      <div class="grid cols-2 mt-2">
        <section class="panel">
          <div class="panel-head"><div><div class="panel-title">Event trace</div><div class="panel-sub">${(run?.trace || []).length} captured · ${run?.trace_overflow || 0} overflow</div></div><a class="btn btn-xs btn-ghost" href="#/quality">${icon('quality', 12)} verify</a></div>
          <div class="panel-body table-wrap scroll" style="max-height:420px">
            <table><thead><tr><th>t (ms)</th><th>flow</th><th>action</th><th>path</th><th>kind</th><th class="num">KB</th></tr></thead><tbody>
              ${(run?.trace || []).slice(-24).reverse().map((t) => `<tr><td class="num">${t.t}</td><td class="mono">${esc(t.flow)}</td><td>${pill(t.action, t.action === 'drop' ? 'red' : t.action === 'done' || t.action === 'finalized' ? 'green' : t.action === 'hop' ? 'cyan' : '')}</td><td class="mono small">${esc(t.src)} → ${esc(t.dst)}</td><td>${esc(t.kind)}</td><td class="num">${t.size_kb}</td></tr>`).join('') || `<tr><td colspan="6" class="table-empty">No trace events</td></tr>`}
            </tbody></table>
          </div>
        </section>

        <section class="panel">
          <div class="panel-head"><div><div class="panel-title">${icon('link', 15)} OMNeT++ NED import</div><div class="panel-sub">Parse repository scenarios into a live topology</div></div>${pill('NED → 3D', 'violet')}</div>
          <div class="panel-body form-stack">
            <div class="field"><label>Repository example</label><select id="lab-import-example"><option value="">Choose a .ned file…</option>${(scenarios.examples || []).map((e) => `<option value="${esc(e.path)}">${esc(e.path)} · ${num(e.size / 1024, 1)} KB</option>`).join('')}</select></div>
            <div class="field"><label>Path or inline NED</label><input id="lab-import-path" value="samples/tictoc/tictoc1.ned" placeholder="samples/tictoc/tictoc10.ned"></div>
            <button class="btn btn-ghost" id="lab-import">${icon('link', 14)} Import topology</button>
            <div id="lab-import-out" class="help">Import a network block to inspect nodes, links and warnings.</div>
          </div>
        </section>
      </div>
    `;

    const topoObj = mountTopology($('#lab-topo'), topo, { angle: 0.4, speed: 0.00026, badge: `SEED ${cfg.seed} · ${cfg.failure}` });
    charts.bars($('#lab-hist'), (run?.histogram || []).map((h) => h.count), (run?.histogram || []).map((h) => h.bucket), { height: 190 });
    charts.line($('#lab-timeline'), (run?.timeline || []).map((t) => t.completed), { height: 190, color: '#8b5cf6', fill: 'rgba(139,92,246,.2)', area: true });
    const orbit = $('#lab-orbit');
    let paused = false;
    orbit.addEventListener('input', () => {
      const v = Number(orbit.value) / 100;
      topoObj.setSpeed(v * 0.0009);
      paused = v === 0;
    });
    $('#lab-orbit-toggle').addEventListener('click', (e) => {
      paused = !paused;
      topoObj.setSpeed(paused ? 0 : Number(orbit.value) / 100 * 0.0009);
      e.target.textContent = paused ? 'orbit' : 'pause';
    });

    $('#run-sim').addEventListener('click', runLab);
    $('#lab-runs').addEventListener('change', async (e) => {
      const detail = await api(`/api/sim/runs/${e.target.value}`);
      state.labRun = detail.run;
      state.labConfig = detail.run.config;
      renderLab();
    });
    $('#lab-import-example').addEventListener('change', (e) => { if (e.target.value) $('#lab-import-path').value = e.target.value; });
    $('#lab-import').addEventListener('click', importNed);

    async function runLab() {
      const btn = $('#run-sim');
      btn.disabled = true;
      btn.innerHTML = '<span class="spinner" style="width:13px;height:13px"></span> Running deterministic kernel…';
      try {
        const body = {
          preset: $('#lab-preset').value,
          seed: Number($('#lab-seed').value),
          requests: Number($('#lab-requests').value),
          transactions: Number($('#lab-tx').value),
          data_fetches: Number($('#lab-data').value),
          duration_ms: Number($('#lab-duration').value),
          failure: $('#lab-failure').value,
        };
        const res = await api('/api/sim/run', { method: 'POST', body });
        state.labRun = res.run;
        state.labConfig = res.run.config;
        toast('Experiment finalised', `${res.run.id} · p95 ${num(res.run.metrics.latency_p95_ms, 1)} ms · ${res.run.metrics.events_processed} events`, 'success');
        renderLab();
      } catch (err) {
        toast('Experiment failed', err.message, 'error');
        btn.disabled = false;
        btn.innerHTML = `${icon('play', 15)} Run experiment`;
      }
    }

    async function importNed() {
      const out = $('#lab-import-out');
      out.innerHTML = '<span class="spinner" style="width:12px;height:12px;display:inline-block"></span> Parsing NED…';
      try {
        const res = await api('/api/sim/import', { method: 'POST', body: { path: $('#lab-import-path').value } });
        const r = res.result;
        out.innerHTML = `<div class="inline mb-1">${pill(r.network, 'green')}${pill(r.nodes + ' nodes', 'cyan')}${pill(r.links + ' links', 'violet')}</div>
          <div class="mono small">${esc(r.source)}</div>
          ${r.warnings.length ? `<div class="mt-1 small amber">${r.warnings.map(esc).join('<br>')}</div>` : '<div class="mt-1 small green">Parsed without warnings</div>'}
          <div class="topology-wrap mt-2" style="height:220px"><canvas id="import-topo"></canvas></div>`;
        mountTopology($('#import-topo'), r.topology, { angle: 0.6, speed: 0.0003, badge: 'NED IMPORT' });
        toast('NED imported', `${r.network} · ${r.nodes} nodes · ${r.links} links`, 'success');
      } catch (err) {
        out.innerHTML = `<span class="red">${esc(err.message)}</span>`;
      }
    }
  }

  // ================================================================== AI AGENTS
  async function renderAgents() {
    const [agents, logs, exchange] = await Promise.all([api('/api/agents'), api('/api/agents/log'), api('/api/exchange')]);
    const stats = agents.stats;
    const halted = exchange.stats.halted;
    const items = agents.items;
    const feed = logs.items || [];
    const feedId = agents.stats.oracle_feed;
    view.innerHTML = `
      ${pageHead('AUTONOMOUS OPERATIONS', 'AI Agents',
        'Six specialised agents perceive the simulation, the chain and the market, rank actions with an explicit utility function and act.',
        `<button class="btn btn-ghost btn-sm" id="agent-tick">${icon('play', 14)} Run fleet tick</button>
         ${pill(stats.online + ' online', 'green')}`)}
      <div class="kpi-grid" style="grid-template-columns:repeat(4,minmax(0,1fr))">
        ${kpi('Fleet online', `${stats.online}<small>/6</small>`, 'policy engines active')}
        ${kpi('Decisions', num(stats.decisions, 0), `${stats.ticks} ticks executed`)}
        ${kpi('Mean reputation', num(stats.reputation, 3), 'verified action history')}
        ${kpi('Oracle feed', price(stats.oracle_feed?.price), stats.oracle_feed ? `${stats.oracle_feed.sources.length} sources · ${stats.oracle_feed.deviation_pct}% dev` : 'awaiting attestation')}
      </div>

      <div class="agent-grid mt-2 stagger">
        ${items.map((a) => `<article class="agent-card">
          <div class="agent-head">
            <div class="agent-avatar">${icon(AGENT_ICON[a.role] || 'agents', 20)}</div>
            <div><div class="agent-name">${esc(a.name)}</div><div class="agent-role">${esc(a.role)}</div></div>
            <div class="agent-rep"><b>${a.reputation}</b><small>reputation</small></div>
          </div>
          <div class="agent-last">
            <div class="label">last action</div>
            <div class="value mono">${esc(a.last_action)}</div>
            <div class="inline mt-1"><span class="small dim">${a.decisions} decisions</span><span class="right small ${a.last_confidence > 0.6 ? 'green' : 'amber'}">confidence ${a.last_confidence}</span></div>
          </div>
          <div class="agent-foot">
            <button class="btn btn-xs btn-ghost" data-deliberate="${esc(a.id)}">${icon('agents', 12)} Deliberate</button>
            <span class="status-pill">${esc(a.address.slice(0, 6))}…${esc(a.address.slice(-4))}</span>
          </div>
        </article>`).join('')}
      </div>

      <div class="grid cols-3 mt-2">
        <section class="panel span-2">
          <div class="panel-head"><div><div class="panel-title">${icon('agents', 15)} Decision ledger</div><div class="panel-sub">Latest ${Math.min(feed.length, 24)} explainable decisions</div></div>${pill('auditable', 'violet')}</div>
          <div class="panel-body table-wrap scroll" style="max-height:520px">
            <table><thead><tr><th>time</th><th>agent</th><th>action</th><th>confidence</th><th>rationale</th></tr></thead><tbody>
              ${feed.slice(0, 24).map((d) => `<tr><td class="mono">${clockOf(d.at)}</td><td><b>${esc(d.name)}</b><div class="small dim">${esc(d.role)}</div></td><td>${pill(d.action?.action || '—', 'cyan')}</td><td class="num">${d.confidence}</td><td class="small muted" style="max-width:340px">${esc(d.rationale)}</td></tr>`).join('') || `<tr><td colspan="5" class="table-empty">Run a tick to populate the ledger</td></tr>`}
            </tbody></table>
          </div>
        </section>

        <div class="flex col gap-2">
          <section class="panel">
            <div class="panel-head"><div><div class="panel-title">${icon('eye', 15)} Signed oracle feed</div><div class="panel-sub">Multi-source median attestation</div></div></div>
            <div class="panel-body">
              ${stats.oracle_feed ? `
                <div class="kpi-value" style="font-size:30px">${price(stats.oracle_feed.price)}</div>
                <div class="small muted mb-2">W4T / USDC · ${stats.oracle_feed.sources.length} sources · deviation ${stats.oracle_feed.deviation_pct}%</div>
                <div class="tag-row mb-2">${stats.oracle_feed.sources.map((s) => `<span class="tag mono">${s.toFixed(4)}</span>`).join('')}</div>
                <div class="help">agent ${esc(stats.oracle_feed.agent)}</div>
                <div class="hash mt-1">sig ${esc(shortHash(stats.oracle_feed.signature))}</div>` : emptyState('No attestation yet')}
            </div>
          </section>
          <section class="panel">
            <div class="panel-head"><div><div class="panel-title">${icon('lab', 15)} Runtime tuning</div><div class="panel-sub">Applied by the routing agent</div></div></div>
            <div class="panel-body">
              <div class="metric-row"><span>Routing mode</span><strong>${esc(stats.tuning.routing_mode)}</strong></div>
              <div class="metric-row"><span>Gossip fanout</span><strong>${stats.tuning.fanout}</strong></div>
              <div class="metric-row"><span>Flagged link</span><strong class="mono small">${esc(stats.tuning.recommended_link || '—')}</strong></div>
              <div class="metric-row"><span>Exchange</span><strong class="${halted ? 'red' : 'green'}">${halted ? 'HALTED' : 'OPEN'}</strong></div>
            </div>
          </section>
        </div>
      </div>
    `;

    $('#agent-tick').addEventListener('click', async (e) => {
      e.target.disabled = true;
      e.target.innerHTML = '<span class="spinner" style="width:12px;height:12px"></span> ticking…';
      try {
        const res = await api('/api/agents/tick', { method: 'POST' });
        toast('Agent tick complete', `${res.decisions.length} decisions · ${res.decisions.filter((d) => d.action.action === 'halt-trading').length} risk actions`, 'success');
        renderAgents();
      } catch (err) {
        toast('Tick failed', err.message, 'error');
        e.target.disabled = false;
      }
    });
    $$('[data-deliberate]').forEach((btn) => btn.addEventListener('click', async () => {
      try {
        const d = await api('/api/agents/deliberate', { method: 'POST', body: { agent: btn.dataset.deliberate } });
        const options = d.options;
        openModal({
          title: `${esc(d.agent.name)} · deliberation`,
          sub: `${esc(d.agent.role)} · utility ranking with explicit rationale`,
          body: `
            <div class="deliberation">
              ${options.map((o, i) => `<div class="option-row ${i === 0 ? 'chosen' : ''}">
                <div class="option-name">${esc(o.action)}</div>
                <div class="option-bar"><i style="width:${(o.utility * 100).toFixed(0)}%"></i></div>
                <div class="option-util">${o.utility.toFixed(3)}</div>
              </div>`).join('')}
            </div>
            <div class="hr"></div>
            <div><div class="panel-sub mb-1">RATIONALE</div><p class="small">${esc(d.rationale)}</p></div>
            <div><div class="panel-sub mb-1">OBSERVATION</div><div class="tag-row">${Object.entries(d.observation).slice(0, 14).map(([k, v]) => `<span class="tag mono">${esc(k)}: ${esc(typeof v === 'number' ? v.toFixed(2) : v)}</span>`).join('')}</div></div>
            <div class="inline">${pill('chosen: ' + d.action.action, 'green')}${pill('utility ' + d.action.utility, 'cyan')}</div>
          `,
          foot: `<button class="btn btn-ghost" data-close>Close</button>`,
        });
      } catch (err) { toast('Deliberation failed', err.message, 'error'); }
    }));
  }

  // ================================================================== BLOCKCHAIN
  async function renderChain() {
    const [chain, wallets] = await Promise.all([api('/api/chain'), api('/api/wallets')]);
    state.wallets = wallets.items;
    const s = chain.summary;
    const validation = chain.validation;
    const blocks = chain.recent || [];
    view.innerHTML = `
      ${pageHead('PROOF-OF-AUTHORITY LEDGER', 'Blockchain',
        'Signed transactions, Merkle roots, validator quorum and full state-root replay — every asset and settlement is anchored here.',
        `${validation.valid ? pill('CHAIN VALID', 'green') : pill('INTEGRITY FAILURE', 'red')}<button class="btn btn-ghost btn-sm" id="chain-mine">${icon('plus', 14)} Mine block</button><button class="btn btn-ghost btn-sm" id="chain-validate">${icon('check', 14)} Validate</button>`)}
      <div class="kpi-grid" style="grid-template-columns:repeat(6,minmax(0,1fr))">
        ${kpi('Block height', num(s.height, 0), `${s.tx_total} transactions`)}
        ${kpi('Supply', num(s.supply), 'W4T · constant')}
        ${kpi('Staked', num(s.staked), 'validator weight')}
        ${kpi('Mempool', num(s.mempool, 0), 'pending txs')}
        ${kpi('Finality', `${num(blocks[0]?.finality_ms || 0, 0)}<small>ms</small>`, `${blocks[0]?.votes?.length || 0} votes`)}
        ${kpi('Integrity', validation.valid ? 'PASS' : 'FAIL', `${validation.checked_blocks} blocks replayed`, validation.valid ? 'up' : 'down')}
      </div>

      <div class="grid cols-3 mt-2">
        <section class="panel"><div class="panel-head"><div class="panel-title">Validator stake</div><div class="panel-sub">Two-thirds quorum required</div></div><div class="panel-body"><canvas class="chart-canvas" id="validator-donut" style="height:190px"></canvas>
          ${s.validators.map((v) => `<div class="metric-row"><span>${esc(v.name)} <span class="dim mono">${esc(shortAddr(v.address))}</span></span><strong>${num(v.stake)} · ${(v.share * 100).toFixed(1)}%</strong></div>`).join('')}
        </div></section>

        <section class="panel span-2"><div class="panel-head"><div><div class="panel-title">${icon('chain', 15)} Latest blocks</div><div class="panel-sub">Click a row for Merkle roots, transactions and votes</div></div>${pill('POA · ' + s.difficulty, 'violet')}</div>
        <div class="panel-body table-wrap scroll" style="max-height:360px"><table><thead><tr><th>height</th><th>hash</th><th>proposer</th><th class="num">txs</th><th class="num">finality</th><th>time</th></tr></thead><tbody>
          ${blocks.map((b) => `<tr class="clickable" data-block="${b.height}"><td class="num"><b>${b.height}</b></td><td class="hash">${esc(shortHash(b.hash))}</td><td class="small">${esc(b.proposer_name || shortAddr(b.proposer))}</td><td class="num">${b.txs.length}</td><td class="num">${b.finality_ms}ms</td><td class="mono small">${clockOf(b.timestamp)}</td></tr>`).join('')}
        </tbody></table></div></section>
      </div>

      <div class="grid cols-2 mt-2">
        <section class="panel"><div class="panel-head"><div><div class="panel-title">${icon('wallet', 15)} Transfer W4T</div><div class="panel-sub">Signed with the demo wallet · auto-mined</div></div></div>
        <div class="panel-body form-stack">
          <div class="field-row"><div class="field"><label>From</label><select id="tx-from">${walletOptions(state.user)}</select></div><div class="field"><label>To</label><select id="tx-to">${walletOptions('bob')}</select></div></div>
          <div class="field-row"><div class="field"><label>Amount</label><input id="tx-amount" type="number" value="25"></div><div class="field"><label>Memo</label><input id="tx-memo" value="manual transfer"></div></div>
          <button class="btn btn-primary" id="tx-send">${icon('arrow', 14)} Sign & submit</button>
          <div class="help">Fee 0.01 W4T · nonce, signature and balance are validated by the kernel.</div>
        </div></section>

        <section class="panel"><div class="panel-head"><div><div class="panel-title">${icon('search', 15)} Address inspector</div><div class="panel-sub">Balances, nonce and transaction history</div></div></div>
        <div class="panel-body form-stack">
          <div class="inline"><input id="addr-input" class="grow" value="${esc(wallets.items[0]?.address || '')}" placeholder="0x…"><button class="btn btn-ghost" id="addr-lookup">${icon('search', 14)} Inspect</button></div>
          <div id="addr-result" class="help">Enter an address or pick a demo wallet above.</div>
          <div class="hr"></div>
          <div class="small dim">State root</div><div class="code" style="word-break:break-all">${esc(validation.state_root)}</div>
          <div class="small dim mt-1">Last block hash</div><div class="code" style="word-break:break-all">${esc(s.last_hash)}</div>
        </div></section>
      </div>
    `;

    charts.donut($('#validator-donut'), s.validators.map((v, i) => ({ value: v.stake, color: ['#38e8ff', '#8b5cf6', '#3ddc97', '#ffb454'][i % 4] })), { height: 190, centerLabel: num(s.staked), centerSub: 'STAKED' });
    $$('[data-block]').forEach((row) => row.addEventListener('click', async () => {
      const detail = await api(`/api/chain/blocks/${row.dataset.block}`);
      blockModal(detail.block);
    }));
    $('#chain-mine').addEventListener('click', async () => {
      try { const res = await api('/api/chain/mine', { method: 'POST' }); toast('Block mined', `#${res.block.height} · ${res.block.txs.length} txs`, 'success'); renderChain(); }
      catch (err) { toast('Mine failed', err.message, 'error'); }
    });
    $('#chain-validate').addEventListener('click', async () => {
      const res = await api('/api/chain/validate');
      toast(res.valid ? 'Chain valid' : 'Chain invalid', `${res.checked_blocks} blocks replayed · ${res.errors.length} errors`, res.valid ? 'success' : 'error');
    });
    $('#tx-send').addEventListener('click', async () => {
      try {
        const body = { from: $('#tx-from').value, to: $('#tx-to').value, amount: Number($('#tx-amount').value), memo: $('#tx-memo').value };
        const res = await api('/api/chain/transfer', { method: 'POST', body });
        toast('Transfer finalised', `block #${res.block.height} · ${esc(shortHash(res.tx.hash))}`, 'success');
        renderChain();
      } catch (err) { toast('Transfer rejected', err.message, 'error'); }
    });
    $('#addr-lookup').addEventListener('click', async () => {
      const out = $('#addr-result');
      try {
        const d = await api(`/api/chain/address/${encodeURIComponent($('#addr-input').value.trim())}`);
        out.innerHTML = `<div class="inline mb-1">${pill(esc(d.name), 'cyan')}${pill(num(d.balance) + ' W4T', 'green')}${pill('nonce ' + d.nonce, 'violet')}</div>
          <div class="mono small mb-2">${esc(d.address)}</div>
          ${d.exchange ? `<div class="metric-row"><span>Exchange W4T</span><strong>${num(d.exchange.available.W4T)}</strong></div>` : ''}
          ${(d.history || []).slice(0, 6).map((h) => `<div class="list-row"><div class="list-main"><div class="list-title small">${esc(h.type)} · ${esc(shortAddr(h.from))} → ${esc(shortAddr(h.to))}</div><div class="list-sub">block ${h.block} · ${clockOf(h.timestamp)}</div></div><div class="list-value">${num(h.amount)}</div></div>`).join('') || '<div class="help">No transactions</div>'}`;
      } catch (err) { out.innerHTML = `<span class="red">${esc(err.message)}</span>`; }
    });
  }

  function blockModal(block) {
    openModal({
      title: `Block ${block.height}`,
      sub: `${clockOf(block.timestamp)} · proposer ${esc(block.proposer_name || shortAddr(block.proposer))} · ${block.votes.length} votes · ${block.finality_ms} ms finality`,
      wide: true,
      body: `
        <div class="tag-row">${pill('hash ' + shortHash(block.hash), 'cyan')}${pill('merkle ' + shortHash(block.merkle_root), 'violet')}${pill('state ' + shortHash(block.state_root), 'green')}</div>
        <div class="table-wrap"><table><thead><tr><th>type</th><th>from</th><th>to</th><th class="num">amount</th><th class="num">fee</th><th>memo</th><th>hash</th></tr></thead><tbody>
          ${block.txs.map((tx) => `<tr><td>${pill(tx.type, 'cyan')}</td><td class="mono small">${esc(shortAddr(tx.from))}</td><td class="mono small">${esc(shortAddr(tx.to))}</td><td class="num">${num(tx.amount)}</td><td class="num">${tx.fee}</td><td class="small">${esc(tx.memo || '')}</td><td class="hash">${esc(shortHash(tx.hash))}</td></tr>`).join('') || `<tr><td colspan="7" class="table-empty">Empty block</td></tr>`}
        </tbody></table></div>
        <div><div class="panel-sub mb-1">VALIDATOR VOTES</div><div class="tag-row">${block.votes.map((v) => `<span class="tag mono">${esc(shortAddr(v.address))} · ${v.stake}</span>`).join('') || '<span class="dim">genesis</span>'}</div></div>
        <div class="grid cols-2"><div><div class="panel-sub mb-1">PREV HASH</div><div class="code" style="word-break:break-all">${esc(block.prev_hash)}</div></div><div><div class="panel-sub mb-1">STATE ROOT</div><div class="code" style="word-break:break-all">${esc(block.state_root)}</div></div></div>
      `,
      foot: `<button class="btn btn-ghost" data-close>Close</button>`,
    });
  }

  // ================================================================== DIGITAL ASSETS
  async function renderAssets() {
    const [assets, listings] = await Promise.all([api('/api/assets'), api('/api/market/listings')]);
    await loadWallets();
    const stats = assets.stats;
    const filter = state.assetFilter;
    const items = (assets.items || []).filter((a) => filter === 'all' || a.kind === filter);
    view.innerHTML = `
      ${pageHead('PROVENANCE-BOUND INTELLECTUAL PROPERTY', 'Digital Assets',
        'Mint models, datasets, scenarios, designs, compute and agents with SHA-256 integrity, royalty splits and on-chain provenance.',
        `<button class="btn btn-ghost btn-sm" id="asset-mint">${icon('plus', 14)} Mint asset</button>${pill(stats.licenses + ' licences', 'cyan')}`)}
      <div class="kpi-grid" style="grid-template-columns:repeat(4,minmax(0,1fr))">
        ${kpi('Assets', num(stats.assets, 0), Object.entries(stats.by_kind).map(([k, v]) => `${k} ${v}`).join(' · '))}
        ${kpi('Licences issued', num(stats.licenses, 0), 'signed by the issuer')}
        ${kpi('Revenue', `${num(stats.revenue)}<small>W4T</small>`, 'primary + secondary')}
        ${kpi('Royalty flow', `${num(stats.royalty_flow)}<small>W4T</small>`, `${(listings.stats.gmv || 0).toFixed(1)} W4T marketplace GMV`)}
      </div>

      <div class="panel panel-pad mt-2">
        <div class="inline between wrap">
          <div class="chips">${['all', 'model', 'dataset', 'scenario', 'design', 'compute', 'agent'].map((k) => `<button class="chip ${filter === k ? 'active' : ''}" data-asset-filter="${k}">${k === 'all' ? 'All assets' : k}</button>`).join('')}</div>
          <div class="inline"><input id="asset-search" placeholder="Search assets…" style="width:220px"><span class="badge">${items.length} items</span></div>
        </div>
      </div>

      <div class="asset-grid mt-2 stagger" id="asset-grid">
        ${items.map((a) => `<article class="asset-card" data-search="${esc((a.name + ' ' + a.description + ' ' + a.owner_name).toLowerCase())}">
          <div class="asset-top">
            <div class="kind-icon">${icon(KIND_ICON[a.kind] || 'cube', 18)}</div>
            <div class="grow"><div class="asset-name">${esc(a.name)}</div><div class="asset-owner">${esc(a.owner_name)} · ${esc(a.kind)} · v${a.version}</div></div>
            ${pill(a.status === 'active' ? 'ACTIVE' : a.status.toUpperCase(), a.status === 'active' ? 'green' : 'red')}
          </div>
          <div class="asset-desc">${esc(a.description || 'No description')}</div>
          <div class="asset-meta"><span>ROYALTY ${(a.royalty_bps / 100).toFixed(1)}%</span><span>${num(a.sales, 0)} SALES</span><span>★ ${a.rating.toFixed(1)}</span></div>
          <div class="price-line"><b>${a.license_tiers[1] ? price(a.license_tiers[1].price) : '—'}</b><span>team licence</span></div>
          <div class="inline">
            <button class="btn btn-xs btn-ghost" data-view="${esc(a.id)}">${icon('eye', 12)} Provenance</button>
            <button class="btn btn-xs btn-ghost" data-license="${esc(a.id)}">${icon('check', 12)} Licence</button>
            ${a.owner === userAddress(state.user) ? `<button class="btn btn-xs btn-ghost" data-list="${esc(a.id)}">List</button>` : ''}
          </div>
        </article>`).join('') || emptyState('No assets in this category')}
      </div>

      <section class="panel mt-2">
        <div class="panel-head"><div><div class="panel-title">${icon('exchange', 15)} Asset marketplace</div><div class="panel-sub">Royalty-aware secondary sales with on-chain settlement</div></div>${pill(listings.stats.open + ' open', 'green')}</div>
        <div class="panel-body table-wrap"><table><thead><tr><th>listing</th><th>asset</th><th>seller</th><th>tier</th><th class="num">price</th><th>status</th><th></th></tr></thead><tbody>
          ${(listings.items || []).map((l) => `<tr><td class="mono">${esc(l.id)}</td><td><b>${esc(l.title)}</b></td><td class="small">${esc(l.seller_name)} <span class="dim mono">${esc(shortAddr(l.seller))}</span></td><td>${pill(l.tier, 'violet')}</td><td class="num">${num(l.price)} W4T</td><td>${pill(l.status, l.status === 'open' ? 'green' : l.status === 'sold' ? 'cyan' : 'amber')}</td><td>${l.status === 'open' ? `<button class="btn btn-xs btn-primary" data-buy="${esc(l.id)}">Buy</button>` : ''}</td></tr>`).join('') || `<tr><td colspan="7" class="table-empty">No listings</td></tr>`}
        </tbody></table></div>
      </section>
    `;

    $$('[data-asset-filter]').forEach((btn) => btn.addEventListener('click', () => {
      state.assetFilter = btn.dataset.assetFilter;
      renderAssets();
    }));
    $('#asset-search').addEventListener('input', (e) => {
      const term = e.target.value.toLowerCase();
      $$('#asset-grid .asset-card').forEach((card) => { card.style.display = card.dataset.search.includes(term) ? '' : 'none'; });
    });
    $('#asset-mint').addEventListener('click', mintModal);
    $$('[data-view]').forEach((btn) => btn.addEventListener('click', () => openAsset(btn.dataset.view)));
    $$('[data-license]').forEach((btn) => btn.addEventListener('click', () => licenseModal(btn.dataset.license)));
    $$('[data-list]').forEach((btn) => btn.addEventListener('click', () => listModal(btn.dataset.list, items)));
    $$('[data-buy]').forEach((btn) => btn.addEventListener('click', async () => {
      try {
        const res = await api('/api/market/buy', { method: 'POST', body: { buyer: state.user, listing: btn.dataset.buy } });
        toast('Asset acquired', `${esc(res.asset.name)} · ${num(res.price)} W4T`, 'success');
        renderAssets();
      } catch (err) { toast('Purchase failed', err.message, 'error'); }
    }));
  }

  async function openAsset(id) {
    try {
      const d = await api(`/api/assets/${encodeURIComponent(id)}`);
      const a = d.asset;
      openModal({
        title: esc(a.name),
        sub: `${esc(a.kind)} · ${esc(a.owner_name)} · ${esc(a.status)}`,
        wide: true,
        body: `
          <div class="tag-row">${pill('v' + a.version, 'cyan')}${pill('royalty ' + (a.royalty_bps / 100) + '%', 'violet')}${pill(a.sales + ' sales', 'green')}${pill('revenue ' + num(a.revenue) + ' W4T', 'amber')}</div>
          <p class="small muted">${esc(a.description)}</p>
          <div class="grid cols-2">
            <div><div class="panel-sub mb-1">CONTENT HASH (SHA-256)</div><div class="code" style="word-break:break-all">${esc(a.content_hash)}</div></div>
            <div><div class="panel-sub mb-1">OWNER</div><div class="code">${esc(a.owner)}</div></div>
          </div>
          <div class="grid cols-2">
            <div><div class="panel-sub mb-1">METADATA</div><pre class="output">${esc(JSON.stringify(a.metadata || {}, null, 2))}</pre></div>
            <div><div class="panel-sub mb-1">LICENCE TIERS</div>
              ${a.license_tiers.map((t) => `<div class="metric-row"><span>${esc(t.name)} · ${t.seats} seats</span><strong>${price(t.price)}</strong></div>`).join('')}
              <div class="help">${esc(a.license_tiers.map((t) => t.terms).join(' / '))}</div>
            </div>
          </div>
          <div><div class="panel-sub mb-1">PROVENANCE · ${d.provenance.provenance.length} EVENTS</div>
            <div class="feed">${d.provenance.provenance.map((e) => `<div class="feed-item"><div class="feed-dot">${icon('chain', 11)}</div><div class="feed-body"><div class="feed-msg"><b>${esc(e.event)}</b> ${esc(e.detail || '')}</div><div class="feed-meta"><span>${clockOf(e.at)}</span><span>${esc(shortHash(e.tx || ''))}</span></div></div></div>`).join('')}
            </div>
          </div>
          ${d.licenses.length ? `<div><div class="panel-sub mb-1">LICENCES</div><div class="tag-row">${d.licenses.map((l) => `<span class="tag mono">${esc(l.id)} · ${esc(l.tier)} → ${esc(shortAddr(l.holder))}</span>`).join('')}</div></div>` : ''}
        `,
        foot: `<button class="btn btn-ghost" data-close>Close</button>${[['personal', 'Personal'], ['team', 'Team'], ['enterprise', 'Enterprise']].map(([id2, label]) => `<button class="btn btn-xs" data-lic="${id2}">${label} licence</button>`).join('')}`,
      });
      $$('[data-lic]', modalRoot).forEach((btn) => btn.addEventListener('click', async () => {
        try {
          const res = await api(`/api/assets/${encodeURIComponent(id)}/license`, { method: 'POST', body: { from: state.user, tier: btn.dataset.lic } });
          toast('Licence issued', `${res.license.id} · ${res.license.tier}`, 'success');
          closeModal();
          renderAssets();
        } catch (err) { toast('Licence failed', err.message, 'error'); }
      }));
    } catch (err) { toast('Asset unavailable', err.message, 'error'); }
  }

  function mintModal() {
    openModal({
      title: 'Mint a digital asset',
      sub: 'The content hash is anchored on-chain and the royalty split is enforced by the registry.',
      body: `<div class="form-stack">
        <div class="field-row"><div class="field"><label>Owner / signer</label><select id="mint-from">${walletOptions(state.user)}</select></div><div class="field"><label>Asset kind</label><select id="mint-kind">${['model', 'dataset', 'scenario', 'design', 'compute', 'agent'].map((k) => `<option>${k}</option>`).join('')}</select></div></div>
        <div class="field"><label>Name</label><input id="mint-name" placeholder="e.g. Aether Consensus Simulator"></div>
        <div class="field"><label>Description</label><textarea id="mint-desc" placeholder="What does this asset do?"></textarea></div>
        <div class="field"><label>Content payload (hashed, optional)</label><textarea id="mint-content" placeholder='{"version": 1, "weights": "…"}'></textarea><div class="help">Leave empty to auto-generate a deterministic manifest.</div></div>
        <div class="field-row"><div class="field"><label>Royalty (bps)</label><input id="mint-royalty" type="number" value="800" min="0" max="3000"></div><div class="field"><label>Visibility</label><select disabled><option>Registry + marketplace</option></select></div></div>
      </div>`,
      foot: `<button class="btn btn-ghost" data-close>Cancel</button><button class="btn btn-primary" id="mint-submit">${icon('plus', 14)} Mint & anchor</button>`,
    });
    $('#mint-submit').addEventListener('click', async () => {
      const name = $('#mint-name').value.trim();
      if (!name) { toast('Name required', '', 'error'); return; }
      const kind = $('#mint-kind').value;
      const content = $('#mint-content').value.trim() || JSON.stringify({ name, kind, version: 1, created: Date.now() });
      try {
        const res = await api('/api/assets/mint', { method: 'POST', body: {
          from: $('#mint-from').value, name, kind, content,
          description: $('#mint-desc').value, royalty_bps: Number($('#mint-royalty').value) || 0,
        } });
        toast('Asset minted', `${res.asset.id} · anchored on chain`, 'success');
        closeModal(); renderAssets();
      } catch (err) { toast('Mint failed', err.message, 'error'); }
    });
  }

  function licenseModal(id) {
    openModal({
      title: 'Issue a licence',
      sub: 'Payment settles on-chain; royalties route to the creator automatically.',
      body: `<div class="form-stack">
        <div class="field"><label>Licensee</label><select id="lic-from">${walletOptions(state.user)}</select></div>
        <div class="field"><label>Tier</label><select id="lic-tier"><option value="personal">Personal · free</option><option value="team" selected>Team · 120 W4T</option><option value="enterprise">Enterprise · 950 W4T</option></select></div>
        <div class="help">Licence tokens are signed by the platform issuer and enforced in the data plane.</div>
      </div>`,
      foot: `<button class="btn btn-ghost" data-close>Cancel</button><button class="btn btn-primary" id="lic-submit">Sign licence</button>`,
    });
    $('#lic-submit').addEventListener('click', async () => {
      try {
        const res = await api(`/api/assets/${encodeURIComponent(id)}/license`, { method: 'POST', body: { from: $('#lic-from').value, tier: $('#lic-tier').value } });
        toast('Licence issued', res.license.id, 'success');
        closeModal(); renderAssets();
      } catch (err) { toast('Licence failed', err.message, 'error'); }
    });
  }

  function listModal(id, items) {
    const asset = items.find((a) => a.id === id);
    openModal({
      title: 'List asset for sale',
      sub: `${esc(asset?.name || id)} · royalty-aware secondary market`,
      body: `<div class="form-stack">
        <div class="field"><label>Seller</label><select id="list-from">${walletOptions(asset?.owner_name || state.user)}</select></div>
        <div class="field-row"><div class="field"><label>Price (W4T)</label><input id="list-price" type="number" value="480"></div><div class="field"><label>Licence tier</label><select id="list-tier"><option>personal</option><option selected>team</option><option>enterprise</option></select></div></div>
        <div class="field"><label>Listing title</label><input id="list-title" value="${esc(asset?.name || '')} · edition"></div>
      </div>`,
      foot: `<button class="btn btn-ghost" data-close>Cancel</button><button class="btn btn-primary" id="list-submit">Publish listing</button>`,
    });
    $('#list-submit').addEventListener('click', async () => {
      try {
        const res = await api('/api/market/list', { method: 'POST', body: {
          from: $('#list-from').value, asset: id, price: Number($('#list-price').value), tier: $('#list-tier').value, title: $('#list-title').value,
        } });
        toast('Listing published', `${res.listing.id} · ${num(res.listing.price)} W4T`, 'success');
        closeModal(); renderAssets();
      } catch (err) { toast('Listing failed', err.message, 'error'); }
    });
  }

  // ================================================================== EXCHANGE
  async function renderExchange() {
    await loadWallets();
    const [ex, book, candles, trades, orders] = await Promise.all([
      api(`/api/exchange?user=${encodeURIComponent(state.user)}`),
      api('/api/exchange/book'),
      api('/api/exchange/candles?limit=44'),
      api('/api/exchange/trades?limit=24'),
      api(`/api/exchange/orders?user=${encodeURIComponent(state.user)}`),
    ]);
    const s = ex.stats;
    const p = ex.portfolio;
    const pool = ex.pool;
    const side = state.tradeSide;
    const type = state.exchangeType;
    const userWallet = state.wallets.find((w) => w.name.toLowerCase() === state.user.toLowerCase());
    view.innerHTML = `
      ${pageHead('ON-CHAIN MARKET MICROSTRUCTURE', 'Exchange',
        'Price-time priority order book, maker/taker fees, portfolio accounting and a constant-product AMM on W4T/USDC.',
        `${s.halted ? pill('TRADING HALTED', 'red') : pill('MARKET OPEN', 'green')}${pill('0.10% fee', 'violet')}`)}

      <div class="panel panel-pad" style="margin-bottom:16px">
        <div class="inline between wrap">
          <div class="pair-head">
            <div class="pair"><span class="pair-name">W4T / USDC</span><span class="pair-price">${price(s.last)}</span><span class="pair-change ${s.change_pct >= 0 ? 'green' : 'red'}">${s.change_pct >= 0 ? '▲' : '▼'} ${Math.abs(s.change_pct).toFixed(2)}%</span></div>
            <span class="badge">24h volume ${num(s.volume)}</span>
            <span class="badge">${s.trades} prints</span>
            <span class="badge">volatility ${s.volatility}%</span>
          </div>
          <div class="inline">
            <span class="small dim">active wallet</span>
            <span class="badge cyan">${esc(state.user)}</span>
            ${s.halted ? `<button class="btn btn-xs btn-primary" id="market-resume">Resume</button>` : `<button class="btn btn-xs btn-danger" id="market-halt">Halt</button>`}
            <button class="btn btn-xs btn-ghost" id="exchange-refresh">${icon('refresh', 12)} Refresh</button>
          </div>
        </div>
        ${s.halted ? `<div class="mt-2 small red">${icon('alert', 13)} ${esc(s.halt_reason)}</div>` : ''}
      </div>

      <div class="split-exchange">
        <div class="flex col gap-2">
          <section class="panel">
            <div class="panel-head"><div class="panel-title">${icon('chart', 15)} W4T/USDC · ${candles.items.length} candles</div><div class="inline">${pill('CLOB + AMM', 'cyan')}<span class="mono small">k=${num(pool.k, 0)}</span></div></div>
            <div class="panel-body"><canvas class="chart-canvas tall" id="exchange-chart"></canvas></div>
          </section>

          <section class="panel">
            <div class="panel-head"><div><div class="panel-title">Your open orders</div><div class="panel-sub">${orders.items.length} resting · price-time priority</div></div></div>
            <div class="panel-body table-wrap">
              <table><thead><tr><th>id</th><th>side</th><th>type</th><th class="num">price</th><th class="num">qty</th><th class="num">filled</th><th></th></tr></thead><tbody>
                ${orders.items.map((o) => `<tr><td class="mono small">${esc(o.id)}</td><td>${pill(o.side, o.side === 'buy' ? 'green' : 'red')}</td><td>${esc(o.type)}</td><td class="num">${o.price ? num(o.price, 4) : 'market'}</td><td class="num">${num(o.qty)}</td><td class="num">${num(o.filled)}</td><td><button class="btn btn-xs btn-ghost" data-cancel="${esc(o.id)}">Cancel</button></td></tr>`).join('') || `<tr><td colspan="7" class="table-empty">No open orders for ${esc(state.user)}</td></tr>`}
              </tbody></table>
            </div>
          </section>

          <section class="panel">
            <div class="panel-head"><div><div class="panel-title">${icon('database', 15)} AMM liquidity</div><div class="panel-sub">Constant product · 0.30% swap fee</div></div>${pill('x·y=k', 'violet')}</div>
            <div class="panel-body">
              <div class="portfolio-grid mb-2">
                <div class="portfolio-cell"><small>W4T reserve</small><b>${num(pool.W4T)}</b></div>
                <div class="portfolio-cell"><small>USDC reserve</small><b>${num(pool.USDC)}</b></div>
                <div class="portfolio-cell"><small>Pool price</small><b>${price(pool.price)}</b></div>
                <div class="portfolio-cell"><small>LP shares</small><b>${num(pool.shares)}</b></div>
              </div>
              <div class="field-row">
                <div class="field"><label>Swap currency</label><select id="swap-currency"><option value="USDC">USDC → W4T</option><option value="W4T">W4T → USDC</option></select></div>
                <div class="field"><label>Amount</label><input id="swap-amount" type="number" value="500"></div>
              </div>
              <div class="inline between mt-1 small dim"><span>estimated output</span><span class="mono" id="swap-preview">—</span></div>
              <button class="btn btn-ghost btn-block mt-2" id="swap-submit">${icon('refresh', 14)} Execute swap</button>
              <div class="hr"></div>
              <div class="field-row"><div class="field"><label>Add W4T</label><input id="liq-w4t" type="number" value="1000"></div><div class="field"><label>Add USDC</label><input id="liq-usdc" type="number" value="24500"></div></div>
              <button class="btn btn-xs btn-ghost btn-block mt-1" id="liq-submit">Add liquidity</button>
            </div>
          </section>
        </div>

        <div class="flex col gap-2">
          <section class="panel">
            <div class="panel-head"><div class="panel-title">Order book</div><div class="panel-sub">${book.bids.length} bid / ${book.asks.length} ask levels</div></div>
            <div class="panel-body">
              <div class="book">
                <div class="book-side"><h5>bids · USDC</h5>${book.bids.map((l) => `<div class="book-row bid">${depthSpan(l.qty, book.bids)}<span>${num(l.price, 2)}</span><span>${num(l.qty, 2)}</span></div>`).join('') || '<div class="help">No bids</div>'}</div>
                <div class="book-side"><h5>asks · USDC</h5>${book.asks.slice().reverse().map((l) => `<div class="book-row ask">${depthSpan(l.qty, book.asks)}<span>${num(l.price, 2)}</span><span>${num(l.qty, 2)}</span></div>`).join('') || '<div class="help">No asks</div>'}</div>
              </div>
              <div class="spread">spread ${book.asks[0] && book.bids[0] ? ((book.asks[0].price - book.bids[0].price) / book.bids[0].price * 100).toFixed(2) + '%' : '—'} · last ${num(book.last, 2)}</div>
              <h5 class="small dim upper" style="margin:10px 0 4px">recent trades</h5>
              <div class="trade-tape">${trades.items.map((t) => `<div class="tape-row"><span class="mono">${num(t.price, 2)}</span><span class="mono">${num(t.qty, 2)}</span><span class="${t.side === 'buy' ? 'buy' : 'sell'}">${t.side}</span></div>`).join('') || '<div class="help">No trades</div>'}</div>
            </div>
          </section>

          <section class="panel">
            <div class="panel-head"><div class="panel-title">Place order</div><div class="panel-sub">${esc(state.user)} · ${userWallet ? num(userWallet.exchange?.USDC) + ' USDC' : ''}</div></div>
            <div class="panel-body">
              <div class="buy-sell mb-2"><button data-side="buy" class="${side === 'buy' ? 'active-buy' : ''}">Buy W4T</button><button data-side="sell" class="${side === 'sell' ? 'active-sell' : ''}">Sell W4T</button></div>
              <div class="segmented mb-2" style="width:100%"><button data-type="limit" class="${type === 'limit' ? 'active' : ''}" style="flex:1">Limit</button><button data-type="market" class="${type === 'market' ? 'active' : ''}" style="flex:1">Market</button></div>
              <div class="trade-form">
                <div class="field"><label>Price (USDC)</label><input id="order-price" type="number" step="0.0001" value="${state.pricePrefill || s.last || 24.5}" ${type === 'market' ? 'disabled' : ''}></div>
                <div class="field"><label>Quantity (W4T)</label><input id="order-qty" type="number" value="5"><div class="balance-line"><span>available ${side === 'buy' ? 'USDC' : 'W4T'}</span><span>${side === 'buy' ? num(p.available.USDC) : num(p.available.W4T)}</span></div></div>
                <div class="total"><span>order value</span><span id="order-total">—</span></div>
                <button class="btn btn-primary btn-block" id="order-submit">${side === 'buy' ? 'Buy' : 'Sell'} W4T</button>
              </div>
            </div>
          </section>

          <section class="panel">
            <div class="panel-head"><div class="panel-title">Portfolio</div><div class="panel-sub">${esc(state.user)}</div></div>
            <div class="panel-body">
              <div class="portfolio-grid">
                <div class="portfolio-cell"><small>W4T available</small><b>${num(p.available.W4T)}</b></div>
                <div class="portfolio-cell"><small>USDC available</small><b>${num(p.available.USDC)}</b></div>
                <div class="portfolio-cell"><small>locked W4T</small><b>${num(p.locked.W4T)}</b></div>
                <div class="portfolio-cell"><small>locked USDC</small><b>${num(p.locked.USDC)}</b></div>
              </div>
              <div class="metric-row mt-2"><span>Portfolio value</span><strong>${price(p.value_usdc)}</strong></div>
              <div class="metric-row"><span>W4T value</span><strong>${price(p.w4t_value)}</strong></div>
              <div class="metric-row"><span>LP shares</span><strong>${num(p.lp_shares)}</strong></div>
              <div class="help mt-1">On-chain W4T balance: ${userWallet ? num(userWallet.balance) : '—'} · vault-backed exchange ledger.</div>
            </div>
          </section>
        </div>
      </div>
    `;

    charts.candles($('#exchange-chart'), candles.items || [], { height: 300 });

    function updateTotal() {
      const qty = Number($('#order-qty').value) || 0;
      const px = Number($('#order-price').value) || 0;
      $('#order-total').textContent = type === 'market' ? 'best execution' : `${num(px * qty)} USDC`;
    }
    updateTotal();
    $('#order-qty').addEventListener('input', updateTotal);
    $('#order-price').addEventListener('input', updateTotal);
    $$('[data-side]').forEach((btn) => btn.addEventListener('click', () => {
      state.tradeSide = btn.dataset.side;
      $$('[data-side]').forEach((b) => b.className = b.dataset.side === state.tradeSide ? (state.tradeSide === 'buy' ? 'active-buy' : 'active-sell') : '');
      $('#order-submit').textContent = `${state.tradeSide === 'buy' ? 'Buy' : 'Sell'} W4T`;
      $('#order-submit').className = `btn btn-block ${state.tradeSide === 'buy' ? 'btn-primary' : 'btn-danger'}`;
    }));
    $$('[data-type]').forEach((btn) => btn.addEventListener('click', () => {
      state.exchangeType = btn.dataset.type;
      $$('[data-type]').forEach((b) => b.classList.toggle('active', b.dataset.type === state.exchangeType));
      $('#order-price').disabled = state.exchangeType === 'market';
      updateTotal();
    }));
    $$('.book-row').forEach((row) => row.addEventListener('click', () => {
      const p2 = Number(row.querySelector('span:nth-child(2)').textContent.replace(/,/g, ''));
      if (p2) { $('#order-price').value = p2; updateTotal(); }
    }));
    $('#order-submit').addEventListener('click', async () => {
      const body = { user: state.user, side: state.tradeSide, type: state.exchangeType, qty: Number($('#order-qty').value) };
      if (state.exchangeType === 'limit') body.price = Number($('#order-price').value);
      try {
        const res = await api('/api/exchange/order', { method: 'POST', body });
        toast('Order accepted', `${res.order.status} · filled ${num(res.order.filled)} W4T · ${res.trades.length} prints`, 'success');
        renderExchange();
      } catch (err) { toast('Order rejected', err.message, 'error'); }
    });
    $$('[data-cancel]').forEach((btn) => btn.addEventListener('click', async () => {
      try { await api('/api/exchange/cancel', { method: 'POST', body: { user: state.user, order: btn.dataset.cancel } }); toast('Order cancelled', btn.dataset.cancel, 'success'); renderExchange(); }
      catch (err) { toast('Cancel failed', err.message, 'error'); }
    }));
    const swapCurrency = $('#swap-currency'), swapAmount = $('#swap-amount'), preview = $('#swap-preview');
    function previewSwap() {
      const amount = Number(swapAmount.value) || 0;
      let out = 0;
      if (swapCurrency.value === 'USDC') out = pool.W4T * amount * 0.997 / (pool.USDC + amount * 0.997);
      else out = pool.USDC * amount * 0.997 / (pool.W4T + amount * 0.997);
      preview.textContent = `${num(out, 4)} ${swapCurrency.value === 'USDC' ? 'W4T' : 'USDC'}`;
    }
    previewSwap();
    swapCurrency.addEventListener('change', previewSwap);
    swapAmount.addEventListener('input', previewSwap);
    $('#swap-submit').addEventListener('click', async () => {
      try {
        const res = await api('/api/exchange/swap', { method: 'POST', body: { user: state.user, currency_in: swapCurrency.value, amount: Number(swapAmount.value) } });
        toast('Swap executed', `${num(res.in.amount)} ${res.in.currency} → ${num(res.out.amount, 4)} ${res.out.currency}`, 'success');
        renderExchange();
      } catch (err) { toast('Swap failed', err.message, 'error'); }
    });
    $('#liq-submit').addEventListener('click', async () => {
      try {
        const res = await api('/api/exchange/liquidity/add', { method: 'POST', body: { user: state.user, w4t: Number($('#liq-w4t').value), usdc: Number($('#liq-usdc').value) } });
        toast('Liquidity added', `${num(res.shares)} LP shares`, 'success');
        renderExchange();
      } catch (err) { toast('Liquidity failed', err.message, 'error'); }
    });
    const haltBtn = $('#market-halt');
    if (haltBtn) haltBtn.addEventListener('click', async () => {
      try { await api('/api/exchange/halt', { method: 'POST', body: { reason: 'Manual operator halt', by: state.user } }); toast('Market halted', 'risk control engaged', 'success'); renderExchange(); }
      catch (err) { toast('Halt failed', err.message, 'error'); }
    });
    const resumeBtn = $('#market-resume');
    if (resumeBtn) resumeBtn.addEventListener('click', async () => {
      try { await api('/api/exchange/resume', { method: 'POST', body: { by: state.user } }); toast('Market resumed', '', 'success'); renderExchange(); }
      catch (err) { toast('Resume failed', err.message, 'error'); }
    });
    $('#exchange-refresh').addEventListener('click', renderExchange);
  }

  function depthSpan(qty, levels) {
    const max = Math.max(...levels.map((l) => l.qty)) || 1;
    return `<span class="depth" style="width:${Math.min(100, (qty / max) * 100)}%"></span>`;
  }

  // ================================================================== DATA EXCHANGE
  function miniRing(score, size = 48) {
    const r = (size - 6) / 2;
    const c = 2 * Math.PI * r;
    const color = score >= 85 ? '#3ddc97' : score >= 65 ? '#ffb454' : '#ff5c7a';
    return `<div class="quality-ring" style="width:${size}px;height:${size}px">
      <svg width="${size}" height="${size}" viewBox="0 0 ${size} ${size}">
        <circle cx="${size / 2}" cy="${size / 2}" r="${r}" fill="none" stroke="rgba(122,160,255,.12)" stroke-width="4"/>
        <circle cx="${size / 2}" cy="${size / 2}" r="${r}" fill="none" stroke="${color}" stroke-width="4" stroke-linecap="round"
          stroke-dasharray="${c}" stroke-dashoffset="${c * (1 - score / 100)}"/>
      </svg><b>${Math.round(score)}</b></div>`;
  }

  async function renderData() {
    await loadWallets();
    const [data, licenses, audit, runs] = await Promise.all([
      api('/api/data'), api(`/api/data/licenses?user=${encodeURIComponent(state.user)}`),
      api('/api/data/audit'), api('/api/sim/runs'),
    ]);
    const products = data.items || [];
    const stats = data.stats;
    const myLicenses = licenses.items || [];
    const filter = state.dataFilter;
    const shown = products.filter((p) => filter === 'all' || p.domain === filter);
    view.innerHTML = `
      ${pageHead('PROGRAMMABLE DATA COMMONS', 'Data Exchange',
        'Publish telemetry, agent traces, market microstructure and simulation assets with quality scoring, signed licences and metered queries.',
        `<button class="btn btn-ghost btn-sm" id="data-publish">${icon('plus', 14)} Publish dataset</button>${pill(stats.avg_quality + '% avg quality', 'green')}`)}
      <div class="kpi-grid" style="grid-template-columns:repeat(4,minmax(0,1fr))">
        ${kpi('Data products', num(stats.products, 0), `${num(stats.rows)} total rows`)}
        ${kpi('Licences', num(stats.licenses, 0), `${stats.purchases} purchases`)}
        ${kpi('Publisher revenue', `${num(stats.revenue)}<small>W4T</small>`, '90/5/5 publisher/platform/curator split')}
        ${kpi('Metered queries', num(stats.queries, 0), 'auditable access log')}
      </div>

      <div class="panel panel-pad mt-2">
        <div class="inline between wrap">
          <div class="chips">${['all', 'network', 'consensus', 'agents', 'markets', 'wallet'].map((d) => `<button class="chip ${filter === d ? 'active' : ''}" data-domain="${d}">${d === 'all' ? 'All domains' : d}</button>`).join('')}</div>
          <div class="inline"><span class="badge violet">${myLicenses.length} licences for ${esc(state.user)}</span><span class="badge">${shown.length} datasets</span></div>
        </div>
      </div>

      <div class="product-grid mt-2 stagger">
        ${shown.map((p) => {
          const owned = myLicenses.some((l) => l.product === p.id);
          return `<article class="product-card">
            <div class="asset-top">
              <div class="kind-icon">${icon('database', 18)}</div>
              <div class="grow"><div class="asset-name">${esc(p.title)}</div><div class="asset-owner">${esc(p.publisher_name)} · ${esc(p.domain)} · ${dateOf(p.created_at)}</div></div>
              ${miniRing(p.quality.score, 48)}
            </div>
            <div class="asset-desc">${esc(p.description || 'No description')}</div>
            <div class="tag-row">${pill(p.privacy, p.privacy === 'public' ? 'green' : p.privacy === 'licensed' ? 'cyan' : 'amber')}${(p.tags || []).slice(0, 3).map((t) => `<span class="tag">${esc(t)}</span>`).join('')}</div>
            <div class="asset-meta"><span>${num(p.row_count, 0)} ROWS</span><span>${num(p.size_kb, 1)} KB</span><span>★ ${p.rating.toFixed(1)}</span></div>
            <div class="price-line"><b>${price(p.price)}</b><span>W4T · single</span>${owned ? pill('LICENSED', 'green') : ''}</div>
            <div class="inline">
              <button class="btn btn-xs btn-ghost" data-preview="${esc(p.id)}">${icon('eye', 12)} Preview</button>
              <button class="btn btn-xs btn-primary" data-purchase="${esc(p.id)}">${owned ? 'Buy more' : 'Purchase'}</button>
              ${owned ? `<button class="btn btn-xs btn-ghost" data-query="${esc(p.id)}">${icon('search', 12)} Query</button>` : ''}
            </div>
          </article>`;
        }).join('') || emptyState('No datasets in this domain')}
      </div>

      <div class="grid cols-3 mt-2">
        <section class="panel">
          <div class="panel-head"><div><div class="panel-title">${icon('link', 15)} Publish from simulation</div><div class="panel-sub">Tokenise a trace and list it with metered access</div></div></div>
          <div class="panel-body form-stack">
            <div class="field"><label>Simulation run</label><select id="data-sim-run">${(runs.items || []).map((r) => `<option value="${esc(r.id)}">${esc(r.id)} · ${esc(r.config.preset)} · seed ${esc(r.config.seed)}</option>`).join('')}</select></div>
            <div class="field"><label>Title (optional)</label><input id="data-sim-title" placeholder="Edge probe telemetry · run 12"></div>
            <button class="btn btn-ghost" id="data-sim-publish">${icon('database', 14)} Publish trace dataset</button>
            <div class="help">Traces are quality-scored, hashed and anchored on-chain before listing.</div>
          </div>
        </section>

        <section class="panel span-2">
          <div class="panel-head"><div><div class="panel-title">${icon('shield', 15)} Access audit</div><div class="panel-sub">Every licensed query is hashed and logged</div></div>${pill('metered', 'cyan')}</div>
          <div class="panel-body table-wrap scroll" style="max-height:270px">
            <table><thead><tr><th>id</th><th>product</th><th>user</th><th class="num">rows</th><th>licence</th><th>hash</th></tr></thead><tbody>
              ${(audit.items || []).slice(0, 12).map((a) => `<tr><td class="mono small">${esc(a.id)}</td><td class="mono small">${esc(a.product)}</td><td class="mono small">${esc(shortAddr(a.user))}</td><td class="num">${a.rows}</td><td class="mono small">${esc(a.license)}</td><td class="hash">${esc(shortHash(a.hash))}</td></tr>`).join('') || `<tr><td colspan="6" class="table-empty">No queries yet</td></tr>`}
            </tbody></table>
          </div>
        </section>
      </div>
    `;

    $$('[data-domain]').forEach((btn) => btn.addEventListener('click', () => { state.dataFilter = btn.dataset.domain; renderData(); }));
    $('#data-publish').addEventListener('click', publishModal);
    $$('[data-preview]').forEach((btn) => btn.addEventListener('click', () => previewData(btn.dataset.preview)));
    $$('[data-purchase]').forEach((btn) => btn.addEventListener('click', () => purchaseModal(btn.dataset.purchase, products)));
    $$('[data-query]').forEach((btn) => btn.addEventListener('click', () => queryModal(btn.dataset.query, myLicenses)));
    $('#data-sim-publish').addEventListener('click', async () => {
      try {
        const res = await api('/api/data/from-sim', { method: 'POST', body: { from: state.user, run_id: $('#data-sim-run').value, title: $('#data-sim-title').value } });
        toast('Trace dataset published', `${res.product.id} · quality ${res.product.quality.score}%`, 'success');
        renderData();
      } catch (err) { toast('Publish failed', err.message, 'error'); }
    });
  }

  async function previewData(id) {
    try {
      const d = await api(`/api/data/${encodeURIComponent(id)}`);
      const rows = d.rows || [];
      const cols = rows.length ? Object.keys(rows[0]) : [];
      openModal({
        title: esc(d.product.title),
        sub: `${esc(d.product.domain)} · ${d.product.row_count} rows · quality ${d.product.quality.score}% · ${d.product.privacy}`,
        wide: true,
        body: `
          <div class="grid cols-2">
            <div><div class="panel-sub mb-1">QUALITY</div>
              ${Object.entries(d.product.quality).filter(([k]) => k !== 'score').map(([k, v]) => `<div class="metric-row"><span>${esc(k)}</span><strong>${v}%</strong></div>`).join('')}
            </div>
            <div><div class="panel-sub mb-1">PROVENANCE</div><div class="code" style="word-break:break-all">${esc(d.product.content_hash)}</div><div class="help mt-1">anchor ${esc(shortHash(d.product.anchor))} · ${d.product.schema.length} fields</div></div>
          </div>
          <div class="table-wrap"><table><thead><tr>${cols.map((c) => `<th>${esc(c)}</th>`).join('')}</tr></thead><tbody>
            ${rows.map((row) => `<tr>${cols.map((c) => `<td class="mono small">${esc(row[c])}</td>`).join('')}</tr>`).join('')}
          </tbody></table></div>
        `,
        foot: `<button class="btn btn-ghost" data-close>Close</button>`,
      });
    } catch (err) { toast('Preview failed', err.message, 'error'); }
  }

  function purchaseModal(id, products) {
    const product = products.find((p) => p.id === id);
    openModal({
      title: 'License this dataset',
      sub: `${esc(product?.title || id)} · signed, metered access`,
      body: `<div class="form-stack">
        <div class="field"><label>Buyer</label><select id="buy-from">${walletOptions(state.user)}</select></div>
        <div class="field"><label>Licence tier</label><select id="buy-tier">
          <option value="single">Single · ${price(product?.price || 0)} · 25 queries</option>
          <option value="team">Team · ${price((product?.price || 0) * 3)} · 250 queries</option>
          <option value="enterprise">Enterprise · ${price((product?.price || 0) * 10)} · unlimited</option>
        </select></div>
        <div class="help">Revenue split: publisher 90% · platform 5% · curator pool 5%. Settlement is on-chain.</div>
      </div>`,
      foot: `<button class="btn btn-ghost" data-close>Cancel</button><button class="btn btn-primary" id="buy-submit">Sign & purchase</button>`,
    });
    $('#buy-submit').addEventListener('click', async () => {
      try {
        const res = await api(`/api/data/${encodeURIComponent(id)}/purchase`, { method: 'POST', body: { from: $('#buy-from').value, tier: $('#buy-tier').value } });
        toast('Dataset licensed', `${res.license.id} · ${num(res.price)} W4T · ${res.license.uses_left} queries`, 'success');
        closeModal(); renderData();
      } catch (err) { toast('Purchase failed', err.message, 'error'); }
    });
  }

  function queryModal(id, licenses) {
    const mine = licenses.filter((l) => l.product === id && !l.revoked);
    if (!mine.length) { toast('No licence', 'Purchase a licence before querying this dataset.', 'error'); return; }
    openModal({
      title: 'Metered data query',
      sub: `${esc(id)} · each query decrements the signed licence quota and writes an audit hash`,
      wide: true,
      body: `<div class="form-stack">
        <div class="field-row"><div class="field"><label>Licence</label><select id="query-license">${mine.map((l) => `<option value="${esc(l.id)}">${esc(l.id)} · ${esc(l.tier)} · ${l.uses_left} left</option>`).join('')}</select></div><div class="field"><label>Rows</label><input id="query-limit" type="number" value="5" min="1" max="50"></div></div>
        <button class="btn btn-primary" id="query-submit">${icon('search', 14)} Execute query</button>
        <div id="query-out"></div>
      </div>`,
      foot: `<button class="btn btn-ghost" data-close>Close</button>`,
    });
    $('#query-submit').addEventListener('click', async () => {
      const out = $('#query-out');
      out.innerHTML = '<span class="spinner" style="width:13px;height:13px"></span> querying…';
      try {
        const d = await api(`/api/data/${encodeURIComponent(id)}/query`, { method: 'POST', body: { from: state.user, license: $('#query-license').value, limit: Number($('#query-limit').value) } });
        const cols = d.rows.length ? Object.keys(d.rows[0]) : [];
        out.innerHTML = `<div class="inline mb-1">${pill('audit ' + d.audit.id, 'green')}${pill(d.license.uses_left + ' queries left', 'cyan')}${pill('hash ' + shortHash(d.audit.hash), 'violet')}</div>
          <div class="table-wrap"><table><thead><tr>${cols.map((c) => `<th>${esc(c)}</th>`).join('')}</tr></thead><tbody>
          ${d.rows.map((row) => `<tr>${cols.map((c) => `<td class="mono small">${esc(row[c])}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
        toast('Query complete', `${d.rows.length} rows · ${d.license.uses_left} queries remaining`, 'success');
        setTimeout(() => renderData(), 1200);
      } catch (err) { out.innerHTML = `<span class="red">${esc(err.message)}</span>`; }
    });
  }

  function publishModal() {
    openModal({
      title: 'Publish a data product',
      sub: 'Rows are validated, quality-scored, hashed and anchored before listing.',
      wide: true,
      body: `<div class="form-stack">
        <div class="field-row"><div class="field"><label>Publisher</label><select id="pub-from">${walletOptions(state.user)}</select></div><div class="field"><label>Domain</label><select id="pub-domain"><option>network</option><option>consensus</option><option>agents</option><option>markets</option><option>research</option></select></div></div>
        <div class="field"><label>Title</label><input id="pub-title" placeholder="Dataset title"></div>
        <div class="field"><label>Description</label><textarea id="pub-desc" placeholder="What does this dataset contain?"></textarea></div>
        <div class="field-row"><div class="field"><label>Price (W4T)</label><input id="pub-price" type="number" value="9"></div><div class="field"><label>Privacy</label><select id="pub-privacy"><option>public</option><option selected>licensed</option><option>private</option></select></div></div>
        <div class="field"><label>Rows (JSON array)</label><textarea id="pub-rows" style="min-height:150px">[{"ts":1767225600000,"value":42,"region":"eu-west"},{"ts":1767225660000,"value":51,"region":"ap-east"}]</textarea></div>
        <div class="field"><label>Schema (JSON array, optional)</label><textarea id="pub-schema" style="min-height:70px">[{"name":"ts","type":"number"},{"name":"value","type":"number"},{"name":"region","type":"string"}]</textarea></div>
      </div>`,
      foot: `<button class="btn btn-ghost" data-close>Cancel</button><button class="btn btn-primary" id="pub-submit">Publish & anchor</button>`,
    });
    $('#pub-submit').addEventListener('click', async () => {
      try {
        const rows = JSON.parse($('#pub-rows').value);
        let schema = [];
        try { schema = JSON.parse($('#pub-schema').value || '[]'); } catch (e) { schema = []; }
        const res = await api('/api/data/publish', { method: 'POST', body: {
          from: $('#pub-from').value, title: $('#pub-title').value, domain: $('#pub-domain').value,
          description: $('#pub-desc').value, price: Number($('#pub-price').value),
          privacy: $('#pub-privacy').value, rows, schema, tags: ['custom'],
        } });
        toast('Dataset published', `${res.product.id} · quality ${res.product.quality.score}%`, 'success');
        closeModal(); renderData();
      } catch (err) { toast('Publish failed', err.message, 'error'); }
    });
  }

  // ================================================================== QUALITY
  async function renderQuality(useCache = false) {
    const report = useCache && state.quality ? state.quality : await api('/api/quality');
    state.quality = report;
    const audit = report.audit || {};
    const checks = report.checks || [];
    const groups = {};
    checks.forEach((c) => { (groups[c.group] = groups[c.group] || []).push(c); });
    const groupNames = { 'unit-invariants': 'Cryptographic invariants', 'protocol-simulation': 'Protocol & network simulation', 'chain-integrity': 'Blockchain integrity', 'market-invariants': 'Market & AMM invariants', 'data-governance': 'Data governance', 'agent-policy': 'AI agent policy', performance: 'Performance budget' };
    view.innerHTML = `
      ${pageHead('CLOSED-LOOP VERIFICATION', 'Quality Loop',
        'Every module is verified by deterministic invariants, replay validation and a full pytest suite — the score is computed, not declared.',
        `<button class="btn btn-primary btn-sm" id="run-tests">${icon('play', 14)} Run pytest suite</button>${pill(report.status.toUpperCase(), report.score === 100 ? 'green' : 'amber')}`)}

      <section class="panel">
        <div class="panel-body">
          <div class="score-hero">
            <div class="score-ring">${svgRing(report.score, 200, 13)}<div class="center" style="position:absolute;inset:0;display:grid;place-items:center"><div><div class="score-big">${report.score}</div><div class="score-label">WEIGHTED SCORE</div></div></div></div>
            <div>
              <div class="inline mb-2">${pill(report.summary.passed + '/' + report.summary.total + ' invariants passed', 'green')}${pill(report.summary.duration_ms + ' ms', 'cyan')}${report.pytest ? pill('pytest ' + report.pytest.passed + ' passed', report.pytest.ok ? 'green' : 'red') : pill('pytest not run', 'amber')}</div>
              <div class="gate-grid">
                ${report.gates.map((g) => `<div class="gate"><div class="gate-top"><span>${esc(g.name)}</span><b class="${g.status === 'pass' ? 'green' : 'red'}">${g.status.toUpperCase()}</b></div>${progress(g.status === 'pass' ? 100 : 0, g.status === 'pass' ? 'green' : 'red')}<div class="gate-meta">weight ${g.weight} · ${g.passed}/${g.total} checks · ${g.ms} ms</div></div>`).join('')}
              </div>
              <div class="metric-row mt-2"><span>Chain blocks validated</span><strong>${report.summary.chain_blocks}</strong></div>
              <div class="metric-row"><span>Simulation runs in memory</span><strong>${report.summary.sim_runs}</strong></div>
            </div>
          </div>
        </div>
      </section>

      <div class="grid cols-3 mt-2">
        <section class="panel span-2">
          <div class="panel-head"><div><div class="panel-title">${icon('check', 15)} Invariant checks</div><div class="panel-sub">Recomputed live against the running platform</div></div>${pill('deterministic', 'cyan')}</div>
          <div class="panel-body">
            ${Object.entries(groups).map(([group, list]) => `<div class="check-group"><div class="panel-sub mb-1">${esc(groupNames[group] || group)}</div>
              ${list.map((c) => `<div class="check-row"><span>${pill(c.status === 'pass' ? 'PASS' : 'FAIL', c.status === 'pass' ? 'green' : 'red')}</span><div><div>${esc(c.name)}</div><div class="check-detail">${esc(c.detail)}</div></div><span class="check-ms mono small dim">${c.ms} ms</span><span class="mono small dim">${esc(c.id)}</span></div>`).join('')}
            </div>`).join('')}
          </div>
        </section>

        <div class="flex col gap-2">
          <section class="panel">
            <div class="panel-head"><div><div class="panel-title">${icon('play', 15)} Full test suite</div><div class="panel-sub">pytest · API, chain, market, agents</div></div></div>
            <div class="panel-body">
              ${report.pytest ? `
                <div class="inline mb-1">${pill(report.pytest.passed + ' passed', 'green')}${report.pytest.failed ? pill(report.pytest.failed + ' failed', 'red') : ''}${pill(report.pytest.duration_ms + ' ms', 'cyan')}</div>
                <pre class="output">${esc((report.pytest.output || '').slice(-2600))}</pre>` : `<div class="empty-state"><b>Suite not executed in this session</b>Run pytest to attach the full regression evidence.</div>`}
            </div>
          </section>
          <section class="panel">
            <div class="panel-head"><div><div class="panel-title">${icon('lab', 15)} Repository audit</div><div class="panel-sub">${esc(audit.project || 'workspace')} · ${esc(audit.version || '')}</div></div></div>
            <div class="panel-body">
              <div class="portfolio-grid">
                <div class="portfolio-cell"><small>C++ sources</small><b>${num(audit.metrics?.cpp_sources, 0)}</b></div>
                <div class="portfolio-cell"><small>Headers</small><b>${num(audit.metrics?.headers, 0)}</b></div>
                <div class="portfolio-cell"><small>NED samples</small><b>${num(audit.metrics?.ned_samples, 0)}</b></div>
                <div class="portfolio-cell"><small>TODO markers</small><b>${num(audit.metrics?.todo_markers, 0)}</b></div>
              </div>
              <div class="help mt-2">git ${esc(audit.git_head || '—')} · ${audit.metrics?.test_files || 0} C++ regression files</div>
            </div>
          </section>
        </div>
      </div>

      <section class="panel mt-2">
        <div class="panel-head"><div><div class="panel-title">${icon('search', 15)} Defect & gap findings</div><div class="panel-sub">Full repository inspection with remediation</div></div>${pill(audit.severity_counts?.resolved + ' resolved', 'green')}</div>
        <div class="panel-body">
          ${(audit.findings || []).map((f) => `<div class="finding ${esc(f.severity)}"><div class="inline between"><h4>${esc(f.id)} · ${esc(f.title)}</h4>${pill(f.severity, f.severity === 'high' ? 'red' : f.severity === 'medium' ? 'amber' : f.severity === 'resolved' ? 'green' : 'cyan')}</div>
            <p>${esc(f.detail)}</p><div class="fix">→ ${esc(f.remediation)}</div></div>`).join('')}
        </div>
      </section>

      <div class="grid cols-4 mt-2 stagger">
        ${archCard('Simulation kernel', 'Discrete-event engine with seeded determinism, latency, bandwidth, loss, node processing and quorum finality.')}
        ${archCard('Spatial layer', 'Pseudo-3D topology projection, orbit controls, animated packet flow and OMNeT++ NED import.')}
        ${archCard('Trust layer', 'PoA chain with signed txs, Merkle roots, state-root replay, validator quorum and asset anchors.')}
        ${archCard('Economy layer', 'CLOB + AMM exchange, digital asset royalties, licensed data marketplace with metered queries.')}
      </div>
    `;

    $('#run-tests').addEventListener('click', async (e) => {
      const btn = e.currentTarget;
      btn.disabled = true;
      btn.innerHTML = '<span class="spinner" style="width:13px;height:13px"></span> Running pytest…';
      try {
        const res = await api('/api/quality/run-tests', { method: 'POST' });
        state.quality = res.quality;
        toast(res.result.ok ? 'Test suite passed' : 'Test suite failed', `${res.result.passed} passed · ${res.result.failed} failed · ${res.result.duration_ms} ms`, res.result.ok ? 'success' : 'error');
        renderQuality(true);
      } catch (err) {
        toast('Test suite failed to execute', err.message, 'error');
        btn.disabled = false;
        btn.innerHTML = `${icon('play', 14)} Run pytest suite`;
      }
    });
  }

  function archCard(title, text) {
    return `<div class="panel panel-pad fade-up"><div class="panel-title">${icon('cube', 15)} ${esc(title)}</div><p class="panel-sub mt-1">${esc(text)}</p></div>`;
  }

  // ================================================================== ROUTES & BOOT
  const ROUTES = {
    overview: renderOverview,
    lab: renderLab,
    agents: renderAgents,
    chain: renderChain,
    assets: renderAssets,
    exchange: renderExchange,
    data: renderData,
    quality: renderQuality,
  };

  function startClock() {
    const tick = () => {
      const el = $('#clock');
      if (el) el.textContent = new Date().toISOString().slice(11, 19) + ' UTC';
    };
    tick();
    setInterval(tick, 1000);
  }

  function bindChrome() {
    $('#wallet-chip').addEventListener('click', () => {
      const idx = USER_CYCLE.indexOf(state.user);
      state.user = USER_CYCLE[(idx + 1) % USER_CYCLE.length];
      updateWalletChip();
      toast('Active wallet switched', `${state.user} · ${shortAddr(userAddress(state.user))}`, 'success');
      navigate();
    });
    $('#quick-run').addEventListener('click', () => {
      location.hash = '#/lab';
      setTimeout(() => { const btn = $('#run-sim'); if (btn) btn.click(); }, 500);
    });
    window.addEventListener('hashchange', navigate);
    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') { closeModal(); return; }
      if (['INPUT', 'TEXTAREA', 'SELECT'].includes(document.activeElement?.tagName)) return;
      const map = { '1': 'overview', '2': 'lab', '3': 'agents', '4': 'chain', '5': 'assets', '6': 'exchange', '7': 'data', '8': 'quality' };
      if (map[e.key]) location.hash = '#/' + map[e.key];
    });
    startClock();
  }

  async function boot() {
    buildNav();
    bindChrome();
    try {
      await loadWallets();
      updateWalletChip();
      const q = await api('/api/quality');
      const chip = $('#quality-chip');
      if (chip) chip.innerHTML = `<span class="dot"></span><span>QUALITY ${q.score}</span>`;
      if (q.score < 100) chip.classList.add('warn');
    } catch (err) {
      console.warn(err);
    }
    if (!location.hash) location.hash = '#/overview';
    await navigate();
  }

  boot();
})();
