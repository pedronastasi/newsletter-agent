# ADR-0001 — LangChain and LangGraph over a smaller library

**Status:** accepted · **Date:** 2026-12-30

## Context

The agent has to ask a model for a draft in a fixed shape, check it, ask once
more when the check refuses it, and work with whichever provider its user pays
for. Written by hand, that is a loop of two calls and a parser for each
provider.

The reflexive choice for a flow this small is Pydantic AI, or a provider's own
SDK. The case for both is good. Pydantic AI returns validated Pydantic objects
and retries on a failed check with very little code, and fits a strictly typed
project well. A provider's SDK is the smallest dependency of all, and gives its
newest features first. The SDK was rejected because it ties the agent to one
provider. Pydantic AI was rejected for reasons outside the code: LangChain and
LangGraph are more widely used in the industry, the author has worked with
them, and this project is also a public example of that work. Neither reason
was measured, and neither says that the flow needs them.

## Decision

LangChain talks to the model, and LangGraph runs the flow: write, check, and
write again or stop. Nothing else in the project depends on either one: the
facts, the post and the checks are plain Python and Pydantic.

## Consequences

- Any provider with a LangChain package works, and changing it is a setting.
- The retry is an edge in a graph, so a later step, such as a second kind of
  source, is a node rather than a rewrite of the loop.
- Cost: more machinery than two calls and a check need. A reader has to know
  what a graph and its state are to follow a flow that would fit in a function.
- Cost: more packages to install and keep updated, from projects that change
  often.
- Cost: LangChain sends its runs to LangSmith when LangSmith's own environment
  variables are set. Whoever runs the agent has to know that.
- Revisit if an update of either breaks the agent more than once in six months,
  or if the flow is still these three steps when the agent has all its sources.
  Since the checks do not import them, only the model call and the graph would
  be rewritten.
