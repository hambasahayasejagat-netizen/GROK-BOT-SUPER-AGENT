"""Create a private local dashboard-auth configuration without enabling it."""
import argparse
import getpass
import os
import secrets
import sys
from pathlib import Path

from dashboard_auth import DashboardAuthError, make_password_hash


def write_local_config(path, password, confirmation, rotate=False):
    path = Path(path).expanduser()
    if path.is_symlink():
        raise DashboardAuthError("Refusing to write through a symlink.")
    if path.exists() and not rotate:
        raise DashboardAuthError("Configuration already exists; use --rotate to replace its credentials.")
    if password != confirmation:
        raise DashboardAuthError("Passwords do not match.")
    if len(password) < 12:
        raise DashboardAuthError("Password must contain at least 12 characters.")

    enabled = "0"
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.startswith("DASHBOARD_AUTH_ENABLED="):
                enabled = line.split("=", 1)[1].strip()
                break
        if enabled not in {"0", "1"}:
            raise DashboardAuthError("Existing DASHBOARD_AUTH_ENABLED value is invalid.")

    verifier = make_password_hash(password)
    session_secret = secrets.token_urlsafe(48)
    payload = (
        f"DASHBOARD_AUTH_ENABLED={enabled}\n"
        f"DASHBOARD_PASSWORD_HASH={verifier}\n"
        f"DASHBOARD_SESSION_SECRET={session_secret}\n"
    )

    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        os.chmod(path.parent, 0o700)
    except OSError:
        pass
    temp_path = path.with_name(path.name + "." + secrets.token_hex(8) + ".tmp")
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    fd = os.open(temp_path, flags, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_path, path)
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
    finally:
        try:
            temp_path.unlink()
        except FileNotFoundError:
            pass
    return enabled


def main():
    parser = argparse.ArgumentParser(
        description="Create/rotate private dashboard credentials. Auth remains disabled unless explicitly enabled later."
    )
    parser.add_argument("--rotate", action="store_true", help="replace credentials in an existing local config")
    args = parser.parse_args()

    config_path = Path(__file__).resolve().parent / ".dashboard-auth.env"
    print("Password dashboard minimal 12 karakter. Nilai rahasia tidak akan ditampilkan.")
    password = getpass.getpass("Password baru: ")
    confirmation = getpass.getpass("Ulangi password: ")
    try:
        enabled = write_local_config(config_path, password, confirmation, rotate=args.rotate)
    except (DashboardAuthError, OSError) as exc:
        print(f"GAGAL: {exc}", file=sys.stderr)
        return 1
    print(f"Konfigurasi privat tersimpan: {config_path.name}")
    print("Izin file dibatasi ke pemilik (0600 bila didukung).")
    print(f"Autentikasi tetap {'AKTIF' if enabled == '1' else 'NONAKTIF'}; skrip ini tidak mengubah status aktivasi.")
    print("Jangan unggah atau kirim isi file tersebut ke GitHub.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
