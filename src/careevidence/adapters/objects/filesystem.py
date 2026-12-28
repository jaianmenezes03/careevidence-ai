"""Object store on a local directory, for tests and offline work."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

from careevidence.adapters.objects.integrity import require_declared_content, verified_content
from careevidence.domain.documents import DocumentVersion
from careevidence.domain.errors import NotFoundError, UpstreamUnavailableError
from careevidence.domain.validation import require_domain_id


class FilesystemObjectStore:
    """Implements ``ObjectStorePort`` over files named by object key."""

    def __init__(self, root: Path) -> None:
        self._root = root

    def put(self, version: DocumentVersion, content: bytes) -> None:
        require_declared_content(version, content)
        self._require_root()
        target = self._root / version.object_key
        if target.exists():
            verified_content(version, self._read_bounded(target, version))
            return
        target.parent.mkdir(parents=True, exist_ok=True)
        # A hard link publishes the complete file at once and, unlike a rename, never replaces
        # an existing original.
        handle, temporary = tempfile.mkstemp(dir=target.parent, prefix=".partial-")
        try:
            with os.fdopen(handle, "wb") as stream:
                stream.write(content)
            target.hardlink_to(temporary)
        except FileExistsError:
            verified_content(version, self._read_bounded(target, version))
        finally:
            Path(temporary).unlink(missing_ok=True)

    def read(self, version: DocumentVersion) -> bytes:
        self._require_root()
        target = self._root / version.object_key
        if not target.is_file():
            raise NotFoundError("Document content not found.")
        return verified_content(version, self._read_bounded(target, version))

    def list_keys(self, tenant_id: str) -> tuple[str, ...]:
        """List stored keys of one tenant, to report objects that no version refers to."""
        require_domain_id(tenant_id)
        self._require_root()
        files = (self._root / tenant_id).rglob("*")
        return tuple(
            sorted(
                path.relative_to(self._root).as_posix()
                for path in files
                if path.is_file() and not path.name.startswith(".partial-")
            )
        )

    def _require_root(self) -> None:
        if not self._root.is_dir():
            raise UpstreamUnavailableError("The object store is unavailable.")

    @staticmethod
    def _read_bounded(path: Path, version: DocumentVersion) -> bytes:
        with path.open("rb") as stream:
            return stream.read(version.size_bytes + 1)
