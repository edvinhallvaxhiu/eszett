// The server-sent event stream: the assistant's events, and the German course's (voice mode, Claude jobs, the
// Playground, the Learner Mind, and Teacher mode's: what the learner did, and the day's plan), which pages listen for
// on the document.

/** One EventSource for everything the server pushes. A stream that drops (the server restarted, the network) comes back
    by itself (EventSource retries; one it gave up on is opened again here), but what it missed meanwhile is never sent
    again: onReconnect, once it is back, asks the server where things stand (assistant.js resyncAssistant: a reply whose
    end was missed would otherwise say "Thinking…" for good). */
export function connectEvents(onAssistantEvent, onReconnect = null) {
  let dropped = false;
  const open = () => {
    const es = new EventSource("/api/events");
    const assistantTypes = ["assistant.user", "assistant.init", "assistant.text_start", "assistant.text_delta",
      "assistant.tool", "assistant.tool_start", "assistant.tool_result", "assistant.error", "assistant.done", "assistant.reset",
      "assistant.compact_start", "assistant.compacted"];
    for (const t of assistantTypes) es.addEventListener(t, (e) => onAssistantEvent(t, JSON.parse(e.data)));
    for (const t of ["voice.delta", "voice.done", "voice.setup", "voice.stt", "de.job", "de.cards", "de.pg", "de.mind", "de.activity", "de.agentic"])
      es.addEventListener(t, (e) => document.dispatchEvent(new CustomEvent("server-event", { detail: { type: t, data: JSON.parse(e.data) } })));
    es.onerror = () => { dropped = true; if (es.readyState === EventSource.CLOSED) setTimeout(open, 3000); };
    es.onopen = () => { if (dropped) { dropped = false; onReconnect?.(); } };
  };
  open();
}
