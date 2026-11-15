# BilimTrend

Tracking and analysing short-term changes in Open Library reader-interest counts.
UDE5014CM Data Science for Developers, CW2. Student: Juldiz Xalmuratova (50000363).

**Status:** Phase 0, pre-collection. No assessed data has been collected yet.

## Setup
```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env     # then export OPENLIBRARY_CONTACT_EMAIL (or set it in your shell)
```

## Tests
```bash
python -m pytest -q
```

## Feasibility check (preliminary evidence, NOT assessed data)
```bash
export OPENLIBRARY_CONTACT_EMAIL=you@udea.uz     # Windows PowerShell: $env:OPENLIBRARY_CONTACT_EMAIL="..."
python feasibility/feasibility_check.py
```
Output goes to `feasibility/runs/<UTC timestamp>/` (raw bodies, per-request metadata,
`feasibility_report.txt`). Each run gets its own directory; nothing is overwritten.

## Layout
- `src/bilimtrend/` validation + Open Library client
- `feasibility/` pre-collection check and its raw evidence (kept apart from assessed data)
- `tests/` automated tests
- `docs/` approval record, evidence register, decision log, AI-use log
