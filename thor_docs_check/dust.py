"""Check the "Chain | Threshold (base units)" table against /thorchain/inbound_addresses.

The table uses each chain's own base unit. The API uses THORChain's 1e8 fixed point.
"""
import re
from decimal import Decimal
from pathlib import Path

PER_COIN = {"sats": 10**8, "zats": 10**8, "gwei": 10**9, "uatom": 10**6, "lamports": 10**9, "drops": 10**6, "sun": 10**6}
HEADER = re.compile(r"^\|\s*Chain\s*\|\s*Threshold \(base units\)\s*\|", re.I)
ROW = re.compile(r"^\|\s*([A-Z]+)\s*\|\s*([\d,]+)\s+([a-z]+)\b")


def read_table(path):
    """Return {chain: (line number, amount in 1e8, text)}; unknown units give None."""
    rows, inside = {}, False
    for number, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        if HEADER.match(line):
            inside = True
        elif inside and not line.startswith("|"):
            break
        elif inside and ROW.match(line):
            chain, amount, unit = ROW.match(line).groups()
            value = Decimal(amount.replace(",", "")) * 10**8 / PER_COIN[unit] if unit in PER_COIN else None
            rows[chain] = (number, value, f"{amount} {unit}")
    return rows


def check(rows, inbound):
    problems, live = [], {i["chain"]: Decimal(i["dust_threshold"]) for i in inbound}
    for chain, (line, value, text) in rows.items():
        if chain in live and value != live[chain]:
            problems.append((line, "dust-threshold-differs", f"{chain}: docs {text} | live {live[chain]} (1e8 units)"))
    last = max((r[0] for r in rows.values()), default=0)
    for chain in sorted(set(live) - set(rows)):
        problems.append((last, "dust-threshold-missing", f"{chain}: live {live[chain]} (1e8 units)"))
    return problems
