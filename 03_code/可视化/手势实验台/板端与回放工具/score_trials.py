"""Score human-labelled, nonoverlapping test windows in a single diagnostic CSV."""
import argparse
import csv
from bisect import bisect_left
from collections import Counter
from pathlib import Path

GESTURES = (3, 4, 5, 6)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("samples", type=Path)
    ap.add_argument("labels", type=Path)
    ap.add_argument("--out", type=Path, default=Path("trial_results.csv"))
    args = ap.parse_args()
    if args.out.resolve() in (args.samples.resolve(), args.labels.resolve()):
        raise ValueError("Choose a different output file.")
    with args.samples.open(encoding="utf-8-sig", newline="") as f:
        samples = list(csv.DictReader(f))
    if not samples or any(s["origin"] != "board" for s in samples):
        raise ValueError("Scored trials require board-labelled samples.")
    times = [int(s["ms"]) for s in samples]
    seq = [int(s["seq"]) for s in samples]
    if any(t <= u for u, t in zip(times, times[1:])) or any(b <= a for a,b in zip(seq,seq[1:])):
        raise ValueError("Clock or sequence reset; split recordings first.")
    with args.labels.open(encoding="utf-8-sig", newline="") as f:
        labels = list(csv.DictReader(f))
    if not labels: raise ValueError("No human labels.")
    counts, correct = Counter(), Counter()
    false_commands = bg_ms = tasks = task_ok = 0
    results, seen = [], set()
    end = -1
    for trial in sorted(labels, key=lambda a:int(a["start_ms"])):
        name = trial["trial"]
        start, stop, truth, wanted_page, wanted_detail = (int(trial[k]) for k in
                ("start_ms","stop_ms","truth","expected_page","expected_detail"))
        if not name or name in seen or truth not in (0, *GESTURES):
            raise ValueError("Invalid trial ID or class: " + name)
        if start < end or not times[0] <= start < stop <= times[-1]+1:
            raise ValueError("Overlap or window outside recording: " + name)
        if not 1 <= wanted_page <= 5 or wanted_detail not in (0,1):
            raise ValueError("Invalid expected application state.")
        seen.add(name); end=stop
        a,b = bisect_left(times,start), bisect_left(times,stop)
        if a==b: raise ValueError("Empty window: " + name)
        # Include gaps straddling either boundary of the labelled interval.
        gaps = sum(seq[i]-seq[i-1]-1 for i in range(max(1,a),min(len(seq),b+1))
                   if times[i]>start and times[i-1]<stop)
        if gaps:
            raise ValueError(f"{name}: {gaps} missing sequence numbers. Preserve the file and recollect this trial.")
        events = [s for s in samples[a:b] if int(s["state"])==2]
        candidates = [int(s["candidate"]) for s in events if int(s["candidate"])>0]
        sent = [int(s["command"]) for s in events if int(s["command"])>0]
        pred = 0 if not candidates else candidates[0] if len(candidates)==1 else "MULTI"
        target_cmds = [truth] if truth else []
        end_state = int(samples[b-1]["page"]), int(samples[b-1]["detail"])
        ok = sent==target_cmds and end_state==(wanted_page,wanted_detail)
        counts[truth]+=1
        correct[truth]+=pred==truth
        if truth:
            tasks+=1; task_ok+=ok
        else:
            false_commands+=len(sent); bg_ms+=stop-start
        results.append((name,truth,pred,len(sent),*end_state,int(ok)))
    with args.out.open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.writer(f);w.writerow(("trial","truth","prediction","commands","end_page","end_detail","task_success"))
        w.writerows(results)
    for k in GESTURES:
        print(f"G{k}: {correct[k]}/{counts[k]}")
    print(f"Known-class correct: {sum(correct[k] for k in GESTURES)}/{tasks}")
    print(f"Intentional task success: {task_ok}/{tasks}")
    if bg_ms:
        print(f"Background: {false_commands} unwanted commands in {bg_ms/60000:.3f} min ({false_commands*60000/bg_ms:.3f}/min)")
    print(args.out)


if __name__ == "__main__":
    main()
