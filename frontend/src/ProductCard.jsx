import { useEffect, useState } from 'react';
import { ChevronDown, Plus, X } from 'lucide-react';
import { api, CATEGORIES, imageCount, PACKAGES, points, SCENES, SIDES } from './api';
import { Counts, fillTypes, InfographicTypes } from './Controls';

const blankItem = () => ({ id: crypto.randomUUID(), name: '', length: '', breadth: '', height: '', diameter: '', unit: 'cm' });
const SHORT = { white: 'white', lifestyle: 'lifestyle', closeup: 'close-up', infographic: 'infographic', dimension: 'dimension' };
export const countOf = (p, k) => k === 'infographic' ? p.templates.length : p.counts[k];

/** The change that gives a SKU n images of a type. */
export const withCount = (p, k, n, templates) =>
  k === 'infographic' ? { templates: fillTypes(p.templates, n, templates) } : { counts: { ...p.counts, [k]: n } };

function Thumb({ file }) {
  const [url, setUrl] = useState('');
  useEffect(() => {
    const u = URL.createObjectURL(file);
    setUrl(u);
    return () => URL.revokeObjectURL(u);
  }, [file]);
  return url ? <img className="thumb" src={url} alt="" loading="lazy" decoding="async" /> : <span className="thumb" />;
}

function Sizes({ value, onChange }) {
  return <>
    {SIDES.map(([k, name]) => <label className="field" key={k}>{name}
      <input type="number" min="0" step="any" value={value[k]} onChange={e => onChange({ ...value, [k]: e.target.value })} /></label>)}
    <label className="field">Unit<select value={value.unit} onChange={e => onChange({ ...value, unit: e.target.value })}>
      <option>cm</option><option>mm</option><option>in</option></select></label>
  </>;
}

/** When a dimension image is asked for, the server counts the pieces in the first photo (free) and a set is set up on its own.
 *  It runs for the open SKU only, so a hundred SKUs never send a hundred photos at once. */
function usePieces(p, patch) {
  const wanted = p.counts.dimension > 0 && p.files.length > 0 && p.pieces === undefined;
  useEffect(() => {
    if (!wanted) return;
    patch({ pieces: 0 });  // 0 = checking; the answer is kept on the product even if this card is closed
    const body = new FormData();
    body.append('file', p.files[0], p.files[0].name);
    api('/api/pieces', { method: 'POST', body }).then(({ pieces }) => {
      const untouched = !p.isSet && !p.items.length && !SIDES.some(([k]) => p.size[k]);
      if (pieces > 1 && untouched)
        patch({ pieces, isSet: true, items: Array.from({ length: pieces }, (_, k) => ({ ...blankItem(), name: `Piece ${k + 1}` })) });
      else patch({ pieces });
    }).catch(() => patch({ pieces: -1 }));
  }, [wanted]);  // eslint-disable-line react-hooks/exhaustive-deps
}

function Editor({ p, patch, copyText, many, templates, whiteMax }) {
  usePieces(p, patch);
  const setItem = (id, v) => patch({ items: p.items.map(i => i.id === id ? v : i) });
  const chosen = templates.filter(t => p.templates.includes(t.key));
  const range = chosen.length ? [Math.max(...chosen.map(t => t.points[0])), Math.min(...chosen.map(t => t.points[1]))] : null;
  const n = points(p).length, ai = p.autoText !== false;
  return <div className="editor">
    {!many && <label className="field">Product name or SKU<input maxLength={80} value={p.sku} onChange={e => patch({ sku: e.target.value, serverId: '' })} placeholder="e.g. Brass Table Clock" /></label>}
    <div className="group">
      <h3>Photos and images <span className="chosen-row">{PACKAGES.map(pk => <button className="pill" key={pk.name}
        onClick={() => patch({ counts: pk.counts, templates: fillTypes(p.templates, pk.infographics, templates) })}>
        {pk.name}: {Object.values(pk.counts).reduce((a, b) => a + b, 0) + pk.infographics} images</button>)}</span></h3>
      <div className="thumbs">{p.files.map((f, i) => <Thumb key={i} file={f} />)}</div>
      <Counts value={k => countOf(p, k)} max={k => k === 'white' ? whiteMax : undefined} onSet={(k, n) => patch(withCount(p, k, n, templates))} />
    </div>

    {imageCount(p) > p.counts.dimension && <div className="group two">
      {p.counts.lifestyle > 0 && <label className="field">Lifestyle background<select value={p.scene} onChange={e => patch({ scene: e.target.value })}>
        {SCENES.map(([k, t]) => <option key={k} value={k}>{t}</option>)}</select></label>}
      <label className="field">Special instructions (optional)<input maxLength={600} value={p.note} onChange={e => patch({ note: e.target.value })}
        placeholder="e.g. show with dry flowers inside" /></label>
    </div>}

    {p.templates.length > 0 && <div className="group">
      <h3>Infographic{many && <button className="link" onClick={copyText}>Use this infographic for all SKUs</button>}</h3>
      <InfographicTypes chosen={p.templates} templates={templates} onChange={t => patch({ templates: t })} />
      <label className="check"><input type="checkbox" checked={ai} onChange={e => patch({ autoText: e.target.checked })} /> Let AI write the text I leave empty (same price)</label>
      <div className="two">
        <label className="field">Heading{ai && ' (optional)'}<input maxLength={70} value={p.heading} onChange={e => patch({ heading: e.target.value })} placeholder="e.g. Brass Finish Table Clock" /></label>
        <label className="field">Points, one per line{ai && !n ? ' (optional)' : range && <span className={n < range[0] || n > range[1] ? 'warn' : ''}> ({n} written, needs {range[0] === range[1] ? range[0] : `${range[0]} to ${range[1]}`})</span>}
          <textarea value={p.features} onChange={e => patch({ features: e.target.value })} placeholder={chosen[0]?.hint || 'One point per line'} /></label>
      </div>
    </div>}

    {p.counts.dimension > 0 && <div className="group">
      <h3>Product size</h3>
      {p.pieces === 0 && <span className="hint">Checking the photo for separate pieces...</span>}
      {p.pieces > 1 && p.isSet && <span className="hint found">Found {p.pieces} separate pieces in the photo. Fill each size, left to right.</span>}
      <label className="check"><input type="checkbox" checked={p.isSet}
        onChange={e => patch({ isSet: e.target.checked, items: p.items.length ? p.items : [blankItem(), blankItem()] })} /> This is a set with different sizes</label>
      {!p.isSet ? <div className="item-row"><Sizes value={p.size} onChange={size => patch({ size })} /></div> : <>
        {p.items.map(i => <div className="item-row named" key={i.id}>
          <label className="field">Piece name<input maxLength={40} value={i.name} onChange={e => setItem(i.id, { ...i, name: e.target.value })} /></label>
          <Sizes value={i} onChange={v => setItem(i.id, v)} />
          <button className="icon-btn" aria-label="Remove piece" disabled={p.items.length <= 2} onClick={() => patch({ items: p.items.filter(x => x.id !== i.id) })}><X size={15} /></button>
        </div>)}
        <div><button className="link" disabled={p.items.length >= 8} onClick={() => patch({ items: [...p.items, blankItem()] })}>Add a piece</button></div>
        <span className="hint">Length runs along the piece, breadth across its wider end. Pieces must not touch each other in the photo.</span></>}
      <div className="two">
        <label className="field">Title on the image (optional)<input maxLength={90} value={p.title} onChange={e => patch({ title: e.target.value })} placeholder={p.heading || 'e.g. Brass Table Clock'} /></label>
        {p.isSet && <label className="field">Style<select value={p.dimStyle || 'angled'} onChange={e => patch({ dimStyle: e.target.value })}>
          <option value="angled">Pieces as they lie in the photo</option><option value="upright">Pieces standing side by side, with names</option></select></label>}
      </div>
    </div>}
  </div>;
}

/** One line per SKU. It opens to change only that SKU. */
export default function ProductCard({ p, open, onOpen, patch, issue, cost, copyText, many, templates, whiteMax }) {
  const parts = CATEGORIES.map(c => [countOf(p, c.key), SHORT[c.key]]).filter(([n]) => n).map(([n, t]) => `${n} ${t}`);
  return <section className={`sku ${open ? 'open' : ''} ${p.selected ? '' : 'off'}`}>
    <div className="sku-row">
      <input type="checkbox" checked={p.selected} onChange={e => patch({ selected: e.target.checked })} aria-label={`Include ${p.sku}`} />
      <button className="sku-main" onClick={onOpen} aria-expanded={open}>
        <Thumb file={p.files[0]} />
        <span className="name"><strong title={p.sku}>{p.sku}</strong><small>{p.files.length} photo{p.files.length === 1 ? '' : 's'} · {imageCount(p)} images</small></span>
        <span className="sum">{parts.join(', ') || 'No images chosen'}</span>
        <span className={`badge ${!p.selected ? 'skip' : issue ? 'need' : ''}`}>{!p.selected ? 'Skipped' : issue ? issue.short : 'Ready'}</span>
        <span className="money">{cost}</span><ChevronDown size={18} />
      </button>
    </div>
    {open && <Editor {...{ p, patch, copyText, many, templates, whiteMax }} />}
  </section>;
}
