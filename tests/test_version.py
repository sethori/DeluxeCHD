import os
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "packaging"))

import version  # noqa: E402


class VersionTests(unittest.TestCase):
    def test_rollover(self):
        self.assertEqual(version.bump((1, 0, 1)), (1, 0, 2))
        self.assertEqual(version.bump((1, 0, 9)), (1, 1, 0))
        self.assertEqual(version.bump((1, 9, 9)), (2, 0, 0))

    def test_next_from_tags(self):
        self.assertEqual(version.next_version([]), (1, 0, 1))
        self.assertEqual(version.next_version(["v1.0"]), (1, 0, 1))
        self.assertEqual(version.next_version(["v1.0", "v1.0.1", "v1.0.9", "junk"]), (1, 1, 0))


class ReleaseDecisionTests(unittest.TestCase):
    """Each test starts from a small repo whose first commit is released as v1.0.9."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name
        self.git("init", "-q", "-b", "main")
        self.commit({"README.md": "![shot](docs/shot.png)", "docs/shot.png": "1", "LICENSE": "MIT",
                     "src/app.py": "1", "src/assets/icon.svg": "1"})
        self.git("tag", "v1.0.9")

    def git(self, *args):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false",
                        "-c", "tag.gpgsign=false", *args], cwd=self.root, check=True, capture_output=True)

    def commit(self, files):
        for path, text in files.items():
            full = os.path.join(self.root, path)
            if text is None:
                os.remove(full)
                continue
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "w", encoding="utf-8") as fh:
                fh.write(text)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "change")

    def check(self, release, reason):
        got, why = version.release_decision(self.root)
        self.assertEqual(got, release, why)
        self.assertIn(reason, why)

    def test_documents_only(self):
        self.commit({"README.md": "new ![shot](docs/shot.png)", "docs/guide é.md": "hi", "docs/shot.png": "2"})
        self.check(False, "only documents changed since v1.0.9 (3 files)")

    def test_code_only(self):
        self.commit({"src/app.py": "2"})
        self.check(True, "src/app.py")

    def test_code_and_documents(self):
        self.commit({"README.md": "new", "src/app.py": "2"})
        self.check(True, "src/app.py")

    def test_documents_merge_after_unreleased_code(self):
        self.commit({"src/app.py": "2"})  # its release failed, so there is no tag
        self.git("checkout", "-q", "-b", "dev")
        self.commit({"README.md": "new"})
        self.git("checkout", "-q", "main")
        self.git("merge", "-q", "--no-ff", "-m", "merge", "dev")
        self.check(True, "src/app.py")

    def test_documents_merge_after_release(self):
        self.git("checkout", "-q", "-b", "dev")
        self.commit({"README.md": "new"})
        self.git("checkout", "-q", "main")
        self.git("merge", "-q", "--no-ff", "-m", "merge", "dev")
        self.check(False, "only documents")

    def test_no_earlier_tag(self):
        self.git("tag", "-d", "v1.0.9")
        self.git("tag", "vjunk")
        self.commit({"README.md": "new"})
        self.check(True, "no earlier release")

    def test_compares_with_the_highest_version(self):
        self.commit({"src/app.py": "2"})
        self.git("tag", "v1.1.0")
        self.commit({"README.md": "new"})
        self.check(False, "v1.1.0")

    def test_same_commit_as_the_release(self):
        self.check(False, "nothing changed")

    def test_comparison_failure_releases(self):
        with tempfile.TemporaryDirectory() as not_a_repo:
            release, why = version.release_decision(not_a_repo)
        self.assertTrue(release)
        self.assertIn("couldn't compare", why)

    def test_shipped_files_are_not_documents(self):
        for path in ("LICENSE", "src/assets/icon.svg", "src/assets/help.md"):
            with self.subTest(path):
                self.commit({path: "changed"})
                self.check(True, path)
                self.git("reset", "-q", "--hard", "v1.0.9")

    def test_images(self):
        self.commit({"docs/shot.png": None, "README.md": "no image"})
        self.check(False, "only documents")
        self.commit({"docs/unused.png": "1"})  # not in the README
        self.check(True, "docs/unused.png")
        self.git("reset", "-q", "--hard", "v1.0.9")
        self.commit({"install.sh": "curl docs/shot.png"})
        self.git("tag", "v1.1.0")
        self.commit({"docs/shot.png": "2"})  # in the README, but the script uses it too
        self.check(True, "docs/shot.png")

    def test_code_renamed_to_markdown(self):
        self.commit({"src/app.py": None, "app.md": "1"})
        self.check(True, "src/app.py")


if __name__ == "__main__":
    unittest.main()
