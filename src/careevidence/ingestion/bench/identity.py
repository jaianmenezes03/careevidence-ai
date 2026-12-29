"""Opaque IDs, fictional people and fictional services. All of them depend only on the plan."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import date, timedelta

from careevidence.domain.validation import require
from careevidence.ingestion.bench.styles import Language
from careevidence.ingestion.scenarios import ServiceFamily

SEED = "careevidence-bench-open-1"

_GIVEN = tuple(
    [
        "Marta",
        "Odell",
        "Priya",
        "Tomas",
        "Ines",
        "Bodhi",
        "Ursa",
        "Kellan",
        "Noor",
        "Wilma",
        "Dario",
        "Saoirse",
        "Emre",
        "Junia",
        "Pavel",
        "Thandi",
        "Lucio",
        "Greta",
        "Hamid",
        "Orla",
        "Mateus",
        "Yuki",
        "Silvan",
        "Adaeze",
        "Bruno",
        "Freya",
        "Idris",
        "Lena",
        "Rafe",
        "Zofia",
        "Caio",
        "Mirela",
        "Anton",
        "Bea",
        "Joram",
        "Teodora",
        "Viggo",
    ]
)
_FAMILY = tuple(
    [
        "Quillfeather",
        "Oakhollow",
        "Brindlemoor",
        "Tarnwick",
        "Lanternby",
        "Mossgrave",
        "Fennimarsh",
        "Copperlea",
        "Duskwater",
        "Hazelrigge",
        "Pebblecote",
        "Ravensmead",
        "Thistledown",
        "Umberlane",
        "Vexforth",
        "Wrenholt",
        "Yarrowby",
        "Ashenford",
        "Birchwhistle",
        "Cloudesmere",
        "Dapplewood",
        "Emberley",
        "Foxcombeth",
        "Gillyharrow",
        "Heronsgill",
        "Inkpenny",
        "Juniperell",
        "Kestrelow",
        "Larkenfell",
        "Marrowstone",
        "Nettlebeck",
    ]
)
_CLINICIANS = tuple(
    [
        "Lantern",
        "Sorrelby",
        "Cobblepot",
        "Windrow",
        "Applegarthe",
        "Silverbirk",
        "Merriwhen",
        "Stonecrop",
        "Tidewell",
        "Hollyoake",
        "Bramblewick",
        "Featherstow",
        "Kittiwake",
        "Loosestrife",
        "Oxbow",
        "Plumridge",
        "Rushmere",
    ]
)


@dataclass(frozen=True, slots=True)
class Service:
    """A fictional service. ``team`` names it without the common words of its full name."""

    code: str
    english: str
    portuguese: str
    team: str

    def name(self, language: Language) -> str:
        return self.portuguese if language is Language.PORTUGUESE else self.english


SERVICES: dict[ServiceFamily, tuple[Service, Service]] = {
    ServiceFamily.REFERRAL: (
        Service(
            "fict-svc-111",
            "Fictional specialist consultation Larkspur",
            "Consulta especializada fictícia Larkspur",
            "Larkspur",
        ),
        Service(
            "fict-svc-112",
            "Fictional specialist consultation Marigold",
            "Consulta especializada fictícia Marigold",
            "Marigold",
        ),
    ),
    ServiceFamily.IMAGING: (
        Service(
            "fict-svc-211",
            "Fictional imaging study Obsidian",
            "Exame de imagem fictício Obsidian",
            "Obsidian",
        ),
        Service(
            "fict-svc-212",
            "Fictional imaging study Porphyry",
            "Exame de imagem fictício Porphyry",
            "Porphyry",
        ),
    ),
    ServiceFamily.DEVICE: (
        Service(
            "fict-svc-311",
            "Fictional home device Sandpiper",
            "Aparelho domiciliar fictício Sandpiper",
            "Sandpiper",
        ),
        Service(
            "fict-svc-312",
            "Fictional home device Turnstone",
            "Aparelho domiciliar fictício Turnstone",
            "Turnstone",
        ),
    ),
}


def digest(*parts: object) -> str:
    return hashlib.sha256("/".join(map(str, (SEED, *parts))).encode()).hexdigest()


def opaque_id(prefix: str, *parts: object) -> str:
    """Return an ID that says nothing about the split, the slice or the status."""
    return f"{prefix}_{digest(prefix, *parts)[:12]}"


def document_number(*parts: object) -> str:
    """Return the number printed on a document: six digits, never a date."""
    return str(100_000 + int(digest("number", *parts)[:12], 16) % 900_000)


def _pick(pool: tuple[str, ...], index: int) -> str:
    return pool[index % len(pool)]


def person_name(cluster: int, position: int) -> tuple[str, str]:
    """Return a given and a family name. No two people of the bench share both."""
    require(position < 8, "A cluster has at most eight people.")
    index = cluster * 8 + position
    return _pick(_GIVEN, index), _pick(_FAMILY, index)


def clinician_name(cluster: int, position: int) -> tuple[str, str]:
    index = cluster * 2 + position
    return _pick(_GIVEN, index * 5 + 3), _pick(_CLINICIANS, index)


def birth_date(cluster: int, position: int) -> date:
    return date(1945, 1, 1) + timedelta(
        days=int(digest("birth", cluster, position)[:8], 16) % 18_000
    )
