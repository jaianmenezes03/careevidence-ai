"""FHIR R4 read adapters. Every source is read through the same scoped reader."""

from careevidence.adapters.fhir.fixture import build_fixture_reader
from careevidence.adapters.fhir.hapi import HapiLimits, open_hapi_reader
from careevidence.adapters.fhir.reader import FhirSource, ScopedFhirReader

__all__ = [
    "FhirSource",
    "HapiLimits",
    "ScopedFhirReader",
    "build_fixture_reader",
    "open_hapi_reader",
]
