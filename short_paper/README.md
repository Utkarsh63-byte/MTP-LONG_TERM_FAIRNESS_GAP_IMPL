# Short Paper

Progress report for the conference paper. Shows the concept, the data, the
method and the measured results without the full paper's depth.

## Files

| File | What it is |
|---|---|
| `MTP_Short_Paper.docx` | Word version, open and read |
| `short_paper.tex` | LaTeX source, single column |
| `references.bib` | bibliography |
| `figures/` | all figures used |
| `content.py` | the content model (all numbers loaded from `outputs/`) |
| `make_short_paper.py` | renders both DOCX and LaTeX from `content.py` |
| `make_flow_figure.py` | draws `figures/fig_pipeline.png` |
| `validate_tex.py` | static checks on the `.tex` (no TeX install needed) |
| `verify_numbers.py` | re-derives every quoted number from the result files |
| `check_readability.py` | flags jargon and over-long sentences in the prose |

## Regenerate

```bash
.venv/bin/python -m short_paper.make_flow_figure   # pipeline diagram
.venv/bin/python -m short_paper.make_short_paper   # DOCX + LaTeX
```

## Check

```bash
.venv/bin/python -m short_paper.validate_tex       # LaTeX sanity
.venv/bin/python -m short_paper.verify_numbers     # 52 numbers vs source data
.venv/bin/python -m short_paper.check_readability  # jargon + sentence length
```

## Compile the PDF

```bash
cd short_paper
pdflatex short_paper && bibtex short_paper && pdflatex short_paper && pdflatex short_paper
```

No LaTeX locally? Upload this folder to Overleaf and it compiles unchanged.

## Statistics

8 sections, 3 tables, 4 figures, 1 numbered equation,
~2861 words of prose.

## Where the numbers come from

Nothing in the paper is typed by hand. `content.py` reads:

- `outputs/table1_methods.csv` — main comparison
- `outputs/gap_isolation.csv` — per-gap ablation
- `outputs/fig4_horizon.csv` — horizon growth
- `outputs/robustness.csv` — seeds and utility unit
- `outputs/sweep_joint_grid.csv` — weight sweep
- `outputs/dataset_audit.json` — dataset attrition and graph properties
- `outputs/forecaster_results.json` — forecaster scores
- `outputs/phase2_driver_fleet.csv` — fleet composition
- `cache/distance.npz` — circuity is recomputed, not quoted

Re-run the experiments and the paper's numbers follow automatically.
