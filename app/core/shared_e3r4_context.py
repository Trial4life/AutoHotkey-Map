"""E3-R4: scoped presentation corrections to the original context modal.

Only the *generated, disposable* HTML is transformed. The historical builder
stays byte-identical, as do project-local manual AHK sources. Fail closed if
any relevant anchor changes; do not rewrite the generic File AHK create action.
"""


def patch_e3r4_context(html: str) -> str:
    replacements = (
        ('id="contextModalTitle" data-i18n="ui.add_context">Aggiungi contesto',
         'id="contextModalTitle" data-i18n="ui.context.modal_title">Nuovo contesto'),
        ('id="createContextButton" type="button" data-i18n="ui.create_and_open">Crea e apri',
         'id="createContextButton" type="button" data-i18n="ui.context.create">Crea'),
        ("    createButton.textContent='Crea e apri';",
         "    createButton.textContent=t('ui.context.create');"),
    )
    for old, new in replacements:
        if html.count(old) != 1:
            raise RuntimeError('E3-R4 original context modal contract changed: ' + old[:70])
        html = html.replace(old, new, 1)
    return html
