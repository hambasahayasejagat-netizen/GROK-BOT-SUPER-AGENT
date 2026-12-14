import io, json, stat, tempfile
from pathlib import Path
from unittest.mock import patch
from flask import Flask
from grok_v2.provider_config import load_provider_settings, save_gemini_settings
from grok_v2.chat_service import generate_reply, is_chat_configured
from grok_v2.vision_service import analyze_screenshot, is_vision_configured

class GeminiConfig:
    CHAT_PROVIDER='gemini'
    GEMINI_API_KEY='test-gemini-key'
    GEMINI_MODEL='gemini-test-model'
    GEMINI_TIMEOUT_SECONDS=2

def test_gemini_settings_are_private_and_round_trip():
    with tempfile.TemporaryDirectory() as d:
        path=Path(d)/'private'/'provider.json'
        save_gemini_settings('test-key','gemini-test',path)
        assert stat.S_IMODE(path.stat().st_mode)==0o600
        assert stat.S_IMODE(path.parent.stat().st_mode)==0o700
        assert load_provider_settings(path)=={'chat_provider':'gemini','gemini_api_key':'test-key','gemini_model':'gemini-test'}

def test_gemini_chat_request_and_response():
    app=Flask(__name__); app.config.from_object(GeminiConfig)
    fake=io.BytesIO(json.dumps({'candidates':[{'content':{'parts':[{'text':'Halo Gemini'}]}}]}).encode())
    with app.app_context(), patch('grok_v2.chat_service.urlopen',return_value=fake) as mocked:
        assert is_chat_configured()
        assert generate_reply([{'role':'user','content':'Halo'}],['catatan'],{'intent':'chat'})=='Halo Gemini'
    req=mocked.call_args.args[0]
    assert req.full_url.endswith('/gemini-test-model:generateContent')
    assert req.get_header('X-goog-api-key')=='test-gemini-key'
    body=json.loads(req.data)
    assert body['contents'][0]['parts'][0]['text']=='Halo'
    assert 'catatan' in body['system_instruction']['parts'][0]['text']

def test_gemini_vision_request_and_response(tmp_path):
    image=tmp_path/'shot.png'; image.write_bytes(b'png-data')
    app=Flask(__name__); app.config.from_object(GeminiConfig)
    fake=io.BytesIO(json.dumps({'candidates':[{'content':{'parts':[{'text':'Saldo terlihat'}]}}]}).encode())
    with app.app_context(), patch('grok_v2.vision_service.urlopen',return_value=fake) as mocked:
        assert is_vision_configured()
        assert analyze_screenshot(image,'png')=='Saldo terlihat'
    req=mocked.call_args.args[0]
    body=json.loads(req.data)
    assert req.get_header('X-goog-api-key')=='test-gemini-key'
    assert body['contents'][0]['parts'][1]['inline_data']['mime_type']=='image/png'
