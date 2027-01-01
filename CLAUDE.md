# CLAUDE.md

## Project overview

An agent that reads a blog post and a file of facts, writes a newsletter email
and checks it against those facts. It proposes and never sends. Python, with
LangChain and LangGraph. It also answers the rewrites that staff ask for in an
approval service. This repository is public and holds invented examples
only.

## Commands

| Command                      | Purpose                                          |
| ---------------------------- | ------------------------------------------------ |
| `uv sync --locked`           | Install the project and its tools from `uv.lock` |
| `uv run mypy`                | Type check `src/` and `tests/`, strict           |
| `uv run ruff check`          | Lint                                             |
| `uv run ruff format --check` | Formatting; `uv run ruff format` applies         |
| `uv run pytest`              | Tests                                            |
| `uv build`                   | Build the package into `dist/`                   |
| `uv run python -m evals …`   | Try a real model on `evals/`; costs money        |

## Architecture

- `cli.py` runs the steps of `draft` (spec 001) in order, sets up `rewrites`
  (spec 003), and turns errors into exit codes.
- `facts.py`, `post.py`, `draft.py`, `checks.py`, `prompt.py` and `store.py` are
  plain Python and Pydantic. Only `model.py`, which asks for one answer, and
  `flow.py`, the graph of writing, checking and writing again, import LangChain or
  LangGraph (ADR-0001). `rewriter.py` says what a rewrite is asked with, and its rules.
- `backend.py` is the one connection to the approval service, for any kind of
  draft; the token stays in it. `context.py` checks what it answers.
- `rewrites.py` answers or declines every open rewrite, `state.py` remembers the
  declines that may not have arrived and locks out a second run, and
  `staffs_words.py` works out what staff's words let a rewrite state. `checks.py`
  holds the checks of both commands.
- `deadline.py` limits the wait for the blog and the model, retries included.
- `tests/conftest.py` replaces both with doubles and fails a test that connects.
- `evals/` calls a real model with invented posts and rewrites. Only a person
  runs it.

## Conventions

Read by the `sdlc` plugin's skills
([pedronastasi/dev-standards](https://github.com/pedronastasi/dev-standards)).
Keep the keys exactly as written; change only the values. A value of `none`
means the repository does not have that thing.

| Key               | Value                                                                                                         |
| ----------------- | ------------------------------------------------------------------------------------------------------------- |
| Specs             | `specs/`                                                                                                      |
| Constitution      | `specs/000-constitution.md`                                                                                   |
| ADRs              | `docs/adr/`                                                                                                   |
| ADR index         | `docs/adr/README.md`                                                                                          |
| Tests             | `tests/`                                                                                                      |
| Spec citation     | module docstring `specs/NNN-slug.md § Verification`; `(specs/NNN Vn)` in the test's docstring                 |
| Bootstrap         | `uv sync --locked`                                                                                            |
| Checks (CI order) | `uv run mypy && uv run ruff check && uv run ruff format --check && uv run pytest`                             |
| Checks env        | none                                                                                                          |
| Build             | `uv build`                                                                                                    |
| Screenshots       | none                                                                                                          |
| Private data      | Anything from a business that uses this project: its name, posts, prices, subscribers, addresses, keys        |
| Leak words        | Ask the user; none are stored on disk, and none may be written here                                           |
| Language          | English for everything in the repository; another language only in an example that shows the agent writing it |
| Worktrees         | `.claude/worktrees/`                                                                                          |
| Merge style       | merge commits                                                                                                 |
| Example spec      | none yet                                                                                                      |
| Example ADR       | none yet                                                                                                      |
| Example PR        | none yet                                                                                                      |
