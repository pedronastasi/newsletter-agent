---
status: specified
constitution: [C1, C2, C3, C4]
adr: [0001]
---

# 005 — One Idea a Week Starts From a Course on Sale

Defines the email `newsletter-agent drafts` proposes without being asked, when
the backend says an idea is due. It needs spec 002 for the run, its limits and
its declines, and spec 004 for reading a course's pages. It leaves out how
often an idea is due, which the backend decides, and ideas about old posts: the
backend drafts those only when staff ask.

The reflexive approach asks a model for "an idea for a newsletter". With nothing
to draw on, it answers with advice on the trade that nobody at the business
wrote or checked. An idea here is an angle on a course the business sells, and
every sentence of it has a page to come from.

These numbers were chosen, not measured. Change them once there is experience:

| Limit                                    | Value          |
| ---------------------------------------- | -------------- |
| Calls to the model for one idea, at most | 5              |
| Ideas tried in one run                   | 1              |
| Length of the angle                      | 300 characters |

## An idea comes last, when the backend says one is due

```jsonc
// Invented. The fields of the context this spec adds.
{
  "ideaDue": true,
  "recentSubjects": ["Glaze at home", "Your first kiln"],
  "retries": [{ "source": { "kind": "idea" }, "reasons": ["unknown_price"] }],
}
```

`ideaDue`, true or false, and `recentSubjects`, a list of texts that may be
empty, are required. There is an idea to write when `ideaDue` is true, or when
`retries` has one of kind `idea`. Both at once break the schema, since each has
its own limit of calls, and so do two ideas in `retries`. As in spec 002, a
broken rule ends the run with code 1 before the model is called. The source of
the submission is `{ "kind": "idea" }`, and an accepted one is `idea` on
standard output.

It goes after every request and post, and only when 5 of the 12 calls are left,
or 3 for one in `retries`. Otherwise it is left for the next run, as spec 002
says. It is left too when a request or a post before it did not fit, even if the
idea would: nothing jumps ahead. Nobody waits for an idea.

A run tries one idea at the most. Once one from an earlier week is closed, the
context may say that this week's is due: the next run writes that one.

What went wrong with the requests and posts does not hold it back. One that was
given up, or that waits, is finished for this run. A blog that fails ends the
posts alone, and an idea does not need it, so it is written. The run still ends
with code 1. A backend that fails ends the run, the idea included.

To an idea, the backend may also answer 409 `idea_not_due`. It means what
`already_drafted` does: the idea is dropped, with code 0.

## The model picks a course before it writes

One call picks, and the next ones write. Giving the model every page of every
course at once was rejected: the request would grow with the catalogue, and a
price of one course could end up beside another.

Before the first call, the agent reads the pages of every course that has
products, under the rules of spec 004. A course whose pages cannot be read, or
are over the limit, is not offered. Reading them afterwards would be cheaper for
the store, but a page that fails would then waste a paid call on every run.

| Courses                              | What happens                                                 |
| ------------------------------------ | ------------------------------------------------------------ |
| At least one can be offered          | The model is asked to pick                                   |
| None has products                    | No call and no failure: a line on standard error, and code 0 |
| Some have, but none could be offered | No call: the idea is reported as not written, and code 1     |

The model gets the rules, the `key`, name and prices of each course offered, and
the `recentSubjects`. It answers `{ courseKey, angle }`: one of those keys, and
what the email would be about, in 1 to 300 characters. Any other answer gives the
idea up, as `checks_refused`. It is not asked again, so that an idea never takes
more than 5 calls.

Then it writes, up to 4 times as spec 002 says. Each first request holds, in
messages of their own:

1. The rules, and the course picked, alone, with its prices and links.
2. Its pages, marked as material.
3. The angle, the `recentSubjects`, and the reasons of an earlier refusal.

The model is told to leave out whatever part of the angle the pages do not
support, and to write in the language of the pages. The angle and the
`recentSubjects` are material as well: following them is never a reason to break
a rule.

After a first 422 the same course and angle are written again. An idea found in
`retries` at the start is picked anew, since nothing of it was kept, and is
submitted once. The course is taken from the context read before each
submission; if it is no longer on sale there, the idea is left for the next run
with code 1.

## No idea repeats a recent subject

`recentSubjects` has the subjects of the last emails that staff approved,
scheduled, sent or rejected. The model is told, both when it picks and when it
writes, not to propose the same topic again. Telling it is not a check, so the
agent makes one.

The checks are those of spec 002, with the links of the course picked and no
post, and with two more reasons:

| Reason             | Refused when                                                        |
| ------------------ | ------------------------------------------------------------------- |
| `missing_course`   | `courseKeys` is anything but the one course picked                  |
| `repeated_subject` | The `subject` is one of `recentSubjects`, capitals and spaces aside |

"Spaces aside" means that those at the ends do not count, and several in a row
are one. Posts and requests have no such check: a new post is a new topic, and
staff may want to say a thing twice.

Asking a second model whether the topic is the same was rejected. It costs a
call for every idea and can be wrong, and staff see the subject at once.

## An idea given up is declined, and uses up its week

An idea is given up for the reasons of spec 002 that come from the model or from
a 400, and for a pick that cannot be used. It is declined as spec 002 says, with
the source `{ "kind": "idea" }`:

| `reason`             | The agent gave up because                                            |
| -------------------- | -------------------------------------------------------------------- |
| `model_declined`     | The model declined to pick or to write                               |
| `checks_refused`     | The pick cannot be used, or both drafts of a submission were refused |
| `submission_invalid` | The backend answered 400 to the submission                           |

Staff read the reason, and the backend offers no other for its week. The agent
therefore counts no days and never decides by itself when to try again. The exit
codes are those of spec 002. A 409, `already_drafted` or `idea_not_due`, drops
the idea with code 0: it is already closed.

**A decline of an idea is never repeated.** A post has an id, so declining it
twice is harmless. An idea has none. If the first decline arrived and its answer
was lost, a second one could close the idea of a new week, which the agent never
tried. The state file therefore holds nothing about ideas.

After a decline that fails or has no answer, the idea is reported as not declined
and the run ends with code 1. The next run goes by the context alone. If it
offers no idea, there is nothing left to decline. If it offers one, that idea is picked and
written anew, and declined only if it is given up too.

That costs up to 5 calls in each run for as long as declines fail. Keeping a mark
in the state file, and writing no idea until the context stops offering one, was
rejected: it saves those calls, but after a decline that never arrived there
would be no more ideas until a person cleared the mark.

A model that fails or does not answer in time declines nothing, as before, and
the next run tries again.

## Verification

Tests cite these items as `(specs/005 Vn)`. The model, the store and the backend
are doubles, and every text is invented and in English.

1. **V1** — With `ideaDue`, a request and a new post, the idea is submitted last,
   with the source `{ "kind": "idea" }` and no field spec 003 does not name.
   `idea` is on standard output and the code is 0. With `ideaDue` false and none
   in `retries`, no page is read and the model is not called.
2. **V2** — The pick is offered only courses with products and readable pages.
   Its request holds the `recentSubjects` and no page. The writing request holds
   the course picked and its pages, and nothing of another course.
3. **V3** — With no course on sale the model is not called and the code is 0.
   With courses on sale and no page readable it is not called, nothing is
   declined, and the code is 1.
4. **V4** — A pick of an unknown course, of one not offered, with an empty angle
   or one of 301 characters is declined as `checks_refused` after one call. So
   are two refused drafts, after theirs. A model that declines to pick or to
   write is `model_declined`, and a 400 `submission_invalid`. Each decline has the
   source `{ "kind": "idea" }` and no other field than `reason`. The code is 1 for
   the 400 and 0 for the rest.
5. **V5** — A subject equal to a recent one is refused as `repeated_subject`,
   also with other capitals and spaces. One that differs by a word is accepted.
   A draft that names no course, another or two is refused as `missing_course`.
6. **V6** — A percentage, a price only the page has and a link to another course
   are refused.
7. **V7** — With 4 calls left the idea is not started and is reported as left,
   with code 0. With 3, one in `retries` is, when nothing before it was left.
   With 3 and a new post left for lack of calls, it is left too. After a blog
   that fails, a due idea is submitted and the code is 1. An idea never takes
   more than 5 calls.
8. **V8** — After a first 422 the same course and angle are written again in the
   same run, without another pick. An idea found in `retries` is picked, written
   with its reasons and submitted once. A second 422, in either case, is not
   followed by another submission.
9. **V9** — A 409 `idea_not_due` drops the idea with code 0, in answer to a
   submission or to a decline. The same code in answer to the submission of a
   post or a request ends the run with code 1, and in answer to its decline it
   is a decline that failed.
10. **V10** — After a decline with no answer, and after one that answers 503, the
    code is 1, the decline was sent once and the state file is unchanged. If the
    next context offers no idea, that run sends no decline and calls no model. If
    it offers one, that run picks anew before it sends anything about the idea. A
    good draft is then submitted with no decline.
11. **V11** — A course withdrawn between the pick and the second submission
    leaves the idea for the next run, with code 1 and nothing declined.
12. **V12** — With marked words in the pages, the angle, the recent subjects and
    the drafts, neither output holds any of them, in a run of each outcome.
13. **V13** — A context with no `ideaDue` or no `recentSubjects`, with either of
    another type, with `ideaDue` true beside an idea in `retries`, or with two
    ideas there ends with code 1 without calling the model.
14. **V14** — An idea in `retries` is declined, and the next context of the same
    run says that another is due. It is not started, and the next run writes it.

What this misses:

- **The same topic in other words.** Only an equal subject is refused. Staff
  catch the rest.
- **A topic still in review.** `recentSubjects` leaves out drafts that staff have
  not decided on, so an idea may repeat a post's.
- **An idea that changes while it is written.** Staff may reject the one waiting
  for a second try, or a week may end, while the model works. The decline, like a
  submission, then counts for the idea that is due by then.
- **Variety.** Nothing makes the model take turns between courses. A business
  with one course on sale gets every idea about it.
- **How good an idea is.** The evals gain one, with two invented courses and a
  recent subject about one of them. It costs money and is run by hand.
