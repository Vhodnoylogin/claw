"""Pack only the disposable stand-in script, leaving all game and dependency files external."""
import argparse
from pathlib import Path
from subprocess import run
from tempfile import TemporaryDirectory
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent


def build(compiler, imports, out):
    with TemporaryDirectory(dir=out.parent) as folder:
        result = Path(folder) / "Scripts"
        run([compiler, "--game=skyrim", "-i", imports, "-f", HERE / "skyrim.flg",
             "-o", result, HERE / "CLAWReachFixture.psc"], cwd=HERE, check=True)
        pex = result / "CLAWReachFixture.pex"
        if not pex.stat().st_size:
            raise ValueError("Empty PEX")
        with ZipFile(out, "x") as package:
            package.write(pex, "Scripts/CLAWReachFixture.pex")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for key in ("compiler", "imports", "out"):
        cli.add_argument(key, type=Path)
    args = cli.parse_args()
    build(args.compiler.resolve(), args.imports.resolve(), args.out.resolve())
