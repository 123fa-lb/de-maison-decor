import { useEffect, useState } from 'react';
import { Check, Minus, Package, Plus, X } from 'lucide-react';
import { api, CATEGORIES, imageCount, PACKAGES, points, SCENES, SIDES } from './api';
import Wireframe from './Wireframe';

const blankItem = () => ({ id: crypto.randomUUID(), name: '', length: '', breadth: '', height: '', diameter: '', unit: 'cm' });

function Thumb({ file }) {
  const [url, setUrl] = useState('');
  useEffect(() => {
    const u = URL.createObjectURL(file);
    setUrl(u);
    return () => URL.revokeObjectURL(u);
  }, [file]);
  return url ? <img className="thumb" src={url} alt={file.name} /> : null;
}

function Sizes({ value, onChange }) {
  return <>
    {SIDES.map(([k, name]) => <label className="field" key={k}>{name}
      <input type="number" min="0" step="any" value={value[k]} onChange={e => onChange({ ...value, [k]: e.target.value })} /></label>)}
    <label className="field">Unit<select value={value.unit} onChange={e => onChange({ ...value, unit: e.target.value })}>
      <option>cm</option><option>mm</option><option>in</option></select></label>
  </>;
}

/** When a dimension image is asked for, the server counts the pieces in the first photo (free) and a set is set up on its own. */
function usePieces(p, patch) {
  const wanted = p.counts.dimension > 0 && p.files.length > 0 && p.pieces === undefined;
  useEffect(() => {
    if (!wanted) return;
    patch({ pieces: 0 });  // 0 = checking; the answer is kept on the product even if this card is closed
    const body = new FormData();
    body.append('file', p.files[0], p.files[0].name);
    api('/api/pieces', { method: 'POST', body }).then(({ pieces }) => {
      const untouched = !p.isSet && !p.items.length;
      if (pieces > 1 && untouched)
        patch({ pieces, isSet: true, items: Array.from({ length: pieces }, (_, k) => ({ ...blankItem(), name: `Piece ${k + 1}` })) });
      else patch({ pieces });
    }).catch(() => patch({ pieces: -1 }));
  }, [wanted]);  // eslint-disable-line react-hooks/exhaustive-deps
}

export default function ProductCard({ p, patch, copyText, many, templates }) {
  usePieces(p, patch);
  const value = k => k === 'infographic' ? p.templates.length : p.counts[k];
  const count = (k, delta, max) => {
    if (k === 'infographic') {
      if (delta > 0 && p.templates.length < max) patch({ templates: pick(p.templates.length + 1) });
      if (delta < 0) patch({ templates: p.templates.slice(0, -1) });
      return;
    }
    patch({ counts: { ...p.counts, [k]: Math.max(0, Math.min(max, p.counts[k] + delta)) } });
  };
  const toggle = key => patch({
    templates: p.templates.includes(key) ? p.templates.filter(k => k !== key)
      : p.templates.length < 2 ? [...p.templates, key] : [p.templates[1], key],
  });
  const pick = n => {  // keep the seller's chosen types, fill up with the next unused ones
    const keep = p.templates.slice(0, n);
    return [...keep, ...templates.map(t => t.key).filter(k => !keep.includes(k))].slice(0, n);
  };
  const setItem = (id, v) => patch({ items: p.items.map(i => i.id === id ? v : i) });
  const chosen = templates.filter(t => p.templates.includes(t.key));
  const pointRange = chosen.length ? [Math.max(...chosen.map(t => t.points[0])), Math.min(...chosen.map(t => t.points[1]))] : null;
  const n = points(p).length;
  return <section className="sku-card">
    <div className="sku-header">
      <label className="sku-title"><input type="checkbox" checked={p.selected} onChange={e => patch({ selected: e.target.checked })} />
        <span className="sku-icon"><Package size={19} /></span><span><strong>{p.sku}</strong><small>{p.files.length} photo(s)</small></span></label>
      <b>{imageCount(p)} images</b>
    </div>
    <div className="thumbs">{p.files.map((f, i) => <Thumb key={i} file={f} />)}</div>
    <div className="presets">{PACKAGES.map(pk => <button key={pk.name} onClick={() => patch({ counts: pk.counts, templates: pick(pk.infographics) })}>{pk.name}
      <small>{Object.values(pk.counts).reduce((a, b) => a + b, 0) + pk.infographics} images</small></button>)}</div>
    <div className="qty-grid">{CATEGORIES.map(c => <div className="qty" key={c.key}><span>{c.title}</span><div className="count">
      <button onClick={() => count(c.key, -1, c.max)} aria-label={`Fewer ${c.title}`}><Minus size={14} /></button><strong>{value(c.key)}</strong>
      <button onClick={() => count(c.key, 1, c.max)} aria-label={`More ${c.title}`}><Plus size={14} /></button></div></div>)}</div>

    {(p.counts.lifestyle > 0 || p.counts.closeup > 0 || p.counts.white > 0) && <div className="block two">
      {p.counts.lifestyle > 0 ? <label className="field">Lifestyle setting<select value={p.scene} onChange={e => patch({ scene: e.target.value })}>
        {SCENES.map(([k, t]) => <option key={k} value={k}>{t}</option>)}</select></label> : <span />}
      <label className="field">Special instructions for AI images (optional)<input maxLength={600} value={p.note} onChange={e => patch({ note: e.target.value })}
        placeholder="e.g. show with dry flowers inside" /></label>
    </div>}

    {p.templates.length > 0 && <div className="block">
      <div className="block-head"><strong>Infographic type: pick {p.templates.length === 2 ? 'two' : 'one'}</strong>
        {many && <button className="link" onClick={copyText}>Copy infographic to all SKUs</button>}</div>
      <div className="templates">{templates.map(t => <button key={t.key} className={`template ${p.templates.includes(t.key) ? 'chosen' : ''}`} onClick={() => toggle(t.key)}>
        <Wireframe name={t.key} />{p.templates.includes(t.key) && <span className="tick"><Check size={13} /></span>}
        <strong>{t.name}</strong><small>{t.structure}</small><em>{t.points[0]}-{t.points[1]} points</em></button>)}</div>
      <label className="field">Text on the infographic<select value={p.autoText === false ? 'own' : 'ai'} onChange={e => patch({ autoText: e.target.value === 'ai' })}>
        <option value="ai">AI recommended: AI writes whatever I leave empty (same price)</option>
        <option value="own">I write the heading and points myself</option></select></label>
      <div className="two">
        <div className="stack">
          <label className="field">Heading (printed on the image){p.autoText !== false && <span> (optional)</span>}<input maxLength={70} value={p.heading} onChange={e => patch({ heading: e.target.value })}
            placeholder="e.g. Brass Finish Table Clock" /></label>
          <span className="hint">{p.autoText !== false ? 'Leave empty and AI writes a heading and points from the photos and the SKU name. Anything you type is used exactly.' : 'These exact words are printed on the image. Keep them short.'} Check the spelling in the preview.</span>
        </div>
        <label className="field">Points, one per line{p.autoText !== false && !n && ' (optional)'} {pointRange && <span className={n < pointRange[0] || n > pointRange[1] ? 'warn' : ''}>({n} of {pointRange[0]}-{pointRange[1]})</span>}
          <textarea value={p.features} onChange={e => patch({ features: e.target.value })} placeholder={chosen[0]?.hint || 'One point per line'} /></label>
      </div>
    </div>}

    {p.counts.dimension > 0 && <div className="block">
      <div className="block-head"><strong>Dimensions (drawn free, exact numbers)</strong><label className="check"><input type="checkbox" checked={p.isSet}
        onChange={e => patch({ isSet: e.target.checked, items: p.items.length ? p.items : [blankItem(), blankItem()] })} /> This is a set with different sizes</label></div>
      {p.pieces === 0 && <span className="hint">Checking the photo for separate pieces...</span>}
      {p.pieces > 1 && <span className="hint found">Found {p.pieces} separate pieces in the photo, so this is set up as a set. Fill each piece's size, left to right. Untick the box if it is one product.</span>}
      {p.pieces === 1 && <span className="hint found">One product found in the photo. If it is a set, tick the box and add the pieces.</span>}
      <label className="field">Title on the image (optional)<input maxLength={90} value={p.title} onChange={e => patch({ title: e.target.value })} placeholder={p.heading || 'e.g. Brass Table Clock'} /></label>
      {!p.isSet ? <div className="item-row"><Sizes value={p.size} onChange={size => patch({ size })} /></div> : <>
        <label className="field">Style<select value={p.dimStyle || 'angled'} onChange={e => patch({ dimStyle: e.target.value })}>
          <option value="angled">Pieces as they lie in the photo, lines along each piece</option>
          <option value="upright">Pieces standing side by side, with names</option></select></label>
        <span className="hint">List the pieces left to right, as in the photo. Length runs along the piece; breadth is across its wider end (bowl, head). The pieces must not touch each other in the photo.</span>
        {p.items.map(i => <div className="item-row named" key={i.id}>
          <label className="field">Item name<input maxLength={40} value={i.name} onChange={e => setItem(i.id, { ...i, name: e.target.value })} /></label>
          <Sizes value={i} onChange={v => setItem(i.id, v)} />
          <button className="link" aria-label="Remove item" disabled={p.items.length <= 2} onClick={() => patch({ items: p.items.filter(x => x.id !== i.id) })}><X size={14} /></button>
        </div>)}
        <div><button className="link" disabled={p.items.length >= 8} onClick={() => patch({ items: [...p.items, blankItem()] })}>+ Add item</button></div></>}
    </div>}
  </section>;
}
