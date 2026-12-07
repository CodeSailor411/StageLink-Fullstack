// StageLink search UI. All API data is untrusted text: build the DOM with textContent, never innerHTML.
(function () {
  const API = (window.STAGELINK_API || '').replace(/\/$/, '');
  const region = document.getElementById('app').dataset.region;
  const PAGE = 100;
  const $ = (id) => document.getElementById(id);
  const progById = {};
  const skillById = {};
  let tax = { levels: [], programs: [] };
  let offset = 0;

  function el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }
  const safeHttp = (u) => (/^https?:\/\//i.test(u) ? u : null);

  function fill(select, items, placeholder) {
    select.replaceChildren(new Option(placeholder, ''));
    items.forEach(([v, l]) => select.add(new Option(l, v)));
  }
  function syncProgram() {
    const lvl = $('level').value;
    const progs = tax.programs.filter((p) => !lvl || p.level === lvl);
    fill($('program'), progs.map((p) => [p.id, p.label]), 'All programmes');
    syncTrack();
  }
  function syncTrack() {
    const p = progById[$('program').value];
    const tracks = p ? p.tracks : [];
    fill($('track'), tracks.map((t) => [t.id, t.label]), tracks.length ? 'All tracks' : 'No tracks');
    $('track').disabled = !tracks.length;
  }

  function params(extra) {
    const p = new URLSearchParams({ region });
    const lvl = $('level').value, prog = $('program').value, trk = $('track').value, q = $('q').value.trim();
    if (lvl) p.set('level', lvl);
    if (prog) p.set('program', prog);
    if (prog && trk) p.set('track', `${prog}.${trk}`);
    if (q) p.set('q', q);
    const sk = [...document.querySelectorAll('#skills-list input:checked')].map((i) => i.value);
    if (sk.length) p.set('skills', sk.join(','));
    if ($('has_contact').checked) p.set('has_contact', '1');
    if ($('strict_level').checked) p.set('strict_level', '1');
    if ($('core_only').checked) p.set('core_only', '1');
    Object.entries(extra || {}).forEach(([k, v]) => p.set(k, v));
    return p;
  }

  // ---- apply by e-mail: opens the visitor's own mail app with a ready-made message (nothing goes through StageLink)
  const PROFILE_KEY = 'stagelink-profile';
  function readProfile() { try { return JSON.parse(localStorage.getItem(PROFILE_KEY)) || {}; } catch (e) { return {}; } }
  function saveProfile(p) { try { localStorage.setItem(PROFILE_KEY, JSON.stringify(p)); } catch (e) { /* private mode: ignore */ } }
  const cleanLine = (t, n) => String(t || '').replace(/[\r\n\t]+/g, ' ').trim().slice(0, n);
  // an address from a scraped page is only used when it is a plain address (no "?", "&" or "," that could add recipients)
  const safeEmail = (m) => (/^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$/.test(m) ? m : null);

  function applyHref(p, mail) {
    const me = readProfile(), fr = region === 'tunisia';
    const title = cleanLine(p.title, 120), org = cleanLine(p.organization, 80);
    const name = cleanLine(me.name, 100) || (fr ? '[Votre nom]' : '[Your name]');
    const subject = fr ? `Candidature : ${title}` : `Application: ${title}`;
    const lines = fr ? [
      org ? `Madame, Monsieur de ${org},` : 'Madame, Monsieur,', '',
      `Je me permets de vous adresser ma candidature pour l'offre « ${title} ».`,
      me.studies ? `Je suis étudiant(e) en ${cleanLine(me.studies, 150)}.` : 'Je suis étudiant(e) ingénieur.',
      me.period ? `Je suis disponible : ${cleanLine(me.period, 100)}.` : '',
      me.about ? cleanLine(me.about, 500) : '',
      'Vous trouverez mon CV ci-joint. Je reste à votre disposition pour un entretien.', '',
      'Cordialement,', name, me.phone ? `Tél : ${cleanLine(me.phone, 40)}` : '',
    ] : [
      org ? `Dear ${org} team,` : 'Dear Sir or Madam,', '',
      `I am writing to apply for the position "${title}".`,
      me.studies ? `I am studying ${cleanLine(me.studies, 150)}.` : 'I am an engineering student.',
      me.period ? `I am available: ${cleanLine(me.period, 100)}.` : '',
      me.about ? cleanLine(me.about, 500) : '',
      'Please find my CV attached. I would be glad to discuss it with you.', '',
      'Kind regards,', name, me.phone ? `Phone: ${cleanLine(me.phone, 40)}` : '',
    ];
    const body = lines.filter((l, i) => l !== '' || lines[i - 1] !== '').join('\n');
    return `mailto:${mail}?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(body)}`;
  }

  function row(key, node) {
    const r = el('div', 'row');
    node.classList.add('v');
    r.append(el('span', 'k', key), node);
    return r;
  }
  const missing = (t) => el('span', 'missing', t);

  function card(p) {
    const c = el('article', 'card');
    const h = el('h2');
    const href = safeHttp(p.url);
    if (href) {
      const a = el('a', null, p.title || '(untitled)');
      a.href = href; a.target = '_blank'; a.rel = 'noopener noreferrer nofollow';
      h.append(a);
    } else h.textContent = p.title || '(untitled)';
    c.append(h);

    c.append(row('Offered by', p.organization ? el('span', null, p.organization) : missing('not stated on the page')));

    const contacts = el('span');
    p.emails.forEach((m) => { const a = el('a', null, m); a.href = 'mailto:' + m; contacts.append(a, el('br')); });
    p.phones.forEach((t) => { const a = el('a', null, t); a.href = 'tel:' + t.replace(/[^\d+]/g, ''); contacts.append(a, el('br')); });
    c.append(row('Contact', contacts.childNodes.length ? contacts : missing('none found. Open the posting')));

    if (p.location) c.append(row('Location', el('span', null, p.location)));
    if (p.deadline) c.append(row('Deadline', el('span', null, p.deadline.slice(0, 10))));

    const skillTags = el('div', 'tags');
    (p.skills || []).slice(0, 6).forEach((id) => skillById[id] && skillTags.append(el('span', 'tag skill', skillById[id].label.split(' (')[0])));
    if (skillTags.childNodes.length) c.append(row('Skills', skillTags));

    const tags = el('div', 'tags');
    p.programs.forEach((id) => progById[id] && tags.append(el('span', 'tag', progById[id].label)));
    if (p.score < 1) tags.append(el('span', 'tag related', 'Related field'));
    if (tags.childNodes.length) c.append(tags);

    const act = el('div', 'apply');
    const mail = (p.emails || []).map(safeEmail).find(Boolean);
    if (mail) {
      const a = el('a', 'btn-apply', region === 'tunisia' ? 'Apply by e-mail' : 'Apply by e-mail');
      a.href = applyHref(p, mail);
      a.title = 'Opens your mail app with a message ready. Attach your CV before sending.';
      act.append(a, el('span', 'hint', 'Attach your CV before sending.'));
    } else if (href) {
      const a = el('a', 'btn-apply', 'Apply on the original site');
      a.href = href; a.target = '_blank'; a.rel = 'noopener noreferrer nofollow';
      act.append(a);
    }
    if (act.childNodes.length) c.append(act);

    c.append(el('div', 'foot', `Source: ${p.source}`));
    return c;
  }

  // "Search on LinkedIn": opens LinkedIn Jobs in the visitor's own browser with the current filters turned into a search.
  function linkedinUrl() {
    const prog = $('program').value, trk = $('track').value, q = $('q').value.trim(), terms = tax.search_terms || {};
    const phrase = q || (prog && trk && terms[`${prog}.${trk}`]) || (prog && terms[prog]) || terms.default || 'biomedical';
    const words = region === 'tunisia' ? 'stage OR PFE OR internship' : 'internship OR stage OR intern';
    const u = new URL('https://www.linkedin.com/jobs/search/');
    u.searchParams.set('keywords', `(${words}) "${phrase}"`);
    if (region === 'tunisia') u.searchParams.set('location', 'Tunisia');
    u.searchParams.set('f_JT', 'I');   // job type: internship
    return u.toString();
  }

  async function getJSON(path) {
    const r = await fetch(API + path, API === '' ? { cache: 'no-store' } : undefined);  // local app: always show fresh results
    if (!r.ok) throw new Error('HTTP ' + r.status);
    return r.json();
  }

  let siteStats = null;
  const fmt = (iso) => new Date(iso).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' });

  // An empty list must say why: nothing collected yet, nothing found, or just filtered out.
  async function emptyMessage() {
    try { siteStats = await getJSON('/api/stats'); } catch (e) { /* keep the previous value */ }
    const s = siteStats;
    if (s && s.total === 0) {
      if (s.crawling) return 'The first collection of internships is running right now. Please check back in a few minutes.';
      return s.last_crawl_at
        ? `No internships have been found yet (last update: ${fmt(s.last_crawl_at)}). New offers are added regularly.`
        : 'No internships have been collected yet: the first update has not run.';
    }
    return 'No internships match these filters. Try removing a filter or the keyword.';
  }

  async function load(append) {
    if (!append) offset = 0;
    $('status').textContent = '';
    try {
      const rows = await getJSON('/api/postings?' + params({ limit: PAGE, offset }));
      const box = $('results');
      if (!append) box.replaceChildren();
      rows.forEach((r) => box.append(card(r)));
      offset += rows.length;
      const total = box.querySelectorAll('.card').length;
      $('count').textContent = `${total} internship${total === 1 ? '' : 's'}${rows.length === PAGE ? ' (more available)' : ''}` +
        (siteStats && siteStats.last_crawl_at ? ` · last update ${fmt(siteStats.last_crawl_at)}` : '');
      $('more').hidden = rows.length < PAGE;
      if (!total) box.append(el('div', 'empty', await emptyMessage()));
      $('export').href = API + '/api/export.csv?' + params();
      $('linkedin').href = linkedinUrl();
    } catch (e) {
      $('status').textContent = 'Could not load internships right now. Please try again in a moment.';
    }
  }

  // Local app only (StageLink.exe / run.py): a button that searches the sources again.
  function showReport(s) {
    const box = $('report');
    box.replaceChildren();
    box.hidden = false;
    $('status').textContent = '';
    if (String(s.message || '').startsWith('error')) {
      box.append(el('h3', null, 'The search stopped with an error'), el('div', 'why', s.message));
      return;
    }
    const names = Object.keys(s.stats || {});
    const kept = names.reduce((n, k) => n + (s.stats[k].kept || 0), 0);
    box.append(el('h3', null, kept ? `Search finished: ${kept} internship${kept === 1 ? '' : 's'} added or updated.`
                                  : 'Search finished, but nothing was added.'));
    if (!names.length) box.append(el('div', 'why', 'No source is switched on in sources.yaml.'));
    const ul = el('ul');
    names.forEach((n) => {
      const st = s.stats[n], li = el('li');
      li.append(el('strong', null, n + ': '), document.createTextNode(`${st.kept} kept, ${st.pages} page${st.pages === 1 ? '' : 's'} read.`));
      ((s.explain && s.explain[n]) || []).forEach((t) => li.append(el('div', 'why', t)));
      ul.append(li);
    });
    box.append(ul);
    const hide = el('button', null, 'Hide this report');
    hide.type = 'button';
    hide.onclick = () => { box.hidden = true; };
    // plain text of the report in a box the visitor can select and copy by hand (no clipboard permission needed)
    const plain = [box.querySelector('h3').textContent];
    names.forEach((n) => {
      const st = s.stats[n];
      plain.push(`${n}: ${st.kept} kept, ${st.pages} pages read`, ...((s.explain && s.explain[n]) || []));
    });
    const ta = el('textarea', 'copybox');
    ta.readOnly = true; ta.rows = 6; ta.value = plain.join('\n');
    ta.setAttribute('aria-label', 'Report text to copy');
    ta.onfocus = () => ta.select();
    box.append(el('div', 'why', 'To send this report to Claude: click the box below, press Ctrl+A then Ctrl+C, and paste it in the chat.'), ta, hide);
  }

  // Local app: follow the running search second by second, then explain the result.
  function watchCrawl() {
    const btn = $('refresh'), started = Date.now();
    btn.disabled = true;
    $('report').hidden = true;
    $('status').textContent = 'Searching...';
    const tick = async () => {
      let s;
      try { s = await getJSON('/local/progress'); } catch (e) { setTimeout(tick, 1500); return; }
      if (s.running) {
        $('status').textContent = `Searching... ${s.message || ''} (${Math.round((Date.now() - started) / 1000)}s)`;
        setTimeout(tick, 1000);
        return;
      }
      btn.disabled = false;
      try { siteStats = await getJSON('/api/stats'); } catch (e) { /* ignore */ }
      await load();
      showReport(s);
    };
    tick();
  }

  function initAddDialog() {
    const dlg = $('add-dialog'), form = $('add-form'), err = $('add-error');
    $('add').hidden = false;
    $('add').onclick = () => { form.reset(); $('f-region').value = region; err.textContent = ''; dlg.showModal(); };
    $('add-cancel').onclick = () => dlg.close();
    $('f-fill').onclick = async () => {
      const r = await fetch('/local/parse', { method: 'POST', headers: { 'X-StageLink': '1', 'Content-Type': 'application/json' }, body: JSON.stringify({ text: $('f-paste').value }) });
      if (!r.ok) { err.textContent = 'Could not read that text.'; return; }
      const j = await r.json();
      $('f-title').value = j.title; $('f-org').value = j.organization; $('f-email').value = j.email; $('f-phone').value = j.phone;
      $('f-url').value = j.url; $('f-location').value = j.location; $('f-region').value = j.region; $('f-notes').value = j.notes;
      err.textContent = 'Check the fields, then Save.';
    };
    form.onsubmit = async (ev) => {
      ev.preventDefault();
      const body = {
        title: $('f-title').value, organization: $('f-org').value, email: $('f-email').value, phone: $('f-phone').value,
        url: $('f-url').value, location: $('f-location').value, region: $('f-region').value, notes: $('f-notes').value,
      };
      const r = await fetch('/local/add', { method: 'POST', headers: { 'X-StageLink': '1', 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
      if (r.ok) { dlg.close(); try { siteStats = await getJSON('/api/stats'); } catch (e) { /* ignore */ } await load(); $('status').textContent = 'Saved.'; }
      else { const j = await r.json().catch(() => ({})); err.textContent = j.error || 'Could not save.'; }
    };
  }

  async function initLocalRefresh() {
    if (API !== '') return;                       // published site: no button
    try { await getJSON('/local/status'); } catch (e) { return; }
    const btn = $('refresh');
    btn.hidden = false;
    initAddDialog();
    btn.onclick = async () => {
      btn.disabled = true;
      const r = await fetch('/local/refresh', { method: 'POST', headers: { 'X-StageLink': '1' } });
      if (r.ok || r.status === 409) watchCrawl();
      else { btn.disabled = false; $('status').textContent = 'Could not start the search.'; }
    };
    if (siteStats && siteStats.crawling) watchCrawl();
  }

  function initSkills() {
    const list = $('skills-list'), summary = $('skills-summary');
    const groups = {};
    (tax.skills || []).forEach((s) => { skillById[s.id] = s; (groups[s.group] = groups[s.group] || []).push(s); });
    Object.keys(groups).forEach((g) => {
      const fs = el('fieldset');
      fs.append(el('legend', null, g));
      groups[g].forEach((s) => {
        const lab = el('label', 'check');
        const cb = document.createElement('input');
        cb.type = 'checkbox'; cb.value = s.id;
        cb.onchange = () => {
          const n = list.querySelectorAll('input:checked').length;
          summary.textContent = n ? `Skills (${n} selected)` : 'Skills';
          load();
        };
        lab.append(cb, document.createTextNode(' ' + s.label));
        fs.append(lab);
      });
      list.append(fs);
    });
    const clear = el('button', 'btn', 'Clear skills');
    clear.type = 'button';
    clear.onclick = () => { list.querySelectorAll('input:checked').forEach((i) => { i.checked = false; }); summary.textContent = 'Skills'; load(); };
    list.append(clear);
  }

  function initProfile() {
    const dlg = $('profile-dialog'), form = $('profile-form');
    const ids = { name: 'p-name', studies: 'p-studies', phone: 'p-phone', period: 'p-period', about: 'p-about' };
    $('profile-open').onclick = () => {
      const me = readProfile();
      Object.entries(ids).forEach(([k, id]) => { $(id).value = me[k] || ''; });
      dlg.showModal();
    };
    $('p-cancel').onclick = () => dlg.close();
    form.onsubmit = (ev) => {
      ev.preventDefault();
      const me = {};
      Object.entries(ids).forEach(([k, id]) => { me[k] = $(id).value.trim(); });
      saveProfile(me);
      dlg.close();
      load();   // rebuild the cards so their e-mails use the new details
    };
  }

  async function init() {
    try {
      tax = await getJSON('/api/taxonomy');
    } catch (e) {
      $('status').textContent = 'Could not reach the server. Please try again in a moment.';
      return;
    }
    try { siteStats = await getJSON('/api/stats'); } catch (e) { /* the list still works without it */ }
    tax.programs.forEach((p) => (progById[p.id] = p));
    fill($('level'), tax.levels.map((l) => [l.id, l.label]), 'All levels');
    initSkills();
    initProfile();
    syncProgram();
    $('level').onchange = () => { syncProgram(); load(); };
    $('program').onchange = () => { syncTrack(); load(); };
    ['track', 'has_contact', 'strict_level', 'core_only'].forEach((id) => ($(id).onchange = () => load()));
    let t; $('q').oninput = () => { clearTimeout(t); t = setTimeout(() => load(), 300); };
    $('more').onclick = () => load(true);
    $('linkedin').href = linkedinUrl();
    load();
    initLocalRefresh();
  }
  init();
})();
