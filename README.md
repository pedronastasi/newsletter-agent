# newsletter-agent

An agent that reads a blog post and a file of facts, writes a newsletter email
about it, and checks the draft against those facts. It can also answer the
changes that staff ask for in an approval service. It only proposes: a person
decides what is sent, and something else sends it.

It is written in Python, with LangChain and LangGraph
([why](docs/adr/0001-langchain-and-langgraph-over-a-smaller-library.md)). How it
behaves, and what its checks miss, is in
[spec 001](specs/001-one-post-becomes-one-checked-draft.md) and, for the changes,
[spec 003](specs/003-staffs-rewrite-requests-are-answered.md).

## How it works

`draft` writes one email about one post, and ends:

```mermaid
flowchart TD
    start([newsletter-agent draft]) --> inputs{"Are the address, the facts<br/>and the model right?"}
    inputs -- no --> wrong([Code 2: no request was made])
    inputs -- yes --> read["Read the post from<br/>the blog's REST API"]
    read --> write["<b>Write</b>: the model answers<br/>in a fixed shape"]
    write --> check{"<b>Check</b>: does it pass the rules on<br/>prices, offers and links?"}
    check -- "no, first draft:<br/>send back the reasons" --> write
    check -- "no, second draft" --> refused([Code 1: nothing is saved])
    check -- yes --> save["Save the draft as JSON"]
    save --> person([A person reads it and decides])
```

The model writes, and ordinary code checks: no model judges the draft. **Write**
and **Check** are a LangGraph graph, which asks for a second draft once and then
stops. LangChain is what lets you choose the provider. A post is only material
to write about: the model has no tools, and whatever a post tells it to do, its
draft is refused if it has an offer, a price that is not in the facts, or a link
that is neither there nor the post's own. A misleading sentence can still pass,
and the person who reads the draft is there to catch it.

`rewrites` uses the same graph to answer what staff ask for at the backend, until
nothing is left:

```mermaid
flowchart TD
    start([newsletter-agent rewrites]) --> context["Read the open requests and<br/>today's prices from the backend"]
    context --> left{"Is one left?"}
    left -- no --> done([The run ends])
    left -- "yes, the oldest" --> known{"Did an earlier run<br/>give it up?"}
    known -- yes --> decline["Decline it, so staff get<br/>their draft back"]
    known -- no --> write["<b>Write</b> and <b>Check</b>,<br/>twice at most"]
    write -- "refused twice, or<br/>the model declines" --> decline
    write -- "passed" --> submit["Submit it to the backend,<br/>which checks it too"]
    submit -- "accepted: staff<br/>review it later" --> context
    submit -- "refused the first time:<br/>write it again with the reasons" --> write
    submit -- "its shape is not accepted" --> decline
    decline --> context
```

The backend is read again before every submission is written, also after a first
refusal: a price may have changed, and a request that staff took back is
dropped.

The charts leave out the other failures. In `rewrites`, when the model fails, or
the backend refuses a request twice, the run reports it and goes on to the next
one. When the backend does not answer a submission, the run ends, and the next
one starts from what the backend says then.

## Install

You need [uv](https://docs.astral.sh/uv/) and the LangChain package of the
provider whose model you will use, such as `langchain-openai` or
`langchain-anthropic`. No provider is included.

```sh
uv tool install git+https://github.com/pedronastasi/newsletter-agent --with langchain-openai
```

Put the provider's key in the variable its package reads, such as
`OPENAI_API_KEY`. The agent never prints it or saves it.

## Write the facts

The facts file is the only source of prices and links. A price that is in the
post and not here is refused, since a post keeps the price it was written with.

```json
{
  "sites": ["blog.example.com", "shop.example.com"],
  "products": [
    {
      "key": "glazing-kit",
      "name": "Glazing Kit",
      "price": "€24.00",
      "url": "https://shop.example.com/glazing-kit/"
    }
  ],
  "moneyWords": ["euro", "euros"],
  "offerWords": ["discount", "free", "instalments", "sale"]
}
```

- `sites`: the blog and the shop, each host written whole.
- `price`: the exact text a reader should see.
- `moneyWords` and `offerWords`: the words for money and for offers in the
  language of your blog. A draft with one of the `offerWords`, or with a
  percentage, is refused.

## Run

The blog must be a WordPress with its REST API open.

```sh
newsletter-agent draft https://blog.example.com/glazing-at-home/ \
  --facts facts.json --out drafts --model <provider>:<model>
```

`NEWSLETTER_AGENT_MODEL` can name the model instead of `--model`. There is no
default. The command prints the path of the draft, here
`drafts/blog.example.com-42.json`, and never replaces one that exists.

| Exit code | Meaning                                                                   |
| --------- | ------------------------------------------------------------------------- |
| 0         | The draft was saved                                                       |
| 1         | No draft: one exists, or the post, the model or the checks failed         |
| 2         | No draft: the address, an option, the model's name or the facts are wrong |

Read the draft before you use it. The checks look for wrong prices, offers and
links; they cannot tell whether a sentence is true.

## Answer the rewrites staff ask for

This needs an approval service, the backend, where staff review drafts and ask
for changes in their own words. What it must answer is in
[spec 003](specs/003-staffs-rewrite-requests-are-answered.md). The command
answers every open request and ends, so run it with a timer, on Linux or macOS:

```sh
export NEWSLETTER_AGENT_TOKEN=…  # at least 32 characters; there is no option for it
newsletter-agent rewrites --backend https://api.example.com \
  --facts rewrite-facts.json --state rewrites.json --model <provider>:<model>
```

`NEWSLETTER_AGENT_BACKEND` can hold the address instead of `--backend`. The facts
file has no `products`, since the prices come from the backend, and says how to
write a price for a reader:

```json
{
  "sites": ["blog.example.com", "shop.example.com"],
  "moneyWords": ["euro", "euros"],
  "offerWords": ["discount", "free", "instalments", "sale"],
  "priceFormat": {
    "before": "€",
    "after": "",
    "thousands": ",",
    "decimal": "."
  }
}
```

A rewrite may state a price, an offer or a link on your `sites` that staff wrote
in their request. An accepted one goes back to staff, who approve it or not.

The agent declines a request it cannot write, so staff get their draft back as it
was, see why, and can ask in other words. The `--state` file is created on the
first run. It holds the requests whose decline may not have arrived: the next run
declines them again, and does not pay the model for the same failure. If the
command calls a file from an older version wrong, delete it.

| Exit code | Meaning                                                                                       |
| --------- | --------------------------------------------------------------------------------------------- |
| 0         | Nothing is left to answer, or another run is using the state file                             |
| 1         | A request was neither answered nor declined, or the backend failed or refused a draft's shape |
| 2         | An option, the token, the facts or the state file is wrong; nothing was sent                  |

Standard output has the id of each accepted rewrite, and standard error a line
for each of the others. Neither holds any of the email or of staff's words.

## What leaves your computer

The post, the products and the drafts go to the provider you choose. So do the
text, the courses and staff's words of a rewrite, whose draft also goes to the
backend.

**LangSmith's variables send them to LangSmith too.** LangChain does this by
itself when `LANGSMITH_TRACING` (or the older `LANGCHAIN_TRACING_V2`) is `true`
in the environment. If you use LangSmith for another project, unset it here:

```sh
env -u LANGSMITH_TRACING -u LANGCHAIN_TRACING_V2 newsletter-agent draft …
```

## Develop

```sh
uv sync --locked
uv run mypy && uv run ruff check && uv run ruff format --check && uv run pytest
```

The tests use doubles, need no key and fail on any real connection. The evals
call a real model with the invented posts in `evals/`, cost money, and run only
by hand:

```sh
uv run --with langchain-openai python -m evals --model <provider>:<model>
```

To pay for one post only, add `--post` with `ordinary`, `instructions`,
`old-price` or `price`. `--rewrites` tries the four invented rewrites instead, and
`--rewrite` one of them: `shorter`, `offer`, `instructions` or `missing-fact`.

## Licence

[MIT](LICENSE)
