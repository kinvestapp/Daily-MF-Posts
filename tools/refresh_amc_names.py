"""Refresh the AMC list from AMFI's NAVAll.txt (AMC header lines) into compliance/amc_names_amfi.txt.

    python tools/refresh_amc_names.py

agent_v2/fund_rules.py reads that file in addition to compliance/amc_names.yaml. Needs network access to
portal.amfiindia.com (not on this repository's default allowlist).
"""
import re
import sys
from pathlib import Path

import requests

URL = "https://portal.amfiindia.com/spages/NAVAll.txt"
OUT = Path(__file__).resolve().parent.parent / "compliance" / "amc_names_amfi.txt"


def amc_names(text):
    names = set()
    for line in text.splitlines():
        line = line.strip()
        if line and ";" not in line and re.search(r"mutual fund$", line, re.IGNORECASE):
            names.add(re.sub(r"\s*mutual fund$", "", line, flags=re.IGNORECASE).strip())
    return sorted(n for n in names if n)


def main():
    r = requests.get(URL, timeout=60)
    r.raise_for_status()
    names = amc_names(r.text)
    if len(names) < 30:
        sys.exit(f"only {len(names)} AMC names parsed; refusing to overwrite")
    OUT.write_text("\n".join(names) + "\n", encoding="utf-8")
    print(f"wrote {len(names)} AMC names to {OUT}")


if __name__ == "__main__":
    main()
