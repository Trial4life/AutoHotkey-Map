"use strict";
(()=>{
 const LANGS=["en-US","it-IT","es-ES","de-DE","fr-FR","pt-BR","zh-CN","ja-JP","ru-RU","ko-KR","pl-PL"];
 const F={include_browse:'Browse…',include_files_none:'No files selected.',include_files_one:'1 file selected.',include_files_many:'{count} files selected.',include_resources:'Resources (copy only)',include_resources_help:'Copy into Resources without #Include or execution.',include_resources_no_include:'Resource copied without a Main #Include.',include_manage:"Manage #Include",include_title:"Manage #Include",include_intro:"Choose scripts to add to Main.ahk. This action does not start scripts.",include_review_note:"Scripts with dependencies or unsupported directives require manual review.",include_confirm:"I have reviewed these scripts. They may run when Main.ahk is launched later.",include_preview:"Lines to add to Main.ahk",include_add:"Add to Main",include_ready:"Available",include_included:"Already included",include_review:"Manual review",include_empty:"No AHK scripts in Apps/ or Hotkeys/.",include_loading:"Checking project scripts…",include_saved:"Selected scripts included in Main.ahk",analyze_action:'Analyze AHK source',analysis_intro:'Read-only analysis of the current project',analysis_hotkeys:'Hotkeys',analysis_hotstrings:'Hotstrings',analysis_snippets:'Hotstrings',analysis_conflicts:'Conflicts',analysis_files:'AHK files',analysis_note:'Full visual Map and editing are not connected yet.',analysis_v2_pending:'The v2 source parser will be added in Step 05.',analysis_busy:'Analyzing…',eyebrow:"AUTOHOTKEY SHORTCUT MANAGER",title:"Welcome to AutoHotkey Map",description_line1:"Manage shortcuts, keyboard/mouse layouts,",description_line2:"layers and hotstrings",create:"Create a project",create_detail:"Start a clean AHK v1.1 or v2 project without any sample shortcuts or devices.",create_action:"Create project",import:"Import a project",import_detail:"Import your AHK configuration into a dedicated project without changing the original.",import_action:"Import project",footer:"Runs locally on your computer. Personal projects are excluded from Git.",exit:"Exit",closed:"AutoHotkey Map has stopped. You can close this browser tab.",close_failed:"Could not close the application. See the local launcher log.",status_ready:"Projects will be saved locally.",projects_title:"Your projects",projects_intro:"Select a project or create another one",not_yet_map:"V1 KeymapsData outputs, hotkeys, hotstrings and layouts are editable. Advanced layer management remains disabled.",layout_deleted:"Layout deleted; active device updated.",rename:"Rename",export:"Export .ahkproj",name_label:"Project name",ahk_family:"AutoHotkey interpreter",v2_help:"Recommended for new projects. Keymaps v2 integration is planned in Step 05.",v1_help:"For legacy scripts. The v1 runtime is included in the project.",family_fixed:"The interpreter family is fixed for each project. Changing it requires a separate project.",cancel:"Cancel",archive_label:"Import a .ahkproj archive",archive_action:"Import archive",or_existing:"Copy an existing AHK directory (advanced)",legacy_family:"Interpreter used by the existing scripts (no conversion)",legacy_path:"Absolute path to the source directory",legacy_warning:"No conversion is performed. Choose the AutoHotkey version already used by the source files. The files are copied into LegacySource, without execution or Main integration.",legacy_action:"Copy legacy source",rename_note:"Renaming changes the project display name, not its folder or ID.",save:"Save",state_ready:"Project ready",state_missing:"Project folder missing",state_invalid:"Invalid project metadata",engine_pending:"AHK v2 engine pending",engine_installed:"AHK v1 engine installed",legacy_note:"Legacy files staged, not yet integrated",action_failed:"The operation failed",import_first:"Choose a .ahkproj archive",imported:"Project imported",created:"Project created",saved:"Changes saved",selected:"Project selected",registry_error:"The project registry is invalid. No project data has been overwritten.",name_placeholder:"My Project",language:"Language",name_taken:"A project with this name already exists. Choose another name.",import_new_name:"Choose a different project name",import_new_name_help:"The archive itself will not be changed.",import_optional_name:"Project name (optional)",import_optional_name_help:"Leave blank to use the name inside the archive. The archive will not be changed.",open_project_folder:"Open project folder",preview_open:"Open map",preview_title:"Map",preview_close:"Close map",map_loading:"Loading map…",map_readonly_note:"V1 KeymapsData outputs, hotkeys, hotstrings and layouts · validated writes",preview_warning:"Static hotkeys can be edited, deleted or added to existing files; other actions remain unavailable.",delete_project:"Delete project",delete_warning:"Permanently deletes the entire project, including scripts, devices and snapshots. Export a .ahkproj first if needed.",delete_confirm_label:"Type the project name to confirm",delete_confirm:"Delete permanently",delete_done:"Project deleted",delete_mismatch:"The name does not match the selected project",project_file_help:"Load AHK files using the project action.",not_yet_map_v2:"Read-only AHK v2 source analysis is available in Home. The visual Map and editors will follow the v2 engine integration."};
 Object.assign(F,{include_lib_explicit:'Lib (include in Main)',include_manage:'Load AHK…',include_title:'Load AHK files',include_intro:'Choose AHK v1.1 scripts or project resources. Original files are not changed.',include_choose:'Select .ahk files or resources',include_destination:'Destination folder',include_destination_help:'Choose the destination folder for each file.',include_upload_action:'Load and link',include_existing:'Files already in the project',include_duplicate:'Duplicate name and destination.',include_invalid_files:'Choose 1–12 AHK or supported resource files, max 2 MiB each and 6 MiB total.',include_clear:'Clear selection'});
 Object.assign(F,{include_unlink_title:'Remove from Main',include_unlink_preview:'The #Include will be removed from Main; the AHK file will remain in the project.',include_unlink_pending:'Pending disconnection',include_unlink_action:'Disconnect from Main',include_update_action:'Apply changes',include_confirm_unlink:'Confirm disconnecting the selected scripts. Their files will remain in the project.',include_sync_saved:'Main includes updated; project files kept intact.',include_err_unlink:'This include is not managed safely and cannot be disconnected automatically.',include_preview_unlink:'Changes to Main.ahk (#Include removed; files kept)'});
 Object.assign(F,{v2_index_note:'Read-only inventory of static v2 bindings linked from Main; not an interpreter validation.',v2_stat_hotkeys:'static hotkeys',v2_stat_hotstrings:'static hotstrings',v2_stat_files:'linked AHK files',v2_stat_unindexed:'forms not indexed',v2_bindings_title:'Recognized bindings',v2_global:'Global',v2_diagnostics_title:'Forms not indexed (source/line)',v2_diag_include:'Unsupported include',v2_diag_missing_include:'Missing local include',v2_diag_repeat_include:'Repeated include directive',v2_diag_dynamic:'Dynamic registration',v2_diag_unrecognized:'Unrecognized definition',v2_diag_legacy:'Legacy v1 directive',v2_diag_truncated:'Showing the first 50 entries.'});
 Object.assign(F,{windows_startup_foreign_explanation:'A shortcut from another installation exists in shell:startup. Check it manually; it will not be overwritten.',windows_startup_retry_explanation:'Could not update the shortcut. Check shell:startup access and the installation folder, then verify the setting before retrying.',windows_startup_option:'Start with Windows',windows_startup_badge:'Windows startup',windows_startup_explanation:'Start on Windows sign-in without opening a browser.',windows_startup_enabled:'Windows startup enabled',windows_startup_disabled:'Windows startup disabled',windows_startup_failed:'Could not update Windows startup'});
 Object.assign(F,{snapshot_restore_stop_main:'Stop the managed Main before restoring.',snapshot_restore_external_main:'Close the externally running Main before restoring.',snapshot_restore_file_locked:'A project file is locked. Close editors and retry.',snapshot_restore_stale:'Project changed after preview. Select the snapshot again.'});
 Object.assign(F,{snapshot_action:'Snapshot…',snapshot_title:'Project snapshots',snapshot_intro:'Create snapshots and preview differences. Restore comes later.',snapshot_label:'Description (optional)',snapshot_placeholder:'Snapshot name',snapshot_create:'Create snapshot',snapshot_list_title:'Saved snapshots',snapshot_empty:'No snapshots yet.',snapshot_verify:'Verify integrity',snapshot_unchecked:'Not yet verified',snapshot_verified:'Integrity verified',snapshot_unreadable:'Cannot read snapshot',snapshot_created:'Snapshot created',snapshot_scope:'Includes only files covered by .ahkproj export. Internal .map data and other snapshots are excluded.',snapshot_error:'Snapshot operation failed',snapshot_preview_action:'Preview',snapshot_preview_title:'Snapshot details',snapshot_select_hint:'Select a snapshot to view its details.',snapshot_backup_title:'Backup before restore',snapshot_preview_close:'Close preview',snapshot_preview_readonly:'Preview only: no files are changed.',snapshot_diff_added:'Added',snapshot_diff_modified:'Modified',snapshot_diff_removed:'Removed',snapshot_diff_unchanged:'Unchanged',snapshot_diff_none:'No differences from the current project.'});
 Object.assign(F,{snapshot_open_current:'Open a temporary copy of the current file',snapshot_open_saved:'Open a temporary copy from the snapshot',snapshot_open_failed:'Could not open file'});
Object.assign(F,{footer:'Trial4life · 2026',exit_managed_title:'Exit AutoHotkey Map?',exit_managed_message:'Project "{project}" is still running. Stop it before exiting?',exit_managed_confirm:'Exit',exit_managed_failed:'Could not stop the managed project and exit',snapshot_filter_empty:'No files match the selected filters.'});
 Object.assign(F,{legacy_browse_folder:'Browse…',legacy_folder_picker_error:'Could not open the Windows folder chooser',process_manager_tile_pending:'Restart the project to apply changes'});
 Object.assign(F,{process_manager_tile_play:'Start project',process_manager_tile_stop:'Stop project',process_manager_tile_apply:'Restart the project to apply changes',process_manager_tile_switch:'Stop current project and start this one',process_manager_tile_switched:'Managed project switched',process_manager_card_running:'Running',process_manager_title:'Global process manager',process_manager_help:'Selecting a project never starts it. Start runs its Main; Stop affects only the process launched by this Map session.',process_manager_running:'Managed runtime: {project}',process_manager_stopped:'No Map-managed project is running',process_manager_start:'Start selected',process_manager_stop:'Stop managed',process_manager_started:'Managed project started',process_manager_stopped_notice:'Managed process stopped',process_manager_stop_before_exit:'Stop the managed project before exiting.'});
 Object.assign(F,{process_manager_unmanaged_candidate:'The selected Main appears to run outside this session. Close it manually in the Windows tray before launching.',process_error_busy:'A Map-managed project is already running; stop it first.',process_error_external:'The same Main appears to be running externally; no action was taken.',process_error_selection:'Project selection changed; select it again.',process_error_interpreter:'AutoHotkey interpreter is missing or invalid. Check Settings.',process_error_windows:'Process control is available only on Windows.',process_error_preflight:'Project validation failed; nothing was launched.',process_error_stop:'The managed process could not be stopped. Check the Windows tray.'});
 Object.assign(F,{process_manager_tile_restart:'Restart project',process_manager_restarted:'Managed Main restarted.',process_restart_failed:'Could not restart the managed Main. Check Map status before retrying.'});
 Object.assign(F,{stat_not_supported_v2:'Not yet indexed for AHK v2.',stat_hotkeys:'custom hotkeys',stat_keymaps:'custom outputs',stat_native:'native profile mappings',stat_snippets:'hotstrings',stat_files:'AHK files',stat_duplicates:'exact duplicates',stat_loading:'Reading project statistics…',stat_unavailable:'Statistics unavailable'});
 Object.assign(F,{snapshot_rename_short:'Rename',snapshot_delete_short:'Delete',snapshot_restore_short:'Restore'});
 Object.assign(F,{snapshot_rename_action:'Rename snapshot',snapshot_rename_apply:'Apply',snapshot_renamed:'Snapshot renamed',snapshot_rename_failed:'Could not rename snapshot'});
 Object.assign(F,{"project_last_modified": "Last modified", "toolbar_ahk_files": "Browse .AHK files", "toolbar_refresh": "Refresh map", "snapshot_delete_action": "Delete snapshot", "snapshot_delete_warning": "Permanently delete snapshot \"{snapshot}\"? Current project files will not be changed.", "snapshot_delete_confirm": "Confirm deletion", "snapshot_deleted": "Snapshot deleted", "snapshot_delete_failed": "Could not delete snapshot"});
 Object.assign(F,{project_settings_title:'Project settings',tray_tooltip_label:'Tray icon tooltip',tray_tooltip_default:'Default',tray_tooltip_custom:'Custom',project_startup_label:'Start project with Windows',project_settings_apply:'Apply',project_startup_replace:'This replaces the project currently set to start with Windows.',project_rename_restart:'The Main is running. Apply the changes and restart it?'});
 Object.assign(F,{switch_confirm_title:'Switch running project?',switch_confirm_message:'Stop "{old}" and start "{new}"?',switch_confirm_action:'Stop and start',switch_confirm_stale:'The running project changed. Review its status and try again.'});
 Object.assign(F,{snapshot_restore_stop_confirm:'The Main of project "{project}" is running. Stop it and restore this snapshot? A backup of the current state will be created automatically and the project files replaced.',snapshot_restore_ok:'OK',snapshot_restart_after_restore:'Restart Main after restore',snapshot_restore_restarted:'Snapshot restored; Main restarted',snapshot_restore_restart_failed:'Snapshot restored, but Main could not restart'});
 Object.assign(F,{"tray_open_map_label": "Show launcher in tray menu", "tray_open_map_conflict": "The script hides its tray icon or already customizes the menu. Check the AHK files.", "tray_open_map_edited": "The tray menu block was moved or edited. Check Main.ahk."});
 let t=F, items=[], selected=null, closed=false, previewProject=null, deletingId=null, deletingName=null;
 let projectSelectionPending=false;
 let pendingSelectionEpoch=0, verifiedSelectionAnalysis=null;
 let managedState={state:'stopped',project_id:null,project_name:null,family:null,pid:null};
 let managedBusy=false, lastExternalExitNotice=null, managedEpoch=0;
 let autoRestartMain=true;
 let startupProject=null, startupBusy=false;
 // Lucide-style outline icons: one consistent 20px optical center for all tile actions.
 const TILE_ICON_PLAY='<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><polygon points="6 3 20 12 6 21 6 3"/></svg>';
 const TILE_ICON_STOP='<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><rect x="4" y="4" width="16" height="16" rx="2"/></svg>';
 const TILE_ICON_SAVE='<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M20 11a8 8 0 1 0-2.4 6.7"/><path d="M20 4v7h-7"/></svg>';
 const TILE_ICON_WARNING='<span class="pending-exclamation" aria-hidden="true">⚠</span>';
 const PREF_KEY='ahkmap.shell.codeFont';
 const FONT_KEYS=['consolas','courier','lucida','cascadia','liberation','source-code-pro'];
 let currentCodeFont='consolas';
 let editorName=null, editorSelectionBusy=false;
 let ahkNames={v1:null,v2:null}, ahkSelectionBusy=false;
 let hotkeyView='body', hotkeyViewQueue=Promise.resolve();
 let highlightOutputs=true;
 let preferencesInitialized=false, restoreSession=true, lastSessionProject=null, lastSessionView='home', startupRestored=false;
 try{const stored=localStorage.getItem(PREF_KEY);if(FONT_KEYS.includes(stored))currentCodeFont=stored}catch(_){}

 const $=id=>document.getElementById(id);
 const escapeFocus=dialog=>{dialog.showModal();const field=dialog.querySelector('input:not([type=radio])');if(field)field.focus()};
 function msg(value,error=false){$('status').textContent=value;$('status').style.color=error?'#f5a58b':''}
 function translated(key){return t[key]||F[key]||key}
 F.archive_compression_unsupported='Unsupported archive compression. Use ZIP Stored or DEFLATE.';
 function localizeV1HotkeyError(raw){
   raw=String(raw||'');
   // AHK diagnostics carry interpreter-provided source/line and must remain verbatim.
   if(/^(?:AutoHotkey v1\.1 rejected |AHK v2 syntax rejected |AHK v2 reported a warning |AHK v2 rejected )/i.test(raw))return raw;
   const errors={
  "Complex hotkey requires manual source editing": "hotkey_error_complex",
  "Hotkey block is not uniquely editable": "hotkey_error_ownership",
  "This source scope contains code that requires manual editing": "hotkey_error_scope",
  "Preprocessor directives are not accepted in hotkey edits": "hotkey_error_directive",
  "Continuation sections require manual editing": "hotkey_error_continuation",
  "Block comments require manual editing": "hotkey_error_block_comment",
  "Safe Main insertion marker unavailable; create without #Include and edit Main manually": "hotkey_error_main_slot",
  "Main no longer has its expected safe insertion order": "hotkey_error_main_order",
  "Main has an active context before the insertion marker": "hotkey_error_main_context",
  "That hotkey already exists in this context": "hotkey_error_duplicate",
  "Contextual hotkey already exists": "hotkey_error_duplicate",
  "Duplicate v2 file hotkey": "hotkey_error_duplicate",
  "Duplicate v2 writer-owned hotkey": "hotkey_error_duplicate",
  "Custom-layer hotkey already exists": "hotkey_error_duplicate",
  "Main has no unique safe include insertion marker": "hotkey_error_main_slot",
  "Main insertion order is no longer recognized": "hotkey_error_main_order",
  "Main has an unrecognized scoped context before an include marker": "hotkey_error_main_context",
  "A context already exists for this application": "context_already_exists",
  "A context file with that name already exists": "include_err_exists",
  "The selected application no longer has a visible window": "hotkey_error_app_gone",
  "An operation is already in progress.": "hotkey_error_busy",
  "Invalid context file name": "context_invalid_request",
  "Invalid application selection": "context_invalid_request",
  "Main changed externally; reload the dialog": "hotkey_error_stale",
  "Main already contains that #Include": "include_v2_error_already_included",
  "No source changes to save": "include_v2_error_selection",
  "AHKMAP_FILE_EXISTS_OR_DESTINATION_UNAVAILABLE": "hotkey_error_destination",
  "This combination already has a custom output; remove it before adding the hotkey": "hotkey_error_output_collision",
  "This combination already has a custom output; remove it before changing the hotkey": "hotkey_error_output_collision",
  "Custom output already occupies this key": "hotkey_error_output_collision",
  "Standard output already occupies the hotkey": "hotkey_error_output_collision",
  "Global hotkey overlaps existing source": "hotkey_error_duplicate",
  "Invalid hotkey payload": "hotkey_error_code",
  "Invalid hotkey text": "hotkey_error_code",
  "Expected one static hotkey block": "hotkey_error_code",
  "Unknown project": "hotkey_error_destination",
  "Source is outside the project AHK tree": "hotkey_error_destination",
  "Source file is too large": "include_err_encoding",
  "This Step 03 writer supports edit/delete only": "hotkey_error_request",
  "Invalid source range": "hotkey_error_code",
  "Missing or invalid source checksums": "hotkey_error_stale",
  "Hotkey source file is missing": "hotkey_error_destination",
  "Source changed since Map was generated": "hotkey_error_stale",
  "A known destination context must be selected": "hotkey_error_destination",
  "Missing or invalid source checksum": "hotkey_error_stale",
  "Invalid single-line hotkey description": "hotkey_error_code",
  "Choose an existing project AHK file": "hotkey_error_destination",
  "Unsupported destination folder for a new AHK file": "hotkey_error_destination",
  "Automatic #Include is available only for Hotkeys and Apps; uncheck #Include for this folder": "hotkey_error_destination",
  "Choose a simple .ahk filename using letters, numbers, _ or -": "hotkey_error_request",
  "Invalid include selection": "hotkey_error_request",
  "That AHK filename is already occupied": "include_err_exists",
  "Legacy hotkey parser unavailable": "hotkey_error_code",
  "Compressed payload too large": "include_err_encoding",
  "Compressed payload exceeds permitted size": "hotkey_error_code",
  "Invalid compressed hotkey text": "hotkey_error_code",
  "Code outside the owned hotkey block is forbidden": "hotkey_error_code",
  "Source encoding must be UTF-8": "include_err_encoding",
  "Source ownership could not be verified": "hotkey_error_scope",
  "Cannot verify linked application contexts": "hotkey_error_request",
  "Destination context is ambiguous": "hotkey_error_scope",
  "Context is not writable in this source; refresh the Map": "hotkey_error_scope",
  "Expected exactly one new hotkey": "hotkey_error_code",
  "Insertion changed neighboring hotkey ownership": "hotkey_error_stale",
  "Insertion altered an existing hotkey block": "hotkey_error_scope",
  "Missing or invalid Main source checksum": "hotkey_error_stale",
  "Project Main is missing": "hotkey_error_destination",
  "Main changed since Map was generated; refresh the Map": "hotkey_error_stale",
  "Hotkey label not found": "hotkey_error_code",
  "Invalid v2 hotkey destination": "hotkey_error_destination",
  "Only user Hotkeys/Apps sources are writable": "hotkey_error_code",
  "Unsupported or ambiguous v2 destination context": "hotkey_error_destination",
  "Invalid AHK v2 hotkey editor content": "hotkey_error_code",
  "Use one AHK v2 hotkey block: trigger::{ ... }": "hotkey_error_code",
  "Unsupported v2 hotkey combination": "hotkey_error_code",
  "AHK v2 hotkey body is empty or too long": "hotkey_error_code",
  "Hotkey body cannot contain directives or reserved markers": "hotkey_error_code",
  "Invalid action name": "hotkey_error_code",
  "Action name contains a reserved ownership marker": "hotkey_error_scope",
  "Hotkey metadata limit exceeded": "hotkey_error_code",
  "Invalid number of owned v2 hotkeys": "hotkey_error_code",
  "Invalid readable v2 hotkey ownership header": "hotkey_error_scope",
  "V2 hotkey ownership region was edited manually": "hotkey_error_scope",
  "Noncanonical readable v2 hotkey region": "hotkey_error_code",
  "Unsupported AHK v2 target source": "hotkey_error_request",
  "Mixed source line endings": "include_err_encoding",
  "Ambiguous v2 hotkey ownership markers": "hotkey_error_scope",
  "Writer-owned v2 hotkeys must be a canonical tail": "hotkey_error_code",
  "Readable v2 hotkey roundtrip failed": "hotkey_error_code",
  "Temporary E3 validation file already exists": "include_err_exists",
  "Invalid v2 hotkey request or Main checksum": "hotkey_error_stale",
  "Invalid v2 hotkey include option": "hotkey_error_code",
  "Main changed since the Map preview": "hotkey_error_stale",
  "Unknown v2 conditional layer": "hotkey_error_request",
  "Cannot change the hotkey ownership family": "hotkey_error_scope",
  "V2 hotkey would exceed source-index capacity": "hotkey_error_code",
  "Unindexed source; inspect the v2 project before writing": "hotkey_error_scope",
  "V2 hotkey write exceeds dependency limit": "hotkey_error_code",
  "Invalid v2 user file destination": "hotkey_error_destination",
  "Feature includes are owned by dedicated writers": "hotkey_error_request",
  "Empty v2 Lib cannot be included before functions are defined": "hotkey_error_request",
  "Invalid AHK filename": "hotkey_error_request",
  "Reserved or unsupported AHK filename": "hotkey_error_request",
  "Original Main checksum required": "hotkey_error_stale",
  "Main changed; refresh the Map": "hotkey_error_stale",
  "Unindexed source prevents safe new file creation": "hotkey_error_scope",
  "Too many source dependencies": "hotkey_error_request",
  "Unsupported v2 hotkey trigger": "hotkey_error_code",
  "Selected F13–F24 custom layer is not writer-owned": "hotkey_error_request",
  "Custom F-layer hotkeys require the Global context": "hotkey_error_code",
  "Custom F-layer hotkeys require an owned layer and Global context": "hotkey_error_code",
  "Invalid readable v2 hotkey header": "hotkey_error_code",
  "Unclosed readable v2 hotkey": "hotkey_error_code",
  "Too many readable v2 hotkeys": "hotkey_error_code",
  "V2 hotkey source must be UTF-8": "include_err_encoding",
  "Unrecognized v2 hotkey ownership marker": "hotkey_error_scope",
  "Unsupported v2 hotkey ownership schema": "hotkey_error_scope",
  "Noncanonical v2 hotkey ownership metadata": "hotkey_error_scope",
  "V2 new hotkeys belong to Hotkeys or Apps": "hotkey_error_code",
  "Unexpected source file for v2 new-file write": "hotkey_error_request",
  "V2 original target hash required": "hotkey_error_stale",
  "Exact writer-owned old trigger required": "hotkey_error_code",
  "Old trigger is not valid when creating a hotkey": "hotkey_error_code",
  "Delete does not accept replacement code": "hotkey_error_code",
  "Change the body in the existing conditional scope; create a new combination to change its modifiers": "hotkey_error_request",
  "New-file application context is missing": "hotkey_error_request",
  "V2 hotkey filename already exists or folder is missing": "include_err_exists",
  "Invalid new v2 hotkey filename": "hotkey_error_code",
  "Only Main-linked AHK files are editable": "hotkey_error_request",
  "V2 hotkey destination source changed": "hotkey_error_stale",
  "Only one exact writer-owned v2 hotkey may be changed": "hotkey_error_stale",
  "New file is already linked in Main": "hotkey_error_request",
  "Source already included in Main": "hotkey_error_request",
  "Incomplete v2 description": "hotkey_error_code",
  "Invalid readable v2 body indentation": "hotkey_error_request",
  "Ambiguous readable v2 custom predicate": "hotkey_error_request",
  "Invalid v2 hotkey ownership metadata": "hotkey_error_scope",
  "Selected destination context is not present in file": "hotkey_error_scope",
  "Mixed v2 source line endings; normalize in the external editor": "include_err_encoding",
  "Unclosed comment or continuation in v2 user source": "hotkey_error_request",
  "Cannot infer insertion scope across nested includes; choose a user hotkey file": "hotkey_error_scope",
  "Only supported Hotkeys/Apps AHK v2 user sources can be edited": "hotkey_error_code",
  "AHK source no longer exists": "hotkey_error_destination",
  "Unsupported AHK v2 source size or encoding": "include_err_encoding",
  "Mixed line endings are unsupported": "include_err_encoding",
  "V2 source index is incomplete; refresh and inspect manually": "hotkey_error_request",
  "Invalid AHK v2 source editor request": "hotkey_error_request",
  "Deletion cannot include replacement code": "hotkey_error_code",
  "Main changed since the Map was opened": "hotkey_error_stale",
  "AHK source changed since the Map was opened": "hotkey_error_stale",
  "The hotkey is no longer uniquely indexed": "hotkey_error_code",
  "The selected v2 hotkey block is not safely editable": "hotkey_error_scope",
  "Source block changed during editing": "hotkey_error_stale",
  "Source must be UTF-8": "include_err_encoding",
  "Invalid replacement v2 code": "hotkey_error_code",
  "Use a single static v2 hotkey with unchanged trigger": "hotkey_error_stale",
  "Unknown context project": "hotkey_error_destination",
  "Context chooser requires a ready AHK project": "hotkey_error_destination",
  "Unsafe project root": "hotkey_error_destination",
  "Open-window selection is available on Windows only": "hotkey_error_request",
  "Cannot enumerate visible application windows": "hotkey_error_request",
  "Unsafe Apps directory": "hotkey_error_destination",
  "Reserved source name": "hotkey_error_request",
  "Unsafe Apps source link": "hotkey_error_destination",
  "Too many context sources": "hotkey_error_request",
  "Invalid Main source hash": "hotkey_error_request",
  "Invalid project-relative path": "hotkey_error_destination",
  "Traversal or empty path segment rejected": "hotkey_error_destination",
  "Only AHK scripts, layout JSON and project-local device selection are editable": "hotkey_error_destination",
  "Managed Keymaps runtime is immutable": "hotkey_error_request",
  "Symlinked project files are forbidden": "hotkey_error_destination",
  "Target is not a regular file": "hotkey_error_destination",
  "Project does not exist or is invalid": "hotkey_error_destination",
  "Project symlinks are not supported": "hotkey_error_destination",
  "An interrupted transaction must be recovered before editing": "hotkey_error_recovery",
  "Ambiguous or unsafe recovery journal": "hotkey_error_recovery",
  "Project settings cannot create or delete metadata": "hotkey_error_destination",
  "Project settings cannot modify project identity or engine": "hotkey_error_destination",
  "An explicit staged-project validator is required": "hotkey_error_destination",
  "Invalid write set or missing file hashes": "hotkey_error_request",
  "Invalid project settings write set": "hotkey_error_destination",
  "Case-insensitive duplicate write targets": "hotkey_error_request",
  "Interrupted transaction requires explicit recovery": "hotkey_error_recovery",
  "Invalid read-only source dependencies": "hotkey_error_request",
  "Symlinked project paths are forbidden": "hotkey_error_destination",
  "Unsafe rollback directory": "hotkey_error_destination",
  "Unsafe recovery manifest": "hotkey_error_recovery",
  "Invalid recovery schema": "hotkey_error_recovery",
  "Invalid or damaged recovery journal; no files changed": "hotkey_error_recovery",
  "Invalid dependency checksum": "hotkey_error_stale",
  "Read-only source dependency exceeds size limit": "include_err_encoding",
  "Project dependency changed since the Map opened": "hotkey_error_stale",
  "File content must be bytes, None for deletion, below size limit": "include_err_encoding",
  "Original source exceeds size limit": "include_err_encoding",
  "Source file has changed since it was read": "hotkey_error_stale",
  "Cannot delete a missing project file": "hotkey_error_destination",
  "Duplicate recovery target": "hotkey_error_recovery",
  "Invalid after hash": "hotkey_error_request",
  "Project changed externally after interruption; recovery aborted": "hotkey_error_recovery",
  "Too many read-only source dependencies": "hotkey_error_request",
  "Concurrent external dependency edit detected; no changes applied": "hotkey_error_stale",
  "Concurrent external edit detected; no changes applied": "hotkey_error_stale",
  "Write failed; prior files restored": "hotkey_error_request",
  "Unexpected backup": "hotkey_error_request",
  "Invalid backup reference": "hotkey_error_request",
  "Missing or unsafe backup": "hotkey_error_destination",
  "Backup checksum mismatch": "hotkey_error_recovery",
  "Project dependency changed during staging": "hotkey_error_stale",
  "Deletion target missing from staged project": "hotkey_error_destination",
  "Injected commit failure": "hotkey_error_request",
  "Write failed and rollback requires manual recovery": "hotkey_error_recovery",
  "Project tree contains symbolic links": "hotkey_error_destination",
  "Nonregular source in project": "hotkey_error_destination",
  "Source exceeds size limit": "include_err_encoding",
  "Only registered AHK v1.1 projects can use the v1 writer": "hotkey_error_destination",
  "Staged Main.ahk is missing": "hotkey_error_request",
  "Unsupported AHK source path for validation": "include_err_validator",
  "AutoHotkey v1.1 validation requires Windows": "include_err_validator",
  "A real AutoHotkey v1.1 executable is required": "include_err_validator",
  "Validation wrapper collides with a project file": "include_err_validator",
  "Symbolic links are not allowed": "hotkey_error_request",
  "Original layout contract unavailable": "hotkey_error_request",
  "Staged Main is unreadable": "hotkey_error_request",
  "Dynamic or external #Include requires manual validation": "include_err_validator",
  "Absolute #Include is not permitted in staged validation": "include_err_validator",
  "Out-of-project #Include is forbidden": "hotkey_error_destination",
  "Modified AHK source is missing in validation stage": "include_err_validator",
  "AutoHotkey syntax validation could not finish": "include_err_validator",
  "Staged hardware layout is not valid": "hotkey_error_request"
};
   if(Object.hasOwn(errors,raw))return translated(errors[raw]);
   const code=/^V2D1_([a-z_]+)$/.exec(raw);
   if(code){const key='include_v2_error_'+code[1];if(t[key]||F[key])return translated(key);}
   // Unexpected technical errors remain diagnosable, with localized introduction.
   return raw?translated('hotkey_error_request')+' ('+raw+')':translated('hotkey_error_request');
 }
 function sendMapRuntime(){
   const frame=$('preview-frame');
   if(!previewProject||!frame.contentWindow)return;
   const owned=managedState.state==='running'&&managedState.project_id===previewProject;
   const project=items.find(p=>p.id===previewProject);
   frame.contentWindow.postMessage({app:'AutoHotkeyMap',action:'managed-runtime',visible:owned,
     pending:owned&&managedState.pending_changes===true, pendingLabel:translated('process_manager_tile_pending'), modifiedLabel:projectModifiedText(project?.modified_at||project?.created_at),
     disabled:managedBusy||projectSelectionPending||closed, runtimeDisabled:managedBusy||projectSelectionPending||closed||(!owned&&managedState.state!=='running'&&managedState.unmanaged_candidate===true), label:translated('process_manager_tile_restart'), runtimeLabel:translated(owned?'process_manager_tile_stop':managedState.state==='running'?'process_manager_tile_switch':'process_manager_tile_play'), folderLabel:translated('open_project_folder'), filesLabel:translated('toolbar_ahk_files'), refreshLabel:translated('toolbar_refresh'), exitLabel:translated('exit')},'*');
 }
 function updateManagedPanel(){
   const chosen=items.find(p=>p.id===selected&&p.state==='ready');
   const running=managedState?.state==='running'&&typeof managedState.project_id==='string';
   const unmanaged=!running&&managedState.unmanaged_candidate===true;
   const last=managedState?.last_exit;
   const exitedOutside=!running&&!unmanaged&&last?.reason==='outside_map'&&typeof last.project_name==='string';
   const label=running?translated('process_manager_running').replace('{project}',String(managedState.project_name||'?')):
      unmanaged?translated('process_manager_unmanaged_candidate'):
      exitedOutside?translated('process_manager_exited_outside').replace('{project}',last.project_name):translated('process_manager_stopped');
   const info=$('managed-process-status');if(info)info.textContent=label;
   // A5 unexpected-exit notice used to live in the large manager card.
   // Keep it visible in the existing Home status line after compacting.
   if(exitedOutside){
     const key=String(last.project_id)+':'+String(last.exit_code)+':'+String(last.reason);
     if(key!==lastExternalExitNotice){lastExternalExitNotice=key;msg(label,true);}
   }else lastExternalExitNotice=null;
   const pending=running&&managedState.pending_changes===true;
   const hint=$('managed-process-pending');
   if(hint){hint.hidden=!pending;if(pending)hint.textContent=translated('process_manager_pending');}
   const apply=$('managed-apply');if(apply)apply.disabled=managedBusy||!pending;
   const start=$('managed-start'),stop=$('managed-stop');
   if(start)start.disabled=managedBusy||projectSelectionPending||!chosen||running||unmanaged;
   if(stop)stop.disabled=managedBusy||!running;
   // A running marker belongs to the owned project, regardless of navigation.
   // Update DOM markers without rerendering project cards (which would reset
   // selection handlers, focus and asynchronous project statistics).
   for(const card of $('project-grid').querySelectorAll('.project-card')){
     const active=running&&card.dataset.projectId===managedState.project_id;
     let marker=card.querySelector('.project-running-label');
     if(active){
       if(!marker){marker=document.createElement('span');marker.className='state-label project-running-label';card.append(marker)}
       marker.textContent=translated('process_manager_card_running');
     }else if(marker){marker.remove()}
     card.classList.toggle('running',active);
   }
   for(const tile of $('project-grid').querySelectorAll('.project-tile')){
     const pid=tile.querySelector('.project-card')?.dataset.projectId;
     const ready=items.some(p=>p.id===pid&&p.state==='ready');
     const isOwned=running&&pid===managedState.project_id;
     const controls=tile.querySelector('.project-tile-actions');
     const runtime=controls?.querySelector('.project-tile-runtime');
     const save=controls?.querySelector('.project-tile-save');
     const forget=controls?.querySelector('.project-tile-forget');
     if(forget)forget.disabled=managedBusy||projectSelectionPending||closed||isOwned;
     const unavailable=managedBusy||projectSelectionPending||closed||!ready;
     if(runtime){
       runtime.disabled=unavailable||(!running&&unmanaged&&pid===selected);
       runtime.dataset.action=isOwned?'stop':running?'switch':'start';
       runtime.title=(!running&&unmanaged&&pid===selected)?translated('process_manager_unmanaged_candidate'):translated(isOwned?'process_manager_tile_stop':running?'process_manager_tile_switch':'process_manager_tile_play');
       runtime.setAttribute('aria-label',runtime.title+': '+(items.find(p=>p.id===pid)?.name||pid));
       runtime.innerHTML=isOwned?TILE_ICON_STOP:TILE_ICON_PLAY;
       runtime.classList.toggle('is-stop',isOwned);
     }
     if(save){
       const applicable=isOwned;
       save.hidden=!applicable;  // Manual restart is available even without a pending Map write.
       save.disabled=unavailable||!applicable;
       save.title=translated('process_manager_tile_restart');
       save.setAttribute('aria-label',save.title+': '+(items.find(p=>p.id===pid)?.name||pid));
     }
     const warning=tile.querySelector('.project-pending-label');
     if(warning){
       const show=isOwned&&managedState.pending_changes===true;
       warning.hidden=!show;
       if(show)warning.querySelector('.project-pending-text').textContent=translated('process_manager_tile_pending');
     }
     if(controls)controls.setAttribute('aria-busy',managedBusy?'true':'false');
   }
   sendMapRuntime();
   const locked=running&&selected===managedState.project_id;
   $('project-settings').disabled=projectSelectionPending||startupBusy||managedBusy;
   for(const id of ['delete-project']){
     const element=$(id);if(element)element.disabled=projectSelectionPending||locked;
   }
 }
 async function refreshManagedStatus(){
   if(managedBusy||closed||quitting)return;
   const epoch=managedEpoch;
   try{
     const reply=await fetch('status.json',{cache:'no-store'});
     if(!reply.ok)return;
     const value=await reply.json();
     if(!closed&&!quitting&&!managedBusy&&epoch===managedEpoch&&value.process&&['running','stopped'].includes(value.process.state)){
       managedState=value.process;
       updateManagedPanel();
     }
   }catch(_){} // status polling never changes project selection or navigation
 }
 function localizeManagedError(raw){
   const source=String(raw||'');
   const patterns=[
     [/already running|stop it first/i,'process_error_busy'],
     [/appears to be running outside|external project process/i,'process_error_external'],
     [/selection changed|select the project again/i,'process_error_selection'],
     [/executable|interpreter|AutoHotkey.*not found/i,'process_error_interpreter'],
     [/Windows|only on Windows/i,'process_error_windows'],
     [/preflight|project Main|syntax|matching AutoHotkey|compatibility review/i,'process_error_preflight'],
     [/did not stop|could not stop/i,'process_error_stop']
   ];
   for(const [re,key] of patterns)if(re.test(source))return translated(key);
   return translated('process_manager_error_generic');
 }
 async function tileManagedAction(pid,kind){
   if(managedBusy||projectSelectionPending||closed)return;
   const project=items.find(p=>p.id===pid&&p.state==='ready');
   if(!project)return;
   const running=managedState.state==='running';
   const isOwned=running&&managedState.project_id===pid;
   const action=kind==='restart'?'restart':isOwned?'stop':'switch';
   if(action==='restart'&&!isOwned)return;
   if(action==='switch'&&!running&&managedState.unmanaged_candidate===true&&pid===selected)return;
   const expectedRunningId=running?managedState.project_id:null;
   const expectedRunningPid=running?managedState.pid:null;
   managedBusy=true;managedEpoch++;updateManagedPanel();
   try{
     if(action==='switch'&&running){
       const dialog=$('switch-managed-dialog');
       $('switch-managed-message').textContent=translated('switch_confirm_message').replace(/\{(old|new)\}/g,(_,key)=>key==='old'?String(managedState.project_name||items.find(p=>p.id===expectedRunningId)?.name||expectedRunningId):project.name);
       dialog.returnValue='';
       const confirmed=await new Promise(resolve=>{
         dialog.addEventListener('close',()=>resolve(dialog.returnValue==='confirm'),{once:true});
         dialog.showModal();$('switch-managed-cancel').focus();
       });
       if(!confirmed)return false;
       // Read fresh state after consent; do not silently switch a different Main.
       const response=await fetch('status.json',{cache:'no-store'});
       if(!response.ok)throw Error(translated('switch_confirm_stale'));
       const status=await response.json();
       if(!status.process||!['running','stopped'].includes(status.process.state))throw Error(translated('switch_confirm_stale'));
       managedState=status.process;
       if(closed||managedState.state!=='running'||managedState.project_id!==expectedRunningId||managedState.pid!==expectedRunningPid){
         const notice=translated('switch_confirm_stale');msg(notice,true);
         if(previewProject===pid)$('preview-frame').contentWindow?.postMessage({app:'AutoHotkeyMap',action:'managed-restart-error',message:notice},'*');
         return false;
       }
     }
     const payload=action==='switch'?{id:pid,expected_running_id:expectedRunningId,acknowledged:true}:action==='restart'?{id:pid,expected_pid:managedState.pid,acknowledged:true}:{id:pid,acknowledged:true};
     const result=await post('projects/managed-'+action,payload);
     if(!result.project||!['running','stopped'].includes(result.project.state))throw Error('Unverifiable process manager response');
     managedState=result.project;
     msg(translated(action==='restart'?'process_manager_restarted':action==='stop'?'process_manager_stopped_notice':running?'process_manager_tile_switched':'process_manager_started'));
     if(action==='restart'){invalidateProjectStats();if(!previewProject)render();}
     return true;
   }catch(error){
     // A target spawn may fail AFTER the old Main was stopped. Read truth;
     // never show the old runtime as running based on a stale optimistic state.
     msg(action==='restart'?translated('process_restart_failed')+' — '+String(error.message||''):localizeManagedError(error.message),true);
     await refreshManagedStatusAfterFailure();
     if(previewProject===pid){$('preview-frame').contentWindow?.postMessage({app:'AutoHotkeyMap',action:'managed-restart-error',message:(action==='restart'?translated('process_restart_failed'):localizeManagedError(error.message))+'\n'+String(error.message||'')},'*');}
     return false;
   }finally{managedBusy=false;updateManagedPanel()}
 }
 async function refreshManagedStatusAfterFailure(){
   try{const r=await fetch('status.json',{cache:'no-store'});if(r.ok){const data=await r.json();if(data.process&&['running','stopped'].includes(data.process.state))managedState=data.process;}}
   catch(_){}
 }
 async function changeManaged(action){
   if(managedBusy||projectSelectionPending||closed)return;
   const pid=action==='start'?selected:managedState.project_id;
   if(action==='start'&&managedState.unmanaged_candidate===true)return;
   if(!pid||!items.some(p=>p.id===pid&&p.state==='ready'))return;
   if(action==='start'&&managedState.state==='running')return;
   if(action==='apply'&&!(managedState.state==='running'&&managedState.pending_changes===true))return;
   if(action==='stop'&&managedState.state!=='running')return;
   managedBusy=true;managedEpoch++;updateManagedPanel();
   try{
     const result=await post('projects/managed-'+action,{id:pid,acknowledged:true});
     if(!result.project||!['running','stopped'].includes(result.project.state))throw Error('Unverifiable process manager response');
     managedState=result.project;
     msg(translated(action==='start'?'process_manager_started':action==='apply'?'process_manager_applied':'process_manager_stopped_notice'));
     // An existing selected project remains selected; no implied navigation.
   }catch(error){msg(localizeManagedError(error.message),true)}
   finally{managedBusy=false;updateManagedPanel()}
 }
 function showAhkOriginalDiagnostic(raw){
   const panel=$('include-ahk-diagnostic');
   if(!panel)return;
   panel.hidden=!raw;
   panel.open=false;
   $('include-ahk-diagnostic-text').textContent=raw||'';
 }
 function localizeIncludeError(message){
   const raw=String(message||'');
   showAhkOriginalDiagnostic('');
   // Interpreter errors are not Map error codes. Translate their meaning,
   // preserve precise native source/line details in a collapsed disclosure.
   if(/^AHK v2 syntax rejected the staged Main:|^AHK v2 rejected AHK\//i.test(raw)){
     const location=raw.match(/staged project[\\/](AHK[\\/][^\r\n()]+?\.ahk)\s*\((\d+)\)/i);
     const detail=location ? translated('include_v2_error_location')
        .replace('{file}',location[1].replaceAll('\\','/')).replace('{line}',location[2]) : '';
     let reason='include_v2_error_validation_generic';
     if(/This function declaration conflicts with an existing Func/i.test(raw))reason='include_v2_error_conflicting_function';
     else if(/Missing ["']?\)/i.test(raw))reason='include_v2_error_missing_parenthesis';
     else if(/Duplicate hotkey/i.test(raw))reason='include_v2_error_duplicate_hotkey';
     showAhkOriginalDiagnostic(raw);
     return translated('include_v2_error_validation_failed')+(detail?' '+detail:'')+' '+translated(reason);
   }
   if(/^AHK v2 (?:load-only |syntax )?validation (?:timed out|could not finish)/i.test(raw)){
     showAhkOriginalDiagnostic(raw);
     return translated('include_v2_error_validation_unavailable');
   }
   const code=raw.match(/V2D1_([a-z_]+)/);
   if(code){
     const rendered=translated('include_v2_error_'+code[1]);
     const symbol=code[1]==='function_collision'?raw.match(/V2D1_function_collision:([A-Za-z_][A-Za-z0-9_]*)/):null;
     return symbol?rendered+' ('+symbol[1]+')':rendered;
   }
   // Keep original AHK interpreter diagnostics verbatim: they contain exact
   // source/line/syntax needed for debugging. Translate app-level errors.
   if(/AutoHotkey v1/i.test(raw)&&/rejected|AHK\\/i.test(raw))return raw;
   const rules=[
     [/Uploaded snippet file requires manual editing/i,'include_err_snippet_structure'],
     [/Resource already exists/i,'include_err_resource_exists'],
     [/invalid resource file signature|resource text must/i,'include_err_resource_invalid'],
     [/required project resource is missing/i,'include_err_missing_resource'],
     [/only canonical project Resources paths are supported/i,'include_err_resource_path'],
     [/An AHK file with that name already exists in the destination/i,'include_err_exists'],
     [/Cannot overwrite an existing AHK file/i,'include_err_overwrite'],
     [/Main changed externally|Main source hash|source changed/i,'include_err_changed'],
     [/Mixed Main line endings/i,'include_err_mixed_lines'],
     [/There are no new includes to add/i,'include_err_nothing'],
     [/Only registered AHK v1.1 projects/i,'include_err_v1'],
     [/AutoHotkey syntax validation could not finish/i,'include_err_validator'],
     [/No unique safe include insertion marker|no unique safe include insertion marker|insertion order|insertion marker must end|scoped context before an include|Unexpected include marker/i,'include_err_main'],
     [/library filename must be a function name|define function .*automatic library loading|Lib auto-loading supports/i,'include_err_lib_autoload'],
     [/only standalone function definitions|incomplete or missing function definitions|expected function opening brace|ambiguous library lexical form|unbalanced function body|hotkeys are not supported in explicit libraries/i,'include_err_lib_structure'],
     [/function .* is defined in multiple uploaded libraries/i,'include_err_lib_duplicate'],
     [/required Lib dependency is missing/i,'include_err_missing_lib'],
     [/only #Include %A_ScriptDir%|#IncludeAgain|duplicate library #Include|requires dependency review|Unrecognized existing #Include/i,'include_err_nested'],
     [/unsupported in function libraries|directives require manual library review/i,'include_err_lib_directive'],
     [/#HotIf requires AutoHotkey v2/i,'include_v2_directive'],
     [/invalid encoding|must be UTF-8|binary or oversized|source exceeds|supported size/i,'include_err_encoding'],
     [/Choose between|Select between|Invalid uploaded file|Only simple named|Duplicate selected source|Invalid selected source|Empty or oversized file/i,'include_invalid_files'],
     [/Confirmation is required|confirmation are required|Review and confirmation are required/i,'include_err_confirm'],
     [/The selected Main include cannot be safely disconnected/i,'include_err_unlink'],
     [/not eligible|not permitted|regular AHK source file|too many AHK|inventory exceeds/i,'include_err_unsupported'],
   ];
   for(const [pattern,key] of rules)if(pattern.test(raw)){
     // Preserve the offending file and line when supplied by the backend.
     const location=raw.match(/^([A-Za-z0-9_.\/\-]+(?::\d+)?):\s*/);
     return (location?location[1]+': ':'')+translated(key);
   }
   return raw;
 }
 async function persistPreferences(){
   try{await post('settings/update',{language:$('language').value,code_font:currentCodeFont})}
   catch(error){msg(error.message,true)}
 }
 const warningTimers=new Map();
 function warnInline(id){
   const el=$(id);clearTimeout(warningTimers.get(id));
   el.textContent=translated('name_taken');el.hidden=false;
   warningTimers.set(id,setTimeout(()=>{el.hidden=true;warningTimers.delete(id)},5000));
 }
 function clearWarning(id){const el=$(id);clearTimeout(warningTimers.get(id));warningTimers.delete(id);el.hidden=true;el.textContent=''}
 function physicalName(name){return name.trim().normalize('NFC').replace(/\s+/g,'_').toLocaleLowerCase()}
 function nameOccupied(name,excludeId=null){
   if(!name.trim())return false;
   const folder=physicalName(name), display=name.trim().toLocaleLowerCase();
   return items.some(p=>p.id!==excludeId&&(physicalName(p.folder||'')===folder||(p.state==='ready'&&p.name.toLocaleLowerCase()===display)));
 }
 function checkName(name,id,excludeId=null){if(nameOccupied(name,excludeId)){warnInline(id);return true}clearWarning(id);return false}
 // Creation validation is immediate for registered projects, then verified against
 // the real filesystem by the backend (which remains authoritative on submission).
 let createNameRequest=0, createNameTimer=0, creatingProject=false;
 function refreshCreateAvailability(){
   const name=$('project-name').value.trim(), button=$('create-project-submit');
   const ticket=++createNameRequest;
   clearTimeout(createNameTimer);
   const locallyTaken=!!name&&nameOccupied(name);
   button.disabled=creatingProject||!name||locallyTaken;
   if(locallyTaken){warnInline('project-name-warning');return}
   clearWarning('project-name-warning');
   if(!name||creatingProject)return;
   createNameTimer=setTimeout(async()=>{
     try{
       const data=await post('projects/check-name',{name});
       if(ticket!==createNameRequest||$('project-name').value.trim()!==name)return;
       if(!data.available){button.disabled=true;if(data.reason==='taken')warnInline('project-name-warning')}
       else {button.disabled=false;clearWarning('project-name-warning')}
     }catch(_){ /* Submission is still protected by server-side uniqueness checks. */ }
   },120);
 }
 let archiveTicket=0, archiveName='', archiveChecking=false, archiveValid=false, archiveImporting=false, archiveError='', archiveRejectedName='';
 function updateArchiveAvailability(){
   const field=$('archive-name'), override=field.value.trim();
   field.placeholder=archiveName||translated('name_placeholder');
   const effective=override||archiveName;
   const taken=!!effective&&(nameOccupied(effective)||physicalName(effective)===archiveRejectedName);
   if(archiveError){$('archive-warning').textContent=archiveError;$('archive-warning').hidden=false;}
   else if(taken){clearWarning('archive-warning');$('archive-warning').textContent=translated('name_taken');$('archive-warning').hidden=false;}else clearWarning('archive-warning');
   $('archive-submit').disabled=archiveChecking||archiveImporting||!archiveValid||taken||(field.required&&!override);
 }
 function resetArchive(){
   archiveTicket++;archiveName='';archiveChecking=false;archiveValid=false;archiveError='';archiveRejectedName='';
   $('archive-file').value='';$('archive-name').value='';setArchiveNameMode(false);
 }
 function setArchiveNameMode(required){
   const field=$('archive-name'), label=$('archive-name-label'), help=$('archive-name-help');
   field.required=required;
   label.dataset.i18n=required?'import_new_name':'import_optional_name';
   help.dataset.i18n=required?'import_new_name_help':'import_optional_name_help';
   label.textContent=translated(label.dataset.i18n);
   help.textContent=translated(help.dataset.i18n);
   updateArchiveAvailability();
 }
 Object.assign(F,{"ui.general_settings": "General settings", "ui.static.8bfe8ec988": "Interface language", "ui.static.661ea6edc2": "Code font", "ui.static.a3be8a9af8": "Close", "ui.static.a9de6307cf": "Restore defaults", "ui.settings.default_consolas": "Default (Consolas)", "ui.editor.label": "Default code editor", "ui.editor.browse": "Browse…", "ui.editor.reset": "Default", "ui.editor.default": "Notepad (default)", "ui.editor.choosing": "Opening Windows file picker…", "ui.editor.cancelled": "Selection cancelled.", "ui.editor.saved": "Editor preference saved.", "ui.ahk.v1": "AutoHotkey interpreter v1.1", "ui.ahk.v2": "AutoHotkey interpreter v2.0", "ui.ahk.auto": "Automatic", "ui.ahk.detect": "Automatic detection", "ui.ahk.saved": "Interpreter preference saved.", "ui.editor.error_type": "Choose a text editor executable, not an AHK interpreter or system program.", "ui.editor.error_missing": "The selected editor executable does not exist.", "ui.editor.error_unsafe": "The editor path cannot contain symbolic links or junctions.", "ui.editor.error_picker": "Could not open the Windows editor picker; settings unchanged.", "ui.ahk.error_family": "The selected executable is not verified AutoHotkey {family}.", "ui.ahk.error_missing": "The selected AutoHotkey executable was not found.", "ui.ahk.error_identity": "Unable to verify the AutoHotkey executable version.", "ui.ahk.error_unsafe": "Choose a direct local AutoHotkey executable path (no symbolic links).", "ui.ahk.error_picker": "Could not complete interpreter selection; settings unchanged."});
 Object.assign(F,{"closed_status": "SESSION ENDED", "closed_title": "AutoHotkey Map is closed", "closed_detail": "The application has stopped successfully.\nAll AHK processes managed by this session have been terminated.", "closed_note": "You can safely close this browser tab. See you next time!"});
 const HOME_FONT_NAMES={consolas:'Consolas',courier:'Courier New',lucida:'Lucida Console',cascadia:'Cascadia Mono',liberation:'Liberation Mono','source-code-pro':'Source Code Pro'};
 let homeSettingsBusy=false,homeSettingsNoticeTimer;
 // Same optional font availability test as the Map (no permission request).
 function homeFontIsProbablyInstalled(name){
   try{const ctx=document.createElement('canvas').getContext('2d');if(!ctx)return false;let differences=0;
     for(const sample of ['WWWWWW iiiiii mmmmmm 1234567890','M.W@ iIl1% € Ñø'])for(const fallback of ['monospace','sans-serif','serif']){
       ctx.font='17px '+fallback;const standard=ctx.measureText(sample).width;
       ctx.font='17px "'+name+'",'+fallback;if(Math.abs(ctx.measureText(sample).width-standard)>0.2)differences++;
     }return differences>=2;
   }catch(_){return false}
 }
 function renderHomeSettings(){
   $('home-settings').title=translated('ui.general_settings');
   const lang=$('home-settings-language');
   if(!lang.options.length){const options=Array.from($('language').options,o=>[o.value,o.value==='pt-BR'?'Português (Brasil)':o.textContent]);options.sort((a,b)=>a[1].localeCompare(b[1],'en',{sensitivity:'base'}));lang.replaceChildren(...options.map(([code,name])=>new Option(name+' ('+code+')',code)));}
   lang.value=$('language').value;
   const font=$('home-settings-font');
   const fonts=FONT_KEYS.filter(key=>!['cascadia','liberation'].includes(key)||key===currentCodeFont||homeFontIsProbablyInstalled(HOME_FONT_NAMES[key]));
   fonts.sort((a,b)=>HOME_FONT_NAMES[a].localeCompare(HOME_FONT_NAMES[b],'en',{sensitivity:'base'}));
   font.replaceChildren(...fonts.map(key=>new Option(HOME_FONT_NAMES[key],key)));font.value=currentCodeFont;
   $('home-settings-preview').style.fontFamily=currentCodeFont==='consolas'?'Consolas,"Lucida Console","Courier New",monospace':currentCodeFont==='courier'?'"Courier New",monospace':'"'+HOME_FONT_NAMES[currentCodeFont]+'",Consolas,monospace';
   for(const [kind,name] of Object.entries({editor:editorName,v1:ahkNames.v1,v2:ahkNames.v2})){
     const node=$('home-settings-'+kind);node.value=name||translated(kind==='editor'?'ui.editor.default':'ui.ahk.detect');node.title=node.value;
   }
   $('home-settings-restore').checked=restoreSession;
   $('home-settings-auto-restart').checked=autoRestartMain;
   $('home-settings-highlight-outputs').checked=highlightOutputs;
   const dialog=$('home-settings-dialog');
   if(dialog.open){dialog.style.removeProperty('--home-reset-width');const width=Math.ceil(Math.max(...Array.from(dialog.querySelectorAll('[data-op="reset"]'),b=>b.getBoundingClientRect().width)));if(width>0)dialog.style.setProperty('--home-reset-width',width+'px');}
 }
 function homeSettingsNotice(message='',error=false,success=false){const node=$('home-settings-notice');clearTimeout(homeSettingsNoticeTimer);node.textContent=message;node.hidden=!message;node.className='settingsNotice'+(error?' notice-error':success?' notice-success':' notice-info');}
 function expireHomeSettingsNotice(){clearTimeout(homeSettingsNoticeTimer);if(!$('home-settings-notice').hidden)homeSettingsNoticeTimer=setTimeout(()=>homeSettingsNotice(),5000);}
 async function runHomeSettings(task){
   if(homeSettingsBusy||closed)return;
   homeSettingsBusy=true;
   const dialog=$('home-settings-dialog'),controls=Array.from(dialog.querySelectorAll('button,input,select'));
   dialog.setAttribute('aria-busy','true');controls.forEach(c=>c.disabled=true);homeSettingsNotice();
   try{await task()}catch(error){homeSettingsNotice(String(error.message||error),true)}
   finally{homeSettingsBusy=false;dialog.removeAttribute('aria-busy');controls.forEach(c=>c.disabled=false);renderHomeSettings();sendMapPreferences();expireHomeSettingsNotice();}
 }
 async function saveHomeGeneral(lang,font){
   // Update the same global preferences as Map; commit UI only after ACK.
   await post('settings/update',{language:lang,code_font:font});currentCodeFont=font;
   try{localStorage.setItem(PREF_KEY,font)}catch(_){}
   if(lang!==$('language').value)await language(lang);
 }
 function localPickerError(error,kind){
   const raw=String(error.message||error),editor=kind==='editor';
   const rules=editor?[[/Choose a text editor executable|Invalid source editor executable/i,'ui.editor.error_type'],[/Selected source editor executable is missing/i,'ui.editor.error_missing'],[/symlink or junction/i,'ui.editor.error_unsafe'],[/Windows.*picker failed|selection timed out|file picker is not available|selection is available only on Windows/i,'ui.editor.error_picker']]:[[/Selected executable is not verified AutoHotkey/i,'ui.ahk.error_family'],[/AutoHotkey executable was not found/i,'ui.ahk.error_missing'],[/version metadata missing|invalid version resource|invalid signature|Cannot verify AutoHotkey executable/i,'ui.ahk.error_identity'],[/symlink or junction|local absolute AutoHotkey/i,'ui.ahk.error_unsafe'],[/Windows.*picker|selection timed out|picker is available only on Windows/i,'ui.ahk.error_picker']];
   for(const [pattern,key] of rules)if(pattern.test(raw))return translated(key).replace('{family}',kind==='v1'?'v1.1':'v2');
   return raw;
 }
 function bindHomeSettings(){
   const dialog=$('home-settings-dialog');
   $('home-settings').addEventListener('click',()=>{if(closed||homeSettingsBusy||editorSelectionBusy||ahkSelectionBusy||!preferencesInitialized||document.querySelector('dialog[open]'))return;homeSettingsNotice();dialog.showModal();renderHomeSettings();$('home-settings-language').focus();});
   dialog.querySelectorAll('[data-home-settings-close]').forEach(b=>b.addEventListener('click',()=>{if(!homeSettingsBusy)dialog.close()}));
   dialog.addEventListener('cancel',event=>{if(homeSettingsBusy)event.preventDefault()});
   dialog.addEventListener('click',event=>{if(homeSettingsBusy){event.preventDefault();event.stopImmediatePropagation()}},true);
   dialog.addEventListener('close',()=>{homeSettingsNotice();$('home-settings').focus()});
   $('home-settings-language').addEventListener('change',()=>{const lang=$('home-settings-language').value;void runHomeSettings(()=>saveHomeGeneral(lang,currentCodeFont))});
   $('home-settings-font').addEventListener('change',()=>{const font=$('home-settings-font').value;void runHomeSettings(()=>saveHomeGeneral($('language').value,font))});
   $('home-settings-reset').addEventListener('click',()=>void runHomeSettings(()=>saveHomeGeneral('en-US','consolas')));
   $('home-settings-restore').addEventListener('change',()=>{const value=$('home-settings-restore').checked;void runHomeSettings(()=>queueSessionUpdate({restore_session:value}))});
   $('home-settings-highlight-outputs').addEventListener('change',()=>{const enabled=$('home-settings-highlight-outputs').checked;void runHomeSettings(async()=>{const r=await post('settings/highlight-outputs',{enabled});highlightOutputs=r.project.highlight_outputs!==false;})});
   $('home-settings-auto-restart').addEventListener('change',()=>{const value=$('home-settings-auto-restart').checked;void runHomeSettings(async()=>{const result=await post('settings/auto-restart',{enabled:value});autoRestartMain=result.project.auto_restart_main===true;})});
   dialog.querySelectorAll('[data-picker]').forEach(b=>b.addEventListener('click',()=>{const kind=b.dataset.picker,op=b.dataset.op,editor=kind==='editor';if(editorSelectionBusy||ahkSelectionBusy)return;void runHomeSettings(async()=>{
     if(editor)editorSelectionBusy=true;else ahkSelectionBusy=true;
     try{
       if(op==='choose')homeSettingsNotice(translated('ui.editor.choosing'));
       const result=await post('settings/'+(editor?'editor':'ahk')+'-'+op,editor?{}:{family:kind});
       if(result.project.cancelled===true){homeSettingsNotice(translated('ui.editor.cancelled'));return;}
       if(editor)editorName=result.project.editor_name||null;else ahkNames[kind]=result.project.name||null;
       homeSettingsNotice(translated(editor?'ui.editor.saved':'ui.ahk.saved'),false,true);
     }catch(error){homeSettingsNotice(localPickerError(error,kind),true)}finally{if(editor)editorSelectionBusy=false;else ahkSelectionBusy=false;}
   })}));
 }
 function updatePickerStatus(){const n=includeUploads.length;$('include-file-status').textContent=n===0?translated('include_files_none'):n===1?translated('include_files_one'):translated('include_files_many').replace('{count}',String(n))}
 function apply(){updatePickerStatus();invalidateProjectStats();document.querySelectorAll('[data-i18n]').forEach(el=>{const key=el.dataset.i18n;el.textContent=translated(key)});document.querySelectorAll('[data-i18n-aria]').forEach(el=>el.setAttribute('aria-label',translated(el.dataset.i18nAria)));$('exit').title=translated('exit');renderHomeSettings();$('project-name').placeholder=translated('name_placeholder');$('snapshot-label').placeholder=translated('snapshot_placeholder');updateArchiveAvailability(); document.querySelectorAll('.lead span').forEach(el=>{el.style.fontSize='';});fitLead();render();if(deletingName!==null)updateDeleteLabel();refreshCreateAvailability()}
 function fitLead(){const parent=$('welcome-description');if(!parent)return;const lines=parent.querySelectorAll('span');let font=parseFloat(getComputedStyle(parent).fontSize);const width=parent.clientWidth;for(const l of lines){l.style.fontSize=font+'px'};for(let i=0;i<12;i++){if([...lines].every(l=>l.scrollWidth <= width+1))break;font=Math.max(9,font-.5);for(const l of lines)l.style.fontSize=font+'px'}}
 async function language(code){if(closed||quitting)return;if(!LANGS.includes(code))code='en-US';let next=F;try{const r=await fetch(`locales/${code}.json`,{cache:'no-store'});if(r.ok)next={...F,...await r.json()}}catch(_){}if(closed||quitting)return;t=next;document.documentElement.lang=code;$('language').value=code;try{localStorage.setItem('ahkmap.shell.language',code)}catch(_){}apply()}
 async function refresh(){if(closed||quitting)return;try{const r=await fetch('status.json',{cache:'no-store'});if(!r.ok)throw Error(`HTTP ${r.status}`);const data=await r.json();if(closed||quitting)return;$('version').textContent=`v${data.version}`;
   if(!preferencesInitialized){
     preferencesInitialized=true;
     hotkeyView=data.hotkey_view==='source'?'source':'body';
     const pref=data.settings;
     if(pref&&LANGS.includes(pref.language)&&FONT_KEYS.includes(pref.code_font)){
       currentCodeFont=pref.code_font;
       editorName=typeof pref.editor_name==='string'?pref.editor_name:null;
       ahkNames={v1:typeof pref.ahk_v1_name==='string'?pref.ahk_v1_name:null,
                 v2:typeof pref.ahk_v2_name==='string'?pref.ahk_v2_name:null};
       restoreSession=pref.restore_session===true;
       autoRestartMain=pref.auto_restart_main===true;
       highlightOutputs=pref.highlight_outputs!==false;
       lastSessionProject=typeof pref.last_project_id==='string'?pref.last_project_id:null;
       lastSessionView=pref.last_view==='project'?'project':'home';
       if(pref.language!==$('language').value)await language(pref.language);
     }else if(!pref){await persistPreferences()}
   }if(closed||quitting)return;$('home-settings').disabled=false;renderHomeSettings();if(data.windows_startup){startupProject=typeof data.windows_startup.project_id==='string'?data.windows_startup.project_id:null;}else{startupProject=null;}if(data.process&&['running','stopped'].includes(data.process.state))managedState=data.process;if(data.registry_error){msg(data.registry_error,true);items=[];selected=null}else{items=data.projects||[];selected=items.some(p=>p.id===data.selected&&p.state==='ready')?data.selected:(items.find(p=>p.state==='ready')?.id||null); if(!closed)msg(translated('status_ready'))}render();refreshCreateAvailability();
   if(!startupRestored){
     startupRestored=true;
     if(restoreSession&&lastSessionView==='project'&&lastSessionProject && items.some(p=>p.id===lastSessionProject&&p.state==='ready'&&(p.family==='v1'||p.family==='v2'))){
       selected=lastSessionProject;
       render();
       openMap(false);
     }
   }
 }catch(e){msg(e.message,true)}}
 // Read-only legacy-parser statistics for the selected v1 project.
 // Show stable tiles immediately, then animate only a verified parser result.
 const statDefs=[['hotkeys','stat_hotkeys'],['keymap_outputs','stat_keymaps'],['snippets','stat_snippets'],['files','stat_files'],['exact_duplicates','stat_duplicates']];
 let statsFor=null, statsGeneration=0, v2IndexFor=null;
 function invalidateProjectStats(){statsFor=null;v2IndexFor=null;++statsGeneration}
 // One five-tile visual contract for both project families.
 // The v2 backend supplies only grounded static values; unsupported forms
 // remain explicitly reported in the separate diagnostic disclosure.
 function showV2Skeleton(){
   showStatsSkeleton();
   $('v2-diagnostics-details').hidden=true;
   $('v2-diagnostics-list').replaceChildren();
 }
 async function updateV2Index(id,generation,prefetched=null){
   try{
     const result=prefetched||await post('projects/analyze',{id});
     if(generation!==statsGeneration||selected!==id||$('v2-source-index').hidden)return;
     const report=result.project;
     const summary=report.project;
     if(summary?.family!=='v2'||statDefs.some(([key])=>!(key==='keymap_outputs'&&summary[key]===null)&&(!Number.isSafeInteger(summary[key])||summary[key]<0)))throw Error('Invalid AHK v2 source index');
     const grid=$('project-stats');grid.setAttribute('aria-busy','false');
     const numbers=grid.querySelectorAll('.project-stat b');
     statDefs.forEach(([key,label],i)=>{if(summary[key]===null){numbers[i].textContent='—';numbers[i].title=translated('stat_not_supported_v2');numbers[i].setAttribute('aria-label',`${translated(label)}: ${translated('stat_not_supported_v2')}`)}else{numbers[i].title='';numbers[i].setAttribute('aria-label',`${summary[key]} ${translated(label)}`);animateStat(numbers[i],summary[key],id,generation)}});
     const diagnostics=$('v2-diagnostics-list');diagnostics.replaceChildren();
     for(const issue of report.diagnostics||[]){
       const row=document.createElement('div');row.className='binding';
       const reason=document.createElement('strong');reason.textContent=translated('v2_diag_'+issue.kind);
       const source=document.createElement('small');source.textContent=issue.file+':'+issue.line;
       row.append(reason,source);diagnostics.append(row);
     }
     if(report.diagnostics_truncated){
       const note=document.createElement('small');note.textContent=translated('v2_diag_truncated');diagnostics.append(note);
     }
     $('v2-diagnostics-details').hidden=!diagnostics.childElementCount;
   }catch(error){
     if(generation===statsGeneration&&selected===id){
       $('project-stats').setAttribute('aria-busy','false');
       $('project-stats').querySelectorAll('b').forEach(el=>el.textContent='—');
       $('project-stats').title=translated('stat_unavailable');
       $('v2-diagnostics-details').hidden=true;
     }
   }
 }

 function showStatsSkeleton(){
   const grid=$('project-stats');grid.replaceChildren();
   for(const [,label] of statDefs){
     const cell=document.createElement('div');cell.className='project-stat';
     const number=document.createElement('b');number.textContent='—';number.dataset.stat='';
     const caption=document.createElement('span');caption.textContent=translated(label);
     cell.append(number,caption);grid.append(cell);
   }
   grid.setAttribute('aria-busy','true');
 }
 function animateStat(number,target,id,generation){
   const valid=()=>generation===statsGeneration&&selected===id&&(!$('project-stats').hidden)&&number.isConnected;
   if(!valid())return;
   if(target===0||window.matchMedia?.('(prefers-reduced-motion: reduce)').matches){number.textContent=String(target);return}
   const start=performance.now();const duration=510;
   function frame(now){
     if(!valid())return;
     const progress=Math.min(1,(now-start)/duration);
     number.textContent=String(Math.round(target*(1-Math.pow(1-progress,3))));
     if(progress<1)requestAnimationFrame(frame);
     else number.textContent=String(target);
   }
   number.textContent='0';requestAnimationFrame(frame);
 }
 async function updateProjectStats(id,generation,prefetched=null){
   try{
     const response=prefetched||await post('projects/analyze',{id});
     const summary=response.project;
     if(generation!==statsGeneration||selected!==id||$('project-stats').hidden)return;
     if(summary.family!=='v1'||statDefs.some(([key])=>!Number.isSafeInteger(summary[key])||summary[key]<0))throw Error('Invalid parser statistics');
     const numbers=$('project-stats').querySelectorAll('.project-stat b');
     if(numbers.length!==statDefs.length)return;
     $('project-stats').setAttribute('aria-busy','false');
     statDefs.forEach(([key],index)=>{
       numbers[index].setAttribute('aria-label',`${summary[key]} ${translated(statDefs[index][1])}`);
       animateStat(numbers[index],summary[key],id,generation);
     });
   }catch(error){
     if(generation===statsGeneration&&selected===id){
       const grid=$('project-stats');grid.setAttribute('aria-busy','false');
       grid.querySelectorAll('.project-stat b').forEach(number=>{number.textContent='—';number.setAttribute('aria-label',translated('stat_unavailable'))});
       grid.title=translated('stat_unavailable');
     }
   }
 }
 function projectModifiedText(value){
   const d=new Date(value||'');if(!Number.isFinite(d.getTime()))return translated('project_last_modified')+' · —';
   const z=n=>String(n).padStart(2,'0');
   return `${translated('project_last_modified')} · ${z(d.getDate())}/${z(d.getMonth()+1)}/${d.getFullYear()} ${z(d.getHours())}:${z(d.getMinutes())}:${z(d.getSeconds())}`;
 }
 function render(){const has=items.length>0;$('welcome').hidden=has;$('starter-actions').hidden=has;$('projects-view').hidden=!has;const grid=$('project-grid');grid.replaceChildren();const chosen=items.find(p=>p.id===selected&&p.state==='ready');for(const p of items){const button=document.createElement('button');button.type='button';button.className='project-card'+(p.id===selected&&p.state==='ready'?' selected':'')+(p.state!=='ready'?' error':'');button.dataset.projectId=p.id; const title=document.createElement('strong');title.textContent=p.name;const familyTag=document.createElement('span');familyTag.className='ahk-family-badge';familyTag.textContent=p.family==='v1'?'AHK v1.1':p.family==='v2'?'AHK v2.0':'AHK ?';const cardTitle=document.createElement('div');cardTitle.className='project-card-title';title.title=p.name;cardTitle.append(title,familyTag);button.append(cardTitle);const modified=document.createElement('small');modified.className='project-modified-label';modified.textContent=projectModifiedText(p.modified_at||p.created_at);button.append(modified);if(p.id===startupProject){const startupTag=document.createElement('span');startupTag.className='project-startup-label';startupTag.textContent=translated('windows_startup_badge');button.append(startupTag);button.classList.add('startup-selected')}if(p.state!=='ready'){const sub=document.createElement('small');sub.textContent=translated('state_'+p.state);button.append(sub)}button.disabled=projectSelectionPending||p.state!=='ready';
 const tile=document.createElement('div');tile.className='project-tile';
 tile.append(button);
 const warning=document.createElement('span');warning.className='project-pending-label';warning.hidden=true;warning.setAttribute('role','status');
 warning.innerHTML=TILE_ICON_WARNING+'<span class="project-pending-text"></span>';
 const footer=document.createElement('div');footer.className='project-tile-footer';
 footer.append(warning);
 const controls=document.createElement('div');controls.className='project-tile-actions';controls.setAttribute('role','group');
 const runtimeButton=document.createElement('button');runtimeButton.type='button';runtimeButton.className='project-tile-runtime';
 runtimeButton.addEventListener('click',()=>{void tileManagedAction(p.id,'runtime')});
 const saveButton=document.createElement('button');saveButton.type='button';saveButton.className='project-tile-save';
 saveButton.innerHTML=TILE_ICON_SAVE;saveButton.hidden=true;saveButton.addEventListener('click',()=>{void tileManagedAction(p.id,'restart')});
 if(p.state==='ready')controls.append(saveButton,runtimeButton);
 else {const forget=document.createElement('button');forget.type='button';forget.className='project-tile-forget';forget.title=translated('forget_project');forget.setAttribute('aria-label',forget.title+': '+p.name);forget.innerHTML='<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 10v7M14 10v7"/></svg>';forget.disabled=projectSelectionPending;forget.addEventListener('click',()=>openDelete(p,true));controls.append(forget)}
 footer.append(controls);tile.append(footer);
 button.addEventListener('click',async()=>{
   if(projectSelectionPending||p.id===selected)return; // same card: no I/O and no counter animation
   if(p.state!=='ready'){msg(translated('state_'+p.state),true);return}
   const prior=selected, epoch=++pendingSelectionEpoch;
   selected=p.id;projectSelectionPending=true;verifiedSelectionAnalysis=null;
   invalidateProjectStats();render(); // immediate highlight; NO project action is usable
   try{
     const ack=await post('projects/select',{id:p.id});
     if(ack.project?.id!==p.id||ack.project?.family!==p.family)throw Error('Unverifiable selection ACK');
     // A projects/select ACK only confirms the selected project. Its AHK source
     // analysis can still be running: continue holding EVERY project action
     // until that read has finished and its family is verified.
     const analysis=await post('projects/analyze',{id:p.id});
     const summary=p.family==='v2'?analysis.project?.project:analysis.project;
     if(summary?.family!==p.family)throw Error('Unverifiable project analysis');
     if(epoch!==pendingSelectionEpoch)return;
     verifiedSelectionAnalysis={id:p.id, response:analysis};
     projectSelectionPending=false;
     msg(translated('selected'));render();
   }catch(e){
     if(epoch!==pendingSelectionEpoch)return;
     // ACK uncertain: read authoritative registry. If the analysis failed,
     // we NEVER release project actions. F5 is needed to re-read safely.
     let confirmedId=null;
     try{
       const reply=await fetch('status.json',{cache:'no-store'});
       if(!reply.ok)throw Error('status unavailable');
       const status=await reply.json();
       if(status.registry_error||!items.some(x=>x.id===status.selected&&x.state==='ready'))throw Error('unverifiable registry');
       confirmedId=status.selected;
     }catch(_){}
     selected=confirmedId||prior;
     projectSelectionPending=true;verifiedSelectionAnalysis=null;
     invalidateProjectStats();render();
     msg(e.message+' — '+translated('action_failed')+' (F5)',true);
   }
 });grid.append(tile)}$('project-detail').hidden=!chosen;if(chosen){$('detail-title').replaceChildren(document.createTextNode(chosen.name),(()=>{const badge=document.createElement('span');badge.className='ahk-family-badge';badge.textContent=chosen.family==='v1'?'AHK v1.1':'AHK v2.0';return badge})());$('detail-meta').textContent=`data/projects/${chosen.folder}`;$('project-settings').title=translated('project_settings_title');$('project-settings').disabled=projectSelectionPending||startupBusy;$('export-project').href=`export/${encodeURIComponent(chosen.id)}`;$('export-project').setAttribute('download',chosen.folder+'.ahkproj');$('preview-project').hidden=false;$('manage-includes').hidden=false;$('preview-project').disabled=projectSelectionPending;$('preview-project').title='';
 for(const action of ['manage-includes','open-project-folder','project-settings','export-project','open-snapshots','delete-project']){const el=$(action);if(el){el.setAttribute('aria-disabled',String(projectSelectionPending));if('disabled' in el)el.disabled=projectSelectionPending;else el.style.pointerEvents=projectSelectionPending?'none':''}}
$('project-stats').hidden=false;$('v2-source-index').hidden=chosen.family!=='v2';
if(projectSelectionPending){
  $('project-stats').title='';showStatsSkeleton();$('v2-diagnostics-details').hidden=true;
 }else if(chosen.family==='v1' && statsFor!==chosen.id){
  statsFor=chosen.id;const generation=++statsGeneration;
  $('project-stats').title='';showStatsSkeleton();
  const warm=verifiedSelectionAnalysis?.id===chosen.id?verifiedSelectionAnalysis.response:null;
  verifiedSelectionAnalysis=null;void updateProjectStats(chosen.id,generation,warm);
}else if(chosen.family==='v2' && v2IndexFor!==chosen.id){
  v2IndexFor=chosen.id;const generation=++statsGeneration;
  $('project-stats').title='';showV2Skeleton();{const warm=verifiedSelectionAnalysis?.id===chosen.id?verifiedSelectionAnalysis.response:null;verifiedSelectionAnalysis=null;void updateV2Index(chosen.id,generation,warm);}
}if(previewProject!==chosen.id){leaveMap()}}else{$('v2-source-index').hidden=true;invalidateProjectStats();leaveMap()}updateManagedPanel()}
 async function post(path,data,binary=false,extraHeaders={}){const r=await fetch(path,{method:'POST',headers:{'X-AHKMap-Control':'close','Content-Type':binary?'application/octet-stream':'application/json',...extraHeaders},body:binary?data:JSON.stringify(data)});const res=await r.json();if(!r.ok){const error=Error(res.error==='Unsupported archive compression; use ZIP Stored or DEFLATE'?translated('archive_compression_unsupported'):(res.error||translated('action_failed')));error.httpStatus=r.status;throw error;}if(res.activity){const p=items.find(p=>p.id===res.activity.id);if(p){p.modified_at=res.activity.modified_at;const card=[...$('project-grid').querySelectorAll('.project-card')].find(c=>c.dataset.projectId===p.id);const label=card?.querySelector('.project-modified-label');if(label)label.textContent=projectModifiedText(p.modified_at);if(previewProject===p.id)sendMapRuntime();}}
 if(res.activity_error)console.warn('Project change committed; activity metadata could not be saved');
 if(res.apply){
   if(res.process&&['running','stopped'].includes(res.process.state)){managedEpoch++;managedState=res.process;}
   updateManagedPanel();
   const note=res.apply.state==='restarted'?'process_manager_auto_applied':res.apply.state==='failed'?'process_manager_apply_failed':'process_manager_save_pending';
   // Display after the request resolves; the successful writer ACK remains valid.
   queueMicrotask(()=>msg(translated(note),res.apply.state==='failed'));
 }return res}
 let snapshotTarget=null,snapshotBusy=false,snapshotGeneration=0,snapshotRestore=null,snapshotDelete=null,snapshotConfirmMode=null;
 let snapshotRenameLabel=null;
 let snapshotPreviewItems=[],snapshotActiveFilters=new Set(),snapshotOpenId=null;
 const RESTORE_BACKUP_MARKER='__AHKMAP_BACKUP_PRE_RESTORE__';
 // Store timestamps stay canonical UTC; presentation uses the PC/browser's own
 // timezone (including DST) and an explicit local numeric ISO offset.
 function snapshotLocalISO(value){
   const date=new Date(String(value||''));
   if(!Number.isFinite(date.getTime()))return String(value||'');
   const z=n=>String(n).padStart(2,'0');
   const offset=-date.getTimezoneOffset(),sign=offset>=0?'+':'-';
   return `${date.getFullYear()}-${z(date.getMonth()+1)}-${z(date.getDate())}T${z(date.getHours())}:${z(date.getMinutes())}:${z(date.getSeconds())}${sign}${z(Math.floor(Math.abs(offset)/60))}:${z(Math.abs(offset)%60)}`;
 }
 function snapshotName(entry){
   const local=snapshotLocalISO(entry.created_at),match=local.match(/^(\d{4}-\d{2}-\d{2})T(\d{2}):(\d{2})/);
   const defaultName=match?match[1]+'_'+match[2]+':'+match[3]:local||entry.id;
   if(entry.label===RESTORE_BACKUP_MARKER||entry.label==='Pre-ripristino automatico')
     return defaultName+'_BAK';
   return entry.label||defaultName;
 }
 function snapshotDiffIcon(key){
   const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');
   svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('aria-hidden','true');
   const paths={added:['circle','M12 8v8','M8 12h8'],modified:['M12 20h9','M16.5 3.5a2.12 2.12 0 0 1 3 3L9 17l-4 1 1-4z'],removed:['circle','M8 12h8'],unchanged:['circle','m8 12 3 3 5-6']};
   for(const shape of paths[key]){
     const node=document.createElementNS('http://www.w3.org/2000/svg',shape==='circle'?'circle':'path');
     if(shape==='circle'){node.setAttribute('cx','12');node.setAttribute('cy','12');node.setAttribute('r','9')}
     else node.setAttribute('d',shape);
     svg.append(node);
   }
   return svg;
 }
 function renderSnapshotDiffRows(){
   const rows=$('snapshot-diff-list');rows.replaceChildren();
   const active=snapshotActiveFilters;
   // Without active filters, preserve A2's diff-only display. Selecting
   // Unchanged explicitly reveals the separate read-only inventory.
   const visible=snapshotPreviewItems.filter(item=>active.size?active.has(item.change):item.change!=='unchanged');
   for(const item of visible){
     const row=document.createElement('div');row.className='snapshot-diff-row';
     const type=document.createElement('span');type.className='snapshot-diff-type '+String(item.change);
     type.setAttribute('title',translated('snapshot_diff_'+item.change));
     type.setAttribute('aria-label',translated('snapshot_diff_'+item.change));
     type.append(snapshotDiffIcon(item.change));
     const filename=document.createElement('button');filename.type='button';filename.className='snapshot-diff-file';
     filename.textContent=item.path;
     const sourceKey=item.change==='added'?'snapshot_open_current':'snapshot_open_saved';
     filename.title=translated(sourceKey);
     filename.setAttribute('aria-label',`${translated('snapshot_diff_'+item.change)}: ${item.path}. ${translated(sourceKey)}`);
     filename.addEventListener('click',async()=>{
       if(snapshotBusy||!snapshotTarget||!snapshotOpenId)return;
       const id=snapshotTarget,snapshot_id=snapshotOpenId,ticket=snapshotGeneration;
       const errorBox=$('snapshot-open-error');errorBox.hidden=true;errorBox.textContent='';
       filename.disabled=true;
       try{
         const response=await post('projects/snapshot-open-file',{id,snapshot_id,file:item.path,change:item.change});
         if(ticket!==snapshotGeneration||snapshotTarget!==id)return;
         if(!response.project?.opened)throw Error('Unexpected file-open response');
       }catch(error){
         if(ticket===snapshotGeneration&&snapshotTarget===id){
           errorBox.textContent=translated('snapshot_open_failed')+': '+String(error.message||'');
           errorBox.hidden=false;
         }
       }finally{filename.disabled=false}
     });
     row.append(type,filename);rows.append(row);
   }
   if(!visible.length){
     const empty=document.createElement('p');empty.className='muted tiny';
     empty.textContent=translated(active.size?'snapshot_filter_empty':'snapshot_diff_none');rows.append(empty);
   }
   for(const button of $('snapshot-diff-summary').querySelectorAll('button.snapshot-diff-count')){
     const pressed=active.has(button.dataset.change);
     button.classList.toggle('selected',pressed);
     button.setAttribute('aria-pressed',String(pressed));
   }
 }
 function clearSnapshotPreview(){
   $('snapshot-preview').hidden=true;$('snapshot-details-placeholder').hidden=false;
   $('snapshot-diff-summary').replaceChildren();$('snapshot-diff-list').replaceChildren();
   $('snapshot-restore-confirm').hidden=true;$('snapshot-restore-error').hidden=true;$('snapshot-restore-error').textContent='';snapshotRestore=null;snapshotDelete=null;snapshotConfirmMode=null;snapshotRenameLabel=null;$('snapshot-rename-field').hidden=true;
   snapshotPreviewItems=[];snapshotActiveFilters.clear();snapshotOpenId=null;
   $('snapshot-open-error').hidden=true;$('snapshot-open-error').textContent='';
   document.querySelectorAll('#snapshot-list .snapshot-entry').forEach(card=>{
     card.classList.remove('selected');card.setAttribute('aria-pressed','false');
   });
 }
 async function loadSnapshots(id,generation){
   const response=await post('projects/snapshot-list',{id});
   if(snapshotTarget!==id||generation!==snapshotGeneration)return;
   const list=$('snapshot-list');list.replaceChildren();clearSnapshotPreview();
   const records=response.project?.snapshots||[];
   $('snapshot-empty').hidden=records.length>0;
   for(const entry of records){
     // A single button for selection avoids nested clickable controls and
     // supports Enter/Space, aria-pressed, and a persistent selected fill.
     const card=document.createElement('button');card.type='button';
     card.className='snapshot-entry';card.setAttribute('aria-pressed','false');
     card.setAttribute('aria-label',snapshotName(entry));
     const info=document.createElement('span');info.className='snapshot-entry-copy';
     const title=document.createElement('strong');title.textContent=snapshotName(entry);
     const detail=document.createElement('small');
     detail.textContent=[snapshotLocalISO(entry.created_at),Number.isFinite(entry.size_bytes)?(entry.size_bytes/1024).toFixed(1)+' KB':''].filter(Boolean).join(' · ');
     info.append(title,detail);card.append(info);
     if(entry.integrity==='unreadable'){
       card.disabled=true;card.title=translated(entry.unsupported_compression?'archive_compression_unsupported':'snapshot_unreadable');
     }else card.addEventListener('click',async()=>{
       if(snapshotBusy||snapshotTarget!==id)return;
       const ticket=snapshotGeneration;
       snapshotBusy=true;card.setAttribute('aria-busy','true');
       try{
         const result=await post('projects/snapshot-preview',{id,snapshot_id:entry.id});
         if(ticket!==snapshotGeneration||snapshotTarget!==id)return;
         const preview=result.project;
         if(!preview||preview.read_only!==true||!preview.counts||!Array.isArray(preview.changes))throw Error('Invalid preview response');
         clearSnapshotPreview();$('snapshot-preview').hidden=false;
         $('snapshot-details-placeholder').hidden=true;
         card.classList.add('selected');card.setAttribute('aria-pressed','true');
         snapshotOpenId=entry.id;
         $('snapshot-preview-title').textContent=snapshotName(entry);
         $('snapshot-preview-meta').textContent=[snapshotLocalISO(entry.created_at),Number.isFinite(entry.size_bytes)?(entry.size_bytes/1024).toFixed(1)+' KB':''].filter(Boolean).join(' · ');
         snapshotRestore=(typeof preview.restore_token==='string')?{id,snapshot_id:entry.id,expected_state:preview.restore_token}:null;
         snapshotDelete=typeof preview.delete_token==='string'?{id,snapshot_id:entry.id,expected_archive:preview.delete_token}:null;
         snapshotRenameLabel=[RESTORE_BACKUP_MARKER,'Pre-ripristino automatico'].includes(entry.label)?null:(entry.label||'');
         $('snapshot-rename').disabled=!snapshotDelete||snapshotRenameLabel===null;
         $('snapshot-delete').disabled=!snapshotDelete;
         $('snapshot-restore').disabled=!snapshotRestore;
         const summary=$('snapshot-diff-summary');
         for(const key of ['added','modified','removed','unchanged']){
           const span=document.createElement('button');span.type='button';span.className='snapshot-diff-count '+key;
           span.dataset.change=key;span.setAttribute('aria-pressed','false');
           span.addEventListener('click',()=>{
             if(snapshotActiveFilters.has(key))snapshotActiveFilters.delete(key);else snapshotActiveFilters.add(key);
             renderSnapshotDiffRows();
           });
           const svg=snapshotDiffIcon(key);
           const label=document.createElement('span');label.textContent=translated('snapshot_diff_'+key)+' · '+Number(preview.counts[key]||0);
           span.append(svg,label);summary.append(span);
         }
         // Keep unchanged paths separate in the API for legacy diff clients.
         // All rendering/filtering is local: no extra HTTP requests on clicks.
         snapshotPreviewItems=preview.changes.concat(
           Array.isArray(preview.unchanged_files)?preview.unchanged_files.map(path=>({path,change:'unchanged'})):[]);
         snapshotActiveFilters.clear();renderSnapshotDiffRows();
       }catch(error){msg(translated('snapshot_error')+': '+error.message,true)}
       finally{snapshotBusy=false;card.removeAttribute('aria-busy')}
     });
     list.append(card);
   }
 }
 $('open-snapshots').addEventListener('click',async()=>{
   if(projectSelectionPending||!selected||snapshotBusy)return;
   const id=selected;
   snapshotTarget=id;const generation=++snapshotGeneration;
   $('snapshot-label').value='';$('snapshot-list').replaceChildren();$('snapshot-empty').hidden=false;clearSnapshotPreview();
   openDialog('snapshots-dialog');
   document.documentElement.classList.add('snapshots-modal-open');
   try{await loadSnapshots(id,generation)}catch(error){msg(translated('snapshot_error')+': '+error.message,true)}
 });
 $('snapshot-create').addEventListener('click',async()=>{
   const id=snapshotTarget;if(!id||snapshotBusy)return;
   snapshotBusy=true;$('snapshot-create').disabled=true;
   try{
     await post('projects/snapshot-create',{id,label:$('snapshot-label').value.trim()});
     $('snapshot-label').value='';msg(translated('snapshot_created'));
     await loadSnapshots(id,snapshotGeneration);
   }catch(error){msg(translated('snapshot_error')+': '+error.message,true)}
   finally{snapshotBusy=false;$('snapshot-create').disabled=false}
 });
 function snapshotRestoreError(error){
   const detail=String(error.message||'');
   const localized=detail.includes('Stop the Map-managed Main')?translated('snapshot_restore_stop_main'):
     detail.includes('running outside the Map')?translated('snapshot_restore_external_main'):
     detail.includes('running project changed')?translated('switch_confirm_stale'):
     detail.includes('did not stop')?translated('process_error_stop'):
     detail.includes('close editors or file viewers')||detail.includes('Restore filesystem operation failed')?translated('snapshot_restore_file_locked')+' ('+detail+')':
     detail.includes('changed since preview')||detail.includes('changed during')?translated('snapshot_restore_stale'):detail;
   const warning=$('snapshot-restore-error');warning.textContent=translated('snapshot_restore_error')+': '+localized;warning.hidden=false;
 }
 // Reuse the existing managed-switch confirmation dialog and its focus,
 // Escape, close and cancel behavior. No duplicate dialog or visual styling.
 async function confirmSnapshotStop(project){
   const dialog=$('switch-managed-dialog');
   $('switch-managed-title').textContent=translated('snapshot_restore_action');
   $('snapshot-restart-option').querySelector('span').textContent=translated('snapshot_restart_after_restore');
   $('switch-managed-message').textContent=translated('snapshot_restore_stop_confirm').replace('{project}',String(project.project_name||project.project_id));
   $('switch-managed-confirm').textContent=translated('snapshot_restore_ok');
   const option=$('snapshot-restart-option'), checkbox=$('snapshot-restart-after-restore');
   checkbox.checked=false;option.hidden=false;
   dialog.returnValue='';
   try{
     return await new Promise(resolve=>{
       dialog.addEventListener('close',()=>resolve(dialog.returnValue==='confirm'?{restart:checkbox.checked}:null),{once:true});
       dialog.showModal();$('switch-managed-cancel').focus();
     });
   }finally{
     checkbox.checked=false;option.hidden=true;
     $('switch-managed-title').textContent=translated('switch_confirm_title');
     $('switch-managed-confirm').textContent=translated('switch_confirm_action');
   }
 }
 function setSnapshotRestoreBusy(busy){
   snapshotBusy=busy;managedBusy=busy;
   if(busy)managedEpoch++;
   $('snapshot-create').disabled=busy;
   $('snapshot-restore-accept').disabled=busy;
   $('snapshot-restore').disabled=busy||!snapshotRestore;
   $('snapshot-rename').disabled=busy||!snapshotDelete||snapshotRenameLabel===null;
   $('snapshot-delete').disabled=busy||!snapshotDelete;
   $('snapshots-dialog').querySelector('[data-close="snapshots-dialog"]').disabled=busy;
   updateManagedPanel();
 }
 async function runSnapshotRestore(request,ticket){
   const response=await post('projects/snapshot-restore',request);
   if(ticket!==snapshotGeneration||snapshotTarget!==request.id)return;
   if(!response.project?.restored)throw Error('Unexpected restore response');
   $('snapshots-dialog').close();
   invalidateProjectStats();await refresh();
   const restart=response.project.restart;
   if(restart?.state==='failed')msg(translated('snapshot_restore_restart_failed')+': '+String(restart.message||''),true);
   else if(restart?.state==='started')msg(translated('snapshot_restore_restarted'));
   else msg(translated('snapshot_restore_done'));
 }
 $('snapshot-restore').addEventListener('click',async()=>{
   if(snapshotBusy||managedBusy||!snapshotRestore)return;
   $('snapshot-restore-error').hidden=true;$('snapshot-restore-error').textContent='';
   const request={...snapshotRestore,acknowledged:true},ticket=snapshotGeneration;
   setSnapshotRestoreBusy(true);
   try{
     const response=await fetch('status.json',{cache:'no-store'});
     if(!response.ok)throw Error(translated('switch_confirm_stale'));
     const status=await response.json();
     if(!status.process||!['running','stopped'].includes(status.process.state))throw Error(translated('switch_confirm_stale'));
     managedState=status.process;
     if(ticket!==snapshotGeneration||snapshotTarget!==request.id)return;
     if(managedState.state==='running'&&managedState.project_id===request.id){
       const expectedPid=managedState.pid;
       if(!Number.isSafeInteger(expectedPid)||expectedPid<=0)throw Error(translated('switch_confirm_stale'));
       const consent=await confirmSnapshotStop(managedState);
       if(!consent||ticket!==snapshotGeneration||snapshotTarget!==request.id)return;
       await runSnapshotRestore({...request,stop_expected_pid:expectedPid,restart_after_restore:consent.restart},ticket);
     }else{
       $('snapshot-restore-accept').classList.add('dangerButton');$('snapshot-rename-field').hidden=true;snapshotConfirmMode='restore';$('snapshot-confirm-message').textContent=translated('snapshot_restore_warning');$('snapshot-restore-accept').textContent=translated('snapshot_restore_confirm');
       $('snapshot-restore-confirm').hidden=false;
     }
   }catch(error){snapshotRestoreError(error)}
   finally{await refreshManagedStatusAfterFailure();setSnapshotRestoreBusy(false)}
 });
 $('snapshot-rename').addEventListener('click',()=>{
   if(snapshotBusy||!snapshotDelete||snapshotRenameLabel===null)return;
   $('snapshot-restore-accept').classList.remove('dangerButton');snapshotConfirmMode='rename';$('snapshot-confirm-message').textContent=translated('snapshot_rename_action');
   $('snapshot-restore-accept').textContent=translated('snapshot_rename_apply');
   $('snapshot-restore-error').hidden=true;
   const field=$('snapshot-rename-field');field.value=snapshotRenameLabel;field.hidden=false;
   $('snapshot-restore-confirm').hidden=false;field.focus();field.select();
 });
 $('snapshot-delete').addEventListener('click',()=>{
   if(snapshotBusy||!snapshotDelete)return;
   $('snapshot-restore-accept').classList.add('dangerButton');$('snapshot-rename-field').hidden=true;snapshotConfirmMode='delete';$('snapshot-confirm-message').textContent=translated('snapshot_delete_warning').replace('{snapshot}',$('snapshot-preview-title').textContent);$('snapshot-restore-accept').textContent=translated('snapshot_delete_confirm');
   $('snapshot-restore-error').hidden=true;$('snapshot-restore-confirm').hidden=false;
 });
 $('snapshot-restore-cancel').addEventListener('click',()=>{if(snapshotBusy)return;$('snapshot-restore-confirm').hidden=true;$('snapshot-rename-field').hidden=true});
 $('snapshot-restore-accept').addEventListener('click',async()=>{
   if(snapshotConfirmMode==='rename'){
     if(snapshotBusy||!snapshotDelete||snapshotTarget!==snapshotDelete.id||snapshotRenameLabel===null)return;
     const request={...snapshotDelete,label:$('snapshot-rename-field').value.trim(),acknowledged:true},ticket=snapshotGeneration;
     snapshotBusy=true;$('snapshot-create').disabled=true;$('snapshot-restore-cancel').disabled=true;$('snapshot-restore-accept').disabled=true;$('snapshot-rename-field').disabled=true;$('snapshots-dialog').querySelector('[data-close="snapshots-dialog"]').disabled=true;
     try{
       const response=await post('projects/snapshot-rename',request);
       if(ticket!==snapshotGeneration||snapshotTarget!==request.id)return;
       if(response.project?.renamed!==true)throw Error('Unexpected rename response');
       clearSnapshotPreview();await loadSnapshots(request.id,ticket);msg(translated('snapshot_renamed'));
     }catch(error){const warning=$('snapshot-restore-error');warning.textContent=translated('snapshot_rename_failed')+': '+String(error.message||'');warning.hidden=false;$('snapshot-restore-confirm').hidden=true;$('snapshot-rename-field').hidden=true;}
     finally{snapshotBusy=false;$('snapshot-create').disabled=false;$('snapshot-restore-cancel').disabled=false;$('snapshot-restore-accept').disabled=false;$('snapshot-rename-field').disabled=false;$('snapshots-dialog').querySelector('[data-close="snapshots-dialog"]').disabled=false;}
     return;
   }
   if(snapshotConfirmMode==='delete'){
     if(snapshotBusy||!snapshotDelete||snapshotTarget!==snapshotDelete.id)return;
     const request={...snapshotDelete,acknowledged:true}, ticket=snapshotGeneration;
     snapshotBusy=true;$('snapshot-restore-accept').disabled=true;$('snapshot-delete').disabled=true;$('snapshot-restore').disabled=true;
     $('snapshot-restore-confirm').hidden=true;$('snapshot-restore-error').hidden=true;
     try{
       const response=await post('projects/snapshot-delete',request);
       if(ticket!==snapshotGeneration||snapshotTarget!==request.id)return;
       if(response.project?.deleted!==true)throw Error('Unexpected deletion response');
       snapshotDelete=null;snapshotRestore=null;clearSnapshotPreview();await loadSnapshots(request.id,ticket);
       msg(translated('snapshot_deleted'));
     }catch(error){const warning=$('snapshot-restore-error');warning.textContent=translated('snapshot_delete_failed')+': '+String(error.message||'');warning.hidden=false;}
     finally{snapshotBusy=false;$('snapshot-restore-accept').disabled=false;$('snapshot-delete').disabled=!snapshotDelete;$('snapshot-restore').disabled=!snapshotRestore;}
     return;
   }
   if(snapshotBusy||managedBusy||!snapshotRestore||snapshotTarget!==snapshotRestore.id)return;
   const request={...snapshotRestore,acknowledged:true};const ticket=snapshotGeneration;
   setSnapshotRestoreBusy(true);
   $('snapshot-restore-confirm').hidden=true;$('snapshot-restore-error').hidden=true;$('snapshot-restore-error').textContent='';
   try{await runSnapshotRestore(request,ticket)}
   catch(error){snapshotRestoreError(error)}
   finally{await refreshManagedStatusAfterFailure();setSnapshotRestoreBusy(false)}
 });
 $('snapshots-dialog').addEventListener('cancel',event=>{if(snapshotBusy)event.preventDefault()});
 $('snapshot-preview-close').addEventListener('click',()=>{if(!snapshotBusy)clearSnapshotPreview()});
 $('snapshots-dialog').addEventListener('close',()=>{
   snapshotTarget=null;snapshotGeneration++;clearSnapshotPreview();
   document.documentElement.classList.remove('snapshots-modal-open');
 });
 function openDialog(id){
   if(closed)return;
   for(const name of ['project-name-warning','legacy-name-warning','archive-warning','rename-name-warning'])clearWarning(name);
   if(id==='import-dialog')resetArchive()
   if(id==='wizard'){resetProjectFields('create',null);refreshCreateAvailability()}
   escapeFocus($(id))
 }
 $('welcome-create').addEventListener('click',()=>openDialog('wizard'));
 $('welcome-import').addEventListener('click',()=>openDialog('import-dialog'));
 $('new-project').addEventListener('click',()=>openDialog('wizard'));
 $('import-project').addEventListener('click',()=>openDialog('import-dialog'));
 document.querySelectorAll('[data-close]').forEach(b=>b.addEventListener('click',()=>{if((b.dataset.close==='wizard'&&creatingProject)||(b.dataset.close==='rename-dialog'&&startupBusy)||(b.dataset.close==='import-dialog'&&archiveImporting))return;$(b.dataset.close).close()}));
 // Match legacy modal UX: click the backdrop to dismiss, but never close on interior clicks.
 document.querySelectorAll('dialog').forEach(dialog=>dialog.addEventListener('click',event=>{
   if(event.target!==dialog||(dialog.id==='snapshots-dialog'&&snapshotBusy)||(dialog.id==='import-dialog'&&archiveImporting))return;
   const rect=dialog.getBoundingClientRect();
   if(event.clientX<rect.left||event.clientX>rect.right||event.clientY<rect.top||event.clientY>rect.bottom)dialog.close();
 }));
 $('project-name').addEventListener('input',refreshCreateAvailability);
 $('legacy-name').addEventListener('input',()=>{
   const v=$('legacy-name').value;
   if(nameOccupied(v))warnInline('legacy-name-warning');else clearWarning('legacy-name-warning')
 });
 $('archive-name').addEventListener('input',updateArchiveAvailability);
 $('archive-file').addEventListener('change',async()=>{
   const input=$('archive-file'),file=input.files?.[0],ticket=++archiveTicket;
   archiveName='';archiveError='';archiveRejectedName='';archiveValid=false;archiveChecking=!!file;$('archive-name').value='';
   setArchiveNameMode(false);
   if(!file)return;
   try{
     if(file.size>32*1024*1024)throw Error('Archive too large');
     const result=await post('projects/inspect-archive',await file.arrayBuffer(),true);
     if(ticket!==archiveTicket||input.files?.[0]!==file||closed)return;
     archiveName=result.project.name;archiveValid=true;
   }catch(error){if(ticket===archiveTicket)archiveError=String(error.message||error);}
   finally{if(ticket===archiveTicket){archiveChecking=false;updateArchiveAvailability();}}
 });
 $('import-dialog').addEventListener('cancel',e=>{if(archiveImporting)e.preventDefault()});
 $('import-dialog').addEventListener('close',()=>{if(!archiveImporting)resetArchive()});
 $('wizard-form').addEventListener('submit',async e=>{
   e.preventDefault();const b=$('create-project-submit');
   const name=$('project-name').value.trim();if(!name||nameOccupied(name)){refreshCreateAvailability();return}
   creatingProject=true;clearTimeout(createNameTimer);++createNameRequest;const controls=[...$('wizard-form').querySelectorAll('input,select,button')];controls.forEach(c=>c.disabled=true);settingsError('create');
   try{
     const family=$('wizard-form').querySelector('input[name=family]:checked').value;
     const result=await post('projects/create',{name,family,tray_tooltip:readTray('create'),tray_open_map:$('create-tray-open').checked,startup_enabled:$('create-startup').checked,expected_startup_id:modalStartup.create});$('wizard').close();$('project-name').value='';await refresh();msg(result.project.startup_error?translated('created')+' — '+translated('windows_startup_failed')+': '+localizeStartupError(result.project.startup_error):translated('created'),!!result.project.startup_error)
   }catch(err){if(err.message==='PROJECT_NAME_TAKEN')warnInline('project-name-warning');else settingsError('create',err.message)}
   finally{controls.forEach(c=>c.disabled=false);creatingProject=false;refreshCreateAvailability()}
 });
 $('managed-start').addEventListener('click',()=>changeManaged('start'));
 $('managed-stop').addEventListener('click',()=>changeManaged('stop'));
 $('managed-apply').addEventListener('click',()=>changeManaged('apply'));
 window.setInterval(()=>{if(!closed)void refreshManagedStatus()},3500);
 $('open-project-folder').addEventListener('click',async()=>{
   if(projectSelectionPending||!selected||closed)return;const b=$('open-project-folder');b.disabled=true;
   try{await post('projects/open-folder',{id:selected})}catch(err){msg(err.message,true)}finally{b.disabled=false}
 });
 // A project is a full application view, not a nested modal. The legacy
 // renderer supplies the original page unchanged except for the Home trigger.
 function sendMapPreferences(){
   const frame=$('preview-frame');
   if(!previewProject||!frame.contentWindow)return;
   sendMapRuntime();
   frame.contentWindow.postMessage({app:'AutoHotkeyMap',action:'preferences-sync',language:$('language').value,codeFont:currentCodeFont,restoreSession,autoRestartMain,highlightOutputs,hotkeyView,editorName,ahkNames},'*');
 }
 // Serialize navigational writes: a slow "open" ACK cannot overwrite a
 // later Home command. The actual view is shown independently of the ACK.
 let sessionQueue=Promise.resolve();
 function queueSessionUpdate(payload){
   sessionQueue=sessionQueue.catch(()=>{}).then(async()=>{
     const result=await post('settings/session',payload);
     lastSessionProject=result.project.last_project_id;
     lastSessionView=result.project.last_view;
     restoreSession=result.project.restore_session;
     return result;
   });
   sessionQueue.catch(error=>msg(error.message,true));
   return sessionQueue;
 }
 function rememberView(view,id=null){
   return queueSessionUpdate({last_view:view,...(view==='project'?{last_project_id:id}:{})});
 }
 let layerPolicyWritePending=false, hotkeyWritePending=false, snippetWritePending=false, layoutWritePending=false, keymapWritePending=false, pendingLayoutTab=null, pendingLayoutEdit=null;
 let mapLoadWatchdog=null;
 function resetMapLoadWatchdog(){
   clearTimeout(mapLoadWatchdog);mapLoadWatchdog=null;
   const overlay=$('map-loading');
   overlay.classList.remove('map-loading-failed');
   overlay.querySelector('.map-loading-spinner').hidden=false;
   const label=overlay.querySelector('[data-i18n]');
   label.dataset.i18n='map_loading';label.textContent=translated('map_loading');
   overlay.querySelector('#map-timeout-home')?.remove();
 }
 function startMapLoadWatchdog(){
   resetMapLoadWatchdog();
   // The legacy parser has a 75-second limit. If a transport failure prevents
   // the iframe load event, display a recoverable, localized error instead
   // of a spinner that can remain forever.
   mapLoadWatchdog=setTimeout(()=>{
     if(!previewProject||!$('map-view').classList.contains('map-is-loading'))return;
     const overlay=$('map-loading');
     // A quiet snippet refresh keeps the existing view visible until load.
     // If it stalls, restore the standard recoverable error overlay.
     $('map-view').classList.remove('map-is-quiet-loading');
     overlay.hidden=false;
     overlay.classList.add('map-loading-failed');
     overlay.querySelector('.map-loading-spinner').hidden=true;
     const label=overlay.querySelector('[data-i18n]');
     label.dataset.i18n='preview_error_generic';label.textContent=translated('preview_error_generic');
     const button=document.createElement('button');
     button.id='map-timeout-home';button.type='button';
     button.textContent=translated('preview_error_home');
     button.addEventListener('click',leaveMap);
     overlay.appendChild(button);
   },90000);
 }
 $('preview-frame').addEventListener('load',()=>{
   if(!previewProject)return;
   resetMapLoadWatchdog();
   sendMapPreferences();
   if(pendingLayoutTab && $('preview-frame').contentWindow){
     $('preview-frame').contentWindow.postMessage({app:'AutoHotkeyMap',action:'restore-tab',tab:pendingLayoutTab},'*');
     pendingLayoutTab=null; // one-shot: never override a later hotkey reload
   }
   if(pendingLayoutEdit && $('preview-frame').contentWindow){
     $('preview-frame').contentWindow.postMessage({app:'AutoHotkeyMap',action:'restore-device-editor',kind:pendingLayoutEdit},'*');
     pendingLayoutEdit=null; // one-shot: no surprise modal on later refresh
   }
   $('map-view').classList.remove('map-is-loading','map-is-quiet-loading');
   $('preview-frame').inert=false;
   $('map-loading').hidden=true;
 });
 function leaveMap(remember=true){
   if(editorSelectionBusy||ahkSelectionBusy)return;
   if(hotkeyWritePending||snippetWritePending||layoutWritePending||keymapWritePending||layerPolicyWritePending)return;
   const wasMap=!!previewProject;
   resetMapLoadWatchdog();
   if(previewProject&&remember!==false){invalidateProjectStats();void rememberView('home');}
   document.body.classList.remove('map-active');
   $('map-view').hidden=true;
   $('map-view').classList.remove('map-is-loading','map-is-quiet-loading');
   $('preview-frame').inert=false;
   $('map-loading').hidden=true;
   $('preview-frame').removeAttribute('src');
   previewProject=null;
   pendingLayoutTab=null;
   pendingLayoutEdit=null;
   document.title='AutoHotkey Map';
   if(wasMap&&remember!==false)render(); // Refresh parser counts after possible in-map edits.
 }
 async function openMap(remember=true){
   if(!selected || !items.some(p=>p.id===selected&&p.state==='ready'&&(p.family==='v1'||p.family==='v2')))return;
   previewProject=selected;
   const readOnlyV2=items.some(p=>p.id===selected&&p.family==='v2');
   $('preview-frame').title=readOnlyV2?'AutoHotkey Map v2 (managed text hotstrings)':'AutoHotkey Map';
   pendingLayoutTab=null;
   pendingLayoutEdit=null;
   $('map-view').classList.remove('map-is-quiet-loading');
   $('preview-frame').inert=false;
   $('map-loading').hidden=false;
   startMapLoadWatchdog();
   $('map-view').classList.add('map-is-loading');
   $('map-view').hidden=false;
   document.body.classList.add('map-active');
   document.title='AutoHotkey Map';
   if(remember){
     // Do not rely on unload/pagehide or ephemeral localhost localStorage.
     try{await rememberView('project',selected)}
     catch(error){msg(error.message,true)}
   }
   if(previewProject===selected)
     $('preview-frame').src=`project-preview/${encodeURIComponent(selected)}?lang=${encodeURIComponent($('language').value)}`;
 }

 // Step 04: guided browser-selected AHK upload, or optional existing-file linking.
 let includeInventory=null,includeProject=null,includeFamily=null,includeBusy=false,includeUploads=[],includeReadGeneration=0;
 function chosenRemovals(){
   if(!includeInventory||includeUploads.length)return [];
   const unchecked=new Set([...document.querySelectorAll('#include-list input[type="checkbox"]:not(:checked)')].map(c=>c.value));
   return includeInventory.files.filter(f=>f.status==='included'&&f.removable&&unchecked.has(f.path)).map(f=>({path:f.path,hash:f.hash}));
 }
 function chosenIncludes(){
   if(!includeInventory)return [];
   const checked=new Set([...document.querySelectorAll('#include-list input[type="checkbox"]:checked')].map(c=>c.value));
   return includeInventory.files.filter(f=>f.status==='ready'&&checked.has(f.path)).map(f=>({path:f.path,hash:f.hash}));
 }
 function includePaths(){
   if(includeUploads.length)return includeUploads.map(x=>({path:x.folder==='Resources'?'Resources/'+x.file.name:'AHK/'+(x.folder==='LibExplicit'?'Lib':x.folder==='AppsStandalone'?'Apps':x.folder==='Snippets'?(includeInventory?.hotstring_custom_dir||'AHK/Features/CustomHotstrings/').slice(4,-1):x.folder)+'/'+x.file.name,scoped:x.scoped,snippet:x.folder==='Snippets',library:x.folder==='Lib',standalone:['AppsStandalone','Lib','Resources'].includes(x.folder),resource:x.folder==='Resources'}));
   return [...chosenIncludes().map(x=>({path:x.path,scoped:!!includeInventory?.files.find(f=>f.path===x.path)?.scoped})),...chosenRemovals().map(x=>({path:x.path,remove:true}))];
 }
 function duplicateLibraryFunction(){
   const found=new Set();
   for(const entry of includeUploads){
     if(!(includeFamily==='v2'?entry.folder==='LibExplicit':['Lib','LibExplicit'].includes(entry.folder))||!entry.functions)continue;
     for(const name of entry.functions){
       const normalized=name.toLowerCase();
       if(found.has(normalized))return name;
       found.add(normalized);
     }
   }
   return '';
 }
 function includeUploadGraphIssue(){
   // Helpful only: existing Lib dependencies and hash checks are server-owned.
   const libs=new Map(includeUploads.filter(e=>e.folder==='LibExplicit').map(e=>[e.file.name.toLowerCase(),e]));
   function visit(name,depth,ancestors){
     if(ancestors.has(name))return 'graph_cycle';
     if(depth>2)return 'graph_depth';
     const entry=libs.get(name);
     if(!entry)return '';
     const next=new Set(ancestors);next.add(name);
     for(const dep of entry.libDeps||[]){
       const issue=visit(dep.toLowerCase(),depth+1,next);
       if(issue)return issue;
     }
     return '';
   }
   for(const entry of includeUploads){
     if(!['Hotkeys','Apps','LibExplicit'].includes(entry.folder))continue;
     for(const dep of entry.libDeps||[]){
       const issue=visit(dep.toLowerCase(),entry.folder==='LibExplicit'?2:1,new Set(entry.folder==='LibExplicit'?[entry.file.name.toLowerCase()]:[]));
       if(issue)return issue;
     }
   }
   return '';
 }
 function updateIncludePreview(){
   const choices=includePaths().sort((a,b)=>a.path.localeCompare(b.path));
   const invalid=choices.length!==new Set(choices.map(x=>x.path.toLowerCase())).size;
   const checked=includeUploads.length&&includeUploads.some(x=>x.checking||x.issue);
   const functionCollision=duplicateLibraryFunction();
   // D6: while selecting files, every explicit static Lib dependency must exist
   // either in the same staged batch or in this project's verified inventory.
   // This is only UI preflight; server-side SHA and parser checks are final.
   const requiredLibs=includeFamily==='v2'?includeUploads.filter(e=>['Hotkeys','Apps','LibExplicit'].includes(e.folder)).flatMap(e=>e.libDeps||[]):[];
   const graphIssue=includeFamily==='v2'?includeUploadGraphIssue():'';
   const missingLib=requiredLibs.find(name=>!includeUploads.some(e=>e.folder==='LibExplicit'&&e.file.name===name)&&
     !includeInventory?.files.some(f=>f.path==='AHK/Lib/'+name))||'';
   // D7: canonical literal Resources dependencies only. Copy-only resources
   // have no #Include, but may be required by selected linked v2 scripts.
   const requiredResources=includeFamily==='v2'?includeUploads.filter(e=>['Hotkeys','Apps','LibExplicit'].includes(e.folder)).flatMap(e=>e.resourceDeps||[]):[];
   const missingResource=requiredResources.find(name=>
     !includeUploads.some(e=>e.folder==='Resources'&&e.file.name===name)&&
     !includeInventory?.resources?.some(r=>r.path==='Resources/'+name))||'';
   $('include-lines').textContent=choices.length?choices.map(x=>x.path+(x.remove?'\n  '+translated('include_unlink_preview'):x.resource?'\n  '+translated('include_resources_no_include'):x.library?'\n  '+translated(includeFamily==='v2'?'include_v2_lib_copy_no_include':'include_lib_no_include'):x.standalone?'\n  '+translated('include_standalone_no_include'):'\n  #Include %A_ScriptDir%\\'+x.path.slice(4).replaceAll('/','\\')+(x.snippet?'':includeFamily==='v2'?'\n  #HotIf':x.scoped?'\n  #If':''))).join('\n'):'—';
   const additions=chosenIncludes().length, removals=chosenRemovals().length;
   $('include-save').textContent=translated(includeUploads.length?(includeUploads.every(x=>['AppsStandalone','Lib','Resources'].includes(x.folder))?'include_copy_only_action':'include_upload_action'):removals&&!additions?'include_unlink_action':removals?'include_update_action':'include_add');
   $('include-confirm').nextElementSibling.textContent=translated(removals&&!additions?'include_confirm_unlink':'include_confirm');
   document.querySelector('#include-dialog .include-preview strong').textContent=translated(removals&&!additions?'include_preview_unlink':'include_preview');
   $('include-save').disabled=projectSelectionPending||includeBusy||invalid||checked||!!functionCollision||!!missingLib||!!missingResource||!!graphIssue||!choices.length||!includeInventory||!$('include-confirm').checked||selected!==includeProject;
   if(invalid){$('include-warning').textContent=translated('include_duplicate');$('include-warning').hidden=false;$('include-warning').dataset.kind='duplicate'}
   else if(checked){$('include-warning').textContent=translated('include_review_error');$('include-warning').hidden=false;$('include-warning').dataset.kind='preflight'}
   else if(functionCollision){$('include-warning').textContent=translated('include_function_duplicate')+': '+functionCollision;$('include-warning').hidden=false;$('include-warning').dataset.kind='function-collision'}
   else if(missingLib){$('include-warning').textContent=translated('include_v2_missing_lib')+': '+missingLib;$('include-warning').hidden=false;$('include-warning').dataset.kind='missing-lib'}
   else if(missingResource){$('include-warning').textContent=translated('include_v2_missing_resource')+': '+missingResource;$('include-warning').hidden=false;$('include-warning').dataset.kind='missing-resource'}
   else if(graphIssue){$('include-warning').textContent=translated('include_v2_'+graphIssue);$('include-warning').hidden=false;$('include-warning').dataset.kind='graph'}
   else if(['duplicate','preflight','function-collision','missing-lib','missing-resource','graph'].includes($('include-warning').dataset.kind)){$('include-warning').hidden=true;$('include-warning').dataset.kind=''}
 }
 function includeV2StaticResourceNames(text){
   // D8: match the backend's bounded static Resources preflight. Calls inside
   // strings or AHK line/block comments are not live dependencies. This is
   // only a UI hint: backend preflight and interpreter remain authoritative.
   const result=[];
   const call=/\b(?:FileRead|IniRead|FileExist|FileGetSize|FileGetTime|FileGetAttrib)\s*\(/gi;
   const literal=/^A_ScriptDir\s*"\\\.\.\\Resources\\([A-Za-z0-9][A-Za-z0-9_-]{0,78}\.(?:png|jpe?g|gif|bmp|ico|txt|ini|json))"$/i;
   let block=false;
   for(const line of text.split(/\r?\n/)){
     const clean=line.trim();
     if(clean.startsWith('/*')){block=!clean.includes('*/');continue}
     if(block){if(clean.includes('*/'))block=false;continue}
     if(!clean||clean.startsWith(';'))continue;
     let quoted=null,mask='',code=line;
     for(let i=0;i<line.length;i++){
       const ch=line[i];
       if(quoted){
         if(ch==='`'&&i+1<line.length){mask+='  ';i++;continue}
         if(ch===quoted){
           if(i+1<line.length&&line[i+1]===quoted){mask+='  ';i++;continue}
           quoted=null;
         }
         mask+=' ';
       }else if(ch==='"'||ch==="'"){quoted=ch;mask+=' '}
       else if(ch===';'&&(i===0||/\s/.test(line[i-1]))){code=line.slice(0,i);break}
       else mask+=ch;
     }
     for(const match of mask.matchAll(call)){
       const arg=code.slice(match.index+match[0].length).split(/[,)]/,1)[0].trim();
       const literalMatch=arg.match(literal);
       if(literalMatch)result.push(literalMatch[1]);
     }
   }
   return result;
 }
 function inspectUploadText(text,folder){
   if(includeFamily==='v2'){
     // Flat scripts and bounded explicit Lib. This is a helpful client
     // preview; backend preflight and real /Validate are authoritative.
     const lines=text.split(/\r?\n/);
     for(let i=0;i<lines.length;i++){
       const line=lines[i];
       if(!/^\s*#/.test(line))continue;
       if(/^\s*#HotIf(?:\s|$)/i.test(line))continue;
       if(/^\s*#Requires\s+AutoHotkey\s+v2(?:\.\d+)*\+?(?:\s*;.*)?\s*$/i.test(line))continue;
       // D6: up to two canonical Lib hops; graph and hashes are checked by the server.
       // The server resolves every edge against the staged set or SHA-pinned
       // existing source and /Validate checks the complete staged graph.
       if(['Hotkeys','Apps','LibExplicit'].includes(folder)&&/^\s*#Include\s+%A_ScriptDir%\\Lib\\[a-z0-9][a-z0-9_-]{0,78}\.ahk\s*(?:;.*)?$/i.test(line))continue;
       return {issue:translated('include_v2_flat_error')+' ('+(i+1)+')',scoped:false};
     }
     return {scoped:false};
   }
   let scoped=false;
   const lines=text.split(/\r?\n/);
   for(let i=0;i<lines.length;i++){
     const line=lines[i];
     if(/^\s*#IncludeAgain\b/i.test(line))return {issue:translated('include_dependency')+' ('+(i+1)+')',scoped:false};
     if(/^\s*#Include\b/i.test(line)){
       const m=line.match(/^\s*#Include\s*,?\s*(%A_ScriptDir%\\Lib\\[a-z0-9][a-z0-9_-]{0,78}\.ahk)\s*$/i);
       if(!m)return {issue:translated('include_dependency')+' ('+(i+1)+')',scoped:false};
       continue;
     }
     if(/^\s*#HotIf\b/i.test(line))return {issue:translated('include_v2_directive')+' ('+(i+1)+')',scoped:false};
     if(/^\s*#If(?:WinActive|WinExist|WinNotActive|WinNotExist)?\b/i.test(line))scoped=true;
   }
   return {scoped};
 }
 async function inspectUpload(entry, generation){
   if(entry.folder==='Resources'){entry.issue=null;entry.scoped=false;entry.checking=false;entry.functions=[];renderUploadList();return}
   const inspection=entry.inspectEpoch=(entry.inspectEpoch||0)+1;
   const current=()=>generation===includeReadGeneration&&inspection===entry.inspectEpoch&&includeUploads.includes(entry);
   try{
     const bytes=new Uint8Array(await entry.file.arrayBuffer());
     if(bytes.includes(0))throw new Error(translated('include_binary'));
     const text=new TextDecoder('utf-8',{fatal:true}).decode(bytes);
     if(!current())return;
     Object.assign(entry,inspectUploadText(text,entry.folder));
     // Only syntactically recognizable function declarations are used for
     // conservative within-batch collision detection; the backend and AHK
     // validator are authoritative for the complete source.
     const libraryCode=text.split(/\r?\n/).filter(line=>!/^\s*;/.test(line)).join('\n');
     entry.functions=[];
     let libraryDepth=0;
     for(const line of libraryCode.split('\n')){
       const clean=line.trim();
       if(!clean||clean.startsWith('#'))continue;
       if(libraryDepth===0){
         const declaration=clean.match(/^([A-Za-z_][A-Za-z0-9_]*)\s*\(/);
         if(declaration)entry.functions.push(declaration[1]);
       }
       const code=clean.replace(/\s;.*$/,'').replace(/"(?:""|[^"\r\n])*"/g,'""');
       libraryDepth+=(code.match(/\{/g)||[]).length-(code.match(/\}/g)||[]).length;
     }
     entry.libDeps=(includeFamily==='v2'&&['Hotkeys','Apps','LibExplicit'].includes(entry.folder))?
       [...text.matchAll(/^\s*#Include\s+%A_ScriptDir%\\Lib\\([a-z0-9][a-z0-9_-]{0,78}\.ahk)\s*(?:;.*)?$/gim)].map(m=>m[1]):[];
     entry.resourceDeps=[];
     if(includeFamily==='v2'&&['Hotkeys','Apps','LibExplicit'].includes(entry.folder)){
       // UX hint only; server validates exact operands, hashes and path safety.
       entry.resourceDeps=includeV2StaticResourceNames(text);
     }
     if(includeFamily==='v2'&&entry.folder==='LibExplicit'&&!entry.issue){
       const anyFunction=/^\s*[A-Za-z_][A-Za-z0-9_]*\s*\([^\r\n]*\)\s*(?:\{|$)/im;
       const otherDirectives=text.split(/\r?\n/).some(line=>/^\s*#/.test(line)&&!/^\s*#Include\s+%A_ScriptDir%\\Lib\\[a-z0-9][a-z0-9_-]{0,78}\.ahk\s*(?:;.*)?$/i.test(line));
       if(!anyFunction.test(libraryCode)||otherDirectives||/::/.test(libraryCode))entry.issue=translated('include_v2_explicit_function_required');
     }
     if(includeFamily==='v1'&&entry.folder==='LibExplicit'&&!entry.issue){
       const definitions=[...libraryCode.matchAll(/^\s*[A-Za-z_][A-Za-z0-9_]*\s*\([^\r\n]*\)\s*\{/gm)];
       const badDirective=text.split(/\r?\n/).some(line=>/^\s*#/.test(line)&&!/^\s*#Include\s*,?\s*%A_ScriptDir%\\Lib\\[a-z0-9][a-z0-9_-]{0,78}\.ahk\s*$/i.test(line));
       if(!definitions.length||badDirective||/::/.test(libraryCode))entry.issue=translated('include_err_lib_structure');
     }
     if(includeFamily==='v1'&&entry.folder==='Lib'&&!entry.issue){
       const stem=entry.file.name.replace(/\.ahk$/i,'');
       const escaped=stem.replace(/[.*+?^${}()|[\]\\]/g,'\\$&');
       const functionPattern=new RegExp('^\\s*'+escaped+'\\s*\\([^\\r\\n]*\\)\\s*(?:\\{|$)','im');
       if(!functionPattern.test(libraryCode)||/^\s*[^;\r\n]*::/m.test(libraryCode)||entry.scoped){entry.issue=translated('include_lib_function_required')}
     }
     entry.checking=false;
   }catch(error){if(!current())return;entry.issue=error instanceof TypeError?translated('include_encoding'):(error.message||translated('include_encoding'));entry.checking=false}
   if(current()){renderUploadList();updateIncludePreview()}
 }
 function renderUploadList(){
   const list=$('include-uploads');list.replaceChildren();list.hidden=!includeUploads.length;$('include-clear').hidden=!includeUploads.length;updatePickerStatus();
   for(const entry of includeUploads){
     const row=document.createElement('div');row.className='include-uploads-row';
     const info=document.createElement('div');info.className='include-upload-info';
     const name=document.createElement('span');name.className='include-path';name.textContent=entry.file.name;info.append(name);
     const note=document.createElement('span');note.className='include-file-note';
     if(entry.issue){note.textContent=entry.issue;note.classList.add('include-note-error')}
     else if(entry.folder==='Lib'){note.textContent=includeFamily==='v2'?translated('include_v2_lib_copy_help'):translated('include_lib_help')}
     else if(entry.folder==='LibExplicit'){note.textContent=translated(includeFamily==='v2'?'include_v2_lib_explicit_help':'include_lib_explicit_help')}
     else if(entry.folder==='AppsStandalone'){note.textContent=translated('include_standalone_help')}
     else if(entry.folder==='Resources'){note.textContent=translated('include_resources_help')}
     else if(entry.scoped){note.textContent=translated('include_scope_reset')}
     else if(entry.checking){note.textContent=translated('include_checking')}
     if(note.textContent)info.append(note);
     const dest=document.createElement('select');dest.setAttribute('aria-label',translated('include_destination'));
     for(const folder of (entry.folder==='Resources'?['Resources']:includeFamily==='v2'?['Hotkeys','Apps','AppsStandalone','Snippets','LibExplicit']:['Hotkeys','Apps','AppsStandalone','Snippets','Lib','LibExplicit'])){const opt=document.createElement('option');opt.value=folder;opt.textContent=folder==='LibExplicit'?(includeFamily==='v2'?'Lib':translated('include_lib_explicit')):folder==='Lib'&&includeFamily==='v2'?translated('include_v2_lib_copy'):folder==='AppsStandalone'?translated('include_standalone'):folder==='Resources'?translated('include_resources'):folder==='Snippets'?translated('analysis_snippets'):folder;dest.append(opt)}
     dest.value=entry.folder;
     dest.title=dest.selectedOptions[0]?.textContent||translated('include_destination');
     dest.addEventListener('change',()=>{entry.folder=dest.value;entry.issue=null;entry.scoped=false;entry.functions=[];entry.checking=true;$('include-confirm').checked=false;renderUploadList();void inspectUpload(entry,includeReadGeneration)});
     const controls=document.createElement('div');controls.className='include-row-controls';
     const remove=document.createElement('button');remove.type='button';remove.className='include-remove';
     // Reuse the same typographic close glyph as the modal heading.
     const closeGlyph=document.createElement('span');closeGlyph.className='include-close-glyph';closeGlyph.textContent='×';remove.append(closeGlyph);remove.setAttribute('aria-label',translated('include_remove_file')+': '+entry.file.name);
     remove.title=translated('include_remove_file');
     remove.addEventListener('click',()=>{
       includeUploads=includeUploads.filter(x=>x!==entry);
       $('include-confirm').checked=false;
       $('include-files').value='';
       // A rejected later pick has not corrupted the existing selection;
       // dismiss its warning when the user edits that selection again.
       if($('include-warning').dataset.kind==='invalid'){
         $('include-warning').hidden=true;$('include-warning').dataset.kind='';
       }
       renderUploadList();
     });
     controls.append(dest,remove);row.append(info,controls);list.append(row);
   }
   document.querySelectorAll('#include-list input[type=checkbox]').forEach(el=>{
     const record=includeInventory?.files.find(f=>f.path===el.value);
     if(includeUploads.length)el.checked=record?.status==='included';
     el.disabled=includeUploads.length>0||includeBusy||!(record?.status==='ready'||(record?.status==='included'&&record?.removable));
   });
   updateIncludePreview();
 }
 function renderIncludeList(){
   const list=$('include-list');list.replaceChildren();
   const files=(includeInventory?.files||[]).filter(f=>!f.autoload||f.status==='included');
   if(!files.length){const p=document.createElement('p');p.className='muted tiny';p.textContent=translated('include_empty');list.appendChild(p)}
   for(const f of files){
     const label=document.createElement('label');label.className='include-entry';
     const check=document.createElement('input');check.type='checkbox';check.value=f.path;
     check.checked=f.status==='included';
     check.disabled=!(f.status==='ready'||(f.status==='included'&&f.removable))||includeBusy||includeUploads.length>0;
     check.addEventListener('change',()=>{
       includeUploads=[];$('include-files').value='';
       if(f.status==='included')state.textContent=translated(check.checked?'include_included':'include_unlink_pending');
       renderUploadList();$('include-confirm').checked=false;updateIncludePreview();
     });
     const path=document.createElement('span');path.className='include-path';path.textContent=f.path;
     const state=document.createElement('span');state.className='include-status';state.textContent=translated('include_'+f.status);
     if(f.status==='included'&&!f.removable)label.title=translated('include_err_unlink');
     label.append(check,path,state);list.appendChild(label);
   }
   updateIncludePreview();
 }
 $('include-browse').addEventListener('click',()=>$('include-files').click());
 $('include-files').addEventListener('change',()=>{
   // The native file input returns only the latest selection. Keep the
   // reviewed list in memory and clear the input to allow picking again.
   const picked=Array.from($('include-files').files||[]);
   $('include-files').value='';
   if(!picked.length)return;
   const additions=[];
   for(const file of picked){
     // Reselecting the same filename never overwrites an earlier choice,
     // destination or review state. Remove it with × to pick a replacement.
     if(!includeUploads.some(x=>x.file.name.toLowerCase()===file.name.toLowerCase())&&
        !additions.some(x=>x.name.toLowerCase()===file.name.toLowerCase()))additions.push(file);
   }
   const all=[...includeUploads.map(x=>x.file),...additions];
   const bytes=all.reduce((n,f)=>n+f.size,0);
   if(all.length>12||bytes>6*1024*1024||picked.some(f=>f.size<1||f.size>2*1024*1024||!(/^[a-z0-9][a-z0-9_-]{0,78}\.ahk$/i.test(f.name)||/^[a-z0-9][a-z0-9_-]{0,78}\.(?:png|jpe?g|gif|bmp|ico|txt|ini|json)$/i.test(f.name)))){
     // Invalid subsequent picks never destroy previously reviewed files.
     $('include-warning').textContent=translated('include_invalid_files');$('include-warning').hidden=false;$('include-warning').dataset.kind='invalid';
     updateIncludePreview();return;
   }
   for(const file of additions){
     const entry={file,folder:/\.ahk$/i.test(file.name)?'Hotkeys':'Resources',checking:true};
     includeUploads.push(entry);void inspectUpload(entry,includeReadGeneration);
   }
   if(additions.length){$('include-confirm').checked=false;$('include-warning').hidden=true;$('include-warning').dataset.kind=''}
   renderUploadList();
 });
 $('include-clear').addEventListener('click',()=>{includeReadGeneration++;includeUploads=[];$('include-files').value='';$('include-confirm').checked=false;renderUploadList()});
 $('manage-includes').addEventListener('click',async()=>{
   if(projectSelectionPending||!selected||!items.some(p=>p.id===selected&&['v1','v2'].includes(p.family)&&p.state==='ready'))return;
   const pid=selected;includeReadGeneration++;includeProject=pid;
   includeFamily=items.find(p=>p.id===pid)?.family;
   includeInventory=null;includeBusy=false;includeUploads=[];
   const description=document.querySelector('#include-dialog .modal-heading + p');
   const detailsNote=document.querySelector('#include-existing > p');
   const introKey=includeFamily==='v2'?'include_v2_intro':'include_intro';
   const reviewKey=includeFamily==='v2'?'include_v2_review_note':'include_review_note';
   if(description){description.dataset.i18n=introKey;description.textContent=translated(introKey)}
   if(detailsNote){detailsNote.dataset.i18n=reviewKey;detailsNote.textContent=translated(reviewKey)}
   $('include-v2-scope').textContent=translated('include_v2_review_note');
   $('include-v2-scope').hidden=includeFamily!=='v2';
   $('include-files').value='';$('include-uploads').hidden=true;$('include-clear').hidden=true;$('include-uploads').replaceChildren();updatePickerStatus();
   $('include-existing').open=false;
   showAhkOriginalDiagnostic('');
   $('include-warning').hidden=true;$('include-confirm').checked=false;
   $('include-list').textContent=translated('include_loading');$('include-lines').textContent='—';$('include-save').disabled=true;
   openDialog('include-dialog');
   try{
     const response=await post(includeFamily==='v2'?'projects/v2-include-scan':'projects/include-scan',{id:pid});
     if(includeProject!==pid||selected!==pid||!$('include-dialog').open)return;
     includeInventory=response.project;renderIncludeList();
   }catch(error){if(includeProject!==pid)return;$('include-list').replaceChildren();$('include-warning').textContent=localizeIncludeError(error.message);$('include-warning').hidden=false}
 });
 $('include-confirm').addEventListener('change',updateIncludePreview);
 function encodeUpload(bytes){
   const chunks=[];
   for(let i=0;i<bytes.length;i+=32768)chunks.push(String.fromCharCode(...bytes.subarray(i,i+32768)));
   return btoa(chunks.join(''));
 }
 $('include-save').addEventListener('click',async()=>{
   if(projectSelectionPending||includeBusy||!includeInventory||!$('include-confirm').checked||selected!==includeProject||includeUploads.some(x=>x.checking||x.issue))return;
   const uploads=[...includeUploads];const files=chosenIncludes();const removals=chosenRemovals();
   if(!uploads.length&&!files.length&&!removals.length)return;
   includeBusy=true;$('include-save').disabled=true;$('include-warning').hidden=true;
   try{
     if(uploads.length){
       const payload=[];
       for(const item of uploads){
         const data=new Uint8Array(await item.file.arrayBuffer());
         payload.push({name:item.file.name,folder:item.folder,content:encodeUpload(data)});
       }
       await post(includeFamily==='v2'?'projects/v2-include-upload':'projects/include-upload',{id:includeProject,main_hash:includeInventory.main_hash,files:payload,acknowledged:true});
     }else{
       await post(includeFamily==='v2'?'projects/v2-include-sync':removals.length?'projects/include-sync':'projects/include-add',{id:includeProject,main_hash:includeInventory.main_hash,files,removed:removals,acknowledged:true});
     }
     $('include-dialog').close();includeInventory=null;includeUploads=[];updatePickerStatus();invalidateProjectStats();render();msg(translated(removals.length?'include_sync_saved':uploads.length&&uploads.every(x=>x.folder==='Lib')?'include_lib_saved':'include_saved'));
   }catch(error){$('include-warning').textContent=localizeIncludeError(error.message);$('include-warning').hidden=false}
   finally{includeBusy=false;updateIncludePreview()}
 });
 $('export-project').addEventListener('click',event=>{if(projectSelectionPending)event.preventDefault()});
 $('preview-project').addEventListener('click',()=>{if(!projectSelectionPending)void openMap()});
 window.addEventListener('keydown',event=>{
   if(document.querySelector('dialog[open]'))return;
   if(event.key==='Escape'&&document.body.classList.contains('map-active')&&!$('switch-managed-dialog').open)leaveMap();
 });
 window.addEventListener('message',event=>{
   // Opaque iframe origin: never trust event.origin; source must be the
   // currently displayed Map. Only the narrow hotkey-write case below may write.
   if(event.source!==$('preview-frame').contentWindow || !previewProject)return;
   if(!event.data || event.data.app!=='AutoHotkeyMap')return;
   // The old document is visible during a quiet reload, but must not
   // issue writes or navigation using its stale source inventory.
   if($('preview-frame').inert)return;
   // A v2 frame may write ONLY the explicitly allowlisted, version-specific
   // managed operations. Output events still require physical-key resolution,
   // source/layout SHA-256, stage validation and rollback on the server.
   if(items.some(p=>p.id===previewProject&&p.family==='v2') &&
      !['native-remap-write','visual-output-write','visual-layer-write','home','app-exit','managed-restart','managed-runtime-toggle','map-refresh','preferences','session-change','auto-restart-change','highlight-outputs-change','hotkey-view-change','preset-browse','layout-create-write','layout-write','layout-delete-write','device-select-write','snippet-write','v2-snippet-write','v2-hotkey-write','v2-file-hotkey-write','v2-static-hotkey-write','v2-file-create','keymap-output-write','source-open','project-folder-open','context-apps-request','new-context-request','editor-choose','editor-reset','ahk-choose','ahk-reset'].includes(event.data.action))return;
   if(event.data.action==='preset-browse'){
     const {kind,request_id}=event.data,frame=event.source,project=previewProject;
     if(!['app','file','folder'].includes(kind)||typeof request_id!=='string'||!/^[-a-zA-Z0-9_]{1,128}$/.test(request_id))return;
     const reply=result=>{
       if(!closed&&previewProject===project&&frame===$('preview-frame').contentWindow&&!$('preview-frame').inert)
         frame.postMessage({app:'AutoHotkeyMap',action:'preset-browse-result',request_id,...result},'*');
     };
     if(closed||projectSelectionPending||hotkeyWritePending){reply({failed:true});return;}
     void post('projects/preset-browse',{kind}).then(ack=>reply(ack.project)).catch(()=>reply({failed:true}));
     return;
   }
   if(event.data.action==='native-remap-write'){
     const p=event.data.params,projectId=previewProject,frameWindow=$('preview-frame').contentWindow;
     if(!p||typeof p!=='object'||!/^[-A-Za-z0-9_]{1,128}$/.test(p.request_id||''))return;
     const respond=(ok,message)=>{if(previewProject===projectId&&frameWindow===$('preview-frame').contentWindow)frameWindow.postMessage({app:'AutoHotkeyMap',action:'native-remap-result',request_id:p.request_id,ok,message},'*');};
     if(closed||projectSelectionPending||layerPolicyWritePending||hotkeyWritePending||snippetWritePending||layoutWritePending||keymapWritePending){respond(false,'An operation is already in progress.');return;}
     keymapWritePending=true;
     (async()=>{try{const {request_id,...request}=p;await post('projects/native-remap-write',{...request,id:projectId});if(previewProject===projectId&&frameWindow===$('preview-frame').contentWindow)pendingLayoutTab=Object.hasOwn(request,'control_id')?'mouse':'keyboard';respond(true,'');}catch(error){respond(false,String(error.message||error).slice(0,320));}finally{keymapWritePending=false;}})();return;
   }
   if(event.data.action==='visual-output-write'){
     const p=event.data.params,projectId=previewProject,frameWindow=$('preview-frame').contentWindow;
     if(!p||typeof p!=='object'||!/^[-A-Za-z0-9_]{1,128}$/.test(p.request_id||''))return;
     const respond=(ok,message)=>{if(previewProject===projectId&&frameWindow===$('preview-frame').contentWindow)frameWindow.postMessage({app:'AutoHotkeyMap',action:'visual-output-result',request_id:p.request_id,ok,message},'*');};
     if(closed||projectSelectionPending||layerPolicyWritePending||hotkeyWritePending||snippetWritePending||layoutWritePending||keymapWritePending){respond(false,'An operation is already in progress.');return;}
     keymapWritePending=true;
     (async()=>{try{const {request_id,...request}=p;await post('projects/visual-output-write',{...request,id:projectId});respond(true,'');}catch(error){respond(false,String(error.message||error).slice(0,320));}finally{keymapWritePending=false;}})();return;
   }
   if(event.data.action==='visual-layer-write'){
     const p=event.data.params,projectId=previewProject,frameWindow=$('preview-frame').contentWindow;
     if(!p||typeof p!=='object'||!/^[-A-Za-z0-9_]{1,128}$/.test(p.request_id||''))return;
     const respond=(ok,state)=>{if(previewProject===projectId&&frameWindow===$('preview-frame').contentWindow)frameWindow.postMessage({app:'AutoHotkeyMap',action:'visual-layer-result',request_id:p.request_id,ok,state},'*');};
     if(closed||projectSelectionPending||layerPolicyWritePending||hotkeyWritePending||snippetWritePending||layoutWritePending||keymapWritePending){respond(false,null);return;}
     layerPolicyWritePending=true;
     (async()=>{try{
       const {request_id,...request}=p;
       const result=await post('projects/visual-layer-write',{...request,id:projectId});
       respond(true,result.project);
     }catch(error){respond(false,null);}finally{layerPolicyWritePending=false;}})();return;
   }
   if(event.data.action==='app-exit'){requestExit();return;}
   if(['managed-restart','managed-runtime-toggle','map-refresh'].includes(event.data.action)){
     if(managedBusy||projectSelectionPending||closed||hotkeyWritePending||snippetWritePending||layoutWritePending||keymapWritePending||layerPolicyWritePending||editorSelectionBusy||ahkSelectionBusy||$('map-view').classList.contains('map-is-loading'))return;
     const pid=previewProject, frame=$('preview-frame'), tab=event.data.tab;
     if(event.data.action==='map-refresh'){
       invalidateProjectStats();
       pendingLayoutTab=['keyboard','mouse','snippets'].includes(tab)?tab:null;
       const quiet=tab==='snippets'&&event.data.quiet===true;
       $('map-view').classList.toggle('map-is-quiet-loading',quiet);
       frame.inert=quiet;
       $('map-loading').hidden=quiet;
       startMapLoadWatchdog();$('map-view').classList.add('map-is-loading');
       frame.src=`project-preview/${encodeURIComponent(pid)}?lang=${encodeURIComponent($('language').value)}&reload=${Date.now()}`;
     }else if(event.data.action==='managed-restart'){
       if(managedState.state==='running'&&managedState.project_id===pid)void tileManagedAction(pid,'restart');
     }else void tileManagedAction(pid,'runtime');
     return;
   }
   // E2: the original process/context modal is restored for both families.
   // A request is bound to the currently mounted preview project, never to
   // an ID supplied by an iframe of opaque origin.
   if(event.data.action==='context-apps-request'||event.data.action==='new-context-request'){
     const frameWindow=$('preview-frame').contentWindow,projectId=previewProject;
     const create=event.data.action==='new-context-request';
     const params=create?event.data.params:event.data;
     const requestId=params?.request_id;
     if(typeof requestId!=='string'||!/^[A-Za-z0-9_-]{1,128}$/.test(requestId))return;
     const replyAction=create?'new-context-result':'context-apps-result';
     const reply=(data)=>{
       if(previewProject===projectId&&frameWindow===$('preview-frame').contentWindow)
         frameWindow.postMessage({app:'AutoHotkeyMap',action:replyAction,
           request_id:requestId,...data},'*');
     };
     if(projectSelectionPending||!items.some(p=>p.id===projectId&&p.state==='ready'&&
        (p.family==='v1'||p.family==='v2'))){
       reply({ok:false,message:translated('context_not_ready')});return;
     }
     if(create){
       if(typeof params.exe!=='string'||typeof params.name!=='string'||
          !/^[a-f0-9]{64}$/.test(params.main_hash||'')){
         reply({ok:false,message:translated('context_invalid_request')});return;
       }
       void post('projects/context-create',{id:projectId,exe:params.exe,
         name:params.name,main_hash:params.main_hash,acknowledged:true})
         .then(result=>{
           reply({ok:true,message:translated('context_created'),file:result.project.file});
           // Creating a context must not launch the editor. The existing
           // "Open existing file" button still uses the explicit source opener.
         }).catch(error=>{
           const detail=String(error.message||error).slice(0,800);
           const known=/context already exists/i.test(detail);
           reply({ok:false,message:known?translated('context_already_exists'):
             translated('context_create_failed')+' '+localizeV1HotkeyError(detail)});
         });
     }else{
       void post('projects/context-apps',{id:projectId})
         .then(result=>reply({ok:true,apps:result.project.apps,
                              main_hash:result.project.main_hash,message:''}))
         .catch(error=>reply({ok:false,message:translated('context_list_failed')+
            ' '+localizeV1HotkeyError(String(error.message||error).slice(0,800))}));
     }
     return;
   }
   if(event.data.action==='editor-choose'||event.data.action==='editor-reset'){
     if(editorSelectionBusy||ahkSelectionBusy)return;
     editorSelectionBusy=true;
     const frameWindow=$('preview-frame').contentWindow;
     const action=event.data.action;
     (async()=>{
       try{
         const result=await post(action==='editor-choose'?'settings/editor-choose':'settings/editor-reset',{});
         if(result.project.cancelled!==true)editorName=result.project.editor_name||null;
         if(frameWindow===$('preview-frame').contentWindow)frameWindow.postMessage({
           app:'AutoHotkeyMap',action:'editor-status',editorName,cancelled:result.project.cancelled===true},'*');
       }catch(error){
         if(frameWindow===$('preview-frame').contentWindow)frameWindow.postMessage({
           app:'AutoHotkeyMap',action:'editor-status',editorName,error:String(error.message||error).slice(0,320)},'*');
       }finally{editorSelectionBusy=false}
     })();
     return;
   }
   if(event.data.action==='ahk-choose'||event.data.action==='ahk-reset'){
     const family=event.data.family;
     if(!['v1','v2'].includes(family)||ahkSelectionBusy||editorSelectionBusy)return;
     ahkSelectionBusy=true;
     const frameWindow=$('preview-frame').contentWindow;
     (async()=>{
       try{
         const endpoint=event.data.action==='ahk-choose'?'settings/ahk-choose':'settings/ahk-reset';
         const result=await post(endpoint,{family});
         if(result.project.cancelled!==true)ahkNames[family]=result.project.name||null;
         if(frameWindow===$('preview-frame').contentWindow)frameWindow.postMessage({
           app:'AutoHotkeyMap',action:'ahk-status',family,name:ahkNames[family],
           cancelled:result.project.cancelled===true},'*');
       }catch(error){
         if(frameWindow===$('preview-frame').contentWindow)frameWindow.postMessage({
           app:'AutoHotkeyMap',action:'ahk-status',family,name:ahkNames[family],
           error:String(error.message||error).slice(0,320)},'*');
       }finally{ahkSelectionBusy=false}
     })();
     return;
   }
   if(event.data.action==='project-folder-open'){
     // Only the currently mounted, ready project can be opened; ignore any
     // iframe-supplied IDs/paths. Never send a project path to the browser.
     const projectId=previewProject;
     if(projectSelectionPending||!items.some(x=>x.id===projectId&&x.state==='ready'))return;
     post('projects/open-folder',{id:projectId}).catch(err=>msg(err.message,true));
     return;
   }
   if(event.data.action==='source-open'){
     const file=event.data.file;
     if(typeof file!=='string'||file.length>300||!(/^(?:AHK\/(?:[A-Za-z0-9_. -]+\/){0,5}[A-Za-z0-9_. -]+\.ahk|AutoHotkey_Main\.AHK)$/i.test(file)))return;
     const projectId=previewProject;
     // The active iframe is already origin/source-checked above. No editor
     // executable or path outside this registered project can be requested.
     const line=event.data.line;
     if(line!==undefined&&(!Number.isSafeInteger(line)||line<1||line>2147483647))return;
     const payload={id:projectId,file};
     if(line!==undefined)payload.line=line;
     post('projects/open-source',payload).catch(err=>msg(err.message,true));
     return;
   }
   if(event.data.action==='v1-file-create'||event.data.action==='v2-file-create'){
     const p=event.data.params,projectId=previewProject;
     const family=event.data.action==='v1-file-create'?'v1':'v2';
     const frameWindow=$('preview-frame').contentWindow;
     if(!p||typeof p!=='object'||Array.isArray(p)||
       !/^[A-Za-z0-9_-]{1,128}$/.test(p.request_id||'')||
       !items.some(x=>x.id===projectId&&x.family===family&&x.state==='ready'))return;
     const respond=(ok,message)=>{
       if(previewProject===projectId&&frameWindow===$('preview-frame').contentWindow)
         frameWindow.postMessage({app:'AutoHotkeyMap',action:'hotkey-result',request_id:p.request_id,ok,message},'*');
     };
     if(hotkeyWritePending||snippetWritePending||layoutWritePending||keymapWritePending||layerPolicyWritePending){
        respond(false,'An operation is already in progress.');return;
     }
     hotkeyWritePending=true;
     (async()=>{
       try{await post(family==='v2'?'projects/v2-file-create':'projects/v1-file-create',{id:projectId,folder:p.folder,name:p.name,
          main_sha256:p.main_sha256,include:p.include});respond(true,'');}
       catch(error){respond(false,(family==='v1'?localizeV1HotkeyError(String(error.message||error)):String(error.message||error)).slice(0,320));}
       finally{hotkeyWritePending=false;}
     })();return;
   }
   if(event.data.action==='v2-static-hotkey-write'){
     const p=event.data.params,projectId=previewProject;
     const frameWindow=$('preview-frame').contentWindow;
     if(!p||typeof p!=='object'||Array.isArray(p)||
       !/^[A-Za-z0-9_-]{1,128}$/.test(p.request_id||'')||
       !items.some(x=>x.id===projectId&&x.family==='v2'&&x.state==='ready'))return;
     const respond=(ok,message)=>{
       if(previewProject===projectId&&frameWindow===$('preview-frame').contentWindow)
         frameWindow.postMessage({app:'AutoHotkeyMap',action:'hotkey-result',
           request_id:p.request_id,ok,message},'*');
     };
     if(hotkeyWritePending||snippetWritePending||layoutWritePending||keymapWritePending||layerPolicyWritePending){
       respond(false,translated('hotkey_error_busy'));return;
     }
     const request={id:projectId,op:p.op,file:p.file,line:p.line,
        main_sha256:p.main_sha256,source_sha256:p.source_sha256,
        block_sha256:p.block_sha256,code:p.code};
     hotkeyWritePending=true;
     (async()=>{
       try{await post('projects/v2-static-hotkey-write',request);respond(true,'');}
       catch(error){respond(false,localizeV1HotkeyError(String(error.message||error)).slice(0,800));}
       finally{hotkeyWritePending=false;}
     })();return;
   }
   if(event.data.action==='v2-file-hotkey-write'){
     const p=event.data.params,projectId=previewProject;
     const frameWindow=$('preview-frame').contentWindow;
     if(!p||typeof p!=='object'||Array.isArray(p)||
       !/^[A-Za-z0-9_-]{1,128}$/.test(p.request_id||'')||
       !items.some(x=>x.id===projectId&&x.family==='v2'&&x.state==='ready'))return;
     const respond=(ok,message)=>{
       if(previewProject===projectId&&frameWindow===$('preview-frame').contentWindow)
         frameWindow.postMessage({app:'AutoHotkeyMap',action:'hotkey-result',
           request_id:p.request_id,ok,message},'*');
     };
     if(hotkeyWritePending||snippetWritePending||layoutWritePending||keymapWritePending||layerPolicyWritePending){
       respond(false,translated('hotkey_error_busy'));return;
     }
     const fields=['op','main_sha256','file','source_sha256','folder','name','include','context','code','action_name','old_trigger'];
     const request={id:projectId};
     for(const field of fields)if(Object.hasOwn(p,field))request[field]=p[field];
     hotkeyWritePending=true;
     (async()=>{
       try{await post('projects/v2-file-hotkey-write',request);respond(true,'');}
       catch(error){respond(false,localizeV1HotkeyError(String(error.message||error)).slice(0,800));}
       finally{hotkeyWritePending=false;}
     })();return;
   }
   if(event.data.action==='v2-hotkey-write'){
     const p=event.data.params,frameWindow=$('preview-frame').contentWindow,projectId=previewProject;
     if(!p||typeof p!=='object'||Array.isArray(p)||
        typeof p.request_id!=='string'||!/^[a-zA-Z0-9_-]{1,128}$/.test(p.request_id))return;
     if(hotkeyWritePending||snippetWritePending||layoutWritePending||keymapWritePending||layerPolicyWritePending){
       frameWindow.postMessage({app:'AutoHotkeyMap',action:'hotkey-result',request_id:p.request_id,
         ok:false,message:translated('hotkey_error_busy')},'*');return;
     }
     hotkeyWritePending=true;
     (async()=>{
       try{
         await post('projects/v2-hotkey-write',{id:projectId,op:p.op,
          main_sha256:p.main_sha256,source_sha256:p.source_sha256,
          ...(p.old_trigger?{old_trigger:p.old_trigger}:{}),
          ...(p.trigger?{trigger:p.trigger,kind:p.kind,
            ...(p.kind==='code'?{code:p.code}:{text:p.text})}:{})});
         if(previewProject===projectId&&frameWindow===$('preview-frame').contentWindow)
           frameWindow.postMessage({app:'AutoHotkeyMap',action:'hotkey-result',request_id:p.request_id,
             ok:true,message:''},'*');
       }catch(error){
         if(previewProject===projectId&&frameWindow===$('preview-frame').contentWindow)
           frameWindow.postMessage({app:'AutoHotkeyMap',action:'hotkey-result',request_id:p.request_id,
             ok:false,message:localizeV1HotkeyError(String(error.message||error)).slice(0,800)},'*');
       }finally{hotkeyWritePending=false}
     })();return;
   }
   if(event.data.action==='hotkey-write'){
     // The frame has an opaque origin and cannot call the API itself.
     // The parent supplies project identity; iframe-supplied IDs are ignored.
     const params=event.data.params;
     if(!params||typeof params!=='object'||Array.isArray(params))return;
     const requestId=params.request_id;
     if(typeof requestId!=='string'||!/^[a-zA-Z0-9_-]{1,128}$/.test(requestId))return;
     const frameWindow=$('preview-frame').contentWindow;
     const projectId=previewProject;
     if(hotkeyWritePending||snippetWritePending||layoutWritePending||keymapWritePending||layerPolicyWritePending){
       frameWindow.postMessage({app:'AutoHotkeyMap',action:'hotkey-result',request_id:requestId,ok:false,message:translated('hotkey_error_busy')},'*');
       return;
     }
     // Explicit field selection: no arbitrary paths, user IDs or command names.
     const request={id:projectId,op:params.op,file:params.file,
       start_line:params.start_line,end_line:params.end_line,
       source_hash:params.source_hash,source_file_hash:params.source_file_hash};
     if(params.op==='edit'||params.op==='add'||params.op==='add-new'){
       request.payload=params.payload;
       request.action_name=params.action_name;
     }
     if(params.op==='add'||params.op==='add-new')request.context=params.context;
     if(params.op==='add-new'){
       request.folder=params.folder;
       request.name=params.name;
       request.include=params.include;
       request.main_source_hash=params.main_source_hash;
     }
     hotkeyWritePending=true;
     (async()=>{
       try{
         await post('projects/hotkey-write',request);
         if(previewProject===projectId && frameWindow===$('preview-frame').contentWindow)
           frameWindow.postMessage({app:'AutoHotkeyMap',action:'hotkey-result',request_id:requestId,ok:true,message:translated('hotkey_saved')},'*');
       }catch(error){
         if(previewProject===projectId && frameWindow===$('preview-frame').contentWindow)
           frameWindow.postMessage({app:'AutoHotkeyMap',action:'hotkey-result',request_id:requestId,ok:false,message:localizeV1HotkeyError(String(error.message||error)).slice(0,800)},'*');
       }finally{hotkeyWritePending=false}
     })();
     return;
   }
   if(event.data.action==='keymap-output-write'){
     const params=event.data.params;
     if(!params||typeof params!=='object'||Array.isArray(params))return;
     const requestId=params.request_id;
     if(typeof requestId!=='string'||!/^[a-zA-Z0-9_-]{1,128}$/.test(requestId))return;
     const frameWindow=$('preview-frame').contentWindow;
     const projectId=previewProject;
     if(hotkeyWritePending||snippetWritePending||layoutWritePending||keymapWritePending||layerPolicyWritePending){
       frameWindow.postMessage({app:'AutoHotkeyMap',action:'keymap-output-result',request_id:requestId,
         ok:false,message:'An operation is already in progress.'},'*');return;
     }
     keymapWritePending=true;
     (async()=>{
       try{
         const isV2=items.some(p=>p.id===projectId&&p.family==='v2'&&p.state==='ready');
         if(params.family!==(isV2?'v2':'v1'))throw Error('AHK family changed; reopen the Map');
         const result=await post(isV2?'projects/v2-keymap-output-write':'projects/keymap-output-write',{
           id:projectId,physical_id:params.physical_id,keyboard_id:params.keyboard_id,
           keyboard_layout_hash:params.keyboard_layout_hash,
           source_file_hash:params.source_file_hash,payload:params.payload,
           ...(isV2?{main_sha256:params.main_sha256,
             custom_sha256:params.custom_sha256,custom_layer_sha256:params.custom_layer_sha256}:{})
         });
         if(previewProject===projectId&&frameWindow===$('preview-frame').contentWindow)
           frameWindow.postMessage({app:'AutoHotkeyMap',action:'keymap-output-result',request_id:requestId,
             ok:true,message:'',
             new_hash:result.project?.hashes?.['AHK/Features/KeymapsData.ahk']},'*');
       }catch(error){
         if(previewProject===projectId&&frameWindow===$('preview-frame').contentWindow)
           frameWindow.postMessage({app:'AutoHotkeyMap',action:'keymap-output-result',request_id:requestId,
             ok:false,message:String(error.message||error).slice(0,320)},'*');
       }finally{keymapWritePending=false}
     })();
     return;
   }
   const hotstringErrorText=error=>{const raw=String(error.message||error);const labels={"Original snippet helper template is unavailable":"Original hotstring helper template is unavailable","Legacy snippet editor contract has changed":"Legacy hotstring editor contract has changed","Unsupported snippet operation":"Unsupported hotstring operation","Invalid or empty snippet content":"Invalid or empty hotstring content","Original snippet not found; reopen the Map":"Original hotstring not found; reopen the Map","Snippet trigger already exists":"Hotstring trigger already exists","Candidate snippet ownership could not be verified":"Candidate hotstring ownership could not be verified","Requested snippet section was not preserved":"Requested hotstring section was not preserved","SNIPPETS is reserved for the file title":"SNIPPETS is reserved for the file title (Snippets.ahk)","Candidate snippet spans or section order changed unexpectedly":"Candidate hotstring spans or section order changed unexpectedly","Snippet source or dependencies changed; reopen the Map":"Hotstring source or dependencies changed; reopen the Map","Main changed since snippet preview":"Main changed since hotstring preview","This snippet source requires manual editing":"This hotstring source requires manual editing","Uploaded snippet file requires manual editing":"Uploaded hotstring file requires manual editing","Snippet source or Main changed; reopen the Map":"Hotstring source or Main changed; reopen the Map","Invalid external snippet request":"Invalid external hotstring request","Missing snippet content":"Missing hotstring content","Invalid snippet content":"Invalid hotstring content"};return Object.hasOwn(labels,raw)?labels[raw]:raw;};
   if(event.data.action==='v2-snippet-write'){
     if(!items.some(p=>p.id===previewProject&&p.family==='v2'&&p.state==='ready'))return;
     const params=event.data.params;
     if(!params||typeof params!=='object'||Array.isArray(params))return;
     const requestId=params.request_id;
     if(typeof requestId!=='string'||!/^[a-zA-Z0-9_-]{1,128}$/.test(requestId))return;
     const frameWindow=$('preview-frame').contentWindow,projectId=previewProject;
     if(snippetWritePending||hotkeyWritePending||layoutWritePending||keymapWritePending||layerPolicyWritePending){
       frameWindow.postMessage({app:'AutoHotkeyMap',action:'snippet-result',request_id:requestId,ok:false,message:'An operation is already in progress.'},'*');return;
     }
     // AHK v2 has its OWN validator and writer, never v1 snippet-write.
     // No paths or interpreter executables are accepted from the iframe.
     const request={id:projectId,op:params.op,main_sha256:params.main_sha256,
       abbreviation:params.abbreviation};
     for(const key of ['replacement','source_sha256','new_abbreviation','section','canonical_sha256','kind','require_ending'])
       if(Object.hasOwn(params,key))request[key]=params[key];
     snippetWritePending=true;
     (async()=>{
       try{
         const response=await post('projects/v2-hotstring-write',request);
         if(previewProject===projectId&&frameWindow===$('preview-frame').contentWindow){
           const hashes=response.project?.hashes||{};
           frameWindow.postMessage({app:'AutoHotkeyMap',action:'snippet-result',request_id:requestId,
             ok:true,message:'Managed AHK v2 hotstring saved and validated.',
             new_hash:hashes['AHK/Features/Hotstrings.ahk']||hashes['AHK/Features/Snippets.ahk'],
             migrated:Object.hasOwn(hashes,'AHK/Features/MapV2Snippets.ahk'),
             main_sha256:hashes['AHK/Main.ahk']||params.main_sha256},'*');
         }
       }catch(error){
         if(previewProject===projectId&&frameWindow===$('preview-frame').contentWindow)
           frameWindow.postMessage({app:'AutoHotkeyMap',action:'snippet-result',request_id:requestId,
             ok:false,message:hotstringErrorText(error).slice(0,320)},'*');
       }finally{snippetWritePending=false}
     })();
     return;
   }
   if(event.data.action==='snippet-write'){
     const params=event.data.params;
     if(!params||typeof params!=='object'||Array.isArray(params))return;
     const requestId=params.request_id;
     if(typeof requestId!=='string'||!/^[a-zA-Z0-9_-]{1,128}$/.test(requestId))return;
     const frameWindow=$('preview-frame').contentWindow;
     const projectId=previewProject;
     if(snippetWritePending||hotkeyWritePending||layoutWritePending||layerPolicyWritePending){
       frameWindow.postMessage({app:'AutoHotkeyMap',action:'snippet-result',request_id:requestId,ok:false,message:'An operation is already in progress.'},'*');
       return;
     }
     // External snippets use a bounded, independently verified source path.
     // Project identity and interpreter still belong to the parent/backend.
     const external=typeof params.source==='string';
     if(!external&&items.some(p=>p.id===projectId&&p.family==='v2'))return;
     const request=external?{id:projectId,op:params.op,source_file_hash:params.source_file_hash,
       source:params.source,main_sha256:params.main_sha256,old_trigger:params.old_trigger,
       trigger:params.trigger,kind:params.kind,content:params.content,require_ending:params.require_ending}:
       {id:projectId,op:params.op,source_file_hash:params.source_file_hash,
       old_trigger:params.old_trigger,section:params.section,trigger:params.trigger,
       kind:params.kind,content:params.content,options:params.options};
     snippetWritePending=true;
     (async()=>{
       try{
         const response=await post('projects/snippet-write',request);
         const hashes=response.project?.hashes||{};
         const newHash=external?hashes[request.source]:(hashes['AHK/Features/Hotstrings.ahk']||hashes['AHK/Features/Snippets.ahk']);
         if(previewProject===projectId&&frameWindow===$('preview-frame').contentWindow)
           frameWindow.postMessage({app:'AutoHotkeyMap',action:'snippet-result',request_id:requestId,
             ok:true,message:'Hotstring saved and validated.',new_hash:newHash},'*');
       }catch(error){
         if(previewProject===projectId&&frameWindow===$('preview-frame').contentWindow)
           frameWindow.postMessage({app:'AutoHotkeyMap',action:'snippet-result',request_id:requestId,
             ok:false,message:hotstringErrorText(error).slice(0,320)},'*');
       }finally{snippetWritePending=false}
     })();
     return;
   }
   if(event.data.action==='layout-write'){
     const params=event.data.params;
     if(!params||typeof params!=='object'||Array.isArray(params))return;
     const requestId=params.request_id;
     if(typeof requestId!=='string'||!/^[a-zA-Z0-9_-]{1,128}$/.test(requestId))return;
     const frameWindow=$('preview-frame').contentWindow;
     const projectId=previewProject;
     if(hotkeyWritePending||snippetWritePending||layoutWritePending||keymapWritePending||layerPolicyWritePending){
       frameWindow.postMessage({app:'AutoHotkeyMap',action:'layout-result',request_id:requestId,
         ok:false,message:'An operation is already in progress.'},'*');return;
     }
     const request={id:projectId,kind:params.kind,mode:params.mode,
       source_id:params.source_id,source_hash:params.source_hash,payload:params.payload};
     layoutWritePending=true;
     (async()=>{
       try{
         await post('projects/layout-write',request);
         if(previewProject===projectId && (params.kind==='keyboard'||params.kind==='mouse'))
           pendingLayoutTab=params.kind;
         if(previewProject===projectId&&frameWindow===$('preview-frame').contentWindow)
           frameWindow.postMessage({app:'AutoHotkeyMap',action:'layout-result',request_id:requestId,
             ok:true,message:'Layout saved and validated.'},'*');
       }catch(error){
         if(previewProject===projectId&&frameWindow===$('preview-frame').contentWindow)
           frameWindow.postMessage({app:'AutoHotkeyMap',action:'layout-result',request_id:requestId,
             ok:false,message:String(error.message||error).slice(0,320)},'*');
       }finally{layoutWritePending=false}
     })();
     return;
   }
   if(event.data.action==='layout-delete-write'){
     const params=event.data.params;
     if(!params||typeof params!=='object'||Array.isArray(params))return;
     const requestId=params.request_id;
     if(typeof requestId!=='string'||!/^[a-zA-Z0-9_-]{1,128}$/.test(requestId))return;
     const frameWindow=$('preview-frame').contentWindow;
     const projectId=previewProject;
     if(hotkeyWritePending||snippetWritePending||layoutWritePending||keymapWritePending||layerPolicyWritePending){
       frameWindow.postMessage({app:'AutoHotkeyMap',action:'layout-result',request_id:requestId,
         ok:false,message:'An operation is already in progress.'},'*');return;
     }
     layoutWritePending=true;
     (async()=>{
       try{
         await post('projects/layout-remove',{id:projectId,kind:params.kind,
           layout_id:params.layout_id,source_hash:params.source_hash,
           expected_active_id:params.expected_active_id??null});
         if(previewProject===projectId&&(params.kind==='keyboard'||params.kind==='mouse'))
           pendingLayoutTab=params.kind;
         if(previewProject===projectId&&frameWindow===$('preview-frame').contentWindow)
           frameWindow.postMessage({app:'AutoHotkeyMap',action:'layout-result',request_id:requestId,
             ok:true,message:translated('layout_deleted')},'*');
       }catch(error){
         if(previewProject===projectId&&frameWindow===$('preview-frame').contentWindow)
           frameWindow.postMessage({app:'AutoHotkeyMap',action:'layout-result',request_id:requestId,
             ok:false,message:String(error.message||error).slice(0,320)},'*');
       }finally{layoutWritePending=false}
     })();
     return;
   }
   if(event.data.action==='layout-create-write'){
     const params=event.data.params;
     if(!params||typeof params!=='object'||Array.isArray(params))return;
     const requestId=params.request_id;
     if(typeof requestId!=='string'||!/^[a-zA-Z0-9_-]{1,128}$/.test(requestId))return;
     const frameWindow=$('preview-frame').contentWindow;
     const projectId=previewProject;
     if(hotkeyWritePending||snippetWritePending||layoutWritePending||keymapWritePending||layerPolicyWritePending){
       frameWindow.postMessage({app:'AutoHotkeyMap',action:'layout-result',request_id:requestId,
         ok:false,message:'An operation is already in progress.'},'*');return;
     }
     layoutWritePending=true;
     (async()=>{
       try{
         const request={id:projectId,kind:params.kind,template_id:params.template_id,
           template_hash:params.template_hash,profile_id:params.profile_id,modifier_style:params.modifier_style,
           name:params.name,layout_id:params.layout_id,payload:params.payload};
         await post('projects/layout-create',request);
         if(previewProject===projectId && (params.kind==='keyboard'||params.kind==='mouse'))
           pendingLayoutTab=params.kind;
         if(previewProject===projectId&&frameWindow===$('preview-frame').contentWindow)
           frameWindow.postMessage({app:'AutoHotkeyMap',action:'layout-result',request_id:requestId,
             ok:true,message:'Project layout created and activated.'},'*');
       }catch(error){
         if(previewProject===projectId&&frameWindow===$('preview-frame').contentWindow)
           frameWindow.postMessage({app:'AutoHotkeyMap',action:'layout-result',request_id:requestId,
             ok:false,message:String(error.message||error).slice(0,320)},'*');
       }finally{layoutWritePending=false}
     })();
     return;
   }
   if(event.data.action==='device-select-write'){
     const params=event.data.params;
     if(!params||typeof params!=='object'||Array.isArray(params))return;
     const requestId=params.request_id;
     if(typeof requestId!=='string'||!/^[a-zA-Z0-9_-]{1,128}$/.test(requestId))return;
     const frameWindow=$('preview-frame').contentWindow;
     const projectId=previewProject;
     if(hotkeyWritePending||snippetWritePending||layoutWritePending||keymapWritePending||layerPolicyWritePending){
       frameWindow.postMessage({app:'AutoHotkeyMap',action:'device-select-result',request_id:requestId,
         ok:false,message:'An operation is already in progress.'},'*');return;
     }
     layoutWritePending=true;
     (async()=>{
       try{
         await post('projects/device-select',{id:projectId,kind:params.kind,
           layout_id:params.layout_id,expected_id:params.expected_id});
         if(previewProject===projectId&&(params.kind==='keyboard'||params.kind==='mouse')){
           pendingLayoutTab=params.kind;
           pendingLayoutEdit=params.resume_edit===true ? params.kind : null;
         }
         if(previewProject===projectId&&frameWindow===$('preview-frame').contentWindow)
           frameWindow.postMessage({app:'AutoHotkeyMap',action:'device-select-result',request_id:requestId,
             ok:true,message:'Active project device updated.'},'*');
       }catch(error){
         if(previewProject===projectId&&frameWindow===$('preview-frame').contentWindow)
           frameWindow.postMessage({app:'AutoHotkeyMap',action:'device-select-result',request_id:requestId,
             ok:false,message:String(error.message||error).slice(0,320)},'*');
       }finally{layoutWritePending=false}
     })();
     return;
   }
   if(event.data.action==='preferences'){
     const lang=event.data.language, font=event.data.codeFont;
     if(!LANGS.includes(lang)||!FONT_KEYS.includes(font))return;
     currentCodeFont=font;
     try{localStorage.setItem(PREF_KEY,font)}catch(_){}
     if(lang!==$('language').value)language(lang).then(persistPreferences);
     else persistPreferences();
     return;
   }
   if(event.data.action==='hotkey-view-change'){
     const view=event.data.view;
     if(closed||quitting||!['body','source'].includes(view))return;
     hotkeyView=view;
     // Keep rapid toggles in order, even during navigation to another project.
     hotkeyViewQueue=hotkeyViewQueue.then(()=>post('settings/hotkey-view',{view}))
       .catch(error=>msg(error.message,true));
     return;
   }
   if(event.data.action==='highlight-outputs-change'){
     if(typeof event.data.enabled!=='boolean')return;
     (async()=>{try{const r=await post('settings/highlight-outputs',{enabled:event.data.enabled});highlightOutputs=r.project.highlight_outputs!==false;}catch(error){msg(error.message,true)}finally{sendMapPreferences()}})();
     return;
   }
   if(event.data.action==='auto-restart-change'){
     if(typeof event.data.enabled!=='boolean')return;
     (async()=>{
       try{
         const response=await post('settings/auto-restart',{enabled:event.data.enabled});
         autoRestartMain=response.project.auto_restart_main===true;
         sendMapPreferences();
       }catch(error){msg(error.message,true);sendMapPreferences()}
     })();
     return;
   }
   if(event.data.action==='session-change'){
     if(typeRestore(event.data.restoreSession)===null)return;
     (async()=>{
       try{
         const value=event.data.restoreSession;
         const result=await queueSessionUpdate({
           restore_session:value, ...(previewProject?{last_view:'project',last_project_id:previewProject}:{})
         });
         restoreSession=result.project.restore_session;
         lastSessionProject=result.project.last_project_id;
         lastSessionView=result.project.last_view;
         sendMapPreferences();
       }catch(error){msg(error.message,true);sendMapPreferences()}
     })();
     return;
   }
   if(event.data.action==='home'&&!editorSelectionBusy&&!ahkSelectionBusy)leaveMap();
 });
 function typeRestore(value){return typeof value==='boolean'?value:null}
 function updateDeleteLabel(){
   const label=document.querySelector('label[for="delete-name"]');
   label.replaceChildren(document.createTextNode(translated('delete_confirm_label')));
   if(deletingName!==null){const hint=document.createElement('span');hint.className='delete-name-hint';hint.textContent=` (${deletingName})`;label.append(hint)}
 }
 let forgettingUnavailable=false;
 function openDelete(entry,forget=false){
   if(projectSelectionPending||managedBusy||closed||!entry)return;
   forgettingUnavailable=forget;
   deletingId=entry.id;deletingName=entry.name;updateDeleteLabel();
   const fields=[['delete-title',forget?'forget_project':'delete_project'],['delete-description',forget?'forget_warning':'delete_warning'],['delete-confirm',forget?'forget_confirm':'delete_confirm']];
   for(const [id,key] of fields){$(id).dataset.i18n=key;$(id).textContent=translated(key)}
   $('delete-name').value='';$('delete-confirm').disabled=true;$('delete-warning').hidden=true;
   openDialog('delete-dialog');
 }
 $('delete-project').addEventListener('click',()=>openDelete(items.find(p=>p.id===selected&&p.state==='ready')));
 $('delete-name').addEventListener('input',()=>{
   $('delete-confirm').disabled=$('delete-name').value!==deletingName;
   $('delete-warning').hidden=true;
 });
 $('delete-form').addEventListener('submit',async e=>{
   e.preventDefault();if(!deletingId || $('delete-name').value!==deletingName)return;
   const b=$('delete-confirm');b.disabled=true;
   try{
     const result=await post(forgettingUnavailable?'projects/forget-unavailable':'projects/delete',{id:deletingId,name:deletingName});
     $('delete-dialog').close();deletingId=null;deletingName=null;previewProject=null;
     $('preview-frame').removeAttribute('src');
     await refresh();msg(forgettingUnavailable?translated('forget_done'):result.project.cleanup_pending?translated('delete_cleanup_pending'):translated('delete_done'),!!result.project?.cleanup_pending);
   }catch(err){if(err.message==='PROJECT_DELETE_CONFIRMATION_MISMATCH'){$('delete-warning').textContent=translated('delete_mismatch');$('delete-warning').hidden=false}else msg(err.message,true)}
   finally{b.disabled=$('delete-name').value!==deletingName}
 });
 const modalStartup={create:null,edit:null};let editingProject=null,editInitialStartup=false;
 function localizeStartupError(message){
   if(message==='Windows Startup shortcut is not owned by this Map installation')return translated('windows_startup_foreign_explanation');
   return message;
 }
 function projectSettingsError(message){
   message=localizeStartupError(message);
   if(message==='TRAY_MENU_CONFLICT')return translated('tray_open_map_conflict');
   if(message==='TRAY_MENU_EDITED')return translated('tray_open_map_edited');
   const key= /settings changed|sources changed during settings validation|Managed process changed; reopen/i.test(message)?'project_settings_stale':message==='Invalid tray tooltip setting'?'tray_tooltip_invalid':message==='Tray tooltip must contain at most 127 characters on one line'?'tray_tooltip_length':message==='Enter a custom tray tooltip'?'tray_tooltip_empty':/defines a tray tooltip|Managed tray tooltip was edited manually/i.test(message)?'tray_tooltip_manual':/Unsupported Main encoding for tray tooltip|Unsafe AHK path for tray tooltip/i.test(message)?'tray_tooltip_unsafe':null;
   return key?translated(key):message;
 }
 function settingsError(prefix,message=''){const node=$(prefix+'-settings-error');node.hidden=!message;node.textContent=projectSettingsError(message);}
 function updateProjectFields(prefix){
   const custom=$(prefix+'-tray-mode').value==='custom';$(prefix+'-tray-custom-row').hidden=!custom;$(prefix+'-tray-custom').required=custom;
   const other=modalStartup[prefix]&&(prefix==='create'||modalStartup[prefix]!==editingProject?.id);
   const note=$(prefix+'-startup-note');note.hidden=!($(prefix+'-startup').checked&&other);note.textContent=translated('project_startup_replace');
 }
 function resetProjectFields(prefix,p){
   modalStartup[prefix]=startupProject;$(prefix+'-tray-mode').value=p?.tray_tooltip?.mode||'default';$(prefix+'-tray-custom').value=p?.tray_tooltip?.text||'';
   $(prefix+'-tray-open').checked=prefix==='create'||p?.tray_open_map===true;
   $(prefix+'-startup').checked=!!p&&p.id===startupProject;settingsError(prefix);updateProjectFields(prefix);
 }
 function readTray(prefix){return {mode:$(prefix+'-tray-mode').value,text:$(prefix+'-tray-mode').value==='custom'?$(prefix+'-tray-custom').value:''}}
 for(const prefix of ['create','edit']){
   $(prefix+'-tray-mode').addEventListener('change',()=>updateProjectFields(prefix));$(prefix+'-startup').addEventListener('change',()=>updateProjectFields(prefix));
 }
 $('project-settings').addEventListener('click',async()=>{
   const id=selected;if(!id||startupBusy||managedBusy)return;startupBusy=true;updateManagedPanel();
   try{
     const response=await fetch('status.json',{cache:'no-store'});if(!response.ok)throw Error(translated('action_failed'));
     const fresh=await response.json();const p=fresh.projects?.find(x=>x.id===id&&x.state==='ready');
     if(!p||selected!==id||!p.settings_token||document.querySelector('dialog[open]'))throw Error(translated('action_failed'));
     startupProject=fresh.windows_startup?.project_id||null;editingProject=p;$('rename-value').value=p.name;resetProjectFields('edit',p);editInitialStartup=$('edit-startup').checked;openDialog('rename-dialog');
   }catch(err){msg(err.message,true)}finally{startupBusy=false;updateManagedPanel()}
 });
 $('rename-value').addEventListener('input',()=>{const v=$('rename-value').value;if(nameOccupied(v,editingProject?.id))warnInline('rename-name-warning');else clearWarning('rename-name-warning')});
 async function confirmSettingsRestart(){
   const dialog=$('switch-managed-dialog');$('switch-managed-title').textContent=translated('project_settings_title');$('switch-managed-message').textContent=translated('project_rename_restart');$('switch-managed-confirm').textContent=translated('snapshot_restore_ok');dialog.returnValue='';
   try{return await new Promise(resolve=>{dialog.addEventListener('close',()=>resolve(dialog.returnValue==='confirm'),{once:true});dialog.showModal();$('switch-managed-cancel').focus()})}
   finally{$('switch-managed-title').textContent=translated('switch_confirm_title');$('switch-managed-confirm').textContent=translated('switch_confirm_action')}
 }
 $('rename-dialog').addEventListener('cancel',e=>{if(startupBusy)e.preventDefault()});
 $('wizard').addEventListener('cancel',e=>{if(creatingProject)e.preventDefault()});
 $('rename-form').addEventListener('submit',async e=>{
   e.preventDefault();if(startupBusy||!editingProject)return;
   const p=editingProject,name=$('rename-value').value.trim();if(checkName(name,'rename-name-warning',p.id))return;
   const controls=[...$('rename-form').querySelectorAll('input,select,button')];startupBusy=true;managedBusy=true;managedEpoch++;controls.forEach(c=>c.disabled=true);settingsError('edit');
   try{
     const status=await fetch('status.json',{cache:'no-store'});if(!status.ok)throw Error(translated('action_failed'));const fresh=await status.json();
     const pid=fresh.process?.state==='running'&&fresh.process.project_id===p.id?fresh.process.pid:null;
     const restart=!!pid&&name!==p.name;if(restart&&!await confirmSettingsRestart())return;
     const result=await post('projects/settings',{id:p.id,name,tray_tooltip:readTray('edit'),tray_open_map:$('edit-tray-open').checked,expected_token:p.settings_token,startup_enabled:$('edit-startup').checked===editInitialStartup?null:$('edit-startup').checked,expected_startup_id:modalStartup.edit,expected_pid:pid,restart_confirmed:restart});
     $('rename-dialog').close();await refresh();
     const problems=[localizeStartupError(result.project.startup_error),result.apply?.state==='failed'?result.apply.message:null].filter(Boolean);
     msg(problems.length?((name!==p.name||$('edit-tray-open').checked!==p.tray_open_map||JSON.stringify(readTray('edit'))!==JSON.stringify(p.tray_tooltip))?translated('saved'):translated('windows_startup_failed'))+' — '+problems.join(' — '):result.apply?.state==='pending'?translated('process_manager_save_pending'):translated('saved'),!!problems.length);
   }catch(err){if(err.message==='PROJECT_NAME_TAKEN')warnInline('rename-name-warning');else settingsError('edit',err.message)}
   finally{controls.forEach(c=>c.disabled=false);startupBusy=false;managedBusy=false;managedEpoch++;updateManagedPanel();}
 });
 $('archive-submit').addEventListener('click',async e=>{
   const input=$('archive-file'),file=input.files?.[0];
   if(!file||!file.name.toLowerCase().endsWith('.ahkproj')){msg(translated('import_first'),true);return}
   const b=e.currentTarget;
   if(archiveChecking||archiveImporting||!archiveValid)return;
   const override=$('archive-name').value.trim();
   if($('archive-name').required&&!override){$('archive-name').focus();return}
   if(checkName(override||archiveName,'archive-warning'))return;
   archiveImporting=true;b.disabled=true;input.disabled=true;$('archive-name').disabled=true;
   try{
     const headers=override?{'X-AHKMap-Import-Name':encodeURIComponent(override)}:{};
     await post('projects/import-archive',await file.arrayBuffer(),true,headers);
     $('import-dialog').close();resetArchive();
     await refresh();msg(translated('imported'))
   }catch(err){
     if(err.message==='PROJECT_NAME_TAKEN'){
       archiveRejectedName=physicalName(override||archiveName);setArchiveNameMode(true);$('archive-name').focus()
     }else{msg(err.message,true)}
   }finally{archiveImporting=false;input.disabled=false;$('archive-name').disabled=false;updateArchiveAvailability()}
 });
 // The native Windows folder chooser returns a path; only the existing
 // projects/import-legacy transaction can copy it. Cancellation is a no-op.
 let legacyFolderPickerBusy=false;
 $('legacy-browse-folder').addEventListener('click',async e=>{
   if(legacyFolderPickerBusy||closed)return;
   legacyFolderPickerBusy=true;const b=e.currentTarget;b.disabled=true;
   try{
     const ack=await post('projects/legacy-pick-folder',{});
     if(ack.project?.cancelled)return;
     if(typeof ack.project?.path!=='string'||!ack.project.path.trim())throw Error(translated('legacy_folder_picker_error'));
     $('legacy-path').value=ack.project.path;
     $('legacy-path').dispatchEvent(new Event('input',{bubbles:true}));
   }catch(err){msg(translated('legacy_folder_picker_error')+(err.message?' — '+err.message:''),true)}
   finally{legacyFolderPickerBusy=false;b.disabled=false}
 });
 $('legacy-form').addEventListener('submit',async e=>{
   e.preventDefault();const b=e.submitter||$('legacy-form').querySelector('button[type=submit]');
   const name=$('legacy-name').value.trim();if(checkName(name,'legacy-name-warning'))return;
   b.disabled=true;
   try{
     await post('projects/import-legacy',{path:$('legacy-path').value,name,family:$('legacy-family').value});
     $('import-dialog').close();await refresh();msg(translated('imported'))
   }catch(err){if(err.message==='PROJECT_NAME_TAKEN')warnInline('legacy-name-warning');else msg(err.message,true)}
   finally{b.disabled=false}
 });
 $('language').addEventListener('change',async()=>{if(closed||quitting)return;await language($('language').value);if(closed||quitting)return;await persistPreferences();sendMapPreferences();await refresh()});
 let quitting=false;
 async function quitApp(stopOwnedId=null){
   if(closed||quitting||managedBusy||projectSelectionPending||editorSelectionBusy||ahkSelectionBusy||hotkeyWritePending||snippetWritePending||layoutWritePending||keymapWritePending||layerPolicyWritePending)return;
   quitting=true;
   const b=$('exit');b.disabled=true;$('language').disabled=true;$('home-settings').disabled=true;
   try{
     await hotkeyViewQueue;
     await post(stopOwnedId?'shutdown-managed':'shutdown',stopOwnedId?{id:stopOwnedId,acknowledged:true}:{});
     if($('exit-managed-dialog').open)$('exit-managed-dialog').close();
     // Closing the app is not navigation to Home. Preserve the last view
     // and do not enqueue session or analysis requests after shutdown.
     closed=true;leaveMap(false);$('home-view').hidden=true;$('closed-view').hidden=false;
     document.querySelectorAll('header button, header select, #home-view button').forEach(x=>x.disabled=true);
     $('closed-title').focus();
   }catch(error){
     b.disabled=false;$('language').disabled=false;$('home-settings').disabled=!preferencesInitialized;
     if(stopOwnedId&&$('exit-managed-dialog').open){
       $('exit-managed-error').textContent=translated('exit_managed_failed')+': '+String(error.message||'');
       $('exit-managed-error').hidden=false;
     }else {msg(translated('close_failed'),true);if(previewProject)$('preview-frame').contentWindow?.postMessage({app:'AutoHotkeyMap',action:'managed-restart-error',message:translated('close_failed')},'*');}
   }
   finally{quitting=false}
 }
 $('exit-managed-cancel').addEventListener('click',()=>{$('exit-managed-dialog').close()});
 $('exit-managed-confirm').addEventListener('click',async()=>{
   const dialog=$('exit-managed-dialog');
   if(!dialog.open||quitting)return;
   const id=dialog.dataset.ownedId;
   if(!id)return;
   const confirm=$('exit-managed-confirm');confirm.disabled=true;
   try{await quitApp(id)}finally{confirm.disabled=false}
 });
 function requestExit(){
   if(closed||quitting||managedBusy||projectSelectionPending||editorSelectionBusy||ahkSelectionBusy||hotkeyWritePending||snippetWritePending||layoutWritePending||keymapWritePending||layerPolicyWritePending||document.querySelector('dialog[open]'))return;
   if(managedState.state==='running'&&managedState.project_id){
     const dialog=$('exit-managed-dialog');
     dialog.dataset.ownedId=managedState.project_id;
     $('exit-managed-message').textContent=translated('exit_managed_message')
       .replace('{project}',String(managedState.project_name||managedState.project_id));
     $('exit-managed-error').textContent='';$('exit-managed-error').hidden=true;
     openDialog('exit-managed-dialog');return;
   }
   void quitApp();
 }
 bindHomeSettings();
 $('exit').addEventListener('click',requestExit);
 window.addEventListener('resize',fitLead);
 (async()=>{let chosen='';try{chosen=localStorage.getItem('ahkmap.shell.language')||''}catch(_){}if(!LANGS.includes(chosen)){const preferred=navigator.languages||[navigator.language||'en-US'];chosen=preferred.map(item=>LANGS.find(x=>x.toLowerCase()===item.toLowerCase())||LANGS.find(x=>x.slice(0,2)===item.slice(0,2))).find(Boolean)||'en-US'}await language(chosen);await refresh()})()
})();
