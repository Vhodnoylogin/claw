from hashlib import file_digest
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
NPC = "test_CLAW - VR CBPC Contact Fixture.esp"


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def read(path):
    return json.loads(path.read_bytes())


def write(path, value):
    path.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def sha(path):
    with Path(path).open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def key(path):
    return path.replace("\\", "/").casefold()
