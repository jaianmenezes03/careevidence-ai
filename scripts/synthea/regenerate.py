"""Regenerate the Synthea seed twice in isolated containers and compare it with the pin.

Downloads the pinned JAR into the ignored ``.local/`` directory when it is absent, verifies its
SHA-256, and never writes to ``data/``. Exits non-zero on any mismatch.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from careevidence.ingestion.synthea import (
    SyntheaPin,
    canonical_sha256,
    load_loinc_allowlist,
    load_pin,
    normalize_export,
)

ROOT = Path(__file__).resolve().parents[2]
PIN_DIRECTORY = ROOT / "data" / "synthea"
CACHE = ROOT / ".local" / "synthea"
TIMEOUT_SECONDS = 600


def ensure_jar(pin: SyntheaPin) -> Path:
    jar = CACHE / f"synthea-{pin.release}.jar"
    if not jar.exists():
        partial = jar.with_suffix(".partial")
        urllib.request.urlretrieve(pin.jar_url, partial)
        partial.replace(jar)
    with jar.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if digest != pin.jar_sha256:
        sys.exit(f"JAR checksum mismatch: {digest}")
    return jar


def generate(pin: SyntheaPin, jar: Path, output: Path) -> str:
    """Run the pinned generator without network and return the normalized checksum."""
    user = ["--user", f"{os.getuid()}:{os.getgid()}"] if sys.platform != "win32" else []
    command = [
        "docker", "run", "--rm", "--network", "none", "--cpus", "2", "--memory", "3g", *user,
        "-v", f"{jar}:/app/synthea.jar:ro", "-v", f"{output}:/out", "-w", "/tmp",
        pin.runtime_image, "java", "-Xmx2g", "-jar", "/app/synthea.jar",
        *pin.arguments, "--exporter.baseDirectory=/out",
    ]  # fmt: skip
    subprocess.run(command, check=True, capture_output=True, timeout=TIMEOUT_SECONDS)
    return canonical_sha256(normalize_export(output / "fhir", load_loinc_allowlist(PIN_DIRECTORY)))


def main() -> int:
    pin = load_pin(PIN_DIRECTORY / "pin.json")
    CACHE.mkdir(parents=True, exist_ok=True)
    jar = ensure_jar(pin)
    run_directory = Path(tempfile.mkdtemp(prefix="run-", dir=CACHE))
    outputs = [run_directory / name for name in ("first", "second")]
    for output in outputs:
        output.mkdir()
    with ThreadPoolExecutor(max_workers=2) as pool:
        digests = list(pool.map(lambda output: generate(pin, jar, output), outputs))
    matches = all(digest == pin.normalized_sha256 for digest in digests)
    print(json.dumps({"digests": digests, "expected": pin.normalized_sha256, "match": matches}))
    return 0 if matches else 1


if __name__ == "__main__":
    sys.exit(main())
