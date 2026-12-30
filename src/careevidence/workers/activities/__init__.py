"""Temporal activities. They call the application steps and hold no rules of their own."""

from careevidence.workers.activities.document_ingestion import DocumentIngestionActivities

__all__ = ["DocumentIngestionActivities"]
