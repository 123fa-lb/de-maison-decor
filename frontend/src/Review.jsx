import { useMemo, useState } from 'react';
import { Check, Download, Eye, RefreshCw, Search } from 'lucide-react';
import { CATEGORIES, download, titleOf } from './api';
import Pic, { isBusy, Remaking } from './Pic';
import Preview from './Preview';

/** Finished images, one group per SKU, so a hundred products can be checked one after the other. */
export default function Review({ results, cost, redos, redo, redoText, setApproved, exportZip, zipping, footer }) {
  const [filter, setFilter] = useState('all'), [query, setQuery] = useState(''), [view, setView] = useState('');
  const approved = results.filter(r => r.approved).length;
  const { groups, shown } = useMemo(() => {
    const find = query.trim().toLowerCase(), by = new Map();
    for (const r of results) {
      if (!r.sku.toLowerCase().includes(find) || !(filter === 'all' || (filter === 'left' ? !r.approved : r.category === filter))) continue;
      by.set(r.sku, [...(by.get(r.sku) || []), r]);
    }
    const list = [...by];
    return { groups: list, shown: list.flatMap(g => g[1]) };
  }, [results, filter, query]);
  const skus = useMemo(() => new Set(results.map(r => r.sku)).size, [results]);
  const kinds = CATEGORIES.filter(c => results.some(r => r.category === c.key));
  // The open picture is followed by id. Under "Not approved" it leaves the list when approved, so the next one takes its place.
  const at = shown.findIndex(r => r.id === view);
  const approveOpen = r => {
    if (filter === 'left') setView((shown[at + 1] || shown[at - 1])?.id || '');
    setApproved([r.id], !r.approved);
  };

  return <>
    <div className="section-top"><div><h2>Check and download</h2><p>{approved} of {results.length} approved{skus > 1 && ` · ${skus} SKUs`}{cost && ` · cost ${cost}`}</p></div>
      <div className="row-btns">
        <button className="secondary" disabled={!shown.length} onClick={() => setView(shown[0].id)}><Eye size={16} /> Preview</button>
        <button className="secondary" disabled={!results.length || approved === results.length} onClick={() => setApproved(results.map(r => r.id), true)}>Approve all</button>
        <button className="primary" disabled={!approved || !!zipping} onClick={exportZip}><Download size={16} /> {zipping || `Download ZIP (${approved})`}</button></div></div>
    <div className="toolbar">
      <div className="chosen-row">{[['all', 'All'], ['left', `Not approved (${results.length - approved})`], ...kinds.map(c => [c.key, c.title])].map(([k, t]) =>
        <button key={k} className={`pill ${filter === k ? 'chosen' : ''}`} aria-pressed={filter === k} onClick={() => setFilter(k)}>{t}</button>)}</div>
      {skus > 3 && <label className="search"><Search size={16} /><input value={query} onChange={e => setQuery(e.target.value)} placeholder="Find a SKU" aria-label="Find a SKU" /></label>}
    </div>
    {groups.map(([sku, rows]) => {
      const done = rows.filter(r => r.approved).length;
      return <section className="sku-group" key={sku}>
        <div className="section-top"><div><h3>{sku}</h3><p>{done} of {rows.length} approved</p></div>
          <button className={`approve ${done === rows.length ? 'approved' : ''}`} style={{ flex: 'none', padding: '8px 14px' }} disabled={done === rows.length}
            onClick={() => setApproved(rows.map(r => r.id), true)}><Check size={15} /> {done === rows.length ? 'SKU approved' : 'Approve this SKU'}</button></div>
        <div className="gallery">{rows.map(r => <div className={`image-card ${r.approved ? 'is-ok' : ''}`} key={r.id}>
          <div className="image-box"><button onClick={() => setView(r.id)} aria-label="Preview"><Pic lazy thumb id={r.id} alt={`${r.sku} ${titleOf(r.category)}`} /></button><Remaking state={redos[r.id]} /></div>
          <div className="image-details"><div><strong>{titleOf(r.category)}</strong><small>{r.label || `Image ${r.number}`}</small>{r.warning && <small className="warn">{r.warning}</small>}
            {redos[r.id]?.is === 'fail' && <small className="warn">{redos[r.id].text}</small>}</div>
            <div className="acts">
              <button className={`approve ${r.approved ? 'approved' : ''}`} onClick={() => setApproved([r.id], !r.approved)}><Check size={15} /> {r.approved ? 'Approved' : 'Approve'}</button>
              <button className="icon-btn" disabled={isBusy(redos[r.id])} onClick={() => redo(r)} aria-label="Make again" title={`Make again ${redoText(r)}`}><RefreshCw size={15} /></button>
              <button className="icon-btn" onClick={() => setView(r.id)} aria-label="Preview" title="Preview"><Eye size={15} /></button>
              <button className="icon-btn" onClick={() => download(r)} aria-label="Download" title="Download"><Download size={15} /></button></div></div></div>)}</div>
      </section>;
    })}
    {!shown.length && <div className="notice">{!results.length ? 'No images were created.' : filter === 'left' ? 'Everything here is approved.' : 'Nothing matches. Try another filter or SKU.'}</div>}
    <div className="toolbar">{footer}</div>
    {at >= 0 && <Preview images={shown} index={at} onIndex={i => setView(shown[i].id)} onClose={() => setView('')} onApprove={approveOpen}
      onRedo={async r => { const id = await redo(r); if (id) setView(v => v === r.id ? id : v); }} redoText={redoText} redos={redos} />}
  </>;
}
