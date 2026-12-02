// Interface de Jarvis : chat en streaming, reconnaissance vocale et synthèse vocale du navigateur.
(() => {
  const $ = (id) => document.getElementById(id);
  const chat = $("chat"), form = $("form"), input = $("input");
  const micBtn = $("micBtn"), ttsBtn = $("ttsBtn"), orb = $("orb"), statusEl = $("status");

  const store = {
    get(k, d) { try { const v = localStorage.getItem(k); return v === null ? d : v; } catch { return d; } },
    set(k, v) { try { localStorage.setItem(k, v); } catch {} },
  };

  let conversationId = null;
  let busy = false;
  let ttsOn = store.get("jarvis.tts", "1") === "1";
  let password = store.get("jarvis.password", "");

  // ---------- Affichage ----------
  function setState(state, text) {
    orb.className = "orb " + (state || "");
    statusEl.textContent = text;
  }

  function addMsg(cls, text = "") {
    const el = document.createElement("div");
    el.className = "msg " + cls;
    el.textContent = text;
    chat.appendChild(el);
    chat.scrollTop = chat.scrollHeight;
    return el;
  }

  function addTool(label) {
    const el = document.createElement("div");
    el.className = "tool";
    el.textContent = label + "…";
    chat.appendChild(el);
    chat.scrollTop = chat.scrollHeight;
  }

  // ---------- Synthèse vocale ----------
  let frVoice = null;
  function pickVoice() {
    const voices = speechSynthesis.getVoices().filter((v) => v.lang.toLowerCase().startsWith("fr"));
    frVoice = voices.find((v) => /google|thomas|daniel|paul|henri/i.test(v.name)) || voices[0] || null;
  }
  if ("speechSynthesis" in window) {
    pickVoice();
    speechSynthesis.onvoiceschanged = pickVoice;
  }

  function cleanForSpeech(text) {
    return text
      .replace(/\[([^\]]+)\]\([^)]+\)/g, "$1")
      .replace(/https?:\/\/\S+/g, "")
      .replace(/[*_#`>|]/g, "")
      .trim();
  }

  function speak(text) {
    if (!ttsOn || !("speechSynthesis" in window) || !text.trim()) return;
    speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(cleanForSpeech(text));
    u.lang = "fr-FR";
    if (frVoice) u.voice = frVoice;
    u.rate = 1.05;
    u.onstart = () => setState("speaking", "Parle…");
    u.onend = () => setState("", "En ligne");
    speechSynthesis.speak(u);
  }

  ttsBtn.classList.toggle("on", ttsOn);
  ttsBtn.setAttribute("aria-pressed", String(ttsOn));
  ttsBtn.onclick = () => {
    ttsOn = !ttsOn;
    store.set("jarvis.tts", ttsOn ? "1" : "0");
    ttsBtn.classList.toggle("on", ttsOn);
    ttsBtn.setAttribute("aria-pressed", String(ttsOn));
    if (!ttsOn && "speechSynthesis" in window) speechSynthesis.cancel();
  };

  // ---------- Reconnaissance vocale ----------
  const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  let recognition = null, listening = false;

  if (Recognition) {
    recognition = new Recognition();
    recognition.lang = "fr-FR";
    recognition.interimResults = true;
    recognition.continuous = false;

    recognition.onresult = (e) => {
      let transcript = "";
      for (const r of e.results) transcript += r[0].transcript;
      input.value = transcript;
      if (e.results[e.results.length - 1].isFinal) {
        stopListening();
        if (transcript.trim()) send(transcript);
      }
    };
    recognition.onerror = (e) => {
      stopListening();
      if (e.error === "not-allowed") addMsg("bot error", "Accès au micro refusé. Autorise-le dans les réglages du navigateur.");
    };
    recognition.onend = () => { if (listening) stopListening(); };
  } else {
    micBtn.disabled = true;
    micBtn.title = "Reconnaissance vocale non disponible dans ce navigateur (utilise Chrome ou Edge)";
  }

  function startListening() {
    if (!recognition || listening || busy) return;
    if ("speechSynthesis" in window) speechSynthesis.cancel();
    listening = true;
    micBtn.classList.add("listening");
    setState("listening", "J'écoute…");
    input.value = "";
    try { recognition.start(); } catch { stopListening(); }
  }

  function stopListening() {
    if (!listening) return;
    listening = false;
    micBtn.classList.remove("listening");
    try { recognition.stop(); } catch {}
    if (!busy) setState("", "En ligne");
  }

  micBtn.onclick = () => (listening ? stopListening() : startListening());

  // Maintenir Espace (hors du champ texte) pour parler.
  document.addEventListener("keydown", (e) => {
    if (e.code === "Space" && document.activeElement !== input && !e.repeat) { e.preventDefault(); startListening(); }
  });

  // ---------- Échanges avec le serveur ----------
  function headers() {
    const h = { "Content-Type": "application/json" };
    if (password) h["X-Jarvis-Password"] = password;
    return h;
  }

  async function send(text) {
    text = text.trim();
    if (!text || busy) return;
    busy = true;
    input.value = "";
    addMsg("user", text);
    setState("thinking", "Réfléchit…");

    let botEl = null, full = "";
    try {
      const res = await fetch("/api/chat", {
        method: "POST",
        headers: headers(),
        body: JSON.stringify({ message: text, conversation_id: conversationId }),
      });
      if (res.status === 401) {
        password = prompt("Mot de passe de Jarvis :") || "";
        store.set("jarvis.password", password);
        busy = false;
        chat.lastChild.remove();
        return send(text);
      }
      if (!res.ok) throw new Error("HTTP " + res.status);

      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        let idx;
        while ((idx = buffer.indexOf("\n\n")) >= 0) {
          const chunk = buffer.slice(0, idx);
          buffer = buffer.slice(idx + 2);
          if (!chunk.startsWith("data: ")) continue;
          const ev = JSON.parse(chunk.slice(6));
          if (ev.type === "start" || ev.type === "done") {
            conversationId = ev.conversation_id;
          } else if (ev.type === "text") {
            if (!botEl) botEl = addMsg("bot");
            full += ev.text;
            botEl.textContent = full;
            chat.scrollTop = chat.scrollHeight;
          } else if (ev.type === "tool") {
            addTool(ev.label);
            botEl = null; // le texte après l'outil va dans une nouvelle bulle
          } else if (ev.type === "error") {
            addMsg("bot error", ev.message);
          }
        }
      }
    } catch (err) {
      addMsg("bot error", "Connexion au serveur Jarvis perdue (" + err.message + ").");
    } finally {
      busy = false;
      setState("", "En ligne");
      speak(full);
    }
  }

  form.onsubmit = (e) => { e.preventDefault(); send(input.value); };

  $("newBtn").onclick = () => {
    conversationId = null;
    chat.innerHTML = "";
    addMsg("bot intro", "Nouvelle conversation. Je vous écoute.");
  };

  // ---------- Mémoire ----------
  async function showMemory() {
    const list = $("memList");
    list.innerHTML = "<li>Chargement…</li>";
    $("memDialog").showModal();
    try {
      const res = await fetch("/api/memory", { headers: headers() });
      const facts = await res.json();
      list.innerHTML = "";
      if (!facts.length) list.innerHTML = "<li>Aucun souvenir pour l'instant. Dites « retiens que… ».</li>";
      for (const f of facts) {
        const li = document.createElement("li");
        const span = document.createElement("span");
        span.textContent = f.fact;
        const del = document.createElement("button");
        del.textContent = "Oublier";
        del.onclick = async () => {
          await fetch("/api/memory/" + f.id, { method: "DELETE", headers: headers() });
          li.remove();
        };
        li.append(span, del);
        list.appendChild(li);
      }
    } catch {
      list.innerHTML = "<li>Impossible de charger la mémoire.</li>";
    }
  }
  $("memBtn").onclick = showMemory;
})();
