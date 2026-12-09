"""Copy ten seconds of board samples to stdout after the terminal start signal."""
import csv
from itertools import chain
from pathlib import Path
import sys
import time


def snapshot():
    with Path("/run/imu-p2/recent.csv").open(encoding="ascii", newline="") as f:
        reader = csv.reader(f)
        header = next(reader)
        rows = list(reader)
    if header[:3] != ["origin", "seq", "ms"] or not rows or rows[-1][0] != "board":
        raise RuntimeError("No board samples available")
    return header, rows


def main():
    header, rows = snapshot()
    end = int(rows[-1][1])
    deadline = time.monotonic() + 18
    samples = []
    start = None
    while time.monotonic() < deadline:
        time.sleep(0.15)
        _, rows = snapshot()
        newest = int(rows[-1][1])
        if newest < end:
            raise RuntimeError("FIFO restarted during capture")
        if newest == end:
            continue
        if start is None:
            # Wait for a newly published snapshot, so the start cue is aligned to the board.
            start = newest + 1
            end = newest
            print("START - hold still, turn, gently shake, then hold still", file=sys.stderr, flush=True)
            continue
        for row in rows:
            seq = int(row[1])
            if seq <= end:
                continue
            if seq != end + 1:
                raise RuntimeError("Missing samples during capture")
            samples.append(row)
            end = seq
            if len(samples) == 1000:
                csv.writer(sys.stdout, lineterminator="\n").writerows(chain([header], samples))
                return
    raise RuntimeError("Timed out waiting for ten seconds of new samples")


if __name__ == "__main__":
    main()
