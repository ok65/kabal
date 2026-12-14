# Kabal

A local Python desktop editor for electrical cable drawings.

On Windows, double-click **Cable Drawing Studio.pyw**. It requires Python with Tkinter, which is included in the standard Windows installer. You can also run `py app.py` from this folder. The app has no third-party Python dependencies.

- A new cable diagram starts with connectors **A** and **B** joined by wire bundle **W1**. Drag a connector by its letter header to place it. Click inside its box to edit the connector type and notes.
- Right-click the diagram and choose **Add connector** to create a standalone connector. Choose **Add wire bundle** to connect existing connectors or nodes. Right-click a wire bundle label to change its routing. Click the length, unit, or jacket below the diagram to edit it.
- Choose **Add node** to place a draggable black junction dot. To make a Y with a shared trunk, connect A to N1, then connect N1 to B and N1 to C.
- Use **+ Add → Connection** to add a pinout row, or right-click the table to add several rows at once. Choose a wire bundle in the **Bundle** column. Its direction gives the meaning of **From pin** and **To pin**. Use `NC` for an unconnected pin. Right-click the table and choose **Group connections by wire bundle** to bring matching rows together.
- Click a pinout cell to edit it. For text cells, Tab and Shift+Tab move across the table, Enter moves down, and Escape cancels the edit.
- Connector type, jacket, wire size, and wire colour offer suggestions. Pick an option from the dropdown or type your own value.
- Click the drawing title, part number, revision, notes heading, or notes body to edit it in place. Press Enter to add a line in the notes body and Ctrl+Enter to apply the edit.
- Right-click the cable diagram and choose **Remove wire bundle** to pick a bundle. Connections assigned to it stay in the pinout table and become unassigned.
- Use the page selector beside **Export SVG** to choose A3, A4, or A5 in portrait or landscape. Content follows the page margins, and the editor fits the sheet width to the window. Page settings are saved with the project.
- Hover over a divider between sections, then right-click the highlighted line to insert a section there. Right-click inside a section to manage it. A pinout diagram follows the closest preceding pinout table, or the first table if none precedes it.
- Save as JSON to reopen the drawing for editing, including connector positions. Older projects still open. **Export SVG** saves the sheets in one vertically stacked vector drawing.

Cable and connector outlines are schematic.

## Live CLI for AI and scripts

Start Kabal normally. Restart once if it was open before installing this feature. Run these PowerShell commands from the Kabal folder.

```powershell
python kabal_cli.py sessions
$drawing = python kabal_cli.py get | ConvertFrom-Json
python kabal_cli.py set /sections/0/title "Sensor harness" --revision $drawing.revision
```

The example assumes section 0 is a title block. Changes appear immediately and stay unsaved. If several windows are open, use `python kabal_cli.py --pid 1234 get` and include the same PID before each command.

| Command | Result |
| --- | --- |
| `sessions` | Lists running editors and their PIDs. |
| `status` | Reports the file path, revision, dirty flag and busy state. |
| `get` | Returns status plus the current in-memory project, including unsaved edits. |
| `set PATH VALUE --revision TOKEN` | Replaces one existing text field using a JSON Pointer relative to the project. Array indexes start at zero. |
| `apply --revision TOKEN` | Reads a complete UTF-8 version 3 project or edited get response from stdin. Validates the whole drawing before updating it. |
| `save --revision TOKEN` | Saves to the current file. Choose a filename in the GUI first for untitled drawings. |

Use the revision from the last read or successful edit. If it is stale, read again and reconcile changes before retrying. Finish active cell edits, drags and dialogs first. Commands print one JSON object with `ok` and return a nonzero exit code on failure. After a timeout, check the drawing before retrying.

Kabal automatically starts a loopback-only listener per window. Local processes that can read the session credentials in `~/.kabal/sessions` can read, edit and save the active drawing. Keep these files private. Messages are limited to 8 MiB.

## Releases and updates

For an installation that can update itself, install Git and Python with Tkinter, then clone the stable branch into a separate folder.

```sh
git clone --branch release https://github.com/ok65/kabal.git Kabal-release
```

Open **Cable Drawing Studio.pyw** in that folder. **File → Check for updates** shows the installed version and checks the configured Git origin. **Check for updates on startup** is optional. Installation always requires confirmation. Development checkouts on `main` and downloaded ZIPs cannot self-update.

Keep drawings outside the installation folder. Save your work and close other Kabal instances before updating. The helper requires a clean checkout tracking `origin/release` and fast-forwards to the reviewed commit with a matching stable version tag. It restarts Kabal with a blank drawing. If the new process exits with an error within eight seconds, the helper tries to restore the previous clean checkout. The previous commit is retained at `refs/kabal/previous`.

To publish, bump `VERSION` on `main` using major.minor.patch, test the commit, then tag it and advance the release branch together. For example, from a tested main commit containing version 1.0.1:

```sh
git tag v1.0.1
git push --atomic origin HEAD:refs/heads/release refs/tags/v1.0.1
```
