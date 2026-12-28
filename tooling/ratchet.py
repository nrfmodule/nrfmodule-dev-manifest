"""Ratchet: a check may not get worse than its number in ratchet.txt.

  python ratchet.py <repo> <check> <count> [--file ratchet.txt]

Exit 0 when count is at or under the allowed number (0 when the repo has no
line), exit 1 when it is over. A count under the number asks to lower it.
"""
import argparse
import os
import sys

ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
ap.add_argument("repo")
ap.add_argument("check")
ap.add_argument("count", type=int)
ap.add_argument("--file", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "ratchet.txt"))
args = ap.parse_args()

allowed = 0
with open(args.file, encoding="utf-8") as fh:
    for line in fh:
        parts = line.split("#")[0].split()
        if parts[:2] == [args.repo, args.check]:
            allowed = int(parts[2])
if args.count > allowed:
    print(f"[ratchet] {args.repo} {args.check}: {args.count} findings, allowed {allowed}. Fix the new ones.")
    sys.exit(1)
if args.count < allowed:
    print(f"[ratchet] {args.repo} {args.check}: {args.count} findings, allowed {allowed}. Lower the number in ratchet.txt.")
