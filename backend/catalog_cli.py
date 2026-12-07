"""Maintenance et lancement local du catalogue documentaire StageLink."""
import argparse
import json
import os
from pathlib import Path

from catalog_web import serve_local
from finder.catalog import Catalog
from finder.documents import read_sources
from finder.rag import assistant_status, gemini_config
from finder.vault import prompt_key
from live_catalog import LiveCatalog, SOURCES


def main():
    parser = argparse.ArgumentParser(description="StageLink · Catalogue documentaire")
    default = Path(__file__).resolve().parent / "data" / "internships.db"
    parser.add_argument("--db", default=os.environ.get("DB_PATH", str(default)))
    commands = parser.add_subparsers(dest="command", required=True)
    serve = commands.add_parser("serve", help="Démarrer le pilote local sans dépendance externe.")
    serve.add_argument("--port", type=int, default=8000)
    serve.add_argument("--pilot", action="store_true", help="Charger le corpus vérifié d’annonces réelles.")
    serve.add_argument("--gemini", action="store_true",
                       help="Demander la clé Gemini à l’abri de l’affichage si elle est absente.")
    refresh = commands.add_parser("refresh", help="Actualiser le catalogue depuis les sources configurées.")
    refresh.add_argument("--source", help="Restreindre la collecte aux sources dont le nom contient ce texte.")
    check = commands.add_parser("assistant-status", help="Afficher l’état de Gemini.")
    check.add_argument("--check", action="store_true", help="Vérifier l’accès auprès de Google.")
    commands.add_parser("configure-key", help="Enregistrer la clé Gemini dans le coffre Windows.")
    load = commands.add_parser("import", help="Importer des documents Markdown ou JSON.")
    load.add_argument("files", nargs="+")
    commands.add_parser("reviews", help="Afficher les témoignages à modérer.")
    moderate = commands.add_parser("moderate", help="Approuver ou rejeter un témoignage.")
    moderate.add_argument("id", type=int)
    moderate.add_argument("decision", choices=("approve", "reject"))
    args = parser.parse_args()
    try:
        if args.command == "configure-key":
            prompt_key()
            print("Clé Gemini enregistrée dans la configuration chiffrée.")
            return
        if args.command == "assistant-status":
            print(json.dumps(assistant_status(check=args.check), ensure_ascii=True))
            return
        catalog = Catalog(args.db)
        if args.command == "serve":
            if args.gemini and not gemini_config()[0]:
                prompt_key()
            if args.pilot:
                catalog.seed()
            serve_local(catalog, args.port)
        elif args.command == "refresh":
            sources = [source for source in SOURCES
                       if not args.source or args.source.casefold() in source.name.casefold()]
            if not sources:
                parser.exit(1, "Aucune source ne correspond à ce nom.\n")
            live = LiveCatalog(catalog.path, sources=sources)
            live.start()
            live.pool.shutdown()
            report = live.status()["sources"]
            for source in report:
                action = source["reason"] or f"{source['checked']} fiche(s) lue(s)"
                print(f"{source['name']} · {source['added']} nouvelle(s) offre(s) · {action}")
            print(f"Catalogue · {catalog.page({}, 1, 1)[1]} offre(s) récentes ou en cours.")
            if all(source["phase"] == "error" for source in report):
                parser.exit(1, "Aucune source joignable lors de ce cycle.\n")
        elif args.command == "import":
            count = catalog.import_offers(read_sources(args.files))
            print(f"{count} offre(s) indexée(s).")
        elif args.command == "reviews":
            print(json.dumps(catalog.reviews(status="pending"), ensure_ascii=True, indent=2))
        elif not catalog.moderate(args.id, {"approve": "approved", "reject": "rejected"}[args.decision]):
            parser.exit(1, "Aucun témoignage en attente pour cet identifiant.\n")
        else:
            print("Décision enregistrée.")
    except (ValueError, OSError) as error:
        parser.exit(1, f"StageLink · {error}\n")


if __name__ == "__main__":
    main()
