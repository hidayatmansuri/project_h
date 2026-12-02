import json
import re
from pathlib import Path

from django.conf import settings
from django.test import Client, TestCase
from django.urls import reverse

from passgen import services
from projectauth.console_views import generate_strong_password


class PassGenViewTests(TestCase):
    def setUp(self):
        from projectauth.test_helpers import grant_test_client_app_access

        grant_test_client_app_access(self.client, "passgen")

    def test_passgen_get_renders_defaults_with_no_store_header(self):
        response = self.client.get(reverse("passgen"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "passgen.html")
        self.assertIn("no-store", response["Cache-Control"])
        self.assertEqual(response.context["length"], 12)

    def test_passgen_requires_at_least_one_pool(self):
        response = self.client.post(reverse("passgen"), {"length": "12"})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["error_message"])
        self.assertEqual(response.context["password"], "")

    def test_passgen_random_password_respects_length_bounds(self):
        response = self.client.post(
            reverse("passgen"),
            {"length": "20", "upper": "on", "lower": "on", "numbs": "on", "symbols": "on"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context["password"]), 20)

        too_short = self.client.post(
            reverse("passgen"),
            {"length": "1", "lower": "on"},
        )
        self.assertEqual(too_short.context["length"], 4)
        self.assertEqual(len(too_short.context["password"]), 4)

    def test_passgen_desired_word_is_padded_to_requested_length(self):
        response = self.client.post(
            reverse("passgen"),
            {
                "length": "16",
                "upper": "on",
                "lower": "on",
                "numbs": "on",
                "symbols": "on",
                "desired": "hello",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context["password"]), 16)

    def test_passgen_exclude_ambiguous_and_custom_symbols(self):
        pw = services.generate_random_password(
            length=40,
            include_upper=True,
            include_lower=True,
            include_numbers=True,
            include_symbols=True,
            exclude_ambiguous=True,
            custom_symbols="@#",
        )
        self.assertEqual(len(pw), 40)
        for ch in services.AMBIGUOUS_CHARS:
            self.assertNotIn(ch, pw)
        self.assertTrue(any(c in "@#" for c in pw))

    def test_passgen_passphrase_mode_post(self):
        response = self.client.post(
            reverse("passgen"),
            {
                "mode": "passphrase",
                "word_count": "5",
                "separator": "hyphen",
                "capitalize": "on",
                "include_number": "on",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response["Cache-Control"])
        pw = response.context["password"]
        parts = pw.split("-")
        self.assertEqual(len(parts), 6)
        self.assertTrue(parts[-1].isdigit())

        no_num = self.client.post(
            reverse("passgen"),
            {
                "mode": "passphrase",
                "word_count": "5",
                "separator": "hyphen",
                "capitalize": "on",
            },
        )
        self.assertEqual(len(no_num.context["password"].split("-")), 5)

    def test_passgen_pin_mode_avoid_repeating(self):
        pin = services.generate_pin(length=12, avoid_repeating=True)
        self.assertEqual(len(pin), 12)
        self.assertTrue(pin.isdigit())
        for idx in range(1, len(pin)):
            self.assertNotEqual(pin[idx], pin[idx - 1])

    def test_passgen_api_generate_batch_and_no_store(self):
        url = reverse("passgen_api_generate")
        response = self.client.post(
            url,
            data=json.dumps({
                "mode": "random",
                "length": 18,
                "upper": True,
                "lower": True,
                "numbs": True,
                "symbols": True,
                "batch_count": 5,
            }),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response["Cache-Control"])
        data = response.json()
        self.assertTrue(data["success"])
        self.assertEqual(len(data["passwords"]), 5)
        self.assertEqual(len(data["password"]), 18)
        self.assertTrue(data["analysis"]["meets_projectauth"])
        self.assertGreater(data["analysis"]["entropy_bits"], 80)

    def test_passgen_api_rejects_empty_pools_and_bad_json(self):
        url = reverse("passgen_api_generate")
        empty_resp = self.client.post(
            url,
            data=json.dumps({"mode": "random", "length": 12}),
            content_type="application/json",
        )
        self.assertEqual(empty_resp.status_code, 400)
        self.assertFalse(empty_resp.json()["success"])
        self.assertIn("no-store", empty_resp["Cache-Control"])

        bad_json = self.client.post(url, data="{broken", content_type="application/json")
        self.assertEqual(bad_json.status_code, 400)

        get_resp = self.client.get(url)
        self.assertEqual(get_resp.status_code, 405)

    def test_analyze_password_tiers_and_projectauth_policy(self):
        weak = services.analyze_password("123456")
        self.assertEqual(weak["tier"], "weak")
        self.assertFalse(weak["meets_projectauth"])

        strong = services.analyze_password("K9#mP2@xL7!qR4$w")
        self.assertIn(strong["tier"], ("strong", "unbreakable"))
        self.assertTrue(strong["meets_projectauth"])

    def test_projectauth_console_uses_passgen_service(self):
        pw = generate_strong_password(16)
        self.assertEqual(len(pw), 16)
        analysis = services.analyze_password(pw)
        self.assertTrue(analysis["meets_projectauth"])
        for ch in services.AMBIGUOUS_CHARS:
            self.assertNotIn(ch, pw)

    def test_passgen_css_has_no_max_width_media_queries(self):
        css_path = Path(settings.BASE_DIR) / "static" / "css" / "passgen.css"
        css_text = re.sub(r"/\*.*?\*/", "", css_path.read_text(encoding="utf-8"), flags=re.DOTALL)
        self.assertIsNone(
            re.search(r"@media[^{]*max-width", css_text, re.IGNORECASE),
            "passgen.css must be strictly mobile-first with no max-width media queries.",
        )

    def test_passgen_pronounceable_mode_post_and_api(self):
        post_resp = self.client.post(
            reverse("passgen"),
            {
                "mode": "pronounceable",
                "syllable_count": "5",
                "pronounceable_separator": "hyphen",
                "pronounceable_capitalize": "on",
                "pronounceable_number": "on",
                "pronounceable_symbol": "on",
            },
        )
        self.assertEqual(post_resp.status_code, 200)
        self.assertIn("no-store", post_resp["Cache-Control"])
        pw = post_resp.context["password"]
        self.assertTrue(len(pw) >= 24)
        self.assertEqual(len(pw.split("-")), 6)
        self.assertTrue(pw[-1] in services.DEFAULT_SPECIAL_CHARS)
        self.assertTrue(post_resp.context["analysis"]["meets_projectauth"])

        api_resp = self.client.post(
            reverse("passgen_api_generate"),
            data=json.dumps({
                "mode": "pronounceable",
                "syllable_count": 5,
                "pronounceable_separator": "dot",
                "pronounceable_capitalize": True,
                "pronounceable_number": True,
                "pronounceable_symbol": True,
            }),
            content_type="application/json",
        )
        self.assertEqual(api_resp.status_code, 200)
        self.assertIn("no-store", api_resp["Cache-Control"])
        data = api_resp.json()
        self.assertTrue(data["success"])
        self.assertEqual(data["mode"], "pronounceable")
        self.assertGreater(data["analysis"]["entropy_bits"], 70)
        self.assertTrue(data["analysis"]["meets_projectauth"])

    def test_passgen_qr_api_raw_and_wifi(self):
        url = reverse("passgen_api_qr")

        raw_resp = self.client.post(
            url,
            data=json.dumps({"qr_mode": "raw", "password": "My#Secret92!Password"}),
            content_type="application/json",
        )
        self.assertEqual(raw_resp.status_code, 200)
        self.assertIn("no-store", raw_resp["Cache-Control"])
        raw_data = raw_resp.json()
        self.assertTrue(raw_data["success"])
        self.assertTrue(raw_data["data_uri"].startswith("data:image/svg+xml;"))

        wifi_payload = services.build_wifi_qr_payload(
            ssid="Home;Net:5G",
            password='p@ss"w;o,r:d\\',
            security="WPA",
            hidden=True,
        )
        self.assertIn(r"Home\;Net\:5G", wifi_payload)
        self.assertIn(r"p@ss\"w\;o\,r\:d\\", wifi_payload)
        self.assertTrue(wifi_payload.endswith(";H:true;;"))

        wifi_resp = self.client.post(
            url,
            data=json.dumps({
                "qr_mode": "wifi",
                "ssid": "Home;Net:5G",
                "password": "TestPassword!23",
                "security": "WPA",
                "hidden": False,
            }),
            content_type="application/json",
        )
        self.assertEqual(wifi_resp.status_code, 200)
        self.assertIn("no-store", wifi_resp["Cache-Control"])
        self.assertTrue(wifi_resp.json()["data_uri"].startswith("data:image/svg+xml;"))

        empty_ssid = self.client.post(
            url,
            data=json.dumps({"qr_mode": "wifi", "ssid": "   ", "password": "abc"}),
            content_type="application/json",
        )
        self.assertEqual(empty_ssid.status_code, 400)

        empty_raw = self.client.post(
            url,
            data=json.dumps({"qr_mode": "raw", "password": ""}),
            content_type="application/json",
        )
        self.assertEqual(empty_raw.status_code, 400)

        too_long = self.client.post(
            url,
            data=json.dumps({"qr_mode": "raw", "password": "A" * 513}),
            content_type="application/json",
        )
        self.assertEqual(too_long.status_code, 400)

        get_resp = self.client.get(url)
        self.assertEqual(get_resp.status_code, 405)

    def test_passgen_qr_api_requires_auth(self):
        anon_client = Client()
        resp = anon_client.post(
            reverse("passgen_api_qr"),
            data=json.dumps({"qr_mode": "raw", "password": "SecretPassword123!"}),
            content_type="application/json",
        )
        self.assertIn(resp.status_code, (302, 401, 403))
