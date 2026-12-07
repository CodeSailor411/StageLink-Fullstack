"""Store the Gemini credential using the current Windows user's DPAPI key."""
import ctypes
import getpass
import os
import re
import sys
from ctypes import wintypes
from pathlib import Path
from tempfile import NamedTemporaryFile


class Blob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_ubyte))]


KEY_NAME = "gemini.dpapi"
PREFIX = b"StageLink-DPAPI-v1\0"


def windows_profile():
    root = os.environ.get("LOCALAPPDATA")
    return (Path(root) if root else Path.home() / "AppData" / "Local") / "StageLink"


def workspace_vault():
    return Path(__file__).resolve().parents[2] / ".stage-private" / KEY_NAME


def vault_path():
    override = os.environ.get("STAGELINK_KEY_FILE")
    if override:
        return Path(override).expanduser()
    if getattr(sys, "frozen", False):
        return windows_profile() / KEY_NAME
    local = workspace_vault()
    shared = windows_profile() / KEY_NAME
    return shared if not local.is_file() and shared.is_file() else local


def dpapi(payload, *, protect):
    if sys.platform != "win32":
        raise OSError("Le stockage chiffré StageLink utilise DPAPI sous Windows.")
    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p
    operation = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
    operation.argtypes = [ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.POINTER(Blob), ctypes.c_void_p,
                          ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(Blob)]
    operation.restype = wintypes.BOOL
    buffer = ctypes.create_string_buffer(payload)
    source = Blob(len(payload), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ubyte)))
    result = Blob()
    try:
        if not operation(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(result)):
            raise ctypes.WinError(ctypes.get_last_error())
        return ctypes.string_at(result.data, result.size)
    finally:
        ctypes.memset(buffer, 0, len(buffer))
        if result.data:
            if not protect:
                ctypes.memset(result.data, 0, result.size)
            kernel32.LocalFree(ctypes.cast(result.data, ctypes.c_void_p))


def checked_key(value):
    if not re.fullmatch(r"[A-Za-z0-9._-]{12,320}", value):
        raise ValueError("Format de clé Gemini invalide.")
    return value


def read_key(path=None):
    target = vault_path() if path is None else Path(path)
    try:
        with target.open("rb") as handle:
            value = handle.read(32_769)
    except FileNotFoundError:
        return ""
    if not value.startswith(PREFIX) or len(value) > 32_768:
        raise ValueError("Configuration chiffrée StageLink invalide.")
    return checked_key(dpapi(value[len(PREFIX):], protect=False).decode("ascii"))


def save_key(value, path=None, *, replace=True):
    target = vault_path() if path is None else Path(path)
    encrypted = PREFIX + dpapi(checked_key(value).encode("ascii"), protect=True)
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = None
    try:
        with NamedTemporaryFile(dir=target.parent, prefix=".gemini-", delete=False) as handle:
            temp = Path(handle.name)
            handle.write(encrypted)
        if replace:
            temp.replace(target)
        else:
            temp.rename(target)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)
    return target


def prompt_key():
    if not sys.stdin.isatty():
        raise ValueError("Ouvre un terminal interactif pour saisir la clé Gemini.")
    value = getpass.getpass("Clé Gemini (saisie masquée) : ").strip()
    return save_key(value)
