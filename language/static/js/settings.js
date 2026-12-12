// Deutsch · Settings: daily time, how the tutor teaches, the exam goal (saved through the Learner Mind) and the voice.
import { $, $$, esc, ICONS, pageContext, toast, modal } from "/js/core.js";
import { de, speak, stopSpeaking, germanVoices, voicePrefs, setVoicePrefs, hasPremiumVoice, refreshAzure, useAzure, azureVoice, studyKind, deThread, hubTabs, LEVELS, fmtDate, fmtDuration } from "./common.js";

const EXAMS = ["Goethe", "telc", "ÖSD"];
const PARTS = ["Lesen", "Hören", "Schreiben", "Sprechen"];

/** The voice picker: the better voices (when there) by country, then the Mac's. */
function voiceOptions(az) {
  const mac = germanVoices().some((v) => v.name === voicePrefs.name) ? voicePrefs.name : ""; // gone from this Mac: the best one speaks
  const cur = useAzure() ? "az:" + azureVoice() : "mac:" + mac;
  const opt = (v, label) => `<option value="${esc(v)}" ${v === cur ? "selected" : ""}>${esc(label)}</option>`;
  const groups = az.available ? [...new Set(az.voices.map((v) => v.region))].map((r) => `<optgroup label="Better voices · ${esc(r)}">${az.voices.filter((v) => v.region === r)
    .map((v) => opt("az:" + v.name, `${v.label} (${v.gender === "f" ? "female" : "male"})${v.name === az.default ? " · default" : ""}`)).join("")}</optgroup>`) : [];
  return groups.join("") + `<optgroup label="This Mac">${opt("mac:", "Best German voice")}${germanVoices().map((v) => opt("mac:" + v.name, v.name)).join("")}</optgroup>`;
}

/** A setting's buttons: the one pressed is marked at once and saved; a save that fails shows the value the server holds
    again (unless a later press, still saving, has taken over). */
function segSaves(buttons, key, conv, set, held, save) {
  const mark = (v) => buttons.forEach((x) => x.classList.toggle("on", x.dataset.v === String(v)));
  let shown = buttons.find((x) => x.classList.contains("on"))?.dataset.v; // (the server's value as drawn: a default when it holds none)
  buttons.forEach((b) => b.onclick = async () => {
    const v = set[key] = conv(b.dataset.v);
    mark(v);
    try {
      await save({ [key]: v });
      held[key] = v;
      shown = b.dataset.v;
    } catch (e) {
      toast(e.message);
      if (set[key] === v) { set[key] = held[key]; mark(shown); }
    }
  });
}

const seg = (id, options, on) => `<span class="seg small-seg" id="${id}">${options.map(([v, l, tip]) => `<button data-v="${v}" class="${String(on) === String(v) ? "on" : ""}"${tip ? ` title="${esc(tip)}"` : ""}>${l}</button>`).join("")}</span>`;

export async function render(view) {
  studyKind("browse");
  const [s, az] = await Promise.all([de("state"), refreshAzure()]);
  const set = s.settings, held = { ...set }; // (held: what the server holds, which a failed save goes back to)
  let exam = s.exam, editing = !exam, form = null;
  view.innerHTML = `<div class="page scroll fade-top"><div class="page-inner narrow set-page">
    <div class="page-head"><div><h1>Settings</h1></div>${hubTabs("Settings")}</div>
    <section class="card set-rows">
      <div class="set-row"><span>Daily time</span>${seg("set-daily", [20, 40, 60, 90].map((m) => [m, fmtDuration(m)]), set.daily_minutes)}</div>
      <div class="set-row"><span>Reviews a day</span>${seg("set-reviews", [[30, "30"], [50, "50"], [80, "80"], [120, "120"], [0, "No limit"]], set.daily_reviews)}</div>
      <div class="set-row"><span title="Fewer on a day when the next days' reviews are already full">New words a day, at most</span>${seg("set-new", [...new Set([5, 10, 15, 20, 30, set.daily_new])].filter(Number.isFinite).sort((a, b) => a - b).map((n) => [n, String(n)]), set.daily_new)}</div>
      <div class="set-row"><span class="set-label">New words at a time<span class="muted small">How many you meet before you practise them: each is then typed until it is right 3 times</span></span>${seg("set-group", [...new Set([5, 10, 15, 20, 30, set.word_group ?? 15])].filter(Number.isFinite).sort((a, b) => a - b).map((n) => [n, String(n)]), set.word_group ?? 15)}</div>
      <div class="set-row"><span>The tutor explains in</span>${seg("set-lang", [["auto", "Auto (by level)"], ["en", "English"], ["de", "German"]], set.explain_lang)}</div>
      <div class="set-row"><span>Mistakes from speaking and writing</span>${seg("set-cards", [[true, "Become review cards"], [false, "Only in the debrief"]], set.auto_cards)}</div>
      <div class="set-row"><span class="set-label">Old words asked in sentences<span class="muted small">In Review, a word you've known 3+ weeks from a level behind yours takes turns with being asked inside a sentence of a later level</span></span>${seg("set-evolve", [[true, "On"], [false, "Off"]], set.evolve_cards ?? true)}</div>
      <div class="set-row"><span class="set-label">Background model<span class="muted small">Used for Tandem's daily plan and for keeping your memories</span></span>${seg("set-bg", [["", "Default", "Claude Code's own setting"], ["opus", "Opus"], ["sonnet", "Sonnet"], ["haiku", "Haiku"]], set.background_model ?? "sonnet")}</div>
    </section>
    <section class="card"><div class="card-head"><h3>Tandem</h3></div>
      <div class="set-rows"><div class="set-row"><span class="set-label">A teacher who leads you through the course, in one long conversation.
        <span class="muted small">Tandem uses more of your Claude usage than working through the course on your own.</span></span>
        <button class="btn" id="tm-reset">Reset Tandem…</button></div></div></section>
    <section class="card"><div class="card-head"><h3>Your progress</h3></div>
      <div class="set-rows"><div class="set-row"><span class="set-label">Everything you've done here, in one zip file.
        <span class="muted small">Your cards, settings and the like are also copied each day, before the day's first save, into your progress folder's backups/ (the last 14 days).</span></span>
        <button class="btn" id="set-export">Export my progress</button></div></div></section>
    <section class="card"><div class="card-head"><h3>Exam goal</h3></div><div id="set-exam"></div></section>
    <section class="card"><div class="card-head"><h3>Voice</h3></div>
      <div class="set-rows">
        <div class="set-row"><span>Turn taking</span>${seg("set-turns", [["auto", "Hands-free"], ["hold", "Hold Space"]], set.turns)}</div>
        <div class="set-row"><span>Corrections</span>${seg("set-corr", [["after", "After the session"], ["live", "As we go"]], set.corrections)}</div>
        <div class="set-row"><span>Partner model</span>${seg("set-model", [["haiku", "Fastest", "Haiku: answers fastest"], ["sonnet", "Balanced", "Sonnet"], ["opus", "Best", "Opus: slower"]], ["haiku", "sonnet", "opus"].includes(set.talk_model) ? set.talk_model : "haiku")}</div>
        <div class="set-row"><span>Claude's voice</span><select id="set-voice" aria-label="Claude's voice">${voiceOptions(az)}</select></div>
        <label class="set-row"><span>Speed <span class="muted small" id="rate-v">${voicePrefs.rate}×</span></span><input type="range" id="set-rate" min="0.6" max="1.15" step="0.05" value="${voicePrefs.rate}"></label>
        <div class="set-row"><span class="muted small">${az.available ? `Better voices · ${az.usage.chars.toLocaleString("en")} of ${az.usage.limit.toLocaleString("en")} characters this month${az.paused ? " · paused for a moment" : ""}`
          : az.error ? `${esc(az.error)}. The Mac's voice speaks meanwhile.`
          : hasPremiumVoice() ? "" : `For a much more natural voice: System Settings → Accessibility → Spoken Content → System voice → Manage Voices → German → Anna (Premium) or Petra/Markus (Premium). Then reload.`}</span><button class="btn" id="test-voice">Test the voice</button></div>
      </div>
    </section>
  </div></div>`;

  for (const [sel, key, conv] of [["#set-daily", "daily_minutes", Number], ["#set-reviews", "daily_reviews", Number], ["#set-new", "daily_new", Number], ["#set-group", "word_group", Number], ["#set-lang", "explain_lang", String], ["#set-cards", "auto_cards", (v) => v === "true"], ["#set-evolve", "evolve_cards", (v) => v === "true"],
    ["#set-turns", "turns", String], ["#set-corr", "corrections", String], ["#set-model", "talk_model", String], ["#set-bg", "background_model", String]])
    segSaves($$(`${sel} button`, view), key, conv, set, held, (patch) => de("settings", patch));
  $("#set-voice", view).onchange = (e) => { // "az:<name>" a better voice, "mac:<name>" (or "mac:") one of the Mac's
    const v = e.target.value, name = v.slice(v.indexOf(":") + 1);
    setVoicePrefs(v.startsWith("az:") ? { engine: "azure", azure: name } : { engine: "mac", name });
    speak("Hallo! Schön, dass du da bist."); // (speak cuts off whatever is still being said)
  };
  $("#set-rate", view).oninput = (e) => { setVoicePrefs({ rate: +e.target.value }); $("#rate-v", view).textContent = e.target.value + "×"; };
  $("#tm-reset", view).onclick = resetTandem;
  $("#set-export", view).onclick = (e) => exportProgress(e.currentTarget);
  $("#test-voice", view).onclick = () => { stopSpeaking(); speak("Hallo! Schön, dass du da bist. Wollen wir ein bisschen Deutsch sprechen?"); };

  /* ----- the exam goal: what's set, or the form ----- */
  const examBox = $("#set-exam", view);
  const paintExam = () => {
    if (exam && !editing) {
      const left = exam.days_left;
      examBox.innerHTML = `<div class="set-row">
        <span class="mk-exam-what"><b>${esc(exam.exam)} ${esc(exam.level)}</b><span class="muted small">${[exam.date ? fmtDate(exam.date + "T12:00") : "", left == null ? "" : `${Math.abs(left)} ${left < 0 ? "days ago" : left === 1 ? "day left" : "days left"}`].filter(Boolean).join(" · ")}</span>
          ${exam.parts.length ? `<span class="chips">${exam.parts.map((p) => `<span class="chip">${esc(p)}</span>`).join("")}</span>` : `<span class="muted small">All four parts</span>`}</span>
        <button class="btn" data-exam-edit>${ICONS.pencil}Edit</button></div>`;
      return;
    }
    const f = form || (form = { exam: exam?.exam || "Goethe", level: exam?.level || "B1", date: exam?.date || "", parts: [...(exam?.parts || [])] });
    examBox.innerHTML = `<div class="set-rows">
      <div class="set-row"><span>Exam</span><span class="seg small-seg" data-f="exam">${[...EXAMS, "none"].map((e) => `<button data-v="${e}" class="${f.exam === e ? "on" : ""}">${e === "none" ? "None" : e}</button>`).join("")}</span></div>
      ${f.exam === "none" ? "" : `<div class="set-row"><span>Level</span><span class="seg small-seg" data-f="level">${LEVELS.map((l) => `<button data-v="${l}" class="${f.level === l ? "on" : ""}">${l}</button>`).join("")}</span></div>
      <label class="set-row"><span>Date</span><input type="date" class="text-in" data-f="date" value="${esc(f.date)}"></label>
      <div class="set-row"><span>Parts to focus on <span class="muted small">(none: all four)</span></span><span class="chips">${PARTS.map((p) => `<button class="fchip ${f.parts.includes(p) ? "on" : ""}" data-part="${p}">${p}</button>`).join("")}</span></div>`}
      <div class="row-gap"><button class="btn primary small" data-exam-save>${f.exam === "none" ? "Save: no exam" : "Save"}</button>${exam ? `<button class="btn ghost small" data-exam-cancel>Cancel</button>` : ""}</div></div>`;
  };
  examBox.addEventListener("click", async (e) => {
    const t = e.target.closest("button");
    if (!t) return;
    if (t.dataset.examEdit !== undefined) { editing = true; form = null; return paintExam(); }
    if (t.dataset.examCancel !== undefined) { editing = false; form = null; return paintExam(); }
    if (t.closest("[data-f]") && t.dataset.v) { form[t.closest("[data-f]").dataset.f] = t.dataset.v; return paintExam(); }
    if (t.dataset.part) { const p = form.parts; p.includes(t.dataset.part) ? p.splice(p.indexOf(t.dataset.part), 1) : p.push(t.dataset.part); return paintExam(); }
    if (t.dataset.examSave !== undefined) {
      if (form.exam !== "none" && !form.date) return toast("Pick the exam date.");
      t.disabled = true;
      try {
        const d = await de("mind/exam", { exam: form.exam, level: form.level, date: form.date, parts: form.parts });
        exam = d.exam; form = null; editing = !exam;
        paintExam();
      } catch (err) { toast(err.message); t.disabled = false; }
    }
  });
  for (const ev of ["input", "change"]) examBox.addEventListener(ev, (e) => { if (e.target.dataset.f === "date") form.date = e.target.value; });
  paintExam();

  pageContext.set(() => ({ label: "Deutsch · Settings", thread: deThread(),
    context: { page: "Deutsch hub: Settings", daily_minutes: set.daily_minutes, explain_lang: set.explain_lang, auto_cards: set.auto_cards, evolve_cards: set.evolve_cards,
      exam: exam ? `${exam.exam} ${exam.level} on ${exam.date}` : "none set" },
    suggestions: ["How much daily time do I need for my goal?", "Should the tutor explain in German yet?"] }));
  return { unmount() { stopSpeaking(); } };
}

/** Settings → Your progress: the learner's progress folder as one zip (GET progress/export), downloaded as Memories'
    export is. */
async function exportProgress(btn) {
  btn.disabled = true;
  try {
    const r = await de("progress/export");
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([Uint8Array.from(atob(r.zip_b64), (c) => c.charCodeAt(0))], { type: "application/zip" }));
    a.download = r.name;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 10_000);
  } catch (e) { toast(e.message); }
  btn.disabled = false;
}

/** Settings → Tandem → Reset: the conversation only, or the conversation and its memory (POST ag/reset; what goes is
    kept in the app's trash). This window forgets its Tandem chat and what it kept about Tandem. */
async function resetTandem() {
  const opt = (value, title, text, on) => `<label class="tm-reset-opt"><input type="radio" name="tm-reset" value="${value}" ${on ? "checked" : ""}>
    <span><b>${title}</b><span class="muted small">${text}</span></span></label>`;
  const choice = await modal({
    title: "Reset Tandem?",
    body: `<div class="tm-reset-opts">${opt("chat", "The conversation only", "The chat starts over. Your teacher keeps its plan, reminders, notes and the cards it made.", true)}
      ${opt("memory", "The conversation and its memory", "Also its plan for today, reminders, notes, the sections it marked done, and its cards. Your course progress, review cards and memories stay.")}</div>
      <p class="muted small">What's removed is kept in the app's trash (language/content/profiles/.trash/), so it can be restored by hand.</p>`,
    actions: [{ label: "Cancel", value: () => null }, { label: "Reset", primary: true, danger: true, value: (n) => n.querySelector("input[name=tm-reset]:checked")?.value || "chat" }],
  });
  if (!choice) return;
  try {
    await de("ag/reset", { memory: choice === "memory" });
  } catch (e) { return toast(e.message); }
  const [{ dropThread }, { agThread, forgetTandemWindow }] = await Promise.all([import("/js/assistant.js"), import("/js/teacher-mode.js")]);
  dropThread(agThread());
  forgetTandemWindow();
  toast(choice === "memory" ? "Tandem starts over: its conversation and memory are reset" : "Tandem's conversation starts over");
}
