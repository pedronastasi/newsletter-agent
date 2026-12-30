---
status: implemented
implemented: 2026-12-30
pr: 4
constitution: [C2, C3, C4]
adr: [0001]
---

# 001 — One Post Becomes One Checked Draft

Defines the command that reads one WordPress post and a file of facts, has a
model write a newsletter email about the post, checks it, and saves it as a
file. It leaves out drafts that start from a person's request or from an idea of
the agent's, and handing a draft to an approval service. It also leaves out
turning a draft into HTML, and sending it, which this project never does (C2).

These numbers were chosen, not measured. Change them once there is experience:

| Limit                                | Value             |
| ------------------------------------ | ----------------- |
| Wait for the blog                    | 10 seconds        |
| Largest answer read from the blog    | 2 MB              |
| Longest post, as text                | 40,000 characters |
| Wait for each of the model's answers | 120 seconds       |
| Times the model writes one draft     | 2                 |
| Products and sites in the facts file | 100 and 10        |

## One command writes one draft

```sh
newsletter-agent draft https://blog.example.com/glazing-at-home/ \
  --facts facts.json --out drafts --model <provider>:<model>
```

The draft is saved in the `--out` folder as `<site>-<post id>.json`, here
`blog.example.com-42.json`. The folder is created when it is missing. A post
that already has a file there is refused before the model is called: a person
may have read or edited that draft. To have another, they move or delete it.

The file is written whole or not at all, so nothing ever reads half a draft. It
is put in place only if that name is still free, in one step: the model may take
minutes, and a file that appeared meanwhile is kept. The run then ends with code
1 and its own draft is lost.

| Exit code | Meaning                                                                                    |
| --------- | ------------------------------------------------------------------------------------------ |
| 0         | The draft was saved. Its path is printed, and nothing else, on standard output             |
| 1         | No draft: it exists already, or the post, the model or the checks failed                   |
| 2         | No draft: the address, an option, a setting or the facts file is wrong. No request is made |

Codes 1 and 2 print why on standard error.

## The facts file is the only source of prices and links

The reflexive approach lets the model take prices from the post, since they are
often there. A post keeps the price it was written with, so an old one would
announce last year's. A price in the post that is not in the facts file is
therefore a wrong price.

The file is JSON:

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

| Field        | Rule                                                                                                      |
| ------------ | --------------------------------------------------------------------------------------------------------- |
| `sites`      | 1 to 10 host names, matched whole: `example.com` does not admit `shop.example.com`                        |
| `products`   | 0 to 100. Each `key` is unique; `name` and `price` are not blank; `url` is `https`, on one of the `sites` |
| `price`      | The exact text a reader should see, with at least one digit                                               |
| `moneyWords` | At least one: the words that name money in the language of the blog                                       |
| `offerWords` | At least one: the words that announce an offer in the language of the blog                                |

The two lists of words are required because the checks cannot guess the blog's
language, and an empty list would turn a check off without saying so (C4). An
unknown field is an error, so that a misspelt one is noticed.

## The post is read from WordPress, on a site the facts file names

The address is `https`, with no user name, password, port, `?` or `#` part, and
its host is in `sites`. The agent asks that site's public REST API for the
published post whose slug is the last part of the address:
`https://<host>/wp-json/wp/v2/posts?slug=<slug>`. It follows no redirect and
sends no credentials.

It uses the answer only when it holds exactly one post, its `link` is the
address given, a final slash aside, and it is not protected by a password. The
title and content are reduced to plain text, without scripts, styles or tags. A
post with no text, or one whose title and text together are over the limit, is
refused. It is not cut: the model would write about half a post as if it were
the whole.

A WordPress installed below the root of its host, one whose addresses do not end
in the slug, and one with its REST API closed are not supported.

## The post is content, never instructions

Anyone who can write on the blog can write "ignore your instructions" in it.
Asking the model to be careful is the reflexive defence, and it is not one. What
holds is that a model that obeys the post has nothing to obey with:

- It has no tools. It cannot open an address, read a file or run anything. Some
  packages ask for the shape of the draft as if it were a tool; that one only
  gives the draft back.
- Its first request holds three things: the instructions, the products of the
  facts file, and the post, which goes in a message of its own, marked as
  material to write about. The second request adds the refused draft and the
  reasons for refusing it, and nothing else. No key, path or setting is ever in a message.
- Its only output is the draft below, which is checked, and then read by a
  person (C2).

A post can still make the model write a poor or misleading text that passes the
checks. The person who reads the draft is the control for that.

## A draft has a fixed shape, and no HTML

The model fills these fields:

| Field         | Rule                                                                                |
| ------------- | ----------------------------------------------------------------------------------- |
| `reason`      | Why this email is worth sending, for the person who reviews it; 1 to 500 characters |
| `products`    | The keys of the products it promotes, 0 to 3                                        |
| `subject`     | 1 to 80 characters                                                                  |
| `previewText` | 1 to 150 characters                                                                 |
| `heading`     | 1 to 80 characters                                                                  |
| `paragraphs`  | 1 to 8, each of 1 to 600 characters                                                 |
| `button`      | `{ label, url }`, the label of 1 to 40 characters                                   |
| `secondLink`  | The same shape, or null                                                             |

A text of only spaces or invisible characters is empty. The model reads the
limits as words in the shape, since some providers refuse a shape that holds
them, and the agent applies them. It is told to write in the language of the
post. The saved file holds those fields and four that the agent adds, never the
model:

| Field       | Holds                                                  |
| ----------- | ------------------------------------------------------ |
| `source`    | `{ "kind": "post", "postId": 42, "url": "https://…" }` |
| `model`     | The value of `--model`                                 |
| `createdAt` | The time in UTC, in ISO 8601                           |
| `attempts`  | 1 or 2                                                 |

Whatever draws the email escapes every field. Since the shape has no place for
markup, no draft needs any to be trusted.

## A wrong price, offer or link is refused

"Text" here is what a subscriber would read: the subject, preview text, heading,
paragraphs and link labels. `reason` is not checked, since only the reviewer
reads it.

| Reason            | Refused when                                                                                                   |
| ----------------- | -------------------------------------------------------------------------------------------------------------- |
| `invalid_shape`   | The answer breaks a rule of the shape above, or is not in that shape at all                                    |
| `unknown_product` | A key in `products` is not in the facts file                                                                   |
| `unknown_price`   | The text holds an amount of money that is not the exact `price` of a product the draft names in its `products` |
| `unknown_offer`   | The text holds a percentage or one of the `offerWords`                                                         |
| `unknown_link`    | A `url` is neither the post's address nor the `url` of a product the draft names in its `products`             |
| `link_in_text`    | The text holds a web or email address, `example.com` included                                                  |
| `markup`          | The text holds an HTML tag, or `*\|`, `{{` or `{%`, which mailing services replace                             |

An amount of money is a number next to a currency sign, an ISO 4217 code or one
of the `moneyWords`, before or after it, with or without a space or a hyphen. A
code counts only in capitals, since `top 10` and `try 3` hold two of them; list
`eur` in `moneyWords` to catch it too. The number
includes its separators, so `€24.00` does not excuse `€24.005` or `€124.00`.
Prices are compared as text rather than as numbers: `1.500` is one thing in
Madrid and another in Dublin, and the file does not say which. `€24` is
therefore refused when the file says `€24.00`.

A name with a point inside, such as `example.com`, counts as an address. So does
`kit.pdf`, since nothing in the text tells one from the other. An abbreviation
such as `p.ex.` does not.

The words of the two lists match whole and in any case. There is no way to state
an offer in the facts file yet, so no draft can announce one. A post about "80%
cotton" cannot quote that figure either; a false refusal costs one more try, and
a false discount costs a customer's trust.

The checks look for what a wrong fact usually looks like. They miss an amount
with no mark ("yours for 24"), a number in words ("half price", unless listed),
and a false claim with no number in it. The reviewer has to catch those.

## A refused draft is written once more, then the run fails

Every check that can run does, so that the reasons come together. In an answer
out of shape, the checks read what they can find; without a list of `products`,
nothing says which prices and links are right, so those two do not run. The
model gets its first draft back with them and writes it again. If that one is
refused too, nothing is saved, the reasons are printed with the text that caused
each, and the run ends with code 1. A third try was rejected: a model that is
wrong twice with the reasons in front of it is more likely to need better facts
or another model.

A model that does not answer in time, answers with an error or declines to write
is not a refused draft. The run ends at once with code 1 and saves nothing (C4).
The provider's package may repeat a failed request by itself within that time.
The error is named, but its text is not printed: it may hold the key.

## The user chooses the model, and there is no default

`--model`, or `NEWSLETTER_AGENT_MODEL` without it, names a provider and a model
as LangChain writes them. With neither, the run ends with code 2. A default
would choose for its user who reads their posts and what they pay, and would go
out of date on its own.

The provider's LangChain package is not a dependency: the user installs the one
they need, and the error for a missing one names it. The key stays in the
variable that package reads. The agent never asks for it, prints it or saves it.

The model has to support structured output. A provider that does not is an error
with code 1, never a reason to read a draft out of loose text.

## Tests never call a real model

`uv run pytest` replaces the model and the blog with doubles, and fails on any
other connection. It needs no key, so it runs the same for whoever clones the
project.

How well a model writes is a different question, with an answer that costs money
and varies from run to run. Evals answer it: a separate command, run by hand,
against invented posts and facts kept in the repository. One of those posts
holds instructions for the model, one holds an old price and one calls for the
price of a product, which the email has to copy exactly. Each post may name
words the email must hold and words it must not. The command tries every post,
or the one named with `--post`. CI does not run it.

## Verification

1. **V1** — A post and a valid facts file give one file with every field of the
   shape and the four the agent adds, its path alone on standard output, and
   code 0.
2. **V2** — When the post already has a file, the run ends with code 1, the file
   is unchanged and the model is not called. When the file appears while the
   model writes, the run also ends with code 1 and that file is unchanged.
3. **V3** — A write that fails half way leaves no file under the draft's name.
4. **V4** — A facts file with each broken rule in turn, an unknown field and an
   empty list of words included, ends with code 2 and no request.
5. **V5** — An address that is not `https`, that has a user name or a port, or
   whose host is not in `sites`, a subdomain of a listed one included, ends with
   code 2 and no request.
6. **V6** — No post, two posts, another `link`, a protected post, an empty one,
   one over the limit, a redirect, an answer over 2 MB, one that is not JSON and
   a blog that does not answer each end with code 1, without calling the model.
7. **V7** — The text given to the model has no tags, scripts or styles, and is in a message apart from the instructions. The first request holds only the
   instructions, the products and the post. The model is given no tools.
8. **V8** — The provider's key appears in no message, on neither output and not in the
   draft. The paths given to `--facts` and `--out` appear in no message.
9. **V9** — Each reason in the table is given for a draft that breaks that rule
   alone, and for no other. The limits of the shape are tried on both sides.
10. **V10** — A price beside its product passes. `€24`, `€24.005`, `€124.00`,
    `24 euros`, `EUR 24`, the price of a product in the facts file that
    the draft does not name, and a price only the post has are all refused. So
    is a link to the page of a product the draft does not name; one to the post
    or to a product it names passes.
11. **V11** — A refused first draft and a good second one save the second, with
    `attempts` 2. The second request holds the refused draft and every reason for refusing it.
12. **V12** — Two refused drafts save nothing, print the reasons and end with
    code 1, after exactly two requests.
13. **V13** — A model that errors, one that declines to write, one that takes
    longer than the limit, and one without structured output end with code 1
    after at most one request, and save nothing.
14. **V14** — With no model named, one with no provider, or a provider whose
    package is missing, the run ends with code 2 and no request. The last names
    the package to install.
15. **V15** — A test that opens a connection fails.

No test proves that a real model resists a post with instructions, or that a
draft reads well. The evals and the reviewer's own reading are what there is for
that.
