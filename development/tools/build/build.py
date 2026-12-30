"""Run CLAW checks or build one component in its own working directory."""
import argparse
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
CORE, VR, EDITOR = (ROOT / name for name in ("claw", "claw vr", "morphbench-plugin"))
RELEASE = ROOT / "tools/release-builder"
TOOLS = CORE / "src/python/build-tools"
SUITES = {
    "test": (CORE, ("python/unit", "python/physics", "python/vr", "components/contact-profiles")),
    "test-morphbench": (EDITOR, ("",)),
    "test-vr": (VR, ("components/vr-body", "components/contacts", "components/private-nose", "resources/inspection/vr-addon/player-avatars")),
    "test-release": (RELEASE, ("",)),
    "test-integration": (CORE, ("python/integration",)),
}
SCRIPTS = {
    "bodies": TOOLS / "fresh-body-pipeline.py",
    "plugins": TOOLS / "plugin.py",
    "morphbench-plugin": EDITOR / "src/build.py",
    "vr": VR / "src/components/vr-body/build.py",
    "check-vr-view": VR / "test/components/vr-body/check_view.py",
    "check-vr-geometry": VR / "test/components/vr-body/active_view.py",
    "vr-player-scene": VR / "test/components/vr-body/player_scene.py",
    "check-vr-player": VR / "test/components/vr-body/player_run.py",
    "package": RELEASE / "src/package-source-build.py",
    "prepare-core": RELEASE / "src/prepare-core-014.py",
    "package-core": RELEASE / "src/package-core-014.py",
    "check-se-gravity": CORE / "test/python/integration/gravity_reference.py",
    "package-vr": RELEASE / "src/package_vr.py",
    "package-vr-fomod": RELEASE / "src/package_vr_fomod.py",
    "vr-contacts": VR / "src/components/contacts/profiles.py",
    "check-vr-contacts": VR / "test/components/contacts/check_morphbench.py",
    "replay-vr-contacts": VR / "test/components/contacts/replay_pose.py",
    "package-vr-contacts": RELEASE / "src/package_vr_contacts.py",
}


class BuildPlan:
    def __init__(self, action, extra):
        self.cwd = VR if action in ("vr", "package-vr", "package-vr-fomod") or action.endswith("vr-contacts") else CORE
        if action in SUITES:
            self.cwd, groups = SUITES[action]
            self.commands = [[sys.executable, "-m", "unittest", "discover", "-s", self.cwd / "test" / group]
                             for group in groups]
            if action == "test":
                self.commands.extend(BuildPlan("test-morphbench", ()).commands)
            elif action == "test-integration":
                self.commands.append([sys.executable, CORE / "test/resources/inspection/validate.py"])
        elif action == "native":
            self.commands = [["pwsh", "-NoProfile", "-File", CORE / "src/cpp/build.ps1", *extra]]
        else:
            if action == "morphbench-plugin":
                self.cwd = EDITOR
            self.commands = [[sys.executable, SCRIPTS[action], *(["build"] if action == "plugins" else []), *extra]]

    def run(self):
        for command in self.commands:
            if code := subprocess.call(command, cwd=self.cwd):
                return code
        return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=(*SUITES, *SCRIPTS, "native"))
    parser.add_argument("arguments", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if args.action in SUITES and args.arguments:
        parser.error("test actions take no additional arguments")
    raise SystemExit(BuildPlan(args.action, args.arguments).run())
