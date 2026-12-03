# Backup and recovery

[Home](../README.md) · [User guide](user-guide.md) · [Troubleshooting](troubleshooting.md)

## Choose the right backup

| Method | Contents | Use |
| --- | --- | --- |
| Full `data/` copy | Project registry, project sources, settings, snapshots and local state | Migration, reinstall or recovery of the whole installation |
| Project export (`.ahkproj`) | Supported project files, metadata, hardware and resources | Move/share one project or import it as a new project |
| Snapshot | Same supported project-file scope, attached to the current project | Compare and restore a previous project state |

- Exports and snapshots exclude generated `.map` state and other snapshots. A project export does not include snapshot history or installation-local Windows startup settings.
- Back up external dependencies separately if needed.
- Project exports and snapshots include `Hardware/[Local]/active.ini` when present. After import or restore on another computer, explicitly select its intended layout and restart Main. For live file synchronization (external to the Map), exclude `Hardware/[Local]/active.ini` and `.map/`; back up local state separately.
- Inspect archives for private code, paths, hotstrings and resources before sharing.

**Full backup:**

1. Stop the managed Main and Exit. Stop external instances and close editors that may write project files.
2. Copy `data/` to a separate location and retain the matching portable version.
3. Keep `data/` private; never publish it or store it in the source repository.

## Import and export

Export from Home using **Export .ahkproj**. Import into a clean or existing installation via **Import archive**. Import creates an independent project; choose an alternative name when appropriate. It validates inventory, paths and hashes but does not start the Main or enable Windows startup. The project-name tooltip follows the imported name. Inspect the imported source, hardware and references before Play.

Archives must use ZIP Stored (uncompressed) or DEFLATE. Map-generated exports and snapshots already comply. Archives manually recompressed using other methods are refused before decompression; keep the original archive.

An integrity-valid archive is not necessarily trustworthy. Never run unknown code just because an archive is accepted.

## Snapshots

1. Select the project in Home and open **Snapshot…**.
2. Optionally enter a description, then create the snapshot. It can be created with the Main running; application writes are serialized, but an external program could still modify files during capture. Stop unrelated writers for a more consistent backup.
3. Select a saved snapshot and verify its integrity. Preview shows added, modified, removed and unchanged files relative to the current project. Open file copies in a trusted editor to inspect them; the viewer does not run AHK.
4. Restore only when the displayed differences are intended. The application creates an automatic recovery snapshot (`_BAK`) before replacing project files. A stale preview must be refreshed. If the managed target is active, confirm stop/restore; choose the optional restart only if you want it to run again. Cancel does nothing. External instances must be stopped manually. A failed launch after a successful restore does not undo the restored content.

A snapshot is not an entire installation backup. Keep a separate offline copy of `data/` and your source dependencies. Do not delete recovery directories or journals manually after an interrupted operation: first preserve the complete data directory and consult [Troubleshooting](troubleshooting.md).

## Update or move the portable

1. Stop the managed Main and Exit. Close external scripts/editors and the browser if the folder remains locked.
2. Back up the entire `data/` directory and retain the previous complete portable ZIP.
3. Extract the new portable into a fresh directory. Do not overlay old runtime DLLs or application files.
4. Copy the backed-up `data/` into the clean installation. Prefer retaining the original installation path for existing startup shortcuts and external hotkeys, after safely moving the old installation out of the way.
5. Launch, verify interpreter/editor settings, open the projects and check Startup and your external launch shortcuts. If the path changed, recreate or update the relevant shortcuts through supported settings.
6. Test before removing the previous copy. For rollback, use the previous portable **and** the matching pre-update data backup rather than assuming newer data will be compatible.

## Rename a snapshot

Select a normal snapshot and choose **Rename** beside the other snapshot actions. Enter a new label and apply, or cancel without changes. The original timestamp, identifier and captured files remain unchanged. An empty label restores the default display name. Automatic recovery snapshots (`_BAK`) cannot be renamed. The archive integrity is verified before and after the update; an obsolete preview must be refreshed. Renaming does not stop or restart a running Main.
