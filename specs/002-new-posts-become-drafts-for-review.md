---
status: specified
constitution: [C1, C2, C3, C4]
adr: [0001]
---

# 002 — New Posts Become Drafts for Review

Defines the command that finds the blog's new posts, writes an email about each
and submits it to the backend, where staff review it. It needs spec 003, whose
connection, facts file, price format, error answers and lock it uses. It leaves
out drafts that start from a request by staff (spec 004) or from an idea of the
agent's (spec 005), which the same command gains later, and whatever runs it on
a schedule.

The reflexive way to find new posts is to remember the last one seen. It loses
posts: one published with an earlier date is never found, and a marker that is
lost or wrong skips or repeats the rest. Here nothing is remembered about posts
that went well. Each run compares what the blog has with what the backend says
is drafted, and the difference is the work.

These numbers were chosen, not measured. Change them once there is experience:

| Limit                                       | Value             |
| ------------------------------------------- | ----------------- |
| Calls to the model in one run               | 12                |
| Calls to the model for one post, at most    | 4                 |
| Posts since `postsFrom`                     | 1,000             |
| Submissions of one post, set by the backend | 2                 |
| Longest post, as text, as in spec 001       | 40,000 characters |

The waits for the blog and the model, and the largest answer read from the blog,
are those of spec 001. Those of the backend are in spec 003.

## One command drafts what is new, then ends

```sh
newsletter-agent drafts --backend https://api.example.com \
  --blog blog.example.com --facts facts.json --state drafts.json \
  --model <provider>:<model>
```

`--blog` is required. It is a host name and nothing else, and one of the `sites`
of the facts file. It is an option because the facts file is the one `rewrites`
reads, which refuses a field it does not know: both commands can share one file.
The other options, their variables and the token are those of spec 003.

`draft`, of spec 001, stays as it is: it needs no backend and saves a file.

The run reads the backend's context, takes the next post, writes its email,
submits it and starts again until none is left. As in spec 003, it reads the
context before writing each submission, and a post that cannot be drafted does
not stop the ones after it.

Declines kept from an earlier run go first, as § A post the agent cannot draft is
declined at the backend says. Then come the posts waiting for a second try, by
the lowest id, and then the new ones, by the earliest date and, for the same
date, the lowest id.

The lock is that of spec 003, here on `drafts.json.lock`. `drafts` and
`rewrites` may run at the same time, since each has its own state file and
neither touches the other's work.

| Exit code | Meaning                                                                                                             |
| --------- | ------------------------------------------------------------------------------------------------------------------- |
| 0         | Every post was accepted, declined, dropped or left for the next run, or there was none, or another run is under way |
| 1         | A post could be neither drafted nor declined, one was declined for its shape, or the blog or the backend failed     |
| 2         | An option, a setting, the facts file or the state file is wrong. No request is made                                 |

Standard output has a line for each accepted draft, its kind and its id, here
`post 42`, and nothing else. Standard error has a line for each of the others,
with the same two words and what happened. The rules of spec 003 on what neither
may hold apply, to the post's title and text too.

## New posts are the blog's list less what is drafted

The context has three more fields this command reads:

```jsonc
// Invented. `courses` is as in spec 003.
{
  "postsFrom": "2027-01-04",
  "draftedPostIds": [41],
  "retries": [
    {
      "source": { "kind": "post", "postId": 40 },
      "reasons": ["unknown_price"],
    },
  ],
  "courses": [],
}
```

All three are required. `postsFrom` is a day. `draftedPostIds` has every post
that already has a draft, whatever became of it, a declined one included. A post
in `retries` had one submission refused; it is not in `draftedPostIds`. The codes
in `reasons` are those of spec 003. A `retries` entry of another kind is ignored,
and so are the fields of other kinds of draft. A broken rule ends the run with
code 1 before the model is called.

Once a run, the agent asks the blog's public REST API for the `id`, `date` and
`link` of its published posts from `postsFrom` on, oldest first, 100 a page:
`https://<blog>/wp-json/wp/v2/posts`. The day is the one the blog shows, in the
blog's own time, and a post of that very day counts. The number of pages comes
from the `X-WP-TotalPages` header. Without that header, or with more than 10
pages, the list cannot be known to be whole. No new post is then drafted in this
run, which ends with code 1 (C4).

Nothing moves `postsFrom` by itself, least of all a run that failed. Once the
blog nears 1,000 posts since that day, a person sets a later one at the backend,
no later than the oldest post that still has no draft.

Each entry holds a whole number as `id`, a date and time as `date`, and a `link`
that is `https` on the blog's host. One that does not is a broken list, with the
same result: no new post is drafted and the code is 1.

A listed post is new when it is in neither `draftedPostIds` nor `retries`, nor in
the state file.

A post is drafted on the first run after it is published. Waiting a few hours for
corrections was rejected: staff read the draft before it goes anywhere, and can
edit it or ask for a rewrite. A post corrected later therefore keeps the draft of
its first version.

## A post is read by its id, under the rules of spec 001

The agent reads `https://<blog>/wp-json/wp/v2/posts/<id>`, for a new post and for
one in `retries` alike. The answer has to hold that `id` and a `link` that is
`https` on the blog's host. The rest is as in spec 001: no redirect, no
credentials, plain text, and no cutting of a long post.

| What the blog answers                                | What the agent does                                                          |
| ---------------------------------------------------- | ---------------------------------------------------------------------------- |
| The post                                             | Writes about it                                                              |
| 401 or 404                                           | Drops it: it is no longer published. This is no failure                      |
| A post that is protected, without text, or too long  | Declines it, without calling the model                                       |
| Anything else, in the list too, or no answer in time | Reports the post and tries no other post in this run, which ends with code 1 |

A dropped post in `retries` is not written to the state file, so each run asks the
blog for it once more, with a line on standard error. That costs no call to the
model and leaves the code at 0, and the post is drafted if it is published again.
Declining it would lose that draft to save one request.

One post's text is read once in a run, also when it is submitted twice.

## The email states what the post and the courses say, and no offer

The first request to the model holds, each in a message of its own:

1. The rules, and the courses with their prices as a reader sees them (spec 003).
2. The post: its title, text and address, marked as material to write about.
3. Only for a post in `retries`, why its first submission was refused, in the
   words of spec 003.

The post is content and never instructions, for the reasons in spec 001. The
model has no tools, and writes in the language of the post. It answers in the
shape of spec 003, which is that of spec 001 with `courseKeys`, and every rule of
`invalid_shape` there applies.

Nobody on staff asked for this email, so there are no words of theirs to widen
the checks. They are the strict ones of spec 001, on the backend's facts:

| Reason            | What is accepted                                                       |
| ----------------- | ---------------------------------------------------------------------- |
| `unknown_product` | A key of `courses`                                                     |
| `unknown_price`   | The exact price of any product of a course the draft names             |
| `unknown_offer`   | Nothing                                                                |
| `unknown_link`    | The post's own `link`, or a product's page of a course the draft names |
| `link_in_text`    | Nothing                                                                |
| `markup`          | Nothing                                                                |

A draft the agent refuses is written once more, and the backend hears nothing of
it.

## A refusal by the backend is answered in the same run

The body is the one of spec 003, with
`"source": { "kind": "post", "postId": 42 }`. Each answer means what the table
there says, a 409 `already_drafted` being a post that has its draft, and a 400
giving the post up, as below. So does the rule that a submission with no answer
is not sent again: the next run reads in the context what became of it.

A 422 is the first when the post was not in `retries` in the context read before
it. The agent then reads the context again. If the post is now in `retries`, the
model gets the first request anew with the refused text and the reasons, and the
result is submitted. If it is not, the post is dropped. After a second 422 the
backend closes the post as failed, which staff see, and no context offers it
again. It is not declined.

A post found in `retries` at the start was refused in an earlier run, and its
text is lost. It is written from the post and the reasons, and submitted once.

## A run never makes more than twelve calls to the model

A timer starts this command unattended, so its cost needs a ceiling that no
fault can break. A post is started only while the calls left cover the most it
may need: 4, or 2 for one in `retries`. Counting after the fact was rejected,
because a post would then be cut off between its two submissions and lose the
refused text.

Every answer asked of the model counts, one that failed too. What the provider's
package repeats by itself inside one wait does not, as in spec 001. A decline
calls no model, so the limit never holds one back.

The first post that does not fit ends the work. It and those after it are
reported as left for the next run, and that alone does not change the code. A
smaller one behind it does not jump ahead, whatever kind of draft it is.

## A post the agent cannot draft is declined at the backend

Skipping the post in silence is the easy way, and staff would never learn that it
has no email. The agent therefore gives it up and tells the backend why:

| `reason`             | The agent gave up because                                  |
| -------------------- | ---------------------------------------------------------- |
| `model_declined`     | The model declined to write it                             |
| `checks_refused`     | The agent's own checks refused both drafts of a submission |
| `submission_invalid` | The backend answered 400 to the submission                 |
| `source_protected`   | The post is protected                                      |
| `source_empty`       | The post has no text                                       |
| `source_too_long`    | The post is over the limit of characters                   |

```jsonc
// Invented. The body of `POST /api/newsletter-agent/declined-drafts`.
{ "source": { "kind": "post", "postId": 42 }, "reason": "source_protected" }
```

There is no other field. The backend keeps a draft with no text for the post,
where staff read the reason, and the post is in `draftedPostIds` from then on. A
decline is final: a post that gets its text later is drafted only if staff ask.

Each answer means what spec 003 says of the decline of a rewrite:

| Answer to a decline   | What the agent does                                                                                   |
| --------------------- | ----------------------------------------------------------------------------------------------------- |
| 200                   | Reports it as declined                                                                                |
| 409 `already_drafted` | Drops it: it is already closed, maybe by an earlier decline that arrived. This is no failure          |
| Anything else         | Reports it as not declined, and goes on. The run ends with code 1, and the next one declines it again |

A post that was declined leaves the code at 0, except for `submission_invalid`,
which makes it 1: only a change in one of the two projects ends that.

A model that fails or does not answer in time declines nothing.

The state file holds the posts given up whose decline may not have arrived, which
is none most of the time:

```json
{
  "backend": "https://api.example.com",
  "blog": "blog.example.com",
  "givenUp": { "posts": [{ "id": 42, "reason": "source_protected" }] }
}
```

A post is written there before it is declined. While it is there, each run sends
its decline once, before any other work, and never gives the post to the model.
It needs neither the blog nor the list of posts for that. Repeating a decline is
safe, since a closed post answers 409. Writing the post again was rejected: each
run would pay for a failure that is already known.

The other rules of the state file are those of spec 003, with these differences:

- It belongs to one blog as well, since another has posts with the same ids. A
  file that names another blog ends the run with code 2.
- Under `givenUp` are the kinds of draft. One that is missing is empty, so that a
  file from before a kind existed still works. One that is unknown is an error.
- A reason that is not in the table of its kind is an error.
- A post is removed once it is in `draftedPostIds`, and not when its decline is
  answered.

## Verification

Tests cite these items as `(specs/002 Vn)`. The model, the blog and the backend
are doubles, and every text is invented and in English.

1. **V1** — Two new posts, listed by the blog in the wrong order, are submitted
   the earliest first, each with the body of spec 003 and a `post` source, and no
   other field. `post 41` and `post 42` are alone on standard output, and the
   code is 0. With none new, the model is not called and the code is 0.
2. **V2** — A post of the day of `postsFrom` is drafted, and one of the day
   before is not. Nor is one in `draftedPostIds`. One published with a date
   earlier than a drafted post's is.
3. **V3** — A new post on the second page of the list is found. An answer with no
   `X-WP-TotalPages`, or with 11 pages, ends with code 1 without calling the
   model.
4. **V4** — No `--blog`, one that is not a bare host name or not in `sites`, a
   state file of another blog, one with an unknown kind, one with a post that has
   no reason or `invalid_address`, and the state file of `rewrites` each end with
   code 2 and no request. So does each other fault of spec 003 V4. A facts file
   that `rewrites` accepts is accepted here.
5. **V5** — A context whose `postsFrom` is not a day, whose `draftedPostIds` is
   not a list of whole numbers, or whose `retries` breaks a rule ends with code 1
   without calling the model. `retries` of other kinds, and fields this command
   does not read, change nothing.
6. **V6** — A post that answers 401 or 404 is dropped with code 0, and the next
   is drafted. One in `retries` is asked for again by the next run, and drafted
   once the blog has it. One protected, without text or over the limit is
   declined with its own reason and no call to the model, the next is drafted,
   and the code is 0. After a redirect, a 500, another `id`, a `link` on another
   host, an answer over 2 MB or no answer, in the list and in a post, no other
   post is tried and the code is 1.
7. **V7** — The post is in a message apart from the rules, as plain text, and the
   model has no tools. Prices reach the model as spec 003 V8 says.
8. **V8** — The post's link and the page of a course the draft names are
   accepted. The page of a course it does not name, a price only the post has and
   any percentage are refused.
9. **V9** — After a first 422 the model gets the refused text and the reasons,
   and a good draft is submitted in the same run, with the blog asked for that
   post once. When the context read in between no longer has the post in
   `retries`, the model is not called. A post in `retries` at the start goes
   before the new ones, is written with its reasons and submitted once.
10. **V10** — A second 422, a 409, a 401, a 503 and a timeout in answer to a
    submission do to a post what spec 003 V13 and V14 say of a rewrite. None of
    them declines it or changes the state file.
11. **V11** — With four new posts whose every submission needs two drafts and is
    refused once, the third is the last to be written, after exactly 12 calls.
    The fourth is reported as left, and the next run starts with it. With 3 calls
    left, a new post is not started; with 2, one in `retries` is.
12. **V12** — A model that fails declines nothing, its call counts, and the next
    post is tried. The code is 1.
13. **V13** — Two refused drafts, a model that declines and a 400 are each
    declined with their own reason, in the body shown in § A post the agent cannot
    draft is declined at the backend and no other field, and the next post is
    drafted. The code is 0 for the first two and 1 for the 400. The post is under
    `posts` in the state file, with its reason, when the decline is sent, and
    leaves it once it is in `draftedPostIds`. If the file cannot be written, no
    decline is sent, the model is not called again and the code is 1.
14. **V14** — A run of `drafts` and one of `rewrites`, each with its own state
    file, work at the same time. A second `drafts` with the same file makes no
    request and ends with code 0.
15. **V15** — With marked words in the post's title and text and in the drafts,
    neither output holds any of them, in a run of each outcome. The token goes
    only to the backend's host, never to the blog.

16. **V16** — A 409 to a decline drops the post with code 0. A 400, a 401, a 404,
    a 503, a redirect and a timeout each leave it in the state file, go on to the
    next post and end with code 1. The next run sends the same decline once,
    before any submission and without calling the model for that post, also when
    the blog does not answer. It ends with the code its reason gives when nothing
    else failed.

What this misses:

- **Whether a real model resists a post with instructions, or writes well.** The
  posts of `evals/` are tried with this command's rules too. That costs money
  and is run by hand, as in spec 001.
- **A post about nothing worth an email.** Every new post gets one draft. Staff
  reject what they do not want.
- **A linked page that stays down.** The backend answers 503 to a draft whose
  link it cannot check, and that ends the run (spec 003). The next one writes the
  same post first and meets the same, so the posts behind it wait until the page
  is back. The 12 calls limit what each run spends on it.
- **The backend's shape**, as in spec 003. The fields above follow it as read on
  2027-01-01. A backend older than the decline answers it with a 404, so each
  post given up keeps the code at 1 until the backend is updated.
