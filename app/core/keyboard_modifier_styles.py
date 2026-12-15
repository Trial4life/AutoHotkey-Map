"""Presentation-only keyboard legends. The same table drives Python and the shared UI.
Never derive AHK input, physical identity, geometry or AltGr from a style.
Only replace a previous standard legend; custom legends stay untouched.
"""
import json

STYLES = {
    'windows': {'ctrl':'Ctrl','win':'Win','alt':'Alt','shift':'Shift','caps':'Caps'},
    'mac': {'ctrl':'⌃','win':'⌘','alt':'⌥','shift':'⇧','caps':'⇪'},
    'linux': {'ctrl':'Ctrl','win':'Super','alt':'Alt','shift':'Shift','caps':'Caps'},
}
STYLES['mac_text'] = dict(STYLES['mac'], ctrl='Control', win='Command', alt='Option', shift='Shift', caps='Caps')
STYLES['windows_symbols'] = dict(STYLES['windows'], win='⊞', shift='⇧', caps='⇪')
STYLES['linux_symbols'] = dict(STYLES['linux'], shift='⇧', caps='⇪')
SYMBOL_STYLES = ('windows_symbols', 'linux_symbols', 'mac')
STYLE_OPTIONS = (('windows','Windows'), ('windows_symbols','Windows'), ('mac_text','macOS / Apple'), ('mac','macOS / Apple'), ('linux','Linux'), ('linux_symbols','Linux'))
APPLE_SECONDARY = {'ctrl':'Control','win':'Command','alt':'Option'}
# Older saved Apple symbol layouts used textual Shift/Caps.
LEGACY_LABELS = {'mac':{'shift':'Shift','caps':'Caps'}}
COMMON_LABELS = {'enter':'Enter','numpadenter':'Enter','tab':'Tab'}
COMMON_SYMBOLS = {'enter':'↵','numpadenter':'↵','tab':'⇆','backspace':'←','bs':'←'}
COMMON_BACKSPACE = ('Backspace','Back Space')
BACKSPACE_SYMBOL_ALIASES = ('⌫','←')
COMMON_ALIASES = {'enter':['↵'], 'numpadenter':['↵'], 'tab':['⇥','↹','⇆']}
ROLES = {alias:role for role, aliases in {
    'ctrl': ('ctrl','control','lctrl','rctrl','lcontrol','rcontrol'),
    'win': ('win','lwin','rwin'), 'alt': ('alt','lalt','ralt'),
    'shift': ('shift','lshift','rshift'), 'caps': ('capslock',),
}.items() for alias in aliases}


def validate_modifier_style(value):
    if not isinstance(value,str) or value not in STYLES:
        raise ValueError('Invalid keyboard modifier style')
    return value


def validate_layout_style(data):
    if 'modifier_style' in data:
        if data.get('type') != 'keyboard':
            raise ValueError('Modifier style is only supported for keyboards')
        validate_modifier_style(data['modifier_style'])


def initialize_english_template_role(data):
    """New English templates only; existing/custom layouts retain explicit roles."""
    if data.get('input_profile') in ('windows-us','windows-uk'):
        uk = data['input_profile'] == 'windows-uk'
        for key in data['keys']:
            if key.get('physical_id') == 'AltRight' and str(key.get('input','')).lower() == 'ralt':
                key.update(alt_gr=uk, label='Alt Gr' if uk else 'Alt')
    return data


def apply_modifier_style(data, style):
    validate_modifier_style(style)
    validate_layout_style(data)
    old = data.get('modifier_style','windows')
    for key in data['keys']:
        inp = str(key.get('input','')).strip().lower()
        role = ROLES.get(inp)
        label = key.get('label')
        if inp in COMMON_LABELS and label in (COMMON_LABELS[inp], *COMMON_ALIASES[inp]):
            key['label'] = COMMON_SYMBOLS[inp] if style in SYMBOL_STYLES else COMMON_LABELS[inp]
        elif inp in ('backspace','bs'):
            if style in SYMBOL_STYLES and (label in COMMON_BACKSPACE or (old in SYMBOL_STYLES and label in BACKSPACE_SYMBOL_ALIASES)):
                key['label'] = COMMON_SYMBOLS[inp]
            elif old in SYMBOL_STYLES and style not in SYMBOL_STYLES and label in BACKSPACE_SYMBOL_ALIASES:
                key['label'] = 'Backspace'
        if not role or (inp == 'ralt' and (key.get('alt_gr') is True or
             ('alt_gr' not in key and any(''.join(str(key.get(f,'')).lower().split()) == 'altgr' for f in ('label','display_name'))))):
            continue
        previous = STYLES[old][role]
        legacy = LEGACY_LABELS.get(old,{}).get(role)
        if key.get('label') != previous and not (legacy and key.get('label') == legacy):
            continue
        key['label'] = STYLES[style][role]
        secondary = APPLE_SECONDARY.get(role)
        if secondary:
            if old == 'mac' and style != 'mac' and key.get('secondary_label') == secondary:
                del key['secondary_label']
            elif style == 'mac' and not key.get('secondary_label'):
                key['secondary_label'] = secondary
    if old != style or 'modifier_style' in data:
        data['modifier_style'] = style
    return data


def patch_modifier_styles(html):
    def one(before, after):
        nonlocal html
        if html.count(before) != 1:
            raise RuntimeError('Modifier style UI contract changed: '+before[:100])
        html = html.replace(before,after,1)
    def field(id):
        options = ''.join(f'<option value="{value}"'+
            (f' data-i18n="ui.modifier_style.{value}"' if value in SYMBOL_STYLES else '')+
            f'>{name}'+(' (simboli)' if value in SYMBOL_STYLES else '')+'</option>'
            for value,name in STYLE_OPTIONS)
        return f'''      <div class="modalField">
        <label for="{id}" data-i18n="ui.modifier_style">Stile modificatori</label>
        <select id="{id}">{options}</select>
      </div>'''
    anchor='      <section id="keyboardEditorOverview"'
    one(anchor,field('cfgModifierStyle')+'\n'+anchor)
    anchor='      <select id="layoutTemplateProfile"></select>\n    </div>'
    profile_field = '''    <div class="modalField">
      <label for="layoutTemplateProfile" data-i18n="ui.input_profile">Profilo input</label>
      <select id="layoutTemplateProfile"></select>
    </div>'''
    one(profile_field, '    <div class="modalFieldRow modifierTemplateRow">\n'+profile_field.replace('class="modalField"','class="modalField modalFieldHalf"')+'\n'+field('layoutTemplateModifierStyle').replace('class="modalField"','class="modalField modalFieldHalf"')+'\n    </div>')
    html = html.replace('</style>', '''
#layoutTemplateModal .modifierTemplateRow{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;align-items:end}
#layoutTemplateModal .modifierTemplateRow .modalField{min-width:0;margin:12px 0}
#layoutConfigurator .configuratorSidebar > .inputProfileModeBox{margin:9px 0}
@media(max-width:420px){#layoutTemplateModal .modifierTemplateRow{grid-template-columns:minmax(0,1fr);gap:0}}
</style>''',1)
    # Embed the same canonical mapping, not an independently maintained JS table.
    anchor='function updateKeyboardEditorControls(){'
    one(anchor,'''const modifierStyles = '''+json.dumps(STYLES,ensure_ascii=False)+''';
const modifierRoles = '''+json.dumps(ROLES)+''';
const modifierAppleSecondary = '''+json.dumps(APPLE_SECONDARY)+''';
const modifierLegacyLabels = '''+json.dumps(LEGACY_LABELS,ensure_ascii=False)+''';
const modifierCommonLabels = '''+json.dumps(COMMON_LABELS)+''';
const modifierCommonAliases = '''+json.dumps(COMMON_ALIASES,ensure_ascii=False)+''';
const modifierCommonSymbols = '''+json.dumps(COMMON_SYMBOLS,ensure_ascii=False)+''';
const modifierSymbolStyles = '''+json.dumps(SYMBOL_STYLES)+''';
const modifierBackspaceLabels = '''+json.dumps(COMMON_BACKSPACE)+''';
const modifierBackspaceAliases = '''+json.dumps(BACKSPACE_SYMBOL_ALIASES,ensure_ascii=False)+''';
function isAppleTextLegend(label){return Object.values(modifierAppleSecondary).includes(label);}
function styleAppleLegend(node,label,width,input){
  if(label==='←'&&!['backspace','bs'].includes(String(input||'').toLowerCase()))return;
  if(isAppleTextLegend(label)){
    // Full primary text must remain readable on narrow modifier keys.
    const available=Math.max(10,width-14);
    if(available<label.length*6.5){node.style.fontSize='10px';node.setAttribute('textLength',String(available));node.setAttribute('lengthAdjust','spacingAndGlyphs');}
    return;
  }
  if(!['⌃','⌘','⌥','⇆','⇪','⇧','←','↵','⊞'].includes(label))return;
  node.style.fontFamily='"Segoe UI Symbol", "Segoe UI", sans-serif';
  node.style.fontSize='14px';
}
function modifierStyleOf(data){const v=data?.modifier_style;return Object.hasOwn(modifierStyles,v)?v:'windows'}
function applyModifierStyle(data,style){
  const old=modifierStyleOf(data);
  if(!Object.hasOwn(modifierStyles,style))return;
  for(const key of data.keys||[]){
    const inp=String(key.input||'').trim().toLowerCase(),role=modifierRoles[inp];
    if(Object.hasOwn(modifierCommonLabels,inp)&&[modifierCommonLabels[inp],...modifierCommonAliases[inp]].includes(key.label))key.label=modifierSymbolStyles.includes(style)?modifierCommonSymbols[inp]:modifierCommonLabels[inp];
    else if(['backspace','bs'].includes(inp)){
      if(modifierSymbolStyles.includes(style)&&(modifierBackspaceLabels.includes(key.label)||(modifierSymbolStyles.includes(old)&&modifierBackspaceAliases.includes(key.label))))key.label=modifierCommonSymbols[inp];
      else if(modifierSymbolStyles.includes(old)&&!modifierSymbolStyles.includes(style)&&modifierBackspaceAliases.includes(key.label))key.label='Backspace';
    }
    if(!Object.hasOwn(modifierRoles,inp))continue;
    if(inp==='ralt'&&(key.alt_gr===true||(!Object.hasOwn(key,'alt_gr')&&[key.label,key.display_name].some(v=>String(v||'').toLowerCase().replace(/\\s/g,'')==='altgr'))))continue;
    if(key.label!==modifierStyles[old][role]&&!(modifierLegacyLabels[old]?.[role]&&key.label===modifierLegacyLabels[old][role]))continue;
    key.label=modifierStyles[style][role];
    const secondary=modifierAppleSecondary[role];
    if(secondary){
      if(old==='mac'&&style!=='mac'&&key.secondary_label===secondary)delete key.secondary_label;
      else if(style==='mac'&&!key.secondary_label)key.secondary_label=secondary;
    }
  }
  if(old!==style||Object.hasOwn(data,'modifier_style'))data.modifier_style=style;
}
'''+anchor+'''
  const styleSelect=document.getElementById('cfgModifierStyle');
  styleSelect.value=modifierStyleOf(keyboardEditorState);styleSelect.disabled=keyboardEditorBusy;''')
    one('  populateLayoutTemplateProfile();\n  setBackendMessage', "  populateLayoutTemplateProfile();\n  document.getElementById('layoutTemplateModifierStyle').value='windows';\n  setBackendMessage")
    one("    profileId:document.getElementById('layoutTemplateProfile').value,", "    profileId:document.getElementById('layoutTemplateProfile').value,\n    modifierStyle:document.getElementById('layoutTemplateModifierStyle').value,")
    one('  data.input_profile=values.profileId;', '  data.input_profile=values.profileId;\n  if(["windows-us","windows-uk"].includes(values.profileId))for(const key of data.keys){if(key.physical_id==="AltRight"&&String(key.input).toLowerCase()==="ralt"){key.alt_gr=values.profileId==="windows-uk";key.label=key.alt_gr?"Alt Gr":"Alt";}}\n  applyModifierStyle(data,values.modifierStyle);')
    one('request_id:requestId,template_id:templateId,profile_id:profileId,layout_id:layoutId,name', 'request_id:requestId,template_id:templateId,profile_id:profileId,layout_id:layoutId,name,modifier_style:values.modifierStyle')
    one("'layoutTemplateSelect','layoutTemplateProfile','layoutTemplateName'", "'layoutTemplateSelect','layoutTemplateProfile','layoutTemplateModifierStyle','cfgModifierStyle','layoutTemplateName'")
    one("  bindEditorField('cfgLayoutName',", "  bindEditorField('cfgModifierStyle',el=>mutateKeyboardLayout(()=>applyModifierStyle(keyboardEditorState,el.value)));\n  bindEditorField('cfgLayoutName',")
    # Symbols and full Apple text are presentation-only, scoped to key legends.
    one('function appendEditorWrappedLabel(group,label,visualW){','function appendEditorWrappedLabel(group,label,visualW,input){')
    one("appendEditorWrappedLabel(labelInfo.host,String(key.label??key.input??''),labelInfo.region.w)", "appendEditorWrappedLabel(labelInfo.host,String(key.label??key.input??''),labelInfo.region.w,key.input)")
    one("  const lines=editorLabelLines(label,visualW);", "  const lines=isAppleTextLegend(label)?[label]:editorLabelLines(label,visualW);")
    one("        setTrimmedTextWithTooltip(labelHost,t,label,Math.max(3,Math.floor(labelRegion.w/8)));", "        if(isAppleTextLegend(label))t.textContent=label;else setTrimmedTextWithTooltip(labelHost,t,label,Math.max(3,Math.floor(labelRegion.w/8)));")
    one("  const textEl=document.createElementNS(NS,'text');\n  textEl.setAttribute('x','8');textEl.setAttribute('y','18');", "  const textEl=document.createElementNS(NS,'text');\n  styleAppleLegend(textEl,label,visualW,input);\n  textEl.setAttribute('x','8');textEl.setAttribute('y','18');")
    one("      const label=item.label??input;", "      const label=item.label??input;\n      styleAppleLegend(t,label,labelRegion.w,input);")
    # Explicit RAlt role changes retain the chosen style for ordinary Alt.
    one("k.label=k.alt_gr?'Alt Gr':'Alt';", "k.label=k.alt_gr?'Alt Gr':'Alt';\n    if(!k.alt_gr){k.label=modifierStyles[modifierStyleOf(keyboardEditorState)].alt;if(modifierStyleOf(keyboardEditorState)==='mac'&&!k.secondary_label)k.secondary_label='Option';}else if(modifierStyleOf(keyboardEditorState)==='mac'&&k.secondary_label==='Option')delete k.secondary_label;")
    return html
