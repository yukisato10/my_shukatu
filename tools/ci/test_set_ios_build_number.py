import tempfile
import unittest
from pathlib import Path

from set_ios_build_number import prepare


class VersionPreparationTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "pubspec.yaml"
        self.original = b"name: example\r\nversion: 1.0.9+34 # release\r\ndependencies:\r\n  flutter:\r\n    sdk: flutter\r\n"
        self.path.write_bytes(self.original)

    def test_project_counter_increases_across_builds_and_preserves_other_bytes(self):
        self.assertEqual(prepare(self.path, "33"), ("1.0.9", 1033))
        self.assertEqual(
            self.path.read_bytes(), self.original.replace(b"+34", b"+1033")
        )
        self.assertEqual(prepare(self.path, "34"), ("1.0.9", 1034))
        self.assertEqual(
            self.path.read_bytes(), self.original.replace(b"+34", b"+1034")
        )
        lf = self.original.replace(b"\r\n", b"\n")
        self.path.write_bytes(lf)
        self.assertEqual(prepare(self.path, "35"), ("1.0.9", 1035))
        self.assertEqual(self.path.read_bytes(), lf.replace(b"+34", b"+1035"))

    def test_missing_or_invalid_counter_does_not_modify_metadata(self):
        for counter in (None, "", "0", "-1", "01", "not-a-counter"):
            with self.subTest(counter=counter), self.assertRaises(ValueError):
                prepare(self.path, counter)
            self.assertEqual(self.path.read_bytes(), self.original)

    def test_conflicting_ci_overrides_fail_without_printing_their_values(self):
        for key in ("FLUTTER_BUILD_NAME", "FLUTTER_BUILD_NUMBER"):
            with self.subTest(key=key), self.assertRaises(ValueError) as caught:
                prepare(self.path, "1", overrides={key: "private-invalid-value"})
            self.assertNotIn("private-invalid-value", str(caught.exception))
            self.assertEqual(self.path.read_bytes(), self.original)

    def test_dry_run_and_repeated_preparation_of_one_build_are_safe(self):
        self.assertEqual(prepare(self.path, "1", dry_run=True), ("1.0.9", 1001))
        self.assertEqual(self.path.read_bytes(), self.original)
        prepare(self.path, "1")
        prepared = self.path.read_bytes()
        prepare(self.path, "1")
        self.assertEqual(self.path.read_bytes(), prepared)

    def test_metadata_is_never_downgraded_or_guessed_when_malformed(self):
        for content in (
            b"version: 1.0.9+9999\n",
            b"name: example\n",
            b"version: 1.0.9\n",
        ):
            self.path.write_bytes(content)
            with self.subTest(content=content), self.assertRaises(ValueError):
                prepare(self.path, "1")
            self.assertEqual(self.path.read_bytes(), content)


if __name__ == "__main__":
    unittest.main()
