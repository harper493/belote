#!/usr/bin/env python3
import argparse
import gzip
import hashlib
import random
import struct
import sys
from collections import Counter, defaultdict
from typing import List, Tuple, Dict

# --- deck setup ---
SUITS = ["S", "H", "D", "C"]
RANKS = ["7", "8", "9", "J", "Q", "K", "10", "A"]
RANK_INDEX = {r: i for i, r in enumerate(RANKS)}
DECK = [r + s for s in SUITS for r in RANKS]
assert len(DECK) == 32

# --- helpers ---
def deal_once(deck: List[str]) -> Tuple[List[str], List[str], List[str], List[str]]:
    d = deck[:]
    random.shuffle(d)
    return (d[0:8], d[8:16], d[16:24], d[24:32])

def canonical_representation(hands) -> str:
    names = ["N", "E", "S", "W"]
    return ",".join(
        f"{name}:{' '.join(sorted(hand))}" for name, hand in zip(names, hands)
    )

def hash64(s: str) -> int:
    h = hashlib.sha1(s.encode("utf-8")).digest()
    return struct.unpack(">Q", h[:8])[0]

# --- analysis ---
def analyze_hand(hand: List[str]) -> Dict[str, object]:
    runstats = Counter()
    by_suit = defaultdict(list)
    by_rank = defaultdict(int)

    for card in hand:
        rank, suit = card[:-1], card[-1]
        by_suit[suit].append(RANK_INDEX[rank])
        by_rank[rank] += 1

    # runs
    for idxs in by_suit.values():
        idxs = sorted(idxs)
        run_len = 1
        for i in range(1, len(idxs)):
            if idxs[i] == idxs[i-1] + 1:
                run_len += 1
                if run_len == 3:
                    runstats["run3"] += 1
                elif run_len == 4:
                    runstats["run4"] += 1
                elif run_len == 5:
                    runstats["run5"] += 1
            else:
                run_len = 1

    # four of a kind
    for rank, cnt in by_rank.items():
        if cnt == 4:
            runstats["fourkind"] += 1

    counts = [len(by_suit[s]) for s in SUITS]
    suitdist = tuple(sorted(counts, reverse=True))
    return {"patterns": runstats, "suits": suitdist, "by_suit": by_suit}

def analyze_deal(hands) -> Dict[str, Dict[str, object]]:
    names = ["N", "E", "S", "W"]
    return {name: analyze_hand(hand) for name, hand in zip(names, hands)}

# --- main ---
def generate_deals(count: int,
                   outfile: str,
                   report_every: int = 10000,
                   stats_only: bool = False) -> None:
    written = 0
    tries = 0
    seen = set()
    global_patterns = Counter()
    global_suits = Counter()
    conditional_suit_stats = defaultdict(Counter)

    # per-deal file output if requested
    if outfile and outfile not in ("-", "") and not stats_only:
        if outfile.endswith(".gz"):
            fh = gzip.open(outfile, "wt", encoding="utf-8")
        else:
            fh = open(outfile, "w", encoding="utf-8")
        close_fh = True
    else:
        fh = None
        close_fh = False

    try:
        while written < count:
            tries += 1
            hands = deal_once(DECK)
            can = canonical_representation(hands)
            h64 = hash64(can)
            if h64 in seen:
                continue
            seen.add(h64)

            per_hand = analyze_deal(hands)
            for res in per_hand.values():
                global_patterns.update(res["patterns"])
                global_suits[res["suits"]] += 1

            # conditional suit stats
            my_hand = hands[0]
            other_hands = hands[1:]
            for suit in SUITS:
                my_count = sum(1 for c in my_hand if c[-1] == suit)
                remaining = 8 - my_count
                other_counts = tuple(sum(1 for c in hand if c[-1] == suit) for hand in other_hands)
                other_counts_key = tuple(sorted(other_counts, reverse=True))
                assert sum(other_counts_key) == remaining
                conditional_suit_stats[my_count][other_counts_key] += 1

            # optional per-deal output
            if fh:
                stats_str = " | ".join(
                    f"{name}:patterns={dict(res['patterns'])},suits={res['suits']}"
                    for name, res in per_hand.items()
                )
                fh.write(can + " || " + stats_str + "\n")

            written += 1
            if written % report_every == 0 or written == count:
                print(f"[{written}/{count}] deals (tries: {tries})", file=sys.stderr)
    finally:
        if fh and close_fh:
            fh.close()

    # --- global stats printed to stdout ---
    total_hands = written * 4
    def pct(x): return f"{(x/total_hands)*100:.2f}%"

    print(f"\nGlobal stats across {written} deals ({total_hands} hands):")
    print(f"- runs of 3: {global_patterns['run3']} ({pct(global_patterns['run3'])})")
    print(f"- runs of 4: {global_patterns['run4']} ({pct(global_patterns['run4'])})")
    print(f"- runs of 5: {global_patterns['run5']} ({pct(global_patterns['run5'])})")
    print(f"- four of a kind: {global_patterns['fourkind']} ({pct(global_patterns['fourkind'])})")

    print(f"\nSuit distribution frequencies (unordered partitions of 8 cards):")
    for dist, freq in global_suits.most_common(20):
        print(f"  {dist}: {freq} ({pct(freq)})")

    print(f"\nConditional suit distribution for other hands (combined across all suits, ignoring suit identity & permutations):")
    for my_count in sorted(conditional_suit_stats):
        total_for_my_count = sum(conditional_suit_stats[my_count].values())
        print(f"  My cards of a suit = {my_count} (total occurrences: {total_for_my_count}):")
        for other_counts, freq in conditional_suit_stats[my_count].most_common():
            pct_freq = freq / total_for_my_count * 100
            print(f"    {other_counts}: {freq} ({pct_freq:.2f}%)")

# --- CLI ---
def parse_args():
    p = argparse.ArgumentParser()
    p.add_argument("-c", "--count", type=int, default=1000,
                   help="number of unique deals to generate")
    p.add_argument("-o", "--outfile", type=str, default="-",
                   help="file for per-deal output (optional; use .gz for gzip)")
    p.add_argument("-r", "--report-every", type=int, default=10000,
                   help="progress report frequency")
    p.add_argument("-s", "--stats-only", action="store_true",
                   help="suppress per-deal output, only show global statistics")
    return p.parse_args()

if __name__ == "__main__":
    args = parse_args()
    generate_deals(args.count, args.outfile, args.report_every, args.stats_only)
