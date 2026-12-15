"""Replay a CLAW SE audit without trusting a raw node list or a single material label."""
import json
import re
import sys
from pathlib import Path


def distinct_surfaces(chunks):
    if not isinstance(chunks, list) or not chunks or not all(isinstance(s, str) for s in chunks):
        raise ValueError("No serialized coat audit")
    expected = {"head", "body", "body_clawchest"}
    identities = {}
    for surface in json.loads("".join(chunks))["surfaces"]:
        name = surface["name"].casefold()
        if name not in expected:
            continue
        value = surface.get("geometryId")
        if name in identities or not isinstance(value, str) or not re.fullmatch("[1-9][0-9]*", value):
            raise ValueError("Ambiguous or absent geometry identity for " + name)
        identities[name] = value
    if identities.keys() != expected or len(set(identities.values())) != len(expected):
        raise ValueError("The coat audit does not identify three distinct surfaces")
    return identities


def check_result(result):
    observation, = [row["observation"] for row in result["checks"]
                    if row["name"] == "read-wolf-world-surface-audit-chunks"]
    return distinct_surfaces(observation["returned"])


if __name__ == "__main__":
    for path in sys.argv[1:]:
        print(json.dumps(check_result(json.loads(Path(path).read_bytes()))))
