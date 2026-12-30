# CLAUDE.md

## Project overview

An agent that reads a blog post and a file of facts, writes a newsletter email
and checks it against those facts. It proposes and never sends. Python, with
LangChain and LangGraph. Nothing is built yet. This repository is public and
holds invented examples only.

## Commands

| Command                      | Purpose                                          |
| ---------------------------- | ------------------------------------------------ |
| `uv sync --locked`           | Install the project and its tools from `uv.lock` |
| `uv run mypy`                | Type check `src/` and `tests/`, strict           |
| `uv run ruff check`          | Lint                                             |
| `uv run ruff format --check` | Formatting; `uv run ruff format` applies         |
| `uv run pytest`              | Tests                                            |
| `uv build`                   | Build the package into `dist/`                   |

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
