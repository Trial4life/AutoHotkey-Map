; ============================================================================
; KEYMAPS ENGINE - native output mappings (AHK v1.1)
; KeymapsData.ahk supplies the four native maps and their ordered bindings.
; Native remaps and visual-layer hotkeys are ordinary AHK source, not engine policy.
; ============================================================================

Keymaps_Init()
{
    global KeymapOutput, Keymaps_LayerBindings

    KeymapOutput := {}
    Keymaps_LoadData()

    ; The order of bindings in KeymapsData.ahk is the registration order.
    for _, binding in Keymaps_LayerBindings
        Keymaps_RegisterMap(binding.map, binding.prefix)
}

Keymaps_RegisterMap(map, prefix)
{
    global KeymapOutput

    for key, output in map
    {
        hotkeyName := prefix . key
        KeymapOutput[hotkeyName] := output
        Hotkey, %hotkeyName%, Keymaps_Send
    }
}

Keymaps_Send:
    output := KeymapOutput[A_ThisHotkey]
    SendRaw, %output%
return
