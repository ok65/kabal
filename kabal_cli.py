"""JSON command-line client for a running Kabal editor."""

import argparse
import json
import sys

import live_bridge


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError(f"{message}. See {self.prog} --help")


def parse_args(argv):
    parser = Parser(
        description="Inspect and edit an open Kabal drawing. Commands return JSON.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""Examples:
  python kabal_cli.py sessions
  python kabal_cli.py --pid 1234 get
  python kabal_cli.py set /sections/0/title "Sensor harness" --revision TOKEN
  python kabal_cli.py apply --revision TOKEN < edited.json
  python kabal_cli.py save --revision TOKEN

Use the revision from the latest read or edit for each write.
Edits remain unsaved until you save the drawing.""",
    )
    parser.add_argument("--pid", type=int, help="editor process ID, required with multiple editors")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("sessions", help="list running editors and their status")
    commands.add_parser("status", help="inspect drawing status and revision")
    commands.add_parser("get", help="read the current drawing and revision")
    edit = commands.add_parser("set", help="change one text field")
    edit.add_argument("path", help="JSON Pointer relative to the project, e.g. /sections/0/title")
    edit.add_argument("value", help="literal text, including an empty string")
    apply = commands.add_parser("apply", help="read a UTF-8 v3 project or get response from stdin")
    save = commands.add_parser("save", help="save to the current drawing file")
    for command in (edit, apply, save):
        command.add_argument("--revision", required=True, help="expected drawing revision")
    return parser.parse_args(argv)


def run(args):
    pid = args.pid
    if pid is not None and pid <= 0:
        raise ValueError("--pid must be a positive process ID")
    if args.command == "sessions":
        sessions = []
        for editor in live_bridge.discover():
            try:
                status = live_bridge.request(editor, {"command": "status"})
            except (OSError, ValueError) as error:
                status = {"ok": False, "error": str(error)}
            sessions.append({**status, "pid": editor})
        return {"ok": True, "sessions": sessions}
    if pid is None:
        editors = live_bridge.discover()
        if not editors:
            raise ValueError("No running Kabal editor found")
        if len(editors) > 1:
            raise ValueError("Multiple editors found. Use sessions and specify --pid before the command")
        pid = editors[0]

    payload = vars(args).copy()
    del payload["pid"]
    if args.command == "apply":
        data = json.loads(sys.stdin.buffer.read().decode("utf-8-sig"))
        if not isinstance(data, dict):
            raise ValueError("Expected a project object or get response on stdin")
        payload["project"] = data.get("project", data)
    return live_bridge.request(pid, payload)


def main(argv=None):
    try:
        result = run(parse_args(argv))
    except (OSError, ValueError, RecursionError) as error:
        result = {"ok": False, "error": str(error)}
    print(json.dumps(result))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
