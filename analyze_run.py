#!/usr/bin/env python3
"""
analyze_run.py -- summarize one Spire/Prime test run folder.

Usage (from the project folder, in Git Bash):
    python analyze_run.py runs/baseline_1
    python analyze_run.py runs/fi2_1 --baseline runs/baseline_1
    python analyze_run.py "runs/fi1_nov16/PASS_11-16-2026 19-40-25.zip" --baseline runs/baseline_1

A run folder should contain the 4 replica logs and the benchmark output. Both naming styles work:
    spire1.txt ... spire4.txt            (manual baseline commands)
    spire1_output.txt ... spire4_output.txt   (saved by test_spire*.py -- note: these are lowercased)
    out_bench_0.txt (and optionally out_bench_1.txt)

With --baseline, it also lists Prime log message types that appear in this run but NOT in the
baseline run -- that is the "what's different from a fault-free run" list Prof. Babay asked for.
"""
import argparse, glob, os, re, sys, tempfile, zipfile
from collections import Counter

NUM_REPLICAS = 4


def find_log(folder, i):
    for name in (f"spire{i}.txt", f"spire{i}_output.txt"):
        p = os.path.join(folder, name)
        if os.path.exists(p):
            return p
    return None


def read(path):
    with open(path, errors="ignore") as f:
        return f.read().splitlines()


def leader_of(view):
    l = view % NUM_REPLICAS
    return NUM_REPLICAS if l == 0 else l


def normalize(line):
    """Turn a log line into a message 'type': drop tag + timestamp, replace numbers with N."""
    line = re.sub(r"^\[[a-z_0-9]+\]\s*", "", line, flags=re.I)
    line = re.sub(r"^\d+/\d+/\d+ [\d:.]+\s*", "", line)
    line = re.sub(r"0x[0-9a-f]+", "HEX", line, flags=re.I)
    line = re.sub(r"\d+", "N", line)
    return line.strip().lower()


def prime_lines(lines):
    # New logging has [prime_N] tags. Old (untagged) logs: fall back to every line.
    tagged = [l for l in lines if l.lower().startswith("[prime_")]
    return tagged if tagged else lines


def analyze_bench(folder):
    out = []
    for path in sorted(glob.glob(os.path.join(folder, "out_bench_*.txt"))):
        rows, lats, negative = [], [], 0
        finished = False
        sessions = 0
        for l in read(path):
            parts = l.split("\t")
            if len(parts) == 6 and all(p.strip().isdigit() for p in parts):
                sec, usec = int(parts[4]), int(parts[5])
                if sec > 10**9:          # unsigned wrap = negative time (clock glitch)
                    negative += 1
                    continue
                rows.append(int(parts[1]))
                lats.append(sec + usec / 1e6)
            if "Average / Min / Max Latency" in l:
                finished = True
            if "Benchmark Program:" in l:
                sessions += 1
        out.append({
            "file": os.path.basename(path),
            "updates": len(rows) + negative,
            "unique": len(set(rows)) + negative,
            "last_update": max(rows) if rows else 0,
            "finished": finished,
            "avg_ms": 1000 * sum(lats) / len(lats) if lats else None,
            "max_ms": 1000 * max(lats) if lats else None,
            "negative": negative,
            "sessions": sessions,
        })
    return out


def analyze_replica(lines):
    low = [l.lower() for l in lines]
    views = [int(m.group(1)) for l in low for m in [re.search(r"finished view change - now in view (\d+)", l)] if m]
    return {
        "crash": any("... goodbye" in l for l in low),
        "alarm_exit": any("exit caused by alarm" in l for l in low),
        "validate_fail": sum("validate failure" in l for l in low),
        "view_changes": len(views),
        "final_view": views[-1] if views else None,
        "suspicious": sum("leader suspicious" in l for l in low),
        "fi_mutations": sum(bool(re.search(r"fi[1-6]:|modified byte", l)) for l in low),
    }


def message_types(folder):
    c = Counter()
    for i in range(1, NUM_REPLICAS + 1):
        p = find_log(folder, i)
        if p:
            c.update(normalize(l) for l in prime_lines(read(p)) if l.strip())
    return c


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folder")
    ap.add_argument("--baseline", help="fault-free run folder to compare message types against")
    args = ap.parse_args()

    def open_run(path):
        # A run can be a folder or a .zip from test_harness_spire.py; zips are unpacked to a temp folder
        if path.lower().endswith(".zip") and os.path.isfile(path):
            tmp = tempfile.mkdtemp(prefix="run_")
            zipfile.ZipFile(path).extractall(tmp)
            return tmp
        if not os.path.isdir(path):
            sys.exit(f"Not found: {path}  (has this run been done and saved yet?)")
        return path

    label = args.folder
    args.folder = open_run(args.folder)
    if args.baseline:
        args.baseline = open_run(args.baseline)

    print(f"=== {label} ===\n")

    # Benchmark
    bench = analyze_bench(args.folder)
    if not bench:
        print("Benchmark: no out_bench_*.txt found\n")
    for b in bench:
        status = "FINISHED" if b["finished"] else "DID NOT FINISH (hang/timeout)"
        avg = f"{b['avg_ms']:.0f} ms" if b["avg_ms"] is not None else "-"
        mx = f"{b['max_ms']:.0f} ms" if b["max_ms"] is not None else "-"
        print(f"Benchmark {b['file']}: {status}; {b['updates']} replies (last update #{b['last_update']}); "
              f"avg latency {avg}, max {mx}" + (f"; {b['negative']} negative-time glitch(es)" if b["negative"] else ""))
        if b["finished"] and b["unique"] < 100 and b["sessions"] <= 1:
            print(f"  WARNING: only {b['unique']} of 100 updates got a reply ({100 - b['unique']} lost)")
        if b["sessions"] > 1:
            print(f"  WARNING: {b['file']} contains {b['sessions']} benchmark runs. The containers were probably not"
                  f"\n           shut down (docker compose down) before this run. Redo this run from fresh containers.")
    print()

    # Replicas
    print(f"{'replica':<8}{'crash':<7}{'alarm':<7}{'validate':<10}{'VCs':<6}{'final view (leader)':<22}{'suspicious':<12}{'FI mutations'}")
    for i in range(1, NUM_REPLICAS + 1):
        p = find_log(args.folder, i)
        if not p:
            print(f"spire{i:<3} (log missing)")
            continue
        r = analyze_replica(read(p))
        fv = f"{r['final_view']} (spire{leader_of(r['final_view'])})" if r["final_view"] else "-"
        print(f"spire{i:<3}{'YES' if r['crash'] else 'no':<7}{'YES' if r['alarm_exit'] else 'no':<7}"
              f"{r['validate_fail']:<10}{r['view_changes']:<6}{fv:<22}{r['suspicious']:<12}{r['fi_mutations']}")
    print("\nNote: in fault runs, spire1 is the faulty (lying) replica, so problems on spire1 are expected."
          "\n      What matters is spire2-4 (the honest replicas): any crash, alarm exit, or validate"
          "\n      failures there mean spire1's bad messages affected the honest replicas.\n")

    # Diff vs baseline
    if args.baseline:
        base = set(message_types(args.baseline))
        run = message_types(args.folder)
        new = [(t, n) for t, n in run.most_common() if t not in base]
        print(f"Prime message types in this run but NOT in the baseline: {len(new)}")
        for t, n in new[:40]:
            print(f"  {n:>6}  {t[:140]}")
        if len(new) > 40:
            print(f"  ... {len(new) - 40} more")


if __name__ == "__main__":
    main()