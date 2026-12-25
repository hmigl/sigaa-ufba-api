## Running

- Tests: `python -m pytest -q`, in the `.venv`.
- Use the fixtures or the simulated SIGAA, not the real one: load and wrong passwords can lock student accounts. `bench/*_real.py` do reach the real SIGAA; the author runs those.
- Fixtures are public, so anonymize them before adding.
- After changing dependencies, regenerate both lockfiles with the command in their headers; CI installs only from them.

## Agent skills

### Issue tracker

Issues live in GitHub Issues (`hmigl/sigaa-ufba-api`, via `gh`). See `docs/agents/issue-tracker.md`.

### Triage labels

Default vocabulary: `needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: one `GLOSSARY.md` + `docs/adr/` at the repo root. See `docs/agents/domain.md`.
