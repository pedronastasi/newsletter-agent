---
status: specified
constitution: [C1, C2, C3, C4]
adr: [0001]
---

# 004 — Staff's Requests Are Answered First

Defines how `newsletter-agent drafts` answers the emails staff ask for at the
backend: about a post, a course or a promotion. It needs spec 002, whose run,
limit of calls, second tries, declines and state file it extends, and spec 003.
Ideas of the agent's are in spec 005.

The reflexive approach writes about a course from what the backend sends: its
name, its prices and a note that may be empty. A model asked for eight
paragraphs about a name fills them with what such a course usually includes. No
check finds that, since it has no wrong figure in it. So a request is written
from a text the business published, and waits when that text cannot be read.

## Requests go before posts, the oldest first

A person is waiting for a request, and nobody for a post. Requests are therefore
done first, by the lowest `id`, whether new or waiting for a second try. They
share the 12 calls of spec 002: one may need 4, or 2 on its second try.

```jsonc
// Invented. The fields of the context this spec adds.
{
  "requests": [
    {
      "id": 7,
      "about": "course",
      "postUrl": null,
      "courseKey": "glazing",
      "note": "Say that places are few",
    },
  ],
  "retries": [
    {
      "source": { "kind": "request", "id": 6 },
      "reasons": ["unknown_offer"],
      "request": {
        "id": 6,
        "about": "promotion",
        "postUrl": null,
        "courseKey": null,
        "note": "20% off every course until Friday",
      },
    },
  ],
}
```

`requests` is required, and empty when there is none.

A request about a `post` has a `postUrl`, one about a `course` a `courseKey`, and
one about a `promotion` a `note` that is not blank. One without it breaks the
schema, and so does a retry of a request with no `request`, or with another `id`
inside.

The submission's source is `{ "kind": "request", "id": 7 }`. An accepted one is
`request 7` on standard output. A 404 `unknown_request` and the other answers
mean what spec 003 says.

## Each kind of request has its own source of facts

| `about`     | Written from                                                    | Language, unless the note asks for another |
| ----------- | --------------------------------------------------------------- | ------------------------------------------ |
| `post`      | The post at `postUrl`, also one from before `postsFrom`         | The post's                                 |
| `course`    | The pages of the course's products, as the next section says    | The pages'                                 |
| `promotion` | The note, with the names, prices and links of the courses alone | The note's                                 |

The post is read by its address, as spec 001 does, on the host of `--blog`. A `?`
or `#` part is taken off first, since staff copy addresses from wherever they
find them.

A promotion is not given pages to read. Its facts are what staff wrote, which the
backend requires for that reason, and choosing pages for them would be a guess.
When the email needs a fact that no message holds, the model leaves it out and
says so in `reason`, which staff read. That holds for every kind.

## A course is described by its own product pages

The agent reads each page in the course's `products` through the public REST API
of the store, `https://<host>/wp-json/wp/v2/product?slug=<slug>`, where the slug
is the last part of the `url`. The rules are those for a post read by its address
in spec 001: one result, whose `link` is that `url`, with no protection, no
redirect and no credentials, turned into plain text. Two products with one `url`
are read once.

The texts of a course go to the model together, each with its `modality` and
address, and count together against the 40,000 characters of spec 001. They are
not cut.

Reading the page as HTML was rejected: it holds the menu, the footer and the
other products, and the model cannot tell them from the course. A store that
closes that API, or is not WooCommerce, is not supported.

A page is material, as a post is: it may hold an old price or a discount that
ended, and the checks refuse both.

## A request that cannot be read waits, and costs nothing

| What is wrong                                                                                                                | What the agent does             |
| ---------------------------------------------------------------------------------------------------------------------------- | ------------------------------- |
| The address is not on the blog's host, or breaks another rule of spec 001 for one: not `https`, a user name, a port, no slug | Declines it, `invalid_address`  |
| No post at the address, or the blog does not answer                                                                          | It waits                        |
| The course is not in `courses`, or has no products: it is not on sale                                                        | It waits                        |
| A page of the course cannot be read: no result, another `link`, or no answer                                                 | It waits                        |
| The post or a page is protected                                                                                              | Declines it, `source_protected` |
| The post or a page has no text                                                                                               | Declines it, `source_empty`     |
| The texts are over the limit                                                                                                 | Declines it, `source_too_long`  |

When several are true, the first in the table counts. The address is checked
before anything is read, so a bad one never waits. A request with one page that
may come back and another that is protected does wait, since a decline is final.

"Waits" means that it is reported as not answered, the run goes on and ends with
code 1, and the next run tries again. The model is not called. Writing from the
pages that could be read was rejected: the email would leave out one way to take
the course without saying so (C4).

A request that waits is not declined: that would end it, and the course may be on
sale tomorrow. It keeps the code at 1 on purpose. Someone asked for that email,
and the backend has no way yet to tell them that it waits.

A blog that fails while a request is read does not stop the run, since a request
about a course or a promotion does not need it. The posts of spec 002 then find
out for themselves.

## A request the agent cannot write is declined, and staff read why

A request is also given up for the reasons spec 002 gives for a post that come
from the model or from a 400, with the same codes. The decline is that of spec
002 with the source of a request, `{ "kind": "request", "id": 7 }`, and so are
its answers and the exit codes. A 409 is a request that staff rejected, or that
is already closed. A 404 `unknown_request` is "anything else" there.

The state file holds it under `requests`, beside `posts`, as an `id` and one of
the seven reasons. It is removed once it is in neither `requests` nor `retries`
of the context. Until then it is declined again and never written, as spec 002
says. Staff read the reason, and ask again with a new request, which has another
id.

## The note is followed, and widens the checks

Signed-in staff wrote the note for the agent, so it is followed, as the
instructions of a rewrite are in spec 003. The first request to the model holds,
each in a message of its own:

1. The rules, and every course with its prices and links.
2. The post or the pages, marked as material. A promotion has no such message.
3. What staff ask: `about`, the `courseKey` or the `postUrl`, the note, the
   prices the note allows, and the reasons of an earlier refusal.

"Staff's words" in spec 003 are here the note alone, and what it says of them
holds: an offer, a price, a bare number or an address the note has may be in the
email.

| Reason            | What is accepted                                                                                                                   |
| ----------------- | ---------------------------------------------------------------------------------------------------------------------------------- |
| `unknown_product` | A key of `courses`                                                                                                                 |
| `unknown_price`   | The exact price of any product of a course the draft names, or a price in the note                                                 |
| `unknown_offer`   | A percentage or one of the `offerWords` that is in the note                                                                        |
| `unknown_link`    | On one of the `sites`: a product's page of a course the draft names, the `link` of the post asked about, or an address in the note |
| `missing_course`  | For a request about a course, `courseKeys` with the key asked for, alone or with others                                            |
| `link_in_text`    | Nothing                                                                                                                            |
| `markup`          | Nothing                                                                                                                            |

`missing_course` is new. Without it, a draft that promotes another course would
pass every check.

## Verification

Tests cite these items as `(specs/004 Vn)`. The model, the blog, the store and
the backend are doubles, and every text is invented and in English.

1. **V1** — A request of each kind and a new post give four submissions, the
   requests first by the lowest `id`, one in `retries` among them. Each has a
   `request` source and no field spec 003 does not name. Standard output has
   `request 6` and the like, and the code is 0.
2. **V2** — A context with no `requests`, a request of each kind without the
   field it needs, and a retry with no `request` or with another `id` inside,
   end with code 1 without calling the model.
3. **V3** — A post from before `postsFrom`, and one in `draftedPostIds`, are
   drafted when asked for. An address with `?` and `#` parts gives the same post,
   and the email links to the post's own `link`.
4. **V4** — A course with two products has both pages in the material, each with
   its modality, as plain text and apart from the rules and the note. Two
   products with one `url` are read once. A promotion reads no page and has no
   material.
5. **V5** — Each fault that waits calls the model for nothing, declines nothing,
   leaves the state file as it was, lets the next request through and ends with
   code 1, and the next run tries again. One unreadable page of two is such a
   fault, also when the other is protected.
6. **V6** — Each other fault of the table is declined with its own code, a
   `request` source and no call to the model, an `http` address, one with a user
   name and one with a port included. So are two refused drafts, a model that
   declines and a 400, after their calls. The code is 1 for the 400 and 0 for the
   rest. The request is under `requests` in the state file, with its reason, when
   the decline is sent, and leaves it once it is no longer open. Each answer to
   the decline does what spec 002 V16 says of a post.
7. **V7** — A state file with `posts` and no `requests` is read as one with no
   request given up. One with a request that has no reason, or an unknown one,
   ends with code 2 and no request to the backend.
8. **V8** — A percentage, an offer word, a price, a bare number and an address
   on one of the `sites` are accepted when the note has them, and refused when
   only the post or a page does. An address of another host in the note is
   refused.
9. **V9** — A request about a course whose draft leaves that key out is refused
   as `missing_course`. One that names it and another is accepted.
10. **V10** — A first 422 is answered in the same run with the refused text and
    the reasons, and a request found in `retries` is submitted once, as spec 002
    V9 says of a post. A request staff rejected in between is not written again.
11. **V11** — Requests and posts share the 12 calls: with three requests that
    take 4 each, no post is started.
12. **V12** — With marked words in the note, the pages and the drafts, neither
    output holds any of them, in a run of each outcome. The token is never sent
    to the store or the blog.

What this misses:

- **A claim the pages do not make.** The model is told to use only what it was
  given, and nothing proves that it did. The staff member who reads the draft
  does.
- **A page that is wrong.** The email repeats what the store says of a course.
- **A figure in the note for another purpose**, as in spec 003.
- **Two emails about one post.** When staff ask for a post the agent has not
  drafted yet, both drafts are written. Staff reject one.
- **How well a real model does it.** The evals gain three invented requests: a
  course with no note, a promotion with a percentage, and a course whose page
  holds instructions and an old price. They cost money and are run by hand.
