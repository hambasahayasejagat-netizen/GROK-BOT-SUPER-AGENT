import io, json, os, stat, tempfile, unittest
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

class TestGeminiProvider(unittest.TestCase):
    def test_gemini_settings_are_private_and_round_trip(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'private'/'provider.json'
            save_gemini_settings('test-key','gemini-test',path)
            self.assertEqual(stat.S_IMODE(path.stat().st_mode),0o600)
            self.assertEqual(stat.S_IMODE(path.parent.stat().st_mode),0o700)
            self.assertEqual(load_provider_settings(path),{'chat_provider':'gemini','gemini_api_key':'test-key','gemini_model':'gemini-test'})

    def test_gemini_chat_request_and_response(self):
        app=Flask(__name__); app.config.from_object(GeminiConfig)
        fake=io.BytesIO(json.dumps({'candidates':[{'content':{'parts':[{'text':'Halo Gemini'}]}}]}).encode())
        with app.app_context(), patch('grok_v2.chat_service.urlopen',return_value=fake) as mocked:
            self.assertTrue(is_chat_configured())
            self.assertEqual(generate_reply([{'role':'user','content':'Halo'}],['catatan'],{'intent':'chat'}),'Halo Gemini')
        req=mocked.call_args.args[0]
        self.assertTrue(req.full_url.endswith('/gemini-test-model:generateContent'))
        self.assertEqual(req.get_header('X-goog-api-key'),'test-gemini-key')
        body=json.loads(req.data)
        self.assertEqual(body['contents'][0]['parts'][0]['text'],'Halo')
        self.assertIn('catatan',body['system_instruction']['parts'][0]['text'])

    def test_gemini_vision_request_and_response(self):
        with tempfile.TemporaryDirectory() as d:
            image=Path(d)/'shot.png'; image.write_bytes(b'png-data')
            app=Flask(__name__); app.config.from_object(GeminiConfig)
            fake=io.BytesIO(json.dumps({'candidates':[{'content':{'parts':[{'text':'Saldo terlihat'}]}}]}).encode())
            with app.app_context(), patch('grok_v2.vision_service.urlopen',return_value=fake) as mocked:
                self.assertTrue(is_vision_configured())
                self.assertEqual(analyze_screenshot(image,'png'),'Saldo terlihat')
            req=mocked.call_args.args[0]; body=json.loads(req.data)
            self.assertEqual(req.get_header('X-goog-api-key'),'test-gemini-key')
            self.assertEqual(body['contents'][0]['parts'][1]['inline_data']['mime_type'],'image/png')

if __name__ == '__main__':
    unittest.main()
