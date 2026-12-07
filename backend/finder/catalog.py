import json
import re
import sys
import unicodedata
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import urlsplit

from . import db
from .classifier import classify
from .documents import read_sources
from .taxonomy import SKILLS


OFFER_FIELDS = (
    "id", "title", "organization", "kind", "specialty", "city", "duration",
    "skills", "summary", "missions", "learning", "supervision", "source_title",
    "source_locator", "source_url", "application_url", "published", "deadline", "demo",
    "country", "focus", "starts_at", "verified_at",
)
OPTIONAL = {"duration", "learning", "supervision", "source_locator", "source_url", "application_url",
            "published", "deadline", "starts_at", "verified_at"}
COUNTRIES = {"TN": "Tunisie", "FR": "France", "BE": "Belgique", "CH": "Suisse", "CA": "Canada",
             "DE": "Allemagne", "MA": "Maroc", "GB": "Royaume-Uni", "OTHER": "Autre destination"}
FOCUSES = {"core": "Biomédical & santé", "related": "Disciplines connexes", "other": "Autres spécialités"}
STOP = set("""
a ai afin au aux avec ce ces cette c comme comment combien d dans de des du elle en est et faire il j je
l la le les leur leurs lequel mais me mes moi mon ne nos notre nous on ou par pas pendant peut plus pour
propose proposez qu que quel quelle quelles quels qui recherche s sa se ses si son sur t ta tes ton tu un
une vos votre vous y trouver cherche offre offres sujet sujets disponible disponibles savoir veux voudrais
puis puisje existe trouve permettre permet est-ce ce ceci cela
""".split())
SYNONYMS = {
    "data": ("données", "biostatistique", "bioinformatique", "analyse statistique"),
    "donnees": ("data", "biostatistique", "bioinformatique"),
    "biomedical": ("biomédicale", "medtech", "dispositif médical", "santé", "bioinformatique"),
    "imagerie": ("image", "segmentation", "irm", "radiologie", "microscopie", "tomographie"),
    "irm": ("mri", "imagerie cérébrale"),
    "maintenance": ("maintenance biomédicale", "métrologie", "qualification", "équipements"),
    "instrumentation": ("métrologie", "capteur", "acquisition", "électrode"),
    "biostatistique": ("biostatistiques", "données", "statistiques"),
    "ia": ("intelligence", "machine learning", "llm"),
    "ai": ("ia", "intelligence", "machine learning"),
    "informatique": ("logiciel", "développement"),
    "web": ("frontend", "backend", "react", "interface"),
    "securite": ("cybersécurité", "soc"),
    "cyber": ("cybersécurité", "soc"),
    "embarque": ("embarqué", "stm32", "iot"),
    "tunis": ("ariana", "ben arous", "manouba"),
}
TECHNOLOGIES = {
    r"(?<!\w)c\+\+(?!\w)": "cplusplus",
    r"(?<!\w)c\#(?!\w)": "csharp",
    r"(?<!\w)\.net\b": "dotnet",
    r"\bnode\.js\b": "nodejs",
}
INFLECTIONS = {"energie": ("energetique",), "energetique": ("energie",)}


def normalized(value):
    return "".join(
        char for char in unicodedata.normalize("NFKD", value.casefold())
        if not unicodedata.combining(char)
    )


def words(value):
    return re.findall(r"[^\W_]+", normalized(index_text(value)))


def index_text(value):
    for pattern, alias in TECHNOLOGIES.items():
        value = re.sub(pattern, alias, value, flags=re.IGNORECASE)
    return value


def query_terms(value):
    if value.strip() in ("C", "R"):
        return [value.lower()]
    tokens = dict.fromkeys(word for word in words(value) if word not in STOP and len(word) > 1)
    return list(tokens)[:20]


def fts_query(terms, *, expand=False, strict=False):
    def search_term(term):
        quoted = '"' + term + '"'
        return quoted + ("*" if " " not in term and len(term) >= 4 else "")

    groups = []
    for term in terms:
        alternatives = [term, *INFLECTIONS.get(term, ())]
        if expand:
            alternatives.extend(SYNONYMS.get(term, ()))
        groups.append("(" + " OR ".join(map(search_term, alternatives)) + ")")
    return (" AND " if strict else " OR ").join(groups)


def clean_text(record, key, *, limit=1500, optional=False):
    value = record.get(key, "")
    if not isinstance(value, str):
        raise ValueError(f"Le champ « {key} » doit être du texte.")
    value = value.strip()
    if len(value) > limit or (not value and not optional):
        raise ValueError(f"Champ « {key} » invalide (maximum {limit} caractères).")
    return value


def clean_url(value):
    if not value:
        return value
    if any(char.isspace() or ord(char) < 32 or char == "\\" for char in value):
        raise ValueError("Adresse web invalide.")
    try:
        parsed = urlsplit(value)
        port = parsed.port
    except ValueError as error:
        raise ValueError("Adresse web invalide.") from error
    if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password or port == 0:
        raise ValueError("Seuls les liens web HTTP(S) publics sont acceptés.")
    return value


def validate_offer(record):
    if not isinstance(record, dict):
        raise ValueError("Chaque offre doit être un objet.")
    record = {"country": "TN", "focus": "other", **record}
    offer = {
        field: clean_text(record, field, limit=2500 if field in ("missions", "learning") else 900,
                          optional=field in OPTIONAL)
        for field in OFFER_FIELDS if field not in ("skills", "demo")
    }
    skills = record.get("skills")
    if not isinstance(skills, list) or len(skills) > 20:
        raise ValueError("Une offre accepte jusqu’à 20 compétences.")
    offer["skills"] = list(dict.fromkeys(clean_text({"skill": item}, "skill", limit=45) for item in skills))
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,75}", offer["id"]):
        raise ValueError("Identifiant d’offre invalide.")
    if offer["kind"] not in ("pfe", "stage"):
        raise ValueError("Le type d’offre doit être pfe ou stage.")
    if offer["country"] not in COUNTRIES or offer["focus"] not in FOCUSES:
        raise ValueError("Pays ou domaine d’offre invalide.")
    for field in ("source_url", "application_url"):
        offer[field] = clean_url(offer[field])
    demo = record.get("demo", False)
    if not isinstance(demo, bool):
        raise ValueError("Le champ « demo » doit être un booléen.")
    offer["demo"] = demo
    if not demo and not offer["source_url"] and not offer["source_locator"]:
        raise ValueError("Une offre réelle exige un lien d’origine ou une référence de document.")
    if demo and offer["application_url"]:
        raise ValueError("Une offre de démonstration ne peut pas accepter de candidature.")
    for field in ("published", "deadline", "starts_at", "verified_at"):
        if offer[field]:
            try:
                iso = date.fromisoformat(offer[field]).isoformat()
            except ValueError as error:
                raise ValueError(f"Date « {field} » invalide. Utiliser AAAA-MM-JJ.") from error
            if iso != offer[field]:
                raise ValueError(f"Date « {field} » invalide. Utiliser AAAA-MM-JJ.")
    if offer["published"] and offer["deadline"] and offer["deadline"] < offer["published"]:
        raise ValueError("La date limite précède la publication.")
    return offer


SCHEMA = """
CREATE TABLE IF NOT EXISTS catalog_details (
    posting_id INTEGER PRIMARY KEY REFERENCES postings(id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK(kind IN ('pfe', 'stage')),
    specialty TEXT NOT NULL,
    skills TEXT NOT NULL,
    duration TEXT NOT NULL,
    summary TEXT NOT NULL,
    missions TEXT NOT NULL,
    learning TEXT NOT NULL,
    supervision TEXT NOT NULL,
    source_title TEXT NOT NULL,
    source_locator TEXT NOT NULL,
    source_url TEXT NOT NULL,
    application_url TEXT NOT NULL,
    demo INTEGER NOT NULL CHECK(demo IN (0, 1)),
    country TEXT NOT NULL DEFAULT 'TN',
    focus TEXT NOT NULL DEFAULT 'other',
    starts_at TEXT NOT NULL DEFAULT '',
    verified_at TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS catalog_reviews (
    id INTEGER PRIMARY KEY,
    posting_id INTEGER NOT NULL REFERENCES postings(id) ON DELETE CASCADE,
    author TEXT NOT NULL,
    year INTEGER NOT NULL,
    missions TEXT NOT NULL,
    tools TEXT NOT NULL,
    supervision TEXT NOT NULL,
    advice TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('pending', 'approved', 'rejected')),
    created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_catalog_review_status ON catalog_reviews(posting_id, status);
CREATE VIEW IF NOT EXISTS catalog_postings AS
SELECT p.id, p.title, COALESCE(NULLIF(p.organization, ''), 'Non précisé') AS organization,
       COALESCE(d.kind, CASE WHEN lower(p.title) LIKE '%pfe%' OR lower(p.title) LIKE '%fin d%'
                            OR lower(p.title) LIKE '%m2%'
                            THEN 'pfe' ELSE 'stage' END) AS kind,
       COALESCE(d.specialty, 'Génie biomédical et filières associées') AS specialty,
       COALESCE(NULLIF(p.location, ''), 'Non précisée') AS city, p.region,
       COALESCE(d.country, NULLIF(p.country, ''),
                CASE WHEN p.region = 'tunisia' THEN 'TN'
                     WHEN lower(p.location) LIKE '%france%' OR lower(p.location) LIKE '%, fr'
                     THEN 'FR' ELSE 'OTHER' END) AS country,
       COALESCE(d.focus, CASE WHEN p.score >= 1 THEN 'core'
                             WHEN p.programs != '' THEN 'related' ELSE 'other' END) AS focus,
       COALESCE(d.duration, '') AS duration, d.skills, p.skills AS taxonomy_skills,
       COALESCE(d.summary, p.snippet, '') AS summary, COALESCE(d.missions, p.full_description, '') AS missions,
       COALESCE(d.learning, '') AS learning, COALESCE(d.supervision, '') AS supervision,
       COALESCE(d.source_title, p.source, 'Offre collectée') AS source_title,
       COALESCE(d.source_locator, '') AS source_locator,
       COALESCE(d.source_url, p.url) AS source_url, COALESCE(d.application_url, p.url) AS application_url,
       COALESCE(p.posted_at, '') AS published, COALESCE(p.deadline, '') AS deadline,
       COALESCE(d.starts_at, '') AS starts_at, COALESCE(d.verified_at, '') AS verified_at,
       COALESCE(d.demo, 0) AS demo, p.scraped_at
FROM postings p LEFT JOIN catalog_details d ON d.posting_id = p.id
WHERE (p.url NOT LIKE 'document:%' OR d.posting_id IS NOT NULL)
AND coalesce(d.demo, 0) = 0;
CREATE VIRTUAL TABLE IF NOT EXISTS catalog_fts USING fts5(
    title, organization, kind, specialty, city, skills, details,
    tokenize='unicode61 remove_diacritics 2'
);
"""

INDEX_COLUMNS = "(rowid, title, organization, kind, specialty, city, skills, details)"
INDEX_QUERY = """
SELECT id, title, organization, kind, specialty, city,
       replace(replace(replace(replace(lower(coalesce(skills, taxonomy_skills, '')),
           'c++', 'cplusplus'), 'c#', 'csharp'), '.net', 'dotnet'), 'node.js', 'nodejs'),
       coalesce(summary, '') || ' ' || missions || ' ' || learning || ' ' || supervision
FROM catalog_postings
"""
DETAILS = ("kind", "specialty", "skills", "duration", "summary", "missions", "learning",
           "supervision", "source_title", "source_locator", "source_url", "application_url", "demo",
           "country", "focus", "starts_at", "verified_at")
DATA = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1])) / "catalog_data"
SKILL_LABELS = {skill["id"]: skill["label"] for skill in SKILLS}
SKILL_IDS = {label: key for key, label in SKILL_LABELS.items()}


def setup(path):
    with db.connect(path) as con:
        con.execute("BEGIN IMMEDIATE")
        if con.execute("SELECT 1 FROM meta WHERE k = 'catalog_schema' AND v = '3'").fetchone():
            return
        columns = {r["name"] for r in con.execute("PRAGMA table_info(catalog_details)")}
        if columns:
            for name, default in (("country", "TN"), ("focus", "other"), ("starts_at", ""), ("verified_at", "")):
                if name not in columns:
                    con.execute(f"ALTER TABLE catalog_details ADD COLUMN {name} TEXT NOT NULL DEFAULT '{default}'")
        for table in ("postings", "catalog_details"):
            for action in ("insert", "update", "delete"):
                con.execute(f"DROP TRIGGER IF EXISTS catalog_{table}_{action}")
        con.execute("DROP VIEW IF EXISTS catalog_postings")
        for statement in SCHEMA.split(";"):
            if statement.strip():
                con.execute(statement)
        for table, identifier in (("postings", "id"), ("catalog_details", "posting_id")):
            for action in ("insert", "update", "delete"):
                row = "OLD" if action == "delete" else "NEW"
                key = f"{row}.{identifier}"
                con.execute(f"""CREATE TRIGGER IF NOT EXISTS catalog_{table}_{action}
                    AFTER {action} ON {table} BEGIN
                    DELETE FROM catalog_fts WHERE rowid = {key};
                    INSERT INTO catalog_fts {INDEX_COLUMNS} {INDEX_QUERY} WHERE id = {key};
                    END""")
        con.execute("DELETE FROM catalog_fts")
        con.execute(f"INSERT OR REPLACE INTO catalog_fts {INDEX_COLUMNS} {INDEX_QUERY}")
        con.execute("INSERT OR REPLACE INTO meta (k, v) VALUES ('catalog_schema', '3')")


def valid_link(value):
    try:
        return clean_url(value or "")
    except ValueError:
        return ""


def iso_date(value):
    try:
        return date.fromisoformat(value).isoformat()
    except (ValueError, TypeError):
        return ""


def decode_offer(row):
    result = dict(row)
    raw_skills = result.pop("taxonomy_skills")
    if result["skills"] is None:
        result["skills"] = taxonomy_labels(raw_skills)
    else:
        result["skills"] = json.loads(result["skills"])
    result["id"] = str(result["id"])
    result["demo"] = bool(result["demo"])
    for field in ("source_url", "application_url"):
        result[field] = valid_link(result[field])
    for field in ("published", "deadline", "starts_at", "verified_at"):
        result[field] = iso_date(result[field])
    today = date.today().isoformat()
    result["expired"] = bool((result["deadline"] and result["deadline"] < today)
                             or (result["starts_at"] and result["starts_at"] < today))
    result["country_name"] = COUNTRIES.get(result["country"], COUNTRIES["OTHER"])
    result["focus_name"] = FOCUSES[result["focus"]]
    return result


def taxonomy_labels(raw):
    return [SKILL_LABELS.get(key, key) for key in (raw or "").split(",") if key]


class Catalog:
    def __init__(self, path):
        self.path = str(path)
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        db.init(path)
        setup(path)

    def import_offers(self, records, *, insert_only=False):
        offers = [validate_offer(record) for record in records]
        if len({offer["id"] for offer in offers}) != len(offers):
            raise ValueError("Identifiant en double dans ce lot.")
        columns = ", ".join(DETAILS)
        marks = ", ".join("?" for _ in DETAILS)
        updates = ", ".join(f"{name} = excluded.{name}" for name in DETAILS)
        imported = 0
        with db.connect(self.path) as con:
            con.execute("BEGIN IMMEDIATE")
            for offer in offers:
                key = "document:" + offer["id"]
                existing = con.execute(
                    "SELECT d.demo FROM postings p JOIN catalog_details d ON d.posting_id = p.id WHERE p.url = ?",
                    (key,),
                ).fetchone()
                if existing and insert_only:
                    continue
                if existing and bool(existing["demo"]) != offer["demo"]:
                    raise ValueError(f"Le corpus de {offer['id']} ne peut pas être modifié.")
                description = " ".join(offer[field] for field in ("summary", "missions", "learning"))
                region = "tunisia" if offer["country"] == "TN" else "international"
                classified = classify(offer["title"], description, key, [], region)
                posting_id = db.write_posting(con, {
                    "url": key, "title": offer["title"], "organization": offer["organization"],
                    "emails": [], "phones": [], "location": offer["city"], "source": offer["source_title"],
                    "description": description, "posted_at": offer["published"], "deadline": offer["deadline"],
                    "country": offer["country"],
                }, classified)
                values = dict(offer, skills=json.dumps(offer["skills"], ensure_ascii=False))
                con.execute(f"INSERT INTO catalog_details (posting_id, {columns}) VALUES (?, {marks}) "
                            f"ON CONFLICT(posting_id) DO UPDATE SET {updates}",
                            (posting_id, *(values[name] for name in DETAILS)))
                imported += 1
        return imported

    def _offer_query(self, filters, *, retrieve=False):
        q = filters.get("q", "")
        match = fts_query(query_terms(q), expand=retrieve, strict=not retrieve)
        conditions = ["(p.skills IS NOT NULL OR NOT EXISTS (SELECT 1 FROM catalog_details d "
                      "WHERE d.demo = 0 AND d.source_url != '' AND d.source_url = p.source_url))"]
        params = []
        sql = "FROM catalog_postings p"
        if match:
            sql += " JOIN catalog_fts ON catalog_fts.rowid = p.id"
            conditions.append("catalog_fts MATCH ?")
            params.append(match)
        for name in ("kind", "specialty", "city", "country", "focus", "region"):
            if filters.get(name):
                conditions.append(f"p.{name} = ?")
                params.append(filters[name])
        if filters.get("skill"):
            clause, values = self._skill_clause(filters["skill"])
            conditions.append(clause)
            params.extend(values)
        if retrieve or filters.get("availability") != "all":
            conditions.append("(date(p.deadline) IS NULL OR date(p.deadline) >= ?)")
            params.append(date.today().isoformat())
            conditions.append("(p.starts_at = '' OR p.starts_at >= ?)")
            params.append(date.today().isoformat())
            conditions.append("(p.deadline != '' OR p.starts_at != '' OR "
                              "date(COALESCE(NULLIF(p.verified_at, ''), NULLIF(p.published, ''), "
                              "p.scraped_at)) >= ?)")
            params.append((date.today() - timedelta(days=65)).isoformat())
        if conditions:
            sql += " WHERE " + " AND ".join(conditions)
        order, sort_params = [], []
        if filters.get("sort") != "recent":
            focus = "CASE p.focus WHEN 'core' THEN 0 WHEN 'related' THEN 1 ELSE 2 END"
            personalized = any(filters.get(name) for name in
                               ("preferred_specialty", "preferred_evidence", "preferred_skill"))
            if not personalized:
                order.append(focus)
            if match:
                order.append("bm25(catalog_fts, 8, 3, 2, 5, 4, 7, 1)")
            if filters.get("preferred_specialty"):
                order.append("(p.specialty = ?) DESC")
                sort_params.append(filters["preferred_specialty"])
            if filters.get("preferred_skill"):
                clause, values = self._skill_clause(filters["preferred_skill"])
                order.append(clause + " DESC")
                sort_params.extend(values)
            evidence = {"learning": "p.learning != '' OR p.skills IS NOT NULL OR p.taxonomy_skills != ''",
                        "missions": "p.missions != ''", "supervision": "p.supervision != ''",
                        "advice": "p.application_url != ''"}.get(filters.get("preferred_evidence"))
            if evidence:
                order.append(f"({evidence}) DESC")
            if personalized:
                order.append(focus)
        order.extend(("COALESCE(NULLIF(p.published, ''), NULLIF(p.verified_at, ''), p.scraped_at) DESC", "p.id DESC"))
        return sql, " ORDER BY " + ", ".join(order), params, sort_params

    @staticmethod
    def _skill_clause(label):
        clause = "EXISTS (SELECT 1 FROM json_each(p.skills) WHERE value = ?)"
        if skill_id := SKILL_IDS.get(label):
            clause += " OR (p.skills IS NULL AND p.taxonomy_skills LIKE ?)"
            return f"({clause})", (label, f"%,{skill_id},%")
        return f"({clause})", (label,)

    def list_offers(self, filters, *, retrieve=False, limit=None):
        query, ordering, conditions, sort_params = self._offer_query(filters, retrieve=retrieve)
        params = [*conditions, *sort_params]
        sql = "SELECT p.* " + query + ordering
        if limit:
            sql += " LIMIT ?"
            params.append(limit)
        with db.connect(self.path) as con:
            return [decode_offer(row) for row in con.execute(sql, params)]

    def page(self, filters, page, size):
        query, ordering, params, sort_params = self._offer_query(filters)
        with db.connect(self.path) as con:
            con.execute("BEGIN")
            total = con.execute("SELECT COUNT(*) " + query, params).fetchone()[0]
            rows = con.execute("SELECT p.* " + query + ordering + " LIMIT ? OFFSET ?",
                               (*params, *sort_params, size, (page - 1) * size))
            return [decode_offer(row) for row in rows], total

    def matches_offer(self, connection, offer_id, filters):
        query, _, params, _ = self._offer_query(filters)
        return connection.execute("SELECT 1 " + query + " AND p.id = ?", (*params, offer_id)).fetchone() is not None

    def facets(self):
        with db.connect(self.path) as con:
            fields = {
                field: {row[0] for row in con.execute(
                    f"SELECT DISTINCT {field} FROM catalog_postings"
                )}
                for field in ("specialty", "city")
            }
            fields["skill"] = {row[0] for row in con.execute(
                "SELECT DISTINCT value FROM catalog_postings p, json_each(p.skills)"
            )}
            for row in con.execute("SELECT DISTINCT taxonomy_skills FROM catalog_postings "
                                   "WHERE skills IS NULL"):
                fields["skill"].update(taxonomy_labels(row[0]))
            fields["country"] = {row[0] for row in con.execute("SELECT DISTINCT country FROM catalog_postings")}
        return {field: sorted(values, key=normalized) for field, values in fields.items()}

    def get_offer(self, posting_id):
        with db.connect(self.path) as con:
            row = con.execute("SELECT * FROM catalog_postings WHERE id = ?", (posting_id,)).fetchone()
            return decode_offer(row) if row else None

    def reviews(self, *, offer_id=None, status="approved"):
        sql = """SELECT r.*, CAST(r.posting_id AS TEXT) AS offer_id, p.title, p.organization, p.demo
                 FROM catalog_reviews r JOIN catalog_postings p ON p.id = r.posting_id WHERE r.status = ?"""
        params = [status]
        if offer_id is not None:
            sql += " AND r.posting_id = ?"
            params.append(offer_id)
        with db.connect(self.path) as con:
            return [dict(row) for row in con.execute(sql + " ORDER BY r.id DESC", params)]

    def add_review(self, record):
        fields = ("offer_id", "author", "missions", "tools", "supervision", "advice")
        content = [clean_text(record, field, limit=80 if field in ("offer_id", "author") else 800) for field in fields]
        year = record.get("year")
        if type(year) is not int or not 2000 <= year <= date.today().year:
            raise ValueError("L’année de la promotion est invalide.")
        with db.connect(self.path) as con:
            if not con.execute("SELECT 1 FROM catalog_postings WHERE id = ?", (content[0],)).fetchone():
                raise ValueError("Cette offre n’existe pas.")
            return con.execute(
                "INSERT INTO catalog_reviews (posting_id, author, missions, tools, supervision, advice, year, status) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, 'pending')", (*content, year),
            ).lastrowid

    def moderate(self, review_id, status):
        if status not in ("approved", "rejected"):
            raise ValueError("Décision invalide.")
        with db.connect(self.path) as con:
            return con.execute("UPDATE catalog_reviews SET status = ? WHERE id = ? AND status = 'pending'",
                               (status, review_id)).rowcount == 1

    def seed(self, data=DATA):
        return self.import_offers(read_sources([data / "offres-verifiees.json"]), insert_only=True)


