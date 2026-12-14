# Working with a live Kabal drawing

Use `kabal_cli.py` from the repository root when the user asks you to inspect or edit an open drawing. The GUI owns the current document, including unsaved edits. Editing its JSON file directly can lose work. No desktop control is needed.

## Find the right window

Run `python kabal_cli.py sessions`. Match the user's drawing to the returned `path` and `pid`. An untitled drawing has a null path. If multiple windows could be the target, ask which one to use. If no session appears, Kabal needs to be running with the CLI bridge enabled under the same user account.

Put `--pid` **before** the command. It is optional with one window. Use the same PID throughout an edit. Each command prints one JSON object. Check the exit code and `ok` before using the result. Failures return a nonzero exit code and an `error` message.

| Command | Purpose |
| --- | --- |
| `sessions` | List live editors. Check each entry's `ok` field. |
| `status` | Read `pid`, `path`, `busy`, `dirty` and `revision`. |
| `get` | Read status and the full in-memory `project`. |
| `set PATH VALUE --revision TOKEN` | Replace one existing string field. |
| `apply --revision TOKEN` | Read a complete version 3 project or edited `get` response from UTF-8 stdin. |
| `save --revision TOKEN` | Write the current drawing to its existing path. |

## Edit and verify

Start with `get`. Inspect `project.sections` to find the correct section by type and content. Section order varies. Use the top-level `revision` token for writes. The title block's `revision` is printed drawing text and serves a different purpose.

This PowerShell example assumes PID 1234 and a title block at index 0. Substitute the actual PID and requested title.

```powershell
$doc = python kabal_cli.py --pid 1234 get | ConvertFrom-Json
if (!$doc.ok) { throw $doc.error }
if ($doc.project.sections[0].type -ne 'title') { throw 'Check section order' }
$edit = python kabal_cli.py --pid 1234 set /sections/0/title "Sensor harness" --revision $doc.revision | ConvertFrom-Json
if (!$edit.ok) { throw $edit.error }
python kabal_cli.py --pid 1234 get
```

Paths are JSON Pointers relative to `project`. Indexes start at zero. For example, `/sections/2/connections/0/signal` targets the first signal if section 2 is a pinout table.

For several changes, edit the latest snapshot and send it once with `apply`. Preserve all unrelated fields, IDs and connections. This PowerShell example changes page settings using a fresh read.

```powershell
$doc = python kabal_cli.py --pid 1234 get | ConvertFrom-Json
if (!$doc.ok) { throw $doc.error }
$doc.project.page.size = 'A4'
$doc.project.page.orientation = 'landscape'
$json = $doc.project | ConvertTo-Json -Depth 100 -Compress -EscapeHandling EscapeNonAscii
$edit = $json | python kabal_cli.py --pid 1234 apply --revision $doc.revision | ConvertFrom-Json
if (!$edit.ok) { throw $edit.error }
python kabal_cli.py --pid 1234 get
```

Use PowerShell 7 for these examples. Verify the requested fields in the final read. Edits appear immediately in the GUI. Leave them unsaved unless the user requested a save. Saving includes any existing manual edits. Use the successful edit's token with `python kabal_cli.py --pid 1234 save --revision $edit.revision`. Untitled drawings need **Save as** in the GUI first.

## Handle conflicts

- **Busy** — Wait for the user to finish editing, dragging or using a dialog. Never dismiss it for them.
- **Stale revision** — Read again and reconcile the user's changes. Never attach a fresh token to an old project snapshot.
- **Timeout** — Check the current drawing before retrying. The edit may already have succeeded.
- **File changed on disk** — Stop and report the conflict. Do not overwrite the file.
- **Validation error** — Correct the requested changes against the latest valid project. Messages are limited to 8 MiB.

Keep session credentials in `~/.kabal/sessions` private. Use the CLI for discovery and communication. Run `python kabal_cli.py --help` for the installed command syntax.
