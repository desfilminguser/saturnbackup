/* Figures de partícules per a targetes i discos.
 * Cada dispositiu té una figura pròpia (derivada del seu nom), que gira sobre si mateixa.
 * - La velocitat de gir segueix la velocitat de transferència (setSpeed).
 * - Les partícules s'aparten del cursor quan hi passa per sobre.
 */
(function () {
  const systems = new Map();     // clau -> sistema (persisteix encara que es recreï el canvas)
  let last = performance.now();

  // ------------------------------------------------------------ aleatori amb llavor
  function hash(str) {
    let h = 2166136261;
    for (let i = 0; i < str.length; i++) { h ^= str.charCodeAt(i); h = Math.imul(h, 16777619); }
    return h >>> 0;
  }
  function rng(seed) {
    let a = seed || 1;
    return () => { a |= 0; a = a + 0x6D2B79F5 | 0; let t = Math.imul(a ^ a >>> 15, 1 | a);
      t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; };
  }

  // ------------------------------------------------------------ figures
  function fib(n, i) {                         // punt i de n repartit per l'esfera
    const y = 1 - (i + .5) / n * 2, r = Math.sqrt(1 - y * y), th = i * 2.399963229728653;
    return [Math.cos(th) * r, y, Math.sin(th) * r];
  }
  // Totes les figures són superfícies tancades fetes de partícules, amb les arestes arrodonides.
  // Es construeixen a partir d'una "norma" suau: com més baix l'exponent, més marcades les cares;
  // com més alt, més rodones. Un soroll lleu les fa una mica orgàniques.
  function radial(n, R, norm, extent) {
    const ph = [R() * 6, R() * 6, R() * 6], a = .025 + R() * .025;
    let pts = Array.from({length: n}, (_, i) => {
      const [x, y, z] = fib(n, i);
      const k = 1 / norm(x, y, z);
      const w = 1 + a * (Math.sin(x * 4 + ph[0]) + Math.sin(y * 4 + ph[1]) + Math.sin(z * 4 + ph[2])) / 3;
      return [x * k * w, y * k * w, z * k * w];
    });
    let m = 0; for (const p of pts) m = Math.max(m, Math.hypot(p[0], p[1], p[2]));
    const sc = (extent || .9) / m;
    return pts.map(p => [p[0] * sc, p[1] * sc, p[2] * sc]);
  }
  const pnorm = (vals, p) => Math.pow(vals.reduce((s, v) => s + Math.pow(Math.abs(v), p), 0), 1 / p);
  const PHI = (1 + Math.sqrt(5)) / 2;
  const DODECA = [[0, 1, PHI], [0, -1, PHI], [1, PHI, 0], [-1, PHI, 0], [PHI, 0, 1], [PHI, 0, -1]]
    .map(v => { const l = Math.hypot(...v); return v.map(c => c / l); });
  const HEX = [0, 1, 2].map(i => [Math.cos(i * Math.PI / 3), Math.sin(i * Math.PI / 3)]);

  const SHAPES = {
    sphere(n, R) {                             // esfera, lleugerament irregular
      return radial(n, R, () => 1, .82);
    },
    torus(n, R) {                              // tor, amb la superfície repartida de manera uniforme
      const r = .3 + R() * .08, Rm = .6, ph = R() * 6;
      return Array.from({length: n}, (_, i) => {
        const u = 2 * Math.PI * (i / n), v = 2 * Math.PI * ((i * 0.6180339887) % 1);
        const rr = r * (1 + .05 * Math.sin(u * 3 + ph));
        return [(Rm + rr * Math.cos(v)) * Math.cos(u), rr * Math.sin(v), (Rm + rr * Math.cos(v)) * Math.sin(u)];
      });
    },
    octahedron(n, R) {                         // octàedre amb arestes suaus (p entre 1 i 2)
      const p = 1.25 + R() * .25;
      return radial(n, R, (x, y, z) => pnorm([x, y, z], p), .92);
    },
    hexagon(n, R) {                            // prisma hexagonal arrodonit
      const h = .5 + R() * .2, p = 4 + R() * 2;
      return radial(n, R, (x, y, z) => {
        const hx = pnorm(HEX.map(([cx, cz]) => x * cx + z * cz), p);
        return pnorm([hx, y / h], 3.5);
      }, .9);
    },
    cube(n, R) {                               // cub arrodonit
      const p = 3.5 + R() * 2;
      return radial(n, R, (x, y, z) => pnorm([x, y, z], p), .92);
    },
    dodecahedron(n, R) {                       // dodecàedre suau
      const p = 7 + R() * 4;
      return radial(n, R, (x, y, z) => pnorm(DODECA.map(d => x * d[0] + y * d[1] + z * d[2]), p), .86);
    },
  };
  const NAMES = Object.keys(SHAPES);
  const MAX_SPEED = 1.7;   // rad/s: àgil però tranquil

  // Paleta discreta de les partícules (independent del color d'accent de l'app)
  const PALETTE = [
    [123, 166, 142],   // #7BA68E salvia
    [242, 233, 216],   // #F2E9D8 crema
    [140, 106, 66],    // #8C6A42 terra
    [217, 165, 119],   // #D9A577 sorra
    [217, 138, 126],   // #D98A7E corall
  ];
  // En mode clar, el crema no es veuria sobre el fons: se n'usa una versió més fosca del mateix to.
  const CREAM_ON_LIGHT = [166, 148, 116];

  function unit(v) { const l = Math.hypot(v[0], v[1], v[2]) || 1; return [v[0] / l, v[1] / l, v[2] / l]; }

  function makeSystem(key, n) {
    const R = rng(hash(key));
    const shape = NAMES[Math.floor(R() * NAMES.length)];
    const colorIdx = hash(key + '#color') % PALETTE.length;
    const pts = SHAPES[shape](n, R);
    return {
      key, shape, pts, colorIdx,
      off: new Float32Array(n * 2),               // desplaçament per al cursor (pantalla)
      ph: Float32Array.from({length: n}, () => R() * 6.283),
      yaw: R() * 6.283, tilt: (R() - .5) * .6, clock: R() * 100,
      mph: [R() * 6.283, R() * 6.283, R() * 6.283, R() * 6.283, R() * 6.283],   // fases del moviment
      k1: unit([R() - .5, R() - .5, R() - .5]), k2: unit([R() - .5, R() - .5, R() - .5]),  // direccions de les ones
      speed: 0, target: 0, mouse: null, canvas: null,
    };
  }

  // ------------------------------------------------------------ colors
  let isDark = true;
  function parseColor(c) {
    const ctx = parseColor.ctx || (parseColor.ctx = document.createElement('canvas').getContext('2d'));
    ctx.fillStyle = '#000'; ctx.fillStyle = c; const v = ctx.fillStyle;
    if (v[0] === '#') return [1, 3, 5].map(i => parseInt(v.slice(i, i + 2), 16));
    const m = v.match(/\d+(\.\d+)?/g); return m ? m.slice(0, 3).map(Number) : [128, 128, 128];
  }
  function refreshColors() {
    isDark = window.matchMedia('(prefers-color-scheme: dark)').matches;
  }
  function colorOf(s) {
    if (s.colorIdx === 1 && !isDark) return CREAM_ON_LIGHT;
    return PALETTE[s.colorIdx];
  }

  // ------------------------------------------------------------ API pública
  function attach(canvas) {
    const key = canvas.dataset.key, n = +canvas.dataset.n || 600;
    let s = systems.get(key);
    if (!s || s.pts.length !== n) { s = makeSystem(key, n); systems.set(key, s); }
    s.canvas = canvas; canvas.__ps = s;
    if (!canvas.__wired) {
      canvas.__wired = true;
      canvas.addEventListener('pointermove', e => {
        const r = canvas.getBoundingClientRect(); const ps = canvas.__ps;
        if (ps) ps.mouse = [(e.clientX - r.left) / r.width, (e.clientY - r.top) / r.height];
      });
      canvas.addEventListener('pointerleave', () => { if (canvas.__ps) canvas.__ps.mouse = null; });
    }
  }
  function scan(root) { (root || document).querySelectorAll('canvas.ps').forEach(attach); }

  // velocitat en bytes/s (0 = repòs)
  function setSpeed(key, bytesPerSec, active) {
    const s = systems.get(key); if (!s) return;
    const mb = (bytesPerSec || 0) / 1e6;
    // Repòs: gir lent. En marxa: escala logarítmica amb sostre.
    // 20 MB/s ≈ 0,9 rad/s · 100 MB/s ≈ 1,2 · 400 MB/s ≈ 1,45 · 1 GB/s o més = 1,6 (una volta cada ~4 s)
    s.target = active ? .4 + 1.2 * Math.min(1, Math.log10(1 + mb) / 3) : .22;
    s.active = !!active;
  }

  // ------------------------------------------------------------ dibuix
  function draw(s, dt, t) {
    const c = s.canvas; if (!c || !c.isConnected) return;
    const dpr = window.devicePixelRatio || 1;
    const W = c.clientWidth, H = c.clientHeight; if (!W) return;
    const cw = Math.round(W * dpr), ch = Math.round(H * dpr);
    if (c.width !== cw || c.height !== ch) { c.width = cw; c.height = ch; }
    const ctx = c.getContext('2d');
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, W, H);

    if (s.target === 0 && !s.active) s.target = .22;
    const want = Math.min(MAX_SPEED, s.target + (s.mouse ? .25 : 0));
    s.speed += (want - s.speed) * Math.min(1, dt * 1.6);   // acceleració suau
    // Moviment: no és un gir uniforme. Un "rellotge" intern avança més de pressa com més
    // velocitat de transferència, i d'aquest en surten:
    //  - un gir horitzontal que accelera i alenteix,
    //  - un balanceig amunt i avall (i una mica de costat),
    //  - ones que allunyen i apropen les partícules del centre.
    const energy = Math.max(0, Math.min(1, (s.speed - .22) / (MAX_SPEED - .22)));
    s.clock += dt * (.45 + s.speed * .75);
    const C = s.clock, ph = s.mph;
    s.yaw += dt * s.speed * (.5 + .5 * Math.sin(C * .37 + ph[0]));
    const pitch = s.tilt + .55 * Math.sin(C * .29 + ph[1]) + .22 * Math.sin(C * .71 + ph[2]);
    const roll = .22 * Math.sin(C * .19 + ph[3]);
    const amp = .03 + .085 * energy + (s.mouse ? .02 : 0);
    const pulse = 1 + .025 * Math.sin(C * .6 + ph[4]);

    const cx = W / 2, cy = H / 2, rad = Math.min(W, H) * .34, f = 2.6;
    const cy_ = Math.cos(s.yaw), sy = Math.sin(s.yaw), cp = Math.cos(pitch), sp = Math.sin(pitch);
    const cr = Math.cos(roll), sr = Math.sin(roll);
    const big = W > 50, dot = (big ? 1.15 : .9) * (isDark ? 1 : 1.15);
    const col = colorOf(s);
    const mx = s.mouse ? s.mouse[0] * W : 0, my = s.mouse ? s.mouse[1] * H : 0, mr = rad * .7;
    const k1 = s.k1, k2 = s.k2, w1 = C * 1.3, w2 = C * 1.9, w3 = C * 2.3;

    for (let i = 0; i < s.pts.length; i++) {
      const p = s.pts[i];
      const wave = .55 * Math.sin((p[0] * k1[0] + p[1] * k1[1] + p[2] * k1[2]) * 3.1 + w1)
                 + .30 * Math.sin((p[0] * k2[0] + p[1] * k2[1] + p[2] * k2[2]) * 5.3 - w2)
                 + .25 * Math.sin(w3 + s.ph[i]);
      const w = pulse * (1 + amp * wave);
      let x = p[0] * w, y = p[1] * w, z = p[2] * w;
      // gir (eix vertical), balanceig (eix horitzontal) i una mica d'inclinació lateral
      const x1 = x * cy_ + z * sy, z1 = -x * sy + z * cy_;
      const y1 = y * cp - z1 * sp, z2 = y * sp + z1 * cp;
      const x2 = x1 * cr - y1 * sr, y2 = x1 * sr + y1 * cr;
      const k = f / (f + z2);
      let px = cx + x2 * rad * k, py = cy + y2 * rad * k;
      // cursor: les partícules s'aparten i tornen amb molla
      let ox = s.off[i * 2], oy = s.off[i * 2 + 1];
      if (s.mouse) {
        const dx = px + ox - mx, dy = py + oy - my, d2 = dx * dx + dy * dy;
        if (d2 < mr * mr) {
          const d = Math.sqrt(d2) || 1, push = (1 - d / mr) * (big ? 14 : 5);
          ox += dx / d * push * dt * 9; oy += dy / d * push * dt * 9;
        }
      }
      ox -= ox * Math.min(1, dt * 4); oy -= oy * Math.min(1, dt * 4);
      s.off[i * 2] = ox; s.off[i * 2 + 1] = oy;
      const depth = (1 - z2) / 2;                 // 0 darrere, 1 davant
      const a = isDark ? (s.active ? .2 : .14) + (s.active ? .8 : .72) * depth * depth
                       : (s.active ? .38 : .32) + .62 * depth;
      const sz = dot * k * (.6 + depth * .7);
      ctx.fillStyle = `rgba(${col[0]},${col[1]},${col[2]},${a.toFixed(3)})`;
      ctx.fillRect(px + ox - sz / 2, py + oy - sz / 2, sz, sz);
    }
  }

  function frame(now) {
    const dt = Math.min(.05, (now - last) / 1000); last = now;
    const t = now / 1000;
    for (const s of systems.values()) draw(s, dt, t);
    requestAnimationFrame(frame);
  }

  let started = false;
  function start() { if (started) return; started = true; refreshColors(); requestAnimationFrame(frame); }
  window.Particles = { scan, attach, setSpeed, refreshColors, systems, start };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
  window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', refreshColors);
})();
