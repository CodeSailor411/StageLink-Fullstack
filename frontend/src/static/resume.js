const escapeText = value => String(value ?? '').replace(/[&<>"']/g, char => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
})[char]);

export function resumeSetup(dialog, api, update, render, finish) {
  let text = '';
  let proposal;
  let status = '';
  let pending;
  let action;
  let expanded = false;

  function cancel() {
    pending?.abort();
    pending = null;
  }

  function reset() {
    cancel();
    text = '';
    proposal = null;
    status = '';
    expanded = false;
  }

  function refresh() {
    render();
    dialog.querySelector('#resume-status')?.focus();
  }

  async function run(next, task) {
    cancel();
    const request = new AbortController();
    pending = request;
    action = next;
    expanded = true;
    status = '';
    proposal = null;
    if (action === 'extract') text = '';
    refresh();
    try {
      const result = await task(request.signal);
      if (pending !== request) return;
      if (action === 'extract') {
        text = result.text;
        status = 'Texte extrait. Relis-le avant de lancer l’analyse.';
      } else {
        text = '';
        proposal = result;
        const reasons = { key_missing: 'Clé Gemini absente', key_rejected: 'Clé Gemini refusée',
          quota: 'Quota Gemini atteint', model_missing: 'Modèle Gemini indisponible',
          request_rejected: 'Requête Gemini refusée', offline: 'Gemini est momentanément injoignable',
          invalid_response: 'La réponse de Gemini n’a pas passé la validation',
          no_offers: 'Aucune offre dans le pays et le type de projet sélectionnés' };
        status = result.mode === 'gemini' ?
          (result.specialty || result.skills.length ? 'Gemini a analysé le CV. Vérifie la proposition.' :
            'Gemini a analysé le CV. Aucun filtre supplémentaire ne correspond aux offres actuelles.') :
          [reasons[result.fallback], result.specialty || result.skills.length ?
            'Correspondances proposées à partir du catalogue.' : 'Aucun filtre supplémentaire trouvé.']
            .filter(Boolean).join('. ');
      }
    } catch (error) {
      if (pending === request) status = error.message || 'Analyse indisponible.';
    } finally {
      if (pending === request) {
        pending = null;
        refresh();
      }
    }
  }

  return {
    reset,
    cancel,
    input(event) {
      if (event.target.id !== 'resume-text') return;
      text = event.target.value;
      proposal = null;
      dialog.querySelector('.resume-proposal')?.remove();
    },
    file(file) {
      if (!file) return;
      expanded = true;
      if (file.size > 5 * 1024 * 1024 || !file.name.toLowerCase().endsWith('.pdf')) {
        proposal = null;
        status = 'Choisis un fichier PDF de 5 Mo maximum.';
        refresh();
      } else run('extract', signal => api.read(file, signal));
    },
    click(event, profile) {
      const button = event.target.closest('[data-resume]')?.dataset?.resume;
      if (button === 'recommend' && !pending) {
        expanded = true;
        if (text.trim().length < 20) {
          status = 'Importe le CV ou colle quelques lignes avant de lancer l’analyse.';
          refresh();
        } else {
          const input = text;
          run('recommend', signal => api.recommend(input, profile, signal));
        }
      }
      if (button === 'apply' && proposal) {
        update({ specialty: proposal.specialty, skill: dialog.querySelector('#resume-skill').value });
        finish();
      }
      if (button === 'remove') {
        expanded = true;
        update({ skill: '' });
        status = 'Compétence CV retirée du profil.';
        refresh();
      }
    },
    markup(profile) {
      const message = pending ? (action === 'extract' ? 'Extraction du texte…' : 'Recherche des filtres adaptés…') : status;
      const disabled = pending ? 'disabled' : '';
      return `<details class="orientation-resume" ${expanded ? 'open' : ''}>
        <summary><strong>Utiliser mon CV</strong><span>Facultatif</span></summary>
        <div class="orientation-resume-body">
          ${profile.skill ? `<p class="resume-saved">Filtre CV actuel <strong>${escapeText(profile.skill)}</strong>
            <button type="button" class="tab" data-resume="remove">Retirer</button></p>` : ''}
          <label class="resume-file">CV au format PDF <span>5 Mo · 8 pages max.</span>
            <input id="resume-file" type="file" accept=".pdf,application/pdf" ${disabled}>
          </label>
          <label for="resume-text">Texte à analyser</label>
          <textarea id="resume-text" rows="4" maxlength="8000" ${disabled}
            placeholder="Importe le PDF ou colle les passages utiles de ton CV.">${escapeText(text)}</textarea>
          <p class="resume-help">Le PDF est lu localement. En lançant l’analyse, tu envoies le texte affiché à Gemini.
            Tu peux retirer tes coordonnées ici. StageLink conserve seulement les filtres validés.</p>
          <button type="button" class="btn btn-outline" data-resume="recommend" ${disabled}>Analyser avec Gemini</button>
          ${message ? `<p id="resume-status" class="resume-status" role="status" tabindex="-1">${escapeText(message)}</p>` : ''}
          ${proposal && (proposal.specialty || proposal.skills.length) ? `<div class="resume-proposal">
            <strong>${proposal.mode === 'gemini' ? 'Suggestion Gemini' : 'Suggestion du catalogue'}</strong>
            ${proposal.cv_specialty && proposal.cv_specialty !== proposal.specialty ?
              `<p class="resume-help">Domaine du CV <strong>${escapeText(proposal.cv_specialty)}</strong>.
                Aucune offre dans ce domaine avec le pays et le type choisis.</p>` : ''}
            ${proposal.specialty ? `<span class="tag">${escapeText(proposal.specialty)}</span>` : ''}
            <label for="resume-skill">Compétence à filtrer</label>
            <select id="resume-skill"><option value="">Toutes les compétences (${proposal.count} offres)</option>
              ${proposal.skills.map(({ label, count }, index) =>
                `<option value="${escapeText(label)}" ${index === 0 ? 'selected' : ''}>${escapeText(label)} (${count} offres)</option>`).join('')}
            </select>
            <button type="button" class="btn btn-primary" data-resume="apply">Appliquer et voir les offres</button>
          </div>` : ''}
        </div>
      </details>`;
    },
  };
}
