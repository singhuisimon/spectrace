# CLAUDE.md — Project Rules for SpecTrace

## Integrity wall

Detection code under `backend/` must **never** read `corpus/source/*.yaml` or
`ground_truth.csv`, and must **never** special-case specific IDs from the corpus.
Only `eval/` may read the ground truth. This separation exists because the
capstone is evaluated against planted defects — if the pipeline peeks at the
answers, the results are meaningless.

## Synthetic corpus only

All corpus content is synthetic. Never add real company or client material.

## After any change

Run the full chain and show the eval table:

```powershell
python -m corpus.generator.generate
python -m backend.app.pipeline
python -m eval.run_eval
pytest
```

## Code style

Keep code small and readable. The author must be able to explain every line to
an examiner. No unnecessary abstractions, no dead code, no clever tricks.

## Propose before editing

Propose a plan and wait for approval before editing files.
