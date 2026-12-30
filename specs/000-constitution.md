---
status: standing
---

# 000 — Constitution

Non-negotiable principles for this repository. Every spec, ADR and pull request
is checked against this document. Changing a principle requires an ADR that
supersedes the relevant clause.

## C1. No private data in version control

The name, posts, prices, subscribers, addresses and keys of any business that
uses this project never enter git history, including as test fixtures, examples
or commit messages. Every example is invented.

_Enforced by:_ CI secret scanning (gitleaks). Review for anything a scanner
cannot recognise as a secret.
_Rationale:_ this repository is public, and scrubbing history later is
unreliable; never committing is the only guarantee that holds.

## C2. It proposes and never sends

No code path sends an email, publishes a post or reads a list of subscribers,
and no setting turns that on. What the agent produces is a draft for a person.

_Enforced by:_ review.
_Rationale:_ the text comes from a model that can be wrong, and the posts it
reads may have been written by anyone. A person's review is the last control, so
nothing here may stand in for it.

## C3. Every external input is validated at the boundary

Posts, facts, configuration and the model's own output are parsed against a
schema before any other code touches them. Types come from the schema and are
not written twice.

_Enforced by:_ review; each boundary has a test with a malformed input.

## C4. Fail closed

When a check cannot be completed — facts that cannot be read, a model that does
not answer — no draft is produced, and the run says so.

_Enforced by:_ a test per failure path.

## C5. Tests assert against specs, not implementation

A behavioural test cites the spec clause it enforces. A test that breaks
because a spec changed is a finding, not a test to update mechanically.

_Enforced by:_ the spec-index check in CI: an `implemented` spec with no citing
test fails the build.

## C6. English in the repository

Code, comments, tests, commit messages, specs and ADRs are in English. Another
language appears only in an example that shows the agent writing in it.

_Enforced by:_ review, and the non-English check in `/sdlc:open-pr`.
