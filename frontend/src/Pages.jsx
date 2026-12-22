import { useEffect, useState } from 'react';
import { Download, Eye } from 'lucide-react';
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

export function History() {
  const { data, error } = useLoad('/api/images');
  const [view, setView] = useState(-1);
  if (error) return <div className="error">{error}</div>;
  if (!data) return <div className="notice">Loading...</div>;
  if (!data.length) return <div className="notice">No images yet. Create some from Image Creation.</div>;
  return <>{byDate(data).map(([month, days]) => <section className="history-month" key={month}>
    <h2>{month}</h2>
    {days.map(([day, rows]) => <div className="history-day" key={day}>
      <h3>{day}<small>{rows.length} image{rows.length === 1 ? '' : 's'}</small></h3>
      <div className="gallery">{rows.map(([r, i]) => <div className="image-card" key={r.id}>
        <div className="image-box"><button onClick={() => setView(i)} aria-label="Preview"><Pic lazy thumb id={r.id} alt={`${r.sku} ${titleOf(r.category)}`} /></button></div>
        <div className="image-details"><strong>{titleOf(r.category)}</strong><small>{r.sku} · {when(r.created)}</small>
          <div><button onClick={() => setView(i)} aria-label="Preview" title="Preview"><Eye size={15} /></button><button className="icon-link" onClick={() => download(r)} aria-label="Download" title="Download"><Download size={15} /></button></div></div>
      </div>)}</div>
    </div>)}
  </section>)}
  {view >= 0 && <Preview images={data} index={view} onIndex={setView} onClose={() => setView(-1)} />}</>;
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
