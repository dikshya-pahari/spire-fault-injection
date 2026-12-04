import sys, argparse, subprocess, time, os

# Narek's run_replica.py + Prof. Babay's process-name log tags (from amybabay/spire, branch dev, docker/run_replica.py).
# Kept Narek's -f flag (fault injection mode) so docker-compose.yml and test_spire*.py work unchanged.

base_dir = "/app/spire"
log_dir = f"{base_dir}/logs"

def get_args(argv):
    parser = argparse.ArgumentParser(description="Run a Spire replica with given ID")
    parser.add_argument('-id', required=True, type=int, help='Replica ID (1 to num_replicas)')
    parser.add_argument('-f', required=False, type=int, default=0, help='Fault injection mode for Prime (0-3)')
    return parser.parse_args()

def run_cmd(cmd: str, tag: str, log_file: str) -> subprocess.Popen:
    """Run shell command, prefixing each line with [tag] before streaming to stdout and log file."""
    print(cmd)
    os.makedirs(log_dir, exist_ok=True)
    # 2>&1 combines stderr with stdout; sed -u prepends the tag without buffering
    tee_cmd = f"{cmd} 2>&1 | sed -u 's/^/[{tag}] /' | tee -a {log_file}"
    return subprocess.Popen(tee_cmd, shell=True)

def main(argv):
    args = get_args(argv)
    i = args.id
    j = args.f
    ip = f"192.168.101.{100 + i}"

    spines_int_cmd = f"cd {base_dir}/spines/daemon && ./spines -p 8100 -c spines_int.conf -I {ip}"
    spines_ext_cmd = f"cd {base_dir}/spines/daemon && ./spines -p 8120 -c spines_ext.conf -I {ip}"
    sm_cmd         = f"cd {base_dir}/scada_master && ./scada_master {i} {i} {ip}:8100 {ip}:8120"
    prime_cmd      = f"cd {base_dir}/prime/bin && ./prime -i {i} -g {i} -f {j}"

    sp_proc = run_cmd(spines_int_cmd, f"spines_int_{i}", f"{log_dir}/out_spines_int_{i}.txt")
    run_cmd(spines_ext_cmd, f"spines_ext_{i}", f"{log_dir}/out_spines_ext_{i}.txt")
    time.sleep(5)   # from Prof. Babay's version: give Spines time to start before SCADA Master and Prime
    run_cmd(sm_cmd, f"scada_master_{i}", f"{log_dir}/out_sm_{i}.txt")
    run_cmd(prime_cmd, f"prime_{i}", f"{log_dir}/out_prime_{i}.txt")

    # Wait for internal spines to exit (keeps the container running)
    sp_proc.communicate()

if __name__ == "__main__":
    main(sys.argv[1:])