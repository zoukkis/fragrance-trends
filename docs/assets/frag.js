/*
 * Shared fragrance logic for both pages: loading the database and trends data, instant search,
 * the fragrance detail dialog (trend chart, notes, similar fragrances) and the search box.
 */
(() => {
  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const fold = (s) => String(s ?? '').normalize('NFKD').replace(/[̀-ͯ]/g, '').toLowerCase();
  const avg = (a) => { const b = a.filter((x) => x != null); return b.length ? b.reduce((s, x) => s + x, 0) / b.length : 0; };
  const pct = (a, b) => (b > 0 ? ((a - b) / b) * 100 : null);
  const num = (x) => x == null ? '–' : x >= 10 ? x.toFixed(1) : x >= 1 ? x.toFixed(2) : x > 0 ? x.toPrecision(2) : '0';
  const fmtPct = (v) => v == null ? '<span class="sub">–</span>'
    : `<span class="${v >= 0 ? 'up' : 'down'}">${v >= 0 ? '▲' : '▼'} ${Math.abs(v).toFixed(0)}%</span>`;
  const PAL = { aquatic: '#7cc4f2', citrus: '#ead96c', green: '#a6d888', fresh: '#94e0c6', floral: '#f2a4c9', powdery: '#dac6ec',
    sweet: '#f2a170', spicy: '#f2884a', leather: '#ae9078', oriental: '#f0b15e', woody: '#c48d55', amber: '#e0a65a' };
  const moodColor = (accords) => PAL[(window.ScentBG?.moodFor || (() => 'amber'))(accords)];

  let dbP, trendsP;
  function loadDB() {
    return dbP ||= fetch('data/fragrances-db.json').then((r) => r.json()).then((d) => {
      const T = d.terms, B = d.brands, P = d.perfumers, C = d.conc;
      return d.fragrances.map((r, i) => {
        const o = {
          i, n: r.n, b: B[r.b], y: r.y || null, c: r.c != null ? C[r.c] : '',
          a: (r.a || []).map((x) => T[x]), t: (r.t || []).map((x) => T[x]), m: (r.m || []).map((x) => T[x]),
          s: (r.s || []).map((x) => T[x]), p: (r.p || []).map((x) => P[x]), u: r.u, q: r.q, f: r.f,
          tids: new Set([...(r.t || []), ...(r.m || []), ...(r.s || [])]), aids: new Set(r.a || []),
        };
        o.nf = fold(o.n); o.bf = fold(o.b); o.nb = o.bf + ' ' + o.nf;
        return o;
      });
    });
  }
  function loadTrends() {
    return trendsP ||= fetch('data/trends.json').then((r) => (r.ok ? r.json() : null)).catch(() => null);
  }

  function stats(T, query) {
    const v = T?.series?.history?.values?.[query];
    if (!v) return null;
    // Fragrances are refreshed on different days, so the newest weeks can be missing: measure from the last real point.
    let n = v.length; while (n > 0 && v[n - 1] == null) n--;
    if (!n) return null;
    const now = avg(v.slice(Math.max(0, n - 4), n));
    const peak = Math.max(0, ...v.filter((x) => x != null));
    return { v, dates: T.series.history.dates, now, m3: pct(now, avg(v.slice(n - 17, n - 13))),
      yoy: pct(now, avg(v.slice(n - 56, n - 52))), peak, peakDate: T.series.history.dates[v.indexOf(peak)] };
  }

  /** Rank matches for a query: name/brand prefix > word start > substring; trend-tracked and richer entries first. */
  function search(rows, q, limit = 8) {
    const terms = fold(q).trim().split(/\s+/).filter(Boolean);
    if (!terms.length) return [];
    const full = terms.join(' ');
    const out = [];
    for (const r of rows) {
      if (!terms.every((t) => r.nb.includes(t))) continue;
      let s = 0;
      // Exact name, also when the query includes the brand ("dior sauvage" -> Sauvage by Dior).
      const rest = terms.filter((t) => !r.bf.split(/\s+/).includes(t)).join(' ');
      if (r.nf === full || (rest && rest !== full && r.nf === rest)) s += 60; else if (r.nf.startsWith(full) || (rest && r.nf.startsWith(rest))) s += 40;
      if ((r.bf + ' ' + r.nf).startsWith(full)) s += 30;
      for (const t of terms) { if (r.nf.startsWith(t) || r.nf.includes(' ' + t)) s += 8; if (r.bf.startsWith(t)) s += 5; }
      if (r.q) s += 35;
      if (r.tids.size) s += 6;
      if (r.c && /shave|rasage|body|deodorant|hair|lotion|balm|soap|shower/i.test(r.c)) s -= 20;
      s -= r.n.length * 0.15;
      out.push([s, r]);
    }
    out.sort((a, b) => b[0] - a[0]);
    return out.slice(0, limit).map((x) => x[1]);
  }

  /** Similar fragrances: weighted overlap of notes and accords (Jaccard), skipping variants of the same scent. */
  function similar(rows, r, k = 6) {
    if (!r.tids.size && !r.aids.size) return [];
    const base = fold(r.n).split(/\s+/).slice(0, 2).join(' ');
    const byNotes = r.tids.size > 0; // without notes, fall back to accords only
    const res = [];
    for (const o of rows) {
      if (o === r || !o.tids.size) continue;
      if (o.b === r.b && o.nf.startsWith(base)) continue;
      let ni = 0; for (const x of o.tids) if (r.tids.has(x)) ni++;
      if (byNotes && ni < 2) continue;
      let ai = 0; for (const x of o.aids) if (r.aids.has(x)) ai++;
      if (!byNotes) { if (ai < Math.min(4, r.aids.size)) continue; res.push([ai / (r.aids.size + o.aids.size - ai) + (o.q ? 0.15 : 0), o]); continue; }
      const sn = ni / (r.tids.size + o.tids.size - ni);
      const sa = r.aids.size ? ai / (r.aids.size + o.aids.size - ai) : 0;
      res.push([sn * 0.7 + sa * 0.3 + (o.q ? 0.04 : 0), o]);
    }
    res.sort((a, b) => b[0] - a[0]);
    const seen = new Set(), out = [];
    for (const [, o] of res) { const key = o.bf + '|' + o.nf; if (seen.has(key)) continue; seen.add(key); out.push(o); if (out.length === k) break; }
    return out;
  }

  const highlight = (text, q) => {
    const terms = fold(q).trim().split(/\s+/).filter(Boolean);
    const f = fold(text);
    const marks = new Array(text.length).fill(false);
    for (const t of terms) { let i = f.indexOf(t); while (i >= 0) { for (let j = i; j < i + t.length; j++) marks[j] = true; i = f.indexOf(t, i + 1); } }
    let html = '', open = false;
    for (let i = 0; i < text.length; i++) {
      if (marks[i] && !open) { html += '<mark>'; open = true; }
      if (!marks[i] && open) { html += '</mark>'; open = false; }
      html += esc(text[i]);
    }
    return html + (open ? '</mark>' : '');
  };

  /** Attach instant suggestions to a big search box. */
  function attachSearch(input, box, { onPick, onSubmit } = {}) {
    let items = [], active = -1, rows = null;
    const render = () => {
      const q = input.value.trim();
      if (!q) { box.classList.remove('open'); return; }
      if (!rows) { box.innerHTML = '<div class="sg-foot">Loading 59,000 fragrances…</div>'; box.classList.add('open'); return; }
      items = search(rows, q, 8);
      active = items.length ? 0 : -1;
      box.innerHTML = (items.length ? items.map((r, k) => `
        <div class="sg${k === active ? ' active' : ''}" data-k="${k}" role="option">
          <div class="dot" style="background:${moodColor(r.a)}">${esc(r.n[0] || '?')}</div>
          <div class="t"><div class="n">${highlight(r.n, q)}${r.q ? '<span class="badge">Trending data</span>' : ''}</div>
            <div class="b">${highlight(r.b, q)}${r.a.length ? ' · ' + esc(r.a.slice(0, 3).join(', ')) : ''}</div></div>
          <div class="r">${r.y || ''}<div>${esc(r.c)}</div></div>
        </div>`).join('') : '<div class="sg-foot">No fragrance found. Try a brand or a shorter name.</div>')
        + `<div class="sg-foot">Press Enter to see all results for “${esc(q)}” in the <a href="database.html#q=${encodeURIComponent(q)}">database</a>.</div>`;
      box.classList.add('open');
    };
    const setActive = (k) => {
      active = k;
      box.querySelectorAll('.sg').forEach((el, i) => el.classList.toggle('active', i === k));
      box.querySelector('.sg.active')?.scrollIntoView({ block: 'nearest' });
    };
    let t;
    input.addEventListener('input', () => { clearTimeout(t); t = setTimeout(render, 90); });
    input.addEventListener('focus', () => { loadDB().then((r) => { rows = r; if (input.value.trim()) render(); }); if (input.value.trim()) render(); });
    input.addEventListener('keydown', (e) => {
      if (e.key === 'ArrowDown' && items.length) { e.preventDefault(); setActive((active + 1) % items.length); }
      else if (e.key === 'ArrowUp' && items.length) { e.preventDefault(); setActive((active - 1 + items.length) % items.length); }
      else if (e.key === 'Escape') { box.classList.remove('open'); input.blur(); }
      else if (e.key === 'Enter') {
        e.preventDefault();
        if (active >= 0 && items[active] && onPick) { box.classList.remove('open'); onPick(items[active]); }
        else if (onSubmit) onSubmit(input.value.trim());
      }
    });
    box.addEventListener('mousedown', (e) => {
      const el = e.target.closest('.sg');
      if (el) { e.preventDefault(); box.classList.remove('open'); onPick?.(items[+el.dataset.k]); }
    });
    document.addEventListener('click', (e) => { if (!box.contains(e.target) && e.target !== input) box.classList.remove('open'); });
    // "/" focuses the search from anywhere, like many search-first sites.
    document.addEventListener('keydown', (e) => {
      if (e.key === '/' && !/input|select|textarea/i.test(document.activeElement?.tagName || '') && !document.querySelector('dialog[open]')) { e.preventDefault(); input.focus(); }
    });
    loadDB().then((r) => { rows = r; });
  }

  /** The fragrance detail dialog. */
  let dlg, chart;
  async function open(r, { onNote } = {}) {
    if (!dlg) {
      dlg = document.createElement('dialog'); dlg.className = 'frag'; document.body.append(dlg);
      dlg.addEventListener('click', (e) => { if (e.target === dlg) dlg.close(); });
      dlg.addEventListener('close', () => { window.ScentBG?.setMood(); chart?.destroy(); chart = null; if (location.hash.startsWith('#frag=')) history.replaceState(null, '', location.pathname); });
    }
    window.ScentBG?.setMood(r.a.length ? r.a : r.f);
    const [rows, T] = await Promise.all([loadDB(), r.q ? loadTrends() : null]);
    const st = r.q ? stats(T, r.q) : null;
    const tier = (label, color, list) => list.length ? `<h4><i style="background:var(${color})"></i>${label}</h4>
      <div class="chips">${list.map((n) => `<button class="chip" data-note="${esc(n)}">${esc(n)}</button>`).join('')}</div>` : '';
    const sims = similar(rows, r);
    dlg.innerHTML = `<div class="dlg">
      <button class="close" aria-label="Close">×</button>
      <div class="eyebrow" style="margin-bottom:8px">${esc([r.c, r.y].filter(Boolean).join(' · ') || 'Fragrance')}</div>
      <h3>${esc(r.n)}</h3>
      <div class="brandline">by ${esc(r.b)}${r.p.length ? ` · perfumer${r.p.length > 1 ? 's' : ''} ${esc(r.p.join(', '))}` : ''}</div>
      ${r.a.length ? `<div class="chips" style="margin-top:14px">${r.a.map((a) => `<span class="chip">${esc(a)}</span>`).join('')}</div>` : ''}
      ${st ? `<h4>Google search interest</h4>
        <div class="stats4">
          <div><b>${num(st.now)}</b><span>Interest now</span></div>
          <div><b>${fmtPct(st.m3)}</b><span>vs 3 months ago</span></div>
          <div><b>${fmtPct(st.yoy)}</b><span>vs 1 year ago</span></div>
          <div><b>${num(st.peak)}</b><span>5-yr peak · ${esc(st.peakDate || '')}</span></div>
        </div>
        <div class="mini-chart"><canvas></canvas></div>`
        : r.q ? '<h4>Google search interest</h4><div class="sub">Trend data is being collected for this fragrance. Check back after the next weekly update.</div>' : ''}
      ${r.t.length || r.m.length || r.s.length
        ? tier('Top notes', '--top', r.t) + tier('Heart notes', '--mid', r.m) + tier('Base notes', '--base', r.s)
        : '<h4>Notes</h4><div class="sub">No note pyramid in the dataset for this entry.</div>'}
      ${sims.length ? `<h4>If you like this, try${r.tids.size ? '' : ' <span style="text-transform:none;letter-spacing:0;font-weight:400">(based on accords)</span>'}</h4><div class="similar">${sims.map((o) => `
        <button data-i="${o.i}"><div class="n">${esc(o.n)}</div><div class="b">${esc(o.b)}${o.y ? ' · ' + o.y : ''}</div></button>`).join('')}</div>` : ''}
      <div class="links">
        ${r.u ? `<a href="https://www.parfumo.com/Perfumes/${esc(r.u)}" target="_blank" rel="noopener noreferrer">Source page on Parfumo ↗</a>` : ''}
      </div>
    </div>`;
    if (!dlg.open) dlg.showModal();
    dlg.scrollTop = 0;
    history.replaceState(null, '', '#frag=' + r.i);
    dlg.querySelector('.close').onclick = () => dlg.close();
    dlg.querySelectorAll('[data-i]').forEach((b) => b.onclick = () => open(rows[+b.dataset.i], { onNote }));
    dlg.querySelectorAll('[data-note]').forEach((b) => b.onclick = () => {
      dlg.close();
      if (onNote) onNote(b.dataset.note); else location.href = 'database.html#note=' + encodeURIComponent(b.dataset.note);
    });
    if (st && window.Chart) {
      chart?.destroy();
      const css = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
      const color = moodColor(r.a.length ? r.a : r.f);
      const ctx = dlg.querySelector('canvas').getContext('2d');
      const grad = ctx.createLinearGradient(0, 0, 0, 200);
      grad.addColorStop(0, color + '55'); grad.addColorStop(1, color + '00');
      chart = new Chart(ctx, {
        type: 'line',
        data: { labels: st.dates, datasets: [{ data: st.v, borderColor: color, backgroundColor: grad, fill: true, borderWidth: 2, pointRadius: 0, tension: .3, spanGaps: true }] },
        options: { responsive: true, maintainAspectRatio: false, animation: { duration: 500 },
          interaction: { mode: 'index', intersect: false },
          plugins: { legend: { display: false }, tooltip: { callbacks: { label: (c) => ` Interest: ${c.raw == null ? '–' : (+c.raw).toPrecision(3)}` } } },
          scales: { x: { grid: { display: false }, ticks: { color: css('--faint'), maxTicksLimit: 6, maxRotation: 0 } },
            y: { beginAtZero: true, grid: { color: css('--grid') }, border: { display: false }, ticks: { color: css('--faint') } } } },
      });
    }
  }

  /** Open a fragrance from #frag=<index> (shareable links). */
  function openFromHash(opts) {
    const m = location.hash.match(/^#frag=(\d+)/);
    if (m) loadDB().then((rows) => rows[+m[1]] && open(rows[+m[1]], opts));
  }

  const SEARCH_ICON = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>';
  window.Frag = { esc, fold, avg, pct, fmtPct, loadDB, loadTrends, stats, search, similar, attachSearch, open, openFromHash, moodColor, SEARCH_ICON };
})();
