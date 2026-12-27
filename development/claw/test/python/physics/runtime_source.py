"""Read a top-level definition from its compiled unit, independent of function order."""
from pathlib import Path
import re

CPP = Path(__file__).resolve().parents[3] / "src/cpp"
UNITS = {name.stem: name.read_text(encoding="utf-8")
         for row in (CPP / "runtime-sources.txt").read_text().splitlines()
         if (name := CPP / row).suffix == ".cpp"}


def definition(unit, start):
    matches = re.findall(r"^" + re.escape(start) + r".*?^}", UNITS[unit], re.M | re.S)
    if len(matches) != 1:
        raise AssertionError(f"Expected one definition of {start} in {unit}.cpp, found {len(matches)}")
    return matches[0]
