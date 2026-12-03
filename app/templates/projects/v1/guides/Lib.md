# Lib · AutoHotkey v1.1

Keep reusable function libraries here. For standard AHK v1.1 autoloading, give each file the name of a function it defines, for example `ToggleMonitor.ahk` containing `ToggleMonitor(...)`.

**Load AHK…** can copy such libraries without adding a `#Include` to Main. Files bundling multiple functions may need a separate explicit include, which is not yet automated.

Libraries are validated without launching scripts. Loading a library does not guarantee that external tools, resource paths or runtime dependencies will exist.
