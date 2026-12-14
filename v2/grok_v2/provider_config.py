"""Private, atomic V2 provider configuration (Groq and Gemini)."""
import getpass, json, os, stat, tempfile
from pathlib import Path

DEFAULT_CONFIG_PATH = Path.home() / ".config" / "grok-bot-super-agent-v2" / "provider.json"
DEFAULT_CHAT_MODEL = "openai/gpt-oss-20b"
DEFAULT_GEMINI_MODEL = "gemini-2.5-flash"

def _private_dir(path):
    try:
        mode = path.lstat().st_mode
        return stat.S_ISDIR(mode) and not (stat.S_IMODE(mode) & 0o077)
    except OSError:
        return False

def load_provider_settings(path=None):
    p = Path(path) if path is not None else DEFAULT_CONFIG_PATH
    try:
        if p.is_symlink() or p.parent.is_symlink() or not _private_dir(p.parent):
            return {}
        st = p.lstat()
        if not stat.S_ISREG(st.st_mode) or stat.S_IMODE(st.st_mode) & 0o077:
            return {}
        raw = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return {}
    if not isinstance(raw, dict):
        return {}
    provider = raw.get("chat_provider")
    if provider == "groq":
        key, model = raw.get("groq_api_key"), raw.get("groq_model", DEFAULT_CHAT_MODEL)
        vision = raw.get("groq_vision_model", "")
        if not isinstance(key, str) or not key.strip() or not isinstance(model, str) or not model.strip() or not isinstance(vision, str):
            return {}
        return {"chat_provider":"groq","groq_api_key":key.strip(),"groq_model":model.strip(),"groq_vision_model":vision.strip()}
    if provider == "gemini":
        key, model = raw.get("gemini_api_key"), raw.get("gemini_model", DEFAULT_GEMINI_MODEL)
        if not isinstance(key, str) or not key.strip() or not isinstance(model, str) or not model.strip():
            return {}
        return {"chat_provider":"gemini","gemini_api_key":key.strip(),"gemini_model":model.strip()}
    return {}

def _save(payload, path=None):
    p = Path(path) if path is not None else DEFAULT_CONFIG_PATH
    if p.parent.is_symlink():
        raise ValueError("Direktori konfigurasi tidak boleh berupa symbolic link.")
    p.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(p.parent, 0o700)
    if p.is_symlink():
        raise ValueError("File konfigurasi tidak boleh berupa symbolic link.")
    temp = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=p.parent, prefix=".provider-", suffix=".tmp", delete=False) as f:
            temp = Path(f.name); os.chmod(temp, 0o600)
            json.dump(payload, f, ensure_ascii=False); f.write("\n")
        os.replace(temp, p); os.chmod(p, 0o600)
    finally:
        if temp is not None and temp.exists(): temp.unlink()
    return p

def save_provider_settings(api_key, chat_model=DEFAULT_CHAT_MODEL, vision_model="", path=None):
    if not isinstance(api_key,str) or not api_key.strip() or not isinstance(chat_model,str) or not chat_model.strip() or not isinstance(vision_model,str):
        raise ValueError("Pengaturan Groq tidak valid.")
    return _save({"chat_provider":"groq","groq_api_key":api_key.strip(),"groq_model":chat_model.strip(),"groq_vision_model":vision_model.strip()}, path)

def save_gemini_settings(api_key, chat_model=DEFAULT_GEMINI_MODEL, path=None):
    if not isinstance(api_key,str) or not api_key.strip():
        raise ValueError("API key Gemini tidak boleh kosong.")
    if not isinstance(chat_model,str) or not chat_model.strip():
        raise ValueError("Model Gemini tidak valid.")
    return _save({"chat_provider":"gemini","gemini_api_key":api_key.strip(),"gemini_model":chat_model.strip()}, path)

def main():
    print("Konfigurasi provider Groq khusus V2. API key tersembunyi.")
    try:
        key = getpass.getpass("Groq API key: ")
        model = input(f"Model chat [{DEFAULT_CHAT_MODEL}]: ").strip() or DEFAULT_CHAT_MODEL
        vision = input("Model vision (opsional): ").strip()
        path = save_provider_settings(key, model, vision)
    except (KeyboardInterrupt, EOFError):
        print("\nKonfigurasi dibatalkan."); return 130
    except (OSError, ValueError) as exc:
        print(f"Gagal menyimpan konfigurasi: {exc}"); return 1
    print(f"Konfigurasi V2 tersimpan privat: {path}")
    return 0

def gemini_main():
    print("Konfigurasi Gemini untuk GROK BOT SUPER AGENT V2.")
    print("API key dimasukkan tersembunyi dan disimpan di luar folder proyek.")
    try:
        key = getpass.getpass("Gemini API key: ")
        model = input(f"Model chat [{DEFAULT_GEMINI_MODEL}]: ").strip() or DEFAULT_GEMINI_MODEL
        path = save_gemini_settings(key, model)
    except (KeyboardInterrupt, EOFError):
        print("\nKonfigurasi dibatalkan."); return 130
    except (OSError, ValueError) as exc:
        print(f"Gagal menyimpan konfigurasi: {exc}"); return 1
    print(f"Konfigurasi Gemini V2 tersimpan privat: {path}")
    print("Mulai ulang aplikasi V2 agar konfigurasi diterapkan.")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
