"""Secure local storage for V2-only provider settings.

The provider key is stored outside the repository in a user-private config file.
Environment variables remain supported and take precedence at application startup.
"""

import getpass
import json
import os
import stat
import tempfile
from pathlib import Path


DEFAULT_CONFIG_PATH = (
    Path.home() / ".config" / "grok-bot-super-agent-v2" / "provider.json"
)
DEFAULT_CHAT_MODEL = "openai/gpt-oss-20b"


def _is_private_directory(path):
    try:
        info = path.lstat()
    except OSError:
        return False
    return stat.S_ISDIR(info.st_mode) and not stat.S_IMODE(info.st_mode) & 0o077


def load_provider_settings(path=None):
    """Load valid V2 settings only from a regular file in a private directory."""
    config_path = Path(path) if path is not None else DEFAULT_CONFIG_PATH
    try:
        if config_path.is_symlink() or config_path.parent.is_symlink():
            return {}
        if not _is_private_directory(config_path.parent):
            return {}
        file_stat = config_path.lstat()
        if not stat.S_ISREG(file_stat.st_mode):
            return {}
        if stat.S_IMODE(file_stat.st_mode) & 0o077:
            return {}
        raw = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return {}

    if not isinstance(raw, dict) or raw.get("chat_provider") != "groq":
        return {}
    api_key = raw.get("groq_api_key")
    chat_model = raw.get("groq_model", DEFAULT_CHAT_MODEL)
    vision_model = raw.get("groq_vision_model", "")
    if not isinstance(api_key, str) or not api_key.strip():
        return {}
    if not isinstance(chat_model, str) or not chat_model.strip():
        return {}
    if not isinstance(vision_model, str):
        return {}

    return {
        "chat_provider": "groq",
        "groq_api_key": api_key.strip(),
        "groq_model": chat_model.strip(),
        "groq_vision_model": vision_model.strip(),
    }


def save_provider_settings(api_key, chat_model=DEFAULT_CHAT_MODEL, vision_model="", path=None):
    """Atomically save provider settings with owner-only file and directory modes."""
    if not isinstance(api_key, str) or not api_key.strip():
        raise ValueError("API key tidak boleh kosong.")
    if not isinstance(chat_model, str) or not chat_model.strip():
        raise ValueError("Model chat tidak valid.")
    if not isinstance(vision_model, str):
        raise ValueError("Model vision tidak valid.")

    config_path = Path(path) if path is not None else DEFAULT_CONFIG_PATH
    if config_path.parent.is_symlink():
        raise ValueError("Direktori konfigurasi tidak boleh berupa symbolic link.")
    config_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(config_path.parent, 0o700)
    if config_path.is_symlink():
        raise ValueError("File konfigurasi tidak boleh berupa symbolic link.")

    payload = {
        "chat_provider": "groq",
        "groq_api_key": api_key.strip(),
        "groq_model": chat_model.strip(),
        "groq_vision_model": vision_model.strip(),
    }

    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=config_path.parent,
            prefix=".provider-",
            suffix=".tmp",
            delete=False,
        ) as handle:
            temp_path = Path(handle.name)
            os.chmod(temp_path, 0o600)
            json.dump(payload, handle, ensure_ascii=False)
            handle.write("\n")
        os.replace(temp_path, config_path)
        os.chmod(config_path, 0o600)
    finally:
        if temp_path is not None and temp_path.exists():
            temp_path.unlink()
    return config_path


def main():
    print("Konfigurasi provider Groq khusus GROK BOT SUPER AGENT V2.")
    print("API key tidak akan ditampilkan dan tidak disimpan di folder proyek.")
    try:
        api_key = getpass.getpass("Groq API key (input tersembunyi): ")
        chat_model = input(f"Model chat [{DEFAULT_CHAT_MODEL}]: ").strip() or DEFAULT_CHAT_MODEL
        vision_model = input("Model vision (kosongkan untuk menonaktifkan analisis gambar): ").strip()
        path = save_provider_settings(api_key, chat_model, vision_model)
    except (KeyboardInterrupt, EOFError):
        print("\nKonfigurasi dibatalkan.")
        return 130
    except (OSError, ValueError) as exc:
        print(f"Gagal menyimpan konfigurasi: {exc}")
        return 1

    print(f"Konfigurasi V2 tersimpan dengan izin privat: {path}")
    print("Mulai ulang V2 agar konfigurasi diterapkan. Kunci tidak dicetak.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
