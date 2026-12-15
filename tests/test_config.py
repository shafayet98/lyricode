from pathlib import Path
import tempfile
import unittest

from lyricode.config import Settings, load_settings, save_settings, valid_contact
from lyricode.formatting import FormatOptions


class ConfigTests(unittest.TestCase):
    def test_roundtrip_with_unicode_rules_and_private_permissions(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "nested/settings.toml"
            settings = Settings(
                contact="test@example.com", theme="ember", offset=-0.2, language="ja",
                window_corner="top-left", window_width=600, window_height=400,
                formatting=FormatOptions(style="cascade"),
            )
            save_settings(path, settings)
            self.assertEqual(load_settings(path), settings)
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def test_invalid_contacts_and_offsets_are_rejected(self):
        for contact in ("", "not an email", "x@example.com\r\nInjected: header", "file:///tmp/project"):
            self.assertFalse(valid_contact(contact))
        self.assertTrue(valid_contact("test@example.com"))
        self.assertTrue(valid_contact("https://example.com/project"))
        for value in (float("nan"), float("inf"), 31):
            with self.assertRaises(ValueError):
                Settings(offset=value).validate()

    def test_example_config_is_valid(self):
        settings = load_settings(Path(__file__).parents[1] / "config.example.toml")
        self.assertEqual(settings.formatting.style, "flow")
        self.assertEqual(settings.language, "en")

    def test_unknown_language_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "language must be"):
            Settings(language="xx").validate()

    def test_invalid_window_placement_is_rejected(self):
        for values in ({"window_corner": "center"}, {"window_width": 0}, {"window_height": 12.5}, {"window_width": True}):
            with self.subTest(values=values), self.assertRaises(ValueError):
                Settings(**values).validate()

    def test_expressive_style_rules_roundtrip(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "settings.toml"
            settings = Settings(formatting=FormatOptions(style="functional", block_body_lines=3, call_verbs=("paint",), functional_leads=("hey",), continuation_endings=("to dream",)))
            save_settings(path, settings)
            self.assertEqual(load_settings(path), settings)
