# Benchmarking Local LLMs for NLQ-to-SQL in Biopharmaceutical Manufacturing

**Sagar Bhetwal · Rajan Bastakoti · Nirajan Acharya · Gaurav Gupta**

Preprint — May 2026

---

This repo contains the paper, benchmark data, and system code from our study evaluating four locally deployed 7B–8B LLMs on natural-language-to-T-SQL generation over a synthetic pharmaceutical manufacturing database (PharmaBatchDB). All inference ran on a consumer laptop, no cloud compute.

## Results summary

| Model | SQL Compliance | Hallucination Rate | ROUGE-L |
|---|---|---|---|
| Llama 3.1 8B | **93.33%** (56/60) | 6.67% | 0.567 |
| Qwen 2.5 Coder 7B | 88.33% (53/60) | 11.67% | **0.633** |
| Mistral 7B | 25.00% (15/60) | 75.00% | 0.496 |
| Meditron 7B | 0.00% (0/60) | 100% | 0.005 |

Full results with Wilson 95% CIs are in the paper.

## What's in here

```
paper/          manuscript (LaTeX + bib)
benchmark/      60 questions, full results (n=60), hardware spec, survey instrument
api/            FastAPI backend — the actual NLQ pipeline
frontend/       single-file browser UI
scripts/        data generation + benchmark runner scripts
schema.md       PharmaBatchDB schema — all 7 tables
requirements.txt
```

## Running it yourself

You'll need Python 3.10+, MS SQL Server Express with PharmaBatchDB, and Ollama with the models pulled:

```
ollama pull qwen2.5-coder:7b
ollama pull llama3.1:8b
ollama pull mistral:7b
ollama pull meditron:7b
```

Then:

```bash
pip install -r requirements.txt
cp .env.example .env    # add your DB credentials
python scripts/setup_phase2.py          # generate synthetic data
python scripts/run_benchmark_new30.py   # run the benchmark
python scripts/compute_combined_metrics.py
```

The pipeline: NLQ → FastAPI → Ollama → sqlglot AST validation → read-only SQL Server → audit log. Nothing leaves the machine.

## Citation

```bibtex
@article{bhetwal2026pharma,
  author = {Bhetwal, Sagar and Bastakoti, Rajan and Acharya, Nirajan and Gupta, Gaurav},
  title  = {Benchmarking Local Large Language Models for Natural-Language-to-SQL
            Querying in Biopharmaceutical Manufacturing},
  year   = {2026},
  note   = {Preprint}
}
```

## License

MIT
