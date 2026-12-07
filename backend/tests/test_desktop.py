"""Verify Windows credential storage and the frozen resource layout."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "backend")]

from build_exe import build_command, build_environment, bundle_files, copy_workspace_key
from desktop import resource_files
from finder.vault import KEY_NAME, PREFIX, read_key, save_key


@unittest.skipUnless(sys.platform == "win32", "DPAPI est disponible sous Windows")
class VaultTests(unittest.TestCase):
    def test_encrypted_round_trip_and_profile_handoff(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "source" / KEY_NAME
            profile = Path(directory) / "profile"
            target = profile / KEY_NAME
            key = "runtime-test-gemini-key"
            save_key(key, source)
            blob = source.read_bytes()
            self.assertTrue(blob.startswith(PREFIX))
            self.assertNotIn(key.encode(), blob)
            self.assertEqual(read_key(source), key)
            with patch("build_exe.workspace_vault", return_value=source), patch(
                "build_exe.windows_profile", return_value=profile
            ), patch("builtins.print"):
                copy_workspace_key()
                self.assertEqual(read_key(target), key)
                save_key("runtime-other-gemini-key", target)
                copy_workspace_key()
                self.assertEqual(read_key(target), "runtime-other-gemini-key")


class BuildTests(unittest.TestCase):
    def test_only_public_files_in_bundle_and_secret_env_removed(self):
        paths = [source for source, _ in bundle_files()]
        self.assertTrue(all(path.is_file() for path in paths))
        self.assertNotIn(KEY_NAME, {path.name for path in paths})
        self.assertFalse(any(path.suffix == ".db" for path in paths))
        args = build_command(sys.executable)
        self.assertEqual(args.count("--add-data"), len(paths))
        with patch.dict(os.environ, {"GEMINI_API_KEY": "builder-test-secret", "STAGELINK_KEY_FILE": "/test",
                                     "GOOGLE_API_KEY": "builder-test-other-secret"}):
            environment = build_environment()
        self.assertFalse({"GEMINI_API_KEY", "GOOGLE_API_KEY", "STAGELINK_KEY_FILE"} & environment.keys())

    def test_selftest_with_frozen_layout(self):
        with tempfile.TemporaryDirectory() as directory:
            bundle = Path(directory) / "bundle"
            profile = Path(directory) / "profile"
            for source, parent in resource_files():
                target = bundle / parent / source.name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, target)
            command = [
                sys.executable, "-c",
                "import runpy,sys;"
                "sys._MEIPASS=sys.argv[1];sys.frozen=True;sys.path.insert(0,sys.argv[2]);"
                "entry=sys.argv[2]+'/desktop.py';sys.argv=[entry,'--selftest'];"
                "runpy.run_path(entry,run_name='__main__')", str(bundle), str(ROOT / "backend"),
            ]
            result = subprocess.run(command, check=True, capture_output=True, text=True, timeout=20,
                                    env={**build_environment(), "LOCALAPPDATA": str(profile)})
            self.assertIn("50 offres", result.stdout)
            self.assertFalse(profile.exists())
