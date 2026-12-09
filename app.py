import os
import requests
from flask import Flask, jsonify, render_template_string, request

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 32 * 1024

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")

PAGE = """
<!doctype html>
<html lang="id">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>GROK BOT SUPER AGENT</title>
  <style>
    body{font-family:system-ui;background:#10131b;color:#eef2ff;margin:0;padding:18px}
    main{max-width:720px;margin:auto}
    h1{font-size:24px}
    #chat{background:#1b2230;border-radius:14px;padding:14px;min-height:260px;white-space:pre-wrap}
    .msg{padding:10px 12px;margin:8px 0;border-radius:10px;line-height:1.5}
    .user{background:#263b59}.bot{background:#252d3b}
    textarea{box-sizing:border-box;width:100%;margin-top:12px;padding:12px;border-radius:10px;border:1px solid #46536a;background:#171d29;color:white;font:inherit}
    button{margin-top:8px;padding:12px 18px;border:0;border-radius:10px;background:#6d8cff;color:#071020;font-weight:700}
    small{color:#aebbd0}
  </style>
</head>
<body><main>
  <h1>GROK BOT SUPER AGENT</h1>
  <small>AI berjalan melalui Groq API. Gunakan secara bertanggung jawab.</small>
  <div id="chat" aria-live="polite"></div>
  <textarea id="message" rows="3" placeholder="Tulis pesan..."></textarea>
  <button id="send" onclick="sendMessage()">Kirim</button>
</main>
<script>
const history = [];
const chat = document.getElementById('chat');
function addMessage(who, text, cls){
  const div=document.createElement('div'); div.className='msg '+cls;
  div.textContent=who+': '+text; chat.appendChild(div); chat.scrollTop=chat.scrollHeight;
}
async function sendMessage(){
  const input=document.getElementById('message');
  const button=document.getElementById('send');
  const text=input.value.trim(); if(!text) return;
  input.value=''; button.disabled=true;
  addMessage('Kamu',text,'user'); history.push({role:'user',content:text});
  try{
    const res=await fetch('/chat',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({messages:history})});
    const data=await res.json();
    if(!res.ok) throw new Error(data.error||'Permintaan gagal');
    addMessage('Bot',data.reply,'bot'); history.push({role:'assistant',content:data.reply});
  }catch(err){addMessage('Sistem',err.message,'bot');}
  finally{button.disabled=false;}
}
document.getElementById('message').addEventListener('keydown',e=>{
  if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();sendMessage();}
});
</script>
</body></html>
"""

SYSTEM_PROMPT = (
    "Kamu adalah asisten GROK BOT SUPER AGENT. Jawab dalam bahasa pengguna, "
    "utamakan bahasa Indonesia. Bantu penjelasan, perencanaan, dan analisis. "
    "Jangan mengklaim telah melakukan tindakan pada perangkat. Untuk game "
    "berhadiah atau perjudian, batasi bantuan pada observasi, statistik, dan "
    "informasi; jangan melakukan taruhan atau transaksi otomatis."
)


@app.get("/")
def home():
    return render_template_string(PAGE)


@app.get("/health")
def health():
    return jsonify({"status": "ok", "model": MODEL})


@app.post("/chat")
def chat():
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        return jsonify({"error": "GROQ_API_KEY belum diatur pada environment perangkat/server."}), 503

    payload = request.get_json(silent=True) or {}
    messages = payload.get("messages", [])
    if not isinstance(messages, list) or not messages:
        return jsonify({"error": "Pesan belum diisi."}), 400

    safe_messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    for item in messages[-12:]:
        if not isinstance(item, dict) or item.get("role") not in ("user", "assistant"):
            continue
        content = item.get("content")
        if isinstance(content, str) and content.strip():
            safe_messages.append({"role": item["role"], "content": content[:6000]})

    try:
        response = requests.post(
            GROQ_URL,
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json={"model": MODEL, "messages": safe_messages, "temperature": 0.6, "max_tokens": 1200},
            timeout=60,
        )
        if response.status_code >= 400:
            return jsonify({"error": f"Groq API menolak permintaan (HTTP {response.status_code}). Periksa model, kuota, dan API key."}), 502
        data = response.json()
        reply = data["choices"][0]["message"]["content"]
        return jsonify({"reply": reply})
    except requests.Timeout:
        return jsonify({"error": "Waktu tunggu habis. Coba lagi."}), 504
    except (requests.RequestException, ValueError, KeyError, IndexError):
        return jsonify({"error": "Tidak dapat memproses respons Groq saat ini."}), 502


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.getenv("PORT", "5000")), debug=False)
