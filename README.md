English | [简体中文](README.zh-CN.md)

# Collapse Atlas

How many distinct solutions does a language model produce when asked the same open-ended question repeatedly?

[Explore the interactive atlas and blind arena](https://plain-dream-a9c1.xrhxrh23.workers.dev/) · [Get the v1.0 raw dataset on GitHub Releases](https://github.com/Lynne-XRH/collapse-atlas/releases)

## Benchmark

The `v1_full` run collected **15,844 samples from 16 models**. The 24 language prompts were sampled in Chinese and English. Each of the other three tracks used four English prompts.

| Track | Raw samples | Scored subset | Measures |
| --- | ---: | --- | --- |
| Language | 11,290 | 10,773 valid responses | Semantic Vendi Score, largest cluster share, clean rate |
| Game | 1,835 | 1,485 legal strategies | Strategy entropy and exploitability where defined |
| Code | 912 | 790 passing programs | Pass@1, algorithm families and structural diversity |
| SVG | 1,807 | 1,310 valid drawings | Visual Vendi Score and diversity of element trees |
| **Total** | **15,844** | | |

**Dual-embedding verification.** We ranked models by mean normalized language Vendi Score using the same responses with two embedding models. All 16 models shared 44 of the 48 prompt–language combinations. The comparison excludes the four incomplete combinations.

| Embedding models | Spearman ρ | Kendall τ |
| --- | ---: | ---: |
| `gemini-embedding-2` vs. `gemini-embedding-001` | 0.9853 | 0.9333 |

The overall rankings agreed closely, though individual prompt rankings shifted by up to five places. Both embeddings may share biases.

## Findings

- **Pass rate and diversity can diverge.** Across four code tasks, all 60 programs from `gpt_63_astra` passed the hidden tests, compared with 57 of 60 from `gpt_62_sol` in the same model family. Sol had the higher mean algorithmic Vendi Score (1.50 vs. 1.19). On K2, both models passed 15 of 15 attempts. Sol used three algorithm families and Astra used one.
- **Format compliance measures one aspect of quality.** Across the 48 language combinations, Sol averaged 1.77 on raw Vendi Score and 97.6% on clean rate. Astra averaged 1.64 and 95.4%. A clean response passes the automated checks for validity and prompt constraints. Its factual accuracy and usefulness still require separate evaluation.

These are descriptive comparisons under the recorded sampling settings. A higher Vendi Score indicates more varied outputs under the chosen similarity measure. Sample counts, screening rules and prompt selection affect the estimates.

## Judge-free measurement

The benchmark uses no LLM judge. It retains repeated answers at their observed frequencies and records exclusion reasons alongside the original responses. Language scores use embedding similarities, games use empirical strategy distributions, code uses hidden tests and abstract syntax trees, and SVG uses rendered pixels and document structure.

Pass@1 and validity rates use all returned samples. Diversity uses the scored subset in each row above. The leaderboard averages raw language Vendi Scores with equal weight per observed prompt–language combination. The embedding check uses normalized scores on shared combinations. Each track reports its own metrics.

In the app, **EN / 中文** changes the interface. **ALL / ZH / EN** filters the sampled responses independently.

## Five-minute offline reproduction

Use Python 3.10 or later at the repository root. The commands below use a POSIX shell. In Windows PowerShell, replace the activation line with `.venv\Scripts\Activate.ps1`. Once dependencies are installed, the synthetic run needs no network access or credentials.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
python -m pytest -q
collapse-atlas synthetic --run-id demo
collapse-atlas analyze --run-id demo --backend tfidf-svd --bootstrap 1000 --seed 42
collapse-atlas export-web --run-id demo --projection auto
collapse-atlas synthetic-tracks --run-id demo
collapse-atlas cross-check --run-id demo --demo
```

This example checks the pipeline with 240 synthetic language responses and synthetic data for the other tracks. TF–IDF emphasizes lexical overlap. Reproducing the published scores requires the release samples and the corresponding embedding models. `synthetic` expects an empty run directory. To reuse an existing demo, start at `analyze`.

The run writes metrics and vector snapshots to `data/analysis/demo/` and public exports to `data/web/demo/`. For a blind study, distribute only `arena.json` and keep the reveal key and identifiable responses private until voting ends.

## Further reading

- [Web app and blind voting](web/README.md) · [Four tracks and embedding verification](docs/phase3.md)
- [Data specification](docs/spec-v1.md) · [Sampling](docs/sampling.md) · [Metric definitions](docs/math.md) · [Screening rules](docs/patterns.md)
- [Bilingual prompt bank](prompts/prompts_v1.yaml) · [Phase 1 verification](docs/verification-phase1.md) · [Phase 3 verification](docs/verification-phase3.md)
