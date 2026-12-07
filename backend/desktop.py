"""Entry point for the one-file Windows distribution."""
import argparse
import json
import os
import threading
import webbrowser
from pathlib import Path
from tempfile import TemporaryDirectory

from catalog_web import ASSETS, FRONT, dispatch, serve_local
from finder.catalog import DATA, Catalog
from finder.rag import assistant_status
from finder.vault import prompt_key, windows_profile


def resource_files():
    paths = {(FRONT / filename, f"frontend/src/{Path(filename).parent.as_posix()}")
             for filename, _ in ASSETS.values() if filename}
    paths.add((DATA / "offres-verifiees.json", "catalog_data"))
    return sorted(paths, key=lambda item: str(item[0]))


def selftest():
    for path, _ in resource_files():
        if not path.is_file() or not path.stat().st_size:
            raise ValueError(f"Ressource d’application manquante : {path.name}")
    with TemporaryDirectory(prefix="stagelink-selftest-") as temp:
        catalog = Catalog(Path(temp) / "test.db")
        inserted = catalog.seed()
        response, status = dispatch(catalog, "GET", "/api/catalog", query={"availability": "all"})
        if status != 200 or inserted < 1 or response["total"] != inserted:
            raise ValueError("Le corpus embarqué ne peut pas être chargé.")
    print(f"StageLink : ressources et SQLite vérifiés ({inserted} offres).")


def open_browser(url):
    threading.Thread(target=webbrowser.open, args=(url,), daemon=True).start()


def main():
    parser = argparse.ArgumentParser(description="StageLink Windows")
    parser.add_argument("--port", default=0, type=int)
    parser.add_argument("--db", default=os.environ.get("DB_PATH"))
    parser.add_argument("--no-browser", action="store_true")
    operation = parser.add_mutually_exclusive_group()
    operation.add_argument("--selftest", action="store_true", help="Vérifier les ressources de l’exécutable.")
    operation.add_argument("--configure-key", action="store_true", help="Saisir et chiffrer la clé Gemini.")
    operation.add_argument("--check-gemini", action="store_true", help="Vérifier Gemini auprès de Google.")
    args = parser.parse_args()
    try:
        if args.selftest:
            selftest()
        elif args.configure_key:
            prompt_key()
            print("Clé Gemini enregistrée dans la configuration chiffrée.")
        elif args.check_gemini:
            status = assistant_status(check=True)
            print(json.dumps(status, ensure_ascii=True))
            if status["state"] != "ready":
                return 1
        else:
            catalog = Catalog(args.db or windows_profile() / "internships.db")
            catalog.seed()
            serve_local(catalog, args.port, on_ready=None if args.no_browser else open_browser)
    except (OSError, ValueError) as error:
        parser.exit(1, f"StageLink : {error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
