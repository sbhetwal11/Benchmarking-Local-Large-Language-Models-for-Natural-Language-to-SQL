"""Run benchmark for Meditron 7B only and append results."""
import sys
import os
sys.path.insert(0, os.path.dirname(__file__))

from api.benchmark import run_benchmark

BAR_WIDTH = 20

def progress(current, total, message):
    filled = int(BAR_WIDTH * current / total)
    bar = "#" * filled + "." * (BAR_WIDTH - filled)
    pct = int(100 * current / total)
    print(f"[{bar}] {pct:3d}%  {message}", flush=True)

results = run_benchmark(
    models=["meditron:7b"],
    progress_callback=progress,
)

if "error" in results:
    print(f"ERROR: {results['error']}", flush=True)
    sys.exit(1)

s = results["models"]["meditron:7b"]["summary"]
print(f"\nBENCHMARK COMPLETE", flush=True)
print(f"Model: Meditron 7B", flush=True)
print(f"ROUGE-L avg:          {s['avg_rouge_l']}", flush=True)
print(f"Factual Consistency:  {s['avg_factual_consistency']}", flush=True)
print(f"SQL Compliance:       {s['json_compliance_pct']}%", flush=True)
print(f"Hallucination Rate:   {s['hallucination_rate_pct']}%", flush=True)
print(f"Avg TPS:              {s['avg_tps']}", flush=True)
print(f"Avg TTFT:             {s['avg_ttft_ms']}ms", flush=True)
print(f"Results saved to research/benchmark_results.json", flush=True)
