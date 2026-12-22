# Contributing

## Team workflow (direct commits to `main`)

1. Accept the GitHub collaborator invite (Settings -> Collaborators) so you have write access.
2. Clone and set your identity (must match your GitHub account so commits are attributed to you):
   ```powershell
   git clone https://github.com/M-Rehan-050/CLOUD-CEP-CRDT.git
   cd CLOUD-CEP-CRDT
   git config user.name "Your Name"
   git config user.email "your-github-email@example.com"
   ```
3. Always start from the latest `main`:
   ```powershell
   git pull --rebase origin main
   ```
4. Make your change, run the checks, commit with a clear prefix (`feat:`, `fix:`, `test:`, `docs:`, `bench:`, `evidence:`):
   ```powershell
   git status
   git add <files>
   git commit -m "docs: review failure model section"
   git push origin main
   ```
5. If the push is rejected because someone else pushed first:
   ```powershell
   git pull --rebase origin main
   git push origin main
   ```

Do not force-push `main` and do not rewrite history that is already pushed.

Checks before pushing:
```powershell
python -m pytest tests -q -k "not convergence_under"
python -m pytest tests -q -k "convergence_under"
python benchmarks/bench_merge.py
```

## Suggested first commits per member

| Member | Suggested commit |
|---|---|
| alihamza736 | Run the Docker cluster campaign (`docker compose up --build -d`, `python faults/campaign.py --runs 5`, `python faults/find_trace.py`), commit `faults/results/campaign.json` + trace, and update the campaign results table in `report/report.md` (rebuild with `python report/build_report.py`). |
| MSherDilKhan | Review and edit the report/slides for your subsystem, add viva notes or fix documentation errors, commit the updated `report/report.md` / `report/report.pdf` / `slides/*`. |

## Rules

- Do not add `yjs`, `automerge`, `pycrdt`, `y_py` or any CRDT library to the implementation. Yjs lives only under `benchmarks/reference/`.
- Never read wall-clock time in `crdt/` - ids come from Lamport counters only.
- Any behaviour change in `crdt/` needs a test; convergence logic must keep the 10,000-case property test green.

## Suggested ownership for the brief

| Area | Files / deliverables |
|---|---|
| CRDT core, formatting, undo | `crdt/sequence.py`, `tests/` |
| Tombstone GC + metadata budget | `crdt/` GC + `crdt/codec.py`, `benchmarks/bench_gc.py` |
| Yjs reference benchmark | `benchmarks/reference/` (Node) |
| Cluster + netem deployment (5 nodes, 2 regions) | `infra/`, `docker-compose.yml`, `service/` |
| TLA+ spec / correctness evidence | `spec/` |
| Fault-injection campaign + statistics | `faults/` |
| Observability (Prometheus, logs, OTel traces) | `service/app.py`, `infra/` |
| SLOs, sizing, cost, report, slides | `docs/`, `report/`, `slides/` |
