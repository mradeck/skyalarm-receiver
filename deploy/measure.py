"""Observe a local receiver for a bounded field trial. Output contains no positions."""

import argparse
import json
import time
from urllib.request import urlopen


def summarize(samples):
    first = None
    gap = worst = fresh = errors = 0
    frequencies = set()
    count = 0
    for second, sample in enumerate(samples):
        count += 1
        if sample is None:
            errors += 1
        else:
            for radio in sample["radios"].values():
                stamp = radio.get("lastPositionMs")
                if (
                    stamp
                    and 0 <= sample["generatedAtMs"] - stamp <= 5000
                    and radio.get("receivedMHz")
                ):
                    frequencies.add(radio["receivedMHz"])
        current = sample and any(
            t["kind"] == "drone" and not t["stale"] for t in sample["targets"]
        )
        if current:
            if first is None:
                first = second
            fresh += 1
            gap = 0
        else:
            gap += 1
            worst = max(gap, worst)
    return dict(
        seconds=count,
        firstFreshSecond=first,
        freshSeconds=fresh,
        longestGapSeconds=worst,
        unavailableSeconds=errors,
        observedMHz=sorted(frequencies),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=int, default=300)
    parser.add_argument("--port", type=int, default=8754)
    parser.add_argument("--demo", action="store_true")
    args = parser.parse_args()
    if not 1 <= args.seconds <= 86400:
        parser.error("Choose between 1 second and one day")

    def samples():
        start = time.monotonic()
        for i in range(args.seconds):
            time.sleep(max(0, start + i - time.monotonic()))
            try:
                with urlopen(
                    f"http://127.0.0.1:{args.port}/api/v1/traffic", timeout=0.8
                ) as response:
                    doc = json.load(response)
                if doc["demo"] != args.demo:
                    parser.error("Demo/real receiver mismatch")
                if abs(time.time() * 1000 - doc["generatedAtMs"]) > 3000:
                    raise ValueError
            except (OSError, ValueError, KeyError):
                yield None
            else:
                yield doc

    report = summarize(samples())
    print(json.dumps(dict(demo=args.demo, **report), indent=2))
    if report["unavailableSeconds"] == args.seconds:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
