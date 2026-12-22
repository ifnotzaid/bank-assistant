// The landing scene: dusk on the Bosphorus, drawn with fine lines like the
// engraving on a banknote, framed by a flowering Judas tree (erguvan).
// Everything is drawn in code. The sky, hills and tree are drawn once and
// reused; the water, ferry, gulls and petals are drawn on every frame. The
// pointer blows petals about, shakes the tree and leaves rings on the water.
// Nothing moves when motion is switched off (motion.js).

function startScene(canvas) {
  const still = calm; // from motion.js
  const ctx = canvas.getContext("2d");
  let W = 0, H = 0, horizon = 0, sun = null, backdrop = null, tree = null, frame = 0, last = 0, clock = 0, seed = 1;
  let petals = [], ripples = [], blossoms = [], lamps = [], lean = 0;
  const wind = { x: -999, y: -999, vx: 0, vy: 0 }; // where the pointer is and how fast it moves
  const PAD = 30; // the tree layer is larger than the canvas, so swaying never shows its edge

  const rnd = () => { seed = (seed * 16807) % 2147483647; return seed / 2147483647; };
  const between = (a, b) => a + (b - a) * rnd();

  function layer(draw, pad = 0) {
    const c = document.createElement("canvas"), dpr = canvas.width / W;
    c.width = Math.round((W + 2 * pad) * dpr); c.height = Math.round((H + 2 * pad) * dpr);
    const g = c.getContext("2d");
    g.setTransform(dpr, 0, 0, dpr, pad * dpr, pad * dpr);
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
    lamps = [];
    for (let x = x1 - W * 0.12; x < x2 + W * 0.13; x += 26) lamps.push([x, deck - 2]);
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
    blossoms.push(...spots);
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

  /* ---------- Things that move ---------- */

  // A city ferry, crossing slowly with its cabin lights on.
  function ferry(t) {
    const s = W < 860 ? 0.75 : 1, span = W + 260, x = W + 60 - ((t * 13 + W * 0.42) % span), y = horizon + 17 + Math.sin(t * 0.9) * 0.8;
    ctx.save();
    ctx.translate(x, y); ctx.scale(s, s); ctx.rotate(Math.sin(t * 0.7) * 0.006);
    ctx.strokeStyle = "rgba(255,206,196,.4)"; ctx.lineWidth = 1;
    for (let w = 0; w < 3; w++) { ctx.beginPath(); ctx.moveTo(44, 2 + w * 2); ctx.quadraticCurveTo(80, 2 + w * 3, 112 + w * 16, 3 + w * 5 + Math.sin(t * 2 + w)); ctx.stroke(); }
    ctx.fillStyle = "#1d0818";
    ctx.beginPath(); ctx.moveTo(-50, -7); ctx.lineTo(47, -7); ctx.lineTo(43, 4); ctx.lineTo(-40, 4); ctx.closePath(); ctx.fill();
    ctx.fillStyle = "#f3d7d3"; ctx.fillRect(-36, -14, 74, 7); ctx.fillRect(-26, -21, 54, 6);
    ctx.fillStyle = "#1d0818"; ctx.fillRect(4, -33, 8, 12);
    ctx.fillStyle = "#e05a98"; ctx.fillRect(4, -30, 8, 3);
    for (let k = 0; k < 9; k++) {
      ctx.fillStyle = `rgba(255,196,96,${0.8 + 0.2 * Math.sin(t * 1.7 + k * 2)})`;
      ctx.fillRect(-32 + k * 7.6, -12.5, 4, 3.4);
      if (k < 6) ctx.fillRect(-22 + k * 8, -19.5, 4, 3);
    }
    for (let k = 0; k < 4; k++) { // smoke
      const a = (t * 0.35 + k / 4) % 1;
      ctx.fillStyle = `rgba(255,214,214,${0.22 * (1 - a)})`;
      ctx.beginPath(); ctx.arc(8 + a * 34, -35 - a * 17, 2 + a * 6, 0, 7); ctx.fill();
    }
    ctx.restore();
  }

  function gulls(t) {
    ctx.strokeStyle = "rgba(255,226,224,.8)"; ctx.lineWidth = 1.4; ctx.lineCap = "round";
    for (let k = 0; k < 4; k++) {
      const x = ((t * (21 + k * 1.5) + W * (0.44 + k * 0.035)) % (W * 1.5)) - 40, y = horizon * (0.57 + k * 0.035) + Math.sin(t * 0.5 + k) * 12;
      const glide = Math.max(0, Math.sin(t * 0.6 + k * 1.3)), flap = Math.sin(t * 7 + k * 2) * 4 * glide, w = 8 - k * 0.8;
      ctx.beginPath(); ctx.moveTo(x - w, y - 2 - flap); ctx.quadraticCurveTo(x - w * 0.4, y - 4 - flap * 0.4, x, y); ctx.quadraticCurveTo(x + w * 0.4, y - 4 - flap * 0.4, x + w, y - 2 - flap); ctx.stroke();
    }
  }

  function bridgeLamps(t) {
    lamps.forEach(([x, y], k) => {
      ctx.fillStyle = `rgba(255,222,160,${0.55 + 0.45 * Math.sin(t * 1.6 + k * 2.3)})`;
      ctx.beginPath(); ctx.arc(x, y, 1.7, 0, 7); ctx.fill();
    });
  }

  function ripple(x, y, size) {
    if (y < horizon + 4) return;
    if (ripples.length > 30) ripples.shift();
    ripples.push({ x, y, size: size * (0.5 + (y - horizon) / (H - horizon)), age: 0 });
  }

  function drawRipples(dt) {
    ripples = ripples.filter((r) => (r.age += dt) < 1.8);
    for (const r of ripples) for (const lag of [0, 0.3]) {
      const a = (r.age - lag) / 1.5;
      if (a <= 0 || a >= 1) continue;
      const grow = r.size * (1 - (1 - a) * (1 - a));
      ctx.strokeStyle = `rgba(255,220,214,${0.6 * (1 - a)})`; ctx.lineWidth = 1.2;
      ctx.beginPath(); ctx.ellipse(r.x, r.y, grow, grow * 0.26, 0, 0, 7); ctx.stroke();
    }
  }

  const newPetal = (x, y, loose = false) => ({
    x, y, loose, vx: 0, vy: 0, r: between(2.5, 5), fall: between(12, 26), drift: between(4, 14), turn: between(0, 6),
    spin: between(-0.7, 0.7), phase: between(0, 6), land: between(horizon + 14, H * 0.93), color: PINK[Math.floor(rnd() * 4)],
  });

  // Petals drift down, get pushed by the pointer, and leave a ring where they
  // touch the water.
  function movePetals(t, dt) {
    petals = petals.filter((p) => {
      const near = 1 - Math.hypot(p.x - wind.x, p.y - wind.y) / 150;
      p.vx += (-p.drift + 17 * Math.cos(t * 0.8 + p.phase) - p.vx) * dt * 1.6;
      p.vy += (p.fall - p.vy) * dt * 1.6;
      if (near > 0) { p.vx += wind.vx * near * dt * 5; p.vy += wind.vy * near * dt * 5; }
      p.x += p.vx * dt; p.y += p.vy * dt;
      p.turn += (p.spin + p.vx * 0.012) * dt;
      if (p.x < -20) p.x = W + 18; else if (p.x > W + 20) p.x = -18;
      if (p.y < p.land) return true;
      ripple(p.x, p.y, 15);
      if (p.loose) return false;
      Object.assign(p, newPetal(between(0, W), -12));
      return true;
    });
  }

  function drawPetals(t) {
    for (const p of petals) {
      ctx.save();
      ctx.translate(p.x, p.y);
      ctx.rotate(p.turn); ctx.scale(1, 0.45 + 0.4 * Math.sin(t * 1.4 + p.phase));
      ctx.fillStyle = p.color; ctx.beginPath(); ctx.ellipse(0, 0, p.r, p.r * 0.6, 0, 0, 7); ctx.fill();
      ctx.restore();
    }
  }

  function paint(t, dt) {
    ctx.clearRect(0, 0, W, H);
    water(t);
    ctx.drawImage(backdrop, 0, 0, W, H);
    bridgeLamps(t); gulls(t); drawRipples(dt); ferry(t);
    // The tree sways from its trunk and leans a little away from the pointer.
    ctx.save();
    ctx.translate(W, H * 0.2);
    ctx.rotate(0.006 * Math.sin(t * 0.7) + 0.003 * Math.sin(t * 1.9) + lean);
    ctx.translate(-W, -H * 0.2);
    ctx.drawImage(tree, -PAD, -PAD, W + 2 * PAD, H + 2 * PAD);
    ctx.restore();
    drawPetals(t);
  }

  /* ---------- Pointer ---------- */

  const hero = canvas.parentElement;
  const at = (e) => { const b = canvas.getBoundingClientRect(); return [e.clientX - b.left, e.clientY - b.top]; };
  const limit = (v) => Math.max(-900, Math.min(900, v));
  let movedAt = 0, ringAt = 0;

  function shake(x, y, count) {
    const close = blossoms.filter(([bx, by]) => Math.hypot(bx - x, by - y) < 46);
    for (let k = 0; k < count && close.length && petals.length < 90; k++) {
      const [bx, by] = close[Math.floor(rnd() * close.length)];
      const p = newPetal(bx, by, true);
      p.vx = wind.vx * 0.12 + between(-25, 25); p.vy = between(-20, 10);
      petals.push(p);
    }
  }

  hero.addEventListener("pointermove", (e) => {
    if (still.matches || e.pointerType !== "mouse") return;
    const [x, y] = at(e), gap = (e.timeStamp - movedAt) / 1000;
    if (gap > 0 && gap < 0.2) { wind.vx = limit((x - wind.x) / gap); wind.vy = limit((y - wind.y) / gap); }
    wind.x = x; wind.y = y; movedAt = e.timeStamp;
    if (e.timeStamp - ringAt > 110 && Math.hypot(wind.vx, wind.vy) > 60) {
      ringAt = e.timeStamp;
      ripple(x, y, 20);
      shake(x, y, 1);
    }
  });
  hero.addEventListener("pointerdown", (e) => {
    if (still.matches || e.target.closest("button, a, textarea")) return;
    const [x, y] = at(e);
    ripple(x, y, 62);
    shake(x, y, 9);
  });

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
    });
    blossoms = [];
    tree = layer((g) => {
      const s = narrow ? 0.62 : 1;
      branch(g, W + 10, narrow ? 70 : H * 0.1, Math.PI * 0.93, 460 * s, 11 * s, 2);
      branch(g, W + 10, narrow ? 150 : H * 0.34, Math.PI * 1.08, 250 * s, 8 * s, 1);
    }, PAD);
    petals = Array.from({ length: narrow ? 14 : 30 }, () => newPetal(between(0, W), between(0, horizon)));
    ripples = [];
    paint(clock, 0);
  }

  function tick(now) {
    frame = requestAnimationFrame(tick);
    if (now - last < 32) return; // about 30 frames a second is enough
    const dt = Math.min(0.06, (now - last) / 1000); // no jump after a pause
    last = now; clock += dt;
    const fade = Math.exp(-dt * 5);
    wind.vx *= fade; wind.vy *= fade;
    const target = wind.x < 0 ? 0 : (wind.x / W - 0.5) * -0.012;
    lean += (target - lean) * dt * 2;
    movePetals(clock, dt);
    paint(clock, dt);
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
