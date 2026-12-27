"""Compare matched startup schedules without joining clocks or crediting truncated audio."""
import hashlib
import json
from pathlib import Path
import sys
from collections import Counter, defaultdict
import cv2
import recovery_review as audit
from clarity_review import times
from digit_pose import check
from unseen_review import load, tracker_pass

PIN = "09204693bd844c26a01a765dffab42cefe02b5c07229320c04494136d5e6536e"
NAMES = [f"quadM{i}4" for i in range(6)] + ["quadMsplit4", "quadMhold4"]


def verify(root):
    frozen = load(root/"frozen.json")
    expected = load(root.parent/"zeros"/"pins.json")
    expected.update({"variants.json": PIN,
                     "duplicate_guard.py": "e55ed37ca8c067c8242bfe44e1110441e91b9d80fad609fce49a52577d146e05",
                     "producer.py": "2ff16cd597df92c3d7a9757c1ce27b7f403f25169fa1261e356923be9b5c616e"})
    if root.name == "onset":
        expected["run.py"] = "3665dde8efc1d9c79e632b8adee1453bba2f44cc33de321014cd690c46861a54"
    assert frozen == expected
    for name, digest in frozen.items():
        data = (root/name).read_bytes().replace(b"\r\n", b"\n")
        if name == "duplicate_guard.py":
            digest = "b297f093ca1d47387673cabb2cb9a820397ffd09ade105828d95fdeb0f654a7e"
        if name in ("variants.json","producer.py"):
            data = data.replace(b"\n", b"\r\n")
        assert hashlib.sha256(data).hexdigest() == digest, name


def score(root, tracked, transcripts):
    sys.path.insert(0, str(root))
    from phonetic_score import decode
    from read_id import digits, _score, _decode
    diagnostic = defaultdict(Counter)
    config = load(root/"variants.json")
    assert list(config) == NAMES
    audit.PIN, audit.NAMES = PIN, NAMES
    decoded = {h: decode(t) or "" for h,t in transcripts.items()}
    report = audit.review(root, tracked, decoded, count=6, voice="Microsoft David Desktop")
    times(report, root, 6)
    for run in report["runs"]:
        name = run["name"]
        folder = root/name
        run["view"] = check(folder, config[name])
        assert load(folder/"shutdown.json")["returncode"] == 0
        d = load(folder/"receipt.json")
        frames = d["frames"]
        start = frames[0]["frame"].get("startup_ns")
        if root.name == "onset":
            assert start["warm_start"] < start["warm_end"] <= start["go"] <= start["marker"]
            run["prestart_ms"] = round((start["warm_end"]-start["warm_start"])/1e6,2)
        truth = load(folder/"truth.json")
        first = {}
        lookup = {}
        for e in frames:
            row = e["row"]
            lookup[row["stem"]] = e
            code = truth[row["stem"]+".png"]["target"]["id"]
            first.setdefault(code, row["due"])
            if code and name in NAMES[:6] and row["label"] == "box":
                im = cv2.imread(str(folder/"scenes"/(row["stem"]+".png")))
                roi = row["evidence"]["roi"]
                suffix, _ = digits(im, roi)
                stats = diagnostic[code]
                stats["box"] += 1
                stats["suffix_exact" if suffix == code[2:] else "suffix_wrong" if suffix else "suffix_empty"] += 1
                votes = [_decode(im,roi,*box) for box in ((.31,.61,.07),(.29,.63,.02))]
                stats["both_prefixes_confident_correct"] += int(all(
                    _score(v[:2])[0] == code[:2] and _score(v[:2])[1] >= .95 for v in votes))
                stats["confident_nonmatching_text"] += int(any(
                    _score(v)[0] != code and _score(v)[1] >= .95 for v in votes))
        seen = set()
        for event, job in zip(run["replies"], d["replies"], strict=True):
            e = lookup[event["origin"]]
            f = e["frame"]
            code = event["expected"]
            if "speech_worker_ns" in f:
                wait = f["speech_worker_ns"]-f["speech_submit_ns"]
                assert wait >= 0
                event["queue_ms"] = round(wait/1e6,2)
            if job["chunks"]:
                assert code == event["read"] and code not in seen and not event.get("wrong_id_audio")
                assert job["first_write"] == ["started", *job["chunks"][0][:2]]
                seen.add(code)
                event["presence_to_start_ms"] = round((job["chunks"][0][0]-first[code])/1e6,2)
                if job["status"] == "finished":
                    event["blind_text"] = transcripts[job["sha"]]
            elif job["status"] == "guard_duplicate":
                assert code in seen and job["first_write"][0] == "duplicate"
        run["receipt"] = tracked[name]["receipt"]
    report["ordinary_crop_diagnostics"] = diagnostic
    return report


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    root = Path(sys.argv[2]).resolve()
    assert root.name in ("onset","onset_base")
    verify(root)
    if sys.argv[1] == "track":
        result = tracker_pass(root, NAMES, local_tracker=True)
    elif sys.argv[1] == "score":
        result = score(root, load(Path(sys.argv[3])), load(Path(sys.argv[4])))
    else:
        raise ValueError("track or score")
    print(json.dumps(result, indent=2))
