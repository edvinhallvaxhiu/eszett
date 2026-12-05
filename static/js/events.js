// The server-sent event stream: the assistant's events, and the German course's (voice mode, Claude jobs, the
// Playground, the Learner Mind, and Teacher mode's: what the learner did, and the day's plan), which pages listen for
// on the document.

/** One EventSource for everything the server pushes. */
export function connectEvents(onAssistantEvent) {
  const es = new EventSource("/api/events");
  const assistantTypes = ["assistant.user", "assistant.init", "assistant.text_start", "assistant.text_delta",
    "assistant.tool", "assistant.tool_start", "assistant.tool_result", "assistant.error", "assistant.done", "assistant.reset",
    "assistant.compact_start", "assistant.compacted"];
  for (const t of assistantTypes) es.addEventListener(t, (e) => onAssistantEvent(t, JSON.parse(e.data)));
  for (const t of ["voice.delta", "voice.done", "voice.setup", "voice.stt", "de.job", "de.cards", "de.pg", "de.mind", "de.activity", "de.agentic"])
    es.addEventListener(t, (e) => document.dispatchEvent(new CustomEvent("server-event", { detail: { type: t, data: JSON.parse(e.data) } })));
}
