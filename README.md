# Kabal

A local Python desktop editor for electrical cable drawings.

Kabal requires Python with Tkinter, which is included in the standard Windows installer. Activate your virtual environment if you use one, then run `python -m pip install -r requirements.txt` from this folder and start Kabal with `python app.py`. On Windows, you can also double-click **Cable Drawing Studio.pyw** if the associated Python has the dependencies installed.

- A new cable diagram starts with connectors **A** and **B** joined by wire bundle **W1**. Drag a connector by its letter header to place it. Click inside its box to edit the connector type and notes.
- Right-click the diagram and choose **Add connector** to create a standalone connector. Choose **Add wire bundle** to connect existing connectors or nodes. Right-click a wire bundle label to change its routing.
- **Wire bundles** lists the routes, lengths, units and cable types for the entire drawing. Click a length, unit or cable type to edit it, or right-click a row to change routing. Move or hide this section independently of the overview. Older drawings with a visible overview get the table below it when opened.
- Choose **Add node** to place a draggable black junction dot. To make a Y with a shared trunk, connect A to N1, then connect N1 to B and N1 to C.
- Use **+ Add → Connection** to add a pinout row, or right-click the table to add several rows at once. Enter connector and pin together, such as `A.2` in **From pin** and `B.3` in **To pin**. You can assign a wire bundle in the **Bundle** column. Existing bare pin numbers use the connectors at each end of their assigned bundle. Enter `NC` opposite an unused pin to mark it with an X in both diagrams. For example, use `NC` in **From pin** and `B.1` in **To pin**.
- Add a **Detailed cable diagram** to draw individual wires. Double-click its centre or right-click **Edit cable…** to define connectors, nodes, bundles and connections. Changes take effect together when you press **Apply**. You can edit a cable this way even without a visible overview or pinout table.
- Right-click either cable diagram and choose **Diagram views** to show or hide the overview, wire bundles, detailed diagram or pinout table. Removing a view keeps the wiring, images and BOM intact. Add the same section again to restore it. With the overview hidden, the detailed view includes connector notes. Bundle lengths and cable types appear in the Wire Bundles table.
- Click a pinout cell to edit it. For text cells, Tab and Shift+Tab move across the table, Enter moves down, and Escape cancels the edit.
- Connector type, jacket, wire size, and wire colour offer suggestions. Pick an option from the dropdown or type your own value.
- Click the drawing title, part number, revision, notes heading, or notes body to edit it in place. Press Enter to add a line in the notes body and Ctrl+Enter to apply the edit.
- Right-click the cable diagram and choose **Remove wire bundle** to pick a bundle. Connections assigned to it stay in the pinout table and become unassigned.
- Use the page selector beside **Export PDF** to choose A3, A4, or A5 in portrait or landscape. Content follows the page margins, and the editor fits the sheet width to the window. Page settings are saved with the project.
- Hover over a divider between sections, then right-click the highlighted line to insert a section there. Right-click inside a section to manage it. A pinout diagram follows the closest preceding pinout table, or the first table if none precedes it.
- Choose **Add section → Page break** on a divider to start the next section on a fresh sheet. Right-click the dashed **PAGE BREAK** marker to move or remove it, or insert a section after it. The marker stays out of exports. Leading, repeated and trailing breaks do not add empty sheets.
- Save as JSON to reopen the drawing for editing, including connector positions. Older projects still open. **Export PDF** saves each sheet as a separate page in one vector PDF at the selected paper size and orientation.

Cable and connector outlines are schematic.

## Bill of materials

Choose **+ Add → BOM (Bill of Materials)** to insert a live table for the whole drawing. The calculated rows update when you edit the connectors, wire bundles or pinout. You can put the BOM before or after those sections.

- Wire totals are cut lengths in metres, grouped by gauge and jacket / cable type across all colours. Two 300 mm conductors of the same type contribute 0.6 m. New bundles and blank cable types default to **Standard Hook-up Wire**. Each bridged connection counts once. Unused pins marked `NC` count zero. No spare length is added.
- A bundle with a length or jacket but no pinout rows counts as one cable run. Assign pinout rows to bundles for accurate totals. **TBD** marks missing or invalid lengths, including unassigned wires.
- Matching connector descriptions are counted together. Flying leads and ferrules are excluded. Add ferrules manually when needed.

Right-click anywhere in the table and choose **Add manual item** for extras such as braid or heat shrink. Enter the description, part number, quantity, unit and references. Tab moves across the row. Right-click an editable cell to insert or remove a row. Manual items stay below the calculated items and are saved with the project.

## Connector and notes images

Right-click a connector in **Assembly Overview** or **Detailed Cable Diagram**, or an assembly notes section, and choose **Add image…**. In the image manager, open **Add image** to browse files, enter a local path or direct HTTP(S) image URL, or paste a clipboard picture. Choose **Apply** to update the drawing. Double-click a picture to edit it again.

Each connector has two independent pictures. For example, show the housing in the overview and the mating face below the pin list in the detailed view. Notes can contain multiple pictures. Use **Move up** and **Move down** to set their reading order. Pictures wrap onto new rows and pages with their captions. Adjust the width with the slider. Kabal preserves the aspect ratio and includes the pictures in PDF exports.

Kabal embeds compressed copies in the project JSON. Opening and printing work offline. **Refresh** reloads the original file or URL on request. The JSON includes source paths and URLs, so avoid sharing projects containing private links. Clipboard pictures without a source can be replaced instead.

Supported files are PNG, JPEG, WebP and BMP, up to 20 MiB and 40 megapixels per input. Each embedded copy is limited to 1,800 pixels on its longest side and 1 MiB before Base64 encoding. Large projects can exceed the live CLI's 8 MiB message limit.

## Live CLI for AI and scripts

The version 3 project keeps shared definitions in the `cable` and `pinout` records, including when their views are hidden. Set `"hidden": true` on those records to omit them from preview and export. Preserve the records when editing. With multiple definitions, diagrams use the closest preceding record of each kind or the first if none precedes them.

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
