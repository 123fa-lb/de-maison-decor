import { useCallback, useEffect, useRef, useState } from 'react';
import { Download, Eye, Pencil, Search } from 'lucide-react';
import { api, download, post, rupees, titleOf } from './api';
import Pic from './Pic';
import Preview from './Preview';

const when = t => new Date(t * 1000).toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit' });
const shortDay = t => new Date(t * 1000).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' });
const monthOf = t => new Date(t * 1000).toLocaleDateString('en-IN', { month: 'long', year: 'numeric' });
const dayOf = t => new Date(t * 1000).toLocaleDateString('en-IN', { weekday: 'short', day: 'numeric', month: 'long', year: 'numeric' });

/** Newest first, as [month, [[day, [[row, index], ...]], ...]]. The index is the place in the full list, for the preview. */
function byDate(rows) {
  const months = [];
  rows.forEach((r, i) => {
    const m = monthOf(r.created), d = dayOf(r.created);
    if (months.at(-1)?.[0] !== m) months.push([m, []]);
    const days = months.at(-1)[1];
    if (days.at(-1)?.[0] !== d) days.push([d, []]);
    days.at(-1)[1].push([r, i]);
  });
  return months;
}

const PAGE = 120;

export function History() {
  const [query, setQuery] = useState(''), [data, setData] = useState(null), [more, setMore] = useState(false);
  const [busy, setBusy] = useState(false), [error, setError] = useState(''), [view, setView] = useState(-1);
  const latest = useRef(0);
  const load = useCallback(async (q, old) => {
    const turn = latest.current += 1;  // an answer to an older search is ignored
    setBusy(true); setError('');
    try {
      const rows = await api(`/api/images?limit=${PAGE}&skip=${old.length}&q=${encodeURIComponent(q)}`);
      if (turn !== latest.current) return;
      const seen = new Set(old.map(r => r.id));  // new images move the list, so a row can come twice
      setData([...old, ...rows.filter(r => !seen.has(r.id))]); setMore(rows.length === PAGE);
    } catch (e) { if (turn === latest.current) setError(e.message); }
    if (turn === latest.current) setBusy(false);
  }, []);
  useEffect(() => {
    const t = setTimeout(() => load(query.trim(), []), query ? 350 : 0);
    return () => clearTimeout(t);
  }, [query, load]);
  return <>
    <div className="page-tools"><label className="search"><Search size={16} /><input value={query} onChange={e => setQuery(e.target.value)} placeholder="Find a SKU" aria-label="Find a SKU" /></label></div>
    {error && <div className="error">{error}</div>}
    {!data && !error && <div className="notice">Loading your images...</div>}
    {data && !data.length && <div className="notice">{query ? 'No image has this SKU.' : 'No images yet. Make some from Create images.'}</div>}
    {data && byDate(data).map(([month, days]) => <section className="history-month" key={month}>
      <h2>{month}</h2>
      {days.map(([day, list]) => <div className="history-day" key={day}>
        <h3>{day}<small>{list.length} image{list.length === 1 ? '' : 's'}</small></h3>
        <div className="gallery">{list.map(([r, i]) => <div className="image-card" key={r.id}>
          <div className="image-box"><button onClick={() => setView(i)} aria-label="Preview"><Pic lazy thumb id={r.id} alt={`${r.sku} ${titleOf(r.category)}`} /></button>{r.old && <span className="old">Old version</span>}</div>
          <div className="image-details"><div><strong>{r.sku}</strong><small>{titleOf(r.category)}, {when(r.created)}</small></div>
            <div className="acts"><button className="approve" onClick={() => download(r)}><Download size={15} /> Download</button>
              <button className="icon-btn" onClick={() => setView(i)} aria-label="Preview" title="Preview"><Eye size={15} /></button></div></div>
        </div>)}</div>
      </div>)}
    </section>)}
    {data && more && <div className="more"><button className="secondary" disabled={busy} onClick={() => load(query.trim(), data)}>{busy ? 'Loading...' : 'Load more'}</button></div>}
    {data && view >= 0 && <Preview images={data} index={view} onIndex={setView} onClose={() => setView(-1)} />}</>;
}

const LOW = 50;  // rupees: below this the balance is shown as low
const money = inr => (inr < 0 ? '-' : '') + rupees(Math.abs(inr), 1);

/** The balance of the AI account. The amount is typed in once; every image then takes its cost off by itself. */
function Credits({ credits, onChange }) {
  const [amount, setAmount] = useState(''), [busy, setBusy] = useState(false), [error, setError] = useState('');
  const [editing, setEditing] = useState(false);  // correcting the balance instead of adding to it
  const value = Number(amount), ok = amount.trim() !== '' && value >= 0;
  async function save(how) {
    setBusy(true); setError('');
    try { onChange(await post('/api/credits', { amount: value, how })); setAmount(''); setEditing(false); } catch (e) { setError(e.message); }
    setBusy(false);
  }
  function edit(on) {
    setEditing(on); setError(''); setAmount(on ? String(Math.max(0, Math.round(credits.left * 100) / 100)) : '');
  }
  const low = credits && credits.left < LOW;
  return <section className="panel wallet">
    <div><small>AI credit left</small><div className="balance"><strong className={low ? 'warn' : ''}>{credits ? money(credits.left) : 'Not added yet'}</strong>
      {credits && !editing && <button type="button" className="secondary" onClick={() => edit(true)}><Pencil size={15} /> Edit</button>}</div>
      {credits ? <><div className="bar"><span style={{ width: `${credits.added > 0 ? Math.max(0, Math.min(100, credits.left / credits.added * 100)) : 0}%` }} /></div>
        <small>{money(credits.added)} added, {money(credits.used)} used{low && '. Low: add credit to your AI account.'}</small></>
        : <small>Type the balance your AI account shows. Every image then takes its cost off.</small>}</div>
    <form onSubmit={e => { e.preventDefault(); if (editing ? ok : ok && value > 0) save(editing ? 'set' : 'add'); }}>
      <label className="field">{editing ? 'Correct balance in ₹' : 'Amount in ₹'}<input key={editing ? 'edit' : 'add'} autoFocus={editing} type="number" min="0" step="any" value={amount} onChange={e => setAmount(e.target.value)} placeholder="500" /></label>
      <div className="row-btns">{editing
        ? <><button className="primary" disabled={busy || !ok}>Save balance</button>
          <button type="button" className="secondary" disabled={busy} onClick={() => edit(false)}>Cancel</button></>
        : <button className="primary" disabled={busy || !ok || !value}>Add credit</button>}</div>
      <p className="hint">{editing ? 'This replaces the balance. Type what your AI account shows now.' : credits ? 'Bought more? Type the amount and press Add credit. Typed a wrong amount? Press Edit next to the balance.' : 'This is only a note here. No money is paid from this page.'}</p>
      {error && <div className="error">{error}</div>}
    </form>
  </section>;
}

export function Usage({ status }) {
  const [data, setData] = useState(null), [error, setError] = useState('');
  useEffect(() => {
    const load = () => api('/api/usage').then(d => { setData(d); setError(''); }).catch(e => setError(e.message));
    load();
    const timer = setInterval(load, 15000);  // images being made now take their cost off while the page is open
    return () => clearInterval(timer);
  }, []);
  if (!data) return error ? <div className="error">{error}</div> : <div className="notice">Loading...</div>;
  const { total } = data;
  const inr = usd => rupees(usd || 0, status.usd_inr);
  return <>
    <Credits credits={data.credits} onChange={credits => setData(d => ({ ...d, credits }))} />
    <div className="stats">
      <div className="stat"><small>Estimated AI cost</small><strong>{inr(total.usd)}</strong><small>${total.usd.toFixed(3)} at ₹{status.usd_inr} per dollar</small></div>
      <div className="stat"><small>Images created</small><strong>{total.images}</strong><small>{total.paid} paid requests</small></div>
      <div className="stat"><small>Average cost per image</small><strong>{inr(total.images ? total.usd / total.images : 0)}</strong><small>{total.skus} SKU{total.skus === 1 ? '' : 's'}</small></div>
    </div>
    <div className="table-wrap"><table><thead><tr><th>Date</th><th>SKU</th><th>Type</th><th>Images</th><th>Made with</th><th>Result</th><th>Cost</th><th>Credit left</th></tr></thead>
      <tbody>{data.recent.map(r => <tr key={r.id}><td>{shortDay(r.created)}, {when(r.created)}</td><td>{r.sku}</td><td>{titleOf(r.category)}</td><td>{r.images}</td>
        <td>{!r.usd ? 'Free' : r.batch ? 'Half price' : 'Instant'}</td><td>{r.ok ? 'Created' : 'Failed'}</td><td>{r.usd ? `-${inr(r.usd)}` : 'Free'}</td><td>{r.left === undefined ? '' : money(r.left)}</td></tr>)}
      {!data.recent.length && <tr><td className="empty-cell" colSpan="8">Nothing created yet.</td></tr>}</tbody></table></div>
    <p className="hint" style={{ marginTop: 14 }}>Estimated from the AI server's list price, before tax. The balance in your AI account is the final figure.</p>
  </>;
}
