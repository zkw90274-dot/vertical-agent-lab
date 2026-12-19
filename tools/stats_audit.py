#!/usr/bin/env python3
"""Offline statistics audit for repeated-trial ablation CSVs (stdlib only).

Usage: python tools/stats_audit.py CSV [CSV ...] [--json] [options]   (see --help)
Columns auto-detected (case_id/case/id, config/arm/condition/group,
passed/pass/top3/success/score) or set via --case-col/--arm-col/--outcome-col;
outcome passes if 1/true/yes/pass or numeric >= --threshold. Multiple CSVs are
concatenated (e.g. rounds 4+5+7). No network, no LLM calls, no file writes.

Method:
* Trial level: per-arm pass rate and two-sided Fisher exact p.
* Case level: a case fails if any trial fails; pairing (both / improved-only /
  baseline-only / both-failed), Fisher p on any-failure counts, exact two-sided
  McNemar p (binomial test on discordant cases, p=0.5).
* ICC(1) per arm by one-way random-effects ANOVA over cases:
  ICC = (MSB - MSW) / (MSB + (n0 - 1) * MSW), n0 = (N - sum(n_i^2)/N)/(k-1),
  n0 = m trials/case when balanced; cases independent, random case effect.
  Negative ICC -> 0 for design effect = 1 + (m-1)*ICC, n_eff = N/deff.
* Power: exact unconditional power of two-sided Fisher under Bin(n, p1) vs
  Bin(n, p2); required n starts at normal approximation
  ceil(((z_{1-alpha/2}+z_target)*sqrt(p1(1-p1)+p2(1-p2))/(p1-p2))^2) and walks
  to the first n whose exact power >= target.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
from bisect import bisect_right
from itertools import accumulate
from pathlib import Path
from statistics import NormalDist

CASE_COLS = ("case_id", "case", "id")
ARM_COLS = ("config", "arm", "condition", "group")
OUTCOME_COLS = ("passed", "pass", "top3", "success", "score")
BOOL_WORDS = {"1": 1, "true": 1, "yes": 1, "y": 1, "pass": 1, "passed": 1,
              "0": 0, "false": 0, "no": 0, "n": 0, "fail": 0, "failed": 0}
MAX_EXACT_N = 1000


def _pick(fields, candidates, override, flag):
    if override and override in fields:
        return override
    if not override:
        for name in candidates:
            if name in fields:
                return name
    raise SystemExit(f"missing column {flag}={override!r}; columns: {list(fields)}")


def _outcome(text, threshold):
    token = (text or "").strip().lower()
    if token in BOOL_WORDS:
        return BOOL_WORDS[token]
    try:
        return int(float(token) >= threshold)
    except ValueError:
        raise SystemExit(f"cannot parse outcome value {text!r}") from None


def load_rows(paths, case_col=None, arm_col=None, outcome_col=None, threshold=1.0):
    rows = []
    for path in paths:
        p = Path(path)
        if not p.is_file():
            raise SystemExit(f"input file not found: {path}")
        with p.open(encoding="utf-8-sig", newline="") as fh:
            reader = csv.DictReader(fh)
            fields = reader.fieldnames or []
            cc = _pick(fields, CASE_COLS, case_col, "--case-col")
            ac = _pick(fields, ARM_COLS, arm_col, "--arm-col")
            oc = _pick(fields, OUTCOME_COLS, outcome_col, "--outcome-col")
            rows += [{"input": p.as_posix(), "case": r[cc].strip(), "arm": r[ac].strip(),
                      "pass": _outcome(r[oc], threshold)} for r in reader]
    if not rows:
        raise SystemExit("no data rows found")
    return rows


def fisher_exact_two_sided(a, b, c, d):
    """Two-sided Fisher exact p for [[a, b], [c, d]] (sum of P <= P_observed)."""
    n1, n2, k = a + b, c + d, a + c
    if n1 + n2 == 0 or n1 == 0 or n2 == 0:
        return 1.0
    weight = lambda x: math.comb(n1, x) * math.comb(n2, k - x)
    observed = weight(a)
    lo, hi = max(0, k - n2), min(k, n1)
    tail = sum(w for w in map(weight, range(lo, hi + 1)) if w <= observed)
    return min(1.0, tail / math.comb(n1 + n2, k))


def mcnemar_exact_two_sided(b, c):
    """Exact two-sided McNemar p: binomial test on b+c discordant pairs, p=0.5."""
    n = b + c
    if n == 0:
        return 1.0
    tail = sum(math.comb(n, i) for i in range(min(b, c) + 1)) / (2 ** n)
    return min(1.0, 2.0 * tail)


def icc_one_way(groups):
    """One-way random-effects ANOVA ICC(1) = (MSB - MSW) / (MSB + (n0 - 1) * MSW)."""
    groups = [g for g in groups if g]
    k, n_total = len(groups), sum(map(len, groups))
    if k < 2 or n_total <= k:
        return None
    grand = sum(map(sum, groups)) / n_total
    means = [sum(g) / len(g) for g in groups]
    ssb = sum(len(g) * (mu - grand) ** 2 for g, mu in zip(groups, means))
    ssw = sum((x - mu) ** 2 for g, mu in zip(groups, means) for x in g)
    msb, msw = ssb / (k - 1), ssw / (n_total - k)
    n0 = (n_total - sum(len(g) ** 2 for g in groups) / n_total) / (k - 1)
    denom = msb + (n0 - 1) * msw
    return (msb - msw) / denom if denom > 0 else 0.0


def exact_power(n, p1, p2, alpha=0.05):
    """Exact unconditional power of two-sided Fisher under Bin(n,p1) vs Bin(n,p2)."""
    pmf = lambda p: [math.comb(n, x) * p ** x * (1 - p) ** (n - x) for x in range(n + 1)]
    f1, f2 = pmf(p1), pmf(p2)
    lg = [math.lgamma(i + 1) for i in range(2 * n + 1)]
    log_den = lg[2 * n] - 2 * lg[n]
    power = 0.0
    for t in range(2 * n + 1):
        lo, hi = max(0, t - n), min(n, t)
        probs = [math.exp(lg[t] - lg[y] - lg[t - y] + lg[2 * n - t] - lg[n - y]
                          - lg[2 * n - t - n + y] - log_den) for y in range(lo, hi + 1)]
        ordered = sorted(probs)
        pref = list(accumulate(ordered, initial=0.0))
        for i, pr in enumerate(probs):
            if pref[bisect_right(ordered, pr * (1.0 + 1e-12))] <= alpha + 1e-12:
                power += f1[lo + i] * f2[t - lo - i]
    return min(1.0, power)


def required_n_exact(p1, p2, alpha=0.05, target=0.8):
    """Return (exact n/arm reaching target power, normal-approx n) or (None, n_norm)."""
    if p1 == p2:
        return None, None
    z = NormalDist().inv_cdf(1.0 - alpha / 2.0) + NormalDist().inv_cdf(target)
    n_norm = math.ceil((z * math.sqrt(p1 * (1 - p1) + p2 * (1 - p2)) / (p1 - p2)) ** 2)
    if n_norm > MAX_EXACT_N:
        return None, n_norm
    n = max(2, n_norm)
    if exact_power(n, p1, p2, alpha) >= target:
        while n > 2 and exact_power(n - 1, p1, p2, alpha) >= target:
            n -= 1
    else:
        while exact_power(n, p1, p2, alpha) < target:
            if n > MAX_EXACT_N:
                return None, n_norm
            n += 1
    return n, n_norm


def analyze(rows, baseline="baseline", improved="improved", alpha=0.05, target=0.8):
    arms = sorted({r["arm"] for r in rows})
    if set(arms) != {baseline, improved}:
        raise SystemExit(f"need arms {baseline!r} and {improved!r}; found {arms}")
    info, cases_by_arm = {}, {}
    for arm in (baseline, improved):
        arm_rows = [r for r in rows if r["arm"] == arm]
        cases = {}
        for r in arm_rows:
            cases.setdefault(r["case"], []).append(r["pass"])
        n, passed = len(arm_rows), sum(r["pass"] for r in arm_rows)
        icc = icc_one_way(list(cases.values()))
        m = n / len(cases)
        deff = 1.0 + (m - 1.0) * max(0.0, icc) if icc is not None else 1.0
        info[arm] = {"trials": n, "passed": passed, "failed": n - passed, "rate": passed / n,
                     "cases": len(cases), "failed_cases": sorted(c for c, v in cases.items() if 0 in v),
                     "icc": icc, "trials_per_case": m, "design_effect": deff, "n_eff": n / deff}
        cases_by_arm[arm] = cases
    if set(cases_by_arm[baseline]) != set(cases_by_arm[improved]):
        raise SystemExit("case sets differ between arms")
    base_fail, imp_fail = set(info[baseline]["failed_cases"]), set(info[improved]["failed_cases"])
    fixed, broken = sorted(base_fail - imp_fail), sorted(imp_fail - base_fail)
    both_failed = sorted(base_fail & imp_fail)
    k = len(cases_by_arm[baseline])
    b, i = info[baseline], info[improved]
    p1, p2, n = b["rate"], i["rate"], max(b["trials"], i["trials"])
    power = {"n_per_arm": n, "observed_diff": p2 - p1, "alpha": alpha, "target": target,
             "exact_power": exact_power(n, p1, p2, alpha) if n <= MAX_EXACT_N else None}
    if power["exact_power"] is not None:
        power["required_n_exact"], power["required_n_normal"] = required_n_exact(p1, p2, alpha, target)
    k_fail_b, k_fail_i = len(base_fail), len(imp_fail)
    return {
        "rows": len(rows), "arms": info,
        "trial_fisher_p": fisher_exact_two_sided(b["passed"], b["failed"], i["passed"], i["failed"]),
        "case_level": {
            "total": k, "both": k - len(fixed) - len(broken) - len(both_failed),
            "improved-only": len(fixed), "baseline-only": len(broken), "both-failed": len(both_failed),
            "improved_only_cases": fixed, "baseline_only_cases": broken, "both_failed_cases": both_failed,
            "baseline_failures": k_fail_b, "improved_failures": k_fail_i,
            "fisher_p": fisher_exact_two_sided(k_fail_b, k - k_fail_b, k_fail_i, k - k_fail_i),
            "mcnemar_p": mcnemar_exact_two_sided(len(fixed), len(broken)),
        },
        "power": power,
    }


def format_text(r):
    b, i, c, p = r["arms"]["baseline"], r["arms"]["improved"], r["case_level"], r["power"]
    exact = "skipped (n>MAX_EXACT_N)" if p["exact_power"] is None else f"{p['exact_power']:.1%}"
    lines = [
        "inputs: " + ", ".join(r["inputs"]),
        f"rows: {r['rows']} | cases: {c['total']}",
        f"trial level: baseline {b['passed']}/{b['trials']} pass ({b['rate']:.2%}) | improved "
        f"{i['passed']}/{i['trials']} pass ({i['rate']:.2%}) | Fisher exact two-sided p={r['trial_fisher_p']:.6f}",
        f"case pairing (any failed trial = case failure): both={c['both']} improved-only={c['improved-only']} "
        f"baseline-only={c['baseline-only']} both-failed={c['both-failed']}",
        f"  case failures: baseline {c['baseline_failures']}/{c['total']} vs improved {c['improved_failures']}/{c['total']} "
        f"| Fisher p={c['fisher_p']:.6f} | McNemar p={c['mcnemar_p']:.6f}",
        "ICC(1) one-way random-effects ANOVA (case = cluster; ICC=(MSB-MSW)/(MSB+(n0-1)*MSW)):",
    ]
    for name, a in (("baseline", b), ("improved", i)):
        icc = "n/a" if a["icc"] is None else f"{a['icc']:.4f}"
        lines.append(f"  {name}: ICC={icc} m={a['trials_per_case']:.1f} design effect={a['design_effect']:.2f} "
                     f"n_eff={a['n_eff']:.1f} (N={a['trials']})")
    lines.append(f"power (two-sided Fisher, alpha={p['alpha']}, observed rates, n={p['n_per_arm']}/arm): exact power={exact}")
    if p.get("required_n_exact") is not None:
        lines.append(f"  required n/arm for {p['target']:.0%} power: exact={p['required_n_exact']} "
                     f"(normal approx {p['required_n_normal']})")
    elif p.get("required_n_normal") is not None:
        lines.append(f"  required n/arm for {p['target']:.0%} power: normal approx {p['required_n_normal']} "
                     f"(exact refinement skipped: n>{MAX_EXACT_N})")
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="Example: python tools/stats_audit.py week08/hard/archive/round11_kb107_clock/trials.csv")
    ap.add_argument("csv", nargs="+", help="per-trial CSV file(s); concatenated if several")
    ap.add_argument("--case-col", help="case id column (auto: case_id/case/id)")
    ap.add_argument("--arm-col", help="arm column (auto: config/arm/condition/group)")
    ap.add_argument("--outcome-col", help="outcome column (auto: passed/pass/top3/success/score)")
    ap.add_argument("--baseline", default="baseline", help="baseline arm value")
    ap.add_argument("--improved", default="improved", help="improved arm value")
    ap.add_argument("--threshold", type=float, default=1.0, help="numeric outcome >= threshold passes")
    ap.add_argument("--alpha", type=float, default=0.05, help="significance level")
    ap.add_argument("--target", type=float, default=0.8, help="target power")
    ap.add_argument("--json", action="store_true", help="print JSON instead of text")
    args = ap.parse_args(argv)
    rows = load_rows(args.csv, args.case_col, args.arm_col, args.outcome_col, args.threshold)
    result = {"inputs": [Path(p).as_posix() for p in args.csv],
              **analyze(rows, args.baseline, args.improved, args.alpha, args.target)}
    print(json.dumps(result, ensure_ascii=False, indent=2) if args.json else format_text(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
