# Eszett

Eszett is a self-paced German course for English speakers, from A1 to C1, with Claude as your tutor and
conversation partner. It runs on your own Mac, as a Mac app or in the browser: 64 units with words, grammar, reading,
listening, speaking and writing; spaced review of words and of your own mistakes; spoken conversations, with speech
recognition running locally on your Mac; writing corrected and scored by Claude; grammar explainers, cheat sheets and
an exam for each level. A Claude tutor sits beside every page and sees what you're working on.

The name is the German letter ß, *Eszett*, which no other language has.

## Features

- **The course**: 64 units across A1, A2, B1, B2 and C1, about 8,850 words (the units' and the word bank's), 131
  grammar points, 54 grammar explainer cards, a cheat sheet for each level, and an exam for each level in the format
  of the Goethe and telc exams.
- **A tutor beside every page**: a Claude German teacher that sees the page you're on and can make new explainer cards
  on anything you ask.
- **Spaced review** (FSRS-5) of words, phrases and the mistakes you make when speaking and writing, each mistake turned
  into a clear exercise first.
- **Speaking practice**: voice conversations with Claude (the unit's mission, free conversation, role-plays, describing
  a photo, shadowing, exam simulations), ending in a debrief. Speech recognition (Whisper) runs on your Mac.
- **Writing feedback**: unit and exam-style tasks, every error marked, the exam's criteria scored.
- **Grammar**: every grammar point with explanations and exercises, explainer cards and cheat sheets, and a daily
  **Grammar refresh** that brings the grammar of units you've passed back at spaced intervals.
- **The Learner Mind**: what Claude knows about you as a learner, read by every part of the course, which you can see
  and edit.
- **An offline dictionary** of about 97,000 German words from Wiktionary, with every form of every word.
- **Practice tests** you type up from a mock exam and upload, run timed and marked like the exam.
- **Profiles**, so several people can learn on one Mac.

**Tandem** (in the sidebar) puts a Claude teacher in charge: one long conversation that takes you
through the course step by step. The chat is the page, and the teacher opens the course's own pages beside it, hears
what you finished, writes extra exercise cards when the unit's aren't enough (all of them kept, to look back at or do
again), and marks a section done only once the course's own measure says you've reached its bar. It keeps its own
notes and reminders of what to come back to, and a daily plan made by a background model you choose in Settings; you
can read them on the Memories page and remove what you don't want. Your progress is shared with the manual course;
switch back any time, or reset Tandem in Settings. It uses more Claude usage than working through the course on your
own.

## Requirements

- **macOS**. Local speech recognition needs Apple Silicon.
- **Python 3.10+** (3.13 recommended). Nothing to `pip install` for the app itself: the server uses only the standard
  library, and the Markdown and syntax-highlighting libraries are vendored in `static/vendor/`.
- **[Claude Code](https://claude.com/claude-code)**: the `claude` CLI on your `PATH` and signed in (run `claude` once).
  It powers the tutor, the conversation partner, writing feedback, the Learner Mind and the exercises Claude writes,
  and uses your own Claude usage. Everything else works without it.
- **Optional**: an Azure Speech key, for natural neural voices (without one the app uses the Mac's voices).
- **Optional**: Node.js and npm, to build the Mac app and for some checks.

## Install and run

Clone the repository into a folder of any name:

```bash
git clone https://github.com/edvinhallvaxhiu/eszett.git
cd eszett
```

### In the browser

```bash
./run.sh                 # http://127.0.0.1:8766 (or the next free port; $PORT or --port to choose)
```

`run.sh` starts `app/server.py`, a standard-library HTTP server on 127.0.0.1, and opens the page in your browser
(`--no-browser` keeps it from opening a tab). The link it opens signs that browser in for Tandem, whose routes only the
app's own windows may call; in another browser, open `http://127.0.0.1:8766/?launch=<key>` with the key from
`notebooks/.eszett-key`.

### As a Mac app

`desktop/` wraps the app in an Electron window. Building it needs Node.js and npm, Pillow
(`python3 -m pip install pillow`, for the icon) and the Xcode Command Line Tools (`xcode-select --install`, for
`iconutil` and `codesign`).

```bash
cd desktop
./build.sh               # builds Eszett.app in desktop/dist/
./build.sh --install     # builds it and replaces /Applications/Eszett.app
```

The app is a window on this folder, not a copy: each launch starts `app/server.py` from the folder it was built from,
on port 8778 (so it can run beside `./run.sh` on 8766), and stops it on quit. Progress and the tutor's conversations
are shared with `./run.sh`; settings and the chat transcripts the panel shows are kept per window. The web app and the
server update with the folder, so rebuild only when `desktop/` changes, or after moving the folder (a `practiceDir` in
`~/Library/Application Support/Eszett/config.json` overrides the folder the app was built with). Server log:
`~/Library/Logs/Eszett/server.log`. (An app installed before it was called Eszett keeps its
`~/Library/Application Support/Language Hub/` folder, and `--install` removes the old `/Applications/Language Hub.app`.)

The first time you speak, macOS asks for the microphone; allow it (System Settings, Privacy & Security, Microphone, if
you said no).

## Optional setup

### Better voices

Everything German is read aloud: words, sentences, texts, and Claude in voice conversations. The app uses one of two
voices, chosen in **You, Settings, Voice**:

- **The Mac's voices** (free, offline). The built-in German voice is robotic; a Premium one is far better.
- **Azure Speech** neural voices (natural, in the cloud, free up to 500,000 characters a month). Used when a key is set
  up; the app falls back to the Mac's voice when Azure can't answer or the month's allowance is nearly used.

**A Premium Mac voice.** Open **System Settings, Accessibility, Spoken Content**; next to **System voice**, open the
menu and choose **Manage Voices...**; under **German**, download **Anna (Premium)**, or **Petra (Premium)** or
**Markus (Premium)** (about 300-500 MB each; Enhanced voices work too, Premium sounds best). Reload Eszett
(Cmd+R) and pick the voice in **You, Settings, Voice**; you don't need to make it the system voice. Settings shows a
reminder with these steps until a Premium or Enhanced German voice is installed.

**Azure neural voices.**

1. In the [Azure portal](https://portal.azure.com), **Create a resource, Speech** (Azure AI services). Pick a region
   (for example *West Europe*) and the **Free F0** pricing tier, then create it.
2. Open the resource, **Keys and Endpoint**; copy **Key 1** and the **Location/Region** (for example `westeurope`).
3. Save them in `~/.config/eszett/azure.env`, outside the repository so the key is never committed, and make
   the file readable only by you:

   ```bash
   mkdir -p ~/.config/eszett
   printf 'AZURE_SPEECH_KEY=<your key>\nAZURE_SPEECH_REGION=westeurope\n' > ~/.config/eszett/azure.env
   chmod 600 ~/.config/eszett/azure.env
   ```

   `AZURE_SPEECH_KEY` and `AZURE_SPEECH_REGION` in the environment work as well, and win over the file. (A key
   saved earlier in `~/.config/language-hub/azure.env`, the folder's old name, is still read.)
4. Reload the app (no restart needed: the key is read each time). **You, Settings, Voice** now lists the German neural
   voices (Germany, then Austria and Switzerland); `de-DE-KatjaNeural` is the default.

Each clip is cached in `language/.tts-cache/` by voice, speed, pitch and text, so a word or a text is paid for once.
A monthly guard stops at 450,000 characters, below F0's 500,000 (where Azure refuses rather than bills); change it
with `AZURE_SPEECH_MONTHLY_LIMIT`. Settings shows the month's use. The code: `language/app/tts.py`.

### Speech recognition

Voice mode hears you with [Whisper](https://github.com/openai/whisper) large-v3-turbo, running on the Mac's GPU (MLX),
verbatim so your mistakes are kept. Set it up once from the Speak page, or run:

```bash
sh language/tools/setup_voice.sh   # a Python environment in language/.voice/ with MLX Whisper, and the model
```

The model is about 1.6 GB, downloaded once into `~/.cache/huggingface`. Apple Silicon only.

### The offline dictionary

**Dictionary** (in the sidebar) is a German dictionary that works offline: about 97,000 words with their meanings,
example sentences, pronunciation, origin and related words, every verb's conjugation, every noun's cases and every
adjective's declension. Search by a German word, by any form of it (*ging* finds *gehen*, *Häuser* finds *Haus*), by
English (*train station*), or by a guess at the spelling (*Banhof* finds *Bahnhof*).

Cmd+K (Ctrl+K) opens the same search as a panel over any page: type a word, or select one on the page first, then
Enter to read its entry there and Cmd+Enter to open its full page. Words opened in one sitting are a history: Cmd+[ and
Cmd+] (or the arrows beside the box) go back and forward through them.

It is downloaded once: press **Download** on the Dictionary page, or run:

```bash
sh language/tools/setup_dictionary.sh   # builds language/.dict/dict.db
```

That fetches Wiktionary's German entries (about 100 MB) and builds `language/.dict/dict.db` (about 100 MB, SQLite),
which takes about a minute; the download is removed after. Run it again whenever you want newer data.
`DEUTSCH_DICT=/some/dir` keeps it elsewhere. The code: `language/app/dictionary.py`.

The data is [Wiktionary](https://en.wiktionary.org)'s, extracted by [kaikki.org](https://kaikki.org/dictionary/German/)
(Wiktextract), under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). The small sample the checks use
(`language/tools/fixtures/dictionary.jsonl`) is from the same source, under the same licence.

### Grammar videos (not included)

The app can show a short video on a grammar point's page when one is in `language/videos/<unit>/<grammar id>.mp4`
(or under `$ESZETT_VIDEOS`), with its timeline beside it (`<grammar id>.json`: title, length, scenes; see
`language/app/videos.py`). No videos are included in this repository; without them a grammar point simply has no video
row.

## Using it

| Page | What you do there |
| --- | --- |
| **Today** | The day's plan for your time budget (20-90 min): reviews due, the next step of your unit, the Grammar refresh (up to six questions on earlier grammar, while points are due), a conversation, listening or reading, writing. The road ahead with your hours and projected dates (the next level, B2, C1). |
| **Course** | The units by level, each level's exam, and its word bank. **Practice tests**: mock exams you type up as a file and upload, kept outside the repository; each part runs timed, is marked like the exam and counts for the level's exam ([format](language/docs/TESTS.md)). Each unit: **Words** (hear, see in use, type from English), **Grammar** (explanation, *See it explained* where an explainer card exists, exercises, *More practice* written by Claude), **Read & listen** (a dialogue or text read aloud, words clickable), **Sounds** (pronunciation, checked by speech recognition), **Speak** (a role-play mission), **Write** (corrected by Claude), **Check** (80% passes it and moves you on; the unit is clear once each skill meets its bar, shown under its title; **Test out** clears it at once: the Check, a short talk and a short text). **Find my level**: a short placement test (12 questions a level from A1, from the units' own items) that proposes the unit to start at and moves the course there only if you say yes. |
| **Review** | One spaced-repetition queue (FSRS-5) of words, phrases and your own mistakes from speaking and writing, answered by typing or, once speech recognition is set up, aloud (*Say it*, or Space). A **card editor** (Claude, in the background) turns each new mistake or phrase into a clear exercise first: the situation it came from, a task (say it in German, fill the gap, correct the sentence) and every accepted answer, checked like an exercise. It drops noise, merges repeats, and retires a mistake you've got right three times in a row (Hard counts as right) once its next review would be a week or more away (it comes back when you make it again). New cards are budgeted per day from the next days' forecast (Today shows the 14 days ahead), and a card forgotten again after three lapses is set aside, pointed at its rule, until you bring it back. A word you have never forgotten whose next review would be 100 days or more away leaves Review as **known for good** (it still counts as known, and comes back when you miss it elsewhere). Once a day, while you're away, a **tidy-up** merges cards that became the same exercise (one German sentence answers both, decided without Claude) and lets a phrase card practise a word it already holds, every change listed with Undo under *Cards*. A word you have known three weeks, from a level behind yours, is asked in turn **inside a sentence** of a later level, in the form the sentence needs (Settings: *Old words asked in sentences*). |
| **Vocabulary**, **Grammar** | Every word and every grammar point in one place, with practice; the grammar explainer cards (Claude can write more on anything you ask) and the cheat sheets. |
| **Practice** | **Speak** (voice conversations: the unit's mission, free conversation, role-plays, a photo to describe, shadowing, exam simulations, ending in a debrief), **Listen & read** (texts Claude writes at your level, and real German media), **Write** (unit and exam-style tasks, every error marked, the exam's criteria scored), the **Playground** (a session where a Claude teacher builds exercise cards on a canvas, one at a time, adapting to how you do) and **Saved** drills. |
| **You** | Progress (skill estimates, hours, mistake patterns), **Memories** (the Learner Mind: what Claude knows about you, read by every part of the course, which you can edit) and Settings. |

In voice conversations a Claude process per conversation (`claude -p`) answers, and the reply is spoken sentence by
sentence as it streams. Talk hands-free (it detects the end of your turn) or hold Space to talk; Space interrupts
Claude.

**Profiles.** The profile button at the bottom of the sidebar switches between learners, adds, renames or removes
one. Each profile has its own cards, units, conversations, texts, hours, settings, memories and tutor conversation; the
course and the speech recognition are shared. Each window remembers its profile; a new one asks who's learning when
there are several, and waits until one is chosen. Removing a profile moves its folder to
`language/content/profiles/.trash/`.

| Key | Where | Action |
| --- | --- | --- |
| Cmd/Ctrl+J | anywhere | Open or close the tutor |
| Cmd/Ctrl+K | anywhere | Look a word up in the dictionary |
| Space | voice conversations | Hold to talk; interrupts Claude |
| Space | Review | Start or stop saying the answer, once speech recognition is set up (the answer box empty) |
| 1-4 | Review | Grade a phrase or mistake card you grade yourself (words and rewritten exercises are graded from your answer); Enter takes the grade suggested |
| Cmd+[ / Cmd+] | Mac app | Back / forward |

## Privacy

Your progress stays on your Mac, in local files that are git-ignored or outside the repository:

| What | Where |
| --- | --- |
| Units, cards, conversations, texts, hours, memories (the first profile) | `language/content/progress/` |
| The other profiles' progress, and the list of profiles | `language/content/profiles/<id>/`, `language/content/profiles.json` |
| The tutor's conversations (Claude session ids) | `notebooks/.assistant-threads-language.json` |
| Claude Code's transcripts of every conversation with Claude (see below) | `~/.claude/projects/` |
| Speech recognition's environment and model; its warm-up clip | `language/.voice/`, `~/.cache/huggingface`, `language/app/.stt-warmup.pcm` |
| The Azure voice's cached clips and monthly use | `language/.tts-cache/` |
| The dictionary (a download, not your data: safe to delete and fetch again) | `language/.dict/` |
| Practice tests you uploaded (every profile's; your attempts are in your progress, `tests/`) | `~/.config/eszett/tests/`, or `$ESZETT_TESTS` |

Before the first save of each day, the small files of a learner's progress (`state.json`, `cards.json`, `vocab.json`
and the like) are copied to `backups/<date>/` in their progress folder; the last 14 days are kept. *Settings → Export my
progress* downloads the whole folder as one zip. The folders above are git-ignored (`git clean -x` deletes them): keep a
copy of `language/content/progress/` and `language/content/profiles/` with your own backups.

`DEUTSCH_PROGRESS=/some/dir` points the server elsewhere, to try things without touching your progress
(`ESZETT_TESTS=/some/dir` does the same for the practice tests).

What leaves your Mac, and where it goes:

- **Anthropic**: the tutor, the conversation partner, the Learner Mind and the exercises and feedback Claude writes send
  what you're working on (the page's context, conversation transcripts, your writing, your mistakes, the Learner Mind)
  to Anthropic through your own Claude Code sign-in (the `claude` CLI), using your Claude usage. Under each message to
  the tutor, a note says what was shared; click it to see exactly what was sent. The tutor can also search the web
  (WebSearch, any site) and open pages of Claude's and Anthropic's docs (WebFetch, those sites only).
- **Microsoft**: with an Azure key, the text the Azure voice reads aloud is sent to Azure Speech. Your key stays in
  `~/.config/eszett/azure.env`.
- **Wikimedia Commons**: the Speak page's picture mode and the Playground's picture cards search Wikimedia Commons and
  download the photos found (the search words go to Wikimedia); the chosen photos are kept with your progress.
- **Speech recognition** (Whisper) runs on your Mac; your voice is not sent anywhere.

Claude Code also keeps a transcript of every conversation with Claude (the tutor, the speaking partner and the one-shot
calls for feedback and exercises) under `~/.claude/projects/` on your Mac, as it does for any `claude` session; delete
them there if you don't want them kept.

The tutors run with only your sign-in from `~/.claude/settings.json` (its `env`, `apiKeyHelper` and the like): while the app
runs, those keys are copied into private files (0600) in your temp folder, `deutsch-tutor-settings-<pid>.json` and
`tandem-settings-<pid>-….json`. They are removed when the app quits, or, after a crash, when it starts again.

The server listens only on this Mac (127.0.0.1) and refuses requests from other websites, but it trusts every program
and every user on the Mac: don't run it on a shared machine account.

## Course content

The course content (units, word lists, grammar explanations, dialogues, exams, explainer cards and cheat sheets) was
written with Claude and is checked by automated checks, not by a qualified German teacher. Mistakes may exist. If
you find one, please [open an issue](https://github.com/edvinhallvaxhiu/eszett/issues).

## Development

Run the checks after changing the curriculum or the server:

```bash
for f in language/tools/check_*.py; do python3 "$f" || echo "FAILED: $f"; done
```

### How the tutor works

`app/assistant.py` keeps one headless `claude -p` process (stream-json in and out) for the conversation on screen.
The German teacher (`language/app/deutsch.py`) may read the course content and its own learner's progress only, uses
the grammar-card skill in `language/tutor-plugin/` to make explainer cards, and has WebSearch (any site) and WebFetch
limited to Claude's and Anthropic's docs (`DOCS` in `app/assistant.py`); nothing from your own Claude Code setup
reaches it except your sign-in keys (`language/app/tutor_base.py`). Each page describes itself in named sections;
every message starts with an `<app-context>` block holding **only the sections that changed** since your last message.

Conversations are threads: each learner has a teacher conversation (`de`, `de:<profile>`), and each Playground session
its own teacher (`pg:<profile>:<session>`). One Claude process runs at a time; switching conversations resumes the
other one's session (`--resume`). Session ids are kept in `notebooks/.assistant-threads-language.json`, so
conversations survive restarts. When a conversation pauses, the Learner Mind learns from it (`language/app/mind.py`).
Other Claude work (checking free answers, extra practice, readers, feedback) goes through one-shot
`claude -p --json-schema` calls (`language/app/claude_json.py`).

### Layout

| Path | |
| --- | --- |
| `app/server.py` | stdlib HTTP server on 127.0.0.1: static files, `/api/de/*`, the assistant, server-sent events |
| `app/assistant.py` | the headless Claude Code bridge: one conversation per thread |
| `language/app/profiles.py`, `language/app/deutsch.py` | the learners, and each one's course API (`/api/de/*`) and German teacher |
| `language/app/tutor_base.py` | the teacher's Claude Code environment, sign-in keys, compact command and `<app-context>` block |
| `language/app/srs.py`, `vocab.py`, `explainers.py` | FSRS scheduling, vocabulary, explainer cards |
| `language/app/mind.py` | the Learner Mind: what Claude knows about the learner, kept and maintained in the background, read by every part of the course |
| `language/app/testpacks.py`, `testbank.py` | practice tests: the upload format's check (also a command: `python3 language/app/testpacks.py FILE.json`), and the inventory, marking and attempts (`/api/de/tests…`) |
| `language/app/playground.py` | the Playground: a teacher session that builds exercise cards on a canvas, checked against its card catalog |
| `language/app/voice.py`, `stt_worker.py`, `tts.py`, `claude_json.py` | voice mode (the Whisper worker and the speaking partner), the Azure voice, one-shot structured Claude calls |
| `language/app/dictionary.py`, `videos.py` | the offline dictionary (and its build), the player's side of optional grammar videos |
| `language/static/js/*.js`, `language/static/*.css` | the pages, exercises, cards, microphone (`mic.js`) and styles |
| `language/content/` | the curriculum (units, word bank, exams, dialogues, explainers, cheat sheets, the kinds of mistake in `mistakes.json`), as JSON and HTML |
| `language/tools/check_*.py` | checks for the curriculum and the server modules |
| `static/index.html`, `static/js/main.js` | the page shell and its routes |
| `static/js/core.js`, `assistant.js`, `events.js` | router, API, icons, Markdown, UI helpers, the page-context registry; the assistant panel; the event stream |
| `static/theme.css` | the app's own neutral palette, light and dark |
| `static/app.css`, `static/learn.css` | `app.css` maps the app's roles (background, text, borders, accent) onto the palette and holds its one scale (control heights, corners, icons, type, the page column); the components |
| `static/vendor/` | third-party libraries (CodeMirror, DOMPurify, marked); see [NOTICE](NOTICE) |
| `desktop/` | the Electron wrapper and its build |

### Docs

- [language/docs/AGENTIC.md](language/docs/AGENTIC.md): Tandem, the teacher-led mode, and how it works
- [language/docs/AUTHORING.md](language/docs/AUTHORING.md): the content format, for writing or fixing units
- [language/docs/DESIGN.md](language/docs/DESIGN.md): the course's design and the reasoning behind it
- [language/docs/DIALOGUES.md](language/docs/DIALOGUES.md): guided dialogues
- [language/docs/TESTS.md](language/docs/TESTS.md): the practice-test upload format
  ([example](language/docs/example-test.json))
- [language/docs/ROADMAP.md](language/docs/ROADMAP.md): what comes next

## Licence

- **Code and course content** (`language/content/**`: units, dialogues, exams, cheat sheets, word bank,
  explainers): [MIT](LICENSE), copyright 2026 Edvin Hallvaxhiu.
- **Third-party parts** keep their own licences, listed in [NOTICE](NOTICE): the vendored libraries in
  `static/vendor/`, the Wiktionary sample in `language/tools/fixtures/`, photos fetched at runtime from Wikimedia
  Commons (each under its own licence, credited in the app), and Azure's voices when you use your own Azure key.

## Not affiliated

Eszett is an independent project. It is not affiliated with or endorsed by Anthropic, Microsoft, the
Goethe-Institut, telc or Coffee Break Languages. The exam formats are described in the app's own words, and the
course's own exams are original practice tests (the mock exams you upload are yours and stay outside the repository).
