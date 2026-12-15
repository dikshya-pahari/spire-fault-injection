# Run logs

Every folder here is one batch of runs. Batches are grouped by the machine they ran on, because results from the two machines should not be compared directly (the Linux machine is faster and has far fewer spontaneous view changes).

Each run folder holds `spire1_output.txt` to `spire4_output.txt` (replica logs) and `out_bench_0.txt`, `out_bench_1.txt` (benchmark client output). Folders are named `PASS_<date time>` or `FAIL_<date time>` by the harness. spire1 is always the faulty replica.

## linux/ (AlmaLinux, native Docker, December 2026)

These are the main results. All batches use this repository's code and `test_harness_spire.py`.

| Folder | Mode | Runs | Notes |
| --- | --- | --- | --- |
| `baseline_1` to `baseline_5` | FI=0 | 5 | No faults |
| `fi1` | FI=1 | 10 | Targeted, every 10th seq, seq set to a random value |
| `fi2` | FI=2 | 10 | One random byte, 1 in 20 messages |
| `fi3` | FI=3 | 30 | Targeted, 1 in 20, seq set to a random value |
| `fi4` | FI=4 | 30 | Targeted, 1 in 20, seq + 1 |
| `fi5` | FI=5 | 32 | Targeted, 1 in 20, seq - 1 |
| `fi6` | FI=6 | 20 | FI=5 plus a corrupted VC_PARTIAL_SIG; 9 runs FAIL (view change never completes) |
| `narek_original/` | FI=1, FI=2 | 10, 10 | Narek's unchanged code and harness; console output only, 0 failures |

Each batch folder also holds its console output (`fiN_console.txt`).

## windows/ (Windows laptop, Docker Desktop on WSL2)

| Folder | Mode | Runs | Date | Notes |
| --- | --- | --- | --- | --- |
| `baseline_1` to `baseline_3` | FI=0 | 3 | Nov 16 | No faults |
| `fi2_nov16` | FI=2 | 5 | Nov 16 | Before the start-up wait and benchmark fix; do not use for comparisons |
| `fi1_nov16` | FI=1 | 6 | Nov 16 | Fixed setup |
| `fi3_nov16` | FI=3 | 10 | Nov 16 | Fixed setup |
| `fi2_nov16_fixed` | FI=2 | 11 | Nov 16 | Fixed setup |
| `fi3_overnight` | FI=3 | 104 | Nov 17 | Fixed setup |
| `sept_original_failures/` | FI=1, FI=2 | 5 | Sept | Logs of failed runs from September (original code and harness, which saved failures only) |
| `narek_original/fi1_console.txt` | FI=1 | 111 | Dec 14 | Narek's unchanged code; 0 failures |
| `narek_original/fi2_failed_run/` | FI=2 | 1 of 13 | Dec 14 | Narek's unchanged code; the one run that timed out (view change never completes) |

## Analyzing

```bash
python3 analyze_run.py runs/linux/fi4/PASS_<date time> --baseline runs/linux/baseline_1
```
