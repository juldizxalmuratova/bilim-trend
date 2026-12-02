# Checkpoint evidence register
| Checkpoint | Deadline and full commit hash | Operational component and substantive change | Tests and verifiable results |
|---|---|---|---|
| 1 | No LMS deadline recorded; state mapped on 2 Dec 2026. Commit: af79541c4b8230ac01fc23feb58b0887d09a30a1 | Collector for the frozen cohort: validated batch lookup, provenance, retries, requested-versus-returned ID audit. First snapshot 16 Nov (600/600 valid) | tests/test_collect.py; run 20261116T035534Z |
| 2 | Mapped on 2 Dec 2026. Commit: 4dbd50654a40beb96e62d6a3f39e4add7e4dce6f | PostgreSQL schema, idempotent loader, six queries, backup schedule, collection-window guard | tests/test_db.py, tests/test_load.py; database rebuilt from the raw files on 16 Nov |
| 3 | Mapped on 2 Dec 2026. Commit: f028d528c75b3db65ec3405410d60594f2c1049d | Panel and forecast pipeline: baselines, Ridge, Random Forest, leakage guard, validation-only tuning, cluster bootstrap | tests/test_forecast.py, tests/test_panel.py. Statistical tests pending |
| 4 | Pending | Dashboard and end-to-end release: not built as of 2 Dec | Pending |

## Key hashes (collection window)
| Item | Time (UTC) | Full hash |
|---|---|---|
| Analysis plan frozen | 2026-11-15 | 5ecab933ce37ab9fa73bbe1d2a584a6030313404 |
| Plan amendment 1 | 2026-11-15 | 34b08b60395c616e23c3128e297bb77ea706a6e0 |
| Cohort frozen, tag cohort-freeze, fingerprint daceed2266d8e78d8ceb4d0eb0baf7ee55a13f69c89b0c5c24a41aea88fa5ddf | 2026-11-16 03:52 | b2dd184bed7e247ee31cbd9dedd9816f9fbb5bdf |
| First snapshot, run 20261116T035534Z (600/600 valid, 12/12 audits passed) | 2026-11-16 03:55 | 5e0e1ce8c0fe7b14a0108341876bc967fa566033 |
