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
