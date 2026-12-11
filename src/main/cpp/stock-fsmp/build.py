"""Build the stock FSMP companion from its exact source and verified SDK inputs."""

import argparse
import hashlib
import json
from pathlib import Path
from string import Template
import subprocess


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--recipe', type=Path, required=True)
    parser.add_argument('--bullet-closure', type=Path, required=True)
    parser.add_argument('--msvc-bin', type=Path, required=True)
    parser.add_argument('--commonlib-tree', type=Path, required=True)
    parser.add_argument('--commonlib-lib', type=Path, required=True)
    parser.add_argument('--dependency-prefix', type=Path, required=True)
    parser.add_argument('--bullet-headers', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    spec = json.loads(args.recipe.read_text(encoding='utf-8-sig'))
    closure = json.loads(args.bullet_closure.read_text(encoding='utf-8-sig'))['headers']
    source = args.recipe.resolve().parent
    variables = {key.upper(): str(value.resolve()) for key, value in vars(args).items()}
    variables['RECEIPT'] = str(source)
    variables['CLAW_REPOSITORY'] = str(source.parents[3])

    def expand(value):
        return Template(value).substitute(variables)

    for location, expected in spec['linkedToolsAndLibrariesSha256'].items():
        file = Path(expand(location))
        if sha(file) != expected:
            raise ValueError(f'Build input digest differs: {file}')
    for entry in closure:
        file = args.bullet_headers / entry['file']
        if not entry['exact'] or sha(file) != entry['sha256']:
            raise ValueError(f'Bullet header digest differs: {file}')
    if sha(source / 'upstream/PluginAPI.h') != '63f05b003c507b1b7925fde6e9f0b9e8a4a1c8dfe05453702f3364043c8d69b1':
        raise ValueError('FSMP public API header digest differs')
    args.out.mkdir()
    (args.out / 'obj').mkdir()
    (args.out / 'Release').mkdir()
    for index, command in enumerate(spec['commands']):
        log = args.out / f'{index:02}-tool.log'
        with log.open('wb') as stream:
            subprocess.run([expand(value) for value in command], cwd=source,
                           stdout=stream, stderr=subprocess.STDOUT, check=True)
    result = args.out / 'Release/CLAWStockFsmpMatrixReader.dll'
    receipt = {'sha256': sha(result), 'bytes': result.stat().st_size,
               'recipeSha256': sha(args.recipe), 'bulletClosureSha256': sha(args.bullet_closure)}
    (args.out / 'BUILD.json').write_text(json.dumps(receipt, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(receipt))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
