"""Offline reader for CLAW's local XML parts. Installers ship the original parts.

The profile/coat evaluator owns numeric validation. This module owns reference
syntax, the ordered input list and the legacy exchange view used by editors.
"""
import hashlib
from pathlib import Path
import re
from xml.etree import ElementTree as ET

MORPH = "MorphLinks.xml"
COAT = "CoatMatrix.xml"
CONFIG = "resources/config"


def _parse(data):
    if not data.isascii() or any(c in data for c in (b"&", b"<!", b"<?", b"\x7f")):
        raise ValueError("Expected printable ASCII matrix XML without declarations or entities")
    try:
        root = ET.fromstring(data)
    except ET.ParseError as e:
        raise ValueError("Malformed matrix XML") from e
    if any((node.text or "").strip() or (node.tail or "").strip() for node in root.iter()):
        raise ValueError("Unexpected matrix text")
    return root


def resolve(data, read, *, expand=False):
    """Return the XML tree and exact referenced payloads, reading each at most once."""
    # Old coat documents can contain comments. They never refer to external files.
    if len(data) > 1024 * 1024:
        raise ValueError("Oversized matrix index")
    comments = b"<!--" in data
    root = _parse(re.sub(rb"<!--.*?-->", b"", data, flags=re.S) if comments else data)
    if comments and (root.tag != "CoatMatrix" or root.get("schemaVersion") != "1"):
        raise ValueError("Comments are only supported in legacy coat matrices")
    morph = root.tag == "MorphLinkProfiles"
    if not morph and root.tag != "CoatMatrix":
        raise ValueError("Unexpected matrix document")
    budget = (1024 * 1024 if morph else 65536) - len(data)
    if budget < 0:
        raise ValueError("Oversized matrix index")
    if root.attrib == {"schemaVersion": "1"}:
        return root, {}
    if root.attrib != {"schemaVersion": "2"}:
        raise ValueError("Unexpected matrix schema")
    prefix = "morph-" if morph else "coat-"
    payloads, rules = {}, {}
    owners = root.findall("Profile") if morph else [root]
    if not owners or (morph and any(child.tag not in ("Profile", "Defaults") for child in root)):
        raise ValueError("Unexpected matrix index contents")
    for owner in owners:
        if not len(owner):
            raise ValueError("Empty matrix index")
        used, ordered = set(), []
        for ref in owner:
            name = ref.get("name", "")
            if (ref.tag != "Part" or set(ref.attrib) != {"name"} or len(ref) or len(name) > 64
                    or not re.fullmatch(prefix + "[a-z0-9-]+", name) or name in used):
                raise ValueError(f"Invalid or repeated matrix part {name!r}")
            used.add(name)
            if name not in rules:
                relative = f"matrices/{name}.xml"
                payloads[relative] = raw = read(relative)
                budget -= len(raw)
                if budget < 0:
                    raise ValueError("Oversized matrix parts")
                part = _parse(raw)
                if (part.tag != "MatrixPart" or part.attrib != {"schemaVersion": "1", "name": name}
                        or not len(part) or any(row.tag != "Rule" or len(row) for row in part)):
                    raise ValueError(f"Invalid matrix part {name}")
                rules[name] = list(part)
            ordered.extend(rules[name])
            if len(ordered) > 256:
                raise ValueError("Excessive combined matrix rules")
        if expand:
            owner[:] = [ET.Element("Rule", rule.attrib) for rule in ordered]
    if expand:
        root.set("schemaVersion", "1")
    return root, payloads


def load(path):
    """Private in-memory view for offline inspection or legacy interchange."""
    path = Path(path)
    return resolve(path.read_bytes(), lambda name: (path.parent / name).read_bytes(), expand=True)[0]


def interchange(root):
    ET.indent(root, space="  ")
    return ET.tostring(root, encoding="utf-8") + b"\n"


def fingerprint(path):
    """For v1 preserve the exact file pin. For v2 bind the index and all referenced bytes."""
    path = Path(path)
    data = path.read_bytes()
    digest = hashlib.sha256(data)
    if b"<Part" in data:
        _, parts = resolve(data, lambda name: (path.parent / name).read_bytes())
        for name, raw in sorted(parts.items()):
            digest.update(b"\0" + name.encode("ascii") + b"\0" + hashlib.sha256(raw).digest())
    return digest.hexdigest()


if __name__ == "__main__":
    import sys
    print(fingerprint(sys.argv[1]))
