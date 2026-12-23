// Chat page. The conversation is kept in the page and sent to /api/chat (App/chat.py), which lets Claude look
// things up in the parsed reports through the MCP server. Reloading the page starts a new conversation.
(function () {
  const $ = (id) => document.getElementById(id);
  const log = $("chat-log"), form = $("chat-form"), input = $("chat-input"), send = $("chat-send"), empty = $("chat-empty");
  if (!form) return;
  const MAX = 180;

  function add(text, who) {
    if (empty) empty.remove();
    const m = document.createElement("div");
    m.className = "msg " + who;
    m.textContent = text;
    log.appendChild(m);
    log.scrollTop = log.scrollHeight;
    return m;
  }

  const history = [];
  let busy = false;

  async function reply(text) {
    history.push({ role: "user", content: text });
    try {
      const res = await fetch("/api/chat", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ messages: history }) });
      if (res.status === 401) { location.href = "/auth/login"; return ""; }
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Something went wrong.");
      history.push({ role: "assistant", content: data.answer });
      return data.answer;
    } catch (e) {
      history.pop();                      // not answered: don't send it again with the next question
      return e.message || "Something went wrong.";
    }
  }

  function grow() {
    input.style.height = "auto";
    input.style.height = Math.min(input.scrollHeight, MAX) + "px";
    input.style.overflowY = input.scrollHeight > MAX ? "auto" : "hidden";
    send.disabled = busy || !input.value.trim();
  }

  async function submit(text) {
    text = text.trim();
    if (!text || busy) return;
    busy = true;
    add(text, "user");
    input.value = "";
    grow();
    const waiting = add("Looking it up...", "bot pending");
    const answer = await reply(text);
    waiting.remove();
    add(answer, "bot");
    busy = false;
    grow();
  }

  input.addEventListener("input", grow);
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); submit(input.value); }
  });
  form.addEventListener("submit", (e) => { e.preventDefault(); submit(input.value); });
  document.querySelectorAll(".suggestion").forEach((b) => b.addEventListener("click", () => submit(b.textContent)));
  input.focus();
})();
