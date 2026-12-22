"""Safe, filesystem-backed storage for project media.

The database stores metadata only. Files are written atomically under a
configured media root and are addressed by generated storage keys.
"""

import os
import re
from pathlib import Path
from typing import BinaryIO
from uuid import UUID, uuid4


class MediaStorageError(Exception):
    """Raised when a media storage operation cannot be completed."""


class MediaStorage:
    def __init__(self, root: str | Path, *, max_bytes: int = 512 * 1024 * 1024) -> None:
        if max_bytes <= 0:
            raise ValueError("max_bytes must be positive")
        self.root = Path(root).resolve()
        self.max_bytes = max_bytes

    def save_stream(
        self,
        project_id: UUID,
        source: BinaryIO,
        *,
        original_filename: str,
        chunk_size: int = 1024 * 1024,
    ) -> tuple[str, int]:
        """Stream a file to disk without loading the complete upload into RAM."""
        if chunk_size <= 0:
            raise ValueError("chunk_size must be positive")
        suffix = Path(original_filename).suffix.lower()
        if not re.fullmatch(r"\.[a-z0-9]{1,10}", suffix):
            suffix = ""
        asset_id = uuid4()
        relative = Path("projects") / str(project_id) / "media" / f"{asset_id}{suffix}"
        destination = self._resolve(relative.as_posix())
        destination.parent.mkdir(parents=True, exist_ok=True)
        temporary = destination.with_name(f".{destination.name}.{uuid4().hex}.part")
        total = 0
        try:
            with temporary.open("xb") as output:
                while True:
                    chunk = source.read(chunk_size)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > self.max_bytes:
                        raise MediaStorageError(
                            f"Media exceeds the configured {self.max_bytes}-byte limit"
                        )
                    output.write(chunk)
                output.flush()
                os.fsync(output.fileno())
            os.replace(temporary, destination)
        except Exception:
            temporary.unlink(missing_ok=True)
            raise
        return relative.as_posix(), total


    def adopt_file(
        self, project_id: UUID, source_path: str | Path, *, original_filename: str
    ) -> tuple[str, int]:
        """Atomically move a downloaded temporary file into project storage."""
        source = Path(source_path)
        if source.is_symlink() or not source.is_file():
            raise MediaStorageError("Temporary media file is not a regular file")
        size_bytes = source.stat().st_size
        if size_bytes > self.max_bytes:
            raise MediaStorageError(
                f"Media exceeds the configured {self.max_bytes}-byte limit"
            )
        suffix = Path(original_filename).suffix.lower()
        if not re.fullmatch(r"\.[a-z0-9]{1,10}", suffix):
            suffix = ""
        relative = Path("projects") / str(project_id) / "media" / f"{uuid4()}{suffix}"
        destination = self._resolve(relative.as_posix())
        destination.parent.mkdir(parents=True, exist_ok=True)
        os.replace(source, destination)
        return relative.as_posix(), size_bytes

    def copy_to_project(
        self, storage_key: str, project_id: UUID, *, original_filename: str
    ) -> tuple[str, int]:
        """Copy an existing asset into a new project's independent storage area."""
        source_path = self._resolve(storage_key)
        if not source_path.is_file():
            raise MediaStorageError("Source media file does not exist")
        with source_path.open("rb") as source:
            return self.save_stream(
                project_id, source, original_filename=original_filename
            )

    def resolve(self, storage_key: str) -> Path:
        """Resolve a stored key while rejecting traversal and absolute paths."""
        return self._resolve(storage_key)

    def delete(self, storage_key: str) -> bool:
        path = self._resolve(storage_key)
        if not path.is_file():
            return False
        path.unlink()
        return True

    def _resolve(self, storage_key: str) -> Path:
        candidate = Path(storage_key)
        if candidate.is_absolute():
            raise MediaStorageError("Absolute storage paths are not allowed")
        resolved = (self.root / candidate).resolve()
        if resolved == self.root or self.root not in resolved.parents:
            raise MediaStorageError("Storage key escapes the media root")
        return resolved
