"""C76: shared historical UI geometry with multiple DIRECT F13–F24 emitters.

No original builder modification; one logical F binding, physical duplicates
appear on the original keyboard and synchronized exception tiles.
"""

def patch_c76(html: str) -> str:
    old='''  const found=new Map(),duplicates=new Set();
  for(const item of layout){
    const input=ahkInputForItem(item).trim(),pid=String(item?.physical_id||'').trim();
    if(!pid||item.configurable===false||!NEW_LAYER_ALLOWED_F.test(input))continue;
    if(found.has(input))duplicates.add(input);else found.set(input,pid);
  }
  for(const input of duplicates)found.delete(input);
  return new Map([...found].map(([input,pid])=>[pid,input]));'''
    new='''  // Multiple distinct physical keys may emit ONE logical direct F event.
  // The existing owned trigger uniqueness is still enforced by the writer.
  const found=new Map();
  for(const item of layout){
    const input=ahkInputForItem(item).trim(),pid=String(item?.physical_id||'').trim();
    if(!pid||item.configurable===false||!NEW_LAYER_ALLOWED_F.test(input))continue;
    found.set(pid,input);
  }
  return found;'''
    if html.count(old)!=1:raise RuntimeError('C76 original layer candidate logic changed')
    html=html.replace(old,new,1)
    # Every physical emitter of the same F is a valid selected trigger.
    old="(input&&current===input&&currentPid===pid?' selected':'')"
    new="(input&&current===input?' selected':'')"
    if html.count(old)!=1:raise RuntimeError('C76 original selected-trigger contract changed')
    html=html.replace(old,new,1)
    old="for(const node of svg.querySelectorAll('.newLayerKey'))node.classList.toggle('selected',node.dataset.physicalId===pid);"
    new="for(const node of svg.querySelectorAll('.newLayerKey'))node.classList.toggle('selected',candidates.get(node.dataset.physicalId)===input);"
    if html.count(old)!=1:raise RuntimeError('C76 original selection handler changed')
    return html.replace(old,new,1)
