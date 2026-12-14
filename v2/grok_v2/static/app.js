(() => {
  const form = document.getElementById("chat-form");
  const input = document.getElementById("message-input");
  const messages = document.getElementById("messages");
  const send = document.getElementById("send-button");
  const connection = document.getElementById("connection-label");
  const chatStatus = document.getElementById("chat-status");
  const conversationHistory = [];

  function addMessage(role, value, agent = null) {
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
    bubble.append(label);
    if (role !== "user" && agent && typeof agent.intent === "string") {
      const category = document.createElement("small");
      category.className = "agent-chat-category";
      category.textContent = "Agent Core · " + agent.intent.replace("_", " ") + " · planning only";
      bubble.appendChild(category);
    }
    bubble.appendChild(paragraph);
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

  const taskForm = document.getElementById("task-form");
  const taskList = document.getElementById("task-list");
  const taskCount = document.getElementById("task-count");

  async function loadTasks() {
    try {
      const response = await fetch("/api/tasks");
      if (!response.ok) throw new Error("tasks unavailable");
      const data = await response.json();
      taskCount.textContent = data.count + " tugas";
      taskList.replaceChildren();
      if (!data.tasks.length) {
        const empty = document.createElement("p");
        empty.className = "task-empty";
        empty.textContent = "Belum ada tugas. Tambahkan tugas pertama.";
        taskList.appendChild(empty);
        return;
      }
      data.tasks.forEach((task) => {
        const card = document.createElement("article");
        card.className = "task-card" + (task.status === "completed" ? " is-completed" : "");
        const title = document.createElement("strong");
        title.textContent = task.title;
        const description = document.createElement("p");
        description.textContent = task.description || "Tanpa catatan";
        const meta = document.createElement("small");
        const priorityLabel = {low: "Rendah", medium: "Sedang", high: "Tinggi"}[task.priority];
        meta.textContent = "Prioritas " + priorityLabel + (task.due_date ? " · Tenggat " + task.due_date : "");
        const actions = document.createElement("div");
        actions.className = "task-actions";
        const toggle = document.createElement("button");
        toggle.type = "button";
        toggle.textContent = task.status === "completed" ? "Aktifkan lagi" : "Selesaikan";
        toggle.addEventListener("click", async () => {
          const response = await fetch("/api/tasks/" + encodeURIComponent(task.id), {
            method: "PATCH",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({status: task.status === "completed" ? "pending" : "completed"})
          });
          if (response.ok) loadTasks();
        });
        const remove = document.createElement("button");
        remove.type = "button";
        remove.className = "task-delete";
        remove.textContent = "Hapus";
        remove.addEventListener("click", async () => {
          if (!window.confirm("Hapus tugas ini?")) return;
          const response = await fetch("/api/tasks/" + encodeURIComponent(task.id), {method: "DELETE"});
          if (response.ok) loadTasks();
        });
        actions.append(toggle, remove);
        card.append(title, description, meta, actions);
        taskList.appendChild(card);
      });
    } catch (_) {
      taskCount.textContent = "Tidak tersedia";
      taskList.textContent = "Daftar tugas tidak dapat dimuat.";
    }
  }

  taskForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const button = document.getElementById("task-save");
    button.disabled = true;
    try {
      const dueDate = document.getElementById("task-due").value;
      const response = await fetch("/api/tasks", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({
          title: document.getElementById("task-title").value,
          description: document.getElementById("task-description").value,
          priority: document.getElementById("task-priority").value,
          due_date: dueDate || null
        })
      });
      const data = await response.json();
      if (!response.ok) {
        window.alert(data.error?.message || "Tugas gagal disimpan.");
      } else {
        taskForm.reset();
        loadTasks();
      }
    } catch (_) {
      window.alert("Tidak dapat menghubungi penyimpanan tugas.");
    } finally {
      button.disabled = false;
    }
  });

  loadTasks();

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
        body: JSON.stringify({message, history: conversationHistory.slice(-12)})
      });
      const data = await response.json();
      if (!response.ok) {
        addMessage("assistant", data.error?.message || "Layanan chat belum siap.");
        chatStatus.textContent = response.status === 503
          ? "Menunggu konfigurasi provider AI"
          : "Provider AI mengalami gangguan";
      } else {
        addMessage("assistant", data.reply, data.agent);
        if (data.agent?.intent) chatStatus.textContent = "Agent Core · " + data.agent.intent.replace("_", " ");
        conversationHistory.push({role: "user", content: message});
        conversationHistory.push({role: "assistant", content: data.reply});
        if (conversationHistory.length > 12) conversationHistory.splice(0, conversationHistory.length - 12);
      }
    } catch (_) {
      addMessage("assistant", "Tidak dapat menghubungi API V2. Periksa apakah layanan sedang berjalan.");
    } finally {
      send.disabled = false;
      input.focus();
    }
  });

  const agentForm = document.getElementById("agent-form");
  const agentResult = document.getElementById("agent-result");

  agentForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const button = document.getElementById("agent-submit");
    const requestText = document.getElementById("agent-request").value.trim();
    if (!requestText || button.disabled) return;
    button.disabled = true;
    agentResult.textContent = "Menyusun rencana…";
    try {
      const response = await fetch("/api/agent/plan", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({request: requestText})
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error?.message || "Rencana gagal dibuat.");
      const plan = data.plan;
      agentResult.replaceChildren();
      const heading = document.createElement("strong");
      heading.textContent = "Rencana siap ditinjau";
      const intent = document.createElement("p");
      intent.className = "agent-intent";
      intent.textContent = "Kategori: " + plan.intent.replace("_", " ");
      const list = document.createElement("ol");
      plan.steps.forEach((step) => {
        const item = document.createElement("li");
        item.textContent = step;
        list.appendChild(item);
      });
      const safety = document.createElement("p");
      safety.className = "agent-plan-safety";
      safety.textContent = "Mode: " + plan.mode + " · Eksekusi: dinonaktifkan · Persetujuan: diperlukan";
      agentResult.append(heading, intent, list, safety);
    } catch (error) {
      agentResult.textContent = error.message || "Agent Core tidak dapat membuat rencana.";
    } finally {
      button.disabled = false;
    }
  });

  const visionForm = document.getElementById("vision-form");
  const visionFile = document.getElementById("vision-file");
  const visionList = document.getElementById("vision-list");
  const visionCount = document.getElementById("vision-count");

  async function loadScreenshots() {
    try {
      const response = await fetch("/api/game-vision/screenshots");
      if (!response.ok) throw new Error("screenshots unavailable");
      const data = await response.json();
      visionCount.textContent = data.count + " file";
      visionList.replaceChildren();
      if (!data.screenshots.length) {
        const empty = document.createElement("p");
        empty.className = "vision-empty";
        empty.textContent = "Belum ada screenshot tersimpan.";
        visionList.appendChild(empty);
        return;
      }
      data.screenshots.forEach((shot) => {
        const card = document.createElement("article");
        card.className = "vision-card";
        const details = document.createElement("div");
        const name = document.createElement("strong");
        name.textContent = "Screenshot " + shot.format.toUpperCase();
        const meta = document.createElement("small");
        meta.textContent = (shot.size_bytes / (1024 * 1024)).toFixed(2) + " MB · " + new Date(shot.created_at).toLocaleString();
        details.append(name, meta);
        const actions = document.createElement("div");
        actions.className = "vision-actions";
        const analyze = document.createElement("button");
        analyze.type = "button";
        analyze.className = "vision-analyze";
        analyze.textContent = "Analisis";
        analyze.addEventListener("click", async () => {
          analyze.disabled = true;
          try {
            const response = await fetch("/api/game-vision/analyze/" + encodeURIComponent(shot.id), {method: "POST"});
            const result = await response.json();
            const output = document.createElement("p");
            output.className = "vision-analysis";
            output.textContent = response.ok
              ? result.analysis
              : (result.error?.message || "Analisis belum tersedia.");
            const previous = card.querySelector(".vision-analysis");
            if (previous) previous.remove();
            card.appendChild(output);
          } catch (_) {
            const output = document.createElement("p");
            output.className = "vision-analysis";
            output.textContent = "Tidak dapat menghubungi layanan analisis.";
            card.appendChild(output);
          } finally {
            analyze.disabled = false;
          }
        });
        const remove = document.createElement("button");
        remove.type = "button";
        remove.className = "vision-delete";
        remove.textContent = "Hapus";
        remove.addEventListener("click", async () => {
          if (!window.confirm("Hapus screenshot ini?")) return;
          const deleted = await fetch("/api/game-vision/screenshots/" + encodeURIComponent(shot.id), {method: "DELETE"});
          if (deleted.ok) loadScreenshots();
        });
        actions.append(analyze, remove);
        card.append(details, actions);
        visionList.appendChild(card);
      });
    } catch (_) {
      visionCount.textContent = "Tidak tersedia";
      visionList.textContent = "Daftar screenshot tidak dapat dimuat.";
    }
  }

  visionForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const file = visionFile.files[0];
    if (!file) return;
    if (file.size > 8 * 1024 * 1024) {
      window.alert("Ukuran screenshot maksimal 8 MB.");
      return;
    }
    const button = document.getElementById("vision-upload");
    button.disabled = true;
    try {
      const body = new FormData();
      body.append("screenshot", file);
      const response = await fetch("/api/game-vision/screenshots", {
        method: "POST",
        body
      });
      const data = await response.json();
      if (!response.ok) {
        window.alert(data.error?.message || "Screenshot gagal diunggah.");
      } else {
        visionForm.reset();
        loadScreenshots();
      }
    } catch (_) {
      window.alert("Tidak dapat menghubungi penyimpanan Game Vision.");
    } finally {
      button.disabled = false;
    }
  });

  loadScreenshots();
})();
