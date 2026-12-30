"""Splits a range of p into shards of about equal work, with time and size estimates and the matching sbatch
flags. Standard library only, so it runs on a login node without the environment.

  python3 plan.py 100000 300000                 table for 8 shards covering 100000 <= p <= 300000
  python3 plan.py 100000 300000 --shards 16     the same range in 16 shards
  python3 plan.py 100000 300000 --flags         "<pmin> <pmax> <sbatch flags>" per shard (used by submit_harvest.sh)

A shard is a contiguous range of p, harvested by one job into its own store. One task of the harvester is
one prime, and a prime's pack file and catalog rows belong to that prime alone, so shards over disjoint
ranges have nothing in common and merge without conflicts (ssig/shards.py). The split is deterministic:
the same arguments always give the same ranges, which is what lets a resubmitted job find its snapshot.

The time model is an extrapolation from single tasks in a cloud container (see README.md), so the first
job on a cluster should be a small one, and SEC_PER_P below can be corrected from its log.
"""
import argparse, math

SEC_PER_P = 3.5e-4          # core-seconds per unit of p: 27.7 s at p = 80021, 56.6 s at p = 160001 (one core,
                            # degrees 2,3,5,7,11,13, no sets; 30 Dec 2026). Linear in p in that range.
EFF = 0.8                   # assumed efficiency of the worker pool (the parent process only writes the catalog)
GB_PER_P2 = 1.67e-10        # store size ~ GB_PER_P2 * P^2 for p <= P (README: 6.8 GB at 2e5, 15 at 3e5, 41 at 5e5)
GB_PER_CPU = 2              # memory requested per core; a worker needs well under 1 GB


def primes(lo, hi):
    s = bytearray([1]) * (hi + 1); s[0:2] = b"\0\0"
    for i in range(2, int(hi ** 0.5) + 1):
        if s[i]: s[i * i::i] = bytearray(len(range(i * i, hi + 1, i)))
    return [p for p in range(max(lo, 2), hi + 1) if s[p]]

def hms(hours):
    m = int(math.ceil(hours * 60)); return "%d-%02d:%02d:00" % (m // 1440, m % 1440 // 60, m % 60)

def shards(lo, hi, n, cpus):
    """Cut the primes in [lo, hi] where the running cost (proportional to the sum of p) passes k/n of the total."""
    ps = primes(lo, hi)
    if not ps: return []
    n = max(1, min(n, len(ps)))
    total, run, cuts, k = float(sum(ps)), 0.0, [0], 1
    for i, p in enumerate(ps):
        run += p
        while k < n and run >= total * k / n and i + 1 < len(ps) and i + 1 > cuts[-1]:
            cuts.append(i + 1); k += 1
    cuts.append(len(ps))
    rows = []
    for j in range(len(cuts) - 1):
        part = ps[cuts[j]:cuts[j + 1]]
        a = lo if j == 0 else part[0]
        b = hi if j == len(cuts) - 2 else ps[cuts[j + 1]] - 1
        core_h = SEC_PER_P * sum(part) / 3600
        hours = core_h / (cpus * EFF) + 0.1
        rows.append(dict(lo=a, hi=b, primes=len(part), core_h=core_h, hours=hours, limit=min(7 * 24, max(1, 3 * hours)),
                         gb=GB_PER_P2 * (b * b - a * a)))
    return rows

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("pmin", type=int); ap.add_argument("pmax", type=int)
    ap.add_argument("--shards", type=int, default=8); ap.add_argument("--cpus", type=int, default=16)
    ap.add_argument("--flags", action="store_true")
    a = ap.parse_args()
    rows = shards(a.pmin, a.pmax, a.shards, a.cpus)
    if a.flags:
        for r in rows:
            print(r["lo"], r["hi"], "--cpus-per-task=%d --mem=%dG --time=%s" % (a.cpus, GB_PER_CPU * a.cpus, hms(r["limit"])))
    else:
        print("%10s %10s %8s %11s %10s %12s %9s" % ("pmin", "pmax", "primes", "core-hours", "est. hours", "time limit", "shard GB"))
        for r in rows:
            print("%10d %10d %8d %11.1f %10.1f %12s %9.2f" % (r["lo"], r["hi"], r["primes"], r["core_h"], r["hours"], hms(r["limit"]), r["gb"]))
        print("total: %d primes, %.0f core-hours, %.1f GB; est. hours assumes %d cores per shard." % (
            sum(r["primes"] for r in rows), sum(r["core_h"] for r in rows), sum(r["gb"] for r in rows), a.cpus))
        if any(r["limit"] >= 7 * 24 for r in rows): print("A shard is at the 7-day limit of the base QoS: use more shards.")
