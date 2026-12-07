import { orientationDialog, orientationFilters, orientationSummary, readOrientation, writeOrientation } from './orientation.js';
import { resumeSetup } from './resume.js';

const API = window.STAGELINK_API || '';
const paths = {
  grid: '<rect x="3" y="3" width="7" height="7" rx="1.4"/><rect x="14" y="3" width="7" height="7" rx="1.4"/><rect x="3" y="14" width="7" height="7" rx="1.4"/><rect x="14" y="14" width="7" height="7" rx="1.4"/>',
  spark: '<path d="M12 2 14.6 9.4 22 12l-7.4 2.6L12 22l-2.6-7.4L2 12l7.4-2.6L12 2Z"/>',
  review: '<path d="M21 11a7 7 0 0 1-7 7H9l-5 3v-5a7 7 0 0 1 7-12h3a7 7 0 0 1 7 7Z"/><path d="M8 10h8m-8 4h5"/>',
  bookmark: '<path d="M6 4h12v17l-6-4-6 4Z"/>',
  search: '<circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 5 5"/>',
  pin: '<path d="M19 10c0 5-7 11-7 11s-7-6-7-11a7 7 0 1 1 14 0Z"/><circle cx="12" cy="10" r="2"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  arrow: '<path d="M4 12h15m-6-6 6 6-6 6"/>',
  back: '<path d="M20 12H5m6 6-6-6 6-6"/>',
  info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5m0-8h.01"/>',
  external: '<path d="M13 4h7v7m0-7-9 9m7 0v6a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h6"/>',
  close: '<path d="m6 6 12 12M18 6 6 18"/>',
  add: '<path d="M12 5v14M5 12h14"/>',
};
const routes = [
  ['catalogue', 'Catalogue', 'grid'],
  ['assistant', 'Assistant', 'spark'],
  ['experiences', 'Expériences', 'review'],
  ['favoris', 'Favoris', 'bookmark'],
];
const icons = name => `<svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${paths[name]}</svg>`;
const main = document.querySelector('main');
const dialog = document.querySelector('#dialog');
const nav = document.querySelector('#navigation');
const toast = document.querySelector('#toast');
const escape = value => String(value ?? '').replace(/[&<>"']/g, char => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
})[char]);
let favorites = new Set();
try {
  const saved = JSON.parse(localStorage.getItem('stagelink:favorites') || '[]');
  if (Array.isArray(saved)) favorites = new Set(saved.filter(value => typeof value === 'string'));
} catch {
  // The catalog remains available when browser storage is disabled.
}
const selected = new Set();
const knownOffers = new Map();
const countries = { TN: 'Tunisie', FR: 'France', BE: 'Belgique', CH: 'Suisse', CA: 'Canada',
  DE: 'Allemagne', MA: 'Maroc', GB: 'Royaume-Uni', OTHER: 'Autre destination' };
const emptyFilters = () => ({ q: '', kind: '', city: '', specialty: '', skill: '', country: '',
  focus: '', availability: '', sort: '' });
let filters = emptyFilters();
let preferences = readOrientation();
const onboarding = orientationDialog(document.querySelector('#orientation-dialog'), savePreferences,
  (dialog, update, render, finish) => resumeSetup(dialog, {
    read: (file, signal) => api('/api/resume/extract', file, { signal, type: 'application/pdf' }),
    recommend: (text, preferences, signal) => api('/api/resume/recommend', { text, preferences }, { signal }),
  }, update, render, finish));
let currentPage = 1;
let routeVersion = 0;
let catalogVersion = 0;
let liveVersion = 0;
let toastTimer;
let chat = null;
let chatContext = null;
let questionDraft = '';
let detailReturn = 'catalogue';
let assistantOffer = null;
let lastPage = '';

function applyPreferences() {
  filters = { ...emptyFilters(), ...orientationFilters(preferences) };
  currentPage = 1;
}

function savePreferences(values, editing, fromResume) {
  preferences = writeOrientation(undefined, values);
  applyPreferences();
  chat = null;
  chatContext = null;
  assistantOffer = null;
  if (fromResume && activePage() !== 'catalogue') location.hash = 'catalogue';
  else renderRoute();
  if (fromResume || editing) message(fromResume ? 'Filtres du CV appliqués.' : 'Préférences enregistrées.');
}

function prefersReducedMotion() {
  return window.matchMedia('(prefers-reduced-motion: reduce)').matches;
}

function message(text) {
  clearTimeout(toastTimer);
  toast.textContent = text;
  toast.hidden = false;
  toastTimer = setTimeout(() => { toast.hidden = true; }, 3200);
}

async function api(path, data, { signal, type = 'application/json' } = {}) {
  const options = data === undefined ? {} : {
    method: 'POST', headers: { 'Content-Type': type },
    body: type === 'application/json' ? JSON.stringify(data) : data, signal,
  };
  const response = await fetch(API + path, options);
  const body = await response.json();
  if (!response.ok) throw new Error(body.error || 'La requête a échoué.');
  return body;
}

function remember(offers) {
  for (const offer of offers) knownOffers.set(offer.id, offer);
}

function activePage() {
  const hash = location.hash.slice(1);
  if (/^offre\/[1-9][0-9]{0,17}$/.test(hash)) return hash;
  return routes.some(([key]) => key === hash) ? hash : 'catalogue';
}

function updateNav(page) {
  const key = page.startsWith('offre/') ? 'catalogue' : page;
  nav.innerHTML = routes.map(([id, label, symbol]) =>
    `<a href="#${id}" ${id === key ? 'aria-current="page"' : ''}>${icons(symbol)}<span>${label}</span></a>`).join('');
  document.querySelector('#breadcrumb').textContent = key === page ?
    routes.find(([id]) => id === key)[1] : 'Fiche d’offre';
}

function empty(title, text, extra = '') {
  return `<div class="empty"><h3>${escape(title)}</h3><p>${escape(text)}</p>${extra}</div>`;
}

function heading(title, text) {
  return `<div class="section-title"><h1>${escape(title)}</h1><p>${escape(text)}</p></div>`;
}

function badges(offer) {
  return `<div class="badges"><span class="badge ${offer.kind}">${offer.kind === 'pfe' ? 'PFE' : 'Stage'}</span>
    ${offer.focus === 'core' ? '<span class="badge">Biomédical & santé</span>' : ''}
    ${offer.expired ? '<span class="badge closed">Clôturée</span>' : ''}</div>`;
}

function meta(offer) {
  const place = offer.city === 'Non précisée' ? offer.country_name : `${offer.city}, ${offer.country_name}`;
  return `<div class="meta"><span>${icons('pin')}${escape(place)}</span>
    ${offer.duration ? `<span>${icons('clock')}${escape(offer.duration)}</span>` : ''}</div>`;
}

function souvenir(offer, withText = false) {
  return `<button type="button" class="${withText ? 'btn btn-outline' : 'icon-btn'}" data-favorite="${offer.id}"
    aria-label="Favori · ${escape(offer.title)}" aria-pressed="${favorites.has(offer.id)}">${icons('bookmark')}
    ${withText ? '<span>Favori</span>' : ''}</button>`;
}

function tags(skills) {
  return `<div class="tags">${skills.map(skill => `<span class="tag">${escape(skill)}</span>`).join('')}</div>`;
}

function card(offer) {
  const initials = offer.organization.split(/\s+/).slice(0, 2).map(word => word[0]).join('').toUpperCase();
  const href = `#offre/${offer.id}`;
  return `<article class="card">
    <div class="card-top"><span class="org-icon ${offer.kind === 'stage' ? 'alt' : ''}" aria-hidden="true">${escape(initials)}</span>
    <span class="org">${escape(offer.organization)}</span>${souvenir(offer)}</div>
    ${badges(offer)}
    <h3><a href="${href}">${escape(offer.title)}</a></h3>
    <p>${escape(offer.summary)}</p>
    ${meta(offer)}${tags(offer.skills)}
    <div class="card-footer"><a class="text-link" href="${href}">Voir la fiche ${icons('arrow')}</a>
    <label class="compare-check"><input type="checkbox" aria-label="Comparer · ${escape(offer.title)}"
      data-compare="${offer.id}" ${selected.has(offer.id) ? 'checked' : ''}> Comparer</label></div>
  </article>`;
}

function offerGrid(offers) {
  return `<div class="grid">${offers.map(card).join('')}</div>`;
}

function options(values, current) {
  return values.map(([value, label]) =>
    `<option value="${escape(value)}" ${value === current ? 'selected' : ''}>${escape(label)}</option>`).join('');
}

function facetSelect(name, label, values) {
  return `<select name="${name}" aria-label="${label}">
    ${options([['', label], ...values.map(value => [value, name === 'country' ? countries[value] : value])], filters[name])}</select>`;
}

function tabs() {
  return [['', 'Toutes'], ['pfe', 'PFE'], ['stage', 'Stages']].map(([value, label]) =>
    `<button type="button" class="tab" data-kind="${value}" aria-pressed="${filters.kind === value}">${label}</button>`).join('');
}

function filterForm(facets) {
  return `<form id="filters" class="filters" role="search">
    <div class="filter-row"><label class="search-box">${icons('search')}
      <input type="search" name="q" maxlength="180" value="${escape(filters.q)}" aria-label="Rechercher une offre"
        placeholder="Rechercher par sujet, outil ou organisme"></label>
      <button class="btn btn-primary" type="submit">Rechercher</button></div>
    <div class="filter-row">${facetSelect('country', 'Tous les pays', facets.country)}
      ${facetSelect('specialty', 'Spécialité', facets.specialty)}
      ${facetSelect('city', 'Ville', facets.city)}${facetSelect('skill', 'Compétence', facets.skill)}
      <select name="focus" aria-label="Domaine">${options([['', 'Tous les domaines'],
        ['core', 'Biomédical & santé'], ['related', 'Disciplines connexes']], filters.focus)}</select></div>
    <div class="heading-row"><div class="tabs" aria-label="Type d’offre">${tabs()}</div>
      <select name="availability" aria-label="Disponibilité">${options([['', 'Offres récentes ou en cours'],
        ['all', 'Inclure les archives']], filters.availability)}</select>
      <button class="tab" type="button" data-reset>Réinitialiser</button></div>
  </form>`;
}

function filteredQuery() {
  return new URLSearchParams([...Object.entries(filters).filter(([, value]) => value), ['page', currentPage]]).toString();
}

function liveMarkup(state, refresh = false) {
  if (!state?.sources.length) return '';
  const checked = state.sources.filter(source => source.checkedAt);
  const failed = state.sources.filter(source => source.phase === 'error');
  const recent = checked.map(source => source.checkedAt).sort().at(-1);
  const time = recent ? new Intl.DateTimeFormat('fr', {hour: '2-digit', minute: '2-digit'}).format(new Date(recent)) : '';
  const text = state.running ? 'Collecte Web en cours' : state.added ? 'Collecte terminée' :
    failed.length && failed.length === checked.length ? 'Sources en ligne indisponibles' :
    checked.length ? 'Sources vérifiées' : 'Collecte en attente';
  const additions = `${state.added} nouvelle${state.added === 1 ? '' : 's'} offre${state.added === 1 ? '' : 's'}`;
  const info = state.running ? additions : [state.added ? additions : '', time ? 'dernière vérification à ' + time : '']
    .filter(Boolean).join(' · ');
  const manual = state.manual || {};
  const manualText = { empty: 'Aucune nouvelle offre vérifiée ne correspond aux filtres.',
    error: 'Impossible de vérifier les sources pour cette recherche.',
    running: 'Recherche d’une nouvelle offre…' };
  const outcome = manual.phase === 'added' && /^\d+$/.test(manual.offerId) ?
    `<a href="#offre/${manual.offerId}" class="text-link">Voir la nouvelle offre</a>` : manualText[manual.phase] || '';
  return `<div class="live-summary"><div role="status">
    <span class="live-indicator ${state.running ? 'in-progress' : ''}" aria-hidden="true"></span>
    <strong>${text}</strong> ${info ? `<span class="form-status">· ${info}</span>` : ''}</div>
    ${refresh ? `<button class="btn btn-outline" type="button" data-refresh-live
      ${manual.phase === 'running' ? 'disabled' : ''}>Chercher 1 nouvelle offre</button>` : ''}</div>
    ${refresh && outcome ? `<p class="form-status" role="status">${outcome}</p>` : ''}
    ${refresh && state.nextRunAt ? '<p class="form-status">Collecte automatique toutes les 5 min.</p>' : ''}
    ${checked.length ? `<details class="live-details"><summary>Détail par source</summary>
      <ul>${state.sources.map(source => `<li><strong>${escape(source.name)}</strong>
        ${escape(source.reason || (source.phase === 'running' ? 'Collecte en cours' :
          `${source.checked} fiches lues · ${source.added} nouvelles`))}</li>`).join('')}</ul></details>` : ''}`;
}

function renderLive(state, selector) {
  const target = document.querySelector(selector);
  if (!target) return;
  const open = target.querySelector('details')?.open;
  const markup = liveMarkup(state, selector === '#live-catalog');
  if (target.dataset.liveMarkup === markup) return;
  target.dataset.liveMarkup = markup;
  const focused = target.contains(document.activeElement) && document.activeElement.hasAttribute('data-refresh-live');
  target.innerHTML = markup;
  if (focused) target.querySelector('[data-refresh-live]')?.focus({ preventScroll: true });
  if (open && target.querySelector('details')) target.querySelector('details').open = true;
}

function watchLive(country, initial, selector, onNew) {
  const token = ++liveVersion;
  const persistent = selector === '#live-catalog' && !!initial?.sources.length;
  let previous = initial?.revision ?? initial?.indexed ?? 0;
  if (initial) renderLive(initial, selector);
  if (initial && !initial.running && initial.manual?.phase !== 'running' && !persistent) return;
  let emptyPolls = 0;
  async function poll() {
    if (token !== liveVersion || !document.querySelector(selector)?.isConnected) return;
    try {
      const updated = await api('/api/live?' + new URLSearchParams({ country }));
      if (token !== liveVersion) return;
      renderLive(updated, selector);
      const revision = updated.revision ?? updated.indexed;
      if (revision !== previous) {
        previous = revision;
        if (onNew) await onNew();
      }
      const running = updated.running || updated.manual?.phase === 'running';
      if (!running && !persistent && (updated.sources.some(source => source.checkedAt) || ++emptyPolls >= 5)) return;
      setTimeout(poll, running ? 1400 : 8000);
    } catch {
      if (persistent) setTimeout(poll, 8000);
    }
  }
  setTimeout(poll, initial?.running || initial?.manual?.phase === 'running' || !initial ? 1000 : 8000);
}

function resultsMarkup({ offers, total, page = 1, pages = 1 }) {
  return `<div class="results-bar">
    <span role="status"><strong>${total}</strong> offre${total === 1 ? '' : 's'}</span>
    <select id="sort" aria-label="Trier les offres">${options([['', 'Priorité au biomédical'], ['recent', 'Plus récentes']], filters.sort)}</select>
    </div>${offers.length ? offerGrid(offers) : empty('Aucune offre trouvée', 'Tu peux élargir la recherche.',
      '<button class="btn btn-outline empty-action" type="button" form="filters" data-reset>Voir toutes les offres</button>')}
    ${pages > 1 ? `<nav class="pagination" aria-label="Pages du catalogue">
      <button class="btn btn-outline" data-page="${page - 1}" ${page <= 1 ? 'disabled' : ''}>Précédente</button>
      <span>Page ${page} sur ${pages}</span>
      <button class="btn btn-outline" data-page="${page + 1}" ${page >= pages ? 'disabled' : ''}>Suivante</button></nav>` : ''}
    <div id="compare-slot"></div>`;
}

async function showCatalog(version) {
  const results = await api('/api/catalog?' + filteredQuery() + '&live=1');
  if (version !== routeVersion) return;
  remember(results.offers);
  main.innerHTML = `<section class="hero">
    <div class="hero-content"><h1>Trouve ton stage.<br><em>Choisis ce que tu vas apprendre.</em></h1>
    <p>Explore des offres sourcées en génie biomédical, santé numérique et disciplines connexes, en Tunisie et en France.</p>
    <a class="btn btn-mint" href="#assistant">${icons('spark')} Interroger l’assistant</a></div>
    <div class="hero-art" aria-hidden="true"><i class="orbit"></i><i class="orbit"></i><i class="orbit"></i>
      <span class="orb-core"><img src="/assets/stagelink-emblem-128.png" width="47" height="47" alt=""></span>
      <i class="orb-dot"></i><i class="orb-dot"></i><i class="orb-dot"></i></div>
    </section>
    <section class="catalogue" aria-labelledby="catalog-title">
      <div class="section-title"><h2 id="catalog-title">Explorer les offres</h2></div>
      ${filterForm(results.facets)}
      <section class="live-panel" id="live-catalog" aria-label="Actualisation du catalogue"></section>
      <div id="results">${resultsMarkup(results)}</div>
    </section>`;
  renderCompareBar();
  watchLive(filters.country, results.live, '#live-catalog', refreshLiveResults);
}

function refreshLiveResults() {
  return refreshCatalog({ collect: false, animate: false });
}

async function refreshCatalog({ collect = true, animate = true } = {}) {
  const results = document.querySelector('#results');
  if (!results) return;
  const version = ++catalogVersion;
  if (collect) ++liveVersion;
  results.setAttribute('aria-busy', 'true');
  try {
    const data = await api('/api/catalog?' + filteredQuery() + (collect ? '&live=1' : ''));
    if (version !== catalogVersion || !results.isConnected) return;
    remember(data.offers);
    results.classList.toggle('quiet-refresh', !animate);
    results.innerHTML = resultsMarkup(data);
    renderCompareBar();
    const form = document.querySelector('#filters');
    if (form) {
      for (const name of ['country', 'specialty', 'city', 'skill']) {
        const labels = { country: 'Tous les pays', specialty: 'Spécialité', city: 'Ville', skill: 'Compétence' };
        const items = data.facets[name];
        form.elements[name].innerHTML = options([['', labels[name]], ...items.map(value =>
          [value, name === 'country' ? countries[value] : value])], filters[name]);
      }
    }
    if (collect) watchLive(filters.country, data.live, '#live-catalog', refreshLiveResults);
  } catch (error) {
    if (version === catalogVersion && results.isConnected) message(error.message);
  } finally {
    if (version === catalogVersion) results.removeAttribute('aria-busy');
  }
}

function renderCompareBar() {
  const slot = document.querySelector('#compare-slot');
  if (!slot) return;
  slot.innerHTML = selected.size ? `<div class="compare-bar"><span>${selected.size} / 3 offres sélectionnées</span>
    <div class="compare-actions"><button type="button" data-clear-compare class="btn btn-outline">Effacer</button>
    <button type="button" data-open-compare class="btn btn-mint" ${selected.size < 2 ? 'disabled' : ''}>Comparer les offres</button></div>
    </div>` : '';
}

function openDialog(title, content) {
  dialog.innerHTML = `<div class="heading-row"><h2 id="dialog-title">${escape(title)}</h2>
    <button type="button" class="icon-btn" data-close aria-label="Fermer">${icons('close')}</button></div>${content}`;
  dialog.setAttribute('aria-labelledby', 'dialog-title');
  if (!dialog.open) dialog.showModal();
}

function compare() {
  const offers = Array.from(selected, id => knownOffers.get(id)).filter(Boolean);
  const rows = [
    ['Organisme', offer => offer.organization], ['Type', offer => offer.kind === 'pfe' ? 'PFE' : 'Stage'],
    ['Localisation', offer => offer.city], ['Durée', offer => offer.duration],
    ['Compétences', offer => offer.skills.join(', ')], ['Apprentissages', offer => offer.learning],
    ['Encadrement', offer => offer.supervision], ['Source', offer => offer.source_title],
  ];
  openDialog('Comparer les offres', `<div class="table-scroll"><table>
    <thead><tr><th scope="col">Critère</th>${offers.map(offer => `<th scope="col">${escape(offer.title)}
    ${offer.demo ? '<br><span class="badge demo">Démo</span>' : ''}</th>`).join('')}</tr></thead><tbody>
    ${rows.map(([label, value]) => `<tr><th scope="row">${label}</th>${offers.map(offer =>
      `<td>${escape(value(offer) || 'Non précisé')}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`);
}

function dateLabel(value) {
  return new Intl.DateTimeFormat('fr-TN', { dateStyle: 'long', timeZone: 'UTC' }).format(new Date(value));
}

function external(url, label) {
  return `<a class="text-link" href="${escape(url)}" target="_blank" rel="noopener noreferrer">${label} ${icons('external')}</a>`;
}

function reviewCard(review, withOffer = false) {
  return `<article class="panel review-item">
    <div class="heading-row"><strong>${escape(review.author)} <small>· Promotion ${review.year}</small></strong>
      ${review.demo ? '<span class="badge demo">Démo</span>' : ''}</div>
    ${withOffer ? `<p><a class="text-link" href="#offre/${review.offer_id}">${escape(review.title)} ${icons('arrow')}</a></p>` : ''}
    <p><strong>Missions</strong> ${escape(review.missions)}</p><p><strong>Outils</strong> ${escape(review.tools)}</p>
    <p><strong>Encadrement</strong> ${escape(review.supervision)}</p><p><strong>Conseil</strong> ${escape(review.advice)}</p>
  </article>`;
}

async function showDetail(page, version) {
  const id = page.split('/')[1];
  const { offer, reviews } = await api(`/api/offers/${id}`);
  if (version !== routeVersion) return;
  remember([offer]);
  main.innerHTML = `<div class="detail">
    <a class="text-link back" href="#${detailReturn}">${icons('back')} Retour à ${detailReturn === 'favoris' ? 'mes favoris' :
      detailReturn === 'experiences' ? 'la liste des expériences' : detailReturn === 'assistant' ? 'l’assistant' : 'l’exploration'}</a>
    <section class="panel">${badges(offer)}
      <h1 class="detail-title">${escape(offer.title)}</h1>
      <p class="org">${escape(offer.organization)} · ${escape(offer.specialty)}</p>
      ${meta(offer)}<p class="description">${escape(offer.summary)}</p>${tags(offer.skills)}
      <div class="detail-actions">${souvenir(offer, true)}
        ${offer.application_url && !offer.expired ? `<a class="btn btn-primary" href="${escape(offer.application_url)}"
          target="_blank" rel="noopener noreferrer">Candidater à la source ${icons('external')}</a>` : ''}
        <button class="btn btn-outline" type="button" data-ask-offer="${offer.id}">${icons('spark')} Interroger l’assistant</button>
      </div>
    </section>
    <div class="detail-grid">
      <section class="panel"><h2>Missions proposées</h2><p>${escape(offer.missions || 'Information absente de la fiche source.')}</p>
      <h2>Ce que tu vas apprendre</h2><p>${escape(offer.learning || 'Information absente de la fiche source.')}</p>
      <h2>Encadrement</h2><p>${escape(offer.supervision || 'Information absente de la fiche source.')}</p></section>
      <aside class="panel source-info"><h2>Fiche source</h2><p>${escape(offer.source_title)}<br>${escape(offer.source_locator)}</p>
        ${offer.published || offer.deadline ? `<p>${offer.published ? `Publication · ${dateLabel(offer.published)}` : ''}
          ${offer.published && offer.deadline ? '<br>' : ''}
          ${offer.deadline ? `Date limite · ${dateLabel(offer.deadline)}` : ''}</p>` : ''}
        ${offer.source_url ? external(offer.source_url, 'Ouvrir la source') : ''}
        ${offer.verified_at ? `<p>Source consultée · ${dateLabel(offer.verified_at)}</p>` : ''}
        ${offer.starts_at ? `<p>Début indiqué · ${dateLabel(offer.starts_at)}</p>` : ''}
        ${!offer.deadline && !offer.expired ? '<p>Date de clôture à confirmer auprès de l’organisme.</p>' : ''}
        ${!offer.application_url ? '<p>Coordonnées de candidature absentes de la fiche source.</p>' : ''}
      </aside>
    </div>
    <section class="review-list"><div class="heading-row"><h2>Retours d’expérience</h2>
      <button class="btn btn-outline" type="button" data-review="${offer.id}">${icons('add')} Partager un retour</button></div>
      ${reviews.length ? reviews.map(review => reviewCard(review)).join('') :
        empty('Aucun retour publié', 'Tu peux partager ton expérience avec les prochaines promotions.')}</section>
    </div>`;
}

async function showFavorites(version) {
  const replies = await Promise.allSettled([...favorites].filter(id => /^[1-9][0-9]*$/.test(id))
    .map(id => api('/api/offers/' + id)));
  if (version !== routeVersion) return;
  const saved = replies.flatMap(result => result.status === 'fulfilled' ? [result.value.offer] : []);
  remember(saved);
  main.innerHTML = heading('Mes favoris', 'Retrouve les offres enregistrées sur cet appareil.') +
    (saved.length ? offerGrid(saved) : empty('Aucun favori', 'Enregistre une offre depuis le catalogue.',
      '<a class="text-link" href="#catalogue">Explorer les offres</a>')) + '<div id="compare-slot"></div>';
  renderCompareBar();
}

async function showExperiences(version) {
  const { reviews } = await api('/api/reviews');
  if (version !== routeVersion) return;
  main.innerHTML = heading('Retours d’expérience', 'Missions, outils, encadrement et conseils des anciennes promotions.') +
    `<div class="review-list">${reviews.length ? reviews.map(review => reviewCard(review, true)).join('') :
      empty('Aucun retour publié', 'Tu peux proposer un témoignage depuis une fiche d’offre.')}</div>`;
}

function showReviewForm(id) {
  const year = new Date().getFullYear();
  const formFields = [['missions', 'Missions réalisées'], ['tools', 'Outils utilisés'],
    ['supervision', 'Qualité de l’encadrement'], ['advice', 'Conseil de candidature']];
  openDialog('Partager ton expérience', `<form id="review-form" class="review-form">
    <input type="hidden" name="offer_id" value="${id}">
    <div class="split"><label>Prénom ou pseudonyme<input name="author" required maxlength="80"></label>
      <label>Promotion<input name="year" type="number" min="2000" max="${year}" value="${year}" required></label></div>
    ${formFields.map(([name, label]) => `<label>${label}<textarea name="${name}" maxlength="800" required></textarea></label>`).join('')}
    <p class="form-status">Ton témoignage sera relu avant publication. Évite les coordonnées et les informations confidentielles.</p>
    <button class="btn btn-primary" type="submit">Envoyer pour modération</button>
    <p class="form-status" role="status" id="review-status"></p></form>`);
}

function renderAnswer() {
  const target = document.querySelector('#answer');
  if (!target) return;
  if (!chat) {
    target.innerHTML = '';
    return;
  }
  const modes = { rag: 'Synthèse Gemini', synthese: 'Synthèse des annonces', aucune: 'Aucune source' };
  const failures = {quota: 'Quota Gemini atteint.', key_rejected: 'Clé Gemini refusée.',
    model_missing: 'Modèle Gemini indisponible.', offline: 'La connexion Gemini a échoué.',
    request_rejected: 'Gemini a rejeté la demande.', invalid_response: 'La réponse Gemini n’a pas passé la validation.'};
  target.innerHTML = `<section class="panel answer"><div class="heading-row"><h2>Réponse</h2>
    <span class="mode">${modes[chat.mode] || ''}</span></div>
    ${chat.fallback ? `<p class="form-status">${failures[chat.fallback] || 'Gemini indisponible.'}
      La réponse utilise directement les annonces.</p>` : ''}
    ${chat.mode === 'aucune' && chat.live?.running ?
      '<p class="form-status">La collecte continue. Tu peux relancer la question après la vérification des sources.</p>' : ''}
    ${chat.paragraphs.map(paragraph => `<p>${escape(paragraph.text)}${paragraph.sources.map(id =>
      `<a class="citation" href="#source-${id}" data-citation="${id}" aria-label="Ouvrir la source ${id}">[${id}]</a>`).join('')}</p>`).join('')}
    ${chat.sources.length ? `<div class="source-list"><strong>Sources et extraits</strong>
      ${chat.sources.map(source => `<details id="source-${source.id}">
         <summary>[${source.id}] ${escape(source.offerTitle || source.title)}</summary>
        <p>${escape(source.locator)}</p><p>${escape(source.excerpt)}</p><div class="source-links">
        <a class="text-link" href="#offre/${source.offerId}">Fiche StageLink ${icons('arrow')}</a>
        ${source.url ? external(source.url, 'Document d’origine') : ''}</div></details>`).join('')}</div>` : ''}
    </section>`;
}

function showAssistant() {
  const profile = orientationSummary(preferences);
  const examples = profile.length ? ['Quels projets me recommandes-tu ?', 'Quelles compétences ?', 'Comment candidater ?'] :
    ['Quels PFE en data santé sont disponibles en France ?', 'Des PFE en instrumentation biomédicale en Tunisie ?',
      'Quels stages en imagerie médicale à Orsay ?'];
  main.innerHTML = `<div class="assistant-page"><div class="assistant-heading">
    <span class="assistant-mark">${icons('spark')}</span>
    ${heading('Assistant StageLink', 'Pose une question sur les missions, l’encadrement ou les outils. Consulte les sources citées.')}</div>
    <section class="panel">
    ${profile.length ? `<div class="assistant-preferences">
      <span>Ton profil</span><div class="tags">${profile.map(value => `<span class="tag">${escape(value)}</span>`).join('')}</div>
      <button type="button" class="tab" data-open-orientation>Modifier</button></div>` : ''}
    <form id="ask-form" class="ask-form"><label for="question">Ta question</label>
      ${assistantOffer ? `<div class="heading-row"><span class="tag">Fiche · ${escape(assistantOffer.title)}</span>
        <button class="tab" type="button" data-clear-scope>Rechercher dans tout le corpus</button></div>` : ''}
      <textarea id="question" name="question" rows="3" required maxlength="450"
        placeholder="Ex. Quels sont les PFE en imagerie médicale en France ?">${escape(questionDraft)}</textarea>
      <div class="heading-row"><select name="country" aria-label="Pays de recherche">${options(
        [['', preferences?.country ? `Pays du profil · ${countries[preferences.country]}` : 'Tous les pays'],
          ['TN', 'Tunisie'], ['FR', 'France']], assistantOffer?.country || '')}</select>
        <button class="btn btn-primary" type="submit">${icons('spark')} Poser la question</button></div>
       <p id="model-status" class="form-status" role="status">Vérification de Gemini…</p>
      <p id="ask-status" class="form-status" role="status"></p>
    </form>
    <div class="suggestions">${examples.map(example => `<button type="button" data-suggestion="${escape(example)}">${escape(example)}</button>`).join('')}</div>
    </section><section class="live-panel" id="live-assistant" aria-label="Collecte Web"></section>
    <div id="answer" aria-live="polite"></div></div>`;
  renderAnswer();
  const status = document.querySelector('#model-status');
  api('/api/assistant/status?check=1').then(result => {
    if (!status.isConnected) return;
    const launcher = result.desktop ? 'StageLink.exe --configure-key' : 'START-IA.bat';
    const states = { ready: `Gemini prêt · ${result.model}`, configured: `Gemini configuré · ${result.model}`,
      key_missing: `Synthèse des annonces · lance ${launcher} pour configurer Gemini.`,
      key_rejected: 'Clé Gemini refusée.', quota: 'Quota Gemini atteint.',
      offline: 'Gemini est momentanément injoignable.', model_missing: 'Modèle Gemini indisponible.',
      request_rejected: 'Vérification Gemini refusée.' };
    status.textContent = states[result.state] || '';
  }).catch(() => { status.textContent = 'État du modèle indisponible'; });
}

async function renderRoute({ focus = true } = {}) {
  const page = activePage();
  if (lastPage && !lastPage.startsWith('offre/') && page.startsWith('offre/')) detailReturn = lastPage;
  lastPage = page;
  const version = ++routeVersion;
  ++catalogVersion;
  ++liveVersion;
  if (dialog.open) dialog.close();
  updateNav(page);
  main.setAttribute('aria-busy', 'true');
  main.classList.remove('route-entry');
  main.innerHTML = '<div class="loading" role="status">Chargement…</div>';
  if (focus) {
    window.scrollTo(0, 0);
    main.focus({ preventScroll: true });
  }
  try {
    if (page === 'catalogue') await showCatalog(version);
    else if (page === 'assistant') showAssistant();
    else if (page === 'experiences') await showExperiences(version);
    else if (page === 'favoris') await showFavorites(version);
    else await showDetail(page, version);
  } catch (error) {
    if (version === routeVersion) {
      main.innerHTML = empty('Impossible de charger cette page', error.message,
        '<a class="text-link" href="#catalogue">Retour au catalogue</a>');
    }
  } finally {
    if (version === routeVersion) {
      main.removeAttribute('aria-busy');
      main.classList.add('route-entry');
    }
  }
}

function captureFilters(form) {
  currentPage = 1;
  for (const [key, value] of new FormData(form)) filters[key] = value.trim();
}

async function submitQuestion(form) {
  const data = new FormData(form);
  const button = form.querySelector('button[type="submit"]');
  const status = form.querySelector('#ask-status');
  questionDraft = data.get('question').trim();
  if (!questionDraft) {
    status.textContent = 'Écris une question pour rechercher dans le corpus.';
    return;
  }
  button.disabled = true;
  status.classList.remove('error');
  status.textContent = 'Recherche des sources pertinentes…';
  watchLive(data.get('country') || '', null, '#live-assistant');
  chat = null;
  renderAnswer();
  try {
    const result = await api('/api/ask', {
      question: questionDraft, context: chatContext, preferences, live: true,
      filters: { country: data.get('country'), offer_id: assistantOffer?.id || '' },
    });
    if (!form.isConnected) return;
    chat = result;
    chatContext = result.context;
    renderAnswer();
    watchLive(result.context?.country || '', result.live, '#live-assistant');
    status.textContent = '';
  } catch (error) {
    status.classList.add('error');
    status.textContent = error.message;
  } finally {
    button.disabled = false;
  }
}

async function submitReview(form) {
  const data = Object.fromEntries(new FormData(form));
  data.year = Number(data.year);
  const status = form.querySelector('#review-status');
  const button = form.querySelector('button[type="submit"]');
  button.disabled = true;
  status.classList.remove('error');
  try {
    await api('/api/reviews', data);
    if (form.isConnected && dialog.open) dialog.close();
    message('Témoignage envoyé. Il est en attente de modération.');
  } catch (error) {
    status.classList.add('error');
    status.textContent = error.message;
  } finally {
    button.disabled = false;
  }
}

function updateFavorite(button) {
  const id = button.dataset.favorite;
  const added = !favorites.has(id);
  if (added) favorites.add(id);
  else favorites.delete(id);
  try {
    localStorage.setItem('stagelink:favorites', JSON.stringify([...favorites]));
  } catch {
    message('Stockage désactivé. Les favoris durent le temps de cette visite.');
  }
  button.setAttribute('aria-pressed', String(added));
  if (activePage() === 'favoris') renderRoute({ focus: false });
}

document.addEventListener('submit', event => {
  const form = event.target;
  if (form.id === 'filters') {
    event.preventDefault();
    captureFilters(form);
    refreshCatalog();
  } else if (form.id === 'ask-form') {
    event.preventDefault();
    submitQuestion(form);
  } else if (form.id === 'review-form') {
    event.preventDefault();
    submitReview(form);
  }
});

document.addEventListener('change', event => {
  const input = event.target;
  if (input.dataset.compare) {
    if (input.checked && selected.size >= 3) {
      input.checked = false;
      message('Tu peux comparer trois offres à la fois.');
      return;
    }
    if (input.checked) selected.add(input.dataset.compare);
    else selected.delete(input.dataset.compare);
    renderCompareBar();
  } else if (input.id === 'sort') {
    currentPage = 1;
    filters.sort = input.value;
    refreshCatalog();
  } else if (input.matches('#filters select')) {
    captureFilters(input.form);
    refreshCatalog();
  }
});

document.addEventListener('click', event => {
  const target = event.target.closest('button, [data-citation], .skip');
  if (!target) return;
  const data = target.dataset;
  if (target.matches('.skip')) {
    event.preventDefault();
    main.focus();
  } else if ('openOrientation' in data) {
    onboarding.open(preferences);
  } else if (data.favorite) {
    updateFavorite(target);
  } else if ('kind' in data) {
    captureFilters(target.form);
    filters.kind = data.kind;
    target.parentElement.querySelectorAll('[data-kind]').forEach(button =>
      button.setAttribute('aria-pressed', String(button === target)));
    refreshCatalog();
  } else if ('reset' in data) {
    filters = emptyFilters();
    currentPage = 1;
    for (const field of target.form.querySelectorAll('input, select')) field.value = '';
    target.form.querySelectorAll('[data-kind]').forEach(button =>
      button.setAttribute('aria-pressed', String(button.dataset.kind === '')));
    refreshCatalog();
  } else if ('page' in data) {
    currentPage = Number(data.page);
    refreshCatalog({ collect: false }).then(() => document.querySelector('#catalog-title')?.scrollIntoView({
      behavior: prefersReducedMotion() ? 'auto' : 'smooth',
    }));
  } else if ('refreshLive' in data) {
    target.disabled = true;
    const version = routeVersion;
    const { country } = filters;
    api('/api/live/refresh', filters).then(state => {
      if (version !== routeVersion || country !== filters.country) return;
      watchLive(country, state, '#live-catalog', refreshLiveResults);
      if (state.manual?.phase === 'added') refreshLiveResults();
    }).catch(error => message(error.message)).finally(() => {
      if (target.isConnected) target.disabled = false;
    });
  } else if ('clearCompare' in data) {
    selected.clear();
    document.querySelectorAll('[data-compare]').forEach(input => { input.checked = false; });
    renderCompareBar();
  } else if ('openCompare' in data) {
    compare();
  } else if ('close' in data) {
    dialog.close();
  } else if (data.review) {
    showReviewForm(data.review);
  } else if (data.askOffer) {
    assistantOffer = knownOffers.get(data.askOffer);
    chatContext = null;
    questionDraft = 'Quelles missions et quelles compétences cette offre permet-elle de développer ?';
    chat = null;
    location.hash = 'assistant';
  } else if ('clearScope' in data) {
    assistantOffer = null;
    questionDraft = document.querySelector('#question').value;
    showAssistant();
    document.querySelector('#question').focus();
  } else if (data.suggestion) {
    chatContext = null;
    if (assistantOffer) {
      assistantOffer = null;
      showAssistant();
    }
    const field = document.querySelector('#question');
    field.value = data.suggestion;
    field.focus();
  } else if (data.citation) {
    event.preventDefault();
    const source = document.getElementById('source-' + data.citation);
    source.open = true;
    source.querySelector('summary').focus();
  }
});

window.addEventListener('hashchange', () => renderRoute());
if (!preferences && activePage() === 'catalogue') {
  updateNav('catalogue');
  onboarding.open(null);
} else {
  applyPreferences();
  renderRoute({ focus: Boolean(location.hash) });
}
