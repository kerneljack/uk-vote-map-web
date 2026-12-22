"""scripts/setup.sh: the one line that reads the date of the generated map data.

The script as a whole makes a virtualenv and installs packages, so it is not run here; this test cuts out that single line and runs
it the way the script does (from the checkout folder, with ROOT set), in a folder whose path is hostile on purpose.
Run: PYTHONPATH=src python3 -m unittest discover -s tests
"""
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "setup.sh"


def setUpModule():
    if os.environ.get("IN_IMAGE_BUILD"):
        raise unittest.SkipTest("setup.sh is not inside the image")


def the_data_date_line():
    lines = [l for l in SCRIPT.read_text(encoding="utf-8").splitlines() if "site/data exists" in l]
    assert len(lines) == 1, lines
    return lines[0]


class DataDateLine(unittest.TestCase):
    def run_line(self, folder_name, extra_files=None):
        base = Path(tempfile.mkdtemp())
        root = base / folder_name
        (root / "site" / "data").mkdir(parents=True)
        (root / "site" / "data" / "meta.json").write_text('{"as_of": "2026-11-14"}', encoding="utf-8")
        for name, body in (extra_files or {}).items():
            (root / name).write_text(body, encoding="utf-8")
        # ok() prints what the script would print; ROOT reaches the line only through the environment, as data
        program = 'ok() { printf "%s\\n" "$*"; }\n' + the_data_date_line()
        env = {"PATH": os.environ["PATH"], "ROOT": str(root), "HOME": str(base)}
        result = subprocess.run(["bash", "-c", program], capture_output=True, text=True, cwd=root, env=env, timeout=60)
        return result

    def test_an_ordinary_path_shows_the_date(self):
        result = self.run_line("checkout")

        self.assertIn("data as of 2026-11-14", result.stdout)

    def test_a_path_with_quotes_and_spaces_shows_the_date_and_is_never_read_as_code(self):
        marker = Path(tempfile.mkdtemp()) / "injected"
        for name in ("it's a checkout", "x'+__import__('os').system('touch " + str(marker) + "')+'", 'say "hi" $HOME `id`'):
            result = self.run_line(name)

            self.assertIn("data as of 2026-11-14", result.stdout, f"{name!r}: {result.stdout!r} {result.stderr!r}")
            self.assertFalse(marker.exists(), f"{name!r} was run as Python code")

    def test_a_stray_module_in_the_checkout_cannot_replace_the_standard_library(self):
        # the script runs from the checkout folder; without `python3 -I` an `import json` would load this file
        result = self.run_line("checkout", {"json.py": "print('HIJACKED')\nraise SystemExit(0)\n"})

        self.assertNotIn("HIJACKED", result.stdout + result.stderr)
        self.assertIn("data as of 2026-11-14", result.stdout)

    def test_the_path_is_passed_as_an_argument_not_pasted_into_the_python_source(self):
        line = the_data_date_line()

        self.assertRegex(line, r"python3 -I ")
        self.assertIsNone(re.search(r"-c\s+\"[^\"]*\$ROOT", line), "$ROOT inside a double-quoted Python program")
        self.assertIsNone(re.search(r"-c\s+'[^']*\$ROOT", line), "$ROOT inside a single-quoted Python program")


if __name__ == "__main__":
    unittest.main()
