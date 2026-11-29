# SpecTrace

Requirements-to-test traceability for ERP implementation documents.
Capstone project, fully synthetic corpus, no employer or client material.

## Setup (Windows, PowerShell, from this folder)

```powershell
py -3.12 -m venv .venv
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned   # one time only
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## Run

Always run from the repo root, with the virtual environment active.

```powershell
python -m corpus.generator.generate   # YAML -> specs, test scripts, ground_truth.csv
python -m backend.app.pipeline        # parse -> SQLite -> ID links -> gap records
python -m eval.run_eval               # precision and recall against the ground truth
pytest                                # end-to-end check
uvicorn backend.app.main:app --reload # dashboard at http://127.0.0.1:8000
```

## How it fits together

| Step | Code | Input | Output |
|---|---|---|---|
| 1. Author | `corpus/source/*.yaml` | written by hand | one YAML per RICEFW object |
| 2. Generate | `corpus/generator/generate.py` | YAML | `corpus/output/specs/*.docx`, `tests/*.xlsx`, `ground_truth.csv` |
| 3. Parse | `backend/app/parsing/` | .docx and .xlsx | parsed objects in memory |
| 4. Load | `backend/app/pipeline.py`, `models.py` | parsed objects | `spectrace.db` |
| 5. Link and detect | `backend/app/trace/id_link.py` | database rows | `TraceLink` and `GapRecord` rows |
| 6. Evaluate | `eval/run_eval.py` | gap records, ground truth | precision and recall per defect type |

The parser never reads the YAML. It only sees the generated Word and Excel
files, the same way it would see real documents.

## ID scheme

| Thing | Pattern | Example |
|---|---|---|
| RICEFW object | `<TYPE>-P2P-<nnn>` | `ENH-P2P-001` |
| Requirement | `REQ-<TYPE><nnn>-<nn>` | `REQ-ENH001-01` |
| Test scenario | `TS-<TYPE><nnn>-<nn>` | `TS-ENH001-01` |
| Test case | `TC-<TYPE><nnn>-<nn>` | `TC-ENH001-01` |

Type codes: `RPT` report, `INT` interface, `CNV` conversion, `ENH` enhancement,
`FRM` form, `WF` workflow.

## Adding a corpus object

1. Copy `corpus/source/ENH-P2P-001.yaml` to a new file and change the IDs.
2. Write the requirements, scenarios, cases and steps.
3. Plant defects using `covers`, `cites` and `inconsistent_with` (explained at
   the top of `ENH-P2P-001.yaml`).
4. Run the three commands under "Run" and check the numbers changed as expected.

## Baseline result (2 objects)

| Defect type | Planted | Reported | Precision | Recall |
|---|---|---|---|---|
| Uncovered requirement | 2 | 4 | 0.50 | 1.00 |
| Orphan test | 2 | 2 | 1.00 | 1.00 |
| Implicit link | 2 | 0 | n/a | 0.00 |
| Inconsistency | 2 | 0 | n/a | 0.00 |
| Overall | 8 | 6 | 0.67 | 0.50 |

The two false "uncovered" reports are requirements that a test does cover
without citing the ID. Semantic matching (Phase 3) is meant to recover them.
