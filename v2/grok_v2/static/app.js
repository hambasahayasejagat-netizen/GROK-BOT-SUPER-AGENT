(() => {
  const form = document.getElementById("chat-form");
  const input = document.getElementById("message-input");
  const messages = document.getElementById("messages");
  const send = document.getElementById("send-button");
  const connection = document.getElementById("connection-label");
  const chatStatus = document.getElementById("chat-status");

  function addMessage(role, value) {
    const item = document.createElement("div");
    item.className = "message " + (role === "user" ? "user" : "assistant");
    if (role !== "user") {
      const avatar = document.createElement("span");
      avatar.className = "avatar";
      avatar.textContent = "G";
      item.appendChild(avatar);
    }
    const bubble = document.createElement("div");
    bubble.className = "bubble";
    const label = document.createElement("strong");
    label.textContent = role === "user" ? "ANDA" : "GROK BOT";
    const paragraph = document.createElement("p");
    paragraph.textContent = value;
    bubble.append(label, paragraph);
    item.appendChild(bubble);
    messages.appendChild(item);
    messages.scrollTop = messages.scrollHeight;
  }

  const memoryForm = document.getElementById("memory-form");
  const memoryInput = document.getElementById("memory-input");
  const memoryList = document.getElementById("memory-list");
  const memoryCount = document.getElementById("memory-count");

  async function loadMemories() {
    try {
      const response = await fetch("/api/memory");
      if (!response.ok) throw new Error("memory unavailable");
      const data = await response.json();
      memoryCount.textContent = data.count + " catatan";
      memoryList.replaceChildren();
      if (!data.entries.length) {
        const empty = document.createElement("p");
        empty.className = "memory-empty";
        empty.textContent = "Belum ada memori. Simpan catatan pertama jika diperlukan.";
        memoryList.appendChild(empty);
        return;
      }
      data.entries.forEach((entry) => {
        const card = document.createElement("article");
        card.className = "memory-card";
        const content = document.createElement("p");
        content.textContent = entry.content;
        const meta = document.createElement("small");
        meta.textContent = new Date(entry.created_at).toLocaleString();
        const remove = document.createElement("button");
        remove.type = "button";
        remove.className = "memory-delete";
        remove.textContent = "Hapus";
        remove.addEventListener("click", async () => {
          if (!window.confirm("Hapus catatan memori ini?")) return;
          const deleted = await fetch("/api/memory/" + encodeURIComponent(entry.id), {method: "DELETE"});
          if (deleted.ok) loadMemories();
        });
        card.append(content, meta, remove);
        memoryList.appendChild(card);
      });
    } catch (_) {
      memoryCount.textContent = "Tidak tersedia";
      memoryList.textContent = "Memori tidak dapat dimuat.";
    }
  }

  memoryForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const content = memoryInput.value.trim();
    if (!content) return;
    const button = document.getElementById("memory-save");
    button.disabled = true;
    try {
      const response = await fetch("/api/memory", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({content})
      });
      const data = await response.json();
      if (!response.ok) {
        window.alert(data.error?.message || "Memori gagal disimpan.");
      } else {
        memoryInput.value = "";
        loadMemories();
      }
    } catch (_) {
      window.alert("Tidak dapat menghubungi penyimpanan memori.");
    } finally {
      button.disabled = false;
    }
  });

  loadMemories();

  Promise.all([fetch("/health"), fetch("/api/status")]).then(async ([health, status]) => {
    if (!health.ok || !status.ok) throw new Error("offline");
    const state = await status.json();
    connection.textContent = "API V2 aktif";
    chatStatus.textContent = state.chat === "ready"
      ? "Provider Groq siap"
      : "Provider AI belum dikonfigurasi";
  }).catch(() => {
    connection.textContent = "API tidak tersedia";
    chatStatus.textContent = "Layanan belum terhubung";
  });

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const message = input.value.trim();
    if (!message || send.disabled) return;
    addMessage("user", message);
    input.value = "";
    send.disabled = true;
    try {
      const response = await fetch("/api/chat", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({message})
      });
      const data = await response.json();
      if (!response.ok) {
        addMessage("assistant", data.error?.message || "Layanan chat belum siap.");
        chatStatus.textContent = response.status === 503
          ? "Menunggu konfigurasi provider AI"
          : "Provider AI mengalami gangguan";
      } else {
        addMessage("assistant", data.reply);
      }
    } catch (_) {
      addMessage("assistant", "Tidak dapat menghubungi API V2. Periksa apakah layanan sedang berjalan.");
    } finally {
      send.disabled = false;
      input.focus();
    }
  });
})();
