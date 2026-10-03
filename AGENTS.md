# TherapAI coding guide

Read `docs/README.md`, `docs/ARCHITECTURE.md`, and `docs/PROJECT_STATUS.md` before editing.
The execution plan records product intent, but current code and status documentation
are authoritative for implemented behavior.

## Non-negotiable boundaries

- Keep the product English-only and 18+ until safeguarding work is approved.
- Describe camera output as a visible-expression estimate, never an internal emotion
  measurement or diagnosis.
- Run deterministic safety checks before and after any generative provider.
- Never persist raw camera frames or voice recordings. Delete temporary recordings.
- Never commit API keys, local databases, model caches, evaluation images, or user data.
- Send Gemini only text/history plus one fresh uncertainty-labelled expression snapshot
  at message time; never stream continuous camera observations to it.
- Keep domain and application code independent of Qt and FastAPI.
- Keep the Vercel entry point stateless; desktop persistence remains local.

## Change discipline

- Use Python 3.13 and the dependency groups in `pyproject.toml`.
- Prefer one implementation path; do not reintroduce the removed Keras/Streamlit model.
- Update `docs/PROJECT_STATUS.md` when capability or known-issue status changes.
- Add or update tests for behavior changes.
- Run `uv run ruff check src tests api scripts`, `uv run pyright`, and `uv run pytest`.
- Do not launch the GUI unless the user asks; tests must not require interactive input.
