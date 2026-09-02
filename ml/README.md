# ML- Forecasting & Uncertainty

This directory will host Muzaguard's machine-learning stack for flood forecasting.

> ⚠️ **Scaffold only.** No models, data, or training code exist yet.

## Planned layout

```text
ml/
├── data/           # dataset loaders & references (contents git-ignored)
├── preprocessing/  # feature engineering, windowing, normalization
├── models/         # CNN-LSTM architecture definitions
├── training/       # training loops, config, checkpoints
├── inference/      # batch / online prediction
└── evaluation/     # metrics, uncertainty calibration, dropout experiments
```

## Planned scope (later steps)

- **CNN-LSTM** short-horizon water-level / flood forecasting
- **MC-Dropout** uncertainty estimation
- **SHAP** feature attribution
- Sensor-**dropout** robustness evaluation (see `../experiments/`)

Nothing here should be trained or generated during the scaffold step.
