"""Write a private, 2.5× breast-response TRI for the CBBE photo trial."""

import argparse
from pathlib import Path
import sys


sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'main/python/build-tools'))
from expressive_body import BREAST
from surface_edits import trip_records, write_trip


def amplify(data):
    magic, shapes = trip_records(data)
    affected = set()
    for shape, records in shapes:
        for record in records:
            if record[0] == BREAST:
                record[1] *= 2.5
                affected.add(shape)
    if not {'body', 'head', 'ChestBlend', 'fur_chest'} <= affected:
        raise ValueError('The female TRI lacks the combined body, head and chest fur response')
    return write_trip(magic, shapes)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    result = amplify(args.source.read_bytes())
    with args.output.open('xb') as stream:
        stream.write(result)


if __name__ == '__main__':
    main()
