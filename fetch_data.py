"""Restore the exact published dataset snapshot; normal app use is offline."""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
import tempfile
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent
URL = "https://archive.ics.uci.edu/static/public/498/incident%2Bmanagement%2Bprocess%2Benriched%2Bevent%2Blog.zip"
SHA256 = "6294e29a311647306bfdfc85783f7df66517c197b9cd49aa5ee36ba9c525d1d6"
DESTINATION = ROOT / "data" / "uci_incidents.zip"
MAX_BYTES = 10_000_000


def verify_payload(payload: bytes) -> None:
    actual = hashlib.sha256(payload).hexdigest()
    if actual != SHA256:
        raise ValueError(f"Source checksum changed: expected {SHA256}, received {actual}. Existing data was not replaced.")


def fetch(destination: Path = DESTINATION, refresh: bool = False) -> str:
    if destination.exists() and not refresh:
        verify_payload(destination.read_bytes())
        return "Verified existing snapshot; no download needed."
    request = Request(URL, headers={"User-Agent": "Support-Reliability-Replay/1.0 (reproducible dataset download)"})
    with urlopen(request, timeout=60) as response:
        payload = response.read(MAX_BYTES + 1)
    if len(payload) > MAX_BYTES:
        raise ValueError("Source exceeds the bounded download size; existing data was not replaced.")
    verify_payload(payload)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=destination.parent, prefix="uci-download-", suffix=".tmp", delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(payload)
        temporary.replace(destination)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return "Downloaded and verified the pinned UCI snapshot."


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh", action="store_true", help="Re-download and verify even if the local snapshot is present.")
    args = parser.parse_args()
    print(fetch(refresh=args.refresh))


if __name__ == "__main__":
    main()
