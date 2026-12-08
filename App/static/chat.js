// Chat page: only the screen for now. Messages stay in the page and are not sent anywhere.
// To connect a real backend later, replace reply() with a call to an API endpoint.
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
  }

  async function reply(text) {
    return "The assistant isn't connected yet. Soon you'll be able to ask questions about the parsed reports here.";
  }

  function grow() {
    input.style.height = "auto";
    input.style.height = Math.min(input.scrollHeight, MAX) + "px";
    input.style.overflowY = input.scrollHeight > MAX ? "auto" : "hidden";
    send.disabled = !input.value.trim();
  }

  async function submit(text) {
    text = text.trim();
    if (!text) return;
    add(text, "user");
    input.value = "";
    grow();
    add(await reply(text), "bot");
  }

  input.addEventListener("input", grow);
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); submit(input.value); }
  });
  form.addEventListener("submit", (e) => { e.preventDefault(); submit(input.value); });
  document.querySelectorAll(".suggestion").forEach((b) => b.addEventListener("click", () => submit(b.textContent)));
  input.focus();
})();
