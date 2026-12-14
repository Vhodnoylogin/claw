"""Build or test the optional CLAW VR add-on from this checkout."""
import argparse
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("package", "test"))
    parser.add_argument("arguments", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    extras = args.arguments
    if extras[:1] == ["--"]:
        extras = extras[1:]
    if args.action == "package":
        return subprocess.call([sys.executable, str(ROOT / "src/main/components/vr-body/build.py"), *extras], cwd=ROOT)
    if extras:
        parser.error("test takes no additional arguments")
    for folder in ("src/test/components/vr-body", "src/test/components/private-nose",
                   "src/test/resources/inspection/vr-addon/player-avatars"):
        code = subprocess.call([sys.executable, "-m", "unittest", "discover", "-s", str(ROOT / folder)], cwd=ROOT)
        if code:
            return code
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
