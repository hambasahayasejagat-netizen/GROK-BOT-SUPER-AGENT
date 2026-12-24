"""Local-only RollerCoin screenshot storage and manual vision preparation."""
import base64
import json
import os
import tempfile
import threading
import uuid
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path

from PIL import Image, UnidentifiedImageError


BASE_DIR = Path(__file__).resolve().parent / "game_vision"
SCREENSHOT_DIR = BASE_DIR / "screenshots"
HISTORY_FILE = BASE_DIR / "history.json"
LIVE_DIR = BASE_DIR / "live"
LIVE_FRAME_FILE = LIVE_DIR / "latest.jpg"
MAX_SCREENSHOT_SIZE = 8 * 1024 * 1024
MAX_LIVE_FRAME_SIZE = 2 * 1024 * 1024
MAX_SCREENSHOTS_PER_UPLOAD = 10
MAX_ANALYSIS_SCREENSHOTS = 10
MAX_GAME_HISTORY = 100
MAX_IMAGE_PIXELS = 40_000_000
ALLOWED_FORMATS = {"PNG": ".png", "JPEG": ".jpg", "WEBP": ".webp"}
_LOCK = threading.RLock()


class GameVisionError(Exception):
    """Raised when a screenshot is invalid or cannot be stored safely."""


class GameVisionStoreError(Exception):
    """Raised when local Game Vision history cannot be read or written."""


def _detect_image_format(data):
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "PNG"
    if data.startswith(b"\xff\xd8\xff"):
        return "JPEG"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "WEBP"
    raise GameVisionError("Isi file tidak cocok dengan format gambar PNG, JPG, atau WebP.")


def _validate_image(data):
    if not isinstance(data, bytes) or not data:
        raise GameVisionError("File gambar kosong atau tidak valid.")
    if len(data) > MAX_SCREENSHOT_SIZE:
        raise GameVisionError("Ukuran setiap screenshot maksimal 8 MB.")
    expected_format = _detect_image_format(data)
    try:
        with Image.open(BytesIO(data)) as image:
            if image.format != expected_format:
                raise GameVisionError("Signature dan format gambar tidak cocok.")
            width, height = image.size
            if width < 1 or height < 1 or width * height > MAX_IMAGE_PIXELS:
                raise GameVisionError("Dimensi screenshot tidak aman atau terlalu besar.")
            image.verify()
    except GameVisionError:
        raise
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as exc:
        raise GameVisionError("File bukan gambar yang valid atau rusak.") from exc
    return expected_format


def _ensure_private_directory(path):
    target = Path(path)
    if target.is_symlink():
        raise GameVisionError("Direktori Game Vision tidak boleh berupa symbolic link.")
    target.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        os.chmod(target, 0o700)
    except OSError:
        pass
    return target


def _safe_directory(path):
    target = Path(path)
    if target.parent.name == "game_vision":
        _ensure_private_directory(target.parent)
    return _ensure_private_directory(target)


def _write_private_atomic(path, data):
    path = Path(path)
    _ensure_private_directory(path.parent)
    fd, temp_name = tempfile.mkstemp(
        prefix=path.name + ".", suffix=".tmp", dir=str(path.parent)
    )
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        try:
            os.chmod(temp_name, 0o600)
        except OSError:
            pass
        os.replace(temp_name, path)
    except Exception:
        try:
            os.unlink(temp_name)
        except OSError:
            pass
        raise


def store_screenshots(items, screenshot_dir=None):
    """Validate all uploads first, then save original bytes locally under random names."""
    if not isinstance(items, list) or not items:
        raise GameVisionError("Belum ada screenshot dipilih.")
    if len(items) > MAX_SCREENSHOTS_PER_UPLOAD:
        raise GameVisionError("Maksimal 10 screenshot sekaligus.")

    prepared = []
    for item in items:
        if not isinstance(item, tuple) or len(item) != 2:
            raise GameVisionError("Data upload screenshot tidak valid.")
        data, _original_name = item
        image_format = _validate_image(data)
        prepared.append((data, ALLOWED_FORMATS[image_format]))

    target = _safe_directory(screenshot_dir or SCREENSHOT_DIR)
    saved = []
    try:
        for data, extension in prepared:
            filename = uuid.uuid4().hex + extension
            destination = target / filename
            _write_private_atomic(destination, data)
            saved.append(filename)
    except Exception:
        for filename in saved:
            try:
                (target / filename).unlink()
            except OSError:
                pass
        raise
    return saved


def list_screenshots(screenshot_dir=None, limit=MAX_ANALYSIS_SCREENSHOTS):
    target = Path(screenshot_dir or SCREENSHOT_DIR)
    if target.is_symlink() or not target.exists():
        return []
    if not target.is_dir():
        raise GameVisionError("Lokasi screenshot bukan direktori.")
    files = []
    for path in target.iterdir():
        if path.is_symlink() or not path.is_file() or path.suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp"}:
            continue
        try:
            size = path.stat().st_size
            if 0 < size <= MAX_SCREENSHOT_SIZE:
                files.append(path)
        except OSError:
            continue
    files.sort(key=lambda item: item.stat().st_mtime_ns, reverse=True)
    return files[:max(0, min(int(limit), MAX_ANALYSIS_SCREENSHOTS))]


def encode_screenshot_for_vision(image_path):
    """Resize a local image to a compact JPEG data URL for one manual Groq request."""
    try:
        with Image.open(image_path) as source:
            if source.format not in ALLOWED_FORMATS:
                raise GameVisionError("Format screenshot tidak didukung.")
            width, height = source.size
            if width * height > MAX_IMAGE_PIXELS:
                raise GameVisionError("Dimensi screenshot terlalu besar.")
            source.thumbnail((768, 768), Image.Resampling.LANCZOS)
            image = source.convert("RGB")
            buffer = BytesIO()
            image.save(buffer, format="JPEG", quality=45, optimize=True)
            encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
            return "data:image/jpeg;base64," + encoded
    except GameVisionError:
        raise
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as exc:
        raise GameVisionError("Screenshot tidak dapat diproses untuk analisis.") from exc


def save_live_frame(data, live_dir=None):
    """Store one validated JPEG frame locally; never sends it to an external service."""
    if not isinstance(data, bytes) or not data or len(data) > MAX_LIVE_FRAME_SIZE:
        raise GameVisionError("Live frame kosong atau melebihi batas 2 MB.")
    image_format = _validate_image(data)
    if image_format != "JPEG":
        raise GameVisionError("Live frame harus berupa JPEG.")
    target = Path(live_dir or LIVE_DIR)
    if target.parent.name == "game_vision":
        _ensure_private_directory(target.parent)
    target = _ensure_private_directory(target)
    destination = target / "latest.jpg"
    _write_private_atomic(destination, data)
    return destination


def clear_live_frame(live_frame_file=None):
    """Remove only the latest local frame; refuse symlinked paths."""
    path = Path(live_frame_file or LIVE_FRAME_FILE)
    if path.is_symlink() or path.parent.is_symlink() or path.parent.parent.is_symlink():
        raise GameVisionError("Lokasi frame live tidak boleh berupa symbolic link.")
    if not path.parent.exists():
        return False
    if not path.parent.is_dir():
        raise GameVisionError("Lokasi frame live bukan direktori.")
    try:
        path.unlink()
        return True
    except FileNotFoundError:
        return False
    except OSError as exc:
        raise GameVisionError("Frame live tidak dapat dihapus dari penyimpanan lokal.") from exc


def get_live_frame_info(live_frame_file=None):
    path = Path(live_frame_file or LIVE_FRAME_FILE)
    if (
        path.is_symlink()
        or path.parent.is_symlink()
        or path.parent.parent.is_symlink()
        or not path.is_file()
    ):
        return None
    try:
        stat_result = path.stat()
        if stat_result.st_size < 1 or stat_result.st_size > MAX_LIVE_FRAME_SIZE:
            return None
        modified_at = datetime.fromtimestamp(
            stat_result.st_mtime, timezone.utc
        )
        age_seconds = max(
            0, int((datetime.now(timezone.utc) - modified_at).total_seconds())
        )
        return {
            "name": path.name,
            "size": stat_result.st_size,
            "modified_at": modified_at.isoformat(),
            "age_seconds": age_seconds,
        }
    except OSError:
        return None


def _read_history(path):
    path = Path(path)
    if path.is_symlink() or path.parent.is_symlink():
        raise GameVisionStoreError(
            "Riwayat Game Vision tidak boleh berupa symbolic link; data tidak diubah."
        )
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise GameVisionStoreError("Riwayat Game Vision rusak atau tidak dapat dibaca; data tidak diubah.") from exc
    if not isinstance(data, list) or any(not isinstance(item, dict) for item in data):
        raise GameVisionStoreError("Struktur riwayat Game Vision tidak valid; data tidak diubah.")
    return data[-MAX_GAME_HISTORY:]


def load_analysis_history(history_file=None, limit=MAX_GAME_HISTORY):
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= MAX_GAME_HISTORY:
        raise ValueError("History limit must be an integer from 1 to MAX_GAME_HISTORY.")
    target = Path(history_file or HISTORY_FILE)
    with _LOCK:
        return list(reversed(_read_history(target)))[:limit]


def append_analysis_history(entry, history_file=None):
    if not isinstance(entry, dict):
        raise ValueError("History entry must be an object.")
    filename = entry.get("file")
    analysis = entry.get("analysis")
    offset = entry.get("offset")
    total = entry.get("total")
    timestamp = entry.get("timestamp")
    frame_modified_at = entry.get("frame_modified_at")
    frame_age_seconds = entry.get("frame_age_seconds")
    if (
        not isinstance(filename, str) or Path(filename).name != filename
        or not isinstance(analysis, str) or not analysis.strip()
        or isinstance(offset, bool) or not isinstance(offset, int) or offset < 0
        or isinstance(total, bool) or not isinstance(total, int) or total < 1
        or not isinstance(timestamp, str) or not timestamp
        or (frame_modified_at is not None and (
            not isinstance(frame_modified_at, str) or not frame_modified_at
        ))
        or (frame_age_seconds is not None and (
            isinstance(frame_age_seconds, bool)
            or not isinstance(frame_age_seconds, int) or frame_age_seconds < 0
        ))
    ):
        raise ValueError("History entry fields are invalid.")
    target = Path(history_file or HISTORY_FILE)
    with _LOCK:
        entries = _read_history(target)
        stored_entry = {
            "timestamp": timestamp,
            "file": filename,
            "offset": offset,
            "total": total,
            "analysis": analysis[:12000],
        }
        if frame_modified_at is not None:
            stored_entry["frame_modified_at"] = frame_modified_at
        if frame_age_seconds is not None:
            stored_entry["frame_age_seconds"] = frame_age_seconds
        entries.append(stored_entry)
        entries = entries[-MAX_GAME_HISTORY:]
        try:
            encoded = json.dumps(entries, ensure_ascii=False, indent=2).encode("utf-8")
            _write_private_atomic(target, encoded)
        except OSError as exc:
            raise GameVisionStoreError("Riwayat Game Vision tidak dapat disimpan.") from exc
    return len(entries)


def make_history_entry(
    filename, offset, total, analysis, frame_modified_at=None,
    frame_age_seconds=None,
):
    entry = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "file": filename,
        "offset": offset,
        "total": total,
        "analysis": analysis,
    }
    if frame_modified_at is not None:
        entry["frame_modified_at"] = frame_modified_at
    if frame_age_seconds is not None:
        entry["frame_age_seconds"] = frame_age_seconds
    return entry
