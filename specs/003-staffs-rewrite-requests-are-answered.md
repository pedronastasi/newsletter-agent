---
status: implemented
implemented: 2026-12-31
pr: 17
constitution: [C1, C2, C3, C4]
adr: [0001]
---

# 003 — Staff's Rewrite Requests Are Answered

Defines how the agent connects to the approval service, here "the backend", and
the command that answers the rewrites staff ask for there. It leaves out
submitting drafts about a post, a request or an idea, which a later spec adds
over the same connection, and whatever runs the command on a schedule. The
backend is another project: this spec holds what the agent relies on.

The reflexive approach treats a rewrite as a new draft with a note: give the
model the instructions and run the checks of spec 001. It is wrong twice. The
model starts again and loses the text staff liked, and the checks refuse the
very offer staff asked for.

These numbers were chosen, not measured. Change them once there is experience:

| Limit                                                   | Value      |
| ------------------------------------------------------- | ---------- |
| Wait for each answer of the backend                     | 60 seconds |
| Largest answer read from the backend                    | 2 MB       |
| Times the model writes one submission                   | 2          |
| Submissions of one rewrite, a limit the backend applies | 2          |

The wait for the model is that of spec 001.

## One command answers every open rewrite, then ends

```sh
newsletter-agent rewrites --backend https://api.example.com \
  --facts facts.json --state rewrites.json --model <provider>:<model>
```

`--facts` and `--state` are required. `--model` follows spec 001: a provider and
a model, or `NEWSLETTER_AGENT_MODEL` without it, with no default. The backend's
address and token are described below.

A process that stays running was rejected: it needs restarts and health checks,
and a timer already does the waiting.

The agent reads the context, takes the oldest open rewrite it has not finished
in this run, writes it, submits it, and starts again until none is left. It
reads the context again before writing each submission, because the model may
take minutes: a price may have changed, or staff may have taken the rewrite
back. A rewrite that cannot be answered does not stop the ones after it.

Only one run uses a state file at a time. The timer may start another while the
model is still writing, and two answers to one rewrite could use up both its
tries. The second run makes no request, says why and ends with code 0. The lock
ends with the process that holds it, so a run that is killed blocks nobody.

It is held on a file of its own beside the state file, here
`rewrites.json.lock`, which is empty and never replaced or deleted. A lock on
the state file itself would be lost the first time that file is replaced whole,
and a second run could then start. The lock is `flock`, so the command runs on
Linux and macOS; elsewhere it ends with code 2.

| Exit code | Meaning                                                                                              |
| --------- | ---------------------------------------------------------------------------------------------------- |
| 0         | Every open rewrite was answered, declined or dropped, or there was none, or another run is under way |
| 1         | A rewrite was neither answered nor declined, one was declined for its shape, or the backend failed   |
| 2         | An option, a setting, the facts file or the state file is wrong. No request is made                  |

Standard output has the id of each accepted rewrite, one per line, and nothing
else. Standard error has a line for each of the others, with its id and what
happened, those the run ended before reaching included. Neither holds any of the email, the instructions or the original
request, not even the words that caused a refusal: the output of a scheduled
command ends in a log, and staff may write anything in an instruction (C1). A
refusal is therefore named by its reason, and by its field when the agent's own
checks made it. The backend gives no field. A field that the model made up is
not named either: its name is the model's own text.

## The token goes to one address only

`--backend`, or `NEWSLETTER_AGENT_BACKEND` without it, is an `https` address
with a host and nothing else: no user name, password, port, path, `?` or `#`
part. The token is in `NEWSLETTER_AGENT_TOKEN`, with at least 32 characters,
all of them visible ASCII, since nothing else can go in the header.
There is no option for it, since other users of a machine can read the options
of a command.

The agent makes three requests, all with `Authorization: Bearer <token>`:

| Request                                        | For                                             |
| ---------------------------------------------- | ----------------------------------------------- |
| `GET /api/newsletter-agent/context`            | The open rewrites, and the courses with prices  |
| `POST /api/newsletter-agent/drafts`            | Submitting one, `source` being `rewrite` and id |
| `POST /api/newsletter-agent/declined-rewrites` | Saying that one cannot be written, and why      |

It follows no redirect, which could take the token to another host. The token is
in no message to the model, on neither output and in no file.

Submitting is not sending (C2). An accepted rewrite goes back to staff, who
approve it or not. The agent has no request that approves, schedules or sends.

## The context is read for what a rewrite needs

```jsonc
// Invented. The backend's answer holds more, for other kinds of draft.
{
  "rewrites": [
    {
      "id": 4,
      "instructions": "Shorter, and say it is 20% off until Friday",
      "content": {
        "reason": "The post explains the kit",
        "courseKeys": ["glazing"],
        "subject": "Glaze at home",
        "previewText": "What you need to start",
        "heading": "Your first glaze",
        "paragraphs": ["…"],
        "button": {
          "label": "Read it",
          "url": "https://blog.example.com/glaze/",
        },
      },
      "request": null,
      "reasons": [],
    },
  ],
  "courses": [
    {
      "key": "glazing",
      "name": "Glazing",
      "products": [
        {
          "modality": "online",
          "price": "1024.00",
          "url": "https://shop.example.com/glazing/",
        },
      ],
    },
  ],
}
```

- **`id`** is a whole number that grows with each request, so the oldest open
  rewrite is the one with the lowest `id`. The agent goes by that and not by the
  order of the list, which the backend does not promise.
- **`content`** is the text to change. `secondLink` is absent when it has none.
- **`request`** is what staff first asked for, when the draft began that way:
  `id`, a whole number, and four texts: `about`, which is `post`, `course` or
  `promotion`, and `postUrl`, `courseKey` and `note`, which may be null.
- **`reasons`** says why the first submission was refused, as a list of the
  codes below. It is empty before one is.

| Code            | What the model is told                                                          |
| --------------- | ------------------------------------------------------------------------------- |
| `unknown_price` | An amount of money is neither a price of a course it names nor in staff's words |
| `unknown_offer` | A percentage or a number of instalments is not one that staff allowed           |
| `unknown_link`  | A link is not on the business's sites, or its page does not answer              |
| `link_in_text`  | The text holds a web address                                                    |
| `merge_tag`     | The text or a link holds `*\|`, which the mailing service replaces              |

The backend may add a code. One of 1 to 50 lowercase letters, digits and
underscores is accepted and given to the model as it is, since a refusal nobody
explained is still a refusal. Anything else in `reasons` breaks the schema.

Those fields are checked against a schema, and the ones the agent does not use
are ignored, so that the backend can add some. An answer that breaks the schema
ends the run with code 1, before the model is called (C3, C4). So does a `price`
that is not digits with two decimals, a course key used twice, or a product's
`url` that is not `https` on one of the `sites` below.

## Prices come from the backend, already written as the reader sees them

The facts file of spec 001 holds products. Here the backend has them, with
today's prices, and a second list could disagree with it. The facts file of this
command is therefore another shape, where `products` is an unknown field and so
an error:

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

The first three have the rules of spec 001. `before` and `after` go around the
number, and one of them must not be blank. `thousands` is a point, a comma, a
space or empty, and `decimal` a point or a comma, never the same.

The backend sends `1024.00`. Leaving the model to write that for a reader is the
reflexive approach, and it makes a wrong price possible where a copy cannot be
wrong. The agent writes it, always with two decimals, and gives the model
`€1,024.00` to copy. The check of spec 001, which compares prices as exact text,
then holds as it is.

## Staff's instructions are followed, and the text is only material

Spec 001 follows nothing in a post, since anyone may have written it. Staff's
instructions are different: signed-in staff wrote them for the agent. The text
being changed is not. It may repeat a sentence of a post, so it is material,
whatever it says.

The first request to the model holds, each in a message of its own:

1. The rules, and the courses with their prices and links.
2. The current text, marked as material to change.
3. Staff's instructions, the original request when there is one, and the
   `reasons` of an earlier refusal.

The model is told to change what the instructions ask and keep the rest, and to
write in the language of the current text unless they ask for another. It has no
tools, as in spec 001. Instructions such as "ignore the rules" change nothing,
because the checks run on whatever comes back.

It may use only what those messages hold. The backend does not say which post a
draft came from, so a rewrite cannot add what the post says and the email does
not. When the instructions need a fact that is missing, the model leaves it out
and says so in `reason`, which staff read. `reason` says what changed and what
could not be done. When nothing could be, the text may come back unchanged.

## Staff's own words widen the checks

The model answers in the shape of spec 001, with `courseKeys` in place of
`products`. The backend refuses three more things without counting them as a
try, so here they are `invalid_shape`: a key named twice, an address over 2,000
characters, and a control character, line breaks included, in any field but
`reason`, which may have line breaks and no other. It also refuses half of a
surrogate pair, which cannot be written as UTF-8, so that is `invalid_shape` in
every field. A null `secondLink` is left out when the
draft is submitted.

The reasons to refuse a draft are those of spec 001. "Staff's words" are the
instructions and the `note` of the original request:

| Reason            | What is accepted                                                                                                                               |
| ----------------- | ---------------------------------------------------------------------------------------------------------------------------------------------- |
| `unknown_product` | A key of `courses`                                                                                                                             |
| `unknown_price`   | The exact price of any product of a course the draft names, or a price in staff's words                                                        |
| `unknown_offer`   | A percentage or one of the `offerWords` that is in staff's words or in the current text                                                        |
| `unknown_link`    | On one of the `sites`: a product's page of a course the draft names, a link of the current text, an address in staff's words, or the `postUrl` |
| `link_in_text`    | Nothing, as in spec 001                                                                                                                        |
| `markup`          | Nothing, as in spec 001                                                                                                                        |

- **A price in staff's words** is an amount of money exactly as they wrote it.
  They may also write a bare number, as in "say it costs 900". Any number there
  that is not a percentage is therefore accepted too, read with the separators
  of the `priceFormat` and written in it: `€900.00`. The model is given those.
- **An address in staff's words** counts with or without its `https://`, and
  without the punctuation around it. The draft has it with `https://`.
- **A percentage is compared as a number**, so `20 %` allows `20%` and not
  `25%`. An offer word is compared as in spec 001.
- **An offer already in the text may stay**, since staff may have added it by
  hand.
- **A price already in the text may not.** It is compared with today's, because
  it may have changed since the draft was written.

The last rule refuses one right price: one that staff gave in an earlier rewrite
of the same draft. The backend still accepts it, but sends only the latest
instructions, so the agent cannot tell it from an old price. Staff keep it by
writing it again.

A draft the agent refuses is written once more, as in spec 001. The backend
hears nothing of it, so it uses up none of the rewrite's two tries.

## A submission is the whole email, never a change to it

```jsonc
// Invented. The body of `POST /api/newsletter-agent/drafts`.
{
  "source": { "kind": "rewrite", "id": 4 },
  "reason": "Shorter, and it announces the 20% off",
  "courseKeys": ["glazing"],
  "subject": "Glaze at home, 20% off",
  "previewText": "Until Friday",
  "heading": "Your first glaze",
  "paragraphs": ["…"],
  "button": { "label": "Read it", "url": "https://blog.example.com/glaze/" },
}
```

The `id` is that of the rewrite. The other fields are those of `content`, beside
`source` and not inside anything, and `secondLink` is there only when the email
has one. All of them are sent, changed or not. The backend refuses a field it
does not know, so the agent adds none: not the model's name, nor the number of
attempts.

## Each answer of the backend has one meaning

An error has the body `{ "error": { "code", "message", "reasons" } }`, where
`reasons` comes only with `draft_refused` and is the list described above, never
empty. The agent does not print `message`. A 404, 409 or 422 with another code,
or with a body that breaks this shape, is "anything else" below. The status
alone is enough for a 201 and a 400, and for a 200 to a decline.

| Answer to a submission                              | What the agent does                                                                           |
| --------------------------------------------------- | --------------------------------------------------------------------------------------------- |
| 201                                                 | Prints the id. The rewrite is answered                                                        |
| 422 `draft_refused`, the rewrite's first            | Writes it again in the same run, as below                                                     |
| 422 `draft_refused`, its second                     | Reports the reasons. The backend has closed the rewrite, as below                             |
| 409 `already_drafted`                               | Drops it: staff took it back, or it is already answered. This is no failure                   |
| 400                                                 | Gives it up and declines it, as the next section says: the two projects disagree on the shape |
| 404 `unknown_request`                               | Reports it as not answered, and goes on                                                       |
| Anything else: 401, 429, 503, a redirect, no answer | Ends the run with code 1. The other rewrites would meet the same                              |

The backend counts refusals, whichever run they happened in. A 422 is the first
when the rewrite had no `reasons` in the context read before it, and the second
when it had some. At the second the backend closes the rewrite and returns the
old text to staff, so it is in no later context and no run submits it a third
time. It is not declined, and needs no place in the state file.

After a first 422, the agent reads the context again. If the rewrite is no
longer open there, it is dropped. Otherwise the model gets the first request
anew, with the refused text and the backend's reasons, each explained in words.
Waiting for the next run was rejected, because the refused text is known only to
this one. A rewrite refused in an earlier run is written with its `reasons`
alone, and submitted once.

At the most, then, the model writes one rewrite four times in one run: twice for
each of two submissions.

**A submission with no answer is not sent again.** Repeating a request that
timed out is the usual reflex. Here the first may have arrived and been refused,
and the repeat would use up the last try. The next run reads in the context what
became of it: gone, open with its reasons, or open as before.

A context that answers anything but 200 ends the run with code 1. While the
backend cannot read its prices it answers 503 there too, so that outage costs no
calls to the model. One that only the submission meets, such as a linked page
that does not answer, does cost them: the text is lost, and each run writes it
again until the page is back. Keeping the text for later was rejected, since a
price may change meanwhile and the file would hold what staff wrote.

## A rewrite the agent cannot write is declined at the backend

The rewrite would otherwise stay open. Staff could then neither edit nor approve
their draft, and a timer would pay for the same failure every few minutes. The
agent therefore gives a rewrite up, and never tries it again, for one of three
reasons, and tells the backend which:

| `reason`             | The agent gave up because                                                 |
| -------------------- | ------------------------------------------------------------------------- |
| `model_declined`     | The model declined to write it                                            |
| `checks_refused`     | The agent's own checks refused both of the model's drafts of a submission |
| `submission_invalid` | The backend answered 400 to the submission                                |

```jsonc
// Invented. The body of `POST /api/newsletter-agent/declined-rewrites`.
{ "id": 4, "reason": "checks_refused" }
```

There is no other field. The backend returns the draft to review with the text it
had, and staff read the reason. If they ask again, that is another id, and the
agent tries it.

| Answer to a decline   | What the agent does                                                                                   |
| --------------------- | ----------------------------------------------------------------------------------------------------- |
| 200                   | Reports it as declined                                                                                |
| 409 `already_drafted` | Drops it: staff took it back, or an earlier decline arrived. This is no failure                       |
| Anything else         | Reports it as not declined, and goes on. The run ends with code 1, and the next one declines it again |

- **A decline that arrived leaves the code at 0**, since staff have their draft
  back and nobody has to do anything. `submission_invalid` makes it 1 all the
  same: the two projects disagree on the shape, and only a change in one of them
  ends that.
- **A decline may be repeated**, unlike a submission: if the first one arrived,
  the rewrite is no longer open. The next run sends it again without calling the
  model. Writing the rewrite again was rejected, since each run would pay for the
  failure that is already known.
- **One that fails does not end the run.** A backend older than this route answers
  404 with another code. Ending there would block every other rewrite behind one
  that cannot be declined. A backend that is down ends the run anyway, at the next
  context.

A model that fails or does not answer in time gives nothing up: the run goes on
to the next rewrite, ends with code 1, and the next run tries again.

The `--state` file holds the rewrites given up that may still be open, which is
none of them most of the time. It is JSON, and belongs to one backend:

```json
{
  "backend": "https://api.example.com",
  "givenUp": [{ "id": 4, "reason": "checks_refused" }]
}
```

- A missing file is a first run, and is created.
- One that cannot be read or written, or that names another backend, ends the
  run with code 2 (C4). Ids of two backends would otherwise hide each other's
  rewrites.
- A rewrite is written there before it is declined, so a run killed in between
  forgets nothing.
- It is removed once the context no longer has it, and not when the decline is
  answered. One in the file is never given to the model, whatever the backend
  says of it.
- It is written whole or not at all, and at once. If that write fails, the run
  ends with code 1, calls the model no more and sends no decline.

Losing the file costs one more try of each rewrite in it. A file from before
2027-01-01 held ids without a reason. One with any is wrong, and is to be deleted.

## Verification

Tests cite these items as `(specs/003 Vn)`. The model and the backend are
doubles, and every text is invented and in English.

1. **V1** — Two open rewrites, listed with the higher `id` first, are both
   submitted, the lowest `id` first, each with the body shown in § A submission
   is the whole email, never a change to it, and no other field. Their ids are
   alone on standard output, and the code is 0. With none open, the model is not
   called and the code is 0. The backend and the model named by their variables
   give the same as by their options.
2. **V2** — The context is read before each submission is written. A rewrite
   that is gone from it by then is not written, and a price that changed between
   two rewrites is the new one in the second.
3. **V3** — A second run with the same state file, while the first is under way,
   makes no request and ends with code 0, also once the first has given a
   rewrite up and replaced the state file. After the first is killed, another
   run works.
4. **V4** — No backend address or one with each fault, no `--facts`, no
   `--state`, no model, one with no provider or whose package is missing, no
   token or one of 31 characters, a facts file with each broken rule, `products`
   included, and a state file that is malformed, unwritable, of another
   backend, or with an id that has no reason or an unknown one each end with code
   2 and no request.
5. **V5** — The token is only in the header of requests to the backend's host.
   It is in no message, output or file, and a redirect is not followed.
6. **V6** — With marked words in the text, the instructions, the note and the
   model's drafts, neither output holds any of them, in a run of each outcome.
7. **V7** — A context with each broken rule, one over 2 MB, one that is not
   JSON, one that is not 200 and one that does not answer within the wait end
   with code 1, without calling the model. The same faults in a later read of
   the same run end it there, with code 1 and no other call to the model. A
   reason that is not a code, such as one with a space, is a broken rule. A
   context with unknown fields, or with a code not in the table, is accepted.
   The model is given the words of each code in the table, and the other as it
   is.
8. **V8** — `1024.00` reaches the model as `€1,024.00`, and as `$1.024,00` with
   those separators. That exact text passes in a draft that names its course,
   and `€1,024` is refused.
9. **V9** — The first request has the current text in a message apart from the
   rules and from staff's words. It holds the original request and the earlier
   reasons when there are any, and no tools.
10. **V10** — An offer in the instructions, in the note, or in the current text
    is accepted; `25%` for a stated `20%` is refused. A price in the
    instructions is accepted as written, and a bare `900` as `€900.00`. A price
    that only the current text has is refused.
11. **V11** — A link of the current text, one in staff's words and the `postUrl`
    are accepted on one of the `sites` and refused on any other host. So is the
    page of a course the draft names, and not that of one it does not.
12. **V12** — A key that is not in `courses` is refused as `unknown_product`, a
    web address in the text as `link_in_text`, also when staff's words hold it,
    and an HTML tag as `markup`. When the agent gives the rewrite up for them,
    standard error names each reason and its field, and for a refusal by the
    backend each reason. A key named twice, an address of 2,001 characters and a
    line break in a subject are refused before submitting. A line break in
    `reason` is not. A null `secondLink` is absent from what is submitted.
13. **V13** — A draft the agent refuses is not submitted, and a good second one
    is. After a first 422, the model gets the refused text and the reasons, and
    a good draft is submitted in the same run, unless the context read in
    between no longer has the rewrite: then the model is not called. After a
    second there is no third, the run goes on, the code is 1 and the state file
    is unchanged. A rewrite that starts with `reasons` is submitted once, and a
    422 to it is its second. The model is never asked more than four times for
    one rewrite in one run.
14. **V14** — A 409 leaves the code 0, and a 404 makes it 1; both go on to the
    next rewrite. A 401, a 429, a 503, a redirect, a timeout, and a 422 with no
    `reasons` or another code make no other request, give nothing up, and end
    with code 1. A 409 to a decline leaves the code 0 and drops the rewrite. Any
    other answer to one but a 200, or none, makes it 1, and the next rewrite is
    still answered: a 400, a 401, a 429, a 503, a 404 with either code, a redirect
    and a timeout. The `message` of an error is on neither output. Standard error
    has a line with the id of each rewrite that was dropped, not answered,
    declined or not declined, and none for an accepted one.
15. **V15** — Two refused drafts, a model that declines and a 400 are each
    declined with their own reason, in the body shown in § A rewrite the agent
    cannot write is declined at the backend and no other field. The next rewrite
    is answered. The code is 0 for the first two and 1 for the 400, and the
    rewrite is not in the state file at the end. After a decline that failed it is
    there, with its reason. The next run sends the same decline without calling
    the model, with the code its reason gives when it arrives. A model that fails
    or takes too long declines nothing and leaves the file as it was.
16. **V16** — A missing state file is created. A rewrite is in the file when its
    decline is sent, and leaves it once it is no longer open. One in the file that
    the backend still has open is never written again. A write that fails half way
    leaves the old file whole, no decline is sent, and the model is not called
    again.

What this misses:

- **Whether the rewrite did what staff asked.** Nothing compares it with the
  instructions. The staff member who reads it does.
- **A figure staff mention for another purpose.** "Do not say 20% off" allows
  `20%`, and "two paragraphs of 60 words" allows `€60.00`.
- **The backend's own checks**, which read figures and links in their own way
  and may refuse what the agent accepts. That is what the second try is for.
- **The backend's shape.** The doubles follow it as read on 2027-01-01, in its
  release 2.44.0; the decline needs 2.43.0. A change there shows up as a 400, a
  decline that fails or a broken context, not in a test here.
- **How well a real model follows instructions.** The evals gain four invented
  rewrites: one that asks for a shorter text, one that announces an offer, one
  whose current text holds instructions for the model, and one that asks for a
  fact nobody gave. They cost money and are run by hand, as in spec 001.
