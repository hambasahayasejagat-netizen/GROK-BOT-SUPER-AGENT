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

  fetch("/health").then((response) => {
    if (!response.ok) throw new Error("offline");
    return response.json();
  }).then(() => {
    connection.textContent = "API V2 aktif";
  }).catch(() => {
    connection.textContent = "API tidak tersedia";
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
        chatStatus.textContent = "Menunggu konfigurasi provider AI";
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