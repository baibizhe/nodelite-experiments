# NodeLite Experiments (ICML 2027)

**[中文实验报告 · NodeLite 能把训练 AI 的 GPU 费用省下来吗？](report.md)**　2026 年 12 月 23 日更新　[逐次训练数据](docs/reports/2026-12-23-training.csv)

Complete experimental codebase, raw JSON measurements, execution logs, verified datasets/patches, vector PDF figures, and compiled ICML 2027 paper for **NodeLite: Container-Free Copy-on-Write Sandboxing and Pipelined Environment Preparation for JS/TS Software Engineering Agent RL**.

## Repository Structure

```text
nodelite-experiments/
├── paper/                      # ICML 2027 paper LaTeX source, BibTeX, style files, compiled PDF, figures
│   ├── nodelite_icml2027.pdf   # Compiled 12-page paper (8-page main body + refs + Appendix A-C)
│   ├── nodelite_icml2027.tex   # Full LaTeX source (all measured values, 0 placeholders)
│   ├── nodelite.bib            # BibTeX references
│   ├── EXPERIMENT_BLUEPRINT_CN.md
│   └── figures/                # Vector PDFs: fig_arch, fig_timeline, fig_breakdown, fig_case_study
├── src/                        # Core CoW OverlayFS sandbox engine & all Exp. 1-5 scripts
│   ├── nodelite_core.py        # Immutable Prepared View + Kernel OverlayFS / XFS reflink engine
│   ├── test_runner.py          # Patch application + Mocha/Jest JSON result parsers
│   ├── nodelite_env_server.py  # Unified FastAPI port-443 server (identical API for Docker & NodeLite)
│   ├── setup_w30_and_isolation.py
│   ├── exp1_storage_64.py      # Exp. 1: Full 64 SWE-smith JS/TS images storage accounting
│   ├── exp2_grpo_rl_a100.py    # Exp. 2: On-policy GRPO RL training (Qwen2.5-Coder-3B & 7B)
│   ├── exp3_concurrency_32c.py # Exp. 3: 32-core Docker vs. Tarball-JS vs. NodeLite OverlayFS (N=16..128)
│   ├── run_bwrap_concurrency.py# Exp. 3: 64-core Rootless bwrap --overlay vs. Tarball-JS (N=16..256)
│   ├── exp4_w30_cow.py         # Exp. 4 Panel A1a: W30 3-repeat paired cold-start CoW (P0-R vs. P2-R)
│   ├── exp4_panel_a2_scaled.py # Exp. 4 Panel A2: 90-task x 3-seed scaled queue (Docker-Warm vs. P0-R vs. P2-R)
│   ├── exp5_eval_fidelity.py   # Exp. 5: 240 paired buggy/golden Docker vs. NodeLite audits
│   ├── exp5_llm_patch_fidelity.py # Exp. 5: 65 real 3B/7B LLM-generated patches Docker vs. NodeLite check
│   └── generate_paper_figures_remote.py # Reproduces all 4 vector PDF figures from results/
├── data/                       # Verified RL task split (74 train / 24 eval) & real LLM-generated patches
├── results/                    # All 16 structured raw JSON measurement files across Exp. 1-5
└── logs/                       # Raw stdout/stderr logs from 32c server, cluster-a100, and cluster-4090
```

## Key Measured Results Summary

| Experiment | Metric / Setting | Baseline | NodeLite (Ours) | Raw JSON |
|---|---|---|---|---|
| **Exp. 1 (Storage)** | 64 SWE-smith JS/TS profiles (11,105 tasks) | Docker `overlay2`: **104.1 GB** (virtual 124.5 GB) | **48.5 GB** (46.6% of Docker; 4.66M `node_modules` files) | `results/exp1_storage_64.json` |
| **Exp. 2 (GRPO RL 3B)** | 12 steps × 64 parallel sandboxes (768 trajs) | Docker prep: **8.32s**, rollout: **338.6s** | Prep: **3.82s (2.18×)**, rollout: **297.1s (-12.3%)**, MD `+0.010` | `results/exp2_grpo_3b_*.json` |
| **Exp. 2 (GRPO RL 7B)** | 6 steps × 32 parallel sandboxes (192 trajs) | Docker prep: **5.61s**, Pass@4: 16.7%→12.5% | Prep: **1.92s (2.91×)**, Pass@4: **16.7%→20.8%**, MD `+0.028` | `results/exp2_grpo_7b_*.json` |
| **Exp. 3 (32c Concurrency)** | $N=64$ parallel sandboxes (4 W30 profiles) | Docker: **3.26s** prep; Tarball-JS: **18.69s** prep / **84.58s** wall | **0.53s** prep (**6.15× / 35.3×**), **8 ms** mount, **8.11s** wall (**10.4×**) | `results/exp3_concurrency_32c.json` |
| **Exp. 3 (64c Rootless)** | `bwrap --overlay` (0 root) $N=64/128/256$ | Tarball-JS: **188.4s / 591.5s / EMFILE fail** | **15.2s / 28.1s (21.0×) / 48.3s (256/256 OK)** | `results/exp3_rootless_bwrap_concurrency.json` |
| **Exp. 4 (P2 Pipelined)** | W30 3-repeat paired cold-start CoW FIFO | `P0-R` On-Demand: **437.2s** | `P2-R` ($k=2$ BG): **277.5s (1.58×)**, 30/30 consistent | `results/exp4_w30_cow_paired.json` |
| **Exp. 4 (Scaled A2)** | 90 tasks × 3 seeds (270 tasks/method) | `P0-R`: **679.6s**; Warm Docker: **383.6s** | Cold `P2-R`: **497.0s (1.37×)**; Warm Views: **367.0s** | `results/exp4_panel_a2_scaled.json` |
| **Exp. 5 (Eval Fidelity)** | 65 real 3B/7B LLM patches + 240 task audits | Official Docker (`Verify-c`) | **100.0%** (65/65 LLM patches), **0 FP**, **0 unexplained**, **5/5** isolation | `results/exp5_*.json` |

## Datasets & Reproducibility

- Full SWE-smith JS/TS task corpora (`swe_smith_js.jsonl` / `swe_smith_ts.jsonl`, 11,105 tasks across 64 official `swebench/swesmith.x86_64.*` Docker images) are hosted publicly on HuggingFace (`SWE-bench/SWE-smith-js` and `SWE-bench/SWE-smith-ts`) and are not duplicated here due to file size.
- Environment variables for running the decoupled RL server & trainer:
  - Server: `NL_AUTH_TOKEN=<token> python src/nodelite_env_server.py`
  - Trainer: `NL_SERVER=http://<server>:443 NL_AUTH_TOKEN=<token> python src/exp2_grpo_rl_a100.py ...`
