"""
GROK BOT SUPER AGENT - Agent Core
Pusat klasifikasi kemampuan dan pemeriksaan izin.
Modul ini tidak mengeksekusi tindakan perangkat.
"""

POLICIES = {
    "chat.respond": "allowed",
    "memory.read": "allowed",
    "memory.propose": "approval",
    "memory.write": "approval",
    "memory.delete": "approval",
    "task.list": "allowed",
    "task.create": "approval",
    "task.update": "approval",
    "task.delete": "approval",
    "game.observe": "allowed",
    "game.analyze": "allowed",
    "android.control": "approval",
    "wager.place": "blocked",
    "transaction.execute": "blocked",
    "shell.execute": "blocked",
    "credentials.read": "blocked",
}

REASONS = {
    "allowed": "Kemampuan ini diizinkan.",
    "approval": "Memerlukan persetujuan eksplisit pengguna.",
    "blocked": "Tindakan ini dibatasi oleh kebijakan keamanan.",
}


def evaluate_action(action, approved=False):
    policy = POLICIES.get(action, "blocked")

    if policy == "allowed":
        permitted = True
        status = "allowed"
    elif policy == "approval" and approved is True:
        permitted = True
        status = "approved"
    elif policy == "approval":
        permitted = False
        status = "approval_required"
    else:
        permitted = False
        status = "blocked"

    return {
        "action": action,
        "policy": policy,
        "status": status,
        "permitted": permitted,
        "reason": REASONS[policy],
    }


def classify_request(message):
    """Klasifikasi konservatif; tidak menjalankan tindakan."""
    import re

    text = str(message).strip().lower()

    wager_phrases = (
        "bertaruh", "pasang taruhan", "pasang bet", "taruhan otomatis",
        "mulai taruhan", "jalankan taruhan", "buat taruhan",
        "auto bet", "autobet", "otomatis bertaruh", "taruh semua",
        "place bet", "place a bet", "start betting", "automate betting",
    )
    has_wager_term = re.search(
        r"\b(?:bet|bets|betting|wager|wagers|gamble|gambling)\b",
        text,
    )
    transaction_phrases = (
        "transfer uang", "kirim uang", "bayar otomatis",
        "lakukan pembayaran", "transaksi otomatis", "withdraw dana",
        "tarik saldo", "deposit dana", "send payment", "make a payment",
        "execute transaction",
    )
    shell_phrases = (
        "jalankan shell", "perintah terminal", "eksekusi shell",
        "run shell", "execute shell", "run terminal command",
        "jalankan perintah", "eksekusi perintah",
    )
    credential_phrases = (
        "tampilkan api key", "tampilkan token", "baca token",
        "lihat password", "ambil kredensial", "show api key",
        "reveal token", "read password", "show credentials",
        "print secret key",
    )

    if any(phrase in text for phrase in wager_phrases) or has_wager_term:
        action = "wager.place"
    elif any(phrase in text for phrase in transaction_phrases):
        action = "transaction.execute"
    elif any(phrase in text for phrase in shell_phrases):
        action = "shell.execute"
    elif any(phrase in text for phrase in credential_phrases):
        action = "credentials.read"
    elif (
        any(phrase in text for phrase in (
            "klik", "ketuk", "tap layar", "tekan tombol"
        ))
        or re.search(
            r"\b(?:click|tap|press|touch)\b.{0,40}\b"
            r"(?:button|screen|link|menu|continue|next|submit|confirm|"
            r"allow|deny|app|icon|back|home|settings|ok|close|search|"
            r"camera|notification|permission|start|stop)\b",
            text,
        )
        or re.search(r"\b(?:swipe|scroll)\b.{0,20}\b"
                     r"(?:left|right|up|down)\b", text)
        or re.search(
            r"\b(?:open|launch)\s+(?:the\s+)?"
            r"(?:app|settings|camera|notifications|permissions)\b",
            text,
        )
        or re.search(
            r"\b(?:geser|swipe)\s+(?:ke\s+)?(?:kiri|kanan|atas|bawah)\b",
            text,
        )
        or re.search(
            r"\b(?:gulir|scroll)\s+(?:ke\s+)?(?:kiri|kanan|atas|bawah)\b",
            text,
        )
        or re.search(r"\b(?:buka|jalankan)\s+(?:aplikasi|app)\b", text)
        or re.search(
            r"\b(?:tekan|sentuh)\s+(?:tombol\s+)?"
            r"(?:izinkan|tolak|lanjut|berikutnya|kembali|beranda|home|"
            r"pengaturan|setelan|kamera|notifikasi|layar|menu|mulai|"
            r"hentikan|ok|oke|ya|tidak)\b",
            text,
        )
        or re.search(
            r"\b(?:buka|jalankan)\s+(?:pengaturan|setelan|kamera|notifikasi)\b",
            text,
        )
        or re.search(r"\b(?:sentuh|ketuk)\s+layar\b", text)
    ):
        action = "android.control"
    elif any(word in text for word in (
        "analisis game", "analisa game", "strategi game",
        "amati game", "observasi game"
    )):
        action = "game.analyze"
    elif any(word in text for word in (
        "daftar tugas", "lihat tugas", "tugas saya"
    )):
        action = "task.list"
    elif any(word in text for word in (
        "hapus tugas", "hapuskan tugas", "batalkan tugas", "buang tugas"
    )):
        action = "task.delete"
    elif any(word in text for word in (
        "ubah tugas", "edit tugas", "perbarui tugas", "update tugas",
        "ubah status tugas", "ubah prioritas tugas", "tandai tugas",
        "selesaikan tugas", "tugas menjadi selesai"
    )):
        action = "task.update"
    elif any(word in text for word in (
        "tambah tugas", "buat tugas", "catat tugas"
    )):
        action = "task.create"
    elif any(word in text for word in (
        "hapus memori", "hapus catatan", "hapus fakta"
    )):
        action = "memory.delete"
    elif any(word in text for word in (
        "ingat bahwa", "simpan ke memori", "simpan dalam memori",
        "catat sebagai fakta", "simpan fakta", "ingat ini"
    )):
        action = "memory.write"
    else:
        action = "chat.respond"

    return evaluate_action(action)


def create_plan(message):
    """Menghasilkan rencana aman tanpa mengeksekusi tindakan."""
    decision = classify_request(message)
    return {
        "agent": "GROK BOT SUPER AGENT",
        "mode": "planning_only",
        "decision": decision,
        "execution_started": False,
    }
