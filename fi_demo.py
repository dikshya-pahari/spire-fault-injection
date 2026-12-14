#!/usr/bin/env python3
"""
fi_demo.py - offline model of Prime's fault injection (prime/src/fault_injection.c)

  mode1  Aren's targeted mutation: when a sequence number ends in 0, replace it
         (and for PO_ACK also the incarnation) with rand(). Only PO_ACK and
         PRE_PREPARE are touched, and only on replica 1.
  mode2  Narek's random mutation: about 1 in 20 outgoing messages gets ONE random
         body byte overwritten with a random value.

Nothing here needs Docker or the repo. It builds messages with the same byte
layout as prime/src/packets.h, applies the same rules as the C code, and prints
before/after bytes. Python's random is not glibc's rand(), so the "random"
values differ from a real run; the rules and byte positions are the same.

Usage:
  python3 -I fi_demo.py mode1
  python3 -I fi_demo.py mode2 --messages 200
  python3 -I fi_demo.py mode2 --always        # mutate every message (for demos)
"""
import argparse
import hashlib
import random
import struct

HDR_SIZE = 160
MAX_SERVERS = 30           # MAX_NUM_SERVERS in prime/src/def.h
NUM_SERVERS = 4            # 3f+2k+1 with f=1, k=0 (the docker setup)
DIGEST_SIZE = 20
PART_SIZE = 32             # po_ack_part: originator(4) incarnation(4) seq_num(4) digest(20)
INCARNATION = 1790281302   # value seen in the run logs

PO_ACK, PRE_PREPARE, COMMIT = 2, 5, 7
TYPE_NAMES = {PO_ACK: "PO_ACK", PRE_PREPARE: "PRE_PREPARE", COMMIT: "COMMIT"}

# signed_message header: sig[128], mt_num, mt_index, site_id, machine_id, len,
# type, incarnation, monotonic_counter, global_configuration_number
HDR_FMT = "<128sHHIIIIIII"
assert struct.calcsize(HDR_FMT) == HDR_SIZE
OFF_LEN = 128 + 2 + 2 + 4 + 4      # 140
OFF_TYPE = OFF_LEN + 4             # 144


class CRand:
    """Stand-in for C srand()/rand(): rand() returns 0..2^31-1."""

    def __init__(self, seed):
        self.r = random.Random(seed)

    def srand(self, seed):
        self.r.seed(seed)

    def rand(self):
        return self.r.getrandbits(31)


# ---------------------------------------------------------------- builders
def digest_of(label):
    return hashlib.sha1(label.encode()).digest()          # 20 bytes, fake but stable


def header(machine_id, mtype, body_len):
    # signature is all zeros here: in Prime it is computed AFTER the mutation
    return struct.pack(HDR_FMT, bytes(128), 0, 0, 0, machine_id, body_len, mtype, 0, 0, 0)


def build_po_ack(parts):
    """parts = [(originator, incarnation, seq_num, digest), ...]"""
    body = struct.pack("<I", len(parts))
    body += struct.pack("<%dI" % MAX_SERVERS, *([INCARNATION] * MAX_SERVERS))
    for originator, inc, seq, dig in parts:
        body += struct.pack("<III20s", originator, inc, seq, dig)
    return bytearray(header(1, PO_ACK, len(body)) + body)


def build_commit(seq, view):
    body = struct.pack("<II20s", seq, view, digest_of("commit-%d" % seq))
    body += struct.pack("<%dI" % MAX_SERVERS, *([INCARNATION] * MAX_SERVERS))
    return bytearray(header(1, COMMIT, len(body)) + body)       # body = 148 bytes


def build_pre_prepare(seq, view):
    # simplified: the real body also holds proposal_digest, last_executed[] and
    # the cumulative acks (about 1.9 KB in the logs)
    body = struct.pack("<II", seq, view) + bytes(100)
    return bytearray(header(1, PRE_PREPARE, len(body)) + body)


def u32(msg, off):
    return struct.unpack_from("<I", msg, off)[0]


def put32(msg, off, val):
    struct.pack_into("<I", msg, off, val)


def hexs(b):
    return " ".join("%02X" % x for x in b)


def signed(v):
    return v - 256 if v >= 128 else v        # C `char` is signed on x86


# ------------------------------------------------------------------ mode 1
def mode1(msg, my_id, crand, now, fix_loop=False):
    """Port of the Use_FI == 1 branch. Returns the list of parts/items changed."""
    mtype = u32(msg, OFF_TYPE)
    body = HDR_SIZE
    changed = []
    if mtype == PO_ACK:
        n = u32(msg, body)
        part = body + 4 + MAX_SERVERS * 4
        for i in range(n):
            if my_id == 1 and u32(msg, part + 8) % 10 == 0:
                crand.srand(now)                       # srand(time(NULL))
                put32(msg, part + 8, crand.rand())     # seq.seq_num
                put32(msg, part + 4, crand.rand())     # seq.incarnation
                changed.append(i)
                part += PART_SIZE                      # C code advances ONLY here
            elif fix_loop:
                part += PART_SIZE
    elif mtype == PRE_PREPARE:
        if my_id == 1 and u32(msg, body) % 10 == 0:
            crand.srand(now)
            put32(msg, body, crand.rand())             # pp->seq_num
            changed.append(0)
    return changed


def show_part(msg, idx):
    start = HDR_SIZE + 4 + MAX_SERVERS * 4 + idx * PART_SIZE
    p = bytes(msg[start:start + PART_SIZE])
    orig, inc, seq = struct.unpack_from("<III", p)
    raw = "%s | %s | %s | %s .." % (hexs(p[0:4]), hexs(p[4:8]), hexs(p[8:12]), hexs(p[12:16]))
    return raw, "originator=%d incarnation=%d seq_num=%d" % (orig, inc, seq)


def cmd_mode1(args):
    now = args.seed
    print("MODE 1 (targeted), replica id = %d, srand(%d)\n" % (args.my_id, now))
    print("Part layout: originator | incarnation | seq_num | digest (first 4 of 20 bytes shown)\n")

    print("-- single-part PO_ACKs: only seq_num ending in 0 is hit --")
    new_vals = []
    for seq in (58, 59, 60, 70):
        msg = build_po_ack([(2, INCARNATION, seq, digest_of("req-%d" % seq))])
        b_raw, b_txt = show_part(msg, 0)
        changed = mode1(msg, args.my_id, CRand(now), now)
        a_raw, a_txt = show_part(msg, 0)
        if changed:
            print("seq_num=%-3d MUTATED" % seq)
            print("   before: %s\n           %s" % (b_raw, b_txt))
            print("   after : %s\n           %s" % (a_raw, a_txt))
            new_vals.append((a_txt.split("incarnation=")[1]))
        else:
            print("seq_num=%-3d untouched" % seq)
    if len(set(new_vals)) < len(new_vals):
        print("\nnote: both mutated acks got the SAME 'random' values, because the C code\n"
              "calls srand(time(NULL)) before every mutation (same second -> same numbers).")

    print("\n-- PRE_PREPARE (leader's ordering proposal): seq_num ending in 0 is hit --")
    for seq in (29, 30):
        msg = build_pre_prepare(seq, 1)
        before = bytes(msg[HDR_SIZE:HDR_SIZE + 4])
        changed = mode1(msg, args.my_id, CRand(now), now)
        after = bytes(msg[HDR_SIZE:HDR_SIZE + 4])
        print("seq_num=%-3d %s  %s -> %s  (%d -> %d)" % (
            seq, "MUTATED  " if changed else "untouched", hexs(before), hexs(after),
            struct.unpack("<I", before)[0], struct.unpack("<I", after)[0]))

    print("\n-- one PO_ACK carrying 3 parts, seq_nums 60, 61, 70 --")
    parts = [(2, INCARNATION, 60, digest_of("a")), (3, INCARNATION, 61, digest_of("b")),
             (4, INCARNATION, 70, digest_of("c"))]
    for fix in (False, True):
        msg = build_po_ack(parts)
        changed = mode1(msg, args.my_id, CRand(now), now, fix_loop=fix)
        print("%-34s mutated parts: %s" % (
            "loop as written in C:" if not fix else "with pointer advance moved out:", changed))
        for i in range(3):
            print("      part[%d] %s" % (i, show_part(msg, i)[1]))
    print("\nIn the C code `ack_part = ack_part + 1` sits inside the `if`, so after part 1\n"
          "(seq 61, no match) the pointer never moves again and part 2 (seq 70) is skipped.")


# ------------------------------------------------------------------ mode 2
def mode2(msg, crand, state, always=False):
    """Port of the Use_FI == 2 branch. Returns None, or (count, offset, old, new)."""
    state["count"] += 1
    if not always and crand.rand() % 20 != 1:
        return None
    mlen = u32(msg, OFF_LEN)
    offset = crand.rand() % mlen
    rand_val = crand.rand() % 256
    pos = HDR_SIZE + offset                    # +160 skips the signed_message header
    base = msg[pos]
    msg[pos] = rand_val
    return state["count"], offset, base, rand_val


def describe(mtype, off):
    if mtype == COMMIT:
        if off < 4:
            return "seq_num"
        if off < 8:
            return "view"
        if off < 28:
            return "digest[%d]" % (off - 8)
        return "preinstalled_incarnations[%d], byte %d" % ((off - 28) // 4, (off - 28) % 4)
    if mtype == PO_ACK:
        if off < 4:
            return "num_ack_parts"
        if off < 124:
            return "preinstalled_incarnations[%d], byte %d" % ((off - 4) // 4, (off - 4) % 4)
        k, r = divmod(off - 124, PART_SIZE)
        field = ("originator" if r < 4 else "seq.incarnation" if r < 8
                 else "seq.seq_num" if r < 12 else "digest[%d]" % (r - 12))
        return "ack_part[%d].%s" % (k, field)
    if mtype == PRE_PREPARE:
        return "seq_num" if off < 4 else "view" if off < 8 else "other fields (simplified body here)"
    return "?"


def window(buf, pos, radius=7):
    lo, hi = max(HDR_SIZE, pos - radius), min(len(buf), pos + radius + 1)
    return "".join("[%02X]" % buf[i] if i == pos else " %02X " % buf[i]
                   for i in range(lo, hi))


def random_message(rng, n):
    kind = n % 5
    if kind in (0, 2):
        return build_commit(100 + n, 1)
    if kind in (1, 3):
        seq = 100 + n
        return build_po_ack([(rng.randint(1, NUM_SERVERS), INCARNATION, seq, digest_of("r%d" % seq))])
    return build_pre_prepare(100 + n, 1)


def cmd_mode2(args):
    crand = CRand(args.seed)
    brng = random.Random(args.seed + 1)
    state = {"count": 0}
    hits = 0
    print("MODE 2 (random byte), %d messages, srand(%d)%s\n" % (
        args.messages, args.seed, ", --always (draw skipped)" if args.always else ""))
    for n in range(args.messages):
        msg = random_message(brng, n)
        orig = bytes(msg)
        res = mode2(msg, crand, state, args.always)
        if res is None:
            continue
        hits += 1
        count, off, base, new = res
        mtype = u32(msg, OFF_TYPE)
        name = TYPE_NAMES[mtype]
        mlen = u32(msg, OFF_LEN)
        print("Count: %d - Type: %s - Len: %d - Modified Byte: %d from %d to %d." % (
            count, name, mlen, off, signed(base), signed(new)))
        print("   field : %s" % describe(mtype, off))
        pos = HDR_SIZE + off
        print("   before: %s" % window(orig, pos))
        print("   after : %s" % window(msg, pos))
        if base == new:
            print("   (no-op: the byte already held that value)")
        elif mtype == COMMIT and 28 <= off < 28 + 4 * NUM_SERVERS:
            print("   receiver: memcmp of the incarnation vector would FAIL (order.c commit check)")
        elif mtype == COMMIT and off >= 28:
            print("   receiver: this slot is beyond the first %d entries that check compares" % NUM_SERVERS)
        print()
    print("mutated %d of %d messages (about 1 in 20 expected)" % (hits, args.messages))


def main():
    ap = argparse.ArgumentParser(description="Offline model of Prime's two fault-injection modes")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, fn in (("mode1", cmd_mode1), ("mode2", cmd_mode2)):
        p = sub.add_parser(name)
        p.add_argument("--seed", type=int, default=1790317823,
                       help="stands in for time(NULL) (default fixed, so output repeats)")
        p.add_argument("--my-id", type=int, default=1, help="replica id; mode 1 only acts when 1")
        if name == "mode2":
            p.add_argument("--messages", type=int, default=100)
            p.add_argument("--always", action="store_true", help="skip the 1-in-20 draw")
        p.set_defaults(func=fn)
    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()