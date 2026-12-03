"""C74: retain the original keyboards while showing non-configurable inputs clearly.

The original source builder is immutable. Patch only two tooltip expressions in
its generated preview. Original readonly/blocked SVG geometry and hatch styles
remain unchanged for AHK v1.1 and v2.0.
"""

def patch_c74(html: str) -> str:
    def one(old: str, new: str) -> None:
        nonlocal html
        if html.count(old) != 1:
            raise RuntimeError('C74 shared original picker contract changed')
        html=html.replace(old,new,1)

    one("t('ui.layer.key_unavailable',{label});g.appendChild(title);",
        "(item.configurable===false?t('ui.not_configurable_via_ahk'):t('ui.layer.key_unavailable',{label}));g.appendChild(title);")
    return html
