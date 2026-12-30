# newsletter-agent

An agent that reads a blog post and a file of facts, writes a newsletter email
about it, and checks the draft against those facts. It only proposes: a person
decides what is sent, and something else sends it.

**Nothing is built yet.** The rules it will follow are in the
[constitution](specs/000-constitution.md), and its first command is specified in
[spec 001](specs/001-one-post-becomes-one-checked-draft.md).

It will be written in Python, with LangChain and LangGraph
([why](docs/adr/0001-langchain-and-langgraph-over-a-smaller-library.md)).

## Licence

[MIT](LICENSE)
