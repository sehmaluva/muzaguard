# Aerial- Simulated Drone / Aerial Flood Sensing

Simulated aerial/drone flood-detection pipeline.

> ⚠️ **Scaffold only.** No computer-vision code is implemented yet.

## Planned layout

```text
aerial/
├── imagery/        # source/simulated aerial imagery (contents git-ignored)
├── preprocessing/  # tiling, normalization, augmentation
├── segmentation/   # flood-water segmentation models
├── inference/      # run segmentation over imagery
└── services/       # service wrappers / API glue to the backend
```

## Planned scope (later steps)

- Simulated drone imagery ingestion
- Flood-water **segmentation**
- **Inference** producing flood extent overlays for GIS visualization

Nothing here should be implemented during the scaffold step.
