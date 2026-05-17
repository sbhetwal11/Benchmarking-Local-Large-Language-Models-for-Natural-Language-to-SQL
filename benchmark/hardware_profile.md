# Experimental Hardware and Model Configuration

## Host System

| Component | Specification |
|-----------|--------------|
| **CPU** | Intel Core i7-9750H @ 2.60 GHz |
| **CPU Cores** | 6 physical / 12 logical threads |
| **RAM** | 32 GB DDR4 @ 2667 MHz (2 × 16 GB, SK Hynix) |
| **GPU** | NVIDIA GeForce GTX 1650, 4 GB GDDR5 VRAM |
| **CUDA Version** | 12.5 (Driver 555.99) |
| **OS** | Windows 11 Home 64-bit (Build 26200) |
| **Storage** | ~900 GB SSD, ~435 GB free |

## Inference Engine

| Component | Version / Setting |
|-----------|------------------|
| **Inference server** | Ollama (local HTTP API, port 11434) |
| **Inference mode** | CPU-primary (models exceed 4 GB VRAM limit — see note below) |
| **Temperature** | 0.1 (near-deterministic for reproducibility) |

> **Important note on GPU utilisation:** The GTX 1650 provides 4 GB VRAM. All four benchmark models
> range from 3.8 GB to 4.9 GB on disk in their quantised form; Ollama offloads layers to the GPU
> where VRAM allows but falls back to CPU for remaining layers. In practice, all inference ran
> primarily on CPU. This accounts for the substantially lower TPS (4.8–7.5 tok/s) compared to
> GPU-accelerated benchmarks reported in the literature (29–31 tok/s on Q8_0 variants).

## Benchmark Models

| Model | Parameters | Quantisation | Context Window | Size on Disk |
|-------|-----------|-------------|---------------|-------------|
| **Qwen 2.5 Coder 7B** | 7.6 B | Q4_K_M | 32,768 tokens | 4.7 GB |
| **Llama 3.1 8B** | 8.0 B | Q4_K_M | 131,072 tokens | 4.9 GB |
| **Mistral 7B** | 7.2 B | Q4_K_M | 32,768 tokens | 4.4 GB |
| **Meditron 7B** | 7.0 B | Q4_0 | 2,048 tokens | 3.8 GB |

### Quantisation note
All models use 4-bit quantisation (Q4_K_M or Q4_0), not the Q8_0 variants evaluated in the
AscentCore small-LLM benchmark (2026). Quality metrics (ROUGE-L, factual consistency) are
expected to be lower than Q8_0 baselines due to greater weight compression. The Q4_K_M
format (used by three of four models) applies k-means grouping to reduce precision loss compared
to the older Q4_0 format used by Meditron 7B.

### Meditron 7B context window note
Meditron 7B's context window (2,048 tokens) is substantially smaller than the other models
(32,768–131,072 tokens). The system prompt plus schema occupies approximately 1,800–2,000
tokens, leaving minimal space for SQL generation. This architectural constraint is a primary
contributor to its 0% SQL compliance and 100% hallucination rate, and should be reported
alongside its domain-specificity as a confounding factor.
