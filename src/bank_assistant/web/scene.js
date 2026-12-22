// The landing scene: dusk on the Bosphorus, drawn with fine lines like the
// engraving on a banknote, framed by a flowering Judas tree (erguvan).
// Everything is drawn in code. The sky, hills and tree are drawn once; only
// the water and a few falling petals move, and nothing moves when the
// visitor prefers reduced motion.

function startScene(canvas) {
  const still = matchMedia("(prefers-reduced-motion: reduce)");
  const ctx = canvas.getContext("2d");
  let W = 0, H = 0, horizon = 0, sun = null, backdrop = null, petals = [], frame = 0, last = 0, seed = 1;

  const rnd = () => { seed = (seed * 16807) % 2147483647; return seed / 2147483647; };
  const between = (a, b) => a + (b - a) * rnd();

  function layer(draw) {
    const c = document.createElement("canvas");
    c.width = canvas.width; c.height = canvas.height;
    const g = c.getContext("2d");
    g.setTransform(ctx.getTransform());
    draw(g);
    return c;
  }

  function sky(g) {
    const grad = g.createLinearGradient(0, 0, 0, horizon);
    grad.addColorStop(0, "#1b0718");
    grad.addColorStop(0.45, "#471238");
    grad.addColorStop(0.8, "#97305f");
    grad.addColorStop(1, "#e0846f");
    g.fillStyle = grad;
    g.fillRect(0, 0, W, horizon);

    const glow = g.createRadialGradient(sun.x, sun.y, 0, sun.x, sun.y, sun.r * 4.2);
    glow.addColorStop(0, "rgba(255,196,150,.55)");
    glow.addColorStop(1, "rgba(255,150,140,0)");
    g.fillStyle = glow;
    g.fillRect(0, 0, W, horizon);

    // The sun is a stack of engraved lines, closer together toward the top.
    g.save();
    g.beginPath(); g.rect(0, 0, W, horizon); g.clip();
    g.beginPath(); g.arc(sun.x, sun.y, sun.r, 0, 7); g.clip();
    g.fillStyle = "#ffd3a3"; g.fillRect(sun.x - sun.r, sun.y - sun.r, sun.r * 2, sun.r * 2);
    g.fillStyle = "rgba(190,62,96,.55)";
    for (let i = 0, y = sun.y - sun.r * 0.35; y < sun.y + sun.r; i++, y += 9) g.fillRect(sun.x - sun.r, y, sun.r * 2, 0.8 + i * 0.35);
    g.restore();

    // Long, thin evening clouds.
    g.lineWidth = 0.8;
    for (let c = 0; c < 7; c++) {
      const cy = between(horizon * 0.3, horizon * 0.82), cx = between(0, W), w = between(120, 320);
      g.strokeStyle = `rgba(255,190,190,${between(0.12, 0.3)})`;
      for (let l = 0; l < 6; l++) {
        const ww = w * (1 - Math.abs(l - 2.5) / 4) * between(0.7, 1);
        g.beginPath(); g.moveTo(cx - ww, cy + l * 4); g.quadraticCurveTo(cx, cy + l * 4 - 5, cx + ww, cy + l * 4); g.stroke();
      }
    }
  }

  // A hill with engraved contour lines following its slope.
  function hill(g, base, height, freq, phase, fill, line) {
    const top = (x) => base - height * (0.55 + 0.3 * Math.sin(x * freq + phase) + 0.15 * Math.sin(x * freq * 2.7 + phase * 2));
    const trace = (offset) => { g.beginPath(); for (let x = 0; x <= W + 8; x += 8) g.lineTo(x, Math.min(base, top(x) + offset)); };
    trace(0); g.lineTo(W, base); g.lineTo(0, base); g.closePath(); g.fillStyle = fill; g.fill();
    g.strokeStyle = line; g.lineWidth = 0.7;
    for (let o = 0; o < height; o += 5) { trace(o); g.stroke(); }
    return top;
  }

  function mosque(g, x, y, s, color) {
    g.fillStyle = color;
    const dome = (dx, r, lift) => { g.beginPath(); g.arc(x + dx * s, y - lift * s, r * s, Math.PI, 0); g.fill(); };
    g.fillRect(x - 24 * s, y - 14 * s, 48 * s, 16 * s);
    dome(0, 16, 14); dome(-18, 8, 13); dome(18, 8, 13);
    g.fillRect(x - 0.7 * s, y - 36 * s, 1.4 * s, 8 * s);
    for (const dx of [-32, 32]) {
      g.fillRect(x + (dx - 1.4) * s, y - 46 * s, 2.8 * s, 48 * s);
      g.fillRect(x + (dx - 2.6) * s, y - 33 * s, 5.2 * s, 1.8 * s);
      g.beginPath(); g.moveTo(x + (dx - 1.8) * s, y - 46 * s); g.lineTo(x + dx * s, y - 57 * s); g.lineTo(x + (dx + 1.8) * s, y - 46 * s); g.fill();
    }
  }

  function bridge(g) {
    const x1 = W * (W < 860 ? 0.3 : 0.535), x2 = W * (W < 860 ? 1.1 : 0.96), h = Math.min(170, H * 0.22), deck = horizon - 24, top = horizon - h;
    const sag = (x) => { const t = (x - x1) / (x2 - x1) * 2 - 1; return deck - 7 - (deck - 7 - top) * t * t; };
    g.strokeStyle = "rgba(255,214,205,.8)"; g.lineWidth = 1.5;
    g.beginPath(); for (let x = x1; x <= x2; x += 4) g.lineTo(x, sag(x)); g.stroke();
    for (const [x, dir] of [[x1, -1], [x2, 1]]) { g.beginPath(); g.moveTo(x, top); g.lineTo(x + dir * W * 0.13, deck); g.stroke(); }
    g.lineWidth = 0.6;
    for (let x = x1 + 10; x < x2; x += 10) { g.beginPath(); g.moveTo(x, sag(x)); g.lineTo(x, deck); g.stroke(); }
    g.fillStyle = "#ffd9cf"; g.fillRect(x1 - W * 0.14, deck, x2 - x1 + W * 0.28, 2);
    for (const x of [x1, x2]) {
      g.fillRect(x - 5, top - 5, 3, horizon - top + 5); g.fillRect(x + 2, top - 5, 3, horizon - top + 5);
      for (let y = top; y < horizon - 10; y += h / 4) g.fillRect(x - 5, y, 10, 1.6);
    }
  }

  const PINK = ["#f7a8cb", "#ee7fb0", "#e05a98", "#ffd0e2", "#c93c80"];
  function blossom(g, x, y, r) {
    const color = PINK[Math.floor(rnd() * PINK.length)], turn = between(0, 6);
    g.fillStyle = color;
    for (let p = 0; p < 5; p++) {
      const a = turn + (p * 2 * Math.PI) / 5;
      g.beginPath(); g.ellipse(x + Math.cos(a) * r * 0.62, y + Math.sin(a) * r * 0.62, r * 0.62, r * 0.36, a, 0, 7); g.fill();
    }
    g.fillStyle = "#7d1c4c"; g.beginPath(); g.arc(x, y, r * 0.17, 0, 7); g.fill();
  }

  // Judas trees flower straight from the bark, so blossoms sit along the wood.
  function branch(g, x, y, angle, length, width, depth) {
    const spots = [];
    for (let i = 0; i < 14; i++) {
      const nx = x + Math.cos(angle) * length / 14, ny = y + Math.sin(angle) * length / 14;
      g.strokeStyle = "#1a0713"; g.lineWidth = Math.max(0.8, width * (1 - i / 18)); g.lineCap = "round";
      g.beginPath(); g.moveTo(x, y); g.lineTo(nx, ny); g.stroke();
      x = nx; y = ny; angle += between(-0.13, 0.13);
      spots.push([x, y]);
      if (depth > 0 && i > 1 && rnd() < 0.42) branch(g, x, y, angle + between(0.35, 0.95) * (rnd() < 0.5 ? -1 : 1), length * between(0.35, 0.6), width * 0.55, depth - 1);
    }
    const spread = 7 + depth * 5;
    for (const [sx, sy] of spots) for (let k = 0; k < 4; k++) blossom(g, sx + between(-spread, spread), sy + between(-spread, spread), between(3, 7.5));
  }

  function water(t) {
    const grad = ctx.createLinearGradient(0, horizon, 0, H);
    grad.addColorStop(0, "#a8436a"); grad.addColorStop(0.35, "#54183f"); grad.addColorStop(1, "#210a1c");
    ctx.fillStyle = grad; ctx.fillRect(0, horizon, W, H - horizon);
    let gap = 3;
    for (let y = horizon + 3, i = 0; y < H; y += gap, gap *= 1.07, i++) {
      const depth = (y - horizon) / (H - horizon), amp = 0.6 + depth * 5, len = 0.03 - depth * 0.019;
      const trace = (from, to) => {
        ctx.beginPath();
        for (let x = from; x <= to; x += 7) ctx.lineTo(x, y + amp * Math.sin(x * len + i * 1.9 + t * (0.5 + depth * 0.5)) * Math.cos(x * len * 0.37 - t * 0.3 + i));
        ctx.stroke();
      };
      ctx.lineWidth = 0.7 + depth * 0.5;
      ctx.strokeStyle = `rgba(255,176,190,${0.3 - depth * 0.14})`;
      trace(0, W + 7);
      const half = sun.r * (0.55 + depth * 0.9) * (0.75 + 0.25 * Math.sin(i * 2.4 + t * 1.3));
      ctx.lineWidth = 1.4 + depth * 1.2;
      ctx.strokeStyle = `rgba(255,214,170,${0.85 - depth * 0.6})`;
      trace(sun.x - half, sun.x + half);
    }
  }

  function drawPetals(t) {
    for (const p of petals) {
      const y = (p.y + t * p.fall) % (H + 40) - 20, x = p.x - t * p.drift + 22 * Math.sin(t * 0.8 + p.phase);
      ctx.save();
      ctx.translate(((x % (W + 40)) + W + 40) % (W + 40) - 20, y);
      ctx.rotate(t * p.spin + p.phase); ctx.scale(1, 0.45 + 0.4 * Math.sin(t * 1.4 + p.phase));
      ctx.fillStyle = p.color; ctx.beginPath(); ctx.ellipse(0, 0, p.r, p.r * 0.6, 0, 0, 7); ctx.fill();
      ctx.restore();
    }
  }

  function paint(t) {
    ctx.clearRect(0, 0, W, H);
    water(t);
    ctx.drawImage(backdrop, 0, 0, W, H);
    drawPetals(t);
  }

  function resize() {
    const box = canvas.getBoundingClientRect();
    if (!box.width || !box.height || (box.width === W && box.height === H)) return;
    const dpr = Math.min(devicePixelRatio || 1, 2);
    W = box.width; H = box.height;
    canvas.width = Math.round(W * dpr); canvas.height = Math.round(H * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    const narrow = W < 860;
    horizon = narrow ? Math.min(H * 0.6, 640) : H * 0.68;
    sun = { x: W * (narrow ? 0.72 : 0.6), y: horizon - (narrow ? 34 : 46), r: narrow ? 52 : Math.min(92, W * 0.066) };
    seed = 20261;
    backdrop = layer((g) => {
      sky(g);
      hill(g, horizon, H * 0.13, 0.0052, 1.1, "#6d2350", "rgba(255,170,180,.22)");
      bridge(g);
      const near = hill(g, horizon, H * 0.075, 0.0083, 4, "#35102f", "rgba(255,170,190,.2)");
      for (const [at, size] of narrow ? [[0.2, 0.8]] : [[0.27, 1.05], [0.93, 0.8]]) mosque(g, W * at, near(W * at) + 5, size, "#260a21");
      const s = narrow ? 0.62 : 1;
      branch(g, W + 10, narrow ? 70 : H * 0.1, Math.PI * 0.93, 460 * s, 11 * s, 2);
      branch(g, W + 10, narrow ? 150 : H * 0.34, Math.PI * 1.08, 250 * s, 8 * s, 1);
    });
    petals = Array.from({ length: narrow ? 12 : 26 }, () => ({
      x: between(0, W), y: between(0, H), r: between(2.5, 5), fall: between(9, 22), drift: between(4, 14),
      spin: between(-0.7, 0.7), phase: between(0, 6), color: PINK[Math.floor(rnd() * 4)],
    }));
    paint(0);
  }

  function tick(now) {
    frame = requestAnimationFrame(tick);
    if (now - last < 32) return; // about 30 frames a second is enough
    last = now;
    paint(now / 1000);
  }

  let visible = true;
  function update() {
    cancelAnimationFrame(frame);
    if (visible && !still.matches && !document.hidden) frame = requestAnimationFrame(tick);
  }
  new ResizeObserver(resize).observe(canvas);
  new IntersectionObserver(([e]) => { visible = e.isIntersecting; update(); }).observe(canvas);
  document.addEventListener("visibilitychange", update);
  still.addEventListener("change", update);
  resize();
}
