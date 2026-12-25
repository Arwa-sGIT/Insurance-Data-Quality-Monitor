import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from main import generate_clean, inject_issues, quality_scores, run_checks


def test_clean_data_passes_all_checks():
    checks = run_checks(generate_clean(500))
    assert not checks.any().any()


def test_injected_issues_are_detected():
    dirty, truth = inject_issues(generate_clean(2_000))
    checks = run_checks(dirty)
    # Detected >= injected: duplicated rows carry their issues twice.
    assert checks["missing_customer_id"].sum() >= truth["missing_customer_id"]
    assert checks["negative_or_zero_premium"].sum() >= truth["negative_premium"]
    assert checks["impossible_age"].sum() >= truth["impossible_age"]
    assert checks["end_before_start"].sum() >= truth["end_before_start"]
    assert checks["inconsistent_product_code"].sum() >= truth["inconsistent_product_code"]
    # Each duplicated policy_id flags both copies.
    assert checks["duplicate_policy_id"].sum() == 2 * truth["duplicate_rows"]


def test_entity_east_scores_lowest():
    dirty, _ = inject_issues(generate_clean())
    entity, field = quality_scores(dirty, run_checks(dirty))
    assert entity.iloc[-1]["entity"] == "Entity East"
    assert entity["quality_score_pct"].between(0, 100).all()
    assert isinstance(field, pd.DataFrame) and len(field) == 11
