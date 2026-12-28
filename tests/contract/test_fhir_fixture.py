"""The fixture-backed FHIR reader honors the shared contract."""

from __future__ import annotations

import pytest

from careevidence.adapters.fhir import build_fixture_reader
from careevidence.domain.errors import ValidationError
from careevidence.domain.ports import FhirReadPort
from tests.contract.fhir_contract import FIXTURE_DIR, FhirReadContract


@pytest.mark.contract
class TestFixtureFhirReader(FhirReadContract):
    @pytest.fixture(scope="class")
    def reader(self) -> FhirReadPort:
        return build_fixture_reader(FIXTURE_DIR / "fhir")


@pytest.mark.contract
def test_missing_fixture_directory_rejected(tmp_path_factory: pytest.TempPathFactory) -> None:
    with pytest.raises(ValidationError):
        build_fixture_reader(tmp_path_factory.mktemp("empty"))
