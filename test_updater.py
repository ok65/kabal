"""Exercise the updater against disposable Git repositories, entirely offline."""

import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import updater


def git(repo, *args):
    return subprocess.check_output(
        ["git", "-c", "user.name=Test", "-c", "user.email=test@example.com",
         "-c", "commit.gpgSign=false", "-c", "tag.gpgSign=false", *args],
        cwd=repo, text=True, stderr=subprocess.PIPE,
    ).strip()


class UpdateTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.origin = root / "origin"
        self.repo = root / "installed"
        git(root, "init", "-b", "release", "origin")
        self.initial = self.publish("1.0.0")
        git(root, "clone", "--no-local", "origin", "installed")

    def publish(self, version, tagged=True):
        (self.origin / "VERSION").write_text(version + "\n", encoding="utf-8")
        git(self.origin, "add", "VERSION")
        git(self.origin, "commit", "-m", version)
        if tagged:
            git(self.origin, "tag", "v" + version)
        return git(self.origin, "rev-parse", "HEAD")

    def test_check_and_install_reviewed_commit(self):
        self.assertIsNone(updater.check(self.repo))
        target = self.publish("1.0.1")
        update = updater.check(self.repo)
        self.assertEqual(update.version, "1.0.1")
        self.assertEqual(update.previous, self.initial)
        self.assertEqual(update.target, target)
        self.assertEqual(git(self.repo, "rev-parse", "HEAD"), self.initial)
        self.publish("1.0.2")
        updater.install(self.repo, update)
        self.assertEqual(git(self.repo, "rev-parse", "HEAD"), target)
        self.assertEqual((self.repo / "VERSION").read_text().strip(), "1.0.1")

    def test_current_after_install(self):
        self.publish("1.0.1")
        updater.install(self.repo, updater.check(self.repo))
        self.assertIsNone(updater.check(self.repo))

    def test_helper_waits_and_restarts(self):
        helper = self.origin / "updater.py"
        helper.write_bytes(Path(updater.__file__).read_bytes())
        (self.origin / "Cable Drawing Studio.pyw").write_text(
            "from pathlib import Path\nPath('../started').write_text(Path('VERSION').read_text())\n")
        git(self.origin, "add", ".")
        self.publish("1.0.1")
        updater.install(self.repo, updater.check(self.repo))
        self.publish("1.0.2")
        update = updater.check(self.repo)
        with patch.object(updater, "ROOT", self.repo), updater.launch(update) as process:
            with self.assertRaises(subprocess.TimeoutExpired):
                process.wait(timeout=0.4)
            process.stdin.close()
            self.assertEqual(process.wait(timeout=20), 0)
        self.assertEqual((self.repo.parent / "started").read_text().strip(), "1.0.2")

    def test_failed_restart_restores_previous_version(self):
        self.publish("1.0.1")
        update = updater.check(self.repo)
        with (patch.object(updater, "ROOT", self.repo),
              patch("sys.argv", ["updater.py", update.previous, update.target, update.version]),
              patch("sys.stdin"), patch("tkinter.messagebox.showerror") as error,
              patch.object(updater, "restart") as restart):
            restart.return_value.wait.return_value = 1
            updater.main()
            error.assert_called_once()
            self.assertEqual(restart.call_count, 2)
        self.assertEqual(git(self.repo, "rev-parse", "HEAD"), self.initial)

    def test_development_branch_disabled(self):
        git(self.repo, "switch", "-c", "main")
        self.publish("1.0.1")
        with self.assertRaises(updater.UpdateError):
            updater.check(self.repo)

    def test_dirty_install_preserves_local_files(self):
        self.publish("1.0.1")
        update = updater.check(self.repo)
        for name in ("VERSION", "unsaved.json"):
            with self.subTest(name=name):
                path = self.repo / name
                path.write_text("local edits", encoding="utf-8")
                with self.assertRaises(updater.UpdateError):
                    updater.install(self.repo, update)
                self.assertEqual(path.read_text(), "local edits")
                self.assertEqual(git(self.repo, "rev-parse", "HEAD"), self.initial)
                if name == "VERSION":
                    git(self.repo, "restore", "VERSION")

    def test_divergence(self):
        git(self.repo, "commit", "--allow-empty", "-m", "local")
        self.publish("1.0.1")
        with self.assertRaises(updater.UpdateError):
            updater.check(self.repo)

    def test_untagged_release(self):
        self.publish("1.0.1", tagged=False)
        with self.assertRaises(updater.UpdateError):
            updater.check(self.repo)

    def test_local_head_changed_after_check(self):
        self.publish("1.0.1")
        update = updater.check(self.repo)
        git(self.repo, "commit", "--allow-empty", "-m", "local")
        local = git(self.repo, "rev-parse", "HEAD")
        with self.assertRaises(updater.UpdateError):
            updater.install(self.repo, update)
        self.assertEqual(git(self.repo, "rev-parse", "HEAD"), local)


if __name__ == "__main__":
    unittest.main()
