"""Ticket card: the QR encoder and the choice of the ticket, run with Node.js."""
from __future__ import annotations

import base64
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
import qrcode

from custom_components.mammutmarsch.const import CARDS, DOMAIN

WWW = Path(__file__).parent.parent / "custom_components" / DOMAIN / "www"
NODE = shutil.which("node")
# GitHub runners have Node.js; a missing one must not skip silently there.
needs_node = pytest.mark.skipif(
    NODE is None and not os.environ.get("CI"), reason="Node.js not installed"
)

# Just enough browser for the module to load.
STUB = """
globalThis.HTMLElement = class {};
globalThis.window = globalThis;
globalThis.customElements = { get: () => undefined, define: () => {} };
const card = await import(process.argv[1]);
"""


def _node(script: str):
    # Node treats a .js file without package.json as CommonJS, a data: URL is a module.
    source = (WWW / "mammutmarsch-ticket-card.js").read_bytes()
    url = "data:text/javascript;base64," + base64.b64encode(source).decode()
    result = subprocess.run(
        [NODE, "--input-type=module", "-e", STUB + script, url],
        capture_output=True, text=True, check=True, timeout=60,
    )
    return json.loads(result.stdout)


def _reference(text: str, version: int, mask: int) -> list[list[int]]:
    code = qrcode.QRCode(
        version=version, border=0, mask_pattern=mask,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
    )
    code.add_data(qrcode.util.QRData(text.encode(), mode=qrcode.util.MODE_8BIT_BYTE))
    code.make(fit=False)
    return [[int(bool(cell)) for cell in row] for row in code.get_matrix()]


@needs_node
def test_qr_code_matches_reference_encoder() -> None:
    """Same symbol as the package qrcode, for one of the eight masks the standard allows."""
    texts = [
        "ticket/9000",
        "ticket/1234567",  # 14 characters, the most for version 1
        "ticket/12345678",  # 15 characters, version 2
        "ticket/1234567890123456789",  # 26 characters, the most for version 2
        "ticket/12345678901234567890",  # 27 characters, version 3
        *(f"ticket/{500000 + i * 8317}" for i in range(20)),
    ]
    matrices = _node(f"console.log(JSON.stringify({json.dumps(texts)}.map(card.qrMatrix)));")
    versions = set()
    for text, matrix in zip(texts, matrices, strict=True):
        version = (len(matrix) - 17) // 4
        versions.add(version)
        references = [_reference(text, version, mask) for mask in range(8)]
        assert references.count(matrix) == 1, text
    assert versions == {1, 2, 3}


@needs_node
def test_next_tickets() -> None:
    tickets = [
        {"id": 3, "date": "2027-03-06"},
        {"id": 1, "date": "2027-02-27"},
        {"id": 2, "date": "2027-02-27"},
    ]
    days = ["2027-01-01", "2027-02-27", "2027-02-28", "2027-03-07"]
    picked = _node(
        f"const t = {json.dumps(tickets)};"
        f"console.log(JSON.stringify([...{json.dumps(days)}.map((d) => "
        "card.nextTickets(t, d).map((x) => x.id)), card.nextTickets(undefined, '2027-01-01')]));"
    )
    # The ticket stays on the day itself; same-day tickets are all shown.
    assert picked == [[1, 2], [1, 2], [3], [], []]


def test_card_files_match_const() -> None:
    assert {p.name for p in WWW.glob("*.js")} == set(CARDS)
