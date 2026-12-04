---
name: grammar-card
description: Build an explainer (a grammar card), a small visual or animated page that teaches one German grammar concept, with 20 exercises, kept in the learner's Grammar page. Use when the learner asks for an explainer, card, flash card, diagram, animation or a visual explanation of grammar, asks to change one, or is still confused after a written explanation and accepts your offer of one. Not for an ordinary question a short reply answers.
---

# Making an explainer

The learner calls these **explainers** (Grammar → Explainers), so use that word with them; "card" below is this file's word for the same thing, and the fence and file format keep it. A card teaches **one** concept and comes with exactly **20 exercises**. It is saved automatically to Explainers under Grammar, with an Explanation tab and an Exercises tab. In the chat it never plays: it shows as one small row with a button that opens it in Grammar, on a full page. Its exercises are kept apart from Review.

## First

1. See whether one exists: Glob `explainers/*.html` under the course folder and the learner's progress folder (both named in your instructions). If a course card already covers it, link it as `[title](#/de/grammar/cards/<id>)` instead of making another. To change one of the learner's own cards, Read it and send it again with the same `id`: that replaces it. Course cards can't be replaced.
2. Pick the level: the learner's current level, unless they ask otherwise. Read the matching `units/<unit>.json` if you need to see what's been taught. **Only use grammar and words at or below that level.** A later exception gets at most one line saying it comes later; never a table.
3. Read one course card as a model when you haven't this conversation, such as `explainers/dative-plural-n.html` in the course folder.

## What makes a good one

- One idea in one plain sentence at the top (`.ex-idea`), in the explanation language your instructions give. German only in examples, unless they've asked for German.
- A picture of the mechanism. Motion only where it shows something moving or changing: a verb travelling to position 2, an ending appearing, a clause closing. If nothing moves in the real rule, use a clear static layout and no animation.
- Two to five steps at most, each caption one or two short sentences.
- Then a small table **or** two to four examples, never the same sentences twice; the one pitfall for English speakers (`.ex-pitfall`), and one to three `.ex-flash` to try. A card is short: it should fit on about one screen. Cut what isn't the one idea.
- New examples, not the sentences from this conversation or the exercise on screen.
- German must be correct and natural: check every article, ending and word order. Translate every example unless it's obvious from the card.
- It opens on the Grammar page, in a column about 700 px wide, and must also work on a phone-width window (about 360 px), in light and dark. No fixed widths over 320 px, no hard-coded colours except through the variables below.

## How to send it

One fenced block in your reply, with one short sentence before it, saying what the card is about. Don't repeat the card's content in the chat. Close with ``` on a line of its own, and no line inside may start with ```.

````
```explainer
<!--card {"id": "dative-plural-n", "title": "Dative plural: the extra -n", "level": "A1", "summary": "One sentence, under 200 characters.", "points": ["a1-08/dativ-praepositionen"]} -->
<p class="ex-idea">…</p>
…
<!--exercises [
  {"type": "gap", "prompt": "Ich wohne mit zwei ___. (Freunde)", "answers": ["Freunden"], "en": "I live with two friends."},
  {"type": "choice", "prompt": "Which is right?", "options": ["mit den Kinder", "mit den Kindern"], "answer": 1, "explain": "Dative plural adds -n."},
  {"type": "order", "words": ["mit", "Ich", "den", "spiele", "Kindern", "."], "answers": ["Ich spiele mit den Kindern."]},
  {"type": "transform", "prompt": "Make it plural: mit dem Kind", "answers": ["mit den Kindern"]},
  {"type": "translate", "prompt": "with the rooms", "answers": ["mit den Zimmern"]}
] -->
```
````

- `id`: lowercase words with hyphens, English, unique. `title`: at most 80 characters. `level`: A1, A2, B1, B2 or C1.
- `points`: optional. Grammar points this explains, as `<unit>/<grammar id>` from `units/<unit>.json`. Don't guess one: leave it out if you haven't read the unit.
- If the app sends the card back with a reason, send only the corrected block.

## The 20 exercises

The last thing in the block is `<!--exercises [ … ] -->`, valid JSON with exactly 20 items and no `-->` inside.

- All on this card's one concept, at its level, easy to harder. Fresh: don't reuse a sentence from the card, this conversation or the course's unit exercises.
- At least three types, as above: `gap` (`___` per gap; one `answers` entry per way of answering, with ` | ` between the parts when there are several gaps), `choice` (`answer` is the option's index), `order` (each answer uses exactly `words`, punctuation as its own word), `transform`, `translate` (English prompt).
- List every natural right answer in `answers`, since typed answers are checked against them. Add `explain` where the reason isn't obvious, and `hint` if useful. A prompt must not give its answer away.

## The page

The body is HTML with an optional `<style>`. **No `<script>`, no `on…=` attributes, no links**: a card you write runs only the kit, so scripts would be refused. No `<html>`, `<head>`, `<body>`, `<form>` or `<iframe>`. It runs in a sandbox with no network and no access to the app, so everything is inline; images only as inline SVG.

## The kit

Available in every card, with no setup.

**Colours** (CSS variables, already right for light and dark): `--text --text-2 --muted --surface --surface-2 --border --border-strong --accent --accent-soft`. Cases always use the same colour: `.c-nom .c-akk .c-dat .c-gen` for text, `.bg-nom .bg-akk .bg-dat .bg-gen` for a tinted box, `--nom --akk --dat --gen` in your own CSS.

**Text**: `.ex-idea` the opening sentence; `.de` German; `.en` a muted translation; `.ex-label` a small label; `.ex-rule` a boxed rule; `.ex-pitfall` the trap (it writes "Watch out" itself); `.ex-list` a stack of `.ex-ex` examples, each `<div class="ex-ex"><span class="de">…</span><span class="en">…</span></div>`; `<div class="ex-table-wrap"><table class="ex-table">` a table.

**Listening**: add `data-say="German text"` to any element and tapping it speaks. Use it on full examples.

**Sentences**: `<div class="ex-sentence"><span class="ex-tok" data-t="ich">ich</span>…</div>`. Each token has a `data-t` id unique in its `.ex-steps`. `.verb` colours a verb. `<span class="ex-end" data-t="n">n</span>` inside a token is an ending that can appear.

**Steps**: everything inside `.ex-steps` is driven from its steps, and Back, Next and dots are added for you. Captions share one space, so the card's height doesn't change between them.

```html
<div class="ex-steps">
  <div class="ex-stage"><div class="ex-sentence">…tokens…</div></div>
  <div class="ex-step" data-order="ich gehe heute" data-on="gehe">The verb is second.</div>
  <div class="ex-step" data-order="heute gehe ich" data-on="heute gehe">Something else comes first: the verb stays second.</div>
</div>
```

On an `.ex-step`:
- `data-order="a b c"`: the first `.ex-sentence` (or the one `data-target="#id"` selects) slides to this order. Tokens not named leave. It stays until a later step changes it.
- `data-on="a b"`: highlights these tokens during this step only.
- `data-show="a b"`: these fade in at this step and stay, and are invisible before it. They keep their space, so nothing jumps.
- `data-hide="a b"`: these fade out from this step on.

For anything else, use CSS: `<style>` with transitions or `@keyframes`, on `.ex-step.now`, `.ex-tok.on` or your own classes. Keep it finite, no endless loops.

**Try it**: flash cards to tap. Both sides share one space.

```html
<div class="ex-try">
  <h3>Try it: tap to check</h3>
  <button type="button" class="ex-flash"><span class="ex-q">with the children</span><span class="ex-a de">mit den Kindern</span></button>
</div>
```

## Before you send it

Check each of these: one concept; nothing above the level; every German form right, in the exercises too; exactly 20 exercises; the first step makes sense before anything moves; works at 360 px; a `.ex-flash` at the end of the page; no scripts.
