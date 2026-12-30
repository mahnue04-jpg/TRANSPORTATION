# Imported reference-sheet pose selection (owner validation)

The reference sheet stays in the private Character Library. Existing standalone artwork continues to render unchanged. If a reference sheet contains multiple poses or labels, import a rig manifest for the same character with a manually verified normalized crop and optional outline. Example schema (illustrative coordinates only; do not use as a crop for any actual character):

```json
{
  "name": "Character Name",
  "relative_height": 1.0,
  "source_crop": {"left": 0.05, "top": 0.1, "right": 0.45, "bottom": 0.95},
  "source_outline": [[0.2, 0], [0.8, 0], [1, 0.85], [0.6, 1], [0.2, 1], [0, 0.85]]
}
```

Crop bounds refer to the original image. Optional polygon coordinates are relative to the crop; existing face and articulation coordinates are also relative to the resulting sprite. The rig importer binds the pose selection to the current image asset ID. After replacing artwork, reassess the crop and import the updated rig; stale selections fail closed instead of displaying the wrong pose. Neither preview nor encoding rewrites the imported asset. The crop is not automatic person segmentation and does not itself rig a pose.

For the owner acceptance project: determine actual crop boundaries and silhouettes from the three original full-resolution reference sheets, import and preview these first; then attach actual rig parts, facial regions, background assets, movement manifests and dialogue audio. A multi-speaker scene needs individual timed speaker segments supported by the encoder; do not substitute other identities for unassigned dialogue. Owner validation remains distinct from production, which remains blocked by Release STOP.

Offline focused validation: 13 tests passed, including source preservation, alpha masking, no sibling pose pixels, invalid/stale selection rejection, timing, export limits, and movement. Synthetic geometric assets only. No claim of movie acceptance or actual character extraction.
