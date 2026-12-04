/* Aether chart primitives — dependency-free canvas rendering. */
(function () {
  const registry = [];

  function reset() {
    registry.length = 0;
  }

  function register(fn) {
    registry.push(fn);
    try { fn(); } catch (err) { console.error('chart', err); }
  }

  window.addEventListener('resize', () => {
    for (const fn of registry) {
      try { fn(); } catch (err) { /* ignore resize race */ }
    }
  });

  function setup(canvas, fixedHeight) {
    if (!canvas) return null;
    const dpr = window.devicePixelRatio || 1;
    const width = Math.max(120, canvas.clientWidth || canvas.parentElement?.clientWidth || 600);
    const cssHeight = fixedHeight || canvas.clientHeight || 190;
    canvas.width = Math.round(width * dpr);
    canvas.height = Math.round(cssHeight * dpr);
    const ctx = canvas.getContext('2d');
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, width, cssHeight);
    return { ctx, width, height: cssHeight };
  }

  function niceMax(value) {
    if (!isFinite(value) || value <= 0) return 1;
    const exp = Math.floor(Math.log10(value));
    const base = Math.pow(10, exp);
    const normalized = value / base;
    const step = normalized <= 1 ? 1 : normalized <= 2 ? 2 : normalized <= 5 ? 5 : 10;
    return step * base;
  }

  function fmt(value) {
    if (value === null || value === undefined || isNaN(value)) return '—';
    const abs = Math.abs(value);
    if (abs >= 1e9) return (value / 1e9).toFixed(2) + 'B';
    if (abs >= 1e6) return (value / 1e6).toFixed(2) + 'M';
    if (abs >= 1e3) return (value / 1e3).toFixed(1) + 'k';
    if (abs >= 100) return value.toFixed(0);
    if (abs >= 10) return value.toFixed(1);
    if (abs >= 1) return value.toFixed(2);
    return value.toFixed(3);
  }

  function empty(ctx, width, height, message) {
    ctx.save();
    ctx.fillStyle = 'rgba(139,155,184,.55)';
    ctx.font = '11px "JetBrains Mono", monospace';
    ctx.textAlign = 'center';
    ctx.fillText(message || 'NO DATA', width / 2, height / 2);
    ctx.restore();
  }

  function drawGrid(ctx, pad, width, height, ticks = 4) {
    ctx.save();
    ctx.strokeStyle = 'rgba(122,160,255,.08)';
    ctx.lineWidth = 1;
    ctx.setLineDash([2, 5]);
    for (let i = 0; i <= ticks; i++) {
      const y = pad.t + ((height - pad.t - pad.b) * i) / ticks;
      ctx.beginPath();
      ctx.moveTo(pad.l, y);
      ctx.lineTo(width - pad.r, y);
      ctx.stroke();
    }
    ctx.setLineDash([]);
    ctx.restore();
  }

  function line(canvas, series, options = {}) {
    register(() => {
      const env = setup(canvas, options.height);
      if (!env) return;
      const { ctx, width, height } = env;
      const data = (series || []).map((p) => (typeof p === 'number' ? p : p.value)).filter((v) => v !== null && !isNaN(v));
      if (!data.length) { empty(ctx, width, height, 'AWAITING TELEMETRY'); return; }
      const pad = { l: 42, r: 12, t: 14, b: 24 };
      const minRaw = options.min !== undefined ? options.min : Math.min(...data);
      const maxRaw = options.max !== undefined ? options.max : Math.max(...data);
      const span = maxRaw - minRaw || 1;
      const min = options.min !== undefined ? options.min : minRaw - span * 0.12;
      const max = options.max !== undefined ? options.max : maxRaw + span * 0.12;
      const x = (i) => pad.l + (i / Math.max(1, data.length - 1)) * (width - pad.l - pad.r);
      const y = (v) => pad.t + (1 - (v - min) / (max - min || 1)) * (height - pad.t - pad.b);
      drawGrid(ctx, pad, width, height);
      ctx.save();
      ctx.fillStyle = 'rgba(139,155,184,.55)';
      ctx.font = '9px "JetBrains Mono", monospace';
      ctx.textAlign = 'right';
      for (let i = 0; i <= 4; i++) {
        const value = max - ((max - min) * i) / 4;
        ctx.fillText(fmt(value), pad.l - 8, pad.t + ((height - pad.t - pad.b) * i) / 4 + 3);
      }
      ctx.restore();
      const color = options.color || '#38e8ff';
      const gradient = ctx.createLinearGradient(0, pad.t, 0, height - pad.b);
      gradient.addColorStop(0, options.fill || 'rgba(56,232,255,.22)');
      gradient.addColorStop(1, 'rgba(56,232,255,0)');
      ctx.beginPath();
      data.forEach((v, i) => (i ? ctx.lineTo(x(i), y(v)) : ctx.moveTo(x(0), y(v))));
      if (options.area !== false) {
        ctx.lineTo(x(data.length - 1), height - pad.b);
        ctx.lineTo(x(0), height - pad.b);
        ctx.closePath();
        ctx.fillStyle = gradient;
        ctx.fill();
      }
      ctx.beginPath();
      data.forEach((v, i) => (i ? ctx.lineTo(x(i), y(v)) : ctx.moveTo(x(0), y(v))));
      ctx.strokeStyle = color;
      ctx.lineWidth = 1.8;
      ctx.shadowColor = color;
      ctx.shadowBlur = 9;
      ctx.stroke();
      ctx.shadowBlur = 0;
      const lastX = x(data.length - 1);
      const lastY = y(data[data.length - 1]);
      ctx.beginPath();
      ctx.arc(lastX, lastY, 3.2, 0, Math.PI * 2);
      ctx.fillStyle = color;
      ctx.fill();
      if (options.labels && options.labels.length) {
        ctx.fillStyle = 'rgba(91,106,134,.8)';
        ctx.font = '8px "JetBrains Mono", monospace';
        ctx.textAlign = 'left';
        ctx.fillText(options.labels[0], pad.l, height - 7);
        ctx.textAlign = 'right';
        ctx.fillText(options.labels[options.labels.length - 1], width - pad.r, height - 7);
      }
    });
  }

  function bars(canvas, values, labels, options = {}) {
    register(() => {
      const env = setup(canvas, options.height);
      if (!env) return;
      const { ctx, width, height } = env;
      const data = values || [];
      if (!data.length || Math.max(...data) <= 0) { empty(ctx, width, height, 'NO DISTRIBUTION DATA'); return; }
      const pad = { l: 36, r: 10, t: 14, b: 26 };
      const max = niceMax(Math.max(...data));
      drawGrid(ctx, pad, width, height);
      const innerW = width - pad.l - pad.r;
      const innerH = height - pad.t - pad.b;
      const slot = innerW / data.length;
      const gap = Math.min(12, slot * 0.28);
      const color = options.color || '#38e8ff';
      data.forEach((v, i) => {
        const h = Math.max(1, (v / max) * innerH);
        const x = pad.l + i * slot + gap / 2;
        const y = pad.t + innerH - h;
        const w = Math.max(2, slot - gap);
        const grad = ctx.createLinearGradient(0, y, 0, y + h);
        grad.addColorStop(0, options.gradientTop || color);
        grad.addColorStop(1, options.gradientBottom || 'rgba(56,232,255,.06)');
        ctx.fillStyle = grad;
        ctx.beginPath();
        if (ctx.roundRect) ctx.roundRect(x, y, w, h, Math.min(4, w / 2));
        else ctx.rect(x, y, w, h);
        ctx.fill();
        if (labels && labels[i]) {
          ctx.save();
          ctx.fillStyle = 'rgba(139,155,184,.7)';
          ctx.font = '8px "JetBrains Mono", monospace';
          ctx.textAlign = 'center';
          ctx.fillText(labels[i], x + w / 2, height - 9);
          ctx.restore();
        }
      });
      ctx.fillStyle = 'rgba(139,155,184,.6)';
      ctx.font = '9px "JetBrains Mono", monospace';
      ctx.textAlign = 'right';
      ctx.fillText(fmt(max), pad.l - 6, pad.t + 3);
    });
  }

  function candles(canvas, data, options = {}) {
    register(() => {
      const env = setup(canvas, options.height);
      if (!env) return;
      const { ctx, width, height } = env;
      const candles = data || [];
      if (!candles.length) { empty(ctx, width, height, 'NO TRADES YET'); return; }
      const pad = { l: 46, r: 12, t: 14, b: 24 };
      const lows = candles.map((c) => c.l);
      const highs = candles.map((c) => c.h);
      let min = Math.min(...lows);
      let max = Math.max(...highs);
      const span = max - min || max * 0.01 || 1;
      min -= span * 0.15;
      max += span * 0.15;
      const innerW = width - pad.l - pad.r;
      const innerH = height - pad.t - pad.b;
      const slot = innerW / candles.length;
      const bodyW = Math.max(2, Math.min(14, slot * 0.58));
      drawGrid(ctx, pad, width, height);
      const y = (v) => pad.t + (1 - (v - min) / (max - min || 1)) * innerH;
      candles.forEach((c, i) => {
        const cx = pad.l + slot * i + slot / 2;
        const up = c.c >= c.o;
        const color = up ? '#3ddc97' : '#ff5c7a';
        ctx.strokeStyle = color;
        ctx.fillStyle = color;
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.moveTo(cx, y(c.h));
        ctx.lineTo(cx, y(c.l));
        ctx.stroke();
        const top = y(Math.max(c.o, c.c));
        const bottom = y(Math.min(c.o, c.c));
        ctx.globalAlpha = 0.9;
        ctx.fillRect(cx - bodyW / 2, top, bodyW, Math.max(1.5, bottom - top));
        ctx.globalAlpha = 1;
      });
      ctx.fillStyle = 'rgba(139,155,184,.55)';
      ctx.font = '9px "JetBrains Mono", monospace';
      ctx.textAlign = 'right';
      for (let i = 0; i <= 4; i++) {
        const value = max - ((max - min) * i) / 4;
        ctx.fillText(fmt(value), pad.l - 7, pad.t + (innerH * i) / 4 + 3);
      }
      const last = candles[candles.length - 1];
      const ly = y(last.c);
      ctx.setLineDash([3, 4]);
      ctx.strokeStyle = 'rgba(56,232,255,.35)';
      ctx.beginPath();
      ctx.moveTo(pad.l, ly);
      ctx.lineTo(width - pad.r, ly);
      ctx.stroke();
      ctx.setLineDash([]);
    });
  }

  function spark(canvas, values, options = {}) {
    register(() => {
      const env = setup(canvas, options.height || 48);
      if (!env) return;
      const { ctx, width, height } = env;
      const data = (values || []).filter((v) => v !== null && !isNaN(v));
      if (data.length < 2) return;
      const min = Math.min(...data);
      const max = Math.max(...data);
      const pad = { l: 2, r: 2, t: 4, b: 4 };
      const x = (i) => pad.l + (i / (data.length - 1)) * (width - pad.l - pad.r);
      const y = (v) => pad.t + (1 - (v - min) / (max - min || 1)) * (height - pad.t - pad.b);
      const color = options.color || '#38e8ff';
      ctx.beginPath();
      data.forEach((v, i) => (i ? ctx.lineTo(x(i), y(v)) : ctx.moveTo(x(0), y(v))));
      ctx.strokeStyle = color;
      ctx.lineWidth = 1.6;
      ctx.stroke();
      ctx.lineTo(x(data.length - 1), height);
      ctx.lineTo(x(0), height);
      ctx.closePath();
      ctx.fillStyle = options.fill || 'rgba(56,232,255,.09)';
      ctx.fill();
    });
  }

  function donut(canvas, segments, options = {}) {
    register(() => {
      const env = setup(canvas, options.height);
      if (!env) return;
      const { ctx, width, height } = env;
      const data = (segments || []).filter((s) => s.value > 0);
      const total = data.reduce((sum, s) => sum + s.value, 0);
      if (!total) { empty(ctx, width, height, 'NO DATA'); return; }
      const cx = width / 2;
      const cy = height / 2;
      const radius = Math.min(width, height) / 2 - 10;
      let angle = -Math.PI / 2;
      ctx.lineWidth = Math.max(10, radius * 0.28);
      data.forEach((seg) => {
        const sweep = (seg.value / total) * Math.PI * 2;
        ctx.beginPath();
        ctx.arc(cx, cy, radius, angle + 0.02, angle + sweep - 0.02);
        ctx.strokeStyle = seg.color || '#38e8ff';
        ctx.lineCap = 'round';
        ctx.stroke();
        angle += sweep;
      });
      if (options.centerLabel) {
        ctx.fillStyle = '#e8eefc';
        ctx.font = '600 18px "JetBrains Mono", monospace';
        ctx.textAlign = 'center';
        ctx.fillText(options.centerLabel, cx, cy + 4);
        ctx.fillStyle = 'rgba(139,155,184,.7)';
        ctx.font = '8px "JetBrains Mono", monospace';
        ctx.fillText(options.centerSub || '', cx, cy + 19);
      }
    });
  }

  window.Charts = { line, bars, candles, spark, donut, reset, register, fmt };
})();
