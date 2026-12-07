# StageLink

StageLink réunit des stages et PFE en génie biomédical, instrumentation, imagerie, santé numérique et disciplines connexes. Le catalogue couvre la Tunisie et la France. Il s’appuie sur des annonces d’origine, des catalogues publics et les retours étudiants approuvés.

## Démarrer sous Windows

Ouvre `START-PILOT.bat` et va sur [StageLink](http://127.0.0.1:8000/pilote/). Le catalogue et la synthèse des annonces fonctionnent avec Python 3.11+ et SQLite FTS5, sans paquet Python à installer.

```powershell
python backend/catalog_cli.py serve --pilot
```

Le corpus livré contient **50 annonces réelles consultées le 7 décembre 2026**, dont **12 en Tunisie** et **38 en France**. Certaines références Inria proviennent de la liste officielle et renvoient à la page de l’annonce. Les fiches indiquent leur source, les dates publiées et le lien de candidature quand il est disponible. Vérifie auprès de l’organisme si la date de clôture est inconnue.

Les anciennes fiches de démonstration et leurs témoignages sont masqués lors de la migration. Les annonces expirées selon leur date limite ou leur date de démarrage et les fiches anciennes sans date sont retirées de la recherche courante. L’option **Inclure les archives** permet de retrouver ces fiches. Une échéance manquante apparaît comme une date à confirmer.

### Sources

| Famille | Exemples |
| --- | --- |
| Tunisie | [Neobionics](https://worko.tn/offres/pfe-2027-development-of-eit-neural-electrodes-with-ai-interf-mx5dtp4w1f), [MedCalc](https://www.thetunisianengineers.com/companies/medcalc), [Axia Solutions](https://pfebooks.com/stages/plateforme-sante-teleconsultation-prediagnostic-axia-solutions-tunis/), [Worko Santé](https://worko.tn/emploi/secteur-sante) |
| France | [Inria](https://jobs.inria.fr/public/classic/fr/offres?filtre=stage-recherche), [SFBI](https://www.sfbi.fr/emplois/offres-en-cours), [Health Data Hub](https://www.health-data-hub.fr/emplois), [ERBC](https://careers.erbc-group.com/2026/12/04/stagiaire-metrologie-instrumentation/) |

## Collecte Web automatique et manuelle

Le serveur lance une collecte au démarrage puis toutes les cinq minutes, tant qu'il tourne. Les recherches dans le catalogue et l'assistant peuvent aussi déclencher une collecte ciblée. Le catalogue ouvert actualise ses résultats après l'indexation, en conservant les filtres.

Les sources configurées sont SFBI, Inria, Worko Santé, Tanitjobs Stages et Axia Solutions. Le bouton **Chercher 1 nouvelle offre** arrête sa collecte dès qu'une offre publique, active, inédite et compatible avec les filtres est ajoutée. Si la recherche se termine sans résultat, le catalogue affiche le statut. Chaque passage respecte robots.txt et limite le nombre de pages. Les échecs automatiques sont visibles sous **Détail par source**.

```powershell
python backend/catalog_cli.py refresh
python backend/catalog_cli.py refresh --source SFBI
```

Le collecteur lit les listes publiques et les fiches d’origine, utilise la structure JSON-LD si elle est présente et écrit dans la base partagée. Les URL canoniques servent au dédoublonnage. Un site qui refuse la visite ou ne répond pas laisse le catalogue existant disponible. Le collecteur historique reste accessible avec `python backend/refresh.py` après installation de ses dépendances.

Le catalogue et le collecteur partagent le fichier SQLite historique. Les migrations gardent les identifiants des fiches et indexent les textes dans FTS5. La recherche par pays s applique avant le classement par pertinence, et le catalogue privilégie le biomédical. Le site d’origine et le collecteur Flask restent accessibles avec `python -m pip install -r backend/requirements.txt jinja2` puis `python run.py --pilot`.

## Assistant Gemini

Au premier accès au catalogue, l’accueil **Mes préférences** propose de choisir un domaine, un type d’offre, un pays et une priorité. Les choix sont facultatifs, conservés dans le navigateur et modifiables depuis le bouton **Mes préférences**.

Le domaine, le pays et le type préremplissent le catalogue. L’assistant utilise ces choix pour classer les annonces et mettre en avant les missions, les compétences, l’encadrement ou la candidature. Une demande explicite sur un autre pays ou type d’offre prend le dessus. Les animations suivent le réglage **Réduire les animations** du système.

À l’étape **Priorité et CV**, ouvre **Utiliser mon CV** et importe un PDF avec texte sélectionnable (5 Mo, 8 pages maximum). Tu peux relire, modifier ou coller le texte avant de sélectionner **Analyser avec Gemini**. StageLink masque les e-mails et les numéros reconnus avant la requête. Le PDF et le texte ne sont pas conservés par StageLink. Le domaine et la compétence que tu valides préremplissent le catalogue aux prochaines visites et aident l’assistant à classer les offres. Si Gemini est indisponible, StageLink cherche les compétences nommées dans le catalogue.

Sous Windows, `START-IA.bat` installe le lecteur PDF au besoin. Pour les autres lancements depuis les sources, installe-le avec `python -m pip install -r backend/requirements-pdf.txt`. Le build Windows embarque ce lecteur.

**Appliquer et voir les offres** enregistre la proposition du CV et ouvre le catalogue filtré en un clic. Si la spécialité du CV manque dans le pays et le type choisis, StageLink distingue le domaine reconnu du filtre voisin proposé. Une compétence vérifiée peut être présélectionnée même si une seule annonce correspond. L'assistant et l'analyse du CV utilisent la même configuration Gemini.

Ouvre [StageLink avec Gemini](http://127.0.0.1:8001/pilote/) après avoir lancé `START-IA.bat`. Si aucune clé n’est configurée, le lanceur la demande en saisie masquée. Sous Windows, StageLink l’enregistre avec DPAPI dans le contexte du compte qui l’a saisie et la relit aux lancements suivants. La clé est disponible auprès de [Google AI Studio](https://aistudio.google.com/app/apikey).

Le modèle par défaut est `gemini-3.5-flash-lite`. StageLink envoie la question et les extraits des annonces publiques retenues à Gemini. Les témoignages restent traités par StageLink. L’interface affiche **Synthèse Gemini** lorsqu’une génération aboutit. Si la clé est refusée, si le quota est dépassé ou si Google est injoignable, le bandeau de réponse explique l’échec et affiche la synthèse des annonces.

Essaie « Quels PFE en data puis-je trouver en France ? », puis « Et pour les dates ? ». L’assistant conserve les critères de suivi et vérifie que chaque citation fournie par Gemini correspond à une annonce transmise. Pour les déploiements, configure `GEMINI_API_KEY` côté serveur. `STAGELINK_GEMINI_MODEL` permet de changer le modèle et `STAGELINK_LIVE=0` de désactiver les requêtes Web automatiques.

```powershell
python backend/catalog_cli.py serve --pilot --gemini --port 8001
python backend/catalog_cli.py configure-key
python backend/catalog_cli.py assistant-status --check
```

[API Gemini](https://ai.google.dev/api/generate-content) · [Sortie structurée](https://ai.google.dev/gemini-api/docs/structured-output)

## Construire StageLink.exe

Sur Windows avec Python 3.11 ou plus, double-clique sur `BUILD-EXE.bat`. Le premier build installe PyInstaller dans un environnement isolé dans `build`. Le lanceur construit `dist\StageLink.exe` puis exécute son autocontrôle des ressources et de SQLite.

```powershell
python build_exe.py --check
python build_exe.py --use-local-key
.\dist\StageLink.exe --selftest
.\dist\StageLink.exe --check-gemini
```

L’EXE ouvre le catalogue et son API sur une adresse de boucle locale. Il utilise le profil Windows pour conserver la base de données entre les démarrages. La base du projet peut être reprise avec `--db chemin\vers\internships.db`. Une fois construit, l’EXE s’exécute sans Python installé.

La clé et la base de travail restent en dehors du binaire. Si le build est lancé depuis le projet configuré, `--use-local-key` rend la configuration chiffrée disponible dans le profil Windows après l’autocontrôle, en conservant une configuration de profil déjà présente. Sur un autre compte ou depuis une copie neuve, `StageLink.exe --configure-key` permet de saisir la clé sans l’afficher.

[Ressources et chemins d’exécution PyInstaller](https://pyinstaller.org/en/stable/runtime-information.html)

## Importer et modérer

Les fichiers [Markdown](backend/catalog_data/modele-import.md) et [JSON](backend/catalog_data/offres-verifiees.json) contiennent la structure attendue. Pour un PDF, relève la page et les champs d’origine. L’import valide tout le lot avant écriture. Les témoignages restent en attente jusqu’à approbation.

```powershell
python backend/catalog_cli.py import chemin/vers/catalogue.md
python backend/catalog_cli.py reviews
python backend/catalog_cli.py moderate 4 approve
```

Passe `--db chemin/vers/base.db` avant la sous-commande pour utiliser une base dédiée.

## Vérifier

```powershell
python -m unittest discover -s backend/tests -p test_catalog.py -v
node --check frontend/src/static/pilot.js
node --test frontend/tests/orientation.test.mjs
```

Les tests couvrent la collecte déclenchée par une recherche, l’indexation qui suit, le contrat Gemini, le contrôle des citations, le quota, les migrations et la modération. Pour une recette connectée, vérifie la clé avec `assistant-status --check` et lance une actualisation par source.

## Documentation du collecteur biomédical


```
stagelink/
├── run.py + START-*.bat/.command   One-click local launcher;  build_exe.py + BUILD-EXE.bat  make StageLink.exe
├── backend/    JSON API + crawler (Python/Flask, SQLite).  Deploy as a small web service.
├── frontend/   Static website (HTML/CSS/JS).               Deploy to any static host.
├── LICENSE     Proprietary, all rights reserved to StageLink
├── NOTICE      Third-party licences and logo provenance
└── .github/workflows/refresh.yml   Optional daily crawl trigger
```

The two halves only talk through the API: the website calls `https://api.your-domain/api/...`.

## Quick start (on your own computer)

1. Install Python 3.10+ from python.org (on Windows tick **"Add Python to PATH"**).
2. Unzip, then **double-click `START-WINDOWS.bat`** (Windows) or **`START-MAC-LINUX.command`** (Mac/Linux; on Mac, if it is
   blocked, right-click, Open). Or in a terminal: `python run.py`.
3. Your browser opens on the site. The first start installs what is missing, builds the site and looks for internships
   (a few minutes). Close the window to stop. `python run.py --crawl` searches again later.

The Windows package starts the catalogue and live-search pilot. See [Construire StageLink.exe](#construire-stagelinkexe) for the current packaging workflow.

Publishing for real (separate website + server) is described further down.

## If the site shows no internships

The list is only as full as the database, and the database starts **empty**: nothing appears until a crawl has run.

1. Run `cd backend && python refresh.py`. It prints a report per source and, when a source gives nothing,
   **why** (robots.txt refusal, no posting links recognised, or pages read but none was a biomedical internship).
2. The API also starts one crawl by itself when the database is empty (`CRAWL_ON_EMPTY=1`, default).
3. Offers from sites the crawler cannot read can be added by link:
   `python add_url.py https://example.com/stage-biomedical --region tunisia`
   (or `POST /api/admin/add` with the admin token).
4. The site tells visitors whether nothing was collected yet, nothing was found, or the filters are too narrow.

Expect a **small list**. General job boards carry few biomedical internships (on the Tanitjobs "Stage" page, none of the
first 15 offers was biomedical when checked). The best results come from sources close to your field: hospitals,
device distributors, pharma/biotech companies, faculty and school boards. Add them in `backend/sources.yaml`.

## Run it locally

```bash
# 1. API  (http://127.0.0.1:8000)
cd backend
pip install -r requirements.txt
ALLOWED_ORIGINS=http://127.0.0.1:8080 ADMIN_TOKEN=dev-token python -m flask --app wsgi run --port 8000
python refresh.py                      # crawl once and read the report

# 2. Website  (http://127.0.0.1:8080)
cd ../frontend
pip install jinja2
python build.py                        # reads site.json, writes dist/
python -m http.server 8080 -d dist
```

Tests (offline): `cd backend && python tests/test_offline.py && python tests/test_api.py`

## How an offer is judged

An offer is kept when it is an **internship** (stage / PFE / internship in the title or URL, or repeated in the text)
**and** it either contains a biomedical keyword or matches one of your programmes or tracks (for example embedded
electronics for the GBM embedded track). Offers matching only a programme, without a biomedical keyword, are shown
with a **Related field** tag; the "Biomedical keywords only" box hides them. Keywords live in `backend/finder/taxonomy.py`.
The level (licence / prep / master) is guessed from words like *licence*, *master*, *PFE*.

## Publish it

**Website** (`frontend/`): edit `site.json` (domain, `api_base`, e-mail, company details), run `python build.py`,
upload `dist/` to Netlify, Cloudflare Pages or any static host. Netlify and Cloudflare read `dist/_headers`
(security headers + CSP); on other hosts copy those headers into their settings. Use a domain at the root
(`www.your-domain`), because the pages use root-relative links.

**API** (`backend/`): build and run the `Dockerfile` on Render, Fly.io, Railway or a VPS, and set:

| variable | value |
|---|---|
| `ALLOWED_ORIGINS` | your website origin, e.g. `https://www.your-domain` |
| `ADMIN_TOKEN` | long random secret (`python -c "import secrets; print(secrets.token_urlsafe(48))"`) |
| `DB_PATH` | `/data/internships.db`, with a **persistent volume** mounted on `/data` |

Serve it over HTTPS. Keep the data fresh with the GitHub workflow (`POST /api/admin/refresh` daily; add repo secrets
`API_URL` and `ADMIN_TOKEN`) or run `python refresh.py` on a schedule.

API: `GET /api/postings` (`region`, `level`, `program`, `track`, `q`, `has_contact`, `strict_level`, `core_only`, `limit` ≤ 200, `offset`),
`GET /api/stats`, `GET /api/taxonomy`, `GET /api/export.csv`, `GET /api/health`; admin: `POST /api/admin/refresh`,
`POST /api/admin/add`, `GET /api/admin/status` (includes the per-source explanation).
Protections: CORS limited to your site, admin token, per-IP rate limit, CSV formula neutralising, CSP on the site,
and the add-by-link endpoint refuses private/local addresses (SSRF).

## Brand and legal

Colours come from the logo (`frontend/src/static/style.css`, between the `BRAND-TOKENS` markers). The full brand kit
(logos, colours, rules, instructions for Claude) is the separate `stagelink-brand-kit.zip`.
Included: copyright notice and proprietary `LICENSE`, `NOTICE`, Terms / Privacy / Legal notice pages, footer on every page.
These are templates, not legal advice. Before launch:

1. **Fill every placeholder in `frontend/site.json`** (highlighted on the legal pages; `build.py` warns about them).
2. **Have a lawyer review the legal pages** (Tunisian Organic Law 2004-63, INPDP declaration, a French version).
3. **Check the name and the logo.** Search INNORPI (Tunisia) and the WIPO Global Brand Database for "StageLink". The logo file
   looks AI-generated (its file name says Gemini): check that tool's terms for commercial use, and note that copyright in
   AI-generated images is uncertain, so trademark registration matters more.
4. **Scraped data is not yours.** Crawl only sources whose terms and robots.txt allow it, keep the source link on each card,
   and answer removal requests (the Terms explain how).
5. **Keep the repository private.**

## Status

Tested: backend unit/API tests (robots handling, link patterns, relevance, diagnostics, add-by-link safeguards) and a
real-browser run of both pages (light, dark, phone, empty database). **Not tested:** crawling the live sites (the build
environment cannot reach them) and the Docker image build. Verified by opening the pages: the Tanitjobs "Stage" and
Keejob "Stage/PFE" listing pages. **Not verified:** how their individual posting pages are laid out, and these sites'
robots.txt. Run `python refresh.py` once and read its report. The International window has no working source yet.

## Search button, reports and LinkedIn

- **Search for new internships** now shows what it is doing live (current source + seconds elapsed) and ends with a report per source: how many internships were kept and, if none, *why* (site unreachable, robots.txt, no links recognised, none relevant) with the first real error message.
- **Search on LinkedIn** opens LinkedIn Jobs in a new tab with your current filters as the search (internship type, Tunisia for the Tunisia window). You use your own account; StageLink does not read LinkedIn (its terms forbid automated collection and it requires login).
- **Add an internship** (local app) saves an offer you found yourself (LinkedIn, a poster, a friend) with subject, organisation, contacts and link, so it appears in the filters.

## More sources, paste-to-fill

- `sources.yaml` supports `type: json_api` (a public JSON job feed). **Arbeitnow (Europe)** is added as the first International source; it is unverified live, so run the search and read the report.
- "Add an internship" has a paste box: paste a LinkedIn post or any offer text, press *Fill in*, check, Save.
- Fixed: the list is no longer cached by the browser in the local app, so new internships appear right after a search or an add.

## Skills filter and Apply

- **Skills:** about 25 skills (Python, MATLAB, FPGA, DICOM, ISO 13485, PCR...) are detected in each offer from keywords in `backend/finder/taxonomy.py` (`SKILLS`, edit freely). The "Skills" menu on both windows shows offers matching **any** ticked skill; cards show the skills found. Existing databases are upgraded and back-filled automatically; a new search fills them from the full offer text.
- **Apply:** each card has **Apply by e-mail** (when a contact address was found) which opens the student's own mail app with a ready message in French (Tunisia) or English (International), filled from "My application details" (kept only in the browser). The student attaches the CV. Without an address the button opens the original posting. StageLink does not receive, store or forward applications; that would need accounts, CV storage, and employer consent, a separate project with legal duties (INPDP / GDPR).
