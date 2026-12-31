# Tips and tricks

[Home](../README.md) · [Getting started](getting-started.md) · [Troubleshooting](troubleshooting.md)

## Launch silently with a Windows shortcut

The BAT is the universal launcher; it may briefly show a console. To open without a console, create a Windows shortcut. Set its Target to the embedded `pythonw.exe` followed by the quoted absolute path of the existing bootstrap, and set **Start in** to the installation root. For example:

```text
"C:\Portable\AutoHotkey Map\runtime\python\pythonw.exe" "C:\Portable\AutoHotkey Map\app\bootstrap\launch.pyw"
```

Start in: `C:\Portable\AutoHotkey Map`

Adjust both paths. No `.pyw` file association or system Python is required. Do not invoke the HTTP server directly; use the normal bootstrap so instance and session management work correctly.

## Open the Map from the script's tray icon

While Main is running, right-click its AutoHotkey tray icon and choose **Open AutoHotkey Map**. This uses the portable Python launcher without a console. It follows the usual session preferences and keeps the existing double-click action.

New projects enable this entry by default. For an existing project, open **Project settings**, enable the tray menu option and apply. The change takes effect when Main next starts. Use the managed Restart control if a restart is pending. You can turn the entry off independently of the tooltip.

The launcher resolves its location from the standard portable project folder at each click. Keep the portable directory structure intact when moving it. If the script uses `#NoTrayIcon` or already customizes the menu, review the script before enabling the option. Leave the generated menu block intact so the Map can remove it safely.

## Open the Map from your own AutoHotkey hotkey

In the hotkey editor, choose **Preset → AutoHotkey Map → Open AutoHotkey Map**. The project-relative default keeps working if you move the entire portable installation. For a managed restart, choose **Restart managed Main** in the same category. It uses the existing launcher and checks the identity of the running process.

These standalone examples use Ctrl+Alt+F12; pick an unused combination and adapt the path. Put the definition in a trusted script of the corresponding family. The code launches the Map UI through the same bootstrap; it does not choose or start a different project's Main by itself. The usual restore-session preference still applies.

### AutoHotkey v1.1

```ahk
^!F12::
    mapRoot := "C:\Portable\AutoHotkey Map"
    python := mapRoot . "\runtime\python\pythonw.exe"
    launcher := mapRoot . "\app\bootstrap\launch.pyw"
    if (!FileExist(python) || !FileExist(launcher))
    {
        MsgBox, 48, AutoHotkey Map, Launcher not found.
        return
    }
    Run, "%python%" "%launcher%", %mapRoot%, Hide UseErrorLevel
return
```

### AutoHotkey v2.0

```ahk
^!F12::
{
    mapRoot := "C:\Portable\AutoHotkey Map"
    python := mapRoot "\runtime\python\pythonw.exe"
    launcher := mapRoot "\app\bootstrap\launch.pyw"
    if !FileExist(python) || !FileExist(launcher)
    {
        MsgBox("Launcher not found.", "AutoHotkey Map")
        return
    }
    Run('"' python '" "' launcher '"', mapRoot, "Hide")
}
```

If you move the portable, update the absolute path. Do not use direct AHK `Reload` as a substitute for Map's managed Restart. Use the Map controls to validate and restart a managed Main.

## Keep a safe editing rhythm

Create a snapshot before broad changes. Disable automatic restart temporarily if you want to batch edits before testing, then use Restart explicitly. Refresh after editing source externally. Keep a separate test project for new layers, contextual shortcuts and output experiments.

## Browser stays open after Exit

That is intentional. If the portable folder cannot be renamed while the browser remains open, close the browser before moving it. See [Troubleshooting](troubleshooting.md#the-installation-folder-cannot-be-renamed).
