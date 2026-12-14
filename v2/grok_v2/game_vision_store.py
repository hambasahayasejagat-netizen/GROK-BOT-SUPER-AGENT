"""Isolated, bounded screenshot intake for V2; analysis is not performed here."""

import io
import json
import os
import tempfile
import threading
import uuid
import warnings
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image, UnidentifiedImageError


class ScreenshotStore:
    MAX_FILES = 10
    MAX_BYTES = 8 * 1024 * 1024
    MAX_DIMENSION = 12000
    MAX_PIXELS = 40_000_000
    SIGNATURES = (
        (b"\x89PNG\r\n\x1a\n", ".png"),
        (b"\xff\xd8\xff", ".jpg"),
    )
    PIL_FORMATS = {".png": "PNG", ".jpg": "JPEG", ".webp": "WEBP"}

    def __init__(self, directory):
        self.directory = Path(directory)
        self.metadata_path = self.directory / "screenshots.json"
        self._lock = threading.RLock()

    @staticmethod
    def _detect_format(data):
        for signature, extension in ScreenshotStore.SIGNATURES:
            if data.startswith(signature):
                return extension
        if len(data) >= 12 and data.startswith(b"RIFF") and data[8:12] == b"WEBP":
            return ".webp"
        return None

    @classmethod
    def _validate_image(cls, data, extension):
        """Decode and verify the image, not merely its file signature."""
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", Image.DecompressionBombWarning)
                image = Image.open(io.BytesIO(data))
                if image.format != cls.PIL_FORMATS.get(extension):
                    return False
                width, height = image.size
                if (
                    width < 1
                    or height < 1
                    or width > cls.MAX_DIMENSION
                    or height > cls.MAX_DIMENSION
                    or width * height > cls.MAX_PIXELS
                ):
                    return False
                image.verify()
        except (
            OSError,
            ValueError,
            SyntaxError,
            UnidentifiedImageError,
            Image.DecompressionBombError,
            Image.DecompressionBombWarning,
        ):
            return False
        return True

    def _read(self):
        if not self.metadata_path.exists():
            return []
        with self.metadata_path.open("r", encoding="utf-8") as handle:
            records = json.load(handle)
        if not isinstance(records, list) or any(
            not isinstance(record, dict) for record in records
        ):
            raise ValueError("Invalid screenshot metadata")
        return records

    def list_items(self):
        with self._lock:
            return list(reversed(self._read()))

    def add(self, stream):
        data = stream.read(self.MAX_BYTES + 1)
        if not data:
            raise ValueError("Empty screenshot")
        if len(data) > self.MAX_BYTES:
            raise OverflowError("Screenshot too large")
        extension = self._detect_format(data)
        if extension is None or not self._validate_image(data, extension):
            raise ValueError("Invalid or unsupported image data")
        with self._lock:
            records = self._read()
            if len(records) >= self.MAX_FILES:
                raise OverflowError("Screenshot capacity reached")
            item_id = uuid.uuid4().hex
            filename = item_id + extension
            self.directory.mkdir(parents=True, exist_ok=True)
            destination = self.directory / filename
            fd, temp_name = tempfile.mkstemp(prefix=".upload-", dir=str(self.directory))
            try:
                with os.fdopen(fd, "wb") as handle:
                    handle.write(data)
                    handle.flush()
                    os.fsync(handle.fileno())
                os.replace(temp_name, destination)
            finally:
                if os.path.exists(temp_name):
                    os.unlink(temp_name)
            record = {
                "id": item_id,
                "filename": filename,
                "format": extension.lstrip("."),
                "size_bytes": len(data),
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
            records.append(record)
            try:
                self._write(records)
            except OSError:
                destination.unlink(missing_ok=True)
                raise
            return record

    def get_path(self, item_id):
        with self._lock:
            records = self._read()
            selected = next((item for item in records if item.get("id") == item_id), None)
            if selected is None:
                return None
            filename = selected.get("filename", "")
            if Path(filename).name != filename or not filename.startswith(item_id + "."):
                raise ValueError("Invalid screenshot filename")
            target = self.directory / filename
            if not target.is_file():
                return None
            return target, selected.get("format")

    def delete(self, item_id):
        with self._lock:
            records = self._read()
            selected = next((item for item in records if item.get("id") == item_id), None)
            if selected is None:
                return False
            filename = selected.get("filename", "")
            if Path(filename).name != filename or not filename.startswith(item_id + "."):
                raise ValueError("Invalid screenshot filename")
            target = self.directory / filename
            if target.exists():
                target.unlink()
            self._write([item for item in records if item.get("id") != item_id])
            return True

    def _write(self, records):
        self.directory.mkdir(parents=True, exist_ok=True)
        fd, temp_name = tempfile.mkstemp(prefix=".metadata-", suffix=".tmp", dir=str(self.directory))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(records, handle, ensure_ascii=False, indent=2)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_name, self.metadata_path)
        finally:
            if os.path.exists(temp_name):
                os.unlink(temp_name)
