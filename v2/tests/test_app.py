import unittest

from grok_v2 import create_app


class TestFoundation(unittest.TestCase):
    def setUp(self):
        self.app = create_app()
        self.client = self.app.test_client()

    def test_health(self):
        response = self.client.get("/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["status"], "ok")
        self.assertEqual(
            response.get_json()["application"],
            "grok-bot-super-agent-v2",
        )

    def test_unknown_route_is_not_found(self):
        response = self.client.get("/not-a-route")
        self.assertEqual(response.status_code, 404)


if __name__ == "__main__":
    unittest.main()
