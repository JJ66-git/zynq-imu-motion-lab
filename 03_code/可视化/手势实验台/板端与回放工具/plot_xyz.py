"""Draw frontal and axonometric views of an exported forearm trajectory as vector PDF."""

import argparse
import csv
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("file", type=Path)
    ap.add_argument("--out", type=Path, default=Path("forearm_trace.pdf"))
    args = ap.parse_args()
    with args.file.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    if not rows:
        raise ValueError("Empty trajectory file.")
    origins = {r["origin"] for r in rows}
    lengths = {float(r["arm_cm"]) for r in rows}
    if len(origins)!=1 or len(lengths)!=1:
        raise ValueError("Use one origin and one forearm length per plot.")
    data = np.array([[float(r[k]) for k in ("right_cm","forward_cm","up_cm")] for r in rows])
    ids = np.array([int(r["stroke"]) for r in rows])
    fig = plt.figure(figsize=(8.4,4.2), layout="constrained")
    space = fig.add_subplot(121, projection="3d")
    plane = fig.add_subplot(122)
    for stroke in np.unique(ids):
        x,y,z = data[ids==stroke].T
        space.plot(x,y,z,color="#247461",lw=2)
        plane.plot(x,z,color="#247461",lw=2)
        plane.scatter(x[:1],z[:1],s=11,color="#b06f32")
    span = max(2,np.ptp(data,axis=0).max())*.55
    centre = (data.max(axis=0)+data.min(axis=0))/2
    for fn,c in zip((space.set_xlim,space.set_ylim,space.set_zlim),centre):
        fn(c-span,c+span)
    space.set_box_aspect((1,1,1))
    space.set(xlabel="Right (cm)",ylabel="Forward (cm)",zlabel="Up (cm)",title="Estimated wrist trace")
    plane.set(xlabel="Right (cm)",ylabel="Up (cm)",title="Frontal projection",aspect="equal")
    plane.grid(alpha=.2)
    fig.suptitle(f"{origins.pop().upper()}  |  Fixed elbow  |  L = {lengths.pop():g} cm")
    fig.savefig(args.out)
    plt.close(fig)


if __name__ == "__main__":
    main()
