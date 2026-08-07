from django.contrib.auth import get_user_model
from django.test import TestCase


class OperationalEndpointsTests(TestCase):
    def test_health_is_public_and_versioned(self):
        response = self.client.get("/health/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "ok")
        self.assertIn("version", response.json())

    def test_metrics_requires_platform_admin(self):
        self.assertEqual(self.client.get("/metrics/").status_code, 403)
        user = get_user_model().objects.create_superuser("metrics@example.org", "metrics@example.org", "Metrics-test-2026!")
        self.client.force_login(user)
        response = self.client.get("/metrics/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("database", response.json())
