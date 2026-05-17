"""
Combines n=30 original benchmark results with n=30 new benchmark results
to produce n=60 combined metrics for all 4 models.

Saves: research/benchmark_results_n60.json
Prints: formatted summary table
"""

from __future__ import annotations

import json
import math
from pathlib import Path

BASE            = Path(__file__).parent
ORIG_RESULTS    = BASE / "research" / "benchmark_results.json"
NEW30_RESULTS   = BASE / "research" / "benchmark_results_new30.json"
N60_RESULTS     = BASE / "research" / "benchmark_results_n60.json"

BENCHMARK_MODELS = {
    "qwen2.5-coder:7b": "Qwen 2.5 Coder 7B",
    "llama3.1:8b":      "Llama 3.1 8B",
    "mistral:latest":   "Mistral 7B",
    "meditron:7b":      "Meditron 7B",
}

# ── Stats helpers ─────────────────────────────────────────────────────────────

def wilson_ci_95(k: int, n: int) -> tuple[float, float]:
    """Wilson score 95% confidence interval for a proportion k/n."""
    if n == 0:
        return 0.0, 0.0
    z = 1.96
    p_hat = k / n
    denom = 1 + z**2 / n
    centre = (p_hat + z**2 / (2 * n)) / denom
    margin = z * math.sqrt(p_hat * (1 - p_hat) / n + z**2 / (4 * n**2)) / denom
    return round(max(0.0, centre - margin), 4), round(min(1.0, centre + margin), 4)


def fisher_exact_2x2(a: int, b: int, c: int, d: int) -> float:
    """
    Two-sided Fisher's exact p-value for a 2x2 contingency table:
      [[a, b],   <- model 1: [successes, failures]
       [c, d]]   <- model 2: [successes, failures]

    Uses the hypergeometric distribution.
    """
    from math import comb, log, exp
    n = a + b + c + d
    if n == 0:
        return 1.0

    # log of hypergeometric probability
    def log_hyper(a, b, c, d):
        n = a + b + c + d
        try:
            return (math.lgamma(a+b+1) + math.lgamma(c+d+1) +
                    math.lgamma(a+c+1) + math.lgamma(b+d+1) -
                    math.lgamma(n+1) - math.lgamma(a+1) -
                    math.lgamma(b+1) - math.lgamma(c+1) -
                    math.lgamma(d+1))
        except Exception:
            return float("-inf")

    observed_log_p = log_hyper(a, b, c, d)
    row1 = a + b
    row2 = c + d
    col1 = a + c

    # Enumerate all tables with same marginals
    total = 0.0
    lo = max(0, col1 - row2)
    hi = min(row1, col1)
    for x in range(lo, hi + 1):
        lp = log_hyper(x, row1 - x, col1 - x, row2 - (col1 - x))
        if lp <= observed_log_p + 1e-10:
            total += math.exp(lp)
    return round(min(1.0, total), 6)


# ── Load data ─────────────────────────────────────────────────────────────────

def load_original_results() -> dict[str, list[dict]]:
    """
    Load the canonical n=30 results per model from benchmark_results.json.

    The file contains multiple runs:
      Run 0 (2026-05-03T16:06): qwen2.5-coder:7b, llama3.1:8b, mistral:latest
      Run 1 (2026-05-03T16:56): meditron:7b
      Run 2 (2026-05-04): meditron:7b_truncated (re-run, ignored — use Run 1)

    Returns dict of model_id -> list of question result dicts.
    """
    data = json.loads(ORIG_RESULTS.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        data = [data]

    # Collect the first (canonical) run for each model
    canonical: dict[str, list[dict]] = {}
    for run in data:
        for model_id, mdata in run.get("models", {}).items():
            # Skip the truncated re-run label
            clean_id = model_id.replace("_truncated", "")
            if clean_id not in canonical and isinstance(mdata.get("questions"), list):
                canonical[clean_id] = mdata["questions"]

    # Report what we found
    for mid, qs in canonical.items():
        print(f"  Original: {mid} — {len(qs)} questions loaded")

    return canonical


def load_new30_results() -> dict:
    return json.loads(NEW30_RESULTS.read_text(encoding="utf-8"))


# ── Aggregation helpers ───────────────────────────────────────────────────────

def _agg_by_field(rows: list[dict], field: str) -> dict:
    groups: dict[str, list] = {}
    for r in rows:
        key = r.get(field, "unknown")
        groups.setdefault(key, []).append(r)
    out = {}
    for key, items in groups.items():
        n = len(items)
        n_ext = max(sum(1 for i in items if i["sql_extracted"]), 1)
        out[key] = {
            "count": n,
            "sql_valid_count": sum(1 for i in items if i["sql_valid"]),
            "hallucination_count": sum(1 for i in items if i["hallucinated"]),
            "avg_rouge_l": round(sum(i["rouge_l"] for i in items) / n, 4),
            "avg_factual_consistency": round(sum(i["factual_consistency"] for i in items) / n, 4),
            "sql_valid_pct": round(sum(1 for i in items if i["sql_valid"]) * 100.0 / n, 2),
            "hallucination_rate_pct": round(sum(1 for i in items if i["hallucinated"]) * 100.0 / n_ext, 2),
        }
    return out


def combine_model(orig_qs: list[dict], new_qs: list[dict], label: str) -> dict:
    """Merge question lists and recompute all summaries."""
    all_qs = orig_qs + new_qs
    n = len(all_qs)
    n_ext = max(sum(1 for r in all_qs if r["sql_extracted"]), 1)
    sql_valid_count      = sum(1 for r in all_qs if r["sql_valid"])
    hallucination_count  = sum(1 for r in all_qs if r["hallucinated"])
    sql_extracted_count  = sum(1 for r in all_qs if r["sql_extracted"])

    tps_vals  = [r["tps"]     for r in all_qs if r.get("tps", 0) > 0]
    ttft_vals = [r["ttft_ms"] for r in all_qs if r.get("ttft_ms", 0) > 0]

    return {
        "label": label,
        "questions": all_qs,
        "summary": {
            "total_questions": n,
            "sql_extracted_count": sql_extracted_count,
            "sql_valid_count": sql_valid_count,
            "hallucination_count": hallucination_count,
            "sql_extraction_rate_pct": round(sql_extracted_count * 100.0 / n, 2) if n > 0 else 0.0,
            "json_compliance_pct": round(sql_valid_count * 100.0 / n, 2) if n > 0 else 0.0,
            "hallucination_rate_pct": round(hallucination_count * 100.0 / n_ext, 2),
            "avg_rouge_l": round(sum(r["rouge_l"] for r in all_qs) / n, 4) if n > 0 else 0.0,
            "avg_factual_consistency": round(sum(r["factual_consistency"] for r in all_qs) / n, 4) if n > 0 else 0.0,
            "avg_tps": round(sum(tps_vals) / len(tps_vals), 2) if tps_vals else 0.0,
            "avg_ttft_ms": round(sum(ttft_vals) / len(ttft_vals), 1) if ttft_vals else 0.0,
            "by_module": _agg_by_field(all_qs, "module"),
            "by_difficulty": _agg_by_field(all_qs, "difficulty"),
        },
    }


# ── Print helpers ─────────────────────────────────────────────────────────────

def print_table(headers: list[str], rows: list[list], col_widths: list[int]):
    sep = "+" + "+".join("-" * (w + 2) for w in col_widths) + "+"
    def fmt_row(cells):
        return "|" + "|".join(f" {str(c):<{w}} " for c, w in zip(cells, col_widths)) + "|"
    print(sep)
    print(fmt_row(headers))
    print(sep)
    for row in rows:
        print(fmt_row(row))
    print(sep)


# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    print("Loading original n=30 results...")
    orig_by_model = load_original_results()   # dict: model_id -> [question dicts]
    print("Loading new n=30 results...")
    new30 = load_new30_results()

    n60_models: dict = {}

    for model_id, label in BENCHMARK_MODELS.items():
        orig_qs = orig_by_model.get(model_id, [])
        new_model = new30.get("models", {}).get(model_id)

        if not orig_qs and new_model is None:
            print(f"  WARNING: {model_id} not found in either result set — skipping.")
            continue

        new_qs = new_model["questions"] if new_model else []

        print(f"  Combining {model_id}: {len(orig_qs)} orig + {len(new_qs)} new = {len(orig_qs)+len(new_qs)} total")
        n60_models[model_id] = combine_model(orig_qs, new_qs, label)

    # ── Build output ──────────────────────────────────────────────────────────
    n60_output = {
        "description": "Combined n=60 benchmark results (B01-B20, M01-M20, C01-C20)",
        "n": 60,
        "new30_run_ts": new30.get("run_ts"),
        "models": n60_models,
        "summary": {mid: n60_models[mid]["summary"] for mid in n60_models},
    }

    # ── Wilson CIs + Fisher p-value ───────────────────────────────────────────
    stats: dict = {}
    for model_id, mdata in n60_models.items():
        s = mdata["summary"]
        n = s["total_questions"]
        k_comp = s["sql_valid_count"]
        k_hall = s["hallucination_count"]
        n_ext  = max(s["sql_extracted_count"], 1)

        lo_comp, hi_comp = wilson_ci_95(k_comp, n)
        lo_hall, hi_hall = wilson_ci_95(k_hall, n_ext)

        stats[model_id] = {
            "compliance_k": k_comp,
            "compliance_n": n,
            "compliance_wilson_lo": lo_comp,
            "compliance_wilson_hi": hi_comp,
            "hallucination_k": k_hall,
            "hallucination_n": n_ext,
            "hallucination_wilson_lo": lo_hall,
            "hallucination_wilson_hi": hi_hall,
        }

    # Fisher exact: Llama vs Qwen on SQL Compliance (n=60)
    qwen   = stats.get("qwen2.5-coder:7b", {})
    llama  = stats.get("llama3.1:8b", {})
    if qwen and llama:
        a = qwen["compliance_k"]
        b = qwen["compliance_n"] - a
        c = llama["compliance_k"]
        d = llama["compliance_n"] - c
        fisher_p = fisher_exact_2x2(a, b, c, d)
        stats["fisher_llama_vs_qwen_compliance_p"] = fisher_p
    else:
        fisher_p = None

    n60_output["statistical_tests"] = stats

    N60_RESULTS.write_text(json.dumps(n60_output, indent=2, default=str), encoding="utf-8")
    print(f"\nSaved n=60 results to {N60_RESULTS}")

    # ── Print Summary Table ───────────────────────────────────────────────────
    print("\n" + "="*90)
    print("  n=60 COMBINED BENCHMARK RESULTS — ALL MODELS")
    print("="*90)

    model_ids = list(n60_models.keys())
    headers   = ["Metric"] + [BENCHMARK_MODELS.get(m, m)[:16] for m in model_ids]
    col_w     = [28] + [18] * len(model_ids)

    def mval(mid, key, fmt="{:.2f}"):
        s = n60_models[mid]["summary"]
        v = s.get(key, "N/A")
        try:
            return fmt.format(float(v))
        except Exception:
            return str(v)

    rows_main = [
        ["SQL Extraction Rate (%)"]     + [mval(m, "sql_extraction_rate_pct") for m in model_ids],
        ["SQL Compliance (%)"]          + [mval(m, "json_compliance_pct") for m in model_ids],
        ["Hallucination Rate (%)"]      + [mval(m, "hallucination_rate_pct") for m in model_ids],
        ["Avg ROUGE-L"]                 + [mval(m, "avg_rouge_l", "{:.4f}") for m in model_ids],
        ["Avg Factual Consistency"]     + [mval(m, "avg_factual_consistency", "{:.4f}") for m in model_ids],
        ["Avg TPS"]                     + [mval(m, "avg_tps", "{:.2f}") for m in model_ids],
        ["Avg TTFT (ms)"]               + [mval(m, "avg_ttft_ms", "{:.1f}") for m in model_ids],
        ["SQL Valid / Total"]           + [f"{n60_models[m]['summary']['sql_valid_count']}/{n60_models[m]['summary']['total_questions']}" for m in model_ids],
    ]
    print_table(headers, rows_main, col_w)

    # ── Per-module breakdown ──────────────────────────────────────────────────
    print("\n  BY MODULE (n=20 per module per model)")
    print("-"*90)
    for mod in ["batch", "mes", "cip"]:
        mod_rows = []
        for metric, key in [("SQL Compliance (%)", "sql_valid_pct"),
                             ("Hallucination Rate (%)", "hallucination_rate_pct"),
                             ("Avg ROUGE-L", "avg_rouge_l"),
                             ("Avg FC", "avg_factual_consistency")]:
            row = [f"  {mod.upper()} | {metric}"]
            for m in model_ids:
                bm = n60_models[m]["summary"]["by_module"].get(mod, {})
                v = bm.get(key, "N/A")
                try:
                    row.append(f"{float(v):.4f}" if "ROUGE" in metric or "FC" in metric else f"{float(v):.2f}")
                except Exception:
                    row.append(str(v))
            mod_rows.append(row)
        print_table(headers, mod_rows, col_w)

    # ── Per-difficulty breakdown ──────────────────────────────────────────────
    print("\n  BY DIFFICULTY")
    print("-"*90)
    for diff in ["easy", "medium", "hard"]:
        diff_rows = []
        for metric, key in [("SQL Compliance (%)", "sql_valid_pct"),
                             ("Hallucination Rate (%)", "hallucination_rate_pct"),
                             ("Avg ROUGE-L", "avg_rouge_l"),
                             ("Avg FC", "avg_factual_consistency")]:
            row = [f"  {diff.upper()} | {metric}"]
            for m in model_ids:
                bd = n60_models[m]["summary"]["by_difficulty"].get(diff, {})
                v = bd.get(key, "N/A")
                try:
                    row.append(f"{float(v):.4f}" if "ROUGE" in metric or "FC" in metric else f"{float(v):.2f}")
                except Exception:
                    row.append(str(v))
            diff_rows.append(row)
        print_table(headers, diff_rows, col_w)

    # ── Wilson CIs ────────────────────────────────────────────────────────────
    print("\n  WILSON 95% CI — SQL COMPLIANCE (n=60)")
    print("-"*90)
    ci_rows = []
    for m in model_ids:
        s = stats.get(m, {})
        lo = s.get("compliance_wilson_lo", 0)
        hi = s.get("compliance_wilson_hi", 0)
        pct = n60_models[m]["summary"]["json_compliance_pct"]
        lbl = BENCHMARK_MODELS.get(m, m)
        ci_rows.append([lbl, f"{pct:.2f}%", f"[{lo*100:.1f}%, {hi*100:.1f}%]",
                        f"{s.get('compliance_k', 0)}/{s.get('compliance_n', 0)}"])
    print_table(["Model", "Compliance", "95% CI", "k/n"],
                ci_rows, [22, 12, 20, 8])

    print("\n  WILSON 95% CI — HALLUCINATION RATE (of extracted SQL)")
    print("-"*90)
    hall_ci_rows = []
    for m in model_ids:
        s = stats.get(m, {})
        lo = s.get("hallucination_wilson_lo", 0)
        hi = s.get("hallucination_wilson_hi", 0)
        pct = n60_models[m]["summary"]["hallucination_rate_pct"]
        lbl = BENCHMARK_MODELS.get(m, m)
        hall_ci_rows.append([lbl, f"{pct:.2f}%", f"[{lo*100:.1f}%, {hi*100:.1f}%]",
                             f"{s.get('hallucination_k', 0)}/{s.get('hallucination_n', 0)}"])
    print_table(["Model", "Hall. Rate", "95% CI", "k/n"],
                hall_ci_rows, [22, 12, 20, 8])

    # ── Fisher exact ──────────────────────────────────────────────────────────
    if fisher_p is not None:
        print(f"\n  FISHER'S EXACT TEST — SQL Compliance: Llama 3.1 8B vs Qwen2.5-Coder 7B (n=60)")
        print(f"    Qwen:  {qwen['compliance_k']}/{qwen['compliance_n']} valid")
        print(f"    Llama: {llama['compliance_k']}/{llama['compliance_n']} valid")
        print(f"    p-value = {fisher_p:.6f}  {'(significant at α=0.05)' if fisher_p < 0.05 else '(not significant at α=0.05)'}")

    # ── n=30 vs n=60 delta ────────────────────────────────────────────────────
    print("\n  DELTA: n=30 → n=60 (key metrics change)")
    print("-"*90)
    # Build n=30 summary per model from orig_by_model for delta comparison
    orig_summaries: dict[str, dict] = {}
    for m, qs in orig_by_model.items():
        if not qs:
            continue
        n = len(qs)
        n_ext = max(sum(1 for r in qs if r["sql_extracted"]), 1)
        orig_summaries[m] = {
            "json_compliance_pct": round(sum(1 for r in qs if r["sql_valid"]) * 100.0 / n, 2),
            "avg_rouge_l": round(sum(r["rouge_l"] for r in qs) / n, 4),
            "avg_factual_consistency": round(sum(r["factual_consistency"] for r in qs) / n, 4),
        }

    delta_rows = []
    for m in model_ids:
        orig_s = orig_summaries.get(m, {})
        new_s  = n60_models[m]["summary"]
        lbl    = BENCHMARK_MODELS.get(m, m)[:16]
        d_comp  = new_s["json_compliance_pct"] - orig_s.get("json_compliance_pct", 0)
        d_rouge = new_s["avg_rouge_l"] - orig_s.get("avg_rouge_l", 0)
        d_fc    = new_s["avg_factual_consistency"] - orig_s.get("avg_factual_consistency", 0)
        delta_rows.append([lbl,
                           f"{orig_s.get('json_compliance_pct', 0):.1f}% → {new_s['json_compliance_pct']:.1f}% ({d_comp:+.1f})",
                           f"{orig_s.get('avg_rouge_l', 0):.4f} → {new_s['avg_rouge_l']:.4f} ({d_rouge:+.4f})",
                           f"{orig_s.get('avg_factual_consistency', 0):.4f} → {new_s['avg_factual_consistency']:.4f} ({d_fc:+.4f})"])
    print_table(["Model", "SQL Compliance", "ROUGE-L", "Factual Consistency"],
                delta_rows, [18, 32, 26, 30])

    print(f"\nAll done. Results written to: {N60_RESULTS}\n")


if __name__ == "__main__":
    main()
