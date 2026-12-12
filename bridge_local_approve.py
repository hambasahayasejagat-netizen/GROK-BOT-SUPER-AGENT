"""Device-local, interactive approval helper for one exact Bridge update."""
import argparse
import hashlib
import os
import re
import stat
import sys
from pathlib import Path

import bridge_approval
import bridge_update


_TASK_RE = re.compile(r"[A-Za-z0-9_-]{1,100}\Z")


def _read_candidate(path):
    """Read a bounded regular candidate without following a final-component symlink."""
    candidate = Path(path)
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    fd = os.open(candidate, flags)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise ValueError("File pengganti harus berupa file biasa")
        if info.st_size > bridge_update.MAX_SIZE:
            raise ValueError("File pengganti melebihi batas ukuran")
        chunks = []
        total = 0
        while True:
            chunk = os.read(fd, min(65536, bridge_update.MAX_SIZE + 1 - total))
            if not chunk:
                break
            total += len(chunk)
            if total > bridge_update.MAX_SIZE:
                raise ValueError("File pengganti melebihi batas ukuran")
            chunks.append(chunk)
        return candidate.resolve(strict=True), b"".join(chunks), info
    finally:
        os.close(fd)


def _read_target(path):
    """Read the current allowlisted target without following symlinks or blocking on special files."""
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    fd = os.open(path, flags)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise ValueError("File target harus berupa file biasa")
        if info.st_size > bridge_update.MAX_SIZE:
            raise ValueError("File target melebihi batas ukuran")
        chunks = []
        total = 0
        while True:
            chunk = os.read(fd, min(65536, bridge_update.MAX_SIZE + 1 - total))
            if not chunk:
                break
            total += len(chunk)
            if total > bridge_update.MAX_SIZE:
                raise ValueError("File target melebihi batas ukuran")
            chunks.append(chunk)
        return b"".join(chunks), info
    finally:
        os.close(fd)


def prepare_approval(task_id, filename, replacement_path, confirmation):
    """Grant only after direct local confirmation of the exact replacement hash."""
    if not isinstance(task_id, str) or not _TASK_RE.fullmatch(task_id):
        raise ValueError("ID tugas tidak valid")
    if not isinstance(filename, str) or filename not in bridge_update.ALLOWED_FILES:
        raise ValueError("Nama file tidak diizinkan")

    root = Path(bridge_update.ROOT).resolve()

    candidate, new_data, candidate_info = _read_candidate(replacement_path)
    new_text = new_data.decode("utf-8")
    if filename.endswith(".py"):
        compile(new_text, filename, "exec")

    # Anchor both the target read and the per-file lock to one trusted directory FD.
    root_fd = bridge_update._open_root_dir(root)
    try:
        lock_name = f".{filename}.bridge-update.lock"
        with bridge_update._file_lock_at(root_fd, lock_name):
            old_data, target_mode = bridge_update._read_regular_at(root_fd, filename)
            target_info = os.stat(filename, dir_fd=root_fd, follow_symlinks=False)
            if not stat.S_ISREG(target_info.st_mode):
                raise ValueError("File target harus berupa file biasa")
            if (candidate_info.st_dev, candidate_info.st_ino) == (target_info.st_dev, target_info.st_ino):
                raise ValueError("File pengganti harus berbeda dari file target")

            old_hash = hashlib.sha256(old_data).hexdigest()
            new_hash = hashlib.sha256(new_data).hexdigest()
            if old_hash == new_hash:
                raise ValueError("File pengganti identik dengan file saat ini")

            expected_confirmation = f"APPROVE {task_id} {filename} {old_hash} {new_hash}"
            if confirmation != expected_confirmation:
                raise ValueError("Konfirmasi lokal tidak cocok; persetujuan tidak dibuat")

            bridge_approval.grant(task_id, filename, old_hash, new_hash)
            return {"filename": filename, "old_sha256": old_hash, "new_sha256": new_hash}
    finally:
        os.close(root_fd)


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
        if target.parent != root:
            raise ValueError("File target lokal tidak valid")

        old_data, _ = _read_target(target)
        _, data, _ = _read_candidate(args.replacement)
        text = data.decode("utf-8")
        if args.filename.endswith(".py"):
            compile(text, args.filename, "exec")
        old_hash = hashlib.sha256(old_data).hexdigest()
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
