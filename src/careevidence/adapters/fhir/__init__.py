"""FHIR R4 read adapters. Every source is read through the same scoped reader."""

from careevidence.adapters.fhir.fixture import build_fixture_reader
from careevidence.adapters.fhir.reader import FhirSource, ScopedFhirReader

__all__ = ["FhirSource", "ScopedFhirReader", "build_fixture_reader"]
