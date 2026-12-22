import { useCallback, useEffect, useRef, useState } from 'react';
import { Download, Eye, Search } from 'lucide-react';
import { api, download, rupees, titleOf } from './api';
import Pic from './Pic';
import Preview from './Preview';

function useLoad(path) {
  const [state, set] = useState({ data: null, error: '' });
  useEffect(() => {
    api(path).then(data => set({ data, error: '' })).catch(e => set({ data: null, error: e.message }));
  }, [path]);
  return state;
}
const when = t => new Date(t * 1000).toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit' });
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
      {days.map(([day, rows]) => <div className="history-day" key={day}>
        <h3>{day}<small>{rows.length} image{rows.length === 1 ? '' : 's'}</small></h3>
        <div className="gallery">{rows.map(([r, i]) => <div className="image-card" key={r.id}>
          <div className="image-box"><button onClick={() => setView(i)} aria-label="Preview"><Pic lazy thumb id={r.id} alt={`${r.sku} ${titleOf(r.category)}`} /></button></div>
          <div className="image-details"><div><strong>{r.sku}</strong><small>{titleOf(r.category)}, {when(r.created)}</small></div>
            <div className="acts"><button className="approve" onClick={() => download(r)}><Download size={15} /> Download</button>
              <button className="icon-btn" onClick={() => setView(i)} aria-label="Preview" title="Preview"><Eye size={15} /></button></div></div>
        </div>)}</div>
      </div>)}
    </section>)}
    {data && more && <div className="more"><button className="secondary" disabled={busy} onClick={() => load(query.trim(), data)}>{busy ? 'Loading...' : 'Load more'}</button></div>}
    {data && view >= 0 && <Preview images={data} index={view} onIndex={setView} onClose={() => setView(-1)} />}</>;
}

export function Usage({ status }) {
  const { data, error } = useLoad('/api/usage');
  if (error) return <div className="error">{error}</div>;
  if (!data) return <div className="notice">Loading...</div>;
  const { total } = data;
  const inr = usd => rupees(usd || 0, status.usd_inr);
  return <>
    <div className="stats">
      <div className="stat"><small>Estimated AI cost</small><strong>{inr(total.usd)}</strong><small>${total.usd.toFixed(3)} at ₹{status.usd_inr} per dollar</small></div>
      <div className="stat"><small>Images created</small><strong>{total.images}</strong><small>{total.paid} paid requests</small></div>
      <div className="stat"><small>Average cost per image</small><strong>{inr(total.images ? total.usd / total.images : 0)}</strong><small>{total.skus} SKU(s)</small></div>
    </div>
    <div className="table-wrap"><table><thead><tr><th>Date</th><th>SKU</th><th>Type</th><th>Images</th><th>Result</th><th>Cost</th></tr></thead>
      <tbody>{data.recent.map(r => <tr key={r.id}><td>{when(r.created)}</td><td>{r.sku}</td><td>{titleOf(r.category)}</td><td>{r.images}</td>
        <td>{r.ok ? 'Created' : 'Failed'}</td><td>{r.usd ? inr(r.usd) : 'Free'}</td></tr>)}
      {!data.recent.length && <tr><td className="empty-cell" colSpan="6">Nothing created yet.</td></tr>}</tbody></table></div>
    <p className="hint" style={{ marginTop: 14 }}>Estimated from the AI server's list price. The bill in your AI account is the final figure.</p>
  </>;
}
