# Fault Injection Testing of Prime (Spire)


MS Project, University of Pittsburgh (MSCS), Fall 2026
Supervisor: Prof. Amy Babay

This repository tests how **Prime**, the Byzantine-fault-tolerant (BFT) replication engine inside the **Spire** intrusion-tolerant SCADA system, behaves when one of its four replicas lies.

Spire is an intrusion-tolerant SCADA system for the power grid (www.dsn.jhu.edu/spire). Its component documentation is in `README_Spire.md`, `README_Confidential_Spire.md` and `README_Spire_Substation.md`.

---

## The idea

Prime runs 4 replicas and is designed to keep working correctly when 1 of them is malicious (f = 1, 3f + 1 = 4). We run all four in Docker. Replica **spire1** is the Byzantine (faulty) replica: just before it signs and sends a message, a fault-injection hook (`prime/src/fault_injection.c`, called from `SIG_Add_To_Pending_Messages` in `signature.c`) changes the message. Replicas **spire2–4** are honest. A benchmark client sends updates, and we check whether the honest replicas keep ordering them, whether they reject the bad messages, and whether anything crashes or hangs.

---

## Fault injection modes

Each mode answers two separate questions: **which messages** spire1 changes (selection), and **how** it changes them (manipulation).

| `-f` / `--fi` | Name | Author | Which messages | How they are changed |
| --- | --- | --- | --- | --- |
| 0 | Baseline | — | None | None |
| 1 | Targeted, fixed selection | Aren Alyahya (fixed in this project) | `PO_ACK` parts and `PRE_PREPARE`s whose sequence number is a multiple of 10 | `seq_num` (and `incarnation`) set to `rand()` |
| 2 | Random byte | Narek Boghosian | Any message, probability 1 in 20 | One random byte overwritten |
| 3 | Targeted, random selection | **New in this project** | `PO_ACK` parts and `PRE_PREPARE`s, probability 1 in 20 | `seq_num` (and `incarnation`) set to `rand()` |

FI=1 vs FI=3 differ only in selection; FI=2 vs FI=3 differ only in manipulation.

---

## What changed compared with Narek's fork

| File | Change |
| --- | --- |
| `prime/src/fault_injection.c` | **FI=1 fix:** `ack_part = (po_ack_part *)(ack_part + 1);` moved outside the `if`, so every ack part is checked, not just the first (confirmed by Prof. Babay). **Removed per-mutation `srand(time(NULL))`**, which gave every mutation in the same second the same value (Prime already seeds once at start-up). **Added FI=3.** FI=1 and FI=3 now log each mutation (`FI1:` / `FI3:` lines). |
| `prime/src/prime.c` | Accepts `-f 3`. |
| `run_replica.py` | Merged Prof. Babay's process-name log tags (`[prime_2]`, `[spines_int_2]`, …) and her 5 s start-up wait; kept the `-f` flag. |
| `test_harness_spire.py` | New harness based on `test_spire.py`: one file for all modes (`--fi`), **saves logs for every run** (zip named `PASS_…` or `FAIL_…`), saves both benchmark clients' output, and **waits 15 s** after `docker compose up` before starting the benchmark. |
| `analyze_run.py` | New: summarizes one run (folder or zip) and compares it with a baseline. |
| `benchmark/benchmark.cpp` | `if (index < 0) index = 0;` before updating the latency histogram, so a backwards clock jump in Docker no longer crashes the client. |
| `Dockerfile` | `FROM almalinux:9` (pinned) and `qt5-devel` removed, so the core build works. |
| `test_spire.py` | Narek's original harness, with Windows fixes only (kept for reference). |

---

## Setup

Requirements: Docker (Docker Desktop on Windows) and Python 3.

```bash
docker build -t spire-img .
```

The build compiles Spines, Prime, the SCADA Master and the benchmark (`make core`) and generates RSA keys. Key generation takes 10+ minutes the first time. To skip it on later builds, copy the keys out once:

```bash
docker create --name tmpkeys spire-img
docker cp tmpkeys:app/spire/prebuilt_keys ./prebuilt_keys
docker rm tmpkeys
```

`prebuilt_keys/` is listed in `.gitignore` and must never be committed. Rebuild the image after any change to C code.

---

## Running experiments

### Fault runs

```bash
docker compose down
python test_harness_spire.py loop 2 --fi <1|2|3>
```

- `2` = two benchmark clients, each sending 100 updates at 1 per second.
- First, 5 fault-free calibration runs set the timeout (average + max / 30).
- Then fault runs repeat until **Ctrl+C**. Each run prints `Run result: PASS` or `FAIL` and saves a zip.
- A run **FAILs** if the benchmark does not finish before the timeout, or if spire2–4 log `... goodbye` or `exit caused by alarm`. PASS does not mean nothing went wrong: use `analyze_run.py` for rejections, leader changes and missing replies.

> **Note:** the harness currently uses Windows `cmd` syntax (`set FAULT_INJ=N && docker compose up -d`). On Linux or in a GitHub Codespace this does not set the variable, and fault runs would silently run with FI=0. Change those two lines before running on Linux.

Move the zips into a folder per mode afterwards, for example:

```bash
mkdir -p runs/fi3_new
mv PASS_*.zip FAIL_*.zip runs/fi3_new/
```

### Baseline (no faults)

```bash
docker compose down
FAULT_INJ=0 docker compose up -d
sleep 15
docker exec spire-client python run_benchmark.py -n 2
mkdir -p runs/baseline_N
for i in 1 2 3 4; do docker logs spire$i > runs/baseline_N/spire$i.txt 2>&1; done
docker cp spire-client:app/spire/out_bench_0.txt runs/baseline_N/
docker cp spire-client:app/spire/out_bench_1.txt runs/baseline_N/
docker compose down
```

---

## Analyzing a run

```bash
python analyze_run.py runs/baseline_1
python analyze_run.py "runs/fi3_nov16/PASS_11-16-2026 20-32-33.zip" --baseline runs/baseline_1
for d in runs/fi3_nov16/*/; do python analyze_run.py "$d" --baseline runs/baseline_1; done
```

For each run it reports:

- whether each benchmark client finished, its reply count and latency, and a warning for unanswered updates
- per replica: crash, alarm exit, validate failures (rejected messages), view changes, final view and leader, "leader suspicious" count, FI mutations
- with `--baseline`: Prime log messages that appear in this run but never in the baseline

---

## Logs in this repository

| Folder | Contents |
| --- | --- |
| `runs/baseline_1` … `baseline_3` | Fault-free runs (no fault injection) |
| `runs/fi2_nov16` | FI=2, 5 runs, before the start-up wait and benchmark fix |
| `runs/fi1_nov16` | FI=1 (fixed code), 6 runs |
| `runs/fi3_nov16` | FI=3, 10 runs |
| `runs/fi2_nov16_fixed` | FI=2, 11 runs on the fixed setup |
| `runs/fi3_overnight` | FI=3, long overnight loop |
| `runs/old_sept` | Earliest runs: original harness, no start-up wait, FI=1 before its fixes |
| `runs/fi3_sanity_check.txt` | First FI=3 mutations, confirming the mode works |

Each run folder holds `spire1_output.txt` … `spire4_output.txt` (all processes of that replica, tagged) and `out_bench_0.txt`, `out_bench_1.txt` (one line per reply: client, update number, time, latency; then a latency histogram).

---

## Results (current setup: start-up wait, benchmark fix, fixed FI=1)

| Mode | Runs | Finished | Rejected messages per run (spire2) | View changes per run | spire1 crashed itself |
| --- | --- | --- | --- | --- | --- |
| Baseline | 3 | 3 | 0 | 0–6 | — |
| FI=2 random byte | 11 | 11 | 10–405 | 0–1 | 3 of 11 |
| FI=1 targeted, every 10th | 6 | 6 | 0 | 0–3 | 0 of 6 |
| FI=3 targeted, random 1 in 20 | 10 | 10 | 0 | 1–12 | 3 of 10 |

Normal reply time in the baseline is 44–67 ms per update.

### Findings about Prime

1. **Prime tolerated every fault we injected.** Across 27 fault runs on the current setup, no honest replica (spire2–4) crashed, no run hung, and every client reached its 100th update.
2. **Garbled messages are caught; believable lies are not.** Random-byte corruption (FI=2) was rejected by validation 10–405 times per run. Targeted corruption (FI=1, FI=3) changes a number into another valid-looking number, is signed afterwards, and passed validation every time (0 rejections).
3. **Most caught messages are client updates, not spire1's own messages.** The typical rejection is `invalid signature` together with `sig client failed` and `invalid update in po-request`: spire1 corrupts a client update inside its `PO_REQUEST` and then signs the whole message, so spire1's signature is valid but the client's signature inside it fails.
4. **Uncaught lies cost performance, not correctness.** With FI=3, half the runs had 9–12 view changes (baseline 0–6) and average latency rose up to about 4× normal. Each view change was triggered by `leader suspicious` (the leader's turnaround time going over the limit). FI=2, run on the same machine afterwards, stayed at 0–1 view changes with normal latency, so the effect comes from the targeted lies, not the machine.
5. **A faulty leader is replaced quickly.** When spire1 started as leader in FI=1 and sent a corrupted `PRE_PREPARE`, the honest replicas suspected it and moved to a new leader within about 35 ms; all updates were then answered.
6. **Corrupted acknowledgments are accepted silently.** When spire1 is not leader, targeted modes only corrupt `PO_ACK` parts (about 12–41 per run). The honest replicas logged no error at all. Whether these wrong sequence numbers quietly affect their bookkeeping has not been checked.

### Findings about the fault-injection methods

7. **How a message is changed matters more than which messages are picked.** FI=2 and FI=3 pick messages the same way (1 in 20) but behave in opposite ways: FI=2 is caught and harmless, FI=3 is never caught and causes leader churn.
8. **How messages are picked still matters.** FI=1 (every 10th sequence number) and FI=3 (random 1 in 20) make the same change, but FI=3 caused far more view changes (up to 12 vs up to 3).
9. **Random-byte fuzzing mostly hits unimportant messages.** In one FI=2 run, about 79% of corrupted messages were timing measurements (`RTT_*`, `TAT_*`), which Prime sends constantly and which are designed to tolerate an outlier; only about 18% hit ordering messages.
10. **The injection hook makes a lying leader crash itself.** The hook changes the message object spire1 also keeps for its own state. When spire1 is leader and corrupts its own `PRE_PREPARE`, it aborts (`assert: ord_slot N is null when creating pp for slot N+1`) in 3 of 10 FI=3 runs. A crashed leader is an easy case for Prime, so a leader that keeps lying is not yet tested; changing a copy of the message instead would fix this.

### Findings about the test setup

11. **"PASS" hides most of what happens.** The harness only checks for a timeout or a crash string. Runs marked PASS still had hundreds of rejected messages, and before the fixes below, missing replies and crashed clients. Saving and analyzing every run was necessary to see this.
12. **The benchmark must start after Prime is ready.** Without a wait, the first 8–17 updates of every run went unanswered because Prime was still starting up. A 15 s wait fixed this (at most updates #1–2 are missed now, when start-up lands in view 2).
13. **Clock jumps inside Docker crashed the benchmark client.** A backwards clock step gave a negative latency and an out-of-bounds histogram write. A one-line bounds check fixed it.
14. **The earliest failures have not come back.** The first runs (`runs/old_sept`, no start-up wait, FI=1 before its fixes) all ended in a view-change livelock (FI=2) or a silent freeze (FI=1). On the current setup, 0 of 50+ fault runs did. Whether faults during start-up caused those failures is still open.
15. **One unexplained loss.** In one FI=2 run, updates #26 and #86 never got a reply, while one corrupted `PO_REQUEST` from spire1 was rejected again about every 2 s until the end. Not yet traced.


## Notion notes:
https://app.notion.com/p/RUNS-41a3d8b5e2ea80e3a869f50ce561e8e1?source=copy_link
https://docs.google.com/document/d/1jSJlh9KihdW0oyM-a1A03myI74tMttIuH6DRKBCXxos/edit?usp=sharing
https://docs.google.com/document/d/1cWNxozIdBZpzgdvlhStcSlIpEmoQDU50YW5thKls-Gs/edit?usp=sharing
---

## Open work 

- Small-scope mutations: `seq_num` +1 / −1 instead of `rand()`.
- Mutate a copy of the message so a lying leader keeps running.

---

## Credits

- Spire and Prime: JHU / University of Pittsburgh distributed systems labs ([jhu-dsn](https://github.com/jhu-dsn))
- Fault-injection framework and random mode: Narek Boghosian
- Targeted mutation (FI=1): Aren Alyahya