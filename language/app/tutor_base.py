"""The German tutor's (deutsch._Tutor) Claude Code settings and context block.

Eszett's assistant threads ("de", "de:<id>", "pg:...", "ag:<id>") run Claude Code with the settings below:
  ENV, AUTH_KEYS, USER_SETTINGS    the Claude Code environment, and which sign-in keys of ~/.claude/settings.json it gets
  COMPACT                          the /compact command (with its instructions) the assistant's Summarize sends
  sections_of, context_block       the page's context as an <app-context> block, only what changed since the last message
"""
import hashlib
import json
import re
from pathlib import Path

USER_SETTINGS = Path.home() / ".claude" / "settings.json"

# The only keys of ~/.claude/settings.json the tutor's Claude Code gets (its auth); never logged or returned.
AUTH_KEYS = ("env", "awsCredentialExport", "awsAuthRefresh", "apiKeyHelper", "modelOverrides", "availableModels")
ENV = {"CLAUDE_CODE_DISABLE_CLAUDE_MDS": "1", "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1",
       "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1", "CLAUDE_CODE_DISABLE_BUNDLED_SKILLS": "1"}

CONTEXT_CHARS = 8000                                # the app-context block's cap

TIMER_KEYS = ("timer_secs", "elapsed_secs")         # a running clock in the context: whole minutes, so a tick isn't a change
DROP_KEYS = ("ts", "timestamp", "updated", "now")   # timestamps in the context: never a change

# A first context line per special mode: the German tutor has none, so it always passes mode "" and no line is added.
MODES = {}

# Summarize: Claude Code's /compact with instructions (measured: without them the summary kept the hint planned next for an
# unanswered quiz item, which gave its key away, and the learner can open the summary in the drawer).
COMPACT = ("/compact This summary is the tutor's only memory of the conversation, and the learner can read it in the app. Keep what "
           "they worked on, asked and understood, their weak spots, and what they want next. For anything still open (an "
           "exercise, quiz or test item not answered yet, a drill or exercise set not finished), in every section including the "
           "next step: never write its answer, which options are right, wrong or ruled out, or what the next hint will say or "
           "point at. Name the item, what they have tried and how many hints they have had, nothing more; for a role-play not debriefed "
           "yet, its mode, the scenario and every specific you invented as the character (names, numbers, constraints) and what "
           "they said, with no assessment of it.")


def readable(data, depth=0):
    """The page's context as text lines for the model: `key: value`, nested blocks indented, text with
    newlines (code, output) fenced."""
    out, pad = [], "  " * depth
    for k, v in (data.items() if isinstance(data, dict) else ()):
        if v is None or v == "" or v == [] or v == {}:
            continue
        key = pad + str(k).replace("_", " ")
        if isinstance(v, bool):
            out.append("%s: %s" % (key, "yes" if v else "no"))
        elif isinstance(v, dict):
            out.append(key + ":")
            out += readable(v, depth + 1)
        elif isinstance(v, list):
            if all(isinstance(x, (str, int, float)) and "\n" not in str(x) for x in v) and sum(len(str(x)) for x in v) <= 100:
                out.append("%s: %s" % (key, ", ".join(map(str, v))))
            else:                                  # numbered, so "picked: 2" lines up with the options
                out.append(key + ":")
                for i, x in enumerate(v, 1):
                    if isinstance(x, dict):
                        sub = readable(x, depth + 2)
                        out += ([pad + "  %d. " % i + sub[0].lstrip()] + sub[1:]) if sub else []
                    else:
                        out.append(pad + "  %d. " % i + str(x).replace("\n", "\n" + pad + "     "))
        elif isinstance(v, str) and "\n" in v:
            fence = "~~~~" if "```" in v else "```"
            out += [key + ":", fence, v.rstrip("\n"), fence]
        else:
            out.append("%s: %s" % (key, v))
    return out


def canonical(v):
    return json.dumps(v, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def digest(v):
    return hashlib.sha256(canonical(v).encode()).hexdigest()


def steady(v):
    """A context value without what ticks: timestamps dropped, a running timer in whole minutes."""
    if isinstance(v, dict):
        out = {}
        for k, x in v.items():
            if k in DROP_KEYS:
                continue
            if k in TIMER_KEYS and isinstance(x, (int, float)) and not isinstance(x, bool):
                out[k[:-len("secs")] + "minutes"] = int(x // 60)
            else:
                out[k] = steady(x)
        return out
    return [steady(x) for x in v] if isinstance(v, list) else v


def sections_of(context):
    """The page's context as named sections ({name: value}); None when they switched it off. A value
    that isn't a dict of sections (an old page) is one section."""
    if not isinstance(context, dict):
        return None
    return {str(k): steady(v) for k, v in context.items() if k != "timed"}


def context_block(sections, label, mode, old, rp_line="", cap=None):
    """The app-context block for this message -> (block or "", kind, sections sent, sections gone, hashes).
    cap: its length at most (CONTEXT_CHARS by default; Teacher mode's carries the course and its plan too).
    kind: "full" (no hashes yet in this session: all of it), "changes" (only the sections whose hash differs,
    plus a line naming the unchanged and the removed ones), "unchanged" (one short line), "off" (they
    switched it off: only the mode and role-play lines, if any, and the stored hashes stay). A block past the cap is
    cut: the sections that didn't fit whole keep their old hashes (and aren't among those sent), so they go again with
    the next message."""
    mode_line = ([MODES[mode]] if mode in MODES else []) + ([rp_line] if rp_line else [])
    if sections is None:
        return ("<app-context>\n%s\n</app-context>" % "\n".join(mode_line) if mode_line else ""), "off", [], [], None
    hashes = {k: digest(v) for k, v in sections.items()}
    sent = [k for k in sections if old.get(k) != hashes[k]] if old else list(sections)
    gone = [k for k in old if k not in sections]
    kind = "full" if not old else "changes" if sent or gone else "unchanged"
    if kind == "unchanged" and mode in ("", "still") and not rp_line:
        return '<app-context unchanged="true"%s/>' % (' timed="on"' if mode else ""), kind, [], [], hashes
    head = mode_line + (["where: " + str(label)] if label and kind != "unchanged" else [])
    lines = head + readable({k: sections[k] for k in sent})
    if kind != "full":
        keep = [k.replace("_", " ") for k in sections if k not in sent]
        lines += (["Unchanged since my last message: " + ", ".join(keep)] if keep else []) + (
            ["No longer on screen: " + ", ".join(k.replace("_", " ") for k in gone)] if gone else [])
    block = defang("\n".join(lines))
    cap = cap or CONTEXT_CHARS
    if len(block) > cap:
        # A section that doesn't fit whole wasn't seen: it keeps the hash it had (or none), so the next message sends
        # it again rather than calling it unchanged.
        pos, cut = len("\n".join(head)), []
        for k in sent:
            pos += len("\n".join(readable({k: sections[k]}))) + 1
            if pos > cap:
                cut.append(k)
        for k in cut:
            if k in old:
                hashes[k] = old[k]
            else:
                hashes.pop(k, None)
        sent = [k for k in sent if k not in cut]
        block = block[:cap] + "\n… (cut)"
    return "<app-context>\n%s\n</app-context>" % block, kind, sent, gone, hashes


def defang(s):
    """Page text can't open or close the context block: a crafted address or file that ended it early would put its
    words after the block, where they read as the learner's own."""
    return re.sub(r"<(\s*/?\s*app-context)", "‹\\1", s, flags=re.I)
