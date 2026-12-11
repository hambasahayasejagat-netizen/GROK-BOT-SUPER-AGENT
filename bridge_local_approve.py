"""Device-local, interactive approval helper for one exact Bridge update."""
import argparse
import hashlib
import re
import sys
from pathlib import Path

import bridge_approval
import bridge_update


_TASK_RE = re.compile(r"[A-Za-z0-9_-]{1,100}\Z")


def prepare_approval(task_id, filename, replacement_path, confirmation):
    """Grant only after direct local confirmation of the exact replacement hash."""
    if not isinstance(task_id, str) or not _TASK_RE.fullmatch(task_id):
        raise ValueError("ID tugas tidak valid")
    if not isinstance(filename, str) or filename not in bridge_update.ALLOWED_FILES:
        raise ValueError("Nama file tidak diizinkan")

    root = Path(bridge_update.ROOT).resolve()
    target = root / filename

    candidate = Path(replacement_path)
    if candidate.is_symlink() or not candidate.is_file():
        raise ValueError("File pengganti harus berupa file biasa, bukan symlink")
    candidate = candidate.resolve(strict=True)
    new_data = candidate.read_bytes()
    if len(new_data) > bridge_update.MAX_SIZE:
        raise ValueError("File pengganti melebihi batas ukuran")
    new_text = new_data.decode("utf-8")
    if filename.endswith(".py"):
        compile(new_text, filename, "exec")

    # Serialize approval against cooperating updates using the same per-file lock.
    lock_path = root / f".{filename}.bridge-update.lock"
    with bridge_update._file_lock(lock_path):
        if target.is_symlink() or target.resolve().parent != root or not target.is_file():
            raise ValueError("File target lokal tidak valid")
        if candidate == target.resolve():
            raise ValueError("File pengganti harus berbeda dari file target")

        old_hash = hashlib.sha256(target.read_bytes()).hexdigest()
        new_hash = hashlib.sha256(new_data).hexdigest()
        if old_hash == new_hash:
            raise ValueError("File pengganti identik dengan file saat ini")

        expected_confirmation = f"APPROVE {task_id} {filename} {old_hash} {new_hash}"
        if confirmation != expected_confirmation:
            raise ValueError("Konfirmasi lokal tidak cocok; persetujuan tidak dibuat")

        bridge_approval.grant(task_id, filename, old_hash, new_hash)
        return {"filename": filename, "old_sha256": old_hash, "new_sha256": new_hash}


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Buat persetujuan lokal sekali pakai untuk satu pembaruan Bridge."
    )
    parser.add_argument("--task-id", required=True)
    parser.add_argument("--filename", required=True)
    parser.add_argument("--replacement", required=True, help="Path file pengganti lokal")
    args = parser.parse_args(argv)

    try:
        root = Path(bridge_update.ROOT).resolve()
        target = root / args.filename
        if args.filename not in bridge_update.ALLOWED_FILES:
            raise ValueError("Nama file tidak diizinkan")
        if target.is_symlink() or target.resolve().parent != root or not target.is_file():
            raise ValueError("File target lokal tidak valid")

        candidate = Path(args.replacement)
        if candidate.is_symlink() or not candidate.is_file():
            raise ValueError("File pengganti harus berupa file biasa, bukan symlink")
        data = candidate.read_bytes()
        if len(data) > bridge_update.MAX_SIZE:
            raise ValueError("File pengganti melebihi batas ukuran")
        text = data.decode("utf-8")
        if args.filename.endswith(".py"):
            compile(text, args.filename, "exec")
        old_hash = hashlib.sha256(target.read_bytes()).hexdigest()
        new_hash = hashlib.sha256(data).hexdigest()
        if old_hash == new_hash:
            raise ValueError("File pengganti identik dengan file saat ini")

        if not sys.stdin.isatty():
            raise ValueError("Persetujuan wajib diketik langsung melalui terminal interaktif")
        phrase = f"APPROVE {args.task_id} {args.filename} {old_hash} {new_hash}"
        print(f"Target      : {args.filename}")
        print(f"Task ID     : {args.task_id}")
        print(f"SHA-256 lama: {old_hash}")
        print(f"SHA-256 baru: {new_hash}")
        print("Persetujuan berlaku 5 menit dan hanya dapat dipakai sekali.")
        print("Ketik persis baris berikut untuk menyetujui:")
        print(phrase)
        typed = input("> ")
        result = prepare_approval(args.task_id, args.filename, args.replacement, typed)
        print("PERSETUJUAN LOKAL TERSIMPAN.")
        print(f"File: {result['filename']}")
        print(f"Hash baru: {result['new_sha256']}")
        return 0
    except (OSError, UnicodeError, ValueError, RuntimeError) as exc:
        print(f"DITOLAK: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
