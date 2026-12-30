# Getting started

[Home](../README.md) · [User guide](user-guide.md) · [AHK compatibility](ahk-compatibility.md)

## Install and launch

1. Obtain the portable Windows x64 ZIP from the official [GitHub Releases](https://github.com/Trial4life/AutoHotkey-Map/releases) page. The source archive is intended for developers and does not include the embedded Python runtime.
2. Use the release's `SHA256SUMS.txt` to compare the hash of the downloaded ZIP with the matching line before extraction. This detects accidental changes; it is not a cryptographic signature of the publisher.

   ```powershell
   Get-FileHash -LiteralPath 'C:\Downloads\AutoHotkey_Map_Portable.zip' -Algorithm SHA256
   ```

   Use the actual filename for your downloaded version.
3. Extract into a writable folder, for example `C:\Portable\AutoHotkey Map`. Keep the `app/` and `runtime/` folders beside `AutoHotkey Map.bat`. Avoid extracting over an existing installation.
4. Install the appropriate AutoHotkey interpreter separately from [AutoHotkey](https://www.autohotkey.com/). The v1.1 and v2.0 families have different syntax. Install both only if you need both.
5. Double-click `AutoHotkey Map.bat`. The local interface opens in your default browser. If it does not open, see [Troubleshooting](troubleshooting.md).
6. In Settings, select/verify the executable for each required family. Use the automatic selection if it resolves the right interpreter; otherwise browse to the actual interpreter `.exe`. Optionally select a trusted text editor.

The application can operate locally without downloading Python or contacting a hosted backend. The embedded runtime is part of the portable. A browser tab is only the interface, not the managed service itself. Keep the folder writable.

## Create your first project

1. In Home, choose **Create project**. Enter a display name and select the AHK family.
2. Leave the tray tooltip at Default and Startup disabled until you have tested the project.
3. Open the Map and choose a keyboard and mouse matching your hardware, or start with generic layouts.

A new project has a starter Main and no personal shortcuts. The family is fixed; create a separate project for the other interpreter. Renaming does not move the underlying directory.

## A safe first shortcut

Use a disposable project named `Demo shortcuts`, not your daily project. Leave its Main stopped while editing. The following example uses Ctrl+F8; if it is occupied, choose a different unused key.

1. Open the Map and choose **Keyboard**. Select a layout that includes F8.
2. Turn off **All layers** and select the Global context. Select Ctrl and F8 to inspect that combination. Use the add-hotkey action in Key details when it is available.
3. Choose a description such as `Demo message`, the Global context and the Hotkeys category. Select an existing suitable file, or choose a new file, explicitly select its Category and Context, and enter `Demo` (the `.ahk` extension is fixed).
4. In **Body**, enter only the action line from the example below. Select a keycap and choose its replacement on the keyboard or mouse, then use **Source** to inspect the assembled definition. If the editor opens in Source, keep the generated trigger and delimiters and enter the action inside them. Use the syntax for your project. The examples show complete definitions.

### AHK v1.1

```ahk
^F8::
    MsgBox, 64, Demo, Hello from AutoHotkey!
return
```

### AHK v2.0

```ahk
^F8::{
    MsgBox("Hello from AutoHotkey!", "Demo")
}
```

5. Save, inspect any validation message and confirm the binding appears in the Map. Do not also create a duplicate in an external editor.
6. Use **Play**, press your chosen shortcut and dismiss the message. Use **Stop** when finished. This example does not write files, launch external programs or change system settings.

### Try a text expansion

- Open **Hotstrings** → **Add hotstring** and create a Base text expansion, e.g. `demogreet` → `Hello from the demo!`.
- Test in a disposable text editor with Main running, then Stop.
- In v2, eligible simple Base files use readable section comments and ordinary hotstrings. Printable Unicode abbreviations are supported within the editor grammar. Eligible manual definitions can be edited or deleted; unsupported definitions remain read-only.
- Create a snapshot before further changes.

The [user guide](user-guide.md) explains the remaining workflows. Work incrementally, especially when introducing new hardware, remaps or application contexts.

## Exit and update safely

**Three ways to run your shortcuts:**

- **Close the browser tab:** the Map service stays running in the background and any Main started through **Play** continues to run under its management. Run `AutoHotkey Map.bat` again to reopen the interface without starting another service.
- **Exit the Map:** if a managed Main is running, confirm stopping it. A successful Exit stops both the managed Main and the local service.
- **Run Main directly:** launch your project's `AHK/Main.ahk` with the appropriate AutoHotkey interpreter, without the Map or Python. This script is independent; stop it separately and avoid running the same Main both ways at once.

Before updating or moving an installation, stop the Main (including any manually launched instance), Exit the Map and stop any external writers. Make a full copy of `data/`. See [Backup and recovery](backup-and-recovery.md).
