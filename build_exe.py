"""Vérifier et construire le lanceur Windows autonome de StageLink."""
import argparse
import os
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent
BUILD = ROOT / "build"
DIST = ROOT / "dist"
ENTRY = ROOT / "backend" / "desktop.py"
PYINSTALLER = "pyinstaller>=6.14,<7"
sys.path.insert(0, str(ENTRY.parent))

from desktop import resource_files, selftest
from finder.vault import KEY_NAME, read_key, save_key, windows_profile, workspace_vault


def bundle_files():
    return [*resource_files(), (ROOT / "LICENSE", "."), (ROOT / "NOTICE", ".")]


def build_command(python):
    command = [
        str(python), "-m", "PyInstaller", "--onefile", "--console", "--clean", "--noconfirm",
        "--name", "StageLink", "--distpath", str(DIST), "--workpath", str(BUILD / "work"),
        "--specpath", str(BUILD), "--paths", str(ENTRY.parent), "--exclude-module", "flask",
        "--icon", str(ROOT / "frontend" / "src" / "assets" / "favicon.ico"), "--copy-metadata", "pypdf",
    ]
    for source, destination in bundle_files():
        command.extend(("--add-data", f"{source}:{destination}"))
    return [*command, str(ENTRY)]


def build_environment():
    excluded = {"GEMINI_API_KEY", "GOOGLE_API_KEY", "STAGELINK_KEY_FILE"}
    return {key: value for key, value in os.environ.items() if key.upper() not in excluded}


def toolchain():
    env_dir = BUILD / "venv"
    python = env_dir / "Scripts" / "python.exe"
    if not python.is_file():
        subprocess.run([sys.executable, "-m", "venv", str(env_dir)], cwd=ROOT, check=True,
                       env=build_environment())
    available = subprocess.run([str(python), "-c", "import PyInstaller, pypdf"], cwd=ROOT,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0
    if not available:
        subprocess.run([str(python), "-m", "pip", "install", PYINSTALLER, "-r",
                        str(ENTRY.parent / "requirements-pdf.txt")], cwd=ROOT, check=True,
                       env=build_environment())
    return python


def copy_workspace_key():
    source = workspace_vault()
    target = windows_profile() / KEY_NAME
    if target.is_file():
        print("Configuration Gemini du profil Windows conservée.")
        return
    key = read_key(source)
    if key:
        save_key(key, target, replace=False)
        print("Configuration chiffrée disponible pour l’exécutable sur ce compte Windows.")


def main():
    parser = argparse.ArgumentParser(description="Vérifie et construit StageLink.exe sous Windows.")
    parser.add_argument("--check", action="store_true", help="Valider le plan sans construire.")
    parser.add_argument("--use-local-key", action="store_true",
                        help="Installer la configuration chiffrée dans le profil Windows après le build.")
    args = parser.parse_args()
    try:
        selftest()
        for path, _ in bundle_files():
            if not path.is_file():
                raise ValueError(f"Fichier à embarquer absent : {path.name}")
        print("Plan de build vérifié. Le binaire embarque les ressources publiques du pilote.")
        if args.check:
            return
        if sys.platform != "win32":
            raise ValueError("Construis l’exécutable sur un poste Windows.")
        subprocess.run(build_command(toolchain()), cwd=ROOT, check=True, env=build_environment())
        target = DIST / "StageLink.exe"
        subprocess.run([str(target), "--selftest"], cwd=ROOT, check=True, timeout=90,
                       env={**build_environment(), "STAGELINK_LIVE": "0"})
        print(f"Exécutable vérifié · {target}")
        if args.use_local_key:
            try:
                copy_workspace_key()
            except (OSError, ValueError):
                print("Configuration du profil Windows indisponible. Lance StageLink.exe --configure-key.")
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f"Build StageLink interrompu : {error}\n")


if __name__ == "__main__":
    main()
