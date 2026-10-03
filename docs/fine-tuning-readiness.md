# Fine-tuning readiness gate

TherapAI does not start custom facial-expression training automatically. Every offline
evaluation report now contains a `fine_tuning_readiness` section, and the pretrained
model's `report.json` is the decision source.

The gate answers one narrow question: **are the remaining measured classification
errors strong and repeatable enough to justify a separate human review of custom
training?** It does not approve training and never treats facial expression as ground
truth for a person's internal emotional state.

## Default evidence gates

Before fine-tuning can become a review candidate, the measured evaluation must contain:

- at least 5 consenting participants;
- at least 80 measured sequences and 300 frames;
- at least 5 sequences for every supported expression;
- every planned lighting, glasses, angle, and distance condition;
- at least 65% stable decision coverage;
- no more than 20% quality-gate rejection and 2% inference failures;
- at least 25 remaining sequence-level stable classification errors and a 10% residual
  error rate (only the final stable decision per sequence is counted);
- at least one repeated target-to-prediction confusion with 8 errors, affecting at
  least 3 participants and 15% of that target's stable frames.

These are prototype review thresholds, not evidence for population-level accuracy or
clinical use. They can make the gate stricter after broader collection; reducing them
requires a documented evaluation decision.

## Decision outcomes

- `collect_more_evaluation_data`: subject, expression, frame, or condition coverage is
  insufficient.
- `improve_pipeline_before_fine_tuning`: runtime errors, quality rejection, or unstable
  outputs should be fixed before blaming model weights.
- `fine_tuning_not_justified`: too few errors remain to justify additional privacy,
  maintenance, and regression risk.
- `analyze_remaining_errors`: errors exist but do not repeat across enough people.
- `candidate_for_human_review`: the evidence gate passed. Training is still disabled.

## Required human review

Even a review candidate must complete all of the following before any training code or
dataset is created:

1. Obtain separate explicit permission for training. Consent to offline evaluation is
   not consent to train or retain derived weights.
2. Create participant-disjoint train, validation, and untouched test splits before
   inspecting test results.
3. Document provenance, retention, withdrawal handling, demographic and condition
   coverage, known limitations, and the intended non-diagnostic use.
4. Review the model, dataset, and derived-weight licenses for future commercial use.
5. Compare the candidate against the unchanged pretrained baseline on the untouched
   test set, including condition slices, unknown/stability rates, CPU, and latency.
6. Repeat privacy, safety, packaging, and regression tests before a human approves the
   candidate for an opt-in prototype experiment.

The current `evaluation-data/emotion-v1` manifest contains pending evaluation captures,
so its correct outcome remains `collect_more_evaluation_data`. No custom training should
begin from application history; the old `.npy` training arrays were removed.
