"""Insurance data quality monitor.

Generates a seeded synthetic policy dataset for five entities in France,
injects documented quality issues, then measures completeness, accuracy
(validity) and consistency per entity and per field.

The checks never read the injection log: they detect issues from the data
alone, the way a monitor running on real extracts would. The injection
counts are reported separately so detection can be audited against ground
truth.
"""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
SEED = 42
N_POLICIES = 5_000
REFERENCE_DATE = pd.Timestamp("2026-12-31")

ENTITIES = ["Entity North", "Entity South", "Entity East", "Entity West", "Entity Central"]
# One entity is deliberately messier so the comparison has a story:
# Entity East has weaker source-system controls than the others.
ENTITY_WEIGHTS = [0.24, 0.22, 0.18, 0.20, 0.16]
PRODUCTS = ["Auto", "Home", "Health"]
CHANNELS = ["Broker", "Direct", "Partner"]
REQUIRED_FIELDS = [
    "policy_id", "customer_id", "entity", "product", "start_date",
    "end_date", "premium_eur", "coverage_eur", "status", "channel",
    "customer_age",
]


def generate_clean(n: int = N_POLICIES, seed: int = SEED) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    start = pd.Timestamp("2024-01-01") + pd.to_timedelta(rng.integers(0, 900, n), unit="D")
    df = pd.DataFrame(
        {
            "policy_id": [f"POL-{i:06d}" for i in range(1, n + 1)],
            "customer_id": [f"CUS-{i:06d}" for i in rng.integers(1, 4_200, n)],
            "entity": rng.choice(ENTITIES, n, p=ENTITY_WEIGHTS),
            "product": rng.choice(PRODUCTS, n, p=[0.45, 0.35, 0.20]),
            "start_date": start,
            "premium_eur": np.round(rng.lognormal(mean=6.2, sigma=0.55, size=n), 2),
            "channel": rng.choice(CHANNELS, n, p=[0.5, 0.35, 0.15]),
            "customer_age": rng.integers(18, 86, n),
        }
    )
    df["end_date"] = df["start_date"] + pd.to_timedelta(365, unit="D")
    df["coverage_eur"] = np.round(df["premium_eur"] * rng.uniform(80, 400, n), 2)
    df["status"] = np.where(df["end_date"] < REFERENCE_DATE, "Expired", "Active")
    cancelled = rng.random(n) < 0.06
    df.loc[cancelled, "status"] = "Cancelled"
    return df[REQUIRED_FIELDS]


def inject_issues(df: pd.DataFrame, seed: int = SEED) -> tuple[pd.DataFrame, dict]:
    """Inject known issues. Returns (dirty frame, ground-truth counts)."""
    rng = np.random.default_rng(seed + 1)
    dirty = df.copy()
    truth: dict[str, int] = {}
    east = dirty.index[dirty["entity"] == "Entity East"].to_numpy()
    other = dirty.index[dirty["entity"] != "Entity East"].to_numpy()

    def pick(pool: np.ndarray, count: int) -> np.ndarray:
        return rng.choice(pool, size=min(count, len(pool)), replace=False)

    # Completeness: missing values, concentrated in Entity East.
    for field, n_east, n_other in [
        ("customer_id", 60, 25),
        ("channel", 45, 20),
        ("premium_eur", 30, 10),
    ]:
        idx = np.concatenate([pick(east, n_east), pick(other, n_other)])
        dirty.loc[idx, field] = np.nan
        truth[f"missing_{field}"] = int(len(idx))

    # Accuracy: impossible values.
    idx = pick(east, 18)
    dirty.loc[idx, "premium_eur"] = -np.abs(dirty.loc[idx, "premium_eur"].fillna(100))
    truth["negative_premium"] = int(len(idx))

    idx = np.concatenate([pick(east, 14), pick(other, 8)])
    dirty.loc[idx, "customer_age"] = rng.choice([7, 12, 121, 150], len(idx))
    truth["impossible_age"] = int(len(idx))

    idx = np.concatenate([pick(east, 16), pick(other, 6)])
    dirty.loc[idx, "end_date"] = dirty.loc[idx, "start_date"] - pd.to_timedelta(30, unit="D")
    truth["end_before_start"] = int(len(idx))

    # Consistency: inconsistent codes for the same product.
    auto = dirty.index[dirty["product"] == "Auto"].to_numpy()
    idx = pick(auto, 120)
    dirty.loc[idx, "product"] = rng.choice(["AUTO", "auto", "Auto "], len(idx))
    truth["inconsistent_product_code"] = int(len(idx))

    # Consistency: status contradicts dates.
    expired = dirty.index[dirty["status"] == "Expired"].to_numpy()
    idx = pick(expired, 40)
    dirty.loc[idx, "status"] = "Active"
    truth["active_but_expired"] = int(len(idx))

    # Duplicates: exact duplicate rows appended at the end.
    dup_idx = pick(dirty.index.to_numpy(), 75)
    dirty = pd.concat([dirty, dirty.loc[dup_idx]], ignore_index=True)
    truth["duplicate_rows"] = int(len(dup_idx))

    return dirty, truth


def run_checks(df: pd.DataFrame) -> pd.DataFrame:
    """Return one boolean column per check; True means the row fails."""
    checks = pd.DataFrame(index=df.index)
    for field in REQUIRED_FIELDS:
        checks[f"missing_{field}"] = df[field].isna() | (df[field].astype(str).str.strip() == "")
    checks["negative_or_zero_premium"] = df["premium_eur"].notna() & (df["premium_eur"] <= 0)
    checks["impossible_age"] = df["customer_age"].notna() & ~df["customer_age"].between(18, 100)
    checks["end_before_start"] = df["end_date"] <= df["start_date"]
    checks["inconsistent_product_code"] = df["product"].notna() & ~df["product"].isin(PRODUCTS)
    checks["active_but_expired"] = (df["status"] == "Active") & (df["end_date"] < REFERENCE_DATE)
    checks["expired_but_current"] = (df["status"] == "Expired") & (df["end_date"] >= REFERENCE_DATE)
    checks["duplicate_policy_id"] = df.duplicated(subset=["policy_id"], keep=False)
    return checks.fillna(False)


def quality_scores(df: pd.DataFrame, checks: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Entity score = % of rows passing every check. Field score likewise."""
    clean_row = ~checks.any(axis=1)
    entity = (
        pd.DataFrame({"entity": df["entity"], "clean": clean_row})
        .groupby("entity")
        .agg(records=("clean", "size"), clean_records=("clean", "sum"))
    )
    entity["quality_score_pct"] = (100 * entity["clean_records"] / entity["records"]).round(2)
    entity = entity.reset_index().sort_values("quality_score_pct", ascending=False)

    field_rows = []
    for field in REQUIRED_FIELDS:
        related = [c for c in checks.columns if field in c]
        valid = ~checks[related].any(axis=1) if related else pd.Series(True, index=df.index)
        field_rows.append(
            {"field": field, "valid_records": int(valid.sum()),
             "quality_score_pct": round(100 * valid.mean(), 2)}
        )
    field = pd.DataFrame(field_rows).sort_values("quality_score_pct")
    return entity, field


def build_dashboard(entity: pd.DataFrame, issue_summary: pd.DataFrame, path: Path) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(13, 5))
    colours = ["#c0392b" if s < 90 else "#2471a3" for s in entity["quality_score_pct"]]
    axes[0].barh(entity["entity"], entity["quality_score_pct"], color=colours)
    axes[0].set_xlim(0, 100)
    axes[0].set_xlabel("Quality score (% rows passing all checks)")
    axes[0].set_title("Data quality score by entity")
    for i, v in enumerate(entity["quality_score_pct"]):
        axes[0].text(v + 1, i, f"{v:.1f}%", va="center")

    top = issue_summary.head(8).iloc[::-1]
    axes[1].barh(top["check"], top["failed_records"], color="#7d3c98")
    axes[1].set_xlabel("Failed records")
    axes[1].set_title("Most frequent quality issues")
    fig.suptitle("Insurance Data Quality Monitor — France, five entities", fontsize=13)
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def main() -> dict:
    clean = generate_clean()
    dirty, truth = inject_issues(clean)
    checks = run_checks(dirty)
    entity, field = quality_scores(dirty, checks)

    issue_summary = (
        checks.sum().rename("failed_records").reset_index().rename(columns={"index": "check"})
    )
    issue_summary["failed_pct"] = (100 * issue_summary["failed_records"] / len(dirty)).round(2)
    issue_summary = issue_summary[issue_summary["failed_records"] > 0].sort_values(
        "failed_records", ascending=False
    )

    flagged = dirty.loc[checks.any(axis=1), ["policy_id", "entity", "product", "status"]].copy()
    flagged["issues"] = [
        "; ".join(checks.columns[row]) for row in checks.loc[flagged.index].to_numpy()
    ]

    processed = ROOT / "data" / "processed"
    processed.mkdir(parents=True, exist_ok=True)
    (ROOT / "reports" / "figures").mkdir(parents=True, exist_ok=True)
    entity.to_csv(processed / "entity_quality.csv", index=False)
    field.to_csv(processed / "field_quality.csv", index=False)
    issue_summary.to_csv(processed / "issue_summary.csv", index=False)
    flagged.to_csv(processed / "flagged_records.csv", index=False)
    build_dashboard(entity, issue_summary, ROOT / "reports" / "figures" / "dashboard.png")

    metrics = {
        "records_checked": int(len(dirty)),
        "entities": int(dirty["entity"].nunique()),
        "rows_passing_all_checks_pct": round(100 * float((~checks.any(axis=1)).mean()), 2),
        "duplicate_rate_pct": round(
            100 * float(dirty.duplicated(subset=["policy_id"]).mean()), 2
        ),
        "entity_quality_score_pct": dict(
            zip(entity["entity"], entity["quality_score_pct"])
        ),
        "worst_field": field.iloc[0]["field"],
        "worst_field_score_pct": float(field.iloc[0]["quality_score_pct"]),
        "injected_ground_truth": truth,
        "detected": {k: int(v) for k, v in checks.sum().items() if v > 0},
    }
    (ROOT / "reports" / "metrics.json").write_text(json.dumps(metrics, indent=2) + "\n")
    print(json.dumps(metrics, indent=2))
    return metrics


if __name__ == "__main__":
    main()
