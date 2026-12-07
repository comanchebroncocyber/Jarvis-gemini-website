/* J.A.R.V.I.S. frontend: single-page app with hash routing and browser speech I/O. */
(() => {
  "use strict";

  const state = {
    token: localStorage.getItem("jarvis_token"),
    user: null,
    conversationId: null,
    conversations: [],
    voiceOn: true,
    listening: false,
    recognition: null,
    busy: false,
    timers: [],
    toastTimer: null,
    errorReset: null,
  };

  const STATUS = {
    idle: "Standing by, sir.",
    listening: "Listening, sir...",
    processing: "Processing...",
    speaking: "Speaking...",
    error: "Something went wrong, sir.",
  };

  const $ = (sel) => document.querySelector(sel);
  const app = $("#app");

  /* ---------- helpers ---------- */

  function el(tag, attrs = {}, ...children) {
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) {
      if (k === "class") node.className = v;
      else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
      else node.setAttribute(k, v);
    }
    for (const c of children) node.append(c);
    return node;
  }

  function toast(message, isError = false) {
    const t = $("#toast");
    t.textContent = message;
    t.className = "toast" + (isError ? " err-toast" : "");
    clearTimeout(state.toastTimer);
    state.toastTimer = setTimeout(() => t.classList.add("hidden"), 4500);
  }

  function clearTimers() {
    state.timers.forEach((id) => clearInterval(id));
    state.timers = [];
  }

  function navigate(hash) {
    if (location.hash === hash) route();
    else location.hash = hash;
  }

  function coreHTML(extraClass = "") {
    return `<div class="core-wrap ${extraClass}" id="core" aria-hidden="true">
      <div class="ring r1"></div><div class="ring r2"></div>
      <div class="ring r3"></div><div class="ring r4"></div>
      <div class="core-glow"></div><div class="core-orb"></div>
    </div>`;
  }

  function setCore(s) {
    const core = $("#core");
    if (core) core.className = "core-wrap state-" + s;
    const status = $("#statusLine");
    if (status) status.textContent = STATUS[s] || STATUS.idle;
  }

  function flashError(message) {
    setCore("error");
    toast(message, true);
    clearTimeout(state.errorReset);
    state.errorReset = setTimeout(() => {
      if (!state.busy && !state.listening) setCore("idle");
    }, 4000);
  }

  /* ---------- API ---------- */

  async function api(path, opts = {}) {
    const headers = { "Content-Type": "application/json" };
    if (state.token) headers["Authorization"] = "Bearer " + state.token;
    const res = await fetch(path, {
      method: opts.method || "GET",
      headers,
      body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
    });
    let data = null;
    try { data = await res.json(); } catch (_) { /* empty body */ }
    if (!res.ok) {
      if (res.status === 401 && state.token && !path.startsWith("/api/auth/")) {
        signOut();
      }
      let message = `Request failed (${res.status})`;
      if (data && typeof data.detail === "string") message = data.detail;
      else if (data && Array.isArray(data.detail) && data.detail[0]) message = "Please check the form and try again.";
      throw new Error(message);
    }
    return data;
  }

  async function loadMe() {
    state.user = await api("/api/me");
    state.voiceOn = state.user.voice_enabled;
  }

  function signOut() {
    const token = state.token;
    state.token = null;
    state.user = null;
    state.conversationId = null;
    localStorage.removeItem("jarvis_token");
    stopSpeaking();
    if (token) {
      fetch("/api/auth/logout", { method: "POST", headers: { Authorization: "Bearer " + token } }).catch(() => {});
    }
    navigate("#/login");
  }

  /* ---------- routing ---------- */

  async function route() {
    clearTimers();
    const page = location.hash.replace(/^#\/?/, "") || "dashboard";

    if (!state.token) {
      renderAuth(page === "register" ? "register" : "login");
      return;
    }
    if (!state.user) {
      try { await loadMe(); } catch (_) { signOut(); return; }
    }
    if (page === "dashboard") return renderDashboard();
    if (page === "history") return renderHistory();
    if (page === "settings") return renderSettings();
    navigate("#/dashboard");
  }

  window.addEventListener("hashchange", route);

  /* ---------- auth pages ---------- */

  function renderAuth(mode) {
    const isRegister = mode === "register";
    app.innerHTML = `
      <div class="auth-wrap">
        ${coreHTML()}
        <div class="auth glass">
          <h1>J.A.R.V.I.S.</h1>
          <p class="sub">Just A Rather Very Intelligent System</p>
          <form id="authForm" novalidate>
            <label>Username
              <input name="username" autocomplete="username" required minlength="3" maxlength="32"
                     pattern="[A-Za-z0-9_.\\-]+" />
            </label>
            <label>Password
              <input name="password" type="password" required minlength="8" maxlength="128"
                     autocomplete="${isRegister ? "new-password" : "current-password"}" />
            </label>
            <button class="primary wide" type="submit" id="authSubmit">
              ${isRegister ? "Create account" : "Sign in"}
            </button>
          </form>
          <p class="err" id="authErr"></p>
          <p class="alt">${isRegister
            ? 'Already registered? <a href="#/login">Sign in</a>'
            : 'New here? <a href="#/register">Create an account</a>'}</p>
        </div>
      </div>`;

    $("#authForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const f = new FormData(e.target);
      const btn = $("#authSubmit");
      btn.disabled = true;
      $("#authErr").textContent = "";
      try {
        const data = await api(isRegister ? "/api/auth/register" : "/api/auth/login", {
          method: "POST",
          body: { username: f.get("username").trim(), password: f.get("password") },
        });
        state.token = data.token;
        localStorage.setItem("jarvis_token", data.token);
        state.user = null;
        navigate("#/dashboard");
      } catch (err) {
        $("#authErr").textContent = err.message;
      } finally {
        btn.disabled = false;
      }
    });
  }

  /* ---------- shell ---------- */

  function shell(content, active) {
    app.innerHTML = `
      <header class="topbar glass">
        <div class="brand">J.A.R.V.I.S.</div>
        <nav>
          <a href="#/dashboard" class="${active === "dashboard" ? "on" : ""}">Command</a>
          <a href="#/history" class="${active === "history" ? "on" : ""}">History</a>
          <a href="#/settings" class="${active === "settings" ? "on" : ""}">Settings</a>
          <button class="ghost small" id="logoutBtn">Sign out</button>
        </nav>
      </header>
      <main class="page">${content}</main>`;
    $("#logoutBtn").addEventListener("click", signOut);
  }

  /* ---------- dashboard ---------- */

  function renderDashboard() {
    const speechSupported = !!(window.SpeechRecognition || window.webkitSpeechRecognition);
    const ttsSupported = "speechSynthesis" in window;

    shell(`
      <div class="dash">
        <aside class="side glass">
          <div class="row">
            <h3>Conversations</h3>
            <div>
              <button class="primary small" id="newBtn">New</button>
              <button class="ghost small" id="clearBtn">Clear</button>
            </div>
          </div>
          <ul class="convs" id="convList"></ul>
          <div class="diag">
            <div>Local time <span id="clock"></span></div>
            <div>Messages this session <span id="msgCount">0</span></div>
            <div>Last reply latency <span id="latency">--</span></div>
            <div>Voice output <span id="voiceState"></span></div>
            <div>Microphone input <span>${speechSupported ? "Available" : "Unsupported"}</span></div>
            <div>Speech synthesis <span>${ttsSupported ? "Available" : "Unsupported"}</span></div>
          </div>
        </aside>

        <section class="main">
          <div class="core-area">
            ${coreHTML()}
            <div class="status" id="statusLine">${STATUS.idle}</div>
          </div>
          <div class="chat glass">
            <div class="log" id="log" role="log" aria-live="polite"></div>
            <div id="typing" class="typing hidden" aria-label="JARVIS is typing"><span></span><span></span><span></span></div>
          </div>
          <form id="composer" class="composer glass" autocomplete="off">
            <button type="button" class="mic" id="micBtn" title="Speak to JARVIS" aria-label="Start voice input">
              <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 15a3 3 0 0 0 3-3V6a3 3 0 0 0-6 0v6a3 3 0 0 0 3 3zm5-3a5 5 0 0 1-10 0H5a7 7 0 0 0 6 6.92V21h2v-2.08A7 7 0 0 0 19 12z"/></svg>
            </button>
            <input id="input" type="text" maxlength="4000" placeholder="Speak or type, sir..." aria-label="Message" />
            <button type="button" class="ghost" id="voiceBtn" title="Toggle spoken replies"></button>
            <button type="button" class="ghost" id="stopBtn" title="Stop speaking">Stop</button>
            <button type="submit" class="primary">Send</button>
          </form>
        </section>
      </div>`, "dashboard");

    $("#newBtn").addEventListener("click", newConversation);
    $("#clearBtn").addEventListener("click", clearConversation);
    $("#composer").addEventListener("submit", (e) => {
      e.preventDefault();
      const input = $("#input");
      const text = input.value;
      input.value = "";
      sendMessage(text);
    });
    $("#micBtn").addEventListener("click", toggleMic);
    $("#stopBtn").addEventListener("click", () => {
      stopSpeaking();
      if (state.listening && state.recognition) state.recognition.stop();
    });
    $("#voiceBtn").addEventListener("click", toggleVoice);
    updateVoiceUI();

    state.msgCount = 0;
    const startClock = () => {
      const c = $("#clock");
      if (c) c.textContent = new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
    };
    startClock();
    state.timers.push(setInterval(startClock, 1000));

    initConversations();
  }

  async function initConversations() {
    await loadConversations();
    if (state.conversations.length === 0) {
      await newConversation();
    } else if (!state.conversationId || !state.conversations.some((c) => c.id === state.conversationId)) {
      await selectConversation(state.conversations[0].id);
    }
  }

  async function loadConversations() {
    state.conversations = await api("/api/conversations");
    renderConvList();
  }

  function renderConvList() {
    const ul = $("#convList");
    if (!ul) return;
    ul.innerHTML = "";
    for (const c of state.conversations) {
      const btn = el("button", {
        class: c.id === state.conversationId ? "on" : "",
        title: c.title,
        onclick: () => selectConversation(c.id),
      }, c.title || "New conversation");
      ul.append(el("li", {}, btn));
    }
  }

  async function selectConversation(id) {
    state.conversationId = id;
    renderConvList();
    const log = $("#log");
    if (!log) return;
    log.innerHTML = "";
    const msgs = await api(`/api/conversations/${id}/messages`);
    if (msgs.length === 0) {
      addBubble("assistant", "Good day, sir. All systems are online. How may I assist you?");
    } else {
      msgs.forEach((m) => addBubble(m.role, m.content));
    }
    $("#msgCount").textContent = msgs.length;
  }

  async function newConversation() {
    try {
      const c = await api("/api/conversations", { method: "POST" });
      await loadConversations();
      await selectConversation(c.id);
    } catch (err) {
      toast(err.message, true);
    }
  }

  async function clearConversation() {
    if (!state.conversationId) return;
    try {
      await api(`/api/conversations/${state.conversationId}/messages`, { method: "DELETE" });
      await loadConversations();
      await selectConversation(state.conversationId);
      toast("Conversation cleared, sir.");
    } catch (err) {
      toast(err.message, true);
    }
  }

  function addBubble(role, text) {
    const log = $("#log");
    if (!log) return;
    const who = role === "user" ? (state.user ? state.user.username : "You") : role === "system" ? "System" : "JARVIS";
    const node = el("div", { class: "msg " + role },
      el("div", { class: "who" }, who),
      el("div", { class: "body" }, text));
    log.append(node);
    log.scrollTop = log.scrollHeight;
  }

  /* ---------- chat ---------- */

  async function sendMessage(raw) {
    const text = (raw || "").trim();
    if (!text || state.busy) return;
    if (!state.conversationId) {
      toast("Please start a conversation first.", true);
      return;
    }
    if (!state.user || !state.user.has_gemini_key) {
      toast("Please add your Gemini API key in Settings first, sir.", true);
      return;
    }

    stopSpeaking();
    addBubble("user", text);
    state.busy = true;
    setCore("processing");
    $("#typing").classList.remove("hidden");

    const t0 = performance.now();
    try {
      const data = await api("/api/chat", {
        method: "POST",
        body: { conversation_id: state.conversationId, message: text },
      });
      $("#latency").textContent = Math.round(performance.now() - t0) + " ms";
      $("#msgCount").textContent = Number($("#msgCount").textContent) + 2;
      addBubble("assistant", data.reply);
      loadConversations();
      state.busy = false;
      $("#typing").classList.add("hidden");
      if (!speak(data.reply)) setCore("idle");
    } catch (err) {
      state.busy = false;
      $("#typing").classList.add("hidden");
      addBubble("system", err.message);
      flashError(err.message);
    }
  }

  /* ---------- text to speech (British voice, interruptible) ---------- */

  function pickVoice() {
    const voices = window.speechSynthesis.getVoices();
    const preferred = ["Google UK English Male", "Daniel", "Arthur", "Google UK English Female", "Serena", "Kate"];
    for (const name of preferred) {
      const v = voices.find((x) => x.name.includes(name) && x.lang.startsWith("en"));
      if (v) return v;
    }
    return voices.find((x) => x.lang === "en-GB") || voices.find((x) => x.lang.startsWith("en-")) || null;
  }

  function speak(text) {
    if (!state.voiceOn || !("speechSynthesis" in window)) return false;
    const synth = window.speechSynthesis;
    synth.cancel();
    const voice = pickVoice();
    const chunks = text.match(/[^.!?\n]+[.!?]*/g) || [text];
    chunks.forEach((chunk, i) => {
      const u = new SpeechSynthesisUtterance(chunk.trim());
      if (voice) u.voice = voice;
      u.lang = voice ? voice.lang : "en-GB";
      u.rate = 1;
      u.pitch = 0.9;
      if (i === 0) u.onstart = () => setCore("speaking");
      if (i === chunks.length - 1) {
        const done = () => {
          if (!state.busy && !state.listening) setCore("idle");
        };
        u.onend = done;
        u.onerror = done;
      }
      synth.speak(u);
    });
    return true;
  }

  function stopSpeaking() {
    if ("speechSynthesis" in window) window.speechSynthesis.cancel();
    if (!state.busy && !state.listening) setCore("idle");
  }

  function updateVoiceUI() {
    const btn = $("#voiceBtn");
    const label = $("#voiceState");
    if (btn) btn.textContent = state.voiceOn ? "Voice: On" : "Voice: Off";
    if (label) label.textContent = state.voiceOn ? "On" : "Off";
  }

  async function toggleVoice() {
    state.voiceOn = !state.voiceOn;
    updateVoiceUI();
    if (!state.voiceOn) stopSpeaking();
    try {
      await api("/api/settings", { method: "PUT", body: { voice_enabled: state.voiceOn } });
      state.user.voice_enabled = state.voiceOn;
    } catch (err) {
      toast(err.message, true);
    }
  }

  /* ---------- speech recognition (microphone) ---------- */

  function setMicLive(on) {
    const mic = $("#micBtn");
    if (!mic) return;
    mic.classList.toggle("live", on);
    mic.setAttribute("aria-label", on ? "Stop listening" : "Start voice input");
  }

  function toggleMic() {
    if (state.listening) {
      if (state.recognition) state.recognition.stop();
      return;
    }
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SR) {
      toast("Voice input is not supported in this browser. Try Chrome, Edge or Safari.", true);
      return;
    }

    stopSpeaking(); // interrupt JARVIS if he is speaking

    const rec = new SR();
    rec.lang = "en-GB";
    rec.interimResults = true;
    rec.continuous = false;
    rec.maxAlternatives = 1;
    let finalText = "";

    rec.onstart = () => {
      state.listening = true;
      setMicLive(true);
      setCore("listening");
      $("#input").value = "";
    };

    rec.onresult = (event) => {
      let interim = "";
      for (let i = event.resultIndex; i < event.results.length; i++) {
        const r = event.results[i];
        if (r.isFinal) finalText += r[0].transcript;
        else interim += r[0].transcript;
      }
      $("#input").value = (finalText + interim).trim();
    };

    rec.onerror = (event) => {
      const messages = {
        "not-allowed": "Microphone permission was denied. Allow microphone access in your browser's site settings.",
        "service-not-allowed": "Speech recognition is blocked by your browser. Check your site permissions.",
        "audio-capture": "No microphone was found, sir.",
        "network": "The speech service could not be reached. Check your connection.",
        "no-speech": "I did not catch that, sir. Please try again.",
      };
      if (event.error !== "aborted") toast(messages[event.error] || "Microphone error: " + event.error, true);
    };

    rec.onend = () => {
      state.listening = false;
      setMicLive(false);
      const text = $("#input") ? $("#input").value.trim() : "";
      if ($("#input")) $("#input").value = "";
      if (text) sendMessage(text);
      else if (!state.busy) setCore("idle");
    };

    state.recognition = rec;
    try {
      rec.start();
    } catch (err) {
      state.listening = false;
      setMicLive(false);
      toast("Could not start the microphone. Please try again.", true);
    }
  }

  /* ---------- history ---------- */

  async function renderHistory() {
    shell(`<h2>Conversation history</h2><div class="glass list" id="histList"><p class="muted" style="padding:.5rem">Loading...</p></div>`, "history");
    try {
      await loadConversations();
    } catch (err) {
      toast(err.message, true);
      return;
    }
    const list = $("#histList");
    list.innerHTML = "";
    if (state.conversations.length === 0) {
      list.append(el("p", { class: "muted", style: "padding:.5rem" }, "No conversations yet, sir."));
      return;
    }
    for (const c of state.conversations) {
      const when = new Date(c.updated_at * 1000).toLocaleString();
      const row = el("div", { class: "item" },
        el("div", { class: "meta" },
          el("strong", {}, c.title || "New conversation"),
          el("span", { class: "muted" }, when)),
        el("div", { class: "actions" },
          el("button", { class: "small primary", onclick: () => { state.conversationId = c.id; navigate("#/dashboard"); } }, "Open"),
          el("button", { class: "small ghost", onclick: () => deleteConversation(c.id) }, "Delete")));
      list.append(row);
    }
  }

  async function deleteConversation(id) {
    if (!confirm("Delete this conversation permanently?")) return;
    try {
      await api(`/api/conversations/${id}`, { method: "DELETE" });
      if (state.conversationId === id) state.conversationId = null;
      toast("Conversation deleted.");
      renderHistory();
    } catch (err) {
      toast(err.message, true);
    }
  }

  /* ---------- settings ---------- */

  async function renderSettings() {
    await loadMe();
    const has = state.user.has_gemini_key;
    shell(`
      <div class="settings glass">
        <h2>Settings</h2>
        <p class="muted">Signed in as <strong>${escapeText(state.user.username)}</strong>.</p>
        <form id="keyForm" autocomplete="off">
          <label>Gemini API key
            <input id="gkey" type="password" maxlength="256"
                   placeholder="${has ? "Key stored. Enter a new key to replace it" : "Paste your Gemini API key"}" />
          </label>
          <p class="muted">Status: <strong>${has ? "Key stored (encrypted)" : "No key stored"}</strong>. Keys are encrypted before they are saved and are never shown again.</p>
          <div class="row">
            <button class="primary" type="submit">Save key</button>
            <button class="ghost" type="button" id="clearKey">Remove key</button>
          </div>
        </form>
        <hr />
        <form id="voiceForm">
          <label class="check"><input type="checkbox" id="voicePref" ${state.user.voice_enabled ? "checked" : ""} /> Speak JARVIS's replies aloud</label>
          <button class="ghost" type="submit">Save voice preference</button>
        </form>
      </div>`, "settings");

    $("#keyForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const value = $("#gkey").value.trim();
      if (!value) { toast("Please paste your key first.", true); return; }
      await saveSettings({ gemini_api_key: value }, "Gemini key saved, sir.");
    });
    $("#clearKey").addEventListener("click", () => saveSettings({ gemini_api_key: "" }, "Gemini key removed."));
    $("#voiceForm").addEventListener("submit", (e) => {
      e.preventDefault();
      saveSettings({ voice_enabled: $("#voicePref").checked }, "Voice preference saved.");
    });
  }

  async function saveSettings(body, okMessage) {
    try {
      await api("/api/settings", { method: "PUT", body });
      await loadMe();
      toast(okMessage);
      renderSettings();
    } catch (err) {
      toast(err.message, true);
    }
  }

  function escapeText(s) {
    return String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }

  /* ---------- boot ---------- */

  if (!location.hash) {
    // Setting the hash fires hashchange, which runs route() exactly once.
    location.hash = state.token ? "#/dashboard" : "#/login";
  } else {
    route();
  }
})();
