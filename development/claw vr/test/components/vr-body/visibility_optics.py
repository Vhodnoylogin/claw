"""Offline scene-specific VR view comparison. Requires NumPy and OpenCV.

Reads original PNGs. Scores agreement with known unobstructed patches of the
same room. This score is not a foreground area, a frame ID, or a headset test.
"""
import argparse
import hashlib
import json
import time
from pathlib import Path

import cv2
import numpy as np

from active_view import player_observation
from player_scene import LOOKS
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


# The first mirror of a hold can still display the previous direction.
HOLDS = {"forward": (10, 17), "down": (9, 16), "level": (8, 14)}
ENDS = {"forward": "gaze 25", "down": "gaze 0", "level": "Nord restored"}
SWEEP_HOLDS = {**HOLDS, **dict.fromkeys(LOOKS, (10, 17))}
SWEEP_ENDS = {**ENDS, **dict(zip(("down", *LOOKS), (f"gaze {k}" for k in (*LOOKS, 0)), strict=True))}


def hold_plan(steps):
    return (SWEEP_HOLDS, SWEEP_ENDS) if "gaze up" in steps else (HOLDS, ENDS)


def hold_pitch(name, first, last, steps, proof):
    """Check the sampled interval and actual tracked pose before scoring pixels."""
    stage, number = name.split("-")
    positions, ends = hold_plan(steps)
    if (int(number) not in positions.get(stage, ()) or steps.index(name) != first
            or not first <= last < steps.index(ends[stage])):
        raise ValueError("Mirror outside settled hold")
    angle, yaw = LOOKS.get(stage, (25 if stage == "down" else 0, 0))
    if "gaze up" in steps:
        from gaze_sweep import pose
        actual = proof["pose"]
        rows = [[*r, d] for r, d in zip(actual["rotation"], actual["translationMetres"], strict=True)]
        pose({"hmdTrackingMatrix": rows}, (angle, yaw), (0, 1.65, 0))
    drift = proof["inHoldDrift"]
    if (not abs(proof["pose"]["pitchDownDegrees"] - angle) < .1 or len(drift) != 3
            or not all(0 <= d["orientationDegrees"] < .1 and 0 <= d["translationMetres"] < .001 for d in drift)):
        raise ValueError("Wrong pitch or tracking drift")
    return angle


def read(path):
    return json.loads(path.read_bytes())


def trigger_frame(run, state, name, index):
    sample = read(run / f"step-{index:03}.json")
    result = player_observation(state, sample)
    ev = sample["evidence"]
    if (state["id"] != run.name or ev["step"]["index"] != index or ev["step"]["name"] != name
            or ev["scenarioSha256"] != state["scenarioHash"] or result["geometry"]["status"] != "inventory"
            or type(result["producerFrame"]) is not int or result["producerFrame"] <= 0):
        raise ValueError(f"Wrong Geometry trigger at {name}")
    return result["producerFrame"]


def live_state(run):
    """A checkpoint can be replaced while the mirror reader is opening it."""
    for attempt in range(5):
        try:
            return read(run / "state.json")
        except (PermissionError, FileNotFoundError):
            if attempt == 4:
                raise
            time.sleep(.01)


def record_hold(directory, run, name, capture, eye_files):
    """Call the owner's mirror reader once during an existing managed VR session."""
    state = live_state(run)
    scenario = read(directory / "scenario.json")
    steps = [row["name"] for row in scenario["steps"]]
    first = steps.index(name)
    stage = name.partition("-")[0]
    positions, ends = hold_plan(steps)
    if (name not in {f"{stage}-{i}" for i in positions.get(stage, ())}
            or state["gameEdition"] != "vr" or state["done"] or state["restored"]
            or scenario != state["scenario"] or run.parent != Path(state["configuration"]["runtime"]) / "runs"
            or state["vrSkseDispatch"]["prelaunchVfs"]["runId"] != run.name
            or (run / f"step-{steps.index(ends[stage]):03}.json").exists()):
        raise ValueError("Not in an active VR hold")
    frame = trigger_frame(run, state, name, first)
    folder = directory / ("eyes-" + name)
    if folder.exists():
        raise FileExistsError(folder)
    capture(state["preflight"]["runtime"], state["game"].copy(), folder)
    end = live_state(run)
    if (end["done"] or end["restored"] or end["game"] != state["game"] or end["scenario"] != scenario
            or end["ownedWorldGeneration"] != state["ownedWorldGeneration"]
            or trigger_frame(run, end, name, first) != frame):
        raise ValueError("Session changed during capture")
    last = max(int(p.stem[5:]) for p in run.glob("step-???.json"))
    proof = eye_files(folder, state["game"])
    hold_pitch(name, first, last, steps, proof)
    with (folder / "verified.json").open("x", encoding="utf-8") as stream:
        json.dump(dict(first=first, last=last, frame=frame, eyes=proof), stream, allow_nan=False)
    return first, last


def held_pairs(directory, eye_files, *, sweep=False):
    """Read after player_run.verify. eye_files validates the original OpenVR pair against the game."""

    managed = read(directory / "managed.json")
    run = Path(managed["run"])
    state = read(run / "state.json")
    if (managed["result"] != "passed" or not managed["launchNoticeClosed"] or not managed["restored"]
            or not state["done"] or not state["restored"] or state["restoreErrors"]):
        raise ValueError("Expected a completed and restored VR run")
    scenario = read(run / "scenario.json")
    if scenario != state["scenario"] or scenario != read(directory / "scenario.json"):
        raise ValueError("Different VR scenario")
    steps = [step["name"] for step in scenario["steps"]]
    holds, _ = hold_plan(steps)
    if sweep and holds != SWEEP_HOLDS:
        raise ValueError("Missing sweep")
    for stage, positions in (holds if sweep else HOLDS).items():
        for index in positions:
            name = f"{stage}-{index}"
            folder = directory / ("eyes-" + name)
            row = read(folder / "verified.json")
            proof = eye_files(folder, state["game"])
            angle = hold_pitch(name, row["first"], row["last"], steps, proof)
            if (trigger_frame(run, state, name, row["first"]) != row["frame"]
                    or json.loads(json.dumps(proof)) != row["eyes"]):
                raise ValueError(f"Wrong game, player, geometry sample or capture at {name}")
            for side in ("left", "right"):
                frame, digest = image(folder / (side + ".png"))
                if digest != proof["eyes"][side]["sha256"]:
                    raise ValueError(f"Mirror changed at {name} {side}")
                yield name, angle, side, frame


def compare_holds(directory, reference, eye_files):
    """Use a clear eye from the matching pose, never the opposite eye or the first frame."""
    refs = {(side, pitch): frame for name, pitch, side, frame in held_pairs(reference, eye_files)
            if name in ("forward-17", "down-16")}
    level = {side: points(refs[side, 0]) for side in ("left", "right")}
    rows = []
    for name, pitch, side, frame in held_pairs(directory, eye_files):
        counts = held_comparison(level[side], refs[side, pitch], frame, pitch)
        if not counts["center"]["scored"] or not counts["lower"]["scored"]:
            raise ValueError("No textured reference patches")
        rows.append(dict(hold=name, angle=pitch, eye=side, **counts))
    return rows


def compare_deep(directory, reference, eye_files):
    """Compare per-eye textures, including normal differences in visible body area."""
    # Cross the two holds so even a reference compared to itself measures movement.
    other = {}
    for stage in ('deep', 'feet'):
        pair = SWEEP_HOLDS[stage]
        for a, b in (pair, pair[::-1]):
            other[f'{stage}-{a}'] = f'{stage}-{b}'
    images = {(name, side): frame for name, _, side, frame in held_pairs(reference, eye_files, sweep=True)
              if name in other}
    rows = []
    for name, angle, side, frame in held_pairs(directory, eye_files, sweep=True):
        if name not in other:
            continue
        ref = images.pop((other[name], side), None)
        if ref is None:
            raise ValueError('Missing counterpart at ' + name + ' ' + side)
        dx, dy = displacement(points(ref), points(frame))
        if not np.isfinite([dx, dy]).all() or max(abs(dx), abs(dy)) >= 30:
            raise ValueError('Different background at ' + name)
        row = dict(hold=name, reference=other[name], eye=side, angle=angle,
                   shift=[round(float(v), 3) for v in (dx, dy)])
        for key, y in (('center', 960), ('lower', 1728)):
            row[key] = patch_counts(ref, frame, range(798, 1950, 96), range(y, y + 768, 96))
            if not row[key]['scored']:
                raise ValueError('Uninformative texture at ' + name)
        rows.append(row)
    if images or len(rows) != 8:
        raise ValueError('Incomplete deep holds')
    return rows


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
    parser.add_argument("reference", type=Path, help="Tamaska eye directory or clear managed VR control")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--hide", nargs="+", default=[])
    mode.add_argument("--holds", action="store_true", help="Compare two managed Realm of Lorkhan trials")
    mode.add_argument("--deep-holds", action="store_true", help="Compare 60 and 75 degree sweep holds")
    options = parser.parse_args()
    cv2.setNumThreads(2)
    cv2.setRNGSeed(29)
    if options.holds or options.deep_holds:
        from held_eye_pair import eye_files
        compare = compare_deep if options.deep_holds else compare_holds
        result = compare(options.run, options.reference, eye_files)
    else:
        result = review(options.run, options.reference, options.hide)
    print(json.dumps(result, indent=2, allow_nan=False))
