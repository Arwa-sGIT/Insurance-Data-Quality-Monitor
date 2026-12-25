# Insurance Data Quality Monitor

A dashboard that tracks data completeness, accuracy, and consistency across
distributed entities — mirroring enterprise-scale data governance.

Five insurance entities in France feed policy records into one extract. This
project measures how much each entity's data can be trusted before it reaches
reporting, pricing, or a regulator: completeness, accuracy (validity), and
consistency checks per entity and per field, with every failing record
flagged and explained.

![Dashboard](reports/figures/dashboard.png)

## Results

5,075 policy records checked (5,000 generated + 75 duplicate rows).
**89.46% of rows pass every check**; duplicate rate 1.48%.

| Entity | Quality score (% rows passing all checks) |
|---|---|
| Entity North | 92.76% |
| Entity South | 92.72% |
| Entity Central | 91.98% |
| Entity West | 91.69% |
| Entity East | **76.34%** |

Entity East is the outlier by design — its source system has weaker controls,
so missing values and impossible values concentrate there. That gap is the
governance story: one entity drags group reporting quality down, and the
monitor shows exactly which fields and records are responsible.

Most frequent issues detected: duplicate policy IDs (150 rows flagged,
both copies), inconsistent product codes such as `AUTO` / `auto` / `Auto `
(121), missing customer IDs (85), missing channel (65), status contradicting
dates (50), missing premiums (42).

## How it works

1. **Generate** — seeded synthetic policies (Auto / Home / Health) across
   five entities, so the whole pipeline is reproducible.
2. **Inject** — documented quality issues: missing values, negative
   premiums, impossible ages, end dates before start dates, inconsistent
   product codes, status/date contradictions, duplicate rows. Ground-truth
   counts are kept in `reports/metrics.json` for audit.
3. **Check** — the monitor detects issues from the data alone, never from
   the injection log: completeness per required field, accuracy rules
   (premium > 0, age 18–100, end after start), consistency rules (valid
   product codes, status matches dates, unique policy ID).
4. **Score** — entity score = % of its rows passing every check; field
   score likewise. Outputs in `data/processed/` (`entity_quality.csv`,
   `field_quality.csv`, `issue_summary.csv`, `flagged_records.csv`) are
   Power BI-ready.

Detected counts can exceed injected counts: a duplicated row carries its
issues twice, and one fault (end date moved before start) can trip a second
rule (status now contradicts dates). Both effects are expected in real
extracts and are visible in `metrics.json`.

## Run

```bash
pip install -r requirements.txt
python src/main.py
python -m pytest tests/ -q
```

## Tools

- Python (Pandas, NumPy, Matplotlib)
- Power BI-ready outputs in `data/processed/` (see `dashboards/`)
- SQL checks are a planned extension, not yet implemented

## Limitations

Synthetic data with deliberately injected faults: real extracts fail in
messier ways (free-text fields, late-arriving records, schema drift) that
rule-based checks only partly catch. Scores weight every check equally — a
missing channel and a negative premium count the same, which a production
monitor would weight by business impact. Accuracy here means validity
against rules, not correctness against a source of truth.
