// Deutsch · Speak: voice conversations with Claude. You talk; Whisper (on this Mac) hears you; Claude answers in German
// and its reply is spoken as it streams. Ends in a debrief: your mistakes, better phrases, a level estimate.
import { $, $$, esc, icon, ICONS, pageContext, toast, refreshBadges, store, apiHeaders, renderMarkdown, mayFocus, render as redraw, confirmDialog } from "/js/core.js";
import { de, job, onServer, speak, prefetch, stopSpeaking, sayBtn, refreshAzure, bandName, studyKind, busyStudying, diffWords, deThread, LEVELS, ownKey, hubTabs, fold, fmtDate, addedText, fmtDuration, hardBreaks, followEnd } from "./common.js";
import { voiceMeter } from "./voice-meter.js";
import { Mic, hear } from "./mic.js";
import { collapseRepeats, spokenMatch, SayMic } from "./saycheck.js";
import { imageUrl } from "./playground.js";

const SILENCE = { A1: 1700, A2: 1400, B1: 1100, B2: 950, C1: 900 };
// A hands-free turn heard early (mic.js onPause, onPause below): built, and off. In a room within about 20 dB of the
// voice (a fan, a hum) a soft afterthought ("… mit Milch. Bitte.") stayed under the level that tells mic.js the early
// copy holds the whole turn, and was dropped, though Whisper writes it from the whole clip (48 of 662 pairs in a
// re-check, none with the voice 24 dB or more over the room). Off until the rule asks for that margin (DESIGN.md):
// the microphone is given no onPause, and every clip is heard whole, as it always was.
const HEAR_EARLY = false;
const TOPICS = {
  A1: ["Mein Tag", "Essen und Trinken", "Meine Familie", "Hobbys", "Meine Stadt", "Das Wetter"],
  A2: ["Mein letzter Urlaub", "Meine Wohnung", "Arbeit und Schule", "Einkaufen", "Feste", "Gesundheit"],
  B1: ["Leben in der Stadt oder auf dem Land?", "Soziale Medien", "Reisen und Kulturen", "Umwelt im Alltag", "Traumberuf", "Ein Film, den ich mag"],
  B2: ["Künstliche Intelligenz und Arbeit", "Ist Homeoffice die Zukunft?", "Tempolimit auf der Autobahn?", "Wohnungsnot in Großstädten", "Wie viel Freiheit braucht Bildung?", "Fleisch teurer machen?"],
  C1: ["Grenzen der Meinungsfreiheit", "Macht Wohlstand glücklich?", "Gendergerechte Sprache", "Wissenschaft und Politik", "Brauchen wir noch Bargeld?", "Kunst im Zeitalter der KI"],
};
const ROLEPLAYS = {
  A1: [
    { title: "Im Café", setting: "You're in a café in Berlin and want a coffee and a cake. Ask what there is and pay.", role: "Mia, a friendly waitress in a Berlin café. Uses 'Sie'. Very simple sentences.", goals: ["Greet the waitress", "Order a drink", "Order something to eat", "Ask how much it is", "Say goodbye"], opener: "Hallo! Was möchten Sie trinken?", useful: ["Ich möchte einen Kaffee, bitte.", "Haben Sie Kuchen?", "Was kostet das?", "Zahlen, bitte!"] },
    { title: "Nach dem Weg fragen", setting: "You're lost near the station. Ask a passer-by how to get to the museum.", role: "Herr Lang, a helpful older man on the street. Uses 'Sie'. Slow, simple directions (links, rechts, geradeaus).", goals: ["Say excuse me", "Ask where the museum is", "Understand the way", "Thank him"], opener: "Ja, bitte? Kann ich Ihnen helfen?", useful: ["Entschuldigung, wo ist das Museum?", "Ist das weit?", "Links oder rechts?", "Vielen Dank!"] },
    { title: "Im Supermarkt", setting: "You need bread, milk and apples. Ask a shop assistant where things are.", role: "Jonas, a young shop assistant. Uses 'Sie'. Short sentences.", goals: ["Ask where the bread is", "Ask for milk", "Ask the price of apples", "Thank him"], opener: "Guten Tag! Suchen Sie etwas?", useful: ["Wo ist das Brot?", "Ich suche Milch.", "Was kosten die Äpfel?", "Danke schön!"] },
  ],
  A2: [
    { title: "Beim Arzt", setting: "You feel ill and call the doctor's surgery for an appointment, then explain what's wrong.", role: "Frau Becker, the receptionist at a GP practice. Polite, uses 'Sie', asks about symptoms and insurance.", goals: ["Ask for an appointment", "Describe your symptoms", "Agree on a time", "Spell your name"], opener: "Praxis Dr. Wolf, Becker am Apparat. Was kann ich für Sie tun?", useful: ["Ich hätte gern einen Termin.", "Ich habe Kopfschmerzen und Fieber.", "Seit gestern.", "Geht es auch morgen?"] },
    { title: "Wohnungsbesichtigung", setting: "You're viewing a flat. Ask about rent, extra costs, the neighbourhood and when you could move in.", role: "Herr Krüger, the landlord. Friendly but businesslike, uses 'Sie'.", goals: ["Ask about the rent", "Ask about extra costs (Nebenkosten)", "Ask about public transport", "Ask when the flat is free"], opener: "Guten Tag! Kommen Sie herein. Das ist das Wohnzimmer.", useful: ["Wie hoch ist die Miete?", "Sind die Nebenkosten inklusive?", "Wann ist die Wohnung frei?", "Gibt es eine Bushaltestelle in der Nähe?"] },
    { title: "Reklamation", setting: "The jacket you bought last week has a broken zip. Go back to the shop and ask for an exchange or your money back.", role: "Frau Yilmaz, a shop assistant. Helpful but first asks for the receipt.", goals: ["Explain the problem", "Say when you bought it", "Ask for an exchange or refund", "Agree on a solution"], opener: "Guten Tag, kann ich Ihnen helfen?", useful: ["Ich habe die Jacke letzte Woche gekauft.", "Der Reißverschluss ist kaputt.", "Kann ich sie umtauschen?", "Hier ist der Kassenbon."] },
  ],
  B1: [
    { title: "Eine Party planen", setting: "With a classmate, plan a farewell party for your teacher: when, where, food, a present, who does what (Goethe B1 Sprechen Teil 1).", role: "Lena, your classmate, 30, uses 'du'. Has her own ideas and sometimes disagrees, then compromises.", goals: ["Suggest a date and place", "React to her suggestions", "Agree on food and a present", "Split the tasks"], opener: "Hey! Wir müssen ja die Abschiedsparty für Frau Schulz planen. Hast du schon eine Idee, wann?", useful: ["Wie wäre es mit …?", "Das ist eine gute Idee, aber …", "Ich schlage vor, dass …", "Einverstanden!", "Wer kümmert sich um …?"] },
    { title: "Bewerbungsgespräch", setting: "A job interview for a position in an international company. Talk about your experience, strengths and why you want the job.", role: "Frau Dr. Neumann, HR manager. Professional, uses 'Sie', asks follow-up questions.", goals: ["Introduce yourself professionally", "Describe your experience", "Name a strength and a weakness", "Ask a question about the job"], opener: "Guten Tag, schön, dass Sie da sind. Erzählen Sie doch mal etwas über sich.", useful: ["Ich habe … Jahre Erfahrung in …", "Meine Stärke ist, dass …", "Mich interessiert an der Stelle besonders …", "Darf ich fragen, wie …?"] },
    { title: "Beschwerde beim Vermieter", setting: "The heating in your flat has been broken for a week. Call your landlord and insist on a repair.", role: "Herr Schmitt, the landlord, a bit evasive at first. Uses 'Sie'.", goals: ["Describe the problem and how long it's been", "Explain why it's urgent", "Ask for a concrete date", "Stay polite but firm"], opener: "Schmitt hier. Ja bitte?", useful: ["Ich rufe an, weil …", "Das ist schon seit einer Woche so.", "Ich muss Sie bitten, …", "Bis wann können Sie das reparieren lassen?"] },
  ],
  B2: [
    { title: "Diskussion: Tempolimit", setting: "A colleague thinks a speed limit on the Autobahn is pointless. Discuss it and try to convince them.", role: "Markus, 45, a colleague who drives a lot and is strongly against a speed limit. Argues well, uses 'du', native speed.", goals: ["State your position clearly", "Give two arguments with examples", "React to his counter-arguments", "Find common ground or a compromise"], opener: "Also ehrlich, ein Tempolimit bringt doch gar nichts. Oder siehst du das anders?", useful: ["Da muss ich dir widersprechen.", "Man darf nicht vergessen, dass …", "Einerseits …, andererseits …", "Ich gebe zu, dass …, trotzdem …"] },
    { title: "Gehaltsverhandlung", setting: "You've been in your job for two years and want a raise. Negotiate with your boss.", role: "Frau Albrecht, department head. Friendly but cost-conscious; offers alternatives (training, more holiday).", goals: ["Make your case with achievements", "Name a concrete figure", "Respond to her objections", "Reach an agreement"], opener: "Sie wollten mit mir sprechen? Setzen Sie sich doch.", useful: ["Ich möchte über mein Gehalt sprechen.", "In den letzten zwei Jahren habe ich …", "Ich halte eine Erhöhung von … für angemessen.", "Wäre es denkbar, dass …?"] },
    { title: "Vortrag halten", setting: "Give a 3-minute talk: 'Sollten Städte autofrei werden?' — structure it (introduction, pros and cons, your opinion, conclusion); then answer questions.", role: "An examiner who listens without interrupting, then asks two probing questions. Uses 'Sie'.", goals: ["Introduce the topic and your structure", "Present pros and cons", "Give and justify your opinion", "Answer the follow-up questions"], opener: "Sie haben drei Minuten. Bitte beginnen Sie, wann Sie bereit sind.", useful: ["In meinem Vortrag geht es um …", "Zunächst möchte ich …", "Ein wichtiges Argument dafür ist …", "Zusammenfassend lässt sich sagen, dass …"] },
  ],
  C1: [
    { title: "Moderation: Streit im Team", setting: "Two colleagues disagree about whether the team should move to a four-day week. As team lead you mediate: summarise both positions fairly, find out what's behind them and work towards a solution both can live with.", role: "Dr. Katrin Vogt, 52, head of controlling, sceptical of the four-day week (costs, customers), speaking also for her younger colleague Tim who is strongly for it. Uses 'Sie', precise and quick to spot weak arguments.", goals: ["Summarise both positions neutrally", "Ask about the interests behind them", "Weigh the arguments and name trade-offs", "Propose a compromise with concrete conditions", "Get her agreement to a next step"], opener: "Also, ich sage es gleich vorweg: Ich halte das Ganze für eine Schnapsidee. Aber bitte, Sie wollten vermitteln.", useful: ["Wenn ich Sie richtig verstehe, geht es Ihnen vor allem um …", "Lassen Sie uns kurz festhalten, worin wir uns einig sind.", "Was wäre für Sie die Mindestvoraussetzung, damit …?", "Ich schlage vor, dass wir zunächst …", "Unter der Bedingung, dass …, könnte ich mir vorstellen …", "Das ist ein berechtigter Einwand, allerdings …"] },
    { title: "Podiumsdiskussion: Wissenschaft und Politik", setting: "A panel discussion at a university: 'Sollte die Politik stärker auf die Wissenschaft hören?' You argue on the panel against a sharp-tongued journalist; the audience is academic.", role: "Jan Weiler, 48, a well-known political journalist who argues that experts have no democratic mandate. Witty, ironic, interrupts, quotes examples from the pandemic. Uses 'Sie', native speed and register.", goals: ["State and define your position precisely", "Support it with evidence and an example", "Refute or qualify his counter-arguments", "Concede a point without losing your line", "Close with a nuanced conclusion"], opener: "Mit Verlaub, aber Wissenschaftler sind nun mal nicht gewählt. Warum sollten ausgerechnet sie bestimmen, wo es langgeht?", useful: ["Da muss ich entschieden widersprechen.", "Das greift meines Erachtens zu kurz.", "Ich räume ein, dass …; daraus folgt aber nicht, dass …", "Nehmen wir als Beispiel …", "Entscheidend ist doch die Frage, ob …", "Alles in allem plädiere ich dafür, …"] },
    { title: "Referat mit Diskussion", setting: "Give a 5-minute seminar presentation on 'Mehrsprachigkeit als Chance für Unternehmen' — introduction with your structure, background, two or three key points with evidence, conclusion — then defend it in the discussion.", role: "Prof. Dr. Ursula Brandt, a lecturer in linguistics. Listens without interrupting, then asks two or three demanding questions about your sources, definitions and counter-examples. Uses 'Sie', academic register.", goals: ["Introduce the topic and outline your structure", "Present your key points with evidence", "Use clear transitions between parts", "Conclude with a summary and an outlook", "Answer her questions precisely"], opener: "Sie haben fünf Minuten. Bitte beginnen Sie, sobald Sie so weit sind.", useful: ["Im Folgenden möchte ich … erläutern.", "Damit komme ich zum zweiten Punkt.", "Wie aus der Studie von … hervorgeht, …", "Hier ist allerdings zu differenzieren:", "Abschließend lässt sich festhalten, dass …", "Das ist eine sehr gute Frage, die …"] },
  ],
};

// The composer's modes: what the box asks for, and what Start does with it (the topic may be left empty in each).
const MODES = {
  free: { label: "Conversation", ask: "What do you want to talk about?" },
  guided: { label: "Guided", ask: "A scene to rehearse, e.g. Beim Arzt" },
  thema: { label: "Thema", ask: "A Thema to talk about, e.g. Homeoffice" },
  picture: { label: "Picture", ask: "What the picture should show, e.g. a market" },
};
const LENGTH = { s: "5 min", m: "10 min", l: "15 min" };
const LENGTH_BY_LEVEL = { A1: "s", A2: "m", B1: "m", B2: "l", C1: "l" }; // (as the server's: longer as the level grows)
const HELP_LABEL = { task: "Task only", guide: "English help", model: "German help" };
const KIND_NAME = { mission: "Unit mission", guided: "Guided dialogue", free: "Conversation", roleplay: "Role-play", exam: "Prüfung", shadow: "Shadowing", thema: "Thema", picture: "Picture" };

/** A Commons photo's credit line: its author, its licence and a link to its page there (the licence asks for all three). */
const picCredit = (p) => [esc(p.credit || ""), esc(p.license || ""), p.source ? `<a href="${esc(p.source)}" target="_blank" rel="noopener">Wikimedia Commons</a>` : ""].filter(Boolean).join(" · ");

let current = null; // the running session's controller
let endedHere = null; // the session whose End & feedback this window pressed: its debrief is being read (Tandem: reading())
// The conversation this tab is in, so a reload comes back to it (voice/resume) instead of starting another.
const LIVE = "de.speak.live";
const liveGet = () => { try { return JSON.parse(sessionStorage.getItem(LIVE)); } catch { return null; } };
const liveSet = (v) => { try { v ? sessionStorage.setItem(LIVE, JSON.stringify(v)) : sessionStorage.removeItem(LIVE); } catch {} };

export async function render(view, sid, q) {
  current?.stop(); current = null;
  studyKind("speak");
  if (sid) return renderPast(view, sid);
  const params = new URLSearchParams(q || "");
  const [s, vs] = await Promise.all([de("state"), de("voice/status"), refreshAzure()]);
  if (params.get("mode")) return start(view, s, vs, Object.fromEntries(params));
  return lobby(view, s, vs, Object.fromEntries(params));
}

/* ======================= the lobby ======================= */
function lobby(view, s, vs, p = {}) {
  const lvl = s.level;
  const cur = s.current;
  const stt = vs.stt;
  // One level for every mode here: where they are, or the one they picked (until where they are moves on).
  const saved = store.get(ownKey("speak.level"), null);
  let shown = saved?.at === lvl && LEVELS.includes(saved.pick) ? saved.pick : lvl;
  // The mode, length and help last picked; a length picked at an earlier level gives way to the new level's default.
  let mode = MODES[store.get(ownKey("speak.mode"), "free")] ? store.get(ownKey("speak.mode"), "free") : "free";
  // ?show=<kind>[&level=][&topic=][&rp=]: the page set to one kind of conversation (Tandem's teacher, tandem_know.py
  // SPEAK_KINDS), shown and not kept as their choice; they press Start
  if (MODES[p.show]) mode = p.show;
  if (p.show && LEVELS.includes(p.level)) shown = p.level;
  const savedLen = store.get(ownKey("speak.len"), null);
  let len = savedLen?.at === lvl && LENGTH[savedLen.pick] ? savedLen.pick : LENGTH_BY_LEVEL[lvl] || "m";
  let help = HELP_LABEL[store.get(ownKey("speak.help"), "guide")] ? store.get(ownKey("speak.help"), "guide") : "guide";
  const opts = (o, on) => Object.entries(o).map(([k, v]) => `<option value="${k}"${k === on ? " selected" : ""}>${v.label || v}</option>`).join("");
  view.innerHTML = `<div class="page scroll fade-top"><div class="page-inner">
    <div class="page-head"><div><h1>Speak</h1></div>${hubTabs("Speak")}</div>
    <div id="stt-card"></div>
    <section class="lb-start">
      <form class="lb-composer" id="own-form">
        <input class="lb-composer-in" id="own-topic" placeholder="${esc(MODES[mode].ask)}" aria-label="Topic (optional)" autocomplete="off">
        <div class="lb-composer-bar"><select id="talk-mode" class="lb-level lb-mode" aria-label="Kind of session" title="Kind of session">${opts(MODES, mode)}</select>
          <span class="spacer"></span>
          <span id="help-wrap"${mode === "guided" ? "" : " hidden"}><select id="talk-help" class="lb-level" aria-label="Help" title="How much help each turn shows">${opts(HELP_LABEL, help)}</select></span>
          <select id="talk-len" class="lb-level" aria-label="Length" title="About how long">${opts(LENGTH, len)}</select>
          <select id="talk-level" class="lb-level" aria-label="Level" title="Level">${LEVELS.map((L) => `<option value="${L}">${L}</option>`).join("")}</select>
          <button class="btn primary" id="own-go">${ICONS.mic}Start</button></div></form>
      <div class="lb-suggest">${cur ? `<button class="fchip lb-mission" data-start="mission" data-unit="${cur.id}" title="Next: Unit ${cur.n}'s mission, at ${esc(cur.level)}"><span class="lb-dot"></span>Unit ${cur.n} mission<b class="de-text">${esc(cur.title)}</b></button>` : ""}<div class="chips" id="topic-chips"></div></div>
    </section>
    <div class="lb-modes">
      <button class="btn" data-start="shadow" id="tile-shadow">${ICONS.headphones}Shadowing</button>
      <button class="btn" data-start="exam" id="tile-exam">${ICONS.flag}Prüfung: Sprechen</button>
      <button class="btn lb-toggle" id="rp-toggle" aria-expanded="false" aria-controls="rp-wrap">${ICONS.users}Role-plays${ICONS.down}</button>
      <a class="btn ghost lb-end" href="#/de/settings">Voice settings</a>
    </div>
    <div class="lb-rp" id="rp-wrap" hidden><div class="rp-list" id="rp-list"></div></div>
    <div id="history"></div>
  </div></div>`;
  paintStt($("#stt-card"), stt);
  if (stt.state === "idle") de("voice/warm", {}).catch(() => {}); // load Whisper now, not on the first sentence
  const off = onServer((type, data) => {
    if (type === "voice.setup" || type === "voice.stt") de("voice/status").then((v) => paintStt($("#stt-card"), v.stt, data)).catch(() => {});
  });
  const go = (opts) => { location.hash = "#/de/speak?" + new URLSearchParams(opts).toString(); };
  $$("[data-start]", view).forEach((b) => b.onclick = () => go(b.dataset.unit ? { mode: b.dataset.start, unit: b.dataset.unit } : { mode: b.dataset.start, level: shown })); // (a mission keeps its unit's level)
  // Start (or a topic chip): the composer's mode, at its length and level, on the topic typed (or none: Claude picks one).
  const startWith = (topic) => go({ mode, ...(mode === "guided" ? { gen: 1, help } : {}), ...(topic ? { topic } : {}), level: shown, len });
  $("#own-form").onsubmit = (e) => { e.preventDefault(); startWith($("#own-topic").value.trim()); };
  $("#talk-mode").onchange = (e) => {
    mode = e.target.value; store.set(ownKey("speak.mode"), mode);
    $("#own-topic").placeholder = MODES[mode].ask;
    $("#help-wrap").hidden = mode !== "guided";
  };
  $("#talk-len").onchange = (e) => { len = e.target.value; store.set(ownKey("speak.len"), { pick: len, at: lvl }); };
  $("#talk-help").onchange = (e) => { help = e.target.value; store.set(ownKey("speak.help"), help); };
  const paintLevel = () => {
    const L = shown;
    $("#talk-level").value = L;
    $("#tile-shadow").title = `Repeat after Claude, at ${L}`;
    $("#tile-exam").title = `Goethe ${L}, with an examiner`;
    $("#topic-chips").innerHTML = `<button class="fchip" data-free>Anything</button>` + TOPICS[L].map((t) => `<button class="fchip" data-topic="${esc(t)}">${esc(t)}</button>`).join("");
    $("[data-free]", view).onclick = () => startWith("");
    $$("[data-topic]", view).forEach((b) => b.onclick = () => startWith(b.dataset.topic));
    $("#rp-list").innerHTML = ROLEPLAYS[L].map((r, i) => `<button class="rp-row" data-i="${i}"><b class="de-text">${esc(r.title)}</b><span class="muted small">${esc(r.setting)}</span></button>`).join("");
    $$(".rp-row", view).forEach((b) => b.onclick = () => go({ mode: "roleplay", rp: `${L}:${b.dataset.i}` }));
  };
  paintLevel();
  $("#rp-toggle").onclick = (e) => { const b = e.currentTarget, on = b.getAttribute("aria-expanded") !== "true"; b.setAttribute("aria-expanded", String(on)); $("#rp-wrap").hidden = !on; };
  if (MODES[p.show] && p.topic) $("#own-topic").value = String(p.topic).slice(0, 120);
  if (p.show === "roleplay") { $("#rp-toggle").setAttribute("aria-expanded", "true"); $("#rp-wrap").hidden = false; }
  const aim = MODES[p.show] ? "#own-go" : p.show === "roleplay" ? `.rp-row[data-i="${/^[0-2]$/.test(p.rp || "") ? p.rp : 0}"]` : p.show === "shadow" ? "#tile-shadow" : p.show === "exam" ? "#tile-exam" : "";
  if (aim && mayFocus()) $(aim, view)?.focus({ preventScroll: true });
  $("#talk-level").onchange = (e) => { shown = e.target.value; store.set(ownKey("speak.level"), { pick: shown, at: lvl }); paintLevel(); };
  let recent = [];
  de("sessions").then(({ sessions }) => {
    recent = sessions;
    if (!sessions.length) return;
    if (!$("#history")) return;
    $("#history").innerHTML = `<section class="lb-recent"><div class="lb-head"><h3>Recent conversations</h3><span class="muted small">${sessions.length > 15 ? `15 of ${sessions.length}` : String(sessions.length)}</span></div><div class="lb-rows">${sessions.slice(0, 15).map((x) =>
      `<a class="hist-row" href="#/de/speak/${x.id}"><span>${esc(x.title || "Session")}</span><span class="muted small">${[x.minutes ? fmtDuration(x.minutes) : "", bandName(x.band), fmtDate(x.ts * 1000)].filter(Boolean).join(" · ")}</span></a>`).join("")}</div></section>`;
  });
  // (what the page is set to, what's on it at that level, their last conversation: the rest is look_up speak_page's)
  pageContext.set(() => ({ label: "Deutsch · Speak", thread: deThread(), context: { page: "Deutsch hub: Speak (voice conversations), the lobby",
      set_to: `${MODES[mode].label}${mode === "guided" ? ` (${HELP_LABEL[help]})` : ""}, ${shown}, ${LENGTH[len]}${$("#own-topic")?.value.trim() ? `, topic: ${$("#own-topic").value.trim().slice(0, 80)}` : ""}`,
      role_plays: `${shown}: ${ROLEPLAYS[shown].map((r, i) => `${i} ${r.title}`).join("; ")}${$("#rp-wrap")?.hidden === false ? " (the list is open)" : ""}`,
      ...(recent.length ? { recent: `${recent.length} conversations; the last: ${recent[0].title || "Session"} · ${recent[0].mode} · ${fmtDate(recent[0].ts * 1000)} (speak:${recent[0].id})` } : {}),
      ...(stt.state === "missing" ? { voice: "speech recognition isn't set up: the card at the top sets it up; conversations can be typed meanwhile" } : {}) },
    suggestions: ["Give me phrases to keep a conversation going.", "How do I say I didn't understand?", "Which role-play should I try?"] }));
  return { unmount: off };
}

function paintStt(host, stt, ev = {}) {
  if (!host) return;
  if (stt.state === "ready" || stt.state === "idle" || stt.state === "starting") {
    host.innerHTML = stt.state === "starting" ? `<div class="stt-note muted small">${icon("mic")} Speech recognition is loading…</div>` : ""; // (no note once it's there: the page doesn't jump)
    return;
  }
  if (stt.state === "installing" || ev.step) {
    host.innerHTML = `<section class="card stt-card"><div class="card-head"><h3>Setting up speech recognition…</h3></div>
      <p><span class="spark spin">${ICONS.spark}</span> ${esc(ev.step || (stt.log || []).filter((l) => l.startsWith("STEP")).pop()?.slice(5) || "Working")}</p>
      <p class="muted small">This downloads speech recognition on this Mac (about 1.6 GB) once. You can keep using the app meanwhile.</p></section>`;
    return;
  }
  host.innerHTML = `<section class="card stt-card"><div class="card-head"><h3>Set up speech recognition</h3></div>
    <p>Voice mode hears you with speech recognition on this Mac: no account, nothing sent anywhere. It needs a one-time download of about <b>1.6 GB</b>.</p>
    ${stt.state === "error" ? `<p class="bad-text small">${esc(stt.error || "")}</p>` : ""}
    ${ev.done && !ev.ok ? `<pre class="small">${esc((ev.log || []).join("\n"))}</pre>` : ""}
    <div class="row-gap"><button class="btn primary" id="setup">${ICONS.mic}Set up voice</button><span class="muted small">Until then you can type your side of the conversation.</span></div></section>`;
  $("#setup", host).onclick = async (e) => { e.target.disabled = true; await de("voice/setup", {}); paintStt(host, { state: "installing" }); };
}

/* ======================= a practice test's preparation time ======================= */
// telc and Goethe give the candidate time alone with the sheet before the oral exam (telc B1: 20 minutes, for Teil 2
// and 3), with notes to use as keywords. The deadline and the notes are this tab's (sessionStorage), per profile, test
// and part: a reload or a look at another page doesn't give the time back, nor lose what was written.
const prepKey = (tid, pid) => ownKey(`tests.prep.${tid}.${pid}`);
const prepGet = (k) => { try { const v = JSON.parse(sessionStorage.getItem(k)); return v && typeof v === "object" ? v : {}; } catch { return {}; } };
const prepSet = (k, v) => { try { sessionStorage.setItem(k, JSON.stringify(v)); } catch {} };

/** The test and its part when that part has preparation time, else null (no such test: the exam's start says so). */
async function prepFor(tid, pid) {
  const d = await de(`tests/${tid}`).catch(() => null);
  const t = d?.test, p = t?.parts.find((x) => x.id === pid);
  return p?.part === "sprechen" && p.prep_minutes > 0 ? { t, p } : null;
}

function prepare(view, { t, p }, onStart) {
  const key = prepKey(t.id, p.id), saved = prepGet(key);
  // (the time of day, not a count of ticks: a hidden window's timers are slowed, and a sleeping Mac's stop)
  const end = typeof saved.end === "number" ? saved.end : Date.now() + p.prep_minutes * 60000;
  prepSet(key, { ...saved, end });
  const teile = p.tasks.filter((x) => x.prep), rest = p.tasks.filter((x) => !x.prep);
  view.innerHTML = `<div class="page scroll fade-top"><div class="page-inner narrow tp-page">
    <a class="back top" href="#/de/tests/${t.id}">${ICONS.arrowLeft}${esc(t.title)}</a>
    <div class="page-head"><div><h1>${esc(p.title)}</h1><p class="sub">Vorbereitung · <span id="prep-clock"></span></p></div></div>
    <p class="muted small">As in the exam, you have ${fmtDuration(p.prep_minutes)} alone with your sheet before you speak. Make notes: you can use them as keywords during the exam. The examiner and your partner don't see them.</p>
    ${teile.map((x) => `<section class="card"><div class="card-head"><h3 class="de-text">${esc(x.title)}</h3>${x.minutes ? `<span class="muted small">about ${fmtDuration(x.minutes)}</span>` : ""}</div>
      <p class="small de-text">${esc(x.instructions)}</p>
      ${x.sheet ? `<div class="md-render exam-text de-text">${renderMarkdown(hardBreaks(x.sheet), { noMedia: true })}</div>` : ""}</section>`).join("")}
    ${rest.length ? `<p class="muted small">Nothing to prepare for ${rest.map((x) => esc(x.title)).join(", ")}: you talk it through in the exam.</p>` : ""}
    <section class="card"><div class="card-head"><h3>Your notes</h3></div>
      <textarea class="write-box de-text" id="prep-notes" rows="8" maxlength="6000" placeholder="Stichpunkte…"></textarea>
      <div class="row-gap"><button class="btn" id="prep-go" type="button"></button><span class="muted small" id="prep-status"></span></div></section>
  </div></div>`;
  const notes = $("#prep-notes", view), goBtn = $("#prep-go", view);
  notes.value = typeof saved.notes === "string" ? saved.notes : "";
  notes.oninput = () => prepSet(key, { ...prepGet(key), notes: notes.value });
  let over = null;
  const tick = () => {
    const left = Math.max(0, Math.round((end - Date.now()) / 1000));
    $("#prep-clock", view).textContent = left ? `${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")} left` : "time is over";
    if ((left === 0) === over) return; // (the button changes once, when the time runs out)
    over = left === 0;
    goBtn.className = "btn" + (over ? " primary" : "");
    goBtn.innerHTML = over ? `${ICONS.mic}Start the exam` : `Start now${ICONS.arrowRight}`;
    // (no start of its own: the microphone and the examiner's voice need a click)
    $("#prep-status", view).textContent = over ? "The preparation time is over. Start when you're ready." : "";
  };
  tick();
  const timer = setInterval(tick, 1000);
  goBtn.onclick = () => {
    clearInterval(timer);
    // (the deadline stays until the exam has really started, which begin() clears: a start that fails or is reloaded
    // away doesn't give the time back. The notes stay in this tab, and go with the exam.)
    prepSet(key, { ...prepGet(key), notes: notes.value });
    onStart(notes.value.trim());
  };
  // While they prepare the tutor stays out of it, as during the exam.
  pageContext.set(() => ({ label: `Deutsch · ${t.title}`, thread: deThread(), examMode: true,
    context: { page: `Deutsch hub: practice test "${t.title}" (${t.exam}, ${t.level}), part "${p.title}": the preparation time before the speaking exam, no help with it` },
    suggestions: [] }));
  return { unmount() { clearInterval(timer); current?.stop(); current = null; } };
}

/* ======================= a session ======================= */
// (the words of Tandem's role-play card, playground.js leaving, with this page's own End)
const leaveNote = (meta) => `A conversation ends when you leave it. End it first (${meta.mode === "thema" ? "Submit for review" : "End & feedback"}).`;
// Where Back goes: a unit's mission back to its unit, a practice test's Sprechen to its test, anything else to Speak.
// A guided dialogue opened from a Playground card goes back to that card, which takes its review (cards/speak.js).
const GUIDED_CARD = "de.guided.card"; // sessionStorage: {key, spec, back} of the card that opened it
const guidedCard = () => { try { return JSON.parse(sessionStorage.getItem(GUIDED_CARD) || "null"); } catch { return null; } };
const backTo = (x) => (x?.mode === "guided" && !x.unit && !x.generated && guidedCard()?.back ? { href: guidedCard().back, label: /^#\/de\/tandem\//.test(guidedCard().back) ? "Your card" : "Playground" }
  : (x?.mode === "mission" || x?.mode === "guided") && x.unit ? (x.testout ? { href: `#/de/unit/${x.unit}/testout`, label: "Test out" } : { href: `#/de/unit/${x.unit}/speak`, label: "Unit" })
  : x?.test ? { href: `#/de/tests/${x.test.id}`, label: "Practice test" } : { href: "#/de/speak", label: "Speak" });

async function start(view, s, vs, p) {
  const lvl = s.level;
  let req = { mode: p.mode, unit: p.unit, topic: p.topic, level: p.level, ...(p.testout && p.mode === "mission" ? { testout: true } : {}),
    ...(p.test && p.mode === "exam" ? { test: p.test, part: p.part } : {}) }; // (a practice test's Sprechen: the server builds it from the test)
  if (LENGTH[p.len] && ["free", "guided", "thema", "picture"].includes(p.mode)) req.len = p.len;
  if (p.mode === "guided") { // (a unit's, one written for a topic (gen), or a Playground card's: the card left it in sessionStorage)
    req.help = ["task", "guide", "model"].includes(p.help) ? p.help : "guide";
    if (p.gen && !p.unit) req.generate = true;
    else if (!p.unit) {
      const card = guidedCard();
      if (!card?.spec) { location.hash = "#/de/speak"; return; }
      req = { ...req, dialogue: card.spec, level: card.spec.level, ...(card.src ? { src: card.src } : {}) }; // (src: the conversation is the card's)
    }
  }
  if (p.mode === "roleplay") {
    const [L, i] = (p.rp || "").split(":");
    const r = ROLEPLAYS[L]?.[+i];
    if (!r) { location.hash = "#/de/speak"; return; }
    req = { ...req, level: L, title: r.title, setting: r.setting, role: r.role, goals: r.goals, opener: r.opener, useful: r.useful };
  }
  const here = location.hash, live = liveGet();
  // Back from a reload into a running conversation: that one, as it stands. One that has ended meanwhile (the server
  // restarted, or the tab came back after the grace) is forgotten here, so what follows is an ordinary opening.
  const resumed = live?.hash === here ? await de("voice/resume", { session: live.sid }).catch(() => null) : null;
  if (live?.hash === here && !resumed) liveSet(null);
  if (location.hash !== here) { if (resumed) de("voice/drop", { session: resumed.session }).catch(() => {}); return; }
  // A practice test's Sprechen with preparation time opens on that first, also after a lost exam: nothing is started
  // (no Claude, no microphone) until the learner clicks, and the exam takes the notes from it.
  if (req.test && !resumed) {
    const prep = await prepFor(req.test, req.part);
    if (location.hash !== here) return;
    if (prep) return prepare(view, prep, (notes) => begin(view, s, vs, { ...req, ...(notes ? { notes } : {}) }, here, null));
  }
  return begin(view, s, vs, req, here, resumed);
}

async function begin(view, s, vs, req, here, resumed) {
  const doing = req.generate ? "Writing a dialogue for you…" : req.mode === "thema" ? "Preparing your Thema…"
    : req.mode === "picture" ? "Finding a picture to describe. This can take a minute…" : "Setting the goals for this conversation…";
  view.innerHTML = `<div class="page"><div class="empty-state"><span class="spark spin big">${ICONS.spark}</span><p>${doing}</p></div></div>`;
  const waiting = view.firstElementChild; // (this start's own page, until something else paints #view)
  let sess = resumed;
  if (sess) setTimeout(() => de("voice/resume", { session: sess.session }).catch(() => {}), 2000); // (the old page's voice/drop may arrive after the first)
  else try { sess = await de("voice/start", req); } catch (e) { toast(e.message); if (location.hash === here) location.hash = "#/de/speak"; return; }
  if (!sess.session) { // another start overtook this one while the goals were being set: that page is the conversation
    if (waiting.isConnected) waiting.innerHTML = `<div class="empty-state"><p>A conversation was started in another window, so this one wasn't.</p>
      <div class="row-gap"><a class="btn" href="#/de/speak">${ICONS.arrowLeft}Speak</a></div></div>`;
    return;
  }
  if (location.hash !== here) { de("voice/drop", { session: sess.session }).catch(() => {}); return; } // left while the goals were being set
  liveSet({ sid: sess.session, hash: here });
  // A test's exam has started: its next attempt gets fresh preparation time and a blank page, as in the exam (these
  // notes now travel with this session: meta.notes, and the session record once it ends).
  if (req.test && !resumed) prepSet(prepKey(req.test, req.part), {});
  const meta = sess.meta;
  const goalsShown = store.get(ownKey("speak.goals"), true), hideText = store.get(ownKey("speak.hideText"), false) === true;
  const canHear = ["ready", "idle", "starting"].includes(vs.stt.state);
  const holdMode = s.settings.turns === "hold";
  const kind = `${KIND_NAME[meta.mode] || ""} · ${meta.level}`;
  // The goals have two controls, and the session's width shows one (deutsch.css, @container talk): beside the
  // conversation, Hide/Show goals (a preference that stays); in a narrow column (Tandem's panel, a narrow window), the
  // meter, a line of progress that opens the list over the conversation for a look and closes again.
  view.innerHTML = `<div class="talk-page">
    <header class="talk-head">
      <a class="icon-btn" href="${backTo(meta).href}" title="Leave (no feedback)">${ICONS.arrowLeft}</a>
      <div class="talk-title"><b class="de-text">${esc(meta.title.replace(/^(Thema|Bild): /, ""))}</b><span class="talk-kind">${esc(kind)}</span></div>
      <span class="talk-clock muted small" id="clock">0:00</span>
      ${meta.goals.length ? `<button type="button" class="goal-meter" id="goal-meter" aria-expanded="false" aria-controls="tracker"><span class="goal-segs" aria-hidden="true"></span><span class="goal-count"></span><span class="goal-now"></span>${ICONS.down}</button>
      <button class="btn small" id="goals-toggle">${goalsShown ? "Hide goals" : "Show goals"}</button>` : ""}
      <button class="btn primary" id="end">${ICONS.flag}${meta.mode === "thema" ? "Submit for review" : "End &amp; feedback"}</button>
    </header>
    <div class="talk-main">
      <div class="talk-convo">${meta.picture ? `<figure class="talk-pic"><a href="${imageUrl(meta.picture.file)}" target="_blank" rel="noopener" title="Open the picture full size"><img src="${imageUrl(meta.picture.file)}" alt="The picture to describe"></a>
          <figcaption class="muted small">${picCredit(meta.picture)}</figcaption></figure>` : ""}<div class="talk-scroll fade-top" id="talk-scroll"><div class="talk-inner">
        <div class="talk-meta eyebrow">${esc(kind)}</div>
        ${meta.setting ? `<div class="talk-scene">${meta.setting_md ? `<div class="talk-setting md-render small">${renderMarkdown(meta.setting, { noMedia: true })}</div>` : `<div class="talk-setting muted small">${esc(meta.setting)}</div>`}<button type="button" class="linklike small scene-more" aria-expanded="false" hidden>More</button></div>` : ""}
        ${meta.notes ? `<div class="talk-setting small de-text"><div class="eyebrow">Your notes</div>${esc(meta.notes)}</div>` : ""}
        <div id="turns"></div>
      </div></div>
      ${meta.mode === "guided" ? `<section class="guided-cue" id="cue" aria-live="polite"></section>` : ""}
      ${meta.mode === "thema" ? `<section class="guided-cue mono-box" id="mono" aria-live="polite"></section>` : ""}
      <footer class="talk-foot">
<div class="voice-stage"><button class="orb" type="button" id="orb" title="${holdMode ? "Hold Space (or this) to talk" : "Pause / listen"}"><span class="voice-bars" aria-hidden="true"><i></i><i></i><i></i><i></i><i></i></span></button><div class="talk-status" id="status">Starting…</div></div>
        <div class="heard-bar" id="heard" hidden></div>
        <form class="type-row composer-box" id="type-form"><input id="type-in" class="de-text" placeholder="Type your answer…" autocomplete="off"><button class="send-btn" type="submit" title="Send (Enter)">${ICONS.enter}</button></form>
        <label class="talk-switch muted small" title="Listen first: each line of your partner's shows once you've answered it, or when you tap Show the text"><input type="checkbox" id="hide-text"${hideText ? " checked" : ""}>Hide your partner's text</label>
      </footer>
      </div>
      ${meta.goals.length || meta.useful.length || meta.cards?.length || meta.points ? `<aside class="talk-side" id="talk-side">
        ${meta.points ? `<section class="thema-card"><div class="eyebrow">Your card</div><p class="thema-title de-text">${esc(meta.thema || "")}</p>${meta.thema_en ? `<p class="muted small">${esc(meta.thema_en)}</p>` : ""}
          <ol class="thema-points">${meta.points.map((x) => `<li><span class="de-text">${esc(x.de)}</span>${x.en ? `<span class="muted small">${esc(x.en)}</span>` : ""}</li>`).join("")}</ol></section>` : ""}
        ${meta.cards?.length ? `<section class="pcards-block"><div class="eyebrow">Teil 3 · your picture cards</div><div class="pcards">${meta.cards.map((c) => `
          <figure class="pcard"><div class="pcard-pic" aria-hidden="true">${esc(c.pic)}</div><figcaption>Karte ${c.n}</figcaption>
            <button type="button" class="pcard-word" data-word="${esc(c.de)}">Show the word</button></figure>`).join("")}</div></section>` : ""}
        ${meta.goals.length ? `<section class="goal-track" id="tracker"></section>` : ""}
        ${meta.useful.length ? `<div class="useful-block"><div class="eyebrow">Useful</div><ul class="useful">${meta.useful.map((u) => `<li>${sayBtn(u)}<span class="de-text">${esc(u)}</span></li>`).join("")}</ul></div>` : ""}
      </aside>` : ""}
    </div>
  </div>`;
  current = session(view, sess, { canHear, holdMode, silenceMs: SILENCE[meta.level] || 1200, auto: s.settings.auto_cards, goalsShown, hideText });
  // (Tandem's panel asks before it puts this page behind another card: a conversation ends when its page goes, as when
  // the learner leaves it for another page, so the panel stays on it and says so)
  return { unmount() { current?.stop(); current = null; },
    leaving: () => (current?.live ? leaveNote(meta) : "") };
}

function session(view, sess, opt) {
  const sid = sess.session, meta = sess.meta;
  const turns = $("#turns", view), scroll = $("#talk-scroll", view), status = $("#status", view), orb = $("#orb", view), wave = voiceMeter($("#orb", view));
  const inp = $("#type-in", view), heardBox = $("#heard", view);
  let state = "idle", mic = null, stopped = false, paused = false, replyText = "", spokenUpTo = 0, replyEl = null, replyDone = true;
  let pending = null; // a turn Whisper heard, in view before it is sent: {text, secs, timer, wait}
  let editedSecs = []; // the speaking time of a heard turn moved to the typing field: it goes with what is sent from there
  let said = (sess.turns || []).filter((t) => t.who === "you").length, leaveOk = false; // (their turns: leaving asks once there is one, onNav)
  const ttsQueue = [];
  let ttsBusy = false, hushed = false; // hushed: Space interrupted the reply still streaming in
  let sayTail = null; // the reply's last sentence, sent to the voice at </say> before the reply was done (queueSentences)
  // How each turn was made, for its record (the review's writer and Tandem's teacher read it): said, typed, or heard and
  // then put right by typing; the seconds of speech in it; how long they took to start once the partner's line had been
  // said; and the help used on that line (Again, Slower, English, Hint). Sent with the turn (voice/say's `how`).
  let helped = {}, saidAt = 0, beganAt = 0, editedText = "", monoSaid = [], monoSecs = 0;
  const useHelp = (k) => { helped[k] = (helped[k] || 0) + 1; };
  const began = () => { if (saidAt && !beganAt) beganAt = Date.now(); };
  const howNow = (mode, secs = []) => {
    const total = secs.reduce((a, b) => a + (+b || 0), 0);
    const how = { mode, ...(total ? { secs: Math.round(total * 10) / 10 } : {}),
      ...(saidAt && beganAt ? { wait: Math.round((beganAt - saidAt) / 100) / 10 } : {}), ...(Object.keys(helped).length ? { help: helped } : {}) };
    helped = {}; saidAt = beganAt = 0;
    return how;
  };
  const sameWords = (a, b) => a.split(/\s+/).filter(Boolean).join(" ") === b.split(/\s+/).filter(Boolean).join(" ");
  // (a Thema talk: said, typed, or both; with both, how many of its words were said)
  const monoHow = (text) => {
    const said = monoSaid.join(" "), mode = !monoSaid.length ? "typed" : sameWords(text, said) ? "said" : "edited";
    const how = { ...howNow(mode, [monoSecs]), ...(mode === "edited" ? { said_words: said.split(/\s+/).filter(Boolean).length } : {}) };
    monoSaid = []; monoSecs = 0;
    return how;
  };
  const speechSecs = [];
  const t0 = sess.started ? sess.started * 1000 : Date.now();
  busyStudying(true);
  const clock = setInterval(() => { const s = Math.round((Date.now() - t0) / 1000); $("#clock", view).textContent = `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`; }, 1000);

  const setState = (s, text) => {
    state = s;
    orb.className = "orb " + s;
    wave.state(s);
    status.innerHTML = text ?? { listening: opt.holdMode ? "Hold <span class='kbd'>Space</span> to talk" : "Listening…", hearing: "Hearing you…", heard: opt.holdMode ? "Hold <span class='kbd'>Space</span> to say it again" : "Keep talking to add more", thinking: "Thinking…", speaking: "<span class='kbd'>Space</span> to interrupt", paused: "Paused", recording: "Release to send", idle: "" }[s] ?? "";
  };
  const bottom = followEnd(scroll, { smooth: true }); // (the newest turn in view, unless they scrolled back up to read)

  const addTurn = (who, html, cls = "") => {
    const el = document.createElement("div");
    el.className = `turn ${who} ${cls}`;
    el.innerHTML = html;
    turns.appendChild(el);
    bottom();
    return el;
  };
  // (a partner's line heard again from its own Listen button: Again by another door)
  turns.addEventListener("click", (e) => { if (e.target.closest(".turn-tools .say-btn") && !stopped) useHelp("again"); });
  // Hide text (a choice kept per profile, off at first): the partner's line is said, and its text shows once the learner
  // has answered it, or when they tap Show the text, which is help on that line (howNow's help.text), like its English.
  const claudeTurn = () => addTurn("claude", `<div class="bubble"><button type="button" class="say-veil">Show the text</button><span class="de-text say"></span><span class="turn-tools">${sayBtn("")}<button class="en-btn" title="Translation">EN</button></span><div class="en muted small" hidden></div></div>`, opt.hideText ? "veiled" : "");
  const unveil = (el) => el.classList.remove("veiled");
  turns.addEventListener("click", (e) => { const b = e.target.closest(".say-veil"); if (b && !stopped) { unveil(b.closest(".turn")); helped.text = 1; } });
  $("#hide-text", view).onchange = (e) => {
    opt.hideText = e.target.checked;
    store.set(ownKey("speak.hideText"), opt.hideText);
    e.target.blur(); // (Space is the microphone's again, not this switch's)
    if (!opt.hideText) $$(".turn.veiled", turns).forEach(unveil);
  };
  const paintClaude = (el, text, done) => {
    const p = parse(text);
    $(".say", el).textContent = p.say;
    $("[data-say]", el).dataset.say = p.say;
    const en = $(".en", el);
    en.textContent = p.en || "";
    $(".en-btn", el).onclick = () => { en.hidden = !en.hidden; if (!en.hidden) helped.en = 1; }; // (the line's English: help, like the row's English)
    if (done && p.fix && opt.liveFix !== false) {
      const prev = el.previousElementSibling;
      if (prev?.classList.contains("you") && !prev.querySelector(".fix")) prev.insertAdjacentHTML("beforeend", `<div class="fix small">${fixHtml(p.fix)}</div>`);
    }
  };

  // A picture card shows only its picture, as on paper in the exam: finding the word is the task. Stuck, they can look.
  $$(".pcard-word", view).forEach((b) => (b.onclick = () => { b.outerHTML = `<span class="pcard-de de-text">${esc(b.dataset.word)}</span>`; }));

  /* --- the goals: the server keeps them (voice.py) and says where they stand with each voice.done --- */
  const tracker = $("#tracker", view), toggle = $("#goals-toggle", view), meter = $("#goal-meter", view);
  let goalsNow = meta.goals || [], focusNow = meta.focus; // as the last reply left them (the Hint reads them too)
  const checksOpen = new Set(); // open goals whose check was clicked open
  const paintTracker = (goals, focus) => {
    goalsNow = goals || []; focusNow = focus;
    if (!tracker) return;
    const need = goals.filter((g) => !g.optional);
    // What counts for a goal (its check): under the goal in focus, and under any other open one once it's clicked.
    const li = (g) => {
      // (a guided dialogue's check is its beat's German model, for the partner: here it would give the answer away)
      const check = !g.done && g.check && meta.mode !== "guided" ? g.check : "", inFocus = g.n === focus;
      return `<li class="${g.done ? "done" : inFocus ? "focus" : ""}${check && !inFocus ? " has-check" : ""}" data-n="${g.n}">${esc(g.text)}${g.optional ? ` <span class="muted small">extra</span>` : ""}${
        check && (inFocus || checksOpen.has(g.n)) ? `<div class="goal-check muted small">${esc(check)}</div>` : ""}</li>`;
    };
    const done = goals.filter((g) => g.done).length, reached = need.length && need.every((g) => g.done);
    tracker.innerHTML = `<div class="track-head"><span class="eyebrow">Goals</span><span class="muted small">${done} of ${goals.length}</span></div>
      <ol class="goals live">${goals.map(li).join("")}</ol>${reached ? `<p class="goals-reached muted small">All goals reached: end when you like</p>` : ""}`;
    if (!meter) return;
    // The meter: a segment per goal (the done ones filled, the one in focus marked), the count, and the goal to work on,
    // except in a guided dialogue, whose card above the input already says it.
    const now = reached ? null : goals.find((g) => g.n === focus && !g.done) || goals.find((g) => !g.done && !g.optional);
    const text = meta.mode === "guided" ? "" : reached ? "All goals reached" : now?.text || "";
    $(".goal-segs", meter).style.setProperty("--n", goals.length);
    $(".goal-segs", meter).innerHTML = goals.map((g) => `<i class="${g.done ? "on" : g === now ? "now" : ""}"></i>`).join("");
    $(".goal-count", meter).textContent = `${done} of ${goals.length}`;
    $(".goal-now", meter).textContent = text;
    meter.classList.toggle("has-now", !!text);
    meter.title = text ? `Goals: ${text}` : "Goals";
    meter.setAttribute("aria-label", `Goals, ${done} of ${goals.length} done${text ? `. ${text}` : ""}`);
  };
  // (classes, not hidden: Hide goals is the wide layout's, and in a narrow column the meter still opens the list)
  const page = $(".talk-page", view);
  const showGoals = (on) => {
    if (!tracker) return;
    page.classList.toggle("goals-off", !on);
    page.classList.toggle("side-off", !on && !meta.useful.length && !meta.cards?.length && !meta.points); // nothing else there: the conversation takes the room
    toggle.textContent = on ? "Hide goals" : "Show goals";
  };
  if (tracker) {
    let on = opt.goalsShown;
    paintTracker(meta.goals, meta.focus);
    showGoals(on);
    toggle.onclick = () => { on = !on; store.set(ownKey("speak.goals"), on); showGoals(on); };
    tracker.onclick = (e) => {
      const n = e.target.closest("li.has-check")?.dataset.n;
      if (n === undefined) return;
      const open = goalsNow.find((g) => String(g.n) === n);
      if (!open) return;
      checksOpen.has(open.n) ? checksOpen.delete(open.n) : checksOpen.add(open.n);
      paintTracker(goalsNow, focusNow);
    };
  }
  // The meter's list (a narrow column): open for a look, whatever Hide/Show goals says beside the conversation; closed
  // again by the meter, Escape, or a click anywhere else. Not remembered: the conversation is what the column is for.
  let listOpen = false;
  const openList = (on) => {
    listOpen = on;
    page.classList.toggle("goals-open", on);
    meter?.setAttribute("aria-expanded", String(on));
  };
  if (meter) meter.onclick = () => openList(!listOpen);
  const onListKey = (e) => {
    // (on the document, so it comes before Tandem's Escape on the window, which would close the whole panel)
    if (e.key !== "Escape" || !listOpen || !meter?.offsetParent) return;
    // (a field outside the session, e.g. Tandem's chat box, keeps its key; the list closes there on the next click)
    const a = document.activeElement;
    if (a?.matches?.("input, textarea, [contenteditable]") && !view.contains(a)) return;
    e.preventDefault();
    openList(false);
    // (back to the meter only from the meter, its list, or nowhere: never out of a field the learner is typing in)
    if (!a || a === document.body || a.closest?.("#goal-meter, #tracker")) meter.focus();
  };
  const onListPointer = (e) => { if (listOpen && !e.target.closest?.("#goal-meter, #tracker")) openList(false); };
  document.addEventListener("keydown", onListKey);
  document.addEventListener("pointerdown", onListPointer);

  // The scene, in a narrow column: three lines (deutsch.css), and More when there is more of it (a test's whole sheet).
  // (More shows only in a narrow column, deutsch.css: one left open there doesn't follow the session out to full width)
  const scene = $(".talk-scene", view), sceneMore = $(".scene-more", view), sceneBox = scene && $(".talk-setting", scene);
  const fitScene = () => {
    if (!scene || scene.classList.contains("open")) return;
    const more = sceneBox.scrollHeight > sceneBox.clientHeight + 1;
    sceneMore.hidden = !more;
    scene.classList.toggle("clamped", more);
  };
  // Watched: the scene's text, whose box More doesn't resize (watching the scene itself, which it does, loops), and the
  // page, so a list left open in a narrow column is closed once the session is wide and the meter gone.
  const fitWidth = () => { fitScene(); if (listOpen && !meter?.offsetParent) openList(false); };
  const sizeWatch = "ResizeObserver" in window ? new ResizeObserver(fitWidth) : null;
  sizeWatch?.observe(page);
  if (scene) {
    sizeWatch?.observe(sceneBox);
    fitScene();
    sceneMore.onclick = () => {
      const on = !scene.classList.contains("open");
      scene.classList.toggle("open", on);
      sceneMore.textContent = on ? "Less" : "More";
      sceneMore.setAttribute("aria-expanded", String(on));
      if (!on) fitScene();
    };
  }

  /* --- the voice out --- */
  const pump = async () => {
    if (ttsBusy) return;
    ttsBusy = true;
    while (ttsQueue.length && !stopped) {
      const s = ttsQueue.shift();
      if (state !== "recording") setState("speaking"); // Space held: the learner is talking over the end of it
      await (typeof s === "string" ? speak(s) : speak(s.text, { rate: s.rate })); // (not a string: a line asked for again, slower)
    }
    ttsBusy = false;
    if (!stopped && replyDone && !ttsQueue.length && state !== "recording") afterReply();
  };
  const queueSentences = (final) => {
    const { say, whole } = parse(replyText);
    const rest = say.slice(spokenUpTo);
    const re = /[^.!?…]*[.!?…]+["“”»«)]*\s+/g;
    let m, last = 0;
    const out = [];
    while ((m = re.exec(rest))) { out.push(m[0].trim()); last = re.lastIndex; }
    // The last sentence goes once the say is whole (its </say> is in), not after the tags that follow it (<fix>, <en>,
    // the goals) and the end of the reply: the voice starts on it sooner. The microphone still waits for voice.done (pump).
    if ((final || whole) && rest.slice(last).trim()) {
      out.push(rest.slice(last).trim()); last = rest.length;
      if (!final && !hushed) sayTail = out[out.length - 1];
    }
    spokenUpTo += last;
    if (!hushed) { ttsQueue.push(...out); out.forEach((x) => prefetch(x)); } // interrupted: the rest of this reply is shown, not spoken
    if (ttsQueue.length) pump();
  };
  const afterReply = () => {
    if (stopped) return;
    if (!beganAt) saidAt = Date.now(); // (the partner's line has been said, or said again: their time to answer runs from here)
    listen();
  };

  /* --- the voice in --- */
  // resume: back from a sound that added nothing to the heard turn in view (onUtterance), so its countdown goes on
  const listen = (resume = false) => {
    if (state === "recording") return; // Space is held: the learner is already talking
    if (stopped || paused) return setState(paused ? "paused" : "idle");
    if (pending) return pending.wait ? sendHeard() : heardWindow(resume ? heardLeft() : HEARD_MS); // a heard turn is in view: it goes before anything new
    if (!opt.canHear) return setState("idle", opt.canHear ? "" : "Voice isn't set up");
    setState("listening");
    if (!opt.holdMode) mic?.listen(true);
  };
  // Heard, before it is sent: Whisper's words stay in view for a moment, so a mishearing can be said again or put right
  // instead of going to the partner as the learner's German. Not in an exam, whose turns go as they are heard, nor in a
  // guided dialogue: each turn there is one line the page has just asked for, and the wait slowed the exchange down
  // (a mishearing is put right with the partner, or by saying the line again).
  const HEARD_MS = 2500;
  // A sound during the countdown that added nothing to the turn (too short to be a turn, or no words in it): the
  // countdown goes on from where the sound stopped it, since there is nothing new to read. Never less than this, though:
  // a short word the microphone let go of is dropped the same way, and the learner still needs a moment to go on.
  const HEARD_MIN_MS = 1000;
  const preview = meta.mode !== "exam" && meta.mode !== "guided";
  const dropHeard = () => {
    clearTimeout(pending?.timer);
    pending = null;
    heardBox.hidden = true;
    heardBox.innerHTML = "";
  };
  const holdHeard = (byMic = false) => { // the countdown stops; the turn stays in view
    if (!pending) return;
    // (what was left of it, for heardLeft: only when the microphone stopped it running. Stopped by typing, a pause or
    // Again, or not running, the turn has been held for the learner's choice, and a sound after that gets a full one)
    pending.left = byMic && pending.timer ? Math.max(0, pending.due - Date.now()) : null;
    clearTimeout(pending.timer);
    pending.timer = null;
    heardBox.classList.add("held");
  };
  // The countdown after a sound that added nothing: what was left of it when the sound stopped it, at least
  // HEARD_MIN_MS; a full one if it wasn't running then (something typed, a pause, or the reply still coming in).
  const heardLeft = () => (pending?.left == null ? HEARD_MS : Math.min(HEARD_MS, Math.max(HEARD_MIN_MS, pending.left)));
  const heardWindow = (ms = HEARD_MS) => {
    clearTimeout(pending.timer);
    const typing = !!inp.value.trim(); // something is typed too: which of the two goes is theirs to say, so nothing sends itself
    setState("heard");
    heardBox.className = "heard-bar" + (typing ? " held" : "");
    // (the bar shows the time really left: a countdown going on starts part-way through, by a negative delay)
    heardBox.innerHTML = `<span class="eyebrow">Heard</span><span class="de-text heard-text">${esc(pending.text)}</span>
      <span class="heard-acts"><button class="btn small" type="button" data-heard="redo">Redo</button><button class="btn small" type="button" data-heard="edit">Edit</button><button class="btn small" type="button" data-heard="send" title="Send now (Enter)">Send</button></span>
      <i class="heard-count" style="animation-duration:${HEARD_MS}ms${ms < HEARD_MS ? `;animation-delay:${Math.round(ms - HEARD_MS)}ms` : ""}"></i>`;
    heardBox.hidden = false;
    const at = document.activeElement; // a button clicked just before (Again, Slower, the orb) would take the Enter that sends this
    if (at?.closest?.(".help-row, #orb, #goals-toggle, #goal-meter")) at.blur();
    pending.left = null;
    pending.due = Date.now() + ms;
    pending.timer = typing ? null : setTimeout(sendHeard, ms);
    if (!opt.holdMode) mic?.listen(true); // hands-free: talking on adds to the turn
  };
  const sendHeard = () => {
    if (!pending || stopped) return;
    clearTimeout(pending.timer);
    pending.timer = null;
    if (!replyDone) { // the partner's reply is still coming in (its voice was cut off): the server takes this once that is done
      pending.wait = true;
      heardBox.classList.add("held");
      return setState("heard", "Sends when the reply is in");
    }
    const { text, secs } = pending;
    dropHeard();
    mic?.listen(false);
    speechSecs.push(...secs);
    send(text, {}, howNow("said", secs));
  };
  heardBox.onclick = (e) => {
    const act = e.target.closest("[data-heard]")?.dataset.heard;
    if (!act || !pending) return;
    if (act === "send") return sendHeard();
    const { text, secs } = pending;
    dropHeard();
    if (act === "edit") { inp.value = text; editedSecs = secs; editedText = text; inp.focus(); }
    if (state === "heard") listen(); // (not while the microphone is taking more: that becomes a turn of its own)
  };
  inp.addEventListener("input", () => {
    if (!inp.value.trim()) { editedSecs = []; editedText = ""; } // (the edited turn was cleared: its speaking time goes with it)
    else began();
    if (state === "heard") holdHeard(); // typing: the heard turn waits for their choice
  });
  // Heard early (hands-free, mic.js onPause): at the learner's first short pause the turn so far goes to Whisper while the
  // longer pause that ends a turn runs on; if the turn ends with nothing said since, that transcript is the turn's, and
  // Whisper's time is spent inside the pause instead of after it. Not in a Thema talk, whose pieces only gather in its box,
  // nor in an exam: Whisper can read the same words a little differently from a clip without its closing quiet (1 to 3
  // turns in 100 in tests, better as often as worse), and an exam turn goes as heard, graded, with no preview to put it right.
  const hearKey = Math.random().toString(36).slice(2, 10); // (this page's clips: a newer one replaces an early one still waiting)
  let early = null; // {id, reply}: the latest early copy and its transcript, coming
  const onPause = (pcm, id) => {
    if (stopped || paused || phase === "monologue" || meta.mode === "exam") return; // (a guided dialogue has no preview either, but is not graded: heard early, it answers sooner)
    early = { id, reply: hear(pcm, "de", { early: true, key: hearKey }).catch(() => null) }; // (failed: the whole clip is heard)
  };
  const onSpeechStart = () => {
    if (state === "listening") began();
    if (state === "heard" && pending) holdHeard(true); // talking on: the turn isn't over, so it doesn't send yet
    if (state === "listening" || (state === "heard" && pending)) setState("hearing", "Listening to you…");
  };
  const onUtterance = async (pcm, secs, cut) => {
    mic?.listen(false);
    const e = early;
    early = null;
    if (!pcm) { if (!pending && !inp.value.trim()) beganAt = 0; return listen(true); } // (too short to be a turn: a heard turn in view goes on counting down; a sound alone wasn't their answer starting)
    setState("hearing");
    try {
      // The early transcript when its copy holds this whole turn (mic.js: nothing above the room's level since it was cut)
      // and it has words; it may still be coming, and is waited for rather than heard twice. Otherwise the whole clip, as
      // it always was: the learner went on, or the early one failed, was empty, or was replaced.
      const got = e && e.id === cut?.early && phase !== "monologue" ? await e.reply : null;
      const heard = got?.text ? got : await hear(pcm, "de", { key: hearKey });
      const text = collapseRepeats(heard.text); // (Whisper stuck in a loop writes one sentence over and over)
      if (stopped || state !== "hearing") return; // typed something meanwhile, or left
      if (!text) { if (!pending) { toast("Didn't catch that. Try again?"); if (!inp.value.trim()) beganAt = 0; } return listen(true); } // (nothing to add: the turn in view stands, and its countdown goes on)
      if (phase === "monologue") { speechSecs.push(secs); monoSaid.push(text); monoSecs += secs; monoAdd(text); return listen(); } // (their talk: it gathers until they submit it)
      if (!preview) { speechSecs.push(secs); return send(text, {}, howNow("said", [secs])); }
      // Said while a heard turn was in view: the same turn going on, so it is added and the wait starts again.
      clearTimeout(pending?.timer);
      pending = pending ? { text: `${pending.text} ${text}`, secs: [...pending.secs, secs] } : { text, secs: [secs] };
      heardWindow();
    } catch (e) { toast(e.message); listen(); }
  };
  const send = async (text, extra = {}, how = null) => {
    said++;
    $(".help-row", turns)?.remove(); // (help was for the line this answers)
    $$(".turn.veiled", turns).forEach(unveil); // (answered: its text is theirs to read now)
    addTurn("you", `<div class="bubble de-text">${esc(text)}</div>`);
    setState("thinking");
    replyText = ""; spokenUpTo = 0; replyDone = false; hushed = false;
    replyEl = claudeTurn();
    const aid = aidNow();
    if (aid) $("#cue", view)?.classList.add("waiting");
    try { await de("voice/say", { session: sid, text, ...(aid ? { aid } : {}), ...(how ? { how } : {}), ...extra }); }
    catch (e) { replyEl.remove(); replyDone = true; $("#cue", view)?.classList.remove("waiting"); toast(e.message); listen(); }
  };

  /* --- a Thema talk: a warm-up, then the learner has the floor (the partner hands it over: <handover/>), then the
     follow-up questions; their talk is sent as one turn when they submit it --- */
  let phase = meta.phase || null, monoT0 = 0, monoClock = null;
  const monoBox = $("#mono", view);
  const monoText = () => $("#mono-text", view)?.value.trim() || "";
  const monoAdd = (text) => {
    const ta = $("#mono-text", view);
    if (!ta) return;
    ta.value = (ta.value.trim() ? ta.value.trim() + " " : "") + text;
    ta.scrollTop = ta.scrollHeight;
    $("#mono-send", view).disabled = !monoText();
  };
  const paintMono = () => {
    if (!monoBox) return;
    clearInterval(monoClock);
    // (the phase on the page: in a narrow column the card gives room to the talk once it is under way, deutsch.css)
    page.dataset.phase = phase || "";
    if (phase === "intro") {
      monoBox.innerHTML = `<div class="cue-head"><span class="eyebrow">Warm-up</span><button type="button" class="btn small ghost" id="mono-go">I'm ready to talk</button></div>
        <p class="cue-guide">Claude asks a question or two, then gives you the floor for about ${meta.talk_minutes || 2} min.</p>`;
      $("#mono-go", monoBox).onclick = () => setPhase("monologue");
    } else if (phase === "monologue") {
      monoT0 = monoT0 || Date.now();
      monoBox.innerHTML = `<div class="cue-head"><span class="eyebrow">Your talk · <span id="mono-clock">0:00</span> of about ${meta.talk_minutes || 2} min</span></div>
        <p class="cue-guide">Talk about the Thema, covering the points on your card. Pauses are fine: nothing is sent until you submit.</p>
        <textarea class="write-box de-text mono-text" id="mono-text" rows="4" placeholder="What you say appears here. You can also type."></textarea>
        <div class="row-gap"><button type="button" class="btn primary" id="mono-send" disabled>Submit my talk</button><span class="muted small">Then Claude asks a few questions about it.</span></div>`;
      const ta = $("#mono-text", monoBox);
      ta.oninput = () => { $("#mono-send", monoBox).disabled = !monoText(); };
      inp.placeholder = "Type into your talk…";
      $("#mono-send", monoBox).onclick = submitMono;
      const tick = () => { const s = Math.round((Date.now() - monoT0) / 1000), el = $("#mono-clock", view); if (el) el.textContent = `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`; };
      tick(); monoClock = setInterval(tick, 1000);
    } else if (phase === "followup") {
      monoBox.innerHTML = `<div class="cue-head"><span class="eyebrow">Follow-up questions</span></div><p class="cue-guide">Answer Claude's questions about your talk.</p>`;
    } else if (phase === "finished") {
      monoBox.innerHTML = `<div class="cue-head"><span class="eyebrow">Done</span></div><p class="cue-guide">Submit it for your review when you're ready.</p>`;
      $("#end", view).classList.add("ready");
    }
  };
  const setPhase = (ph) => {
    if (!ph || ph === phase) return;
    phase = ph;
    paintMono();
    if (phase === "monologue" && replyDone && !ttsQueue.length && !ttsBusy) listen(); // (the microphone on for their talk)
  };
  const submitMono = () => {
    const text = monoText();
    if (!text || !replyDone) return;
    mic?.listen(false);
    clearInterval(monoClock);
    phase = "followup";
    inp.placeholder = "Type your answer…";
    paintMono();
    send(text, { monologue: true }, monoHow(text));
  };

  /* --- a guided dialogue's next turn (dialogues.py): the task, then the English guide, then the German model --- */
  // The level they chose shows; More help shows the next one for this turn only (the review notes it). Each reply brings
  // the next turn, written for the conversation as it went (voice.done's next).
  const HELP = ["task", "guide", "model"];
  let next = meta.next || null, shown = meta.help || "guide";
  const paintCue = () => {
    const cue = $("#cue", view);
    if (!cue) return;
    cue.classList.remove("waiting");
    if (!next || !next.n) {
      cue.innerHTML = `<div class="cue-head"><span class="eyebrow">That's the whole dialogue</span></div><p class="cue-task">End it for the review of your turns.</p>`;
      return;
    }
    const lv = HELP.indexOf(shown), total = (meta.beats || []).length;
    cue.innerHTML = `<div class="cue-head"><span class="eyebrow">Your turn${total ? ` · ${Math.min(next.n, total)} of ${total}` : ""}</span>${
      lv < 2 ? `<button type="button" class="btn small ghost" id="cue-more">${lv === 0 ? "Show it in English" : "Show it in German"}</button>` : ""}</div>
      <p class="cue-task">${esc(next.task)}</p>
      ${lv >= 1 && next.guide ? `<p class="cue-guide">${esc(next.guide)}</p>` : ""}
      ${lv >= 2 && next.model ? `<p class="cue-model de-text">${sayBtn(next.model)}<span>${esc(next.model)}</span></p>` : ""}`;
    const more = $("#cue-more", cue);
    if (more) more.onclick = () => { shown = HELP[Math.min(2, lv + 1)]; paintCue(); };
  };
  const newCue = (n) => { if (n) { next = n; shown = meta.help || "guide"; } paintCue(); };
  // (the turn's beat, the help it had, and the wording on screen: the review judges it against that)
  const aidNow = () => (meta.mode === "guided" && next?.n ? { beat: next.n, help: shown, task: next.task, guide: next.guide, model: next.model } : null);

  /* --- help with the partner's latest line: free, and asks the server nothing; the turn that answers it says which was used (howNow) --- */
  // A mission's lines to say (its unit's speak.lines), for a Hint to pick a phrase from: read once here, so that a Hint
  // itself asks the server nothing.
  let lines = Array.isArray(meta.lines) ? meta.lines : [];
  if (!lines.length && meta.mode === "mission" && meta.unit) de("unit/" + meta.unit).then((x) => { if (Array.isArray(x.unit?.speak?.lines)) lines = x.unit.speak.lines; }).catch(() => {});
  const openGoal = () => goalsNow.find((g) => g.n === focusNow && !g.done) || goalsNow.find((g) => !g.done);
  const atBottom = () => scroll.scrollHeight - scroll.scrollTop - scroll.clientHeight < 60;
  const sayAgain = (el, rate) => {
    const text = $("[data-say]", el)?.dataset.say;
    if (!text || !replyDone || ["thinking", "hearing", "recording"].includes(state)) return; // (as for a typed answer: not over a turn in the making)
    interrupt(); mic?.listen(false); // (the microphone mustn't take the partner's voice for the learner's)
    holdHeard();
    useHelp(rate ? "slower" : "again");
    ttsQueue.push(rate ? { text, rate } : text);
    pump(); // (and on to listening again when it has been said, as after any reply)
  };
  const helpFor = (el) => {
    $(".help-row", turns)?.remove();
    if (!el || stopped) return;
    const en = $(".en", el);
    const row = document.createElement("div");
    row.className = "help-row";
    row.innerHTML = `<button type="button" data-help="again">Again</button><button type="button" data-help="slower">Slower</button>${
      en?.textContent ? `<button type="button" data-help="en">English</button>` : ""}${
      meta.mode !== "exam" && meta.mode !== "guided" && openGoal() ? `<button type="button" data-help="hint">Hint</button>` : ""}<div class="help-hint small" hidden></div>`;
    row.onclick = (e) => {
      const act = e.target.closest("[data-help]")?.dataset.help, follow = atBottom();
      if (act === "again") return sayAgain(el);
      if (act === "slower") return sayAgain(el, 0.65);
      if (act === "en") { en.hidden = !en.hidden; if (!en.hidden) helped.en = 1; }
      else if (act === "hint") {
        const box = $(".help-hint", row), g = openGoal();
        if (!box.hidden || !g) { box.hidden = true; return; }
        const phrase = hintPhrase(g, lines, meta.useful || []);
        box.innerHTML = `<span class="muted">${esc(g.check || g.text)}</span>${phrase ? `<span class="de-text">${sayBtn(phrase)}${esc(phrase)}</span>` : ""}`;
        box.hidden = false;
        useHelp("hint");
      } else return;
      if (follow) bottom(); // (what they asked to see, kept in view; not if they had scrolled back up)
    };
    el.appendChild(row);
    bottom();
  };

  const off = onServer((type, data) => {
    if (data.session !== sid) return;
    if (type === "voice.delta") {
      replyText += data.text;
      paintClaude(replyEl, replyText, false);
      queueSentences(false);
      bottom();
    } else if (type === "voice.done") {
      replyDone = true;
      const tail = sayTail;
      sayTail = null;
      if (data.isError) {
        // (a reply that failed after its </say>: its last sentence isn't said, as when it waited for this; one already
        // being said is let finish, and the microphone opens when it has been, by pump, not over it)
        const queued = tail && ttsQueue.includes(tail);
        if (queued) ttsQueue.splice(ttsQueue.lastIndexOf(tail), 1);
        $(".say", replyEl).textContent = data.message || "Something went wrong."; replyEl.classList.add("err"); $("#cue", view)?.classList.remove("waiting");
        if (tail && !queued && ttsBusy) return;
        return listen();
      }
      paintClaude(replyEl, data.text ?? replyText, true); // (the whole reply: a delta lost across a reload is back in it)
      if (data.goals) paintTracker(data.goals, data.focus);
      if (data.next) newCue(data.next);
      if (data.phase) setPhase(data.phase);
      helpFor(replyEl);
      queueSentences(true);
      if (!ttsQueue.length && !ttsBusy) afterReply();
    }
  });

  /* --- controls --- */
  const interrupt = () => { ttsQueue.length = 0; stopSpeaking(); if (!replyDone) hushed = true; };
  const onKey = (e) => {
    if (e.key === "Enter") { // a heard turn in view: Enter sends it now (in the typing field, the form does that)
      if (e.type === "keydown" && pending && !e.target.closest("input, textarea, select, button, a")) { e.preventDefault(); sendHeard(); }
      return;
    }
    if (e.code !== "Space" || e.target.matches("input, textarea")) return;
    e.preventDefault();
    if (e.type === "keydown" && !e.repeat) {
      if (state === "speaking") { interrupt(); if (!opt.holdMode) return; }
      // (over a heard turn: Redo, a new take in its place)
      if (opt.holdMode && opt.canHear && ["listening", "speaking", "heard"].includes(state)) { dropHeard(); began(); mic?.holdStart(); setState("recording"); }
    } else if (e.type === "keyup" && opt.holdMode && state === "recording") { setState("hearing"); mic?.holdEnd(); }
  };
  window.addEventListener("keydown", onKey);
  window.addEventListener("keyup", onKey);
  orb.onclick = () => {
    if (state === "speaking") return interrupt();
    if (opt.holdMode) return;
    paused = !paused;
    if (paused) { mic?.listen(false); holdHeard(); setState("paused"); } else listen();
    busyStudying(!paused); // (a paused conversation counts only by input, like any page)
  };
  if (opt.holdMode) {
    orb.onpointerdown = () => { if (state === "listening" || state === "heard") { dropHeard(); began(); mic?.holdStart(); setState("recording"); } };
    orb.onpointerup = () => { if (state === "recording") { setState("hearing"); mic?.holdEnd(); } };
  }
  $("#type-form", view).onsubmit = (e) => {
    e.preventDefault();
    if (!inp.value.trim() && pending) return sendHeard(); // Enter on an empty field: the heard turn, now
    if (!inp.value.trim() || ["thinking", "hearing", "recording"].includes(state) || !replyDone) return;
    if (phase === "monologue") { monoAdd(inp.value.trim()); inp.value = ""; return; } // (typed into their talk, which they submit)
    dropHeard(); // (a typed answer takes a heard one's place)
    interrupt(); mic?.listen(false);
    const edited = editedSecs.length > 0, text = inp.value.trim();
    // (a heard turn sent from the field as it was heard is said; changed there, it was put right by typing, and how
    // many words were heard goes with it: the words beyond those count as typed, deutsch.TYPED_MAX)
    const mode = !edited ? "typed" : sameWords(text, editedText) ? "said" : "edited";
    const how = { ...howNow(mode, editedSecs), ...(mode === "edited" ? { said_words: editedText.split(/\s+/).filter(Boolean).length } : {}) };
    speechSecs.push(...editedSecs); editedSecs = []; editedText = "";
    send(text, {}, how);
    inp.value = "";
    if (edited && opt.canHear) inp.blur(); // a spoken turn put right: Space is the microphone's again
  };
  $("#end", view).onclick = async () => {
    const lastMono = !pending && phase === "monologue" && !!monoText();
    const last = pending ? pending.text : lastMono ? monoText() : ""; // a heard turn still in view (or a talk not yet submitted) was said: it belongs to the conversation
    const lastHow = pending ? howNow("said", pending.secs) : lastMono ? monoHow(last) : null;
    if (pending) speechSecs.push(...pending.secs);
    stop(true);
    view.querySelector(".talk-foot").innerHTML = `<div class="talk-status"><span class="spark spin">${ICONS.spark}</span> Claude is writing your feedback…</div>`;
    try {
      // (no_mic: the microphone couldn't be opened, so typing was the way: it counts as speech recognition not set up)
      const rec = await job("voice/end", { session: sid, speech_secs: speechSecs, last, ...(opt.canHear ? {} : { no_mic: true }), ...(last && aidNow() ? { last_aid: aidNow() } : {}), ...(lastHow ? { last_how: lastHow } : {}), ...(lastMono ? { last_mono: true } : {}) });
      await examResult(rec);
      const card = meta.mode === "guided" && !meta.unit && !meta.generated ? guidedCard() : null;
      if (card?.back) { // (the card takes the review: cards/speak.js)
        // (Tandem's teacher's card, its src, with nothing said: nothing to submit, and the card stays open to start
        // again. A Playground or saved card is submitted as before, with its 0 turns)
        if (rec.stats?.turns || !/^playground ag-/.test(card.src || "")) sessionStorage.setItem(GUIDED_CARD, JSON.stringify({ ...card, done: rec.id }));
        else toast("Nothing was said, so nothing was submitted. The card is still open.");
        location.hash = card.back;
      } else { endedHere = rec.id; location.hash = "#/de/speak/" + rec.id; }
      refreshBadges();
    } catch (e) { toast(e.message); location.hash = "#/de/speak"; }
  };

  // Leaving by the sidebar, a link or the back key once they have said something (a turn, one heard and still in view,
  // a Thema talk not yet submitted): asked first, in the words and the
  // dialog Tandem's panel uses for its card's conversation. Not in Tandem, whose panel keeps a live page itself
  // (teacher-mode.js); and only where the browser lets a navigation wait (the Navigation API's navigate, cancelable).
  const onNav = (e) => {
    const to = e.destination;
    if (stopped || leaveOk || !(said || pending || monoText()) || !e.cancelable || !to.sameDocument || to.url === location.href || document.getElementById("app")?.classList.contains("teacher-mode")) return;
    e.preventDefault();
    confirmDialog({ title: "Leave this conversation?", body: leaveNote(meta), ok: "Leave" }).then((yes) => {
      if (!yes || stopped) return;
      leaveOk = true;
      if (e.navigationType === "traverse") window.navigation.traverseTo(to.key);
      else window.navigation.navigate(to.url, { history: e.navigationType === "replace" ? "replace" : "push" });
    });
  };
  window.navigation?.addEventListener("navigate", onNav);
  const onHide = () => { // the page is going away (a reload, a profile switch, quitting): still end the process
    if (!stopped) fetch("/api/de/voice/drop", { method: "POST", keepalive: true,
      headers: { ...apiHeaders, "Content-Type": "application/json" }, body: JSON.stringify({ session: sid, soon: true }) });
  };
  window.addEventListener("pagehide", onHide);
  function stop(ended = false) {
    if (stopped) return;
    stopped = true;
    liveSet(null);
    window.removeEventListener("pagehide", onHide);
    window.navigation?.removeEventListener("navigate", onNav);
    if (!ended) de("voice/drop", { session: sid }).catch(() => {}); // left without feedback: end its Claude process
    dropHeard(); // (a turn heard but not yet sent goes with the session)
    interrupt(); off(); clearInterval(clock); clearInterval(monoClock); busyStudying(false);
    window.removeEventListener("keydown", onKey); window.removeEventListener("keyup", onKey);
    document.removeEventListener("keydown", onListKey); document.removeEventListener("pointerdown", onListPointer); sizeWatch?.disconnect();
    mic?.close(); mic = null;
  }

  /* --- go --- */
  // Back from a reload: the conversation as it stands, before anything is awaited, since a reply may still be coming in.
  if (sess.turns) {
    sess.turns.forEach((t) => {
      if (t.who === "you") addTurn("you", `<div class="bubble de-text">${esc(t.text)}</div>`);
      else paintClaude(claudeTurn(), t.text, true);
    });
    $$(".turn.veiled", turns).forEach((el) => el !== turns.lastElementChild && unveil(el)); // (only the line still to answer stays hidden)
    if (!sess.busy && turns.lastElementChild?.classList.contains("claude")) helpFor(turns.lastElementChild);
    if (sess.busy) {
      setState("thinking");
      replyText = sess.partial || ""; replyDone = false;
      replyEl = claudeTurn();
      paintClaude(replyEl, replyText, false);
      // What was said before the reload isn't said again: up to the last whole sentence (as queueSentences cuts them), so a
      // half-received one is spoken from its start once it's complete, not from where the snapshot ended.
      // A say already whole was sent to the voice whole (queueSentences), its last sentence too.
      const p = parse(replyText);
      spokenUpTo = p.whole ? p.say.length : (p.say.match(/^[\s\S]*[.!?…]+["“”»«)]*\s+/) || [""])[0].length;
      const watch = setInterval(async () => { // its voice.done may have gone out before this page was listening
        const r = !stopped && !replyDone && await de("voice/resume", { session: sid }).catch(() => null);
        if (!r) return clearInterval(watch);
        if (r.busy || stopped || replyDone) return;
        clearInterval(watch);
        replyDone = true;
        const last = r.turns[r.turns.length - 1];
        if (last?.who === "claude") paintClaude(replyEl, last.text, true);
        paintTracker(r.meta.goals, r.meta.focus);
        if (r.meta.next) newCue(r.meta.next);
        if (r.meta.phase) setPhase(r.meta.phase);
        if (last?.who === "claude") helpFor(replyEl);
        listen();
      }, 4000);
    }
  }
  if (meta.mode === "guided") paintCue();
  if (meta.mode === "thema") paintMono();
  (async () => {
    if (opt.canHear) {
      try {
        mic = new Mic({ silenceMs: opt.silenceMs, onUtterance, onSpeechStart, ...(HEAR_EARLY ? { onPause } : {}), onLevel: (v) => wave.level(v) });
        mic.mode = opt.holdMode ? "hold" : "auto";
        const m = mic;
        await m.open();
        if (stopped) { m.close(); return; } // left while the microphone was being opened
        de("voice/warm", {}).catch(() => {});
      } catch (e) { opt.canHear = false; toast("Microphone: " + e.message + ". You can type instead."); }
    }
    if (stopped) return;
    if (sess.turns) { // (a reply still coming goes on to listen when it's done)
      if (replyDone && !ttsBusy && !ttsQueue.length) listen();
    } else if (sess.opener) {
      replyEl = claudeTurn();
      replyText = `<say>${sess.opener}</say>`;
      paintClaude(replyEl, replyText, true);
      helpFor(replyEl);
      spokenUpTo = 0; replyDone = true;
      queueSentences(true);
    } else {
      setState("thinking");
      // No set opener (free talk, shadowing): Claude starts.
      replyText = ""; spokenUpTo = 0; replyDone = false;
      replyEl = claudeTurn();
      de("voice/say", { session: sid, text: "(The learner has joined. Start the conversation.)", hidden: true }).catch((e) => toast(e.message));
    }
  })();
  pageContext.set(() => ({ label: `Deutsch · Speaking: ${meta.title}`, thread: deThread(), examMode: meta.mode === "exam",
    // (what kind it is and where it stands: its goals, or a guided dialogue's turn with the help on screen. Its German is
    // the turn's answer: the teacher sends them to the cue's own help first, AG_PROMPT and get_unit say so)
    context: { page: "Deutsch hub: a live voice conversation with the speaking partner (a separate Claude)", session: meta.title,
      kind: `${KIND_NAME[meta.mode] || meta.mode} · ${meta.level}` + (meta.unit ? ` of unit ${meta.unit}` : "") + (meta.testout ? " (Test out: no help with it)" : "")
        // (a card's own guided dialogue, run here in its place: its review goes back to the card, which reports it)
        + (meta.mode === "guided" && !meta.unit && !meta.generated && guidedCard()?.back
          ? (/^#\/de\/tandem\//.test(guidedCard().back) ? " (your card's dialogue: its review goes back to your card)" : " (a Playground or saved card's dialogue)") : ""),
      ...(goalsNow.length && meta.mode !== "guided" ? { goals: goalsNow.map((g) => (g.done ? "[done] " : g.n === focusNow ? "[now] " : "") + g.text).join("; ") } : {}),
      ...(meta.mode === "guided" ? { your_turn: next?.n ? `turn ${next.n} of ${(meta.beats || []).length}: ${next.task}; help on screen: ${HELP_NAME[shown]}`
        + (shown !== "model" ? `; more help is the cue's "Show it in ${shown === "task" ? "English" : "German"}"` : "") : "the whole dialogue is done: End & feedback for the review" } : {}),
      transcript: $$(".turn", view).map((t) => (t.classList.contains("you") ? "Learner: " : "Partner: ") + ($(".say", t)?.textContent || $(".bubble", t)?.textContent || "")).join("\n").slice(-3000) },
    suggestions: meta.mode === "exam" ? [] : ["How do I say what I want to say here?", "What did my partner just mean?", "Give me a phrase to disagree politely."] }));
  return { stop, get live() { return !stopped; } };
}

// The goal tags (<goals>, <focus>, <pivot>) are the server's (voice.py): they go first, so they are never shown or spoken,
// even half-way through streaming. Nothing from a "<" on in a field is German: a tag still arriving, or one left open.
const CONTROL = /<(goals|focus|pivot|next|handover|finished)\b[^>]*?(\/>|>[\s\S]*?(<\/\1>|$))/gi;
function parse(raw) {
  const text = raw.replace(CONTROL, "");
  const tag = (t) => { const m = text.match(new RegExp(`<${t}>([\\s\\S]*?)(</${t}>|$)`)); return m ? m[1].split("<")[0].trim() : ""; };
  let say = tag("say");
  if (!say && !/<say>/.test(text)) say = text.replace(/<[^>]+>[\s\S]*?(<\/[^>]+>|$)/g, "").split("<")[0].trim(); // a reply without tags
  // whole: the say's closing tag is in, so nothing more of it is coming (a reply without tags is whole only when done)
  return { say, fix: tag("fix"), en: tag("en"), whole: /<say>[\s\S]*?<\/say>/.test(text) };
}
// A Hint's phrase: one of the mission's lines, or of its useful phrases, that shares a word of substance with the goal.
const HINT_SKIP = new Set(("the and for you your with what how where when who why that this then them they there are can not from about into out " +
  "ask say tell give get make name use want would like something someone their her his him she one two der die das und ein eine ich sie").split(" "));
const hintWords = (t) => (String(t || "").toLowerCase().match(/\p{L}{3,}/gu) || []).filter((w) => !HINT_SKIP.has(w));
const hintShares = (a, b) => a.some((x) => b.some((y) => x === y || (x.length > 4 && y.length > 4 && (x.startsWith(y) || y.startsWith(x))))); // (drink, drinks)
function hintPhrase(goal, lines, useful) {
  const g = hintWords(goal.text);
  const line = lines.find((l) => l?.de && (hintShares(g, hintWords(l.en)) || hintShares(g, hintWords(l.de))));
  return line ? line.de : useful.find((u) => hintShares(g, hintWords(u))) || "";
}
const fixHtml = (fix) => { const [right, why] = fix.split(/\s+[—–-]\s+/); return `${ICONS.pencil}<b class="de-text">${esc(right)}</b>${why ? ` <span class="muted">${esc(why)}</span>` : ""}`; };

/* ======================= a past session and its debrief ======================= */
// A guided dialogue's review, turn by turn: what each asked, the help on screen, what they said, a better version, and why.
const HELP_NAME = { task: "task only", guide: "English guide", model: "German shown" };
function guidedTurns(r, d) {
  const mine = (r.turns || []).filter((t) => t.who === "you");
  const rows = d.turns.map((x) => {
    const t = mine[x.n - 1], aid = t?.aid, beat = aid?.beat && { ...(r.beats || [])[aid.beat - 1], ...(aid.task ? { task: aid.task } : {}) };
    const same = (x.better || "").trim().replace(/[.!?]+$/, "") === (x.said || t?.text || "").trim().replace(/[.!?]+$/, "");
    return `<li class="gt-row ${x.ok ? "ok" : ""}">
      <div class="gt-head">${beat?.task ? `<span class="gt-task">${esc(beat.task)}</span>` : `<span class="gt-task muted">Turn ${x.n}</span>`}${aid ? `<span class="muted small">${HELP_NAME[aid.help] || ""}</span>` : ""}</div>
      <div class="gt-said de-text">${x.ok ? ICONS.check : ""}<span>${esc(x.said || t?.text || "")}</span></div>
      ${same ? "" : `<div class="gt-better de-text">${sayBtn(x.better)}<b>${esc(x.better)}</b></div>`}
      ${x.notes ? `<div class="small">${esc(x.notes)}</div>` : ""}${x.good ? `<div class="muted small">${esc(x.good)}</div>` : ""}</li>`;
  }).join("");
  const help = r.help ? ` · with the ${HELP_NAME[r.help]}` : "";
  return `<section class="card"><div class="card-head"><h3>Your turns</h3><span class="muted small">${d.turns.filter((x) => x.ok).length} of ${d.turns.length} right${help}</span></div>
    <ol class="gt-list">${rows}</ol></section>`;
}
/** A speaking exam's 0-1 for its level's Prüfung: the debrief's own score if it gave one, else whether its band reaches the level with half the goals met. */
const examScore = (d, L, goals = []) => {
  if (typeof d.score === "number") return d.score;
  const met = goals.length ? (d.goals_met || []).length / goals.length : 1; // (a level reached in two sentences isn't a passed exam)
  return d.band >= LEVELS.indexOf(L) + 1 && met >= 0.5 ? 0.6 : 0.4;
};

/** A speaking exam reviewed (End & feedback, or Get feedback again): its score to its level's Prüfung, or a practice
 * test's to the test, which counts it for the Prüfung too. Not one too much typed (deutsch.TYPED_MAX): it isn't speaking. */
const examResult = (rec) => (rec.mode !== "exam" || !rec.debrief || rec.mostly_typed ? Promise.resolve()
  : (rec.test ? de(`tests/${rec.test.id}/${rec.test.part}/result`, { score: examScore(rec.debrief, rec.level, rec.goals), record: rec.id })
    : de(`level/${rec.level}/part`, { part: "sprechen", score: examScore(rec.debrief, rec.level, rec.goals) })).catch((e) => toast(e.message)));

// Where "Try this again" goes: the same mission, role-play, topic or mode, by the lobby's own addresses. A kept
// conversation has no topic or scenario of its own on record, so those two are read back from its title.
const againHref = (r, help) => {
  const to = (o) => "#/de/speak?" + new URLSearchParams(o).toString();
  const L = LEVELS.includes(r.level) ? r.level : null;
  if (r.mode === "mission" && r.unit) return to({ mode: "mission", unit: r.unit, ...(r.testout ? { testout: 1 } : {}) });
  if (r.mode === "guided" && r.unit) return to({ mode: "guided", unit: r.unit, help: help || r.help || "guide" });
  if (r.mode === "roleplay" && L) {
    const i = (ROLEPLAYS[L] || []).findIndex((x) => x.title === r.title);
    return i < 0 ? "#/de/speak" : to({ mode: "roleplay", rp: `${L}:${i}` });
  }
  if (r.mode === "free" && L) {
    const topic = r.topic || (/^Gespräch: (.+)$/.exec(r.title || "") || [])[1];
    return to({ mode: "free", ...(topic ? { topic } : {}), level: L, ...(r.len ? { len: r.len } : {}) });
  }
  if (["thema", "picture"].includes(r.mode) && L) return to({ mode: r.mode, ...(r.topic || r.thema ? { topic: r.topic || r.thema } : {}), level: L, ...(r.len ? { len: r.len } : {}) });
  if (r.mode === "guided" && r.generated && L) return to({ mode: "guided", gen: 1, ...(r.topic ? { topic: r.topic } : {}), level: L, help: help || r.help || "guide", ...(r.len ? { len: r.len } : {}) });
  if (r.mode === "exam" && r.test && L) return to({ mode: "exam", level: L, test: r.test.id, part: r.test.part });
  if ((r.mode === "exam" || r.mode === "shadow") && L) return to({ mode: r.mode, level: L });
  return "#/de/speak";
};

// A Test out's result on its conversation's page (painted again when an error is dropped: its speaking part is then scored again).
const testoutCard = (r) => `<section class="card testout-result ${r.clear.ok ? "pass" : ""}" id="testout-card"><div class="card-head"><h3>Test out: speaking</h3>
        <span class="chip ${r.clear.ok ? "ok" : ""}">${r.clear.ok ? ICONS.check + "Passed" : r.clear.short ? "Too short" : r.clear.typed ? "Too much typed" : "Not yet"}${r.clear.short || r.clear.typed ? "" : ` · ${Math.round(r.clear.score * 100)}%`}</span></div>
      <p class="small">${r.clear.tested_out ? "All three parts passed: the unit is clear, and its words are in Review as words you know."
        : r.clear.ok ? "This part is done." : r.clear.short ? `Too short to count: ${r.clear.turns || 0} turn${r.clear.turns === 1 ? "" : "s"} from you, and it needs at least ${r.clear.min_turns || 5}. Talk a little longer next time.`
        : r.clear.typed ? "More than a third of your words were typed, so it doesn't count as speaking. Say your turns aloud next time." : `To pass: reach the goals, with fewer mistakes on the unit's grammar${r.clear.mistakes ? ` (${r.clear.mistakes} this time)` : ""}.`}</p>
      <div class="row-gap"><a class="btn primary" href="#/de/unit/${r.unit}/testout">${ICONS.arrowLeft}Back to Test out</a></div></section>`;

async function renderPast(view, sid) {
  let r = await de("session/" + sid);
  let d = r.debrief;
  view.innerHTML = `<div class="page scroll fade-top"><div class="page-inner narrow">
    <a class="back top" href="${backTo(r).href}">${ICONS.arrowLeft}${backTo(r).label}</a>
    <div class="page-head"><div><h1 class="de-text">${esc(r.title || "Session")}</h1>
      <p class="sub">${d ? `Speaking level ${bandName(d.band)} · ` : ""}${fmtDate((r.ts || 0) * 1000)} · ${fmtDuration(r.minutes)} · ${r.stats?.turns || 0} turns · ${r.stats?.words || 0} words${r.stats?.wpm ? ` · ${r.stats.wpm} words/min` : ""}</p></div>
      </div>
    ${r.testout && r.clear ? testoutCard(r) : ""}
    ${r.mostly_typed ? `<section class="card"><p class="small"><b>Too much typed.</b> ${r.stats?.typed_words != null ? `${r.stats.typed_words} of your ${r.stats.words || 0} words`
      : `${r.stats?.typed || 0} of your ${r.stats?.turns || 0} turns`} were typed, more than a third, so this conversation doesn't count as speaking: not for a unit's Speak step or its score, a Test out, a Prüfung's Sprechen, or your speaking level. Its feedback and mistake cards are as usual.</p></section>` : ""}
    ${r.mode === "guided" && d?.turns?.length ? guidedTurns(r, d) : ""}
    ${r.picture ? `<figure class="past-pic"><img src="${imageUrl(r.picture.file)}" alt="The picture you described"><figcaption class="muted small">${picCredit(r.picture)}</figcaption></figure>` : ""}
    ${r.mode === "thema" && d?.talk ? `<section class="card"><div class="card-head"><h3>Your talk</h3><span class="muted small">${(d.talk.covered || []).length} of ${(r.points || []).length} points covered</span></div>
      ${(r.points || []).length ? `<ol class="goals final">${r.points.map((x, i) => { const ok = (d.talk.covered || []).includes(i + 1); return `<li class="${ok ? "done" : ""}">${ok ? ICONS.check : ""}<span class="de-text">${esc(x.de)}</span></li>`; }).join("")}</ol>` : ""}
      <p><b>Structure.</b> ${esc(d.talk.structure)}</p><p><b>Linking.</b> ${esc(d.talk.linking)}</p>
      ${(d.talk.tips || []).length ? `<ul>${d.talk.tips.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>` : ""}</section>` : ""}
    ${r.picture && d?.picture ? `<section class="card"><div class="card-head"><h3>The picture</h3></div><p>${esc(d.picture.good)}</p>
      ${(d.picture.wrong || []).length ? `<p class="muted small">Not in the picture: ${d.picture.wrong.map(esc).join("; ")}</p>` : ""}
      ${(d.picture.could_say || []).length ? `<div class="eyebrow">You could also have said</div><ul class="useful">${d.picture.could_say.map((u) => `<li>${sayBtn(u.de)}<span><span class="de-text">${esc(u.de)}</span> <span class="muted small">${esc(u.en)}</span></span></li>`).join("")}</ul>` : ""}</section>` : ""}
    ${(r.goals || []).length && r.mode !== "guided" ? `<section class="card"><div class="card-head"><h3>Goals</h3><span class="muted small">${r.goals.filter((g) => g.done).length} of ${r.goals.length}</span></div>
      <ol class="goals final">${r.goals.map((g) => `<li class="${g.done ? "done" : ""}">${g.done ? ICONS.check : ""}${esc(g.text)}${g.optional ? ` <span class="muted small">extra</span>` : ""}</li>`).join("")}</ol></section>` : ""}
    ${r.notes ? `<section class="card"><div class="card-head"><h3>Your notes</h3><span class="muted small">from the preparation time</span></div>
      <p class="prep-notes de-text">${esc(r.notes)}</p></section>` : ""}
    ${d ? `<section class="db-lead"><p>${esc(d.summary)}</p><p class="muted small">${esc(d.band_why)}</p>
        ${(d.strengths || []).length ? `<ul class="db-strengths">${d.strengths.map((x) => `<li>${ICONS.check}<span>${esc(x)}</span></li>`).join("")}</ul>` : ""}</section>
      ${(d.errors || []).some((e) => !e.dropped) ? `<section class="card" id="fix-card"></section>` : ""}
      ${(d.upgrades || []).length ? `<section class="card"><div class="card-head"><h3>Sound more advanced</h3><button class="btn small" id="add-up">${ICONS.plus}Add to review cards</button></div>
        <ul class="useful">${d.upgrades.map((u) => `<li>${sayBtn(u.de)}<span><span class="de-text">${esc(u.de)}</span> <span class="muted small">${esc(u.en)}</span>${u.example ? `<br><span class="muted small de-text">${esc(u.example)}</span>` : ""}</span></li>`).join("")}</ul></section>` : ""}
      <section class="card"><div class="card-head"><h3>Next time</h3></div><p>${esc(d.next_focus)}</p>${d.english_words ? `<p class="muted small">English words used: ${d.english_words}</p>` : ""}</section>`
    : `<section class="card" id="no-feedback"><p class="muted">${r.debrief_error ? `The feedback couldn't be written (${esc(r.debrief_error)}). Your conversation is saved below.` : "Too short for feedback: say a few more sentences next time."}</p>
      ${r.debrief_error ? `<div class="row-gap"><button class="btn primary" id="review-again" type="button">${ICONS.spark}Get feedback again</button></div>` : ""}</section>`}
    <section><div class="card-head"><h3>Transcript</h3></div>
      <div class="transcript">${(r.turns || []).map((t) => `<div class="turn ${t.who}">${t.mono ? `<div class="eyebrow">Your talk</div>` : ""}<div class="bubble de-text">${esc(parse(t.text).say || t.text)}</div></div>`).join("")}</div></section>
    <div class="row-gap">${r.mode === "exam" && r.test ? `<a class="btn primary" href="#/de/tests/${r.test.id}">${ICONS.arrowLeft}Practice test</a><a class="btn" href="${againHref(r)}">${ICONS.mic}Try this again</a>`
      : r.mode === "exam" && LEVELS.includes(r.level) ?`<a class="btn primary" href="#/de/level/${r.level}">${ICONS.arrowLeft}Prüfung ${r.level}</a><a class="btn" href="${againHref(r)}">${ICONS.mic}Try this again</a>`
      : r.mode === "guided" && r.unit ? `<a class="btn primary" href="${againHref(r)}">${ICONS.mic}Try this again</a>${
        r.help !== "task" ? `<a class="btn" href="${againHref(r, r.help === "model" ? "guide" : "task")}">Again with less help</a>` : ""}<a class="btn ghost" href="#/de/unit/${r.unit}/speak">${ICONS.arrowLeft}Unit</a>`
      : r.mode === "guided" && !r.generated ? "" : `<a class="btn primary" href="${againHref(r)}">${ICONS.mic}Try this again</a>`}</div>
  </div></div>`;

  /* --- what to fix, said again: each better sentence aloud, once with it in view, once from memory --- */
  const fixCard = $("#fix-card", view), sayMic = new SayMic();
  const tries = {}; // by error: {heard (html), note, peek} of its last try
  const undo = new Set(); // errors dropped on this visit: an Undo stands where each row was
  let live = null, last = null, takes = 0, micNote = "", gone = false; // live: {i, s} while a take is recorded ("rec") or heard ("hearing")
  const open = (i) => { const e = d.errors[i]; return !!e && !e.dropped && (e.resaid || 0) < 2; };
  // The row Space talks to: the one being recorded, else the one last tried, else the first still to say.
  const nextRow = () => {
    if (live) return live.i;
    if (last !== null && open(last)) return last;
    const i = d.errors.findIndex((e, k) => open(k));
    return i < 0 ? null : i;
  };
  const paintFix = () => {
    const kept = d.errors.filter((e) => !e.dropped), cur = nextRow();
    const row = (e, i) => {
      if (e.dropped) return undo.has(i) ? `<div class="err-row" data-i="${i}"><span class="muted small">Taken off the list. <button class="linklike" type="button" data-act="undo">Undo</button></span></div>` : "";
      const st = e.resaid || 0, t = tries[i] || {}, rec = live?.i === i ? live.s : "";
      const shown = st !== 1 || t.peek; // from memory: the sentence, and the note that gives it away, are out of view
      return `<div class="err-row" data-i="${i}"><div><div class="eyebrow">You said</div><span class="de-text">${esc(e.you_said)}</span></div>
          ${shown ? `<div><div class="eyebrow">Better</div><span class="de-text">${diffWords(e.you_said, e.better)}</span> ${sayBtn(e.better)}</div>
          <span class="muted small">${esc(e.why)}</span>` : `<div><div class="eyebrow">From memory</div><button class="linklike small" type="button" data-act="peek">Peek</button></div>`}<span class="chip">${esc(e.topic)}</span>
          <div class="resay">${st >= 2 ? `<span class="ok-text small">${ICONS.check}Said</span>`
            : `<button class="btn small rec${rec === "rec" ? " live" : ""}" type="button" data-act="say"${rec === "hearing" ? " disabled" : ""}>${rec === "rec" ? `<span class="rec-dot"></span>Stop` : rec === "hearing" ? "Hearing…" : ICONS.mic + "Say it"}</button>${i === cur && !rec ? `<span class="kbd">Space</span>` : ""}
            ${t.heard ? `<span class="resay-heard small"><span class="muted">Heard</span> <span class="de-text">${t.heard}</span></span><button class="linklike small" type="button" data-act="misheard">It misheard me</button>` : t.note ? `<span class="muted small">${esc(t.note)}</span>` : ""}
            <button class="linklike small resay-drop" type="button" data-act="drop">Not what I said</button>`}</div></div>`;
    };
    fixCard.hidden = !kept.length && !undo.size;
    fixCard.innerHTML = `<div class="card-head"><h3>What to fix</h3><span class="muted small">${kept.filter((e) => (e.resaid || 0) >= 2).length} of ${kept.length} said again · added to your review cards</span></div>
        ${micNote ? `<p class="muted small">${micNote}</p>` : ""}
        <div class="err-list">${d.errors.map(row).join("")}</div>`;
  };
  // Each change comes back as the whole record: that is the page's truth from then on.
  const apply = (rec) => {
    if (gone) return;
    if (rec?.debrief) { r = rec; d = rec.debrief; }
    paintFix();
    if (r.testout && r.clear && $("#testout-card", view)) $("#testout-card", view).outerHTML = testoutCard(r);
  };
  const passRow = async (i) => {
    const stage = Math.min(2, (d.errors[i].resaid || 0) + 1);
    delete tries[i];
    try { apply((await de(`session/${sid}/resaid`, { i, stage })).session); }
    catch (err) { toast(err.message); if (!gone) paintFix(); }
  };
  const sayRow = async (i) => {
    if (sayMic.recording === i) return sayMic.stop(); // (its Stop: heard as it stands)
    if (!open(i) || live?.s === "hearing") return;
    const e = d.errors[i], my = ++takes;
    const ways = e.better.split(" / "); // ("Ja, ich habe Fieber. / Nein, ich habe kein Fieber.": either is the sentence)
    last = i;
    const recall = (e.resaid || 0) > 0 && !tries[i]?.peek; // from memory: a pause to think of the next word mustn't end the take
    let got, recorded = false;
    try {
      // (heard as free speech: with the corrected sentence as its context Whisper would write the correction whatever was said)
      got = await sayMic.take(i, { plain: false, silenceMs: recall ? 2200 : 1200, maxSecs: Math.min(30, (recall ? 10 : 6) + Math.max(...ways.map((w) => w.split(/\s+/).length))),
        onState: (s) => { recorded = true; live = s === "idle" ? (live?.i === i ? null : live) : { i, s }; if (!gone) paintFix(); },
        onLevel: (v) => $(`.err-row[data-i="${i}"] .btn.rec`, fixCard)?.style.setProperty("--lvl", v) });
    } catch (err) {
      // No microphone, or speech recognition isn't set up: said once, over the list, and the rest of the page works without it.
      micNote = `${esc(recorded ? err.message : "Microphone: " + err.message)}${/set up/i.test(err.message) ? ` <a href="#/de/speak">Set up voice</a>` : ""}`;
      if (!gone) paintFix();
      return;
    }
    if (gone || got === undefined) return;
    if (!got?.text.trim()) { // nothing was said (or the take was dropped for another one, which then says so itself)
      if (my === takes) { tries[i] = { peek: tries[i]?.peek, note: "Didn't catch that" }; paintFix(); }
      return;
    }
    micNote = "";
    const m = spokenMatch(got.text, ways.length > 1 ? [...ways, e.better] : ways);
    // All but a word passes, but not when that word is the mistake itself: a take as close to what was said in the
    // conversation as to its correction is the mistake again.
    const again = !m.exact && spokenMatch(got.text, [e.you_said || ""]).share >= m.share && !spokenMatch(e.you_said || "", [m.target]).exact;
    if (m.ok && !again) return passRow(i);
    tries[i] = { heard: (e.resaid || 0) ? esc(got.text) : m.html || esc(got.text) }; // (from memory: the words heard, not marked against the sentence, which would show it)
    paintFix();
  };
  const dropRow = async (i, back) => {
    if (sayMic.recording === i) { takes++; sayMic.cancel(); }
    try {
      const res = await de(`session/${sid}/error-drop`, back ? { i, undo: true } : { i });
      back ? undo.delete(i) : undo.add(i);
      delete tries[i];
      apply(res.session);
      refreshBadges(); // (its review card may have gone, or come back)
    } catch (err) { toast(err.message); }
  };
  const onKey = (e) => {
    if (e.code !== "Space" || e.metaKey || e.ctrlKey || e.altKey || e.shiftKey || e.target.closest?.("input, textarea, select, button, a, [contenteditable], #assistant")) return;
    const i = nextRow();
    if (i === null) return;
    e.preventDefault(); // (the page doesn't scroll under the key)
    if (!e.repeat) sayRow(i);
  };
  if (fixCard) {
    paintFix();
    fixCard.addEventListener("click", (e) => {
      const act = e.target.closest("[data-act]")?.dataset.act, i = +e.target.closest(".err-row")?.dataset.i;
      if (!act || Number.isNaN(i)) return;
      if (act === "say") sayRow(i);
      else if (act === "misheard") passRow(i);
      else if (act === "peek") { tries[i] = { ...tries[i], peek: true }; paintFix(); }
      else if (act === "drop") dropRow(i);
      else if (act === "undo") dropRow(i, true);
    });
    window.addEventListener("keydown", onKey);
  }
  // Get feedback again: the same review, from the saved conversation, and all a first one does (the step, the cards,
  // a Test out's part, a Prüfung's score: again, written by this request); the page is drawn again with it, if still in front.
  $("#review-again", view)?.addEventListener("click", async (e) => {
    const here = location.hash;
    e.currentTarget.disabled = true;
    $("#no-feedback p", view).innerHTML = `<span class="spark spin">${ICONS.spark}</span> Claude is writing your feedback…`;
    try { const rec = await job(`session/${sid}/review`, {}); if (rec.again) await examResult(rec); } catch (err) { toast(err.message); }
    refreshBadges();
    if (!gone && location.hash === here) redraw(true);
  });
  $("#add-up")?.addEventListener("click", async (e) => {
    const res = await de("cards/add", { cards: d.upgrades.map((u) => ({ kind: "phrase", front: u.en, de: u.de, back: u.de, ex: u.example, ...(u.level ? { level: u.level, level_src: "claude" } : {}) })) });
    toast(addedText(res)); e.target.disabled = true; refreshBadges();
  });
  pageContext.set(() => ({ label: "Deutsch · Speaking debrief", thread: deThread(),
    // (what it was and how it went in a line or two; the review turn by turn, the goals, the mistakes: get_result speak:<id>)
    context: { page: "Deutsch hub: the debrief of a speaking session",
      session: `${r.title || "Session"} · ${r.testout ? "Test out's conversation" : KIND_NAME[r.mode] || r.mode}` + (r.unit ? ` of unit ${r.unit}` : "") + (r.help ? `, with the ${HELP_NAME[r.help]}` : "") + ` (get_result speak:${sid})`,
      result: !d ? (r.debrief_error ? "the feedback couldn't be written: the page's Get feedback again writes it" : "too short for feedback: nothing was judged")
        : [r.mode === "guided" && d.turns?.length ? `${d.turns.filter((x) => x.ok).length} of ${d.turns.length} turns right` : "",
          (r.goals || []).length && r.mode !== "guided" ? `${r.goals.filter((g) => g.done && !g.optional).length} of ${r.goals.filter((g) => !g.optional).length} goals` : "",
          d.band ? `level ${bandName(d.band)}` : "", r.mostly_typed ? "more than a third typed: it doesn't count as speaking" : "",
          r.testout && r.clear ? `Test out's part: ${r.clear.ok ? "passed" : r.clear.short ? "too short" : r.clear.typed ? "more than a third typed" : "not yet"}` : "",
          d.next_focus ? `next time: ${d.next_focus}` : ""].filter(Boolean).join("; "),
      ...((d?.errors || []).some((e) => !e.dropped) ? { said_again: `${d.errors.filter((e) => !e.dropped && (e.resaid || 0) >= 2).length} of ${d.errors.filter((e) => !e.dropped).length} corrected sentences said from memory`
        + (d.errors.some((e) => e.dropped) ? `; ${d.errors.filter((e) => e.dropped).length} taken off as misheard` : "") } : {}),
      transcript: (r.turns || []).map((t) => `${t.who === "you" ? "Learner" : "Partner"}: ${parse(t.text).say || t.text}`).join("\n").slice(-4000),
      corrections: (d?.errors || []).filter((e) => !e.dropped).map((e) => `${e.you_said} → ${e.better} (${e.topic})`).join("\n") },
    suggestions: ["Explain my most important mistake.", "Make me practise these corrections.", "How can I sound more natural?"] }));
  // (Tandem: the debrief of the conversation just ended here is being read: what the teacher opens meanwhile waits,
  // offered, teacher-mode.js openInPanel)
  const fresh = endedHere === sid;
  if (fresh) endedHere = null;
  return { unmount() { gone = true; sayMic.close(); window.removeEventListener("keydown", onKey); }, reading: () => fresh };
}
