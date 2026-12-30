# newsletter-agent

An agent that reads a blog post and a file of facts, writes a newsletter email
about it, and checks the draft against those facts. It only proposes: a person
decides what is sent, and something else sends it.

It is written in Python, with LangChain and LangGraph
([why](docs/adr/0001-langchain-and-langgraph-over-a-smaller-library.md)). How it
behaves, and what its checks miss, is in
[spec 001](specs/001-one-post-becomes-one-checked-draft.md).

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

## What leaves your computer

The post, the products and the drafts go to the provider you choose.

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
`old-price` or `price`.

## Licence

[MIT](LICENSE)
