"""Offline scene-specific VR view comparison. Requires NumPy and OpenCV.

Reads original PNGs. Scores agreement with known unobstructed patches of the
same room. This score is not a foreground area, a frame ID, or a headset test.
"""
import argparse
import hashlib
import json
from pathlib import Path

import cv2
import numpy as np

from visibility_intervention import check_series


def image(path):
    data = path.read_bytes()
    frame = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if frame is None or frame.shape != (2880, 2748, 3) or not data.startswith(b'\x89PNG\r\n\x1a\n'):
        raise ValueError(f"Expected the original TEST VR eye PNG at {path}")
    return cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), hashlib.sha256(data).hexdigest()


def points(frame):
    small = cv2.resize(frame, (1374, 1440), interpolation=cv2.INTER_AREA)
    roi = np.zeros_like(small)
    roi[28:1000, 28:-28] = 255
    keys, desc = cv2.SIFT_create(nfeatures=7200).detectAndCompute(small, roi)
    if desc is None or len(keys) < 40:
        raise ValueError("Too few image features for registration")
    return np.asarray([p.pt for p in keys], float) * 2, desc


def displacement(src, dst):
    """Reciprocal feature correspondence evaluated on a fixed wall landmark."""
    (p, x), (q, y) = src, dst
    matcher = cv2.BFMatcher(cv2.NORM_L2)

    def candidates(a, b):
        return {(m.queryIdx, m.trainIdx) for m, n in matcher.knnMatch(a, b, k=2)
                if m.distance < n.distance * .72}

    matches = candidates(x, y) & {(j, i) for i, j in candidates(y, x)}
    if len(matches) < 40:
        raise ValueError("Insufficient unique wall matches")
    left, right = np.array(sorted(matches)).T
    transform, mask = cv2.findHomography(p[left], q[right], cv2.RANSAC, 4., maxIters=3500, confidence=.999)
    if transform is None or mask.sum() < 40:
        raise ValueError("No reliable wall transformation")
    pt = np.array([[[1350., 1780.]]])
    delta = (cv2.perspectiveTransform(pt, transform) - pt)[0, 0]
    if not np.isfinite(delta).all():
        raise ValueError("Non-finite wall displacement")
    return delta


def patch_counts(reference, frame, xs, ys):
    """Count textured matches without treating uniform sky as a match or an occlusion."""
    if reference.shape != frame.shape or reference.ndim != 2:
        raise ValueError("Expected aligned grayscale images")
    matched = scored = 0
    for y in ys:
        for x in xs:
            patch = reference[y:y+96, x:x+96]
            area = frame[y-30:y+126, x-30:x+126]
            if area.shape != (156, 156) or patch.shape != (96, 96):
                raise ValueError("Incomplete comparison area")
            if patch.std() < 6:
                continue
            scored += 1
            peak = cv2.matchTemplate(area, patch, cv2.TM_CCOEFF_NORMED).max()
            matched += int(peak >= .80)
    return dict(matched=matched, scored=scored, total=len(xs)*len(ys))


def central_agreement(reference, frame):
    result = patch_counts(reference, frame, range(942, 1806, 96), range(960, 1824, 96))
    if result['scored'] != result['total']:
        raise ValueError("Uninformative reference tile")
    return result['matched']


def held_comparison(level_features, reference, frame, pitch):
    """Realm of Lorkhan with the virtual Vive. Check actual camera motion for each eye."""
    if pitch not in (0, 25):
        raise ValueError("Only level and 25 degree holds have calibrated shifts")
    dx, dy = displacement(level_features, points(frame))
    if not np.isfinite([dx, dy]).all() or abs(dx) >= 30 or abs(dy + (639 if pitch else 0)) >= 10:
        raise ValueError("Unsettled eye or changed view")
    center = patch_counts(reference, frame, range(942, 1806, 96), range(960, 1824, 96))
    lower = patch_counts(reference, frame, range(366, 2382, 96), range(2208, 2784, 96))
    return dict(shift=[round(float(dx), 2), round(float(dy), 2)], center=center, lower=lower)


def review(directory, reference, hide):
    record = json.loads((directory / 'CLAW-0140-LIFECYCLE.json').read_bytes())
    visible = check_series(record, hide)
    result = dict(visible=visible, tiles=81, samples=[], scope="offline mirror diagnostic only")
    for eye in ['left', 'right']:
        refs = [image(reference / phase / (eye + '.png'))
                for phase in ('downward-1', 'downward-held-1')]
        landmarks = [points(frame) for frame, _ in refs]
        for take in (1, 2):
            features = []
            hashes = []
            for index, pose in enumerate(['neutral', 'downward']):
                path = directory / 'claw-camera-eyes' / f'{pose}-held-{take}'
                capture = json.loads((path / 'capture.json').read_bytes())
                if capture[eye + 'Before']['scenePid'] != record['game']['pid']:
                    raise ValueError("Foreign compositor scene")
                frame, digest = image(path / (eye + '.png'))
                hashes.append(digest)
                features.append(points(frame))
                if np.abs(displacement(landmarks[index], features[index])).max() >= 30:
                    raise ValueError(f"Unmatched reference at {eye} {pose} {take}")
            dy = -float(displacement(*features)[1])
            if abs(dy - 639) >= 10:
                raise ValueError(f"Pitch change unconfirmed at {eye} {take}")
            result['samples'].append(dict(eye=eye, take=take, shift=round(dy, 2), sha256=hashes,
                                          reference=[h for _, h in refs],
                                          matched=central_agreement(refs[1][0], frame)))
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("reference", type=Path, help="Tamaska claw-camera-eyes directory from the scene")
    parser.add_argument("--hide", nargs="+", default=[])
    options = parser.parse_args()
    cv2.setNumThreads(2)
    cv2.setRNGSeed(29)
    print(json.dumps(review(options.run, options.reference, options.hide), indent=2))
