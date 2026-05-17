# Benchmarking Local Large Language Models for Natural-Language-to-SQL Querying in Biopharmaceutical Manufacturing

**Sagar Bhetwal · Rajan Bastakoti · Nirajan Acharya · Gaurav Gupta**

> Preprint — May 2026

---

## Abstract

An empirical benchmark evaluating four locally deployed 7B–8B parameter LLMs (Qwen 2.5 Coder 7B, Llama 3.1 8B, Mistral 7B, Meditron 7B) on natural-language-to-T-SQL generation over a synthetic pharmaceutical manufacturing database (PharmaBatchDB) on consumer-grade CPU hardware. The study assesses SQL compliance, hallucination rate, factual consistency, and inference throughput under GxP-aligned system constraints.

---

## Repository Structure

```
├── paper/
│   ├── main_v4.tex          # Main manuscript (LaTeX)
│   └── references.bib       # Bibliography
├── benchmark/
│   ├── benchmark_questions.json   # 60-question evaluation set
│   ├── benchmark_results.json     # Full results (n=60, all models)
│   ├── hardware_profile.md        # Hardware specification
│   └── survey_questions.txt       # Practitioner survey instrument
├── api/                     # PharmaBatchDB AI system source code
├── frontend/                # Browser UI (single-file HTML/JS)
├── scripts/                 # Data generation & benchmark execution scripts
├── schema.md                # PharmaBatchDB synthetic schema (source of truth)
└── requirements.txt         # Python dependencies
```

---

## Key Results

| Model | SQL Compliance | Hallucination Rate | ROUGE-L |
|---|---|---|---|
| Llama 3.1 8B | **93.33%** (56/60) | 6.67% | 0.567 |
| Qwen 2.5 Coder 7B | 88.33% (53/60) | 11.67% | **0.633** |
| Mistral 7B | 25.00% (15/60) | 75.00% | 0.496 |
| Meditron 7B | 0.00% (0/60) | 100% | 0.005 |

Wilson 95% confidence intervals reported in full results table in the paper.

---

## Reproducing the Benchmark

### Prerequisites

- Python 3.10+
- MS SQL Server (or SQL Server Express) with `PharmaBatchDB` database
- Ollama with the following models pulled:
  - `ollama pull qwen2.5-coder:7b`
  - `ollama pull llama3.1:8b`
  - `ollama pull mistral:7b`
  - `ollama pull meditron:7b`

### Setup

```bash
pip install -r requirements.txt
cp .env.example .env   # fill in DB credentials
```

### Generate synthetic database

```bash
python scripts/setup_phase2.py
```

### Run benchmark

```bash
python scripts/run_benchmark_new30.py
python scripts/compute_combined_metrics.py
```

---

## System Architecture

The PharmaBatchDB AI system consists of:

- **FastAPI backend** (`api/`) — NLQ → SQL pipeline with sqlglot AST validation
- **Ollama integration** — local LLM inference, no data leaves the machine
- **Read-only SQL user** — all queries execute under `ai_readonly` credentials
- **Append-only audit log** — every query logged with model, timestamp, generated SQL

---

## Citation

```bibtex
@article{bhetwal2026pharma,
  author  = {Bhetwal, Sagar and Bastakoti, Rajan and Acharya, Nirajan and Gupta, Gaurav},
  title   = {Benchmarking Local Large Language Models for Natural-Language-to-SQL
             Querying in Biopharmaceutical Manufacturing: An Empirical Benchmark
             on Consumer-Grade Hardware},
  year    = {2026},
  note    = {Preprint}
}
```

---

## License

MIT License — see `LICENSE` for details.
