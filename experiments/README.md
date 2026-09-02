# Experiments

Experiments measuring model performance under **sensor-data degradation**.

> ⚠️ **Scaffold only.** No experiments are implemented yet.

## Layout

```text
experiments/
├── dropout/      # sensor-dropout / missing-data degradation experiments
├── evaluation/   # evaluation protocols & notebooks
└── results/      # experiment outputs (contents git-ignored)
```

## Planned scope (later steps)

- Simulate progressive sensor **dropout** (missing/degraded channels)
- Measure forecasting accuracy & uncertainty calibration under degradation
- Compare confidence-gated decisions vs. rate-of-rise fallback

Nothing here should be run during the scaffold step.
