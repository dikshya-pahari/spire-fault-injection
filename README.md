# Fault Injection Testing of Prime (Spire)

MS Project, University of Pittsburgh, Fall 2026
Supervisor: Prof. Amy Babay (Resilient Systems and Societies Lab at PITT).

This repository tests how **Prime**, the Byzantine fault tolerant replication engine inside the **Spire** SCADA system, behaves when one of its four replicas sends corrupted messages. It compares random byte mutation with targeted, small-scope mutation of protocol fields.

The full write-up is in [`docs/report.docx`](docs/report.docx).

## Main findings

- **Honest replicas held up.** In 112 fault runs of modes FI=1 to FI=5 on one Linux machine, every run completed and no honest replica crashed.
- **Different faults are caught in different ways.** Random bytes are rejected by validation. A PRE_PREPARE with sequence number − 1 is flagged as inconsistent within about 20 ms. A PRE_PREPARE with a random or + 1 sequence number is not flagged; the leader is replaced about 65 ms later for being slow.
- **A liveness bug in the view change.** One corrupted `VC_PARTIAL_SIG` from the faulty replica can stop a view change from ever completing. Mode FI=6 reproduces it: 9 of 19 view changes stalled, against 0 of 27 for the same mode without the corrupted signature.
- **The failures seen in September were rare events.** With the original code, 153 of 154 re-runs passed. The original test script saved logs only for failed runs.

## How it works

Prime runs 4 replicas and is designed to tolerate 1 faulty replica. All four run in Docker containers, together with one client container.

- `spire1` is the faulty replica. Just before it signs and sends a message, a hook (`prime/src/fault_injection.c`, called from `SIG_Add_To_Pending_Messages` in `prime/src/signature.c`) changes the message.
- `spire2`, `spire3` and `spire4` are honest.
- In each run, 2 benchmark clients send 100 updates each, at 1 per second.

## Fault injection modes

Each mode is defined by **which messages** it changes (selection) and **how** it changes them (manipulation).

| `--fi` | Selection | Manipulation | Origin |
| --- | --- | --- | --- |
| 0 | None | None | Baseline |
| 1 | `PO_ACK` parts and `PRE_PREPARE`s whose sequence number is a multiple of 10 | Sequence number (and incarnation, for `PO_ACK`) set to a random value | Aren Alyahya, corrected here |
| 2 | Any message, probability 1 in 20 | One random byte overwritten | Narek Boghosian |
| 3 | `PO_ACK` parts and `PRE_PREPARE`s, probability 1 in 20 | Same as mode 1 | This project |
| 4 | Same as mode 3 | Sequence number + 1 | This project |
| 5 | Same as mode 3 | Sequence number − 1 | This project |
| 6 | Same as mode 5, plus every `VC_PARTIAL_SIG` | Sequence number − 1; one byte of the partial signature flipped | This project |

Pairs of modes differ in one thing only: 1 and 3 in selection; 2 and 3 in manipulation; 3, 4 and 5 in the size of the change; 5 and 6 in the corrupted partial signature.

## Results (Linux machine)

| Mode | Runs | Completed | Rejections per run (spire2) | View changes per run | spire1 crashed itself |
| --- | --- | --- | --- | --- | --- |
| Baseline | 5 | 5 | 0 | 0 | 0 |
| FI=1 | 10 | 10 | 0 | 1 | 0 |
| FI=2 | 10 | 10 | 16 to 398 | 1 | 4 |
| FI=3 | 30 | 30 | 0 | 0 or 1 | 8 |
| FI=4 | 30 | 30 | 0 | 0 or 1 | 7 |
| FI=5 | 32 | 32 | 0 or 1 | 0 or 1 | 0 |
| FI=6 | 20 | 11 | 0 or 1 | 9 view changes never completed | 0 |

Average latency was 26 to 31 ms in every completed run, the same as the baseline.

## Setup

Requirements: Docker with Compose, Git, Python 3. On Windows, use WSL with Docker Desktop and run all commands in the Ubuntu terminal.

```bash
git clone https://github.com/dikshya-pahari/spire-fault-injection.git
cd spire-fault-injection

# make the scripts runnable (needed on Linux)
grep -rlIZ --exclude-dir=.git '^#!' . | xargs -0 chmod +x

# build the image (10 to 20 minutes the first time)
docker build -t spire-img .
```

Key generation is the slow part of the build. To skip it on later builds, copy the keys out once:

```bash
docker create --name keytmp spire-img
docker cp keytmp:/app/spire/prebuilt_keys ./prebuilt_keys
docker rm keytmp
```

`prebuilt_keys/` holds private keys and is listed in `.gitignore`. Never commit it. Rebuild the image after any change to C code.

## Running experiments

### Fault runs

```bash
docker compose down
python3 -u test_harness_spire.py loop 2 --fi <1-6> 2>&1 | tee fiN_console.txt
```

- The harness first does 5 fault-free calibration runs to set the timeout, then repeats fault runs until you press Ctrl+C. One run takes about 2 minutes.
- A run is marked **FAIL** if the benchmark times out, or if spire2, spire3 or spire4 logs a crash. Otherwise it is marked **PASS**.
- Every run is saved as `PASS_<date time>.zip` or `FAIL_<date time>.zip`, holding the four replica logs and both client outputs.
- To confirm the mode during a fault run: `docker logs spire1 2>&1 | grep "FI Value at Launch"`.

PASS does not mean nothing happened. Use `analyze_run.py` to see rejections, view changes and missing replies.

### Baseline run

```bash
docker compose down
FAULT_INJ=0 docker compose up -d
sleep 15
docker exec spire-client python run_benchmark.py -n 2
mkdir -p runs/linux/baseline_N
for i in 1 2 3 4; do docker logs spire$i > runs/linux/baseline_N/spire$i.txt 2>&1; done
docker cp spire-client:app/spire/out_bench_0.txt runs/linux/baseline_N/
docker cp spire-client:app/spire/out_bench_1.txt runs/linux/baseline_N/
docker compose down
```

## Analyzing a run

```bash
python3 analyze_run.py "runs/linux/fi4/PASS_<date time>" --baseline runs/linux/baseline_1
```

For each run it reports:

- per client: whether it finished, the number of replies, and the latency
- per replica: crashes, validation failures, view changes, and fault injections
- with `--baseline`: log messages that appear in this run but never in the fault-free run

It counts only `validate failure` lines as rejections. Digest errors, `INCONSISTENT PP` detections and `tc_verify failed` lines are not counted and must be searched for in the logs.

## Repository layout

| Path | Contents |
| --- | --- |
| `docs/report.docx` | Project report |
| `prime/src/fault_injection.c` | The fault injection modes |
| `prime/src/prime.c` | Reads the `-f` mode flag |
| `test_harness_spire.py` | Runs experiments in a loop and saves every run |
| `analyze_run.py` | Summarizes one saved run |
| `run_replica.py`, `docker-compose.yml`, `Dockerfile` | Container setup |
| `runs/linux/` | Main results: baseline and FI=1 to FI=6 |
| `runs/windows/` | Earlier runs on a Windows laptop, and re-runs of the original code |
| `runs/README.md` | Description of every batch of runs |
| `test_spire_narek.py`, `test_spire_aren.py`, `run_replica_narek.py`, `prime/src/*.narek` | Original scripts and source files, kept for reference |
| `README_Spire.md`, `README_Confidential_Spire.md`, `README_Spire_Substation.md` | Spire's own documentation |

## Changes compared with the starting code

The starting point was Narek Boghosian's fork of Spire ([narekb8/spire](https://github.com/narekb8/spire), branch `testing-iteration-v2`).

| File | Change |
| --- | --- |
| `prime/src/fault_injection.c` | FI=1 fix: every `PO_ACK` part is now examined, not only the first. Removed the per-mutation re-seeding of the random generator. Added FI=3 to FI=6 and a log line for every mutation. |
| `prime/src/prime.c` | Accepts modes 0 to 6. |
| `run_replica.py` | Process-name tags on log lines and a 5 second start-up wait (from Prof. Babay). |
| `test_harness_spire.py` | One harness for all modes; saves every run; waits 15 seconds before the benchmark; sets the mode in a way that works on Linux. |
| `analyze_run.py` | New. |
| `benchmark/benchmark.cpp` | Guard against a negative histogram index that crashed the client. |
| `Dockerfile` | AlmaLinux 9, `gcc-c++` added, `qt5-devel` removed. |

## Known limits

- Each run tests at most one corrupted `PRE_PREPARE`, because spire1 does not become leader again after it is replaced.
- The injection changes spire1's own copy of the message, so spire1 sometimes crashes itself. A leader that keeps sending corrupted proposals has not been tested.
- The cause proposed for the view-change stall comes from reading `VIEW_Process_VC_Partial_Sig` in `prime/src/view_change.c`. It has not been confirmed by changing the code.
- Safety (whether replicas execute the same updates) is not checked.

## Acknowledgments

This work builds on Narek Boghosian's random fault injection mode and test environment, and on Aren Alyahya's targeted mutations. Spire and Prime are open-source software from Johns Hopkins University; see `LICENSE.txt` and `README_Spire.md`.