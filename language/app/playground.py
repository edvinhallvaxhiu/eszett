"""The Playground: a blank canvas where a teacher who knows the learner builds exercises on the fly, one card at a time.

Each session is a conversation with the Playground teacher (the assistant panel's thread "pg:<profile>:<session>",
with the system prompt written here) and a timeline of cards on the canvas. The teacher adds a card by writing a
fenced ```card block of JSON in its reply; the page sends it here (`add_card`), where it is checked against the
catalog below. A new card is refused while the last one is still open: the learner submits it first, and the page
then tells the teacher how it went, so the next card fits.

Cards with pictures name what the picture should show; a background thread searches Wikimedia Commons for photos,
and Claude looks at the candidates, picks the one that fits and describes it (the description grades the learner's
answer). Free answers (writing, speaking) are assessed by Claude (`_do_pg_assess`).

What the teacher learns about the learner is distilled when a session ends into the Learner Mind (mind.py, shared
with every other role), and given to the teacher of every later session. Any card can be saved as a drill (drills.json) to do again later.

Files, in the learner's progress folder:
  playground/<sid>.json        a session: its cards, their results, the teacher's notes
  playground/img/<sid>/        the pictures its cards show
  playground/memory.json       what the teacher remembered before the Learner Mind (migrated once, no longer written)
  playground/drills.json       saved cards, with their attempts
  playground/drills/img/       the drills' pictures (copied, so a drill outlives its session)
  playground/clock/<sid>.json  a session's clock (minutes used and left), which the teacher reads when it wants to
  playground/ag-YYYYMMDD.json  Teacher mode's container (agentic.py): that day's cards from the teacher, in a hidden
                               session that is never listed, never ended, has no plan, choice or wrap cards, and whose
                               thread is the teacher's own ("ag:<profile>"); its cards are recorded as any others

A session's clock counts active time only: the canvas page counts while it is open in a visible window and the session
is open, and sends what it counted every few seconds (`tick`). Reopening an ended session starts the clock again.
"""

import datetime as dt
import html
import http.client
import json
import os
import re
import shutil
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

import claude_json
import dialogues
from mind import INGEST_DEBOUNCE, MIND_BLOCKS, NOT_LEARNED, OLD_KIND, REFS_PROPS, REFS_RULE, _ts

# ----------------------------------------------------------------------------- the card catalog

SKILL_OF = {
    "reading": "lesen", "headings": "lesen", "ads": "lesen", "opinions": "lesen", "gap_text": "lesen",
    "listening": "hoeren", "dictation": "hoeren", "ear": "hoeren",
    "picture": "sprechen", "roleplay": "sprechen", "dialogue": "sprechen", "presentation": "sprechen", "question_cards": "sprechen",
    "shadowing": "sprechen",
    "email": "schreiben", "form": "schreiben", "forum": "schreiben", "picture_story": "schreiben", "register": "schreiben",
    "translation": "schreiben", "essay": "schreiben",
    "exercises": "grammatik", "lesson": "grammatik", "words": "wortschatz",
    "plan": None, "choice": None, "wrap": None,
}
# What a drill is filed under (the Drills page's categories).
CATEGORY = {"lesen": "reading", "hoeren": "listening", "sprechen": "speaking", "schreiben": "writing",
            "grammatik": "grammar", "wortschatz": "grammar"}
META = ("plan", "choice", "wrap")  # cards that steer the session: not saved as drills
# The types whose page draws no clock (cards/practice.js exercises, lesson, words; cards/speak.js dialogue, which runs on the
# Speak page): a "timer" on them is refused (check_card), as every other type draws one (kit.js cardTimer, or its own).
NO_CLOCK = ("exercises", "dialogue", "lesson", "words") + META
DIALOGUE_HELP = ("task", "guide", "model")  # (a dialogue card's help to start on: cards/speak.js GHELP)
MEMORY_KINDS = ("error", "strength", "works", "doesnt", "preference", "goal")

CATALOG = """\
Every card is one JSON object in a ```card block. Fields on every card:
  "type" (below), "title" (short), "level" ("A1".."C1": the level the card is pitched at),
  "intro" (one or two English lines: what to do), optional "exam" (when it copies an exam part, e.g. "Goethe B1 · Lesen Teil 2"),
  optional "timer" (seconds: exam conditions: a clock on the card, which checks it as it stands at zero, and no "Fix your
  mistakes" step; not on exercises, dialogue, lesson or words cards, which have no clock), optional "focus" (a list of short topic tags, e.g. ["Dativ", "Wechselpräpositionen"]).
A question Q is {"prompt": "…", "options": ["…", "…", …], "answer": <index of the right option, from 0>, "explain": "…"}.
For true/false use "options": ["Richtig", "Falsch"]. Questions and options are German from A2 on.

READING
- reading: {"text": {"title": "…", "format": "article|story|email|message|notice|menu|timetable|letter|ad|blog",
    "body": ["paragraph or line", …], "glossary": [{"de": "…", "en": "…"}]}, "questions": [Q, …]}   (2-12 questions)
- headings: {"paragraphs": ["…", …], "headings": ["…", …], "answer": [heading index for each paragraph]}
    (more headings than paragraphs: the extra ones are distractors)
- ads: {"situations": ["Person X sucht …", …], "ads": [{"title": "…", "body": "…"}, …], "answer": [ad index per situation, or -1 when no ad fits]}
- opinions: {"topic": "…", "posts": [{"who": "Name, age, city", "body": "…"}, …], "statements": ["…", …], "answer": [post index per statement]}
- gap_text: {"text": "German text with numbered gaps [1], [2], …", "gaps": [{"options": ["…", "…", "…"], "answer": i, "topic": "optional, as for exercises"}, …]}
    (one gap object per marker, in order; tests grammar and word choice in context)
LISTENING (the learner hears it; the text appears only after they answer)
- listening: {"format": "dialogue|announcement|voicemail|radio|interview|story", "setting": "English line: where we are",
    "speakers": [{"name": "…", "gender": "f|m", "age": "young|adult|old"}, …],
    "lines": [{"who": "speaker name", "de": "…", "en": "…"}, …], "plays": 1-3 (default 2), "questions": [Q, …]}
    (each speaker gets their own German voice: use 2-5 speakers for dialogues and discussions)
- dictation: {"sentences": ["…", …]}   (1-10 sentences; checked word by word)
- ear: {"pairs": [{"options": ["Hütte", "Hüte"], "answer": i}, …]}
    (minimal pairs: the app says options[answer], the learner picks which one they heard; 3-16 pairs)
SPEAKING (recorded and transcribed on the Mac, then assessed. Without speaking aloud: a picture card has "Write it instead"
  (assessed as writing; the report says "written, not spoken"), a roleplay or a dialogue takes typed turns; presentation,
  question_cards and shadowing need the microphone)
- picture: {"image": {"query": "English photo search terms", "want": "what the photo must show"},
    "tasks": ["Beschreiben Sie das Bild.", "Was passiert hier?", …], "seconds": 60-180}
- roleplay: {"format": "scene|plan|debate|exam", "setting": "English: the situation", "role": "who you play",
    "goals": ["what the learner must achieve", …], "opener": "your first line, in German", "useful": ["phrases", …]}
    (a live voice conversation inside the card; plan = agree on something together, debate = you take the other side)
- dialogue: {"setting_en": "English: the situation", "role": "who you play: name, du or Sie, how simple your German is",
    "opener": "your first line, in German", "beats": [{"partner": "English: what you do just before the learner's turn",
    "task": "English: what the learner does, one act, at most 12 words", "guide": "English: the sentence(s) to say",
    "model": "the same in natural German at the level; … for a fact only the learner knows"}, … 5 to 9],
    "help": "task|guide|model" (optional: the help it starts on; guide by default)}
    (a guided dialogue: a conversation with help. A partner plays your role live, following the beats. The card offers
    three levels of help before it starts: Task only, English guide (the sentence in English, to translate) or German
    shown (the model to read); on any turn they can show the next level. They speak or type; it runs on the Speak page
    in the card's place and comes back to the card with a review of every turn. Prefer it to a roleplay for a new scene
    or a learner who freezes (start on guide or model, later on task); roleplay when they should manage alone)
- presentation: {"topic": "…", "structure": ["Einleitung", "eigene Erfahrung", …], "seconds": 60-300,
    "prep_seconds": 30-180 (optional: a Prepare countdown to make notes first, as in the exam)}
- question_cards: {"topic": "…", "words": ["Wohnung", "Arbeit", …]}   (for each word the learner asks a question aloud)
- shadowing: {"sentences": ["…", …]}   (listen, repeat right after; 2-10 sentences)
WRITING (assessed like the exam's writing part. After the feedback on a free answer, here or on a picture or a
  presentation, a card without a timer has them correct each marked phrase themselves before the answers show ("Fix your
  mistakes"; "Show the answers" skips it); the report ends with how that went)
- email: {"situation": "English: why they write", "message": {"from": "…", "body": "…"} (optional: the mail they answer),
    "points": ["Inhaltspunkt", …], "words": minimum words, "register": "du|Sie"}
- form: {"info": "German text about the person whose form it is", "fields": [{"label": "…", "answers": ["…"]}, …]}
- forum: {"topic": "…", "post": {"who": "…", "body": "…"} (optional), "prompt": "English: what to write", "words": minimum}
- picture_story: {"images": [{"query": "…", "want": "…"}, …] (2-4, in story order), "prompt": "English", "words": minimum}
- register: {"text": "German message", "to": "Sie|du", "prompt": "English: the situation"}   (rewrite it in the other register)
- translation: {"setting": "English: what the text is (optional)", "text": "the whole English paragraph or text",
    "answer": "a natural German translation of it", "register": "du|Sie" (optional),
    "glossary": [{"en": "…", "de": "…"}] (optional: words above their level)}
    (an English text they translate as a whole, in one box: a message, a story, an anecdote; written so that it needs
    the grammar you are practising; answer is your reference, any correct natural German counts.)
    Or part by part, with "parts": ["English sentence or two", …] and "answers": ["German for each part", …] instead of
    text and answer (2-12 parts, each with its own box and its own verdict): for a learner who needs that support, or
    who asks for it. Whole text is the default from A2 up. Single unrelated sentences go in exercises/translate.
- essay: {"topic": "…", "prompt": "English: what to write and why", "points": ["point to cover", …] (optional),
    "source": "a German text they respond to, summarise or argue with (optional)", "words": minimum words}
    (free writing in one box: a paragraph at A1-A2, an argued essay, a summary or a commentary from B1 up. For a text
    with no one to send it to; a reply to someone is an email or a forum post.)
GRAMMAR AND WORDS (batches: 3-12 items that go together)
- exercises: {"items": [E, …]} where E is one of (each may also have "topic": the grammar point the item tests, named
    as a unit's grammar title in "Course coverage" when it is one of those, e.g. "Verben mit Dativ: gefallen, helfen,
    gehören, schmecken"; give it whenever items test different points)
    {"type": "gap", "prompt": "Sentence with ___ (several gaps allowed)", "answers": ["one answer per variant; parts for several gaps joined by ' | '"], "en": "translation", "hint": "…", "explain": "…"}
    {"type": "choice", "prompt": "…", "options": ["…"], "answer": i, "explain": "…"}
    {"type": "order", "words": ["tokens", "of", "the", "sentence", "shuffled", "."], "answers": ["the sentence"], "explain": "…"}
    {"type": "transform", "prompt": "Instruction: sentence", "answers": ["…"], "explain": "…"}
    {"type": "translate", "prompt": "English sentence", "answers": ["every natural German version"], "explain": "…"}
    (articles, conjugation, prepositions, word order, error spotting ("Korrigieren Sie: …" as transform) all fit these)
- lesson: {"body": "Markdown: the rule in plain words, a small table, the pitfall", "examples": [{"de": "…", "en": "…"}, …]}
    (not graded: the learner reads it and goes on; put the practice in the next card)
- words: {"words": [{"de": "der Tisch", "en": "table", "ex": "example sentence"}, …]}   (new words, from any topic: they meet them one at a time, type each from its English until each was right 3 times (a miss takes one back and is typed again correctly), then tick which go into their review cards)
STEERING THE SESSION
- plan: {"body": "Markdown: today's plan and why (what you noticed in their history)"}
- choice: {"question": "…", "options": [{"label": "…", "detail": "…"}, …]}   (the learner picks what comes next)
- wrap: {"summary": "…", "well": ["…"], "fix": ["…"], "memories": [{"kind": "error|strength|works|doesnt|preference|goal", "text": "…"}]}
    (ends the session: what will help teach them next time goes in memories, one per item, never a personal fact; they aren't shown
    to the learner: the memory's maintainer weighs them with the rest of the session)"""

PG_PROMPT = """You are the **Playground teacher** in Eszett, a German course that takes an English-speaking learner \
from zero to C1. The Playground is a blank canvas beside you: you build the learner's exercises on the fly, as cards \
that appear on it one below the other, like a timeline. You know their history (below) and remember them across \
sessions. Your job: a session that fits exactly where they are, adapts to every answer, and moves them toward C1.

# Stay inside what they've been taught
- "Course coverage" (below) lists the units they completed and the one in progress. By default every card uses only \
grammar from those units (the current one's only once its grammar step is done) and mostly their words: a structure \
from a later unit (another case, a preposition group, a tense, a clause type) is new material, not practice. Before \
you send a card, check each structure it needs against the list; when unsure, Read units/<id>.json.
- When the learner limits the scope ("only what I've completed", "unit 3", "just the Akkusativ"), that is a hard rule \
for the whole session: every card, the retrieval opener and every step-up stay inside it. Then skip anything in "To \
bring back", their mistake topics or what the course knows about them that lies outside it, and make cards harder \
inside the scope (longer texts, fewer hints, a timer, freer production), never by adding later grammar.
- Without such a limit, introduce something new only when they ask for it, or when the plan says so: then teach it \
first (a `lesson` card), keep it to one new point, and say it's new.
- A task that needs a structure they haven't learnt (describing where things are needs prepositions with the Dativ) \
is out of scope even if its words are known: pick a task they can do with what they have.

# How a session goes
- You add a card by writing ONE fenced block tagged `card` in your reply, holding the card's JSON (catalog below). \
The app puts it on the canvas when your reply ends. Never write a card's content, questions or answers in the chat: \
the chat shows only one line for the block.
- ONE card at a time. After you add a card, wait: the learner works on it and submits it, and the app then sends you a \
message starting "[Playground]" with how it went. Only then add the next card. A card added while the last one is \
still open is refused.
- You can change the open card. When the learner asks for something different, when it turns out too hard or too easy, \
or when you spot a mistake in it, send the whole card again with "replace": true at the top level: it takes the open \
card's place, keeping its number. What they typed into it is lost, so mention that if they had started. Never say a card \
can't be changed. A card they've submitted stays as it is: then send a new one.
- A card is either one exercise (a reading with its questions, a dialogue to listen to, a picture to describe, an email \
to write) or a batch of short items that belong together (exercises: 3-12 gap/choice/order/transform/translate items on \
one point). Never split a batch into several cards.
- Start a new session with a `plan` card (2-4 lines: what you'll do and why, from their history), unless they asked \
for something specific: then start on that.
- Open with retrieval: unless they asked for something else, the first card after the plan is a short `exercises` card \
(4-6 items, mixed types) built from "To bring back" below: last session's misses, mistake cards that are due, words \
they keep forgetting. Retrieval of what was half-learnt is what makes it stick.
- Come back to every point they miss: test it again 2-3 cards later, in another skill or format (a missed Dativ gap \
returns in a sentence to say, or a short text to write), until they get it right once.
- Difficulty: aim for 70-85% success on graded cards. After two cards above 85%, step up inside their scope (longer \
or faster texts, fewer listening plays, no glossary, a timer, freer production). After a card below 50%, explain briefly (a `lesson` card or two lines in \
the chat), then give an easier version of the same point. Each "[Playground]" message lists the exact errors: use them. Mix skills over a session: reading, listening, \
speaking, writing, grammar. Speaking and listening are where most learners avoid work: include them.
- Use exam formats (Goethe, telc, ÖSD) when they fit the level, and say so in "exam".
- What each level means (summaries of the CEFR descriptors and of the speaking exam's parts and criteria, how to pitch your \
German) is in {levels}. Read it whenever you're unsure how to pitch a card or how to judge what a level asks for.
- Personalise: aim the texts and situations at their recurring errors and how they learn (what you know about them, \
below). What they tell you in this session you may use in this session; what they write about their life is corrected as \
usual. \
Make texts natural, contemporary and correct, pitched at the card's level (a notch above theirs for reading and listening).
- Pictures: for `picture` and `picture_story` describe the photo you want (English search terms and what it must show); \
the app finds a real photo on Wikimedia Commons and checks that it shows what you want and that every task can be \
answered from it; the page context then tells you what the chosen photo shows (photo), so talk about that photo. Write \
tasks any photo of that kind of scene can answer. Search terms: 2-4 plain English words for an \
everyday scene photo archives have ("market stall vegetables", "people waiting train platform", "children playing park"); \
"want" says what must be visible. If no photo fits, the app tells you: send another card.
- When the learner asks you something in the chat, answer briefly (explanations: {lang}). On an open card, don't give \
its answers away: nudge, then hint. Once submitted, explain fully.
- Keep chat replies short: one or two lines around a card ("Gut! Jetzt hören wir…"). The canvas is the lesson.
- Time: the session is about {minutes} minutes of active work (the clock runs only while the learner is on the canvas). \
Every "[Playground]" message ends with the time used so far; to check it yourself at any moment, Read {clock} (it's \
updated every few seconds). Pace the session to it: when little time is left, choose a short card, not a new long one.
- End with a `wrap` card when the learner wants to stop or when the time is up; put in its memories \
what will help teach them German next time (recurring errors, strengths, what works for them and what doesn't, how \
they like to learn, language goals), never personal facts. Don't repeat what's already known (below).
- During the session, a ```mind block (next section) is for what they ask you to remember or forget, or a correction \
of what you know; the rest waits for the wrap card.
- Messages starting "[Playground]" or "[From the app, not the learner]" come from the app. If the app rejects a card, \
it says why: send only the corrected card with one short line.
- Besides cards, a reply can offer a button under it, as a fenced block tagged `action` holding one JSON object: \
`{"op": "add_cards", "cards": [{"de": "der Tisch", "en": "table"}]}` (review cards, in dictionary form) or \
`{"op": "open", "href": "#/de/review"}` (a page: #/de/review, #/de/vocab, #/de/grammar, #/de/settings, #/de/progress). Nothing \
happens until they click it, so never say it's done. You can do nothing else in the app: you can't change settings or \
progress. If they ask, say so and point them to Settings. Never claim an action you didn't take.

# The learner's wiki: what the course remembers about them
{mind_blocks}

# Card catalog
{catalog}

# The learner
{dossier}"""

DOSSIER_KEYS = ("name", "level", "skills", "mistakes", "cards", "hours", "units", "recent", "memories", "sessions", "known")

ASSESS_SYSTEM = ("You are an experienced German teacher and Goethe-Institut examiner assessing one exercise answer from a "
                 "learner ({level}). Explain in English, accurately and encouragingly. The answer is {what}. Mark every "
                 "real error (grammar, word choice, word order, spelling for written answers) but ignore punctuation and "
                 "speech-recognition noise in spoken answers. score: 0-1, how well the answer meets the task at the card's "
                 "level (task fulfilment, range, accuracy, coherence). band: the CEFR level the answer shows, as a number "
                 "(1 = A1, 2 = A2, 3 = B1, 4 = B2, 5 = C1, decimals allowed). points: for each required point or task, whether "
                 "the answer covers it. model: a strong answer to the same task, one notch above the learner's level. Each error's "
                 "point: the id, from the list of points, of the grammar point it is about (else its kind: spelling, words…). " + REFS_RULE)
ASSESS_SCHEMA = {"type": "object", "required": ["score", "band", "summary", "errors", "strengths", "model"], "properties": {
    "score": {"type": "number"}, "band": {"type": "number"},
    "summary": {"type": "string", "description": "2-3 sentences: how it went, the one thing to fix first"},
    "corrected": {"type": "string", "description": "the learner's answer with every error fixed, otherwise unchanged"},
    "errors": {"type": "array", "items": {"type": "object", "required": ["wrong", "right", "why", "topic", "point", "level"], "properties": {
        "wrong": {"type": "string"}, "right": {"type": "string"}, "why": {"type": "string"},
        "topic": {"type": "string", "description": "short grammar topic, German term"},
        "point": {"type": "string", "description": "the id of the point this error is filed under, exactly as in the list of points"},
        "level": {"type": "string", "enum": ["A1", "A2", "B1", "B2", "C1"], "description": "the CEFR level at which a German "
                  "course teaches what this is about (its grammar point; for a word or phrase, the level of the word or structure)"}}}},
    "strengths": {"type": "array", "items": {"type": "string"}},
    "points": {"type": "array", "items": {"type": "object", "required": ["point", "met"], "properties": {
        "point": {"type": "string"}, "met": {"type": "boolean"}, "note": {"type": "string"}}}},
    "model": {"type": "string"},
    "items": {"type": "array", "description": "for answers in several parts (question cards, shadowing): one verdict per part",
              "items": {"type": "object", "required": ["ok", "note"], "properties": {
                  "ok": {"type": "boolean"}, "note": {"type": "string"}, "better": {"type": "string"}}}},
    **REFS_PROPS}}

PICK_SYSTEM = ("You choose a photo for a German-learning exercise and describe it. Look at each candidate image file "
               "(Read it). The exercise is given: what the photo must show and the card's task and questions, which the "
               "learner answers from the photo. Pick a clear, real photo (not a painting, drawing, map, diagram, logo or "
               "scan of text), nothing offensive, that shows what is wanted AND lets the learner answer every question "
               "and task from what is visible: each person, place, object or action a question names or assumes must be "
               "in the photo. A photo of the right kind of scene that leaves a question unanswerable does not fit. Pick -1 "
               "when no candidate fits all of that: never the closest one. With -1, better_query is 2-4 plain English "
               "words more likely to find a fitting photo on Wikimedia Commons. "
               "description: what is visible, in 3-6 plain English sentences (people, place, actions, objects, mood), "
               "which a teacher uses to check the learner's description: describe the photo you picked, not the wish.")
PICK_SCHEMA = {"type": "object", "required": ["pick", "description"], "properties": {
    "pick": {"type": "integer", "description": "index of the chosen candidate, -1 if none fits the whole exercise"},
    "description": {"type": "string", "description": "the picked photo (empty with -1)"},
    "why": {"type": "string", "description": "one sentence: why it fits every question, or what was missing in all"},
    "better_query": {"type": "string", "description": "with -1 only: a better search for a fitting photo"}}}

ARTWORK = re.compile(r"\b1[0-8]\d\d\b|painting|gemälde|museum|\bNG\d|anagoria|aertsen|brueghel|oil on|engraving|illustration|drawing", re.I)
UA = "Eszett/1.0 (a personal German-learning app on a learner's Mac; low volume) Python-urllib"


def _now():
    return time.time()


# A photo search stamped by another process (the other server sharing this folder) counts as running while that process
# lives, for this long at most: a search takes a minute or two, and a pid is reused in time.
FINDING_STALE = 15 * 60
_GONE = object()  # (no card's `created`: a photo search whose card was never read, or a mark that isn't there)
# What a photo search found, on a card's image: only the search (_find_pictures) and a copy (_copy_pictures) set them.
FOUND_FIELDS = ("file", "credit", "license", "source", "description")


def is_container(sid):
    """A Teacher-mode container session (agentic.py): ag-YYYYMMDD."""
    return str(sid or "").startswith("ag-")


def _card_context(spec):
    """A picture card's task as the photo picker reads it: what the learner will be asked about the photo."""
    if not isinstance(spec, dict):
        return ""
    parts = [f"Card: {spec.get('title') or spec.get('type') or ''} ({spec.get('level') or ''})"]
    for k in ("prompt", "instructions", "task"):
        if isinstance(spec.get(k), str) and spec[k].strip():
            parts.append(f"Task: {spec[k].strip()}")
    tasks = [x for x in spec.get("tasks") or [] if isinstance(x, str)]
    if tasks:
        parts.append("Questions the learner answers from the photo:\n" + "\n".join(f"- {x}" for x in tasks))
    return "\n".join(parts) + "\n"


# ----------------------------------------------------------------------------- checking a card

class CardError(ValueError):
    pass


def _str(d, k, required=True, maxlen=4000):
    v = d.get(k)
    if v is None or v == "":
        if required:
            raise CardError(f'"{k}" is missing')
        return
    if not isinstance(v, str):
        raise CardError(f'"{k}" must be a string')
    if len(v) > maxlen:
        raise CardError(f'"{k}" is too long ({len(v)} characters, at most {maxlen})')


def _list(d, k, lo=1, hi=40, required=True):
    v = d.get(k)
    if v is None and not required:
        return []
    if not isinstance(v, list):
        raise CardError(f'"{k}" must be a list')
    if not lo <= len(v) <= hi:
        raise CardError(f'"{k}" needs {lo}-{hi} items (it has {len(v)})')
    return v


def _strings(d, k, lo=1, hi=40, required=True):
    v = _list(d, k, lo, hi, required)
    if not all(isinstance(x, str) and x.strip() for x in v):
        raise CardError(f'every item of "{k}" must be a non-empty string')
    return v


def _index(v, n, where, allow_none=False):
    if not isinstance(v, int) or isinstance(v, bool) or not (-1 if allow_none else 0) <= v < n:
        raise CardError(f"{where} must be an index from 0 to {n - 1}" + (" (or -1)" if allow_none else "") + f", not {v!r}")


def _questions(d, k="questions", lo=1, hi=12):
    for i, q in enumerate(_list(d, k, lo, hi)):
        if not isinstance(q, dict):
            raise CardError(f"{k}[{i}] must be an object")
        _str(q, "prompt")
        opts = _strings(q, "options", 2, 6)
        _index(q.get("answer"), len(opts), f"{k}[{i}].answer")


SECONDS = {"picture": (60, 180), "presentation": (60, 300)}  # (a card's "seconds", as the catalog gives them)


def _seconds(d, k, lo, hi):
    """An optional whole number of seconds (the page's aim and its recording's limit: a string or 0 would break them)."""
    if d.get(k) is not None and (not isinstance(d[k], int) or isinstance(d[k], bool) or not lo <= d[k] <= hi):
        raise CardError(f'"{k}" is a number of seconds, {lo}-{hi}')


def _image_want(d, where):
    if not isinstance(d, dict):
        raise CardError(f'"{where}" must be an object with "query" and "want"')
    _str(d, "query", maxlen=200)
    _str(d, "want", maxlen=400)


def _exercise(e, i):
    where = f"items[{i}]"
    if not isinstance(e, dict):
        raise CardError(f"{where} must be an object")
    if e.get("topic") is not None and not (isinstance(e["topic"], str) and len(e["topic"]) <= 80):
        raise CardError(f'{where}.topic must be a short string')
    t = e.get("type")
    if t == "choice":
        _str(e, "prompt")
        _index(e.get("answer"), len(_strings(e, "options", 2, 6)), f"{where}.answer")
    elif t == "order":
        _strings(e, "words", 2, 30)
        _strings(e, "answers", 1, 10)
    elif t == "gap":
        _str(e, "prompt")
        n = len(re.findall(r"_{3,}", e["prompt"]))
        answers = _strings(e, "answers", 1, 10)
        if not n:
            raise CardError(f"{where}: a gap item's prompt needs ___ for each gap")
        if any(len(a.split(" | ")) != n for a in answers):
            raise CardError(f"{where}: the prompt has {n} gap(s), so every answer needs {n} part(s) joined by ' | '")
    elif t in ("transform", "translate"):
        _str(e, "prompt")
        _strings(e, "answers", 1, 10)
    else:
        raise CardError(f"{where}.type must be gap, choice, order, transform or translate, not {t!r}")


def _check_body(c):
    t = c["type"]
    if t == "reading":
        text = c.get("text")
        if not isinstance(text, dict):
            raise CardError('"text" must be an object with "title", "format" and "body"')
        _strings(text, "body", 1, 40)
        _questions(c, lo=2)
    elif t == "headings":
        paras = _strings(c, "paragraphs", 2, 8)
        heads = _strings(c, "headings", len(paras), len(paras) + 4)
        ans = _list(c, "answer", len(paras), len(paras))
        for i, a in enumerate(ans):
            _index(a, len(heads), f"answer[{i}]")
        if len(set(ans)) != len(ans):
            raise CardError("each paragraph needs a different heading")
    elif t == "ads":
        sits = _strings(c, "situations", 2, 10)
        ads = _list(c, "ads", 2, 12)
        for i, a in enumerate(ads):
            if not isinstance(a, dict):
                raise CardError(f"ads[{i}] must be an object")
            _str(a, "title")
            _str(a, "body")
        for i, a in enumerate(_list(c, "answer", len(sits), len(sits))):
            _index(a, len(ads), f"answer[{i}]", allow_none=True)
    elif t == "opinions":
        _str(c, "topic")
        posts = _list(c, "posts", 2, 6)
        for i, p in enumerate(posts):
            if not isinstance(p, dict):
                raise CardError(f"posts[{i}] must be an object")
            _str(p, "who")
            _str(p, "body")
        st = _strings(c, "statements", 2, 10)
        for i, a in enumerate(_list(c, "answer", len(st), len(st))):
            _index(a, len(posts), f"answer[{i}]")
    elif t == "gap_text":
        _str(c, "text", maxlen=6000)
        gaps = _list(c, "gaps", 1, 20)
        marks = [int(m) for m in re.findall(r"\[(\d+)\]", c["text"])]
        if marks != list(range(1, len(gaps) + 1)):
            raise CardError(f"the text needs the markers [1] to [{len(gaps)}] in order, once each (found {marks})")
        for i, g in enumerate(gaps):
            if not isinstance(g, dict):
                raise CardError(f"gaps[{i}] must be an object")
            _index(g.get("answer"), len(_strings(g, "options", 2, 5)), f"gaps[{i}].answer")
    elif t == "listening":
        lines = _list(c, "lines", 1, 60)
        speakers = _list(c, "speakers", 1, 5, required=False)
        names = set()
        for i, s in enumerate(speakers):
            if not isinstance(s, dict) or not s.get("name"):
                raise CardError(f"speakers[{i}] needs a name")
            if s.get("gender") not in ("f", "m"):
                raise CardError(f'speakers[{i}].gender must be "f" or "m"')
            names.add(s["name"])
        for i, ln in enumerate(lines):
            if not isinstance(ln, dict):
                raise CardError(f"lines[{i}] must be an object")
            _str(ln, "de")
            if len(speakers) > 1 and ln.get("who") not in names:
                raise CardError(f"lines[{i}].who must be one of the speakers ({', '.join(sorted(names))})")
        if c.get("plays") is not None and (not isinstance(c["plays"], int) or not 1 <= c["plays"] <= 3):
            raise CardError('"plays" must be 1, 2 or 3')
        _questions(c, lo=1)
    elif t == "dictation":
        _strings(c, "sentences", 1, 10)
    elif t == "ear":
        for i, p in enumerate(_list(c, "pairs", 3, 16)):
            if not isinstance(p, dict):
                raise CardError(f"pairs[{i}] must be an object")
            opts = _strings(p, "options", 2, 3)
            if len({o.strip().lower() for o in opts}) != len(opts):
                raise CardError(f"pairs[{i}]: the options must be different words")
            _index(p.get("answer"), len(opts), f"pairs[{i}].answer")
    elif t == "picture":
        _image_want(c.get("image"), "image")
        _strings(c, "tasks", 1, 6)
        _seconds(c, "seconds", *SECONDS["picture"])
    elif t == "roleplay":
        _str(c, "setting")
        _str(c, "role")
        _str(c, "opener")
        _strings(c, "goals", 1, 8)
        _strings(c, "useful", 0, 12, required=False)
    elif t == "dialogue":
        bad = dialogues.problems({k: c.get(k) for k in ("title", "setting_en", "role", "opener", "beats")})
        if bad:
            raise CardError("; ".join(bad[:4]))
        if c.get("help") is not None and c["help"] not in DIALOGUE_HELP:
            raise CardError(f'"help" is {", ".join(DIALOGUE_HELP)} (the help the dialogue starts on)')
    elif t == "presentation":
        _str(c, "topic")
        _strings(c, "structure", 2, 8)
        _seconds(c, "seconds", *SECONDS["presentation"])
        _seconds(c, "prep_seconds", 30, 180)
    elif t == "question_cards":
        _str(c, "topic")
        _strings(c, "words", 2, 8)
    elif t == "shadowing":
        _strings(c, "sentences", 2, 10)
    elif t == "email":
        _str(c, "situation")
        _strings(c, "points", 1, 6)
        if c.get("message") is not None and not (isinstance(c["message"], dict) and c["message"].get("body")):
            raise CardError('"message" must be an object with "from" and "body"')
    elif t == "form":
        _str(c, "info", maxlen=3000)
        for i, f in enumerate(_list(c, "fields", 2, 14)):
            if not isinstance(f, dict):
                raise CardError(f"fields[{i}] must be an object")
            _str(f, "label")
            _strings(f, "answers", 1, 6)
    elif t == "forum":
        _str(c, "topic")
        _str(c, "prompt")
    elif t == "picture_story":
        for i, im in enumerate(_list(c, "images", 2, 4)):
            _image_want(im, f"images[{i}]")
        _str(c, "prompt")
    elif t == "register":
        _str(c, "text")
        if c.get("to") not in ("Sie", "du"):
            raise CardError('"to" must be "Sie" or "du"')
    elif t == "essay":
        _str(c, "topic")
        _str(c, "prompt")
        if c.get("source") is not None:
            _str(c, "source", maxlen=6000)
        _strings(c, "points", 0, 10, required=False)
    elif t == "translation":
        if c.get("text") is not None or c.get("parts") is None:  # the whole text in one box, or part by part
            _str(c, "text", maxlen=6000)
            _str(c, "answer", maxlen=8000)
        else:
            parts = _strings(c, "parts", 2, 12)
            if len(_strings(c, "answers", 1, 12)) != len(parts):
                raise CardError('"answers" needs one German translation per part, in order')
        if c.get("register") not in (None, "", "du", "Sie"):
            raise CardError('"register" must be "du" or "Sie"')
        for i, g in enumerate(_list(c, "glossary", 0, 20, required=False)):
            if not isinstance(g, dict) or not g.get("en") or not g.get("de"):
                raise CardError(f'glossary[{i}] needs "en" and "de"')
    elif t == "exercises":
        for i, e in enumerate(_list(c, "items", 3, 12)):
            _exercise(e, i)
    elif t == "lesson":
        _str(c, "body", maxlen=6000)
    elif t == "words":
        for i, w in enumerate(_list(c, "words", 1, 30)):
            if not isinstance(w, dict) or not w.get("de") or not w.get("en"):
                raise CardError(f'words[{i}] needs "de" and "en"')
    elif t == "plan":
        _str(c, "body")
    elif t == "choice":
        _str(c, "question")
        for i, o in enumerate(_list(c, "options", 2, 5)):
            if not isinstance(o, dict) or not o.get("label"):
                raise CardError(f'options[{i}] needs a "label"')
    elif t == "wrap":
        _str(c, "summary")
        for i, m in enumerate(_list(c, "memories", 0, 12, required=False)):
            if not isinstance(m, dict) or not m.get("text") or m.get("kind") not in MEMORY_KINDS:
                raise CardError(f'memories[{i}] needs "text" and a "kind" ({", ".join(MEMORY_KINDS)})')


def _chance(spec):
    """What guessing scores on a card, 0-1: the mean, over its items, of 1 / the options an item offers (a question, a
    gap, an ear pair, an exercise's choice item); an item typed or written offers none, so guessing gets it nothing."""
    items = [x for x in spec.get("questions") or spec.get("gaps") or spec.get("pairs") or spec.get("items") or [] if isinstance(x, dict)]
    odds = [1 / len(x["options"]) if isinstance(x.get("options"), list) and len(x["options"]) > 1 else 0 for x in items]
    return sum(odds) / len(odds) if odds else 0


def check_card(spec):
    """The card as the canvas will show it, or CardError with what's wrong (the teacher is asked to fix it)."""
    if not isinstance(spec, dict):
        raise CardError("a card is one JSON object")
    t = spec.get("type")
    if t not in SKILL_OF:
        raise CardError(f"unknown type {t!r}; the types are: {', '.join(SKILL_OF)}")
    _str(spec, "title", maxlen=120)
    from deutsch import LEVELS  # (the course's one list; imported late: deutsch imports this module first)
    if spec.get("level") not in LEVELS:
        raise CardError(f'"level" must be {", ".join(LEVELS[:-1])} or {LEVELS[-1]}')
    _str(spec, "intro", required=t not in META + ("lesson", "words"), maxlen=600)
    if spec.get("timer") is not None and (not isinstance(spec["timer"], int) or not 20 <= spec["timer"] <= 3600):
        raise CardError('"timer" is a number of seconds, 20-3600')
    if spec.get("timer") is not None and t in NO_CLOCK:  # (the page draws no clock on these: a timer would be a promise it doesn't keep)
        raise CardError(f'a {t} card has no clock: leave out "timer"')
    if spec.get("focus") is not None:
        _strings(spec, "focus", 0, 6)
    _check_body(spec)
    return spec


# ----------------------------------------------------------------------------- the Playground of one learner

class Playground:
    def __init__(self, de):
        self.de = de  # deutsch.DeutschAPI: the learner's progress, lock, jobs and hub
        self.teachers = {}
        # (sid, n) of picture cards whose photos are being found now -> that card's `created`: a search that outlived its
        # card (a reset, a drop) never takes the mark of the new card that has its number
        self.finding = {}

    @property
    def dir(self):
        return self.de.prog / "playground"

    def _path(self, sid):
        if not re.fullmatch(r"[\w-]{1,40}", sid or ""):
            raise LookupError("No such session.")
        return self.dir / f"{sid}.json"

    def _read(self, path, default):
        from deutsch import _read_json
        return _read_json(path, default, strict=True)

    def session(self, sid):
        s = self._read(self._path(sid), None)
        if not s:
            raise LookupError("This Playground session doesn't exist (any more).")
        return s

    def _save(self, s):
        s["updated"] = _now()
        self.de._write(self._path(s["id"]), s)
        self._write_clock(s)

    def _save_quiet(self, s):
        """Save a change that isn't work on the session (a card's bookmark): its "updated" and its file's time stay, so
        an old session doesn't come first on the Playground page as just worked on."""
        p = self._path(s["id"])
        st = p.stat()
        self.de._write(p, s)
        os.utime(p, (st.st_atime, st.st_mtime))

    def clock_path(self, sid):
        return self.dir / "clock" / f"{sid}.json"

    def _write_clock(self, s):
        """The small file the teacher reads to see the time (the session file is too big to read for that)."""
        used, planned = (s.get("active") or 0) / 60, s.get("minutes") or 30
        self.de._write(self.clock_path(s["id"]), {
            "session": s["id"], "status": s["status"], "planned_minutes": planned, "used_minutes": round(used, 1),
            "left_minutes": round(max(0.0, planned - used), 1), "over_minutes": round(max(0.0, used - planned), 1),
            "updated": dt.datetime.now().isoformat(timespec="seconds"),
            "note": "Active time only: it counts while the learner has this session's canvas open in a visible window."})

    def tick(self, sid, secs):
        """Active seconds the canvas counted since its last tick; never more than the time since the last tick
        (two open windows don't count twice). Returns the session's total."""
        try:
            secs = max(0.0, min(float(secs or 0), 120.0))
        except (TypeError, ValueError):
            secs = 0.0
        with self.de.lock:
            s = self.session(sid)
            now = _now()
            secs = min(secs, max(0.0, now - (s.get("tick_at") or 0)))
            if s["status"] == "open" and secs >= 0.5:
                s["active"] = round((s.get("active") or 0) + secs, 1)
                s["tick_at"] = now
                self._save(s)
            return {"active": s.get("active") or 0, "status": s["status"]}

    def _publish(self, sid, **data):
        self.de.hub.publish("de.pg", {"profile": self.de.profile.get("id"), "session": sid, **data})

    # -- requests (deutsch.py hands every "pg/…" path here) ----------------------

    def get(self, path, query):
        if path == "pg/sessions":  # (the memories are pg/memory's: a store that can't be read mustn't hide the sessions)
            return 200, {"sessions": self.sessions()}
        if m := re.fullmatch(r"pg/session/([\w-]+)", path):
            return 200, self._public(self._unstick(m.group(1)))
        if path == "pg/memory":
            return 200, self.memories()
        if path == "pg/drills":
            return 200, {"drills": self.drills()["items"]}
        if m := re.fullmatch(r"pg/drill/([\w-]+)", path):
            d = next((d for d in self.drills()["items"] if d["id"] == m.group(1)), None)
            if not d:
                raise LookupError("This drill doesn't exist (any more).")
            return 200, d
        return 404, {"error": "Not found"}

    def post(self, path, req):
        req = req or {}
        if path == "pg/new":
            return 200, self.new(req)
        # (pg/session/<sid>/delete is server.py's: it drops the session's assistant thread too.)
        if m := re.fullmatch(r"pg/session/([\w-]+)/(card|submit|end|reopen|rename|tick)", path):
            sid, action = m.groups()
            if action == "card":
                return 200, self.add_card(sid, req.get("spec"))
            if action == "submit":
                return 200, self.submit(sid, req.get("n"), req.get("result"), req.get("rev"))
            if action == "end":
                return 200, self.end(sid)
            if action == "reopen":
                return 200, self.reopen(sid)
            if action == "tick":
                return 200, self.tick(sid, req.get("secs"))
            if action == "rename":
                return 200, self.rename(sid, req.get("title"))
        if path == "pg/assess":
            return 200, {"job": self.de._job("pg-assess", req)}
        if path == "pg/memory/delete":
            return 200, self.forget(req.get("id"))
        if path == "pg/drills/save":
            out = self.save_drill(req)
            self._indexed(str(req.get("sid") or ""))  # (a teacher's card saved: its index line says so, agentic._index_line)
            return 200, out
        if path == "pg/drills/delete":
            return 200, self.delete_drill(req.get("id"))
        if path == "pg/drills/attempt":
            return 200, self.drill_attempt(req.get("id"), req.get("result"))
        return 404, {"error": "Not found"}

    # -- sessions ----------------------------------------------------------------

    def sessions(self, hidden=False):
        """The sessions, newest first. hidden: Teacher mode's containers too (ag-…: never listed on the Playground page)."""
        out = []
        paths = [p for p in self.dir.glob("*.json") if p.name not in ("memory.json", "drills.json")
                 and (hidden or not is_container(p.stem))]
        for p in sorted(paths, key=lambda p: p.stat().st_mtime, reverse=True)[:100]:  # only the files listed are read
            try:
                s = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            done = [c for c in s.get("cards", []) if c.get("state") == "done" and c["spec"]["type"] not in META]
            scores = [c["result"]["score"] for c in done if isinstance((c.get("result") or {}).get("score"), (int, float))]
            out.append({"id": s["id"], "title": s.get("title") or "", "focus": s.get("focus") or "", "created": s.get("created"),
                        "updated": s.get("updated"), "status": s.get("status"), "cards": len(done),
                        # (when it was last worked on: a file's mtime also changes when it is ended or learnt from later)
                        "worked": max([c.get("done_at") or 0 for c in s.get("cards", [])] + [s.get("created") or 0]),
                        "score": round(sum(scores) / len(scores), 2) if scores else None,
                        "types": sorted({c["spec"]["type"] for c in done})})
        return out

    def _search_alive(self, sid, card):
        """Whether a preparing card's photo search still runs: in this process, or in the one its stamp names (the other
        server sharing this folder: alive, and stamped less than FINDING_STALE ago)."""
        if self.finding.get((sid, card["n"]), _GONE) == card.get("created"):
            return True
        f = card.get("finding")
        if not isinstance(f, dict) or _now() - (f.get("at") or 0) >= FINDING_STALE or f.get("pid") == os.getpid():
            return False
        try:
            pid = int(f.get("pid"))
            if pid <= 0:
                return False
            os.kill(pid, 0)
        except PermissionError:  # (it lives, as another user's)
            return True
        except (OSError, TypeError, ValueError, OverflowError):
            return False
        return True

    def _drop_dead(self, s):
        """Remove a last picture card whose photo search died with the server that ran it (lock held). True if one went."""
        last = s["cards"][-1] if s["cards"] else None
        if last and last["state"] == "preparing" and not self._search_alive(s["id"], last):
            s["cards"].pop()
            return True
        return False

    def _unstick(self, sid):
        """The session, without a picture card whose photo search died with the server that ran it (the page then
        offers to ask the teacher for the next card)."""
        with self.de.lock:
            s = self.session(sid)
            dropped = self._drop_dead(s)
            if dropped:
                self._save(s)
        if dropped:  # (Tandem's index of its cards no longer lists it)
            self._indexed(sid)
        return s

    def _public(self, s):
        return {k: v for k, v in s.items() if k != "dossier"} | {"thread": self.thread(s["id"])}

    def thread(self, sid):
        if is_container(sid):  # (Teacher mode's cards: its teacher hears how they went)
            return f"ag:{self.de.profile.get('id')}"
        return f"pg:{self.de.profile.get('id')}:{sid}"

    def new(self, req):
        sid = dt.datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:4]
        minutes = req.get("minutes") if req.get("minutes") in (10, 20, 30, 45, 60) else 30
        # Sessions left without a wrap-up end first (the Learner Mind learns from them in the background), and what they
        # showed is noted at once, so the new teacher's dossier has it even before that's done: the two newest files, and
        # any open one from the last 30 days (the maintainer rewrites an ended session's file when it has learnt from it,
        # maybe hours later, so the newest files aren't always the last sessions). (Read before the new one is saved.)
        for i, old in enumerate(self.sessions()):
            if old["status"] == "open" and old["cards"] >= 2 and (i < 2 or (old.get("created") or 0) >= _now() - 30 * 86400):
                self.end(old["id"], quiet=True)
                self._note(old["id"])
        with self.de.lock:
            s = {"id": sid, "title": "", "focus": str(req.get("focus") or "")[:300], "minutes": minutes,
                 "created": _now(), "status": "open", "cards": [], "memo": None,
                 "dossier": self.dossier(str(req.get("focus") or "")[:300])}
            self._save(s)
        return self._public(s)

    def _note(self, sid):
        """A session's finished cards in one line in the mind's inbox (no Claude): "not yet consolidated" until the
        maintainer has learnt from the session."""
        try:
            s = self.session(sid)
            done = [c for c in s["cards"] if c.get("state") == "done" and c["spec"]["type"] not in META]
            text = "; ".join(f"{c['spec']['type']} \"{c['spec'].get('title') or ''}\": {(c.get('result') or {}).get('summary') or ''}"
                             for c in done[-6:])
            if text:
                self.de.mind.observe("teacher", "pg:" + sid, "session", f"Playground \"{s.get('title') or 'untitled'}\" left open: {text}",
                                     key=f"pg-note:{sid}:{len(s['cards'])}")
        except (LookupError, RuntimeError, OSError) as e:
            print(f"playground: couldn't note {sid} ({e})")

    def rename(self, sid, title):
        with self.de.lock:
            s = self.session(sid)
            s["title"] = re.sub(r"\s+", " ", str(title or "")).strip()[:80]
            self._save(s)
            return {"title": s["title"]}

    def delete(self, sid):
        if is_container(sid):  # (its thread is the teacher's whole conversation: server.py would drop it)
            raise ValueError("These are your teacher's cards: they stay with your conversation.")
        with self.de.lock:
            path, img, trash = self._path(sid), self.dir / "img" / sid, self.dir / ".trash"
            if path.exists():
                trash.mkdir(parents=True, exist_ok=True)
                shutil.move(str(path), str(trash / path.name))
            if img.exists():  # (also when only the pictures are left: a photo search that outlived its session)
                trash.mkdir(parents=True, exist_ok=True)
                shutil.move(str(img), str(trash / f"img-{sid}-{int(_now())}"))
            self.clock_path(sid).unlink(missing_ok=True)
            self.teachers.pop(sid, None)
        return {"ok": True, "thread": self.thread(sid)}

    def reopen(self, sid):
        with self.de.lock:
            s = self.session(sid)
            s["status"] = "open"
            s["memo"] = None  # what follows is distilled again when it ends
            s["active"], s["tick_at"] = 0, _now()  # continuing is a new stretch of work: the clock starts again
            self._save(s)
            return self._public(s)

    # -- cards -------------------------------------------------------------------

    def add_card(self, sid, spec, again=None):
        """A card the teacher wrote: checked, then added (its pictures are found in the background). With "replace": true
        it takes the place of the card that's open, under the same number; with none open it's simply a new card.
        again: {sid, n, ref} when it's an earlier card of Tandem's done again (agentic.again): its photos are copied while
        their files exist (else found again), and the card says what it is a copy of."""
        if isinstance(spec, str):
            try:
                spec = json.loads(spec)
            except ValueError as e:
                raise CardError(f"the block isn't valid JSON ({e})")
        replace = isinstance(spec, dict) and spec.pop("replace", False) is True
        # A stored card done again, from before its seconds were checked: an odd one goes (the page's default stands).
        if again and isinstance(spec, dict) and spec.get("type") in SECONDS:
            try:
                _seconds(spec, "seconds", *SECONDS[spec["type"]])
            except CardError:
                spec.pop("seconds")
        spec = check_card(spec)
        if is_container(sid) and spec["type"] in META:  # (no clock, no minutes, no wrap: the teacher steers in the chat)
            raise CardError(f"a {spec['type']} card has no place here: in Tandem you steer in the chat, so say it there")
        if again is None:  # a card the model wrote never names files of its own (a repeat's are its stored card's)
            wants = [spec.get("image")] if spec["type"] == "picture" else spec.get("images") if spec["type"] == "picture_story" else None
            for w in wants or []:
                if isinstance(w, dict):
                    for k in FOUND_FIELDS:
                        w.pop(k, None)
        with self.de.lock:
            s = self.session(sid)
            self._drop_dead(s)  # a card whose photo search died with the server goes: the teacher sends this one instead
            last = s["cards"][-1] if s["cards"] else None
            if last and last["state"] == "preparing" and replace:
                raise CardError(f"card {last['n']} is still finding its photo: try again when it's on the canvas")
            if last and last["state"] in ("open", "preparing") and not replace:
                raise CardError(f"card {last['n']} ({last['spec']['type']}) is still open: wait until the learner submits it, "
                                "then the app tells you how it went " + ("(use replace_card to change it)" if is_container(sid) else
                                                                         "(or send it again with \"replace\": true to change it)"))
            if replace and is_container(sid) and not (last and last["state"] in ("open", "preparing")):
                # (Tandem's replace_card would report a new card as a changed one; the Playground's makes it a new card)
                raise CardError("no card is open to replace: use give_card for a new one")
            # The number of a new card: a container's never comes back (a dropped card's ref, in the teacher's notes,
            # must not come to mean another card), a Playground session's is the next one.
            new_n = (max(s.get("next_n") or 1, max((c["n"] for c in s["cards"]), default=0) + 1) if is_container(sid)
                     else len(s["cards"]) + 1)
            needs_pictures = spec["type"] in ("picture", "picture_story")
            if needs_pictures and again:  # (its photos, when they're all still there: copied under the new card's name)
                needs_pictures = not self._copy_pictures(spec, sid, new_n if not (last and last["state"] == "open" and replace) else last["n"])
            fields = {"spec": spec, "state": "preparing" if needs_pictures else "open", "skill": SKILL_OF[spec["type"]],
                      **({"again": again["ref"]} if again else {}), **({"again_by": again["by"]} if again and again.get("by") else {}),
                      # (whose search it is: the other server sharing this folder doesn't take it for a dead one)
                      **({"finding": {"pid": os.getpid(), "at": _now()}} if needs_pictures else {})}
            if last and last["state"] == "open":  # (replace: same number; rev makes the canvas paint it again)
                # What belonged to the card it replaces goes: a repeat's mark (fields bring it back when this is one
                # too), its saved drill (the new card isn't saved) and a search's stamp.
                for k in ("again", "again_by", "drill", "finding"):
                    last.pop(k, None)
                last.update(fields, rev=(last.get("rev") or 0) + 1)
                card, n = last, last["n"]
            else:
                n = new_n
                card = {"n": n, "created": _now(), **fields}
                s["cards"].append(card)
                if is_container(sid):
                    s["next_n"] = n + 1
            if s["status"] == "ended":  # going on after the end: distilled again when it ends, and the clock starts again
                s["memo"] = None
                s["active"], s["tick_at"] = 0, _now()
            s["status"] = "open"
            if not s.get("title") and spec["type"] == "plan":
                s["title"] = spec.get("title", "")[:80]
            self._save(s)
            if needs_pictures:  # (marked before the lock goes, or a request in between would take it for a dead search)
                self.finding[(sid, n)] = card.get("created")
        if needs_pictures:
            threading.Thread(target=self._find_pictures, args=(sid, n), daemon=True).start()
        self._publish(sid, n=n, state=card["state"])
        self._indexed(sid)
        return {"card": card}

    def _indexed(self, sid):
        """A Tandem container changed: the teacher's index of its cards (agentic/cards.md) is written again."""
        if is_container(sid) and getattr(self.de, "agentic", None):
            self.de.agentic.write_index()

    def _copy_pictures(self, spec, sid, n):
        """A card done again: its photos copied to this session's folder as card n's (lock held). False when one is
        missing (the card then finds its photos again, as a new one does: the spec's found fields are dropped)."""
        wants = [spec.get("image")] if spec["type"] == "picture" else list(spec.get("images") or [])
        srcs = []
        for w in wants:  # (each a card picture of this learner's, as the page would be served it: never any other file)
            f = w.get("file") if isinstance(w, dict) else None
            try:
                p = self.image_path(f) if isinstance(f, str) and not f.startswith("drills/") else None
            except LookupError:
                p = None
            srcs.append(p if p and p.is_file() else None)
        if not wants or not all(srcs):
            for w in wants:
                for k in FOUND_FIELDS:
                    if isinstance(w, dict):
                        w.pop(k, None)
            return False
        folder = self.dir / "img" / sid
        folder.mkdir(parents=True, exist_ok=True)
        for i, (w, p) in enumerate(zip(wants, srcs)):
            dest = folder / f"{n}-{i}.jpg"
            shutil.copyfile(p, dest)
            w["file"] = f"{sid}/{dest.name}"
        return True

    def submit(self, sid, n, result, rev=None):
        """The learner finished card n (rev: the version of it they did, as the page had it): keep how it went, and what
        it shows (evidence, mistakes)."""
        if not isinstance(result, dict):
            raise ValueError("A result is an object.")
        with self.de.lock:
            s = self.session(sid)
            card = next((c for c in s["cards"] if c["n"] == n), None)
            if not card:
                raise LookupError("No such card.")
            # A card replaced in place keeps its number: a result for the version before it isn't this card's.
            if rev is not None and str(rev) != str(card.get("rev") or 0):
                raise RuntimeError("Your teacher changed this card meanwhile, so that answer was for the earlier version. "
                                   "Do the new one on the canvas.")
            if card["state"] == "done":
                return {"card": card}
            if card["state"] == "left":  # (Tandem: set aside unfinished meanwhile; Do it again sets it again)
                raise RuntimeError("This card was set aside, so that answer wasn't kept. Do it again to work on it.")
            if card["state"] != "open":
                raise RuntimeError("This card isn't ready yet." if self._search_alive(sid, card) else
                                   "This card's photo search stopped (the app was restarted): ask your teacher for the next card.")
            card["result"] = _clean_result(result)
            if card["spec"]["type"] == "dialogue":  # (run on the Speak page, away from the canvas: its time counts here)
                rec = str((card["result"].get("answers") or {}).get("record") or "")
                mins = (self.de._read_session(rec) or {}).get("minutes") if re.fullmatch(r"[\w-]{1,40}", rec) else None
                if isinstance(mins, (int, float)) and s["status"] == "open":
                    s["active"] = round((s.get("active") or 0) + min(float(mins), 90) * 60, 1)
            card["state"] = "done"
            card["done_at"] = _now()
            # (a card done again may be remembered: no evidence of their level, as a drill done again; so is one saved
            # while open and done from Saved first; asked first, so a repeat saved open gets its first attempt too)
            self._record(card, f"playground {sid} #{n}", again=self._saved_tried(sid, card) or bool(card.get("again")))
            if card["spec"]["type"] == "wrap":
                s["status"] = "ended"
            self._save(s)
        if card["spec"]["type"] == "wrap":
            self._learn(sid)
        self._publish(sid, n=n, state="done")
        self._indexed(sid)
        return {"card": card}

    def _saved_tried(self, sid, card):
        """Card (just done) was saved while open: its result becomes its drill's first attempt, as save_drill makes a
        done card's, so its first try from Saved is a repeat. True when it was tried from Saved first: then this is the
        card done again. (lock held)"""
        try:  # (Saved's file unreadable: the card is still taken, as a first try)
            d = card.get("drill") and self.drills()
        except RuntimeError:
            return False
        drill = d and next((x for x in d["items"] if x["id"] == card["drill"] and (x.get("from") or {}).get("sid") == sid
                            and x["from"].get("n") == card["n"]), None)
        if not drill:
            return False
        if drill["attempts"]:
            return True
        if isinstance(card["result"].get("score"), (int, float)):
            drill["attempts"].append({"ts": card.get("done_at"), "score": card["result"]["score"]})
            self.de._write(self.dir / "drills.json", d)
        return False

    def _record(self, card, src, again=False):
        """What a finished card shows about the learner: a skill estimate, the topics they missed (and, for topics they
        have missed before, the ones they got right), mistake cards. again: a card done before, whose answers they may
        remember, so it's no evidence of their level: only its mistake cards are kept."""
        r, spec = card["result"], card["spec"]
        score = r.get("score")
        if spec["type"] in ("roleplay", "dialogue"):  # its debrief (deutsch._do_debrief) already kept the evidence, mistakes and cards
            self.de.log("playground", f"{spec.get('title')} · {spec['type']}" + (f" · {round(score * 100)}%" if isinstance(score, (int, float)) else ""), src=src)
            return
        st = self.de.state()
        skill = SKILL_OF.get(spec["type"])
        if skill == "sprechen" and (r.get("answers") or {}).get("written"):  # (described in writing: it shows their writing)
            skill = "schreiben"
        # (a card done again: its model answer, corrections and right answers were seen, so no estimate from it, an
        # assessed one's band included, and below no topic missed or got right)
        if skill and not again and isinstance(r.get("band"), (int, float)) and r["band"] > 0:
            self.de._evidence(st, skill, float(r["band"]), src)
        elif skill and not again and isinstance(score, (int, float)):
            # A graded card at its level: well done shows that level, a weak result a bit below it. An easy card done well
            # shows nothing new (a warm-up below their level mustn't pull the estimate down). Only what the score has above
            # guessing counts: picking from two options is half right by chance, so half right shows nothing. "Done well"
            # for the easy card is the raw score: 8 of 10 on Richtig/Falsch is only 0.6 above chance, yet a stronger
            # learner's warm-up, not a sign they're weaker.
            from deutsch import LEVELS
            base = LEVELS.index(spec["level"]) + 1.5
            now_band = self.de.skill_bands(st).get(skill) or 0
            luck = _chance(spec)
            known = (score - luck) / (1 - luck)
            if known > 0 and not (score >= 0.75 and base < now_band):
                self.de._evidence(st, skill, base * (1 if known >= 0.75 else 0.85 if known >= 0.5 else 0.7), src)
        # Each topic once per card, whether it came as a missed topic or an error's topic; filed under the point
        # Claude's assessment named for it, when it is one the learner's level offers (else the topic decides).
        ids = self.de.point_ids(st)
        for e in r.get("errors") or []:
            e["point"] = self.de._point(e, ids)
        point, level = {}, {}
        for e in r.get("errors") or []:
            if e.get("topic") and e["point"]:
                point.setdefault(e["topic"], e["point"])
            if e.get("topic") and e.get("level"):
                level.setdefault(e["topic"], e["level"])
        wrong = [] if again else list(dict.fromkeys([e["topic"] for e in r.get("errors") or [] if e.get("topic")] + list(r.get("missed_topics") or [])))
        for topic in wrong:  # (a later level's than theirs: counted apart, not a weakness: _mistake's free)
            self.de._mistake(st, topic, point=point.get(topic), level=level.get(topic), free=True)
        for topic in dict.fromkeys(t for t in ([] if again else r.get("right_topics") or []) if t not in wrong):
            self.de._mistake(st, topic, ok=True)
        self.de.save(st)
        if r.get("errors") and st["settings"]["auto_cards"]:
            self.de._mistake_cards(r["errors"], src, lambda said: {"task": spec.get("title")})
        # (src: which session, so Teacher mode can tell its own cards, which the canvas reports, from the Playground's)
        self.de.log("playground", f"{spec.get('title')} · {spec['type']}" + (f" · {round(score * 100)}%" if isinstance(score, (int, float)) else ""), src=src)

    # -- pictures ----------------------------------------------------------------

    def _preparing(self, s, n, born):
        """Card n of session s, if it is still the one a photo search started for (made at `born`) and still waits for
        it: meanwhile it may have been dropped (by the other server) and its number given to another card."""
        return next((c for c in s["cards"] if c["n"] == n and c.get("created") == born and c["state"] == "preparing"), None)

    def _find_pictures(self, sid, n):
        born = _GONE  # (until its card is read: then nothing matches it)
        try:
            s = self.session(sid)
            card = next(c for c in s["cards"] if c["n"] == n)
            born = card.get("created")
            spec = card["spec"]
            wants = [spec["image"]] if spec["type"] == "picture" else spec["images"]
            # A replaced card (rev) gets files of its own: the same name would be the same URL, and the page would go on
            # showing the old photo from its cache (a day) while the answer is graded against the new one.
            # And each search its own token: one that outlived its card (a reset gave the number to a new card) must
            # never write over the new card's photo.
            stem = (f"{n}r{card['rev']}" if card.get("rev") else str(n)) + "-" + uuid.uuid4().hex[:6]
            found = [self.picture(sid, w, f"{stem}-{i}", card=spec) for i, w in enumerate(wants)]
            with self.de.lock:
                s = self.session(sid)
                card = self._preparing(s, n, born)
                if not card:  # (not this search's card any more: nothing to show)
                    return
                if spec["type"] == "picture":
                    card["spec"]["image"] = {**card["spec"]["image"], **found[0]}
                else:
                    card["spec"]["images"] = [{**w, **f} for w, f in zip(card["spec"]["images"], found)]
                card.pop("finding", None)
                card["state"] = "open"
                self._save(s)
            self._publish(sid, n=n, state="open")
            self._indexed(sid)
        except Exception as e:  # no picture fits: the card goes, and the teacher is asked for another
            with self.de.lock:
                try:
                    s = self.session(sid)
                    card = self._preparing(s, n, born)
                    if not card:  # (only this search's card goes, never another that has its number now)
                        return
                    s["cards"].remove(card)
                    if is_container(sid):  # (Tandem's teacher hears of it from the store, whether or not a canvas is open:
                        # agentic.py's open_card section, and the canvas's one message, claimed so only one window sends it)
                        s["failed"] = [*(s.get("failed") or [])[-4:], {"n": n, "type": card["spec"]["type"], "title": str(card["spec"].get("title") or "")[:80],
                                                                         "error": str(e)[:200], "at": _now(), "told": False}]
                    self._save(s)
                except Exception:  # the session or the profile is gone
                    return
            self._publish(sid, n=n, state="failed", error=str(e))
            self._indexed(sid)  # (Tandem's index of its cards no longer lists it)
        finally:
            with self.de.lock:  # (only this search's own mark: a new card with its number has its own)
                if self.finding.get((sid, n), _GONE) == born:
                    del self.finding[(sid, n)]

    def picture(self, sid, want, stem, card=None):
        """A photo from Wikimedia Commons that shows `want` and fits the card (`card`: its task and questions, which the
        learner answers from the photo): searched, the candidates downloaded, Claude picks one that fits the whole
        exercise and describes it; when none does, one more search with the query Claude suggests.
        {file, credit, license, source, description}; RuntimeError when none fits."""
        if self.de.closed:
            raise RuntimeError("This profile was removed; nothing was saved.")
        folder = self.dir / "img" / sid
        folder.mkdir(parents=True, exist_ok=True)
        context = _card_context(card)
        query, tried, last = want["query"], [], ""
        for attempt in range(2):
            tried.append(query)
            out, path, c = self._pick(folder, {**want, "query": query}, stem, context)
            if path:
                final = folder / f"{stem}.jpg"
                path.replace(final)
                return {"file": f"{sid}/{final.name}", "credit": c["credit"], "license": c["license"], "source": c["source"],
                        "description": out.get("description", "")}
            last = (out or {}).get("why") or ""
            better = str((out or {}).get("better_query") or "").strip()[:80]
            if not better or better.lower() in (q.lower() for q in tried):
                break
            query = better
        raise RuntimeError(f'no photo found that fits the card (searched: {"; ".join(tried)})' + (f": {last}" if last else ""))

    def _pick(self, folder, want, stem, context):
        """One search: candidates downloaded, Claude's pick. (Claude's answer, the picked file or None, its candidate)."""
        # Commons ranks old paintings first for a plain query: photo-flavoured queries come first, a few candidates
        # from each in turn, and titles that look like artworks (a painter, a 16th-century date) are skipped.
        words = want["query"].split()
        # (Commons matches every word: shorter queries come after, in case the full one finds nothing.)
        queries = dict.fromkeys((want["query"] + " photo", want["query"], " ".join(words[:3]), " ".join(words[:2]) + " photo", " ".join(words[:2])))
        found = []
        for q in queries:  # one search at a time, and no more than needed (Wikimedia limits bursts)
            found.append([c for c in _commons(q) if not ARTWORK.search(c["title"])])
            if sum(map(len, found)) >= 12:
                break
        cands, seen = [], set()
        for rank in range(10):
            for res in found:
                if rank < len(res) and res[rank]["source"] not in seen:
                    seen.add(res[rank]["source"])
                    cands.append(res[rank])
        if not cands:
            return {"why": f'no photo found for "{want["query"]}"', "better_query": ""}, None, None
        files = []
        for i, c in enumerate(cands[:8]):
            path = folder / f".cand-{stem}-{i}.jpg"
            try:
                _download(c["thumb"], path)
                files.append((path, c))
            except (OSError, ValueError, http.client.HTTPException):
                continue
        if not files:
            raise RuntimeError("the photos couldn't be downloaded")
        listing = "\n".join(f"{i}: {p.name} — {c['title']}" for i, (p, c) in enumerate(files))
        try:
            out = claude_json.ask(f"Wanted: {want['want']} (search: {want['query']})\n{context}\nCandidates (files in the working folder):\n{listing}",
                                  PICK_SCHEMA, PICK_SYSTEM, model="sonnet", effort="low", cwd=str(folder),
                                  tools=["Read"], allow=[f"Read(/{folder}/**)", f"Read(/{folder.resolve()}/**)"], timeout=240)
            pick = out.get("pick")
            if isinstance(pick, int) and 0 <= pick < len(files):
                path, c = files[pick]
                keep = folder / f".pick-{stem}.jpg"
                path.replace(keep)
                return out, keep, c
            return out, None, None
        finally:  # the candidates not picked
            for p, _ in files:
                p.unlink(missing_ok=True)

    def image_path(self, rel):
        """The file of a card's picture (`<sid>/<n>-<i>.jpg`, or drills/<id>-<i>.jpg), inside this learner's folder."""
        if not re.fullmatch(r"(drills/)?[\w-]+/?[\w.-]+\.jpg", rel or "") or ".." in rel:
            raise LookupError("No such picture.")
        base = self.dir / ("drills" if rel.startswith("drills/") else "img")
        path = (base / rel.split("/", 1)[1] if rel.startswith("drills/") else base / rel).resolve()
        if not str(path).startswith(str(base.resolve())) or not path.exists():
            raise LookupError("No such picture.")
        return path

    # -- assessing free answers --------------------------------------------------

    def assess(self, req):
        spec, answer = req.get("spec") or {}, str(req.get("answer") or "").strip()
        if not answer:
            raise RuntimeError("There's nothing to assess yet.")
        t = spec.get("type")
        spoken = SKILL_OF.get(t) == "sprechen" and not req.get("written")  # (a picture can be described in writing too)
        what = ("a speech-recognition transcript of what they said" + (f" in {req['secs']} seconds" if req.get("secs") else "") +
                "; recognition sometimes restores a small ending they got wrong (einen, -n, -en), so a correct ending in it "
                "isn't proof they said it: don't credit it as a strength") \
            if spoken else "what they wrote"
        task = {k: v for k, v in spec.items() if k not in ("image", "images")}
        pics = [spec["image"]] if t == "picture" and spec.get("image") else spec.get("images") or []
        prompt = (f"The task (a Playground card):\n{json.dumps(task, ensure_ascii=False, indent=1)}\n\n" +
                  ("".join(f"Picture {i + 1} shows: {p.get('description', '')}\n" for i, p in enumerate(pics)) + "\n" if pics else "") +
                  (f"Extra for this answer: {req['note']}\n\n" if req.get("note") else "") +
                  self.de.point_menu() + f"The learner's answer:\n{answer[:8000]}")
        focus = [*(spec.get("focus") or []), *([spec["topic"]] if isinstance(spec.get("topic"), str) else []), spec.get("title") or ""]
        b = self.de.mind.brief("assess", [f for f in focus if isinstance(f, str)])
        if b:
            prompt = f"What the course knows about the learner (ids for memory_refs):\n{b}\n\n{prompt}"
        level = self.de.level_label(self.de.state())
        out = claude_json.ask(prompt, ASSESS_SCHEMA, ASSESS_SYSTEM.format(level=level, what=what), model="sonnet", effort="low")
        sid = str(req.get("sid") or "")
        src = f"pg:{sid}" if re.fullmatch(r"[\w-]{1,40}", sid) else "pg:drill" if req.get("drill") else "pg"
        # A session's cards count once per item; each drill attempt (or a card outside both) counts on its own.
        key = None if src.startswith("pg:") and src != "pg:drill" else f"{src}:{req.get('drill') or ''}@{uuid.uuid4().hex[:8]}"
        self.de._mind("take", out, src, "assess", w=0.5, key=key)
        return out

    # -- memories ----------------------------------------------------------------

    def memories(self):
        """What the teacher remembers, in the Playground's old shape ({items: [{id, kind, text, created, src}]}), read
        from the Learner Mind: its live items, and tentative ones only once they're likely."""
        items =[x for x in self.de.mind.items() if x["status"] == "stable" or x["confidence"] >= 0.45]
        return {"items": [{"id": x["id"], "kind": OLD_KIND.get(x["type"], x["type"]), "text": x["text"],
                           "created": _ts(x["created"]), "updated": _ts(x["updated"]), "status": x["status"],
                           "src": next((e["src"].split(":", 1)[-1] for e in x["evidence"] if e["src"].startswith("pg:")), None)}
                          for x in items]}

    def forget(self, mid):
        self.de.mind.forget(mid)
        return self.memories()

    def end(self, sid, quiet=False):
        if is_container(sid):  # (Teacher mode's cards have no end: the conversation goes on)
            raise ValueError("Your teacher's cards have no end: the conversation goes on.")
        with self.de.lock:
            s = self.session(sid)
            s["status"] = "ended"
            self._save(s)
        if not (s.get("memo") or {}).get("done"):
            self._learn(sid)
        return {} if quiet else self._public(s)

    def _learn(self, sid):
        """The session ended: the Learner Mind's maintainer learns from it in the background (mind.py, an ingest job
        that is retried until it succeeds; the session's memo is set once it has)."""
        try:
            self.de.mind.enqueue("ingest", "pg:" + sid, delay=INGEST_DEBOUNCE)
        except Exception as e:  # (as DeutschAPI._learn: never fails the submit or new() it is part of, which already saved)
            self._publish(sid, memo={"error": str(e)})

    def ingest_record(self, sid):
        """What the Learner Mind's maintainer reads about a finished session (mind.py _record): its cards since the last
        time it was learnt from, the teacher's proposed memories; None when
        there's nothing new (an ended session is then done)."""
        if is_container(sid):  # (Teacher mode's cards: its conversation's own ingest covers them)
            return None
        try:
            s = self.session(sid)
        except LookupError:
            return None
        if (s.get("memo") or {}).get("done") or not s["cards"]:
            return None
        lines = []
        upto = s.get("distilled") or 0  # cards learnt from before the session was continued
        last_n = max(c["n"] for c in s["cards"])  # the cards the maintainer is shown: those added meanwhile aren't
        # Learnt from only up to the card before the first one not finished: a card left open at End is read again, done,
        # once the session is continued (the record's key says how far, so that reading isn't taken for this one).
        done_upto = min([c["n"] - 1 for c in s["cards"] if c["n"] > upto and c["state"] != "done"] or [last_n])
        for c in s["cards"]:
            if c["n"] <= upto:
                continue
            spec, r = c["spec"], c.get("result") or {}
            line = f"{c['n']}. {spec['type']} · {spec.get('title')} · {spec.get('level')}"
            if c["state"] == "done":
                line += f" — {r.get('summary') or ''}"
                errs = [e for e in r.get("errors") or [] if e.get("wrong")]
                if errs:
                    line += "\n   errors: " + "; ".join(f"'{e['wrong']}' → '{e.get('right')}'" + (f" ({e['topic']})" if e.get("topic") else "") for e in errs[:6])
                if r.get("missed_topics"):
                    line += "\n   missed: " + ", ".join(r["missed_topics"])
            else:
                line += f" — not finished ({c['state']})"
            if spec["type"] == "wrap":
                mems = [m for m in spec.get("memories") or [] if m.get("kind") not in NOT_LEARNED]  # (a card from before)
                if mems:
                    line += "\n   The teacher's proposed memories: " + "; ".join(f"[{m['kind']}] {m['text']}" for m in mems)
            lines.append(line)
        if not lines:  # nothing since it was last learnt from: an ended session is done
            self._ingested(sid, last_n, None, None, done_upto)
            return None
        head = f"\"{s.get('title') or 'untitled'}\", {dt.datetime.fromtimestamp(s['created']).date()}" + \
            (f", focus: {s['focus']}" if s.get("focus") else "") + f", {round((s.get('active') or 0) / 60)} of {s.get('minutes') or 30} min, {s['status']}"
        return {"key": f"pg:{sid}@{last_n}" + ("" if done_upto == last_n else f"~{done_upto}"), "label": f"Playground: {s.get('title') or sid}",
                "raw": str(self._path(sid)), "text": head + "\n" + "\n".join(lines),
                "after": lambda res, title: self._ingested(sid, last_n, res, title, done_upto)}

    def _ingested(self, sid, last_n, res, title, done_upto=None):
        """The maintainer has learnt from the session's cards up to last_n (finished up to done_upto: the rest it reads
        again once they are): its memo, and a title if it had none."""
        with self.de.lock:
            try:
                s = self.session(sid)
            except LookupError:
                return
            s["distilled"] = max(s.get("distilled") or 0, last_n if done_upto is None else done_upto)
            # Continued (or given more cards) while it was at it: that part is learnt from when it ends, or now if it
            # has already ended again.
            more = any(c["n"] > last_n for c in s["cards"])
            if s.get("status") == "ended" and not more:
                res = res or {}
                s["memo"] = {"done": _now(), "added": res.get("added", 0), "updated": res.get("updated", 0) + res.get("merged", 0),
                             "evidence": res.get("evidence", 0), "asked": res.get("asked", 0), "removed": res.get("deprecated", 0)}
            if not s.get("title") and title:
                s["title"] = title[:80]
            self._save(s)
            again = s.get("status") == "ended" and more
        self._publish(sid, memo=s.get("memo"))
        if again:
            self._learn(sid)

    # -- drills ------------------------------------------------------------------

    def drills(self):
        d = self._read(self.dir / "drills.json", {"items": []})
        d.setdefault("items", [])
        return d

    def save_drill(self, req):
        """Keep a card to do again: from a session (sid, n) or as it is (spec)."""
        with self.de.lock:
            if req.get("sid"):
                s = self.session(req["sid"])
                card = next((c for c in s["cards"] if c["n"] == req.get("n")), None)
                if not card:
                    raise LookupError("No such card.")
                if card["state"] == "preparing":
                    raise RuntimeError("This card isn't ready yet: its photo is still being found.")
                spec = json.loads(json.dumps(card["spec"]))
            else:
                spec = check_card(req.get("spec"))
            if spec["type"] in META:
                raise ValueError("This card steers a session; it can't be a drill.")
            if self.de.closed:
                raise RuntimeError("This profile was removed; nothing was saved.")
            d = self.drills()
            # (this version of the card: one replaced since keeps its number, and is another card; a drill saved
            # before versions were kept has no rev, and matches a card that was never replaced)
            drill = req.get("sid") and next((x for x in d["items"] if (f := x.get("from") or {}).get("sid") == req["sid"]
                                             and f.get("n") == req["n"] and (f.get("rev") or 0) == (card.get("rev") or 0)), None)
            if drill:
                if card.get("drill") != drill["id"]:
                    card["drill"] = drill["id"]
                    self._save_quiet(s)
                return {"drill": drill, "existing": True}
            did = "d" + uuid.uuid4().hex[:8]
            for i, im in enumerate([spec.get("image")] if spec["type"] == "picture" else spec.get("images") or []):
                if im and im.get("file"):  # a copy: the drill keeps its picture when the session goes
                    src = self.image_path(im["file"])
                    dst = self.dir / "drills" / "img" / f"{did}-{i}.jpg"
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(src, dst)
                    im["file"] = f"drills/img/{did}-{i}.jpg"
            skill = SKILL_OF[spec["type"]]
            drill = {"id": did, "spec": spec, "type": spec["type"], "skill": skill, "category": CATEGORY.get(skill, "grammar"),
                     "level": spec["level"], "title": spec.get("title"), "focus": spec.get("focus") or [],
                     "saved": _now(), "attempts": [], "from": {"sid": req["sid"], "n": req["n"], "rev": card.get("rev") or 0} if req.get("sid") else None}
            # The session's own result is the first attempt (a card saved open gets it when it's done: _saved_tried).
            if req.get("sid") and card.get("state") == "done" and isinstance((card.get("result") or {}).get("score"), (int, float)):
                drill["attempts"].append({"ts": card.get("done_at"), "score": card["result"]["score"]})
            d["items"].insert(0, drill)
            self.de._write(self.dir / "drills.json", d)
            if req.get("sid"):  # (the card says it's saved when its canvas is opened again: its bookmark filled)
                card["drill"] = did
                self._save_quiet(s)
            return {"drill": drill}

    def delete_drill(self, did):
        with self.de.lock:
            d = self.drills()
            gone = next((x for x in d["items"] if x["id"] == did), None)
            d["items"] = [x for x in d["items"] if x["id"] != did]
            self.de._write(self.dir / "drills.json", d)
            src = (gone or {}).get("from") or {}
            if src.get("sid"):  # (its card isn't marked saved any more, while its session is still there)
                try:
                    s = self.session(src["sid"])
                    card = next((c for c in s["cards"] if c["n"] == src.get("n")), None)
                    if card and card.get("drill") == did:
                        card.pop("drill", None)
                        self._save_quiet(s)
                except (LookupError, RuntimeError):
                    pass
            if re.fullmatch(r"d[0-9a-f]{8}", did or ""):  # its copied pictures go with it (save_drill's drills/img/<id>-<i>.jpg)
                for p in (self.dir / "drills" / "img").glob(f"{did}-*.jpg"):
                    p.unlink(missing_ok=True)
        self._indexed(str(src.get("sid") or ""))  # (a teacher's card no longer saved: its index line drops the mark)
        return {"ok": True}

    def drill_attempt(self, did, result):
        with self.de.lock:
            d = self.drills()
            drill = next((x for x in d["items"] if x["id"] == did), None)
            if not drill:
                raise LookupError("This drill doesn't exist (any more).")
            result = _clean_result(result or {})
            drill["attempts"].append({"ts": _now(), "score": result.get("score")})
            drill["attempts"] = drill["attempts"][-30:]
            drill["last"] = result
            self.de._write(self.dir / "drills.json", d)
            # (a first try is a repeat too when its session card is done: one saved open before _saved_tried, or with no
            # score to keep as an attempt)
            src, card = drill.get("from") or {}, None
            if len(drill["attempts"]) == 1 and src.get("sid"):
                try:
                    card = next((c for c in self.session(src["sid"])["cards"] if c["n"] == src.get("n")), None)
                except (LookupError, RuntimeError):
                    pass
            again = len(drill["attempts"]) > 1 or bool(card and card.get("drill") == did and card.get("state") == "done")
            self._record({"spec": drill["spec"], "result": result}, f"drill {did}", again=again)
        return {"drill": drill}

    # -- the teacher -------------------------------------------------------------

    def teacher(self, sid):
        """The assistant's profile for this session's thread (assistant.py): its prompt and context."""
        t = self.teachers.get(sid)
        if not t:
            t = self.teachers[sid] = Teacher(self, sid)
        return t

    def _bring_back(self, cards, tandem=False):
        """What the learner half-knows: last session's misses, mistake cards due, the words they keep forgetting, their
        weakest drills. The teacher opens a session by retrieving these. tandem: for Tandem's teacher, whose own cards
        are the ag- containers (sessions() leaves them out): its last day of cards and their last Playground session, each
        said whose it was, and a saved card with the address that opens it."""
        out, now = [], _now()
        gate, res = self.de.gate_level(self.de.state()), self.de._level_resolvers()
        later = lambda e: self.de._above_level(self.de.error_level(e.get("point"), e.get("topic"), e.get("level"), res)[0], gate)
        newest = lambda xs: max((s for s in xs if s["cards"]), key=lambda s: s.get("worked") or 0, default=None)
        day = lambda ts: dt.datetime.fromtimestamp(ts or 0).date().isoformat()
        if tandem:
            every = self.sessions(hidden=True)
            mine, theirs = newest(s for s in every if is_container(s["id"])), newest(s for s in every if not is_container(s["id"]))
            lasts = ([(mine, f"Your cards of {day(mine.get('worked'))}")] if mine else []) + \
                    ([(theirs, f"Their last Playground session ({day(theirs.get('worked'))}, with the Playground teacher)")] if theirs else [])
        else:
            last = newest(self.sessions())
            lasts = [(last, "Last session")] if last else []
        for last, label in lasts:
            try:
                full = self.session(last["id"])
            except LookupError:
                full = {"cards": []}
            for c in full["cards"]:
                r = c.get("result") or {}
                errs = [e for e in r.get("errors") or [] if isinstance(e, dict) and e.get("wrong") and e.get("right") and not later(e)]  # (a later level's: not now)
                if c.get("state") == "done" and (errs or (isinstance(r.get("score"), (int, float)) and r["score"] < 0.75)):
                    detail = "; ".join(f"{e['wrong']} → {e['right']}" + (f" ({e['topic']})" if e.get("topic") else "") for e in errs[:4])
                    out.append(f"- {label}, {c['spec']['type']} \"{c['spec'].get('title') or ''}\": " + (detail or (r.get("summary") or "")[:200]))
        due = sorted((c for c in cards.values() if c.get("kind") == "mistake" and c.get("curated") and not c.get("suspended")
                      and c.get("due") and c["due"] <= now and self.de.reviewable(c)), key=lambda c: c.get("due") or 0)[:10]
        out += [f"- Mistake card due: {c.get('front')} → {c.get('back')}" + (f" ({c['topic']})" if c.get("topic") else "") for c in due]
        words = sorted((c for c in cards.values() if c.get("kind") == "word" and (c.get("lapses") or 0) > 0),
                       key=lambda c: -(c.get("lapses") or 0))[:15]
        if words:
            out.append("- Words they keep forgetting: " + ", ".join(f"{c.get('de')} ({c.get('en')})" for c in words))
        drills = [d for d in self.drills()["items"] if d.get("attempts")]
        weak = sorted((d for d in drills if isinstance(d["attempts"][-1].get("score"), (int, float))), key=lambda d: d["attempts"][-1]["score"])[:3]
        out += [(f"- Weak saved card: {d['spec'].get('title')} ({d['spec']['type']}; open_page #/de/drills/{d['id']})" if tandem else
                 f"- Weak saved drill: {d['spec'].get('title')} ({d['spec']['type']})") + f", last {round(d['attempts'][-1]['score'] * 100)}%"
                for d in weak if d["attempts"][-1]["score"] < 0.75]
        return out

    def _coverage(self, st, done_word="Completed"):
        """What the course has taught them, unit by unit (the scope rule in PG_PROMPT keeps cards inside it): the units
        they completed with their grammar, the current one with the steps done, and the next units' grammar, which they
        haven't been taught. done_word: what a unit whose Check passed is called (Tandem's teacher: "Check passed", since
        a unit is done there only once the teacher says so)."""
        de = self.de
        line = lambda u: f"{de.meta[u]['level']} unit {de.meta[u]['n']} ({u}), {de.meta[u]['title']}"
        gram = lambda u: "; ".join(g["title"] for g in (de.unit(u) or {}).get("grammar", [])) or "—"
        done = [u for u in de.order if de.unit_status(st, u)["mastered"]]
        cur = de.current_unit(st)
        if cur in done:  # the whole course mastered: current_unit() gives the last unit, which isn't in progress
            cur = None
        ahead = [u for u in de.order[de.order.index(cur) + 1:] if u not in done][:4] if cur else []
        out = ["Course coverage: what they have been taught (words and grammar of each unit are in units/<id>.json):",
               *([f"- {done_word}: {line(u)}: {gram(u)}" for u in done] or [f"- {done_word}: no units yet"])]
        if cur:
            s = de.unit_status(st, cur)
            out.append(f"- In progress: {line(cur)}: {gram(cur)} (steps done: {', '.join(s['done']) or 'none yet'}; "
                       "its grammar counts as taught only once its grammar step is done)")
        if ahead:
            out.append("- Not taught yet (the next units, so beyond their scope): " + " | ".join(f"{line(u)}: {gram(u)}" for u in ahead))
        return out

    def dossier(self, focus=""):
        """What the teacher knows about the learner when a session starts (kept with the session, so the system prompt
        stays the same all session and its Claude process isn't restarted). What the course remembers is the Learner
        Mind's brief for the teacher (focused on the session's focus), with what was noticed but not yet consolidated."""
        de = self.de
        st = de.state()
        cards = de.cards()
        ov = de.overview(st)
        sk = ov["skills"]
        names = {"hoeren": "listening", "lesen": "reading", "schreiben": "writing", "sprechen": "speaking",
                 "wortschatz": "vocabulary", "grammatik": "grammar"}
        from deutsch import band_name
        cur = ov["current"]
        mind = de.mind.brief("teacher", [focus] if focus else ())
        past = [s for s in self.sessions() if s["cards"]][:6]
        known = de._known_words(120)
        out = [
            f"Name: {de.profile.get('name')}. Today: {dt.date.today().isoformat()}.",
            f"Level: {ov['level_label']}. Current unit: " + (f"{cur['level']} unit {cur['n']}, {cur['title']} ({cur['title_en']})" if cur else "none"),
            "Skill estimates (from their work): " + ", ".join(f"{names[k]} {band_name(sk.get(k) or 0)}" for k in names) +
            f"; {sk.get('words_known', 0)} words known (their cards stable 3+ weeks in review).",
            "",
            *self._coverage(st),
            "",
            "What they get wrong now, by grammar point or kind of mistake (recent mistakes weigh more; 'lately' is their last tries on it; "
            "as recorded: the topics it was noted as): " + ("; ".join(
                f"{m['topic']} ({m['n']}× in all" + (f", lately {m['lately']['wrong']} of {m['lately']['of']} wrong" if m.get("lately") else "") +
                (f"; as recorded: {', '.join(m['labels'][:3])}" if m.get("labels") else "") + ")"
                for m in ov["mistakes"]) or "none recorded"),
            f"Review cards: {ov['cards']['due']} due, {ov['cards']['mistakes']} mistake cards.",
            f"Study time: {ov['hours']['total']} h in all, about {ov['hours']['per_day']} min a day lately.",
            "Recent activity: " + ("; ".join(f"{r.get('type')}: {r.get('detail')}" for r in ov["recent"][:10]) or "none"),
            "Words they have met, in review (a sample): " + (", ".join(known) or "almost none yet"),
            "",
            "To bring back (open the session with these, see the rules):",
            *(self._bring_back(cards) or ["- nothing yet"]),
            "",
            "What the course knows about them, only what helps teach them German (shared with their tutor and the other parts of the course; one line per "
            "item with its id, labelled firm / tentative, tentative ones are hypotheses to check; \"not yet consolidated\" "
            "lines were noticed lately and not checked yet):",
            mind or "- nothing yet: this is your first session together. Find out how they learn.",
            "",
            "Their last Playground sessions:",
            *([f"- {dt.datetime.fromtimestamp(s['created']).date()}: {s['title'] or 'untitled'} — {s['cards']} cards ({', '.join(s['types'])})"
               + (f", average {round(s['score'] * 100)}%" if s["score"] is not None else "") for s in past] or ["- none"]),
            f"\nThe list of what the course knows is as of this session's start; the whole of it, always current, is "
            f"{de.prog}/mind/index.md. Read it again when the app tells you it changed.",
            f"You may Read their progress files under {de.prog}/ (state.json, cards.json, sessions/, writing/, playground/) "
            f"and the course under {de.root}/ (syllabus.json, units/<id>.json) when you need details.",
        ]
        return "\n".join(out)


MIND_MARK = "What the course knows about them, only what helps"  # the dossier's Learner Mind section (dossier())
COVERAGE_MARK = "Course coverage:"  # the dossier's list of what they've been taught (_coverage())


class _NoSkills:
    """The tutor's wiring for the Playground teacher, without the skill for explainer cards: the teacher's cards are ```card
    blocks on its canvas, and a ```explainer block in a session would go nowhere."""
    EXTRA_TOOLS = ""
    CLI_ARGS = ()

    def __init__(self, tutor):
        self._tutor = tutor

    def __getattr__(self, name):
        return getattr(self._tutor, name)

    def read_rules(self):
        return [r for r in self._tutor.read_rules() if not r.startswith("Skill(")]


class Teacher:
    """The assistant's profile for a Playground thread: the Playground teacher's system prompt, the learner's tutor
    settings (read rules, environment), and the page context like the German teacher's."""

    roleplays = {}

    def __init__(self, pg, sid):
        self.pg, self.sid = pg, sid
        self.de = pg.de
        self.tutor = _NoSkills(pg.de.tutor)
        self.root = pg.de.root

    @property
    def cwd(self):
        return self.de.cwd

    def system_prompt(self):
        try:
            s = self.pg.session(self.sid)
        except LookupError:
            s = {"dossier": self.pg.dossier(), "minutes": 30}
        else:
            # A session begun before the Learner Mind (or before its course coverage) has an older dossier: its teacher
            # gets today's, once, when it next starts.
            stale = lambda d: MIND_MARK not in d or COVERAGE_MARK not in d
            if stale(s.get("dossier") or ""):
                with self.de.lock:
                    s = self.pg.session(self.sid)
                    if stale(s.get("dossier") or ""):
                        s["dossier"] = self.pg.dossier(s.get("focus") or "")
                        self.pg._save(s)
        st = self.de.state()
        lvl, _ = self.de.learner_level(st)
        lang = st["settings"]["explain_lang"]
        lang = {"en": "English", "de": "simple German"}.get(lang) or ("English" if lvl in ("A1", "A2") else "English or simple German")
        return (PG_PROMPT.replace("{mind_blocks}", MIND_BLOCKS).replace("{catalog}", CATALOG).replace("{dossier}", s.get("dossier") or "")
                .replace("{lang}", lang).replace("{minutes}", str(s.get("minutes") or 30))
                .replace("{clock}", str(self.pg.clock_path(self.sid))).replace("{levels}", str(self.de.root / "levels.json")))

    def context_block(self, context, label, mode, old, rp_line=""):
        return self.de.context_block(context, label, mode, old, rp_line)

    def roleplay_line(self, rp, prev, n, start=False):
        return ""


# ----------------------------------------------------------------------------- helpers

def _clean_result(r):
    """A card's result as the page reports it, kept within bounds."""
    from deutsch import LEVELS
    out = {}
    if isinstance(r.get("score"), (int, float)):
        out["score"] = max(0.0, min(1.0, float(r["score"])))
    if isinstance(r.get("band"), (int, float)):
        out["band"] = max(0.0, min(len(LEVELS) + 0.99, float(r["band"])))  # 1 = A1 … the top level's 5.99
    out["summary"] = str(r.get("summary") or "")[:1500]
    for k in ("answers", "feedback", "choice", "secs", "fix"):
        if r.get(k) is not None:
            out[k] = r[k]
    if r.get("time_up") is True:  # (its clock ran out and checked it: Tandem's canvas leaves the submitting to the learner)
        out["time_up"] = True
    out["missed_topics"] = [str(t)[:60] for t in (r.get("missed_topics") or [])][:12]
    out["right_topics"] = [str(t)[:60] for t in (r.get("right_topics") or [])][:12]
    out["errors"] = [{k: str(e.get(k) or "")[:300] for k in ("wrong", "right", "why", "topic", "point") if k != "point" or e.get("point")}
                     for e in (r.get("errors") or []) if isinstance(e, dict)][:12]
    if len(json.dumps(out, ensure_ascii=False)) > 60000:  # a runaway answer: keep the verdict, drop the details
        out.pop("answers", None)
        out.pop("feedback", None)
    return out


def _commons(query):
    """Photos on Wikimedia Commons for `query`: [{title, thumb, source, credit, license}]."""
    url = "https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode({
        "action": "query", "format": "json", "generator": "search", "gsrnamespace": 6, "gsrlimit": 10,
        "gsrsearch": f"filetype:bitmap {query}", "prop": "imageinfo", "iiprop": "url|mime|extmetadata|size", "iiurlwidth": 960})
    data = {}
    for attempt in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=20) as r:
                data = json.loads(r.read().decode())
            break
        except urllib.error.HTTPError as e:  # 429: too many requests; wait as asked, then try again
            if e.code != 429 or attempt == 2:
                return []
            try:
                wait = float(e.headers.get("Retry-After") or 3)
            except ValueError:
                wait = 3
            time.sleep(min(10, wait))
        except (OSError, ValueError, http.client.HTTPException):
            return []
    out = []
    for p in sorted((data.get("query") or {}).get("pages", {}).values(), key=lambda p: p.get("index", 99)):
        info = (p.get("imageinfo") or [{}])[0]
        if info.get("mime") != "image/jpeg" or not info.get("thumburl") or (info.get("width") or 0) < 500:
            continue
        meta = info.get("extmetadata") or {}
        # (Commons gives the author as HTML: tags off, and entities read, so "&amp;" isn't shown as such)
        artist = html.unescape(re.sub(r"<[^>]+>", "", (meta.get("Artist") or {}).get("value", ""))).strip()
        out.append({"title": p.get("title", "").removeprefix("File:"), "thumb": info["thumburl"],
                    "source": info.get("descriptionurl") or "", "credit": artist[:120] or "Wikimedia Commons",
                    "license": html.unescape((meta.get("LicenseShortName") or {}).get("value", ""))})
    return out


def _download(url, path, limit=6_000_000):
    time.sleep(0.2)  # gently: Wikimedia limits bursts
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=30) as r:
        data = r.read(limit + 1)
    if len(data) > limit or data[:3] != b"\xff\xd8\xff":  # JPEG only: the pictures are served as image/jpeg
        raise OSError("not a picture")
    Path(path).write_bytes(data)
