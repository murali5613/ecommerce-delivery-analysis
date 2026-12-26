"""Unit tests for hypothesis testing and SQL schema integrity."""

import numpy as np
import pandas as pd

from ecommerce_analysis.run_pipeline import run_hypothesis_test


def test_hypothesis_test_detects_late_penalty():
    rng = np.random.default_rng(42)
    n_on, n_late = 500, 100
    df = pd.DataFrame({
        "order_id": [f"o{i}" for i in range(n_on + n_late)],
        "is_late": [0] * n_on + [1] * n_late,
        "delay_days": np.concatenate([rng.uniform(-10, 0, n_on), rng.uniform(1, 14, n_late)]),
        "review_score": np.concatenate([
            rng.choice([4, 5], size=n_on, p=[0.25, 0.75]),
            rng.choice([1, 2, 3], size=n_late, p=[0.6, 0.25, 0.15]),
        ]),
    })
    res = run_hypothesis_test(df)
    assert res["mean_diff_late_minus_ontime"] < -2.0
    assert res["ci_95_high"] < res["mean_diff_late_minus_ontime"] + 0.5
    assert res["welch_p_value"] < 1e-10
    assert len(res["delay_buckets"]) == 5
