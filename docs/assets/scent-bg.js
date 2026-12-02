/*
 * Scent background: a slow, smoky colour field drawn with WebGL behind the page.
 *
 * - A domain-warped sine field drifts over time, like smoke or a scent in the air.
 * - The cursor stirs it: the field swirls and brightens around the pointer (smoothed, so it glides).
 * - Colours come from a 4-stop palette (deep → mid → warm → highlight) with a fine animated film grain.
 * - ScentBG.setMood(accords) cross-fades to the palette of a fragrance's main accord
 *   (woody, aquatic, floral, …); ScentBG.setMood() returns to the default amber.
 * - Renders at reduced resolution, pauses in hidden tabs, caps fps on mobile,
 *   draws one still frame under prefers-reduced-motion, and falls back to a CSS gradient without WebGL.
 */
(() => {
  const PALETTES = {
    amber:    ['#0b0806', '#2a170c', '#7a461b', '#e0a65a'],
    woody:    ['#0a0806', '#251a10', '#62401f', '#c48d55'],
    fresh:    ['#050b0b', '#0d2725', '#1f6b62', '#94e0c6'],
    citrus:   ['#0a0905', '#262409', '#76711a', '#ead96c'],
    aquatic:  ['#05080f', '#0b1c33', '#1d5689', '#7cc4f2'],
    floral:   ['#0c060a', '#2a1023', '#8a3a69', '#f2a4c9'],
    sweet:    ['#0c0706', '#30150d', '#8a3c22', '#f2a170'],
    spicy:    ['#0c0605', '#330f08', '#982c13', '#f2884a'],
    leather:  ['#090706', '#1e1612', '#4c3a2f', '#ae9078'],
    green:    ['#060a06', '#132517', '#396837', '#a6d888'],
    powdery:  ['#0b090c', '#271f2e', '#6a5680', '#dac6ec'],
    oriental: ['#0b0605', '#2e1208', '#86381a', '#f0b15e'],
  };
  // First matching keyword wins, so list the most specific words first.
  const MOODS = [
    [/aqua|marine|ozon|water|sea/i, 'aquatic'], [/citrus|lemon|bergamot/i, 'citrus'],
    [/green|herb|aromatic|fougère|fougere/i, 'green'], [/fresh/i, 'fresh'],
    [/floral|flower|rose|white flower/i, 'floral'], [/powder|creamy|musk|soft/i, 'powdery'],
    [/gourmand|sweet|vanilla|fruity|chocolate/i, 'sweet'], [/spic/i, 'spicy'],
    [/leather|smok|animal|tobacco|resin/i, 'leather'], [/oriental|amber|oud|balsam/i, 'oriental'],
    [/wood|earthy|chypre|vetiver|cedar|sandal/i, 'woody'],
  ];
  const moodFor = (accords) => {
    for (const a of [].concat(accords || [])) for (const [re, k] of MOODS) if (re.test(a)) return k;
    return 'amber';
  };

  const hex = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16) / 255);
  const cur = PALETTES.amber.map(hex);
  let target = PALETTES.amber.map(hex);

  const VERT = 'attribute vec2 p;void main(){gl_Position=vec4(p,0.,1.);}';
  const FRAG = `
precision highp float;
uniform vec2 uRes; uniform float uTime; uniform vec3 uMouse;
uniform vec3 uP0, uP1, uP2, uP3;
float hash(vec2 p){ p = fract(p * vec2(123.34, 456.21)); p += dot(p, p + 45.32); return fract(p.x * p.y); }
float field(vec2 p, float t){
  // Two layers of domain warping give the soft, curling look of smoke.
  vec2 q = vec2(sin(p.y * 1.3 + t * 0.11) + sin(p.x * 0.7 - t * 0.07),
                sin(p.x * 1.1 - t * 0.09) + sin(p.y * 0.9 + t * 0.05));
  vec2 r = p + q * 0.55;
  vec2 s = vec2(sin(r.y * 2.1 + t * 0.13), sin(r.x * 1.9 - t * 0.12));
  r += s * 0.25;
  float v = 0.5 + 0.25 * sin(r.x * 1.6 + r.y * 0.8 + t * 0.06)
               + 0.17 * sin(r.y * 2.7 - t * 0.1 + sin(r.x * 1.4) * 1.2)
               + 0.08 * sin((r.x - r.y) * 4.1 + t * 0.17);
  return v;
}
vec3 ramp(float v){
  v = clamp(v, 0.0, 1.0) * 3.0;
  return v < 1.0 ? mix(uP0, uP1, smoothstep(0.0, 1.0, v))
       : v < 2.0 ? mix(uP1, uP2, smoothstep(0.0, 1.0, v - 1.0))
                 : mix(uP2, uP3, smoothstep(0.0, 1.0, v - 2.0));
}
void main(){
  vec2 uv = gl_FragCoord.xy / uRes;
  float aspect = uRes.x / uRes.y;
  vec2 p = vec2(uv.x * aspect, uv.y) * 1.6;
  // Cursor: swirl the field around the pointer, fading with distance.
  vec2 m = vec2(uMouse.x * aspect, uMouse.y) * 1.6;
  vec2 d = p - m;
  float f = exp(-dot(d, d) * 2.2) * uMouse.z;
  float a = f * 1.6;
  p = m + mat2(cos(a), -sin(a), sin(a), cos(a)) * d * (1.0 + f * 0.25);
  float v = field(p, uTime);
  // Keep it dark at the top (behind the text) and let colour rise from below, plus a glow at the cursor.
  v = v * 0.62 + (1.0 - uv.y) * 0.18 + f * 0.22 - 0.06;
  vec3 c = ramp(v);
  float vig = smoothstep(1.25, 0.35, length((uv - 0.5) * vec2(aspect, 1.0)));
  c *= mix(0.55, 1.0, vig);
  c += (hash(gl_FragCoord.xy + fract(uTime * 7.0) * 100.0) - 0.5) * 0.045; // film grain
  gl_FragColor = vec4(c, 1.0);
}`;

  const canvas = document.createElement('canvas');
  canvas.className = 'scent-bg';
  canvas.setAttribute('aria-hidden', 'true');
  document.body.prepend(canvas);

  const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches;
  const mobile = matchMedia('(max-width: 767px), (pointer: coarse)').matches;
  const gl = canvas.getContext('webgl', { antialias: false, alpha: false, powerPreference: 'low-power' });

  const cssFallback = () => {
    const p = target.map((c) => `rgb(${c.map((x) => Math.round(x * 255)).join(',')})`);
    document.body.style.background = `radial-gradient(120% 80% at 70% 110%, ${p[2]}, ${p[1]} 45%, ${p[0]} 80%)`;
  };
  let program;
  if (gl) {
    try {
      const sh = (type, src) => {
        const s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s);
        if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s));
        return s;
      };
      program = gl.createProgram();
      gl.attachShader(program, sh(gl.VERTEX_SHADER, VERT));
      gl.attachShader(program, sh(gl.FRAGMENT_SHADER, FRAG));
      gl.linkProgram(program);
      if (!gl.getProgramParameter(program, gl.LINK_STATUS)) throw new Error('link');
    } catch (e) { console.warn('scent-bg: WebGL unavailable, using CSS gradient', e); program = null; }
  }
  if (!program) {
    canvas.remove(); cssFallback();
    window.ScentBG = { setMood: (a) => { target = PALETTES[moodFor(a)].map(hex); cssFallback(); }, moodFor };
    return;
  }

  gl.useProgram(program);
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
  const loc = gl.getAttribLocation(program, 'p');
  gl.enableVertexAttribArray(loc);
  gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0);
  const U = (n) => gl.getUniformLocation(program, n);
  const uRes = U('uRes'), uTime = U('uTime'), uMouse = U('uMouse'), uP = [U('uP0'), U('uP1'), U('uP2'), U('uP3')];

  // Smooth gradients don't need full resolution: render at ~half and let the browser scale it up.
  const SCALE = mobile ? 0.35 : 0.5;
  const size = () => {
    canvas.width = Math.max(1, Math.round(innerWidth * SCALE));
    canvas.height = Math.max(1, Math.round(innerHeight * SCALE));
  };

  const mouseT = { x: 0.5, y: 0.5, s: 0 }, mouse = { x: 0.5, y: 0.5, s: 0 };
  addEventListener('pointermove', (e) => {
    mouseT.x = e.clientX / innerWidth; mouseT.y = 1 - e.clientY / innerHeight; mouseT.s = 1;
    if (mouse.s === 0) { mouse.x = mouseT.x; mouse.y = mouseT.y; }
  }, { passive: true });
  document.documentElement.addEventListener('pointerleave', () => { mouseT.s = 0; });

  let t = 30, last = 0, raf = 0;
  const render = () => {
    gl.viewport(0, 0, canvas.width, canvas.height);
    gl.uniform2f(uRes, canvas.width, canvas.height);
    gl.uniform1f(uTime, t);
    gl.uniform3f(uMouse, mouse.x, mouse.y, mouse.s);
    cur.forEach((c, i) => gl.uniform3f(uP[i], c[0], c[1], c[2]));
    gl.drawArrays(gl.TRIANGLES, 0, 3);
  };
  const minDt = mobile ? 1000 / 30 : 0;
  const frame = (now) => {
    raf = requestAnimationFrame(frame);
    if (last && now - last < minDt - 1) return;
    const dt = last ? Math.min((now - last) / 1000, 0.05) : 0;
    last = now; t += dt;
    const k = 1 - Math.exp(-dt * 4);     // cursor follow
    const kc = 1 - Math.exp(-dt * 1.6);  // palette cross-fade (~2 s)
    mouse.x += (mouseT.x - mouse.x) * k; mouse.y += (mouseT.y - mouse.y) * k; mouse.s += (mouseT.s - mouse.s) * k;
    cur.forEach((c, i) => c.forEach((_, j) => { c[j] += (target[i][j] - c[j]) * kc; }));
    render();
  };
  const sync = () => {
    cancelAnimationFrame(raf); last = 0;
    if (!reduced && document.visibilityState === 'visible') raf = requestAnimationFrame(frame);
  };

  size(); render(); sync();
  addEventListener('resize', () => { size(); render(); });
  document.addEventListener('visibilitychange', sync);
  canvas.addEventListener('webglcontextlost', (e) => { e.preventDefault(); cancelAnimationFrame(raf); });

  let current = 'amber';
  window.ScentBG = {
    moodFor,
    setMood(accords) {
      const m = moodFor(accords);
      if (m === current) return m;
      current = m; target = PALETTES[m].map(hex);
      if (reduced) { target.forEach((c, i) => cur[i].splice(0, 3, ...c)); render(); }
      return m;
    },
  };
})();
