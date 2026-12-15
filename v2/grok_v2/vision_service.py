"""Optional screenshot analysis through Groq or Gemini; never controls a game."""
import base64, json
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from flask import current_app

from .game_state import GameObservation

VISION_URL = "https://api.groq.com/openai/v1/chat/completions"
GEMINI_VISION_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
MIME_TYPES={"png":"image/png","jpg":"image/jpeg","jpeg":"image/jpeg","webp":"image/webp"}
MAX_IMAGE_BYTES=8*1024*1024
MAX_RESPONSE_BYTES=1024*1024

class VisionProviderNotConfigured(Exception): pass
class VisionProviderError(Exception): pass

def is_vision_configured():
    provider=current_app.config.get("CHAT_PROVIDER")
    if provider=="gemini":
        return bool(current_app.config.get("GEMINI_API_KEY") and current_app.config.get("GEMINI_MODEL"))
    return provider=="groq" and bool(current_app.config.get("GROQ_API_KEY") and current_app.config.get("GROQ_VISION_MODEL"))

def analyze_screenshot(image_path,image_format):
    if not is_vision_configured(): raise VisionProviderNotConfigured
    mime=MIME_TYPES.get(str(image_format).lower())
    if not mime: raise VisionProviderError
    try: data=Path(image_path).read_bytes()
    except OSError: raise VisionProviderError from None
    if not data or len(data)>MAX_IMAGE_BYTES: raise VisionProviderError
    prompt=("Analisis screenshot RollerCoin. Keluarkan SATU objek JSON valid saja, tanpa markdown, "
            "dengan bentuk {\\"analysis\\":string,\\"observation\\":{\\"game\\":\\"RollerCoin\\","
            "\\"confidence\\":number 0..1,\\"metrics\\":{\\"mining_power_ehs\\":number}}}. "
            "Isi mining_power_ehs hanya jika angka Mining Power/EH/s terlihat jelas; jika tidak, "
            "gunakan metrics kosong. Confidence harus mencerminkan keterbacaan bukti. "
            "Jangan menebak angka, jangan mengendalikan game, dan jangan mengklaim tindakan.")
    provider=current_app.config["CHAT_PROVIDER"]
    if provider=="gemini":
        payload={"contents":[{"role":"user","parts":[{"text":prompt},
                 {"inlineData":{"mimeType":mime,"data":base64.b64encode(data).decode("ascii")}}]}],
                 "generationConfig":{"temperature":0.2,"maxOutputTokens":900}}
        url=GEMINI_VISION_URL.format(model=current_app.config["GEMINI_MODEL"])
        headers={"x-goog-api-key":current_app.config["GEMINI_API_KEY"],"Content-Type":"application/json"}
        timeout=current_app.config.get("GEMINI_TIMEOUT_SECONDS",45)
    else:
        payload={"model":current_app.config["GROQ_VISION_MODEL"],"messages":[
            {"role":"system","content":prompt},
            {"role":"user","content":[{"type":"text","text":"Analisis gambar ini."},
             {"type":"image_url","image_url":{"url":f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}"}}]}],
            "temperature":0.2,"max_tokens":900}
        url=VISION_URL
        headers={"Authorization":f"Bearer {current_app.config['GROQ_API_KEY']}","Content-Type":"application/json"}
        timeout=current_app.config.get("GROQ_VISION_TIMEOUT_SECONDS",45)
    req=Request(url,data=json.dumps(payload).encode("utf-8"),headers=headers,method="POST")
    try:
        with urlopen(req,timeout=timeout) as response:
            body=response.read(MAX_RESPONSE_BYTES+1)
        if len(body)>MAX_RESPONSE_BYTES: raise VisionProviderError
        result=json.loads(body.decode("utf-8"))
    except VisionProviderError: raise
    except (HTTPError,URLError,TimeoutError,OSError,ValueError): raise VisionProviderError from None
    try:
        if provider=="gemini":
            parts=result["candidates"][0]["content"]["parts"]
            answer=" ".join(p["text"] for p in parts if isinstance(p,dict) and isinstance(p.get("text"),str))
        else: answer=result["choices"][0]["message"]["content"]
    except (KeyError,IndexError,TypeError): raise VisionProviderError from None
    if isinstance(answer,list):
        answer=" ".join(p.get("text","") for p in answer if isinstance(p,dict) and isinstance(p.get("text"),str))
    if not isinstance(answer,str) or not answer.strip(): raise VisionProviderError
    return answer.strip()


def parse_structured_observation(answer, frame_id=None):
    """Accept only strict JSON observations with a whitelisted, visibly-grounded metric."""
    try:
        payload = json.loads(answer)
        if not isinstance(payload, dict) or set(payload) != {"analysis", "observation"}:
            return None
        analysis = payload["analysis"]
        raw = payload["observation"]
        if not isinstance(analysis, str) or not analysis.strip() or not isinstance(raw, dict):
            return None
        if set(raw) != {"game", "confidence", "metrics"} or raw.get("game") != "RollerCoin":
            return None
        confidence = raw.get("confidence")
        metrics = raw.get("metrics")
        if not isinstance(metrics, dict) or any(
            key not in {"mining_power_ehs", "mining_power", "my_power_ehs"}
            for key in metrics
        ):
            return None
        if any(
            isinstance(value, bool) or not isinstance(value, (int, float))
            or not __import__("math").isfinite(float(value)) or value < 0
            for value in metrics.values()
        ):
            return None
        observation = GameObservation(
            game="RollerCoin",
            observed_at=datetime.now(timezone.utc).isoformat(),
            source="vision_model",
            confidence=confidence,
            metrics=metrics,
            frame_id=frame_id,
        )
        return {"analysis": analysis.strip(), "observation": observation.to_dict()}
    except (ValueError, TypeError, KeyError):
        return None
