# Personal expression correction and calibration

TherapAI lets a user correct or dismiss a stable **visible-expression observation**.
This does not ask the user to disclose an internal emotional state, and it does not turn
facial-expression classification into a diagnosis.

## Correction flow

- Correction controls appear only after a stable reading has been saved.
- A correction is linked to that exact observation, model version, displayed class,
  and uncalibrated source class.
- The user's correction outranks the model in the next chat context for ten seconds.
- Dismissing a reading prevents it from reaching chat or personal calibration.
- Corrections are encrypted, profile-scoped, included in privacy export, and removed by
  **Delete all local data**.
- Raw camera frames are still deleted immediately and are never stored for calibration.

## Personal calibration

Personal calibration is disabled by default and must be explicitly enabled under
**Chat model & privacy**. It modifies only the active local profile.

The calibrator groups confirmed corrections by the model's raw top class. It does
nothing until at least three corrections exist for that same source class. Once the
threshold is met, it blends the user's correction distribution into future model scores:

- the initial blend strength is 25%;
- strength increases gradually with additional corrections;
- strength is capped at 60%, so the base model always retains influence;
- corrections for one source class cannot affect another source class; and
- corrections made with an earlier expression model stay saved but are not applied, because
  they describe that model's mistakes.

This is a lightweight score calibration layer. It does not retrain, fine-tune, or alter
the pretrained model weights. Disabling calibration immediately stops score
adjustment but retains corrections so the user can re-enable it. Deleting local data
removes both corrections and the calibration preference.

Saved observations record whether calibration was applied, its bounded blend strength,
and a normalized example count. The UI labels the result as a facial-expression
observation and continues to allow `unknown` when quality, confidence, or temporal
agreement is insufficient.
