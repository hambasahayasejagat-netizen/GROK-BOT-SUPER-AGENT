import unittest

from app import app


class ResearchDashboardTests(unittest.TestCase):
    def test_dashboard_exposes_research_controls(self):
        response = app.test_client().get("/")
        self.assertEqual(response.status_code, 200)
        page = response.get_data(as_text=True)
        self.assertIn("Riset Web dan Pembelajaran Otomatis", page)
        self.assertIn("researchWeb()", page)
        self.assertIn("researchQuery", page)


if __name__ == "__main__":
    unittest.main()
