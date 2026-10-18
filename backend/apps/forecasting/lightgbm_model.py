"""LightGBM flood classifier with in-model SHAP contributions.

Training rows are a deterministic laboratory series. The flood label is the
future water level, not the rate-of-rise threshold used as a baseline.
"""

import random

import lightgbm as lgb
import numpy as np

FEATURE_NAMES = (
    "water_level_cm",
    "rainfall_mm",
    "rate_cm_per_min",
    "soil_moisture_pct",
)

_BOOSTER = None


def _synthetic_rows(count=500, seed=7):
    random_source = random.Random(seed)
    features = []
    labels = []
    level = 35.0
    for _ in range(count):
        rainfall = max(0.0, random_source.gauss(5.0, 7.0))
        rate = random_source.gauss(0.02, 0.28)
        level = max(0.0, level + rate * 8 + rainfall * 0.08)
        soil = min(100.0, max(0.0, 35.0 + rainfall * 1.4))
        future_level = level + rate * 30 + rainfall * 0.5
        features.append([level, rainfall, rate, soil])
        labels.append(1 if future_level >= 80 else 0)
    return np.array(features, dtype=float), np.array(labels, dtype=int)


def booster():
    global _BOOSTER
    if _BOOSTER is None:
        features, labels = _synthetic_rows()
        dataset = lgb.Dataset(features, label=labels, feature_name=list(FEATURE_NAMES))
        _BOOSTER = lgb.train(
            {
                "objective": "binary",
                "metric": "binary_logloss",
                "verbosity": -1,
                "num_leaves": 7,
                "min_data_in_leaf": 8,
                "seed": 7,
                "deterministic": True,
                "force_row_wise": True,
                "num_threads": 1,
            },
            dataset,
            num_boost_round=40,
        )
    return _BOOSTER


def _risk_level(probability):
    if probability >= 0.66:
        return "high"
    if probability >= 0.33:
        return "moderate"
    return "low"


def explain(*, water_level_cm, rainfall_mm, rate_cm_per_min, soil_moisture_pct):
    row = np.array(
        [[
            float(water_level_cm),
            float(rainfall_mm),
            float(rate_cm_per_min),
            float(soil_moisture_pct),
        ]],
        dtype=float,
    )
    model = booster()
    probability = float(model.predict(row)[0])
    contributions = model.predict(row, pred_contrib=True)[0]
    explanations = [
        {"feature": name, "shap": round(float(value), 4)}
        for name, value in zip(FEATURE_NAMES, contributions[:-1])
    ]
    explanations.sort(key=lambda item: abs(item["shap"]), reverse=True)
    leaders = ", ".join(
        f"{item['feature']} ({item['shap']:+.2f})" for item in explanations[:3]
    )
    return {
        "probability": round(probability, 4),
        "risk_level": _risk_level(probability),
        "explanations": explanations,
        "explanation": (
            f"LightGBM flood probability is {probability:.0%}. "
            f"Largest SHAP contributions: {leaders}."
        ),
    }
