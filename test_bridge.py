"""Run the real CLI against a separate, hidden GUI in a temporary user profile."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class BridgeTests(unittest.TestCase):
    def test_round_trip(self):
        with tempfile.TemporaryDirectory() as home:
            env = dict(os.environ, HOME=home, USERPROFILE=home)
            cwd = Path(__file__).resolve().parent
            script = """
import app
root = app.tk.Tk()
root.withdraw()
editor = app.CableEditor(root)
bridge = app.LiveBridge(editor)
print("ready", flush=True)
root.after(20000, root.quit)
def check():
    if editor.sections[0]["title"] == "Finished":
        root.quit()
    else:
        root.after(100, check)
check()
root.mainloop()
bridge.close()
root.destroy()
"""
            gui = subprocess.Popen([sys.executable, "-c", script], env=env, cwd=cwd,
                                   stdout=subprocess.PIPE, text=True)
            def cli(*args, data=None, success=True):
                result = subprocess.run([sys.executable, "kabal_cli.py", *args], env=env, cwd=cwd,
                                        input=data, capture_output=True, timeout=15)
                response = json.loads(result.stdout)
                self.assertEqual(result.returncode, 0 if success else 1, response)
                self.assertEqual(response["ok"], success, response)
                return response

            with gui:
                try:
                    self.assertEqual(gui.stdout.readline().strip(), "ready")
                    self.assertEqual(cli("sessions")["sessions"][0]["pid"], gui.pid)
                    before = cli("--pid", str(gui.pid), "get")
                    rev = before["revision"]
                    response = cli("set", "/sections/0/title", "Test Ω", "--revision", rev)
                    self.assertTrue(response["dirty"])
                    cli("set", "/sections/0/title", "Stale", "--revision", rev, success=False)
                    changed = cli("get")
                    self.assertEqual(changed["project"]["sections"][0]["title"], "Test Ω")
                    changed["project"]["sections"][0]["title"] = "Finished"
                    cli("apply", "--revision", changed["revision"], data=json.dumps(changed).encode())
                    self.assertEqual(gui.wait(timeout=5), 0)
                    self.assertEqual(cli("sessions")["sessions"], [])
                finally:
                    if gui.poll() is None:
                        gui.terminate()
