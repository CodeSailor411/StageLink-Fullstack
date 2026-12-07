const PROFILE_KEY = 'stagelink:orientation-v1';

const specialties = [
  ['Imagerie médicale', 'IRM, scanner et analyse d’images'],
  ['Dispositifs médicaux', 'Conception, essais et validation'],
  ['Instrumentation biomédicale', 'Capteurs, signaux et métrologie'],
  ['Données de santé', 'Statistiques, data et IA'],
  ['Santé numérique', 'Logiciels, interfaces et e-santé'],
  ['Bioinformatique', 'Génomique et analyse du vivant'],
  ['Qualité et réglementation', 'Conformité et validation'],
  ['', 'Je veux explorer'],
];
const kinds = [['pfe', 'PFE'], ['stage', 'Stage'], ['', 'Les deux']];
const countries = [['TN', 'Tunisie'], ['FR', 'France'], ['', 'Les deux']];
const priorities = [
  ['learning', 'Compétences et outils'],
  ['missions', 'Missions proposées'],
  ['supervision', 'Qualité de l’encadrement'],
  ['advice', 'Candidature'],
  ['', 'Sans préférence'],
];
const choices = { specialty: specialties, kind: kinds, country: countries, priority: priorities };

function normalizedProfile(data = {}) {
  const profile = Object.fromEntries(Object.entries(choices).map(([key, options]) => [
    key, options.some(([value]) => value === data?.[key]) ? data[key] : '',
  ]));
  if (typeof data?.skill === 'string' && data.skill.trim() && data.skill.length <= 80) {
    profile.skill = data.skill.trim();
  }
  return profile;
}

export function readOrientation(storage) {
  try {
    const value = JSON.parse((storage ?? globalThis.localStorage).getItem(PROFILE_KEY));
    return value && typeof value === 'object' && !Array.isArray(value) ? normalizedProfile(value) : null;
  } catch {
    return null;
  }
}

export function writeOrientation(storage, value) {
  const profile = normalizedProfile(value);
  try {
    (storage ?? globalThis.localStorage).setItem(PROFILE_KEY, JSON.stringify(profile));
  } catch {
    // Preferences apply for this visit when browser storage is unavailable.
  }
  return profile;
}

export function orientationFilters(profile) {
  return profile ? { country: profile.country, kind: profile.kind, specialty: profile.specialty,
    ...(profile.skill ? { skill: profile.skill } : {}) } : {};
}

export function orientationSummary(profile) {
  if (!profile) return [];
  const label = (options, value) => options.find(([id]) => value && id === value)?.[1];
  return [profile.specialty, label(countries, profile.country), label(kinds, profile.kind),
    label(priorities, profile.priority), profile.skill].filter(Boolean);
}

const stages = [
  { name: 'Domaine', title: 'Qu’est-ce qui t’intéresse ?', lead: 'Choisis le domaine que tu veux explorer en priorité.' },
  { name: 'Projet', title: 'Quel est ton projet ?', lead: 'Indique le type d’offre et le pays qui te conviennent.' },
  { name: 'Priorité', title: 'Qu’est-ce qui compte le plus ?', lead: 'L’assistant mettra ce critère en avant dans ses réponses.' },
];

function optionGroup(field, legend, draft) {
  const isSpecialty = field === 'specialty';
  return `<fieldset class="orientation-group orientation-${field}">
    <legend>${legend}</legend>
    <div class="orientation-options">
      ${choices[field].map(([value, label]) => `<label class="orientation-option">
        <input type="radio" name="${field}" value="${value}" ${draft[field] === value ? 'checked' : ''}>
        <span><strong>${isSpecialty && value ? value : label}</strong>
          ${isSpecialty && value ? `<small>${label}</small>` : ''}</span>
      </label>`).join('')}
    </div>
  </fieldset>`;
}

export function orientationDialog(dialog, onDone, createResumeSetup) {
  let step = 0;
  let draft = normalizedProfile();
  let editing = false;
  const resume = createResumeSetup?.(dialog, values => {
    draft = normalizedProfile({ ...draft, ...values });
  }, () => render(), () => finish(draft, true));

  function render(backward = false) {
    const stage = stages[step];
    const last = step === stages.length - 1;
    let fields = optionGroup('specialty', 'Domaine', draft);
    if (step === 1) fields = optionGroup('kind', 'Type d’offre', draft) + optionGroup('country', 'Pays', draft);
    if (step === 2) fields = optionGroup('priority', 'Ta priorité', draft) + (resume?.markup(draft) || '');
    dialog.innerHTML = `<div class="orientation-layout">
      <aside class="orientation-rail">
        <div class="orientation-brand"><img src="/assets/stagelink-emblem-128.png" alt="" width="46" height="46">
          <span>Stage<span>Link</span></span></div>
        <ol class="orientation-progress" aria-label="Étapes">
          ${stages.map(({ name }, i) => `<li ${i === step ? 'aria-current="step"' : ''} ${i < step ? 'data-complete' : ''}>
            <span class="orientation-marker" aria-hidden="true">${i < step ? '✓' : i + 1}</span><span>${i === 2 ? name + ' et CV' : name}</span></li>`).join('')}
        </ol>
      </aside>
      <form class="orientation-form">
        <div class="orientation-topline"><span>Étape ${step + 1} sur ${stages.length}</span>
          <button type="button" class="tab orientation-skip" data-orientation-dismiss>${editing ? 'Fermer' : 'Passer'}</button></div>
        <div class="orientation-step ${backward ? 'orientation-backward' : ''}">
          <h2 id="orientation-title" tabindex="-1">${stage.title}</h2>
          <p>${stage.lead}</p>
          ${fields}
        </div>
        <div class="orientation-actions">
          ${step ? '<button class="btn btn-outline" type="button" data-orientation-back>Retour</button>' : '<span></span>'}
          <button class="btn btn-primary" type="submit">${last ? (editing ? 'Enregistrer' : 'Voir les offres') : 'Continuer'}
            <span aria-hidden="true">→</span></button>
        </div>
      </form>
    </div>`;
    if (dialog.open) dialog.querySelector('#orientation-title').focus({ preventScroll: true });
  }

  function finish(profile, fromResume = false) {
    resume?.reset();
    dialog.close();
    if (resume) dialog.replaceChildren();
    if (profile) onDone(profile, editing, fromResume);
  }

  function dismiss() {
    finish(editing ? null : normalizedProfile());
  }

  dialog.addEventListener('change', event => {
    const { id, name, value, files } = event.target;
    if (id === 'resume-file') resume?.file(files?.[0]);
    if (['specialty', 'kind', 'country'].includes(name) && draft[name] !== value) {
      delete draft.skill;
      resume?.reset();
    }
    if (Object.hasOwn(choices, name)) draft = normalizedProfile({ ...draft, [name]: value });
  });
  dialog.addEventListener('input', event => resume?.input(event));
  dialog.addEventListener('submit', event => {
    event.preventDefault();
    draft = normalizedProfile({ ...draft, ...Object.fromEntries(new FormData(event.target)) });
    if (step === stages.length - 1) finish(draft);
    else {
      step += 1;
      render();
    }
  });
  dialog.addEventListener('click', event => {
    resume?.click(event, draft);
    if (event.target.closest('[data-orientation-dismiss]')) dismiss();
    if (event.target.closest('[data-orientation-back]') && step) {
      resume?.cancel();
      step -= 1;
      render(true);
    }
  });
  dialog.addEventListener('cancel', event => {
    event.preventDefault();
    dismiss();
  });
  return {
    open(profile) {
      if (dialog.open) return;
      step = 0;
      editing = Boolean(profile);
      draft = normalizedProfile(profile);
      render();
      dialog.showModal();
      dialog.querySelector('#orientation-title').focus({ preventScroll: true });
    },
  };
}
