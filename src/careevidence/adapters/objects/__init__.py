"""Immutable object stores. Both adapters check every byte against the recorded hash."""

from careevidence.adapters.objects.filesystem import FilesystemObjectStore
from careevidence.adapters.objects.s3 import S3ObjectStore, open_s3_object_store

__all__ = ["FilesystemObjectStore", "S3ObjectStore", "open_s3_object_store"]
