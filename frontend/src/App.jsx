import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import JSZip from 'jszip';
import { AlertCircle, ArrowLeft, BarChart3, Check, ChevronRight, Clock, Download, Eye, FileArchive, FolderOpen, ImagePlus, Images, KeyRound,
  LogOut, RefreshCw, Search, ShieldCheck, Sparkles, UploadCloud, X } from 'lucide-react';
import { api, CATEGORIES, clean, download, imageBlob, imageCount, ORDER, planOf, points, post, price, QUALITY, requestsFor, rupees, saveBlob, titleOf } from './api';
import Pic from './Pic';
import AuthGate from './AuthGate';
import { fromDrop, fromZip, toProducts } from './importer';
import ProductCard from './ProductCard';
import { History, Usage } from './Pages';
import Preview from './Preview';

const PAGES = {
  create: ['Image Creation', 'Create professional product images, organised by SKU.', ImagePlus],
  usage: ['Credits & Report', 'What was created and what it cost.', BarChart3],
  history: ['Generated Images', 'Images you created, newest first.', Images],
};
const STEPS = ['Upload', 'Configure', 'Create', 'Review'];
const RUN_KEY = 'studio-run';

const STAGES = ['Reading your product photos', 'Setting up the studio light', 'Straightening and cleaning the product',
  'Placing it in an Indian home', 'Matching the real colours', 'Polishing the finish', 'Framing the close-ups', 'Almost there'];

/** The waiting screen: a turning studio ring, changing steps, a live bar and counts (made, being made, retried, failed). */
function Progress({ run }) {
  const [tick, setTick] = useState(0);
  useEffect(() => { const t = setInterval(() => setTick(n => n + 1), 1000); return () => clearInterval(t); }, []);
  const secs = Math.max(0, Math.floor(Date.now() / 1000 - run.created));
  const share = run.total ? Math.round(run.finished / run.total * 100) : 0;
  const making = Math.max(0, run.total - run.finished - (run.retrying || 0));
  return <section className="progress-panel">
    <div className="orbit" aria-hidden="true"><span className="ring" /><span className="ring two" /><i /><i /><i />
      <div className="core">{run.speed === 'batch' ? <Clock size={28} /> : <Sparkles size={28} />}</div></div>
    <h2>{run.waiting ? 'The AI server is making your images' : 'Creating your images'}</h2>
    <p className="stage" key={Math.floor(tick / 3)}>{STAGES[Math.floor(tick / 3) % STAGES.length]}...</p>
    <div className="bar"><span style={{ width: `${Math.max(share, 4)}%` }} /></div>
    <div className="progress-line"><strong>{share}%</strong><span>{run.finished} of {run.total} done · {Math.floor(secs / 60)}:{String(secs % 60).padStart(2, '0')}</span></div>
    <div className="chips">
      <span className="chip ok"><Check size={13} /> {run.made ?? run.finished} made</span>
      {making > 0 && <span className="chip live"><span className="dot" /> {making} being made</span>}
      {run.retrying > 0 && <span className="chip retry"><RefreshCw size={13} /> {run.retrying} failed, making again</span>}
      {run.failed > 0 && <span className="chip fail"><X size={13} /> {run.failed} failed</span>}
    </div>
    <small>{run.speed === 'batch' ? 'Sent as one batch at half price: usually 5 to 20 minutes, at most 24 hours. ' : 'Made one by one at full speed. '}
      A failed image is made again on its own. You can close this page; the images are saved on the server.</small>
  </section>;
}

function checkProduct(p, settings, templates) {
  const c = p.counts;
  if (settings.whiteMode === 'free' && c.white > p.files.length)
    return `${p.sku}: free white background makes one image per photo and you uploaded ${p.files.length}. Set White Background to ${p.files.length}, or choose AI studio.`;
  if (p.templates.length && !(p.autoText !== false && !points(p).length)) {
    if (!p.heading.trim() && p.autoText === false) return `${p.sku}: enter the infographic heading.`;
    const n = points(p).length;
    for (const t of templates.filter(x => p.templates.includes(x.key)))
      if (n < t.points[0] || n > t.points[1]) return `${p.sku}: ${t.name} needs ${t.points[0]} to ${t.points[1]} points; you entered ${n}.`;
  }
  if (c.dimension && !planOf(p, settings).items.length) return `${p.sku}: enter at least one measurement for the dimension image.`;
  return '';
}

function Studio({ status, onLogout }) {
  const single = useRef(null), folder = useRef(null), zip = useRef(null);
  const [page, setPage] = useState('create'), [step, setStep] = useState(1);
  const [products, setProducts] = useState([]), [results, setResults] = useState([]), [run, setRun] = useState(null);
  const [settings, setSettings] = useState({ quality: 'balanced', speed: 'batch', whiteMode: status.ai_ready ? 'ai' : 'free', retouch: true });
  const [query, setQuery] = useState(''), [filter, setFilter] = useState('all'), [dragging, setDragging] = useState(false);
  const [sending, setSending] = useState(false), [redoing, setRedoing] = useState(''), [confirm, setConfirm] = useState(false);
  const [view, setView] = useState(-1), [errors, setErrors] = useState([]);
  const batch = settings.speed === 'batch';

  const selected = products.filter(p => p.selected && imageCount(p) > 0);
  const total = selected.reduce((s, p) => s + imageCount(p), 0);
  const approved = results.filter(r => r.approved);
  const shown = results.filter(r => filter === 'all' || r.category === filter);
  const visible = products.filter(p => p.sku.toLowerCase().includes(query.toLowerCase()));
  const { costs, requests } = useMemo(() => {
    const by = {};
    let n = 0;
    for (const p of selected) for (const r of requestsFor(p, settings, status)) {
      by[r.category] = (by[r.category] || 0) + price(r.size, p.files.length, status, batch);
      n += 1;
    }
    return { costs: by, requests: n };
  }, [selected, settings, status, batch]);
  const cost = Object.values(costs).reduce((a, b) => a + b, 0);
  const inr = usd => usd ? rupees(usd, status.usd_inr) : 'Free';
  const redoPrice = r => ['dimension'].includes(r.category) || (r.category === 'white' && r.label?.startsWith('Photo'))
    ? '(free)' : `(${inr(price(status.redo_size, 1, status, false))})`;

  useEffect(() => { window.scrollTo(0, 0); }, [step, page]);

  // A run keeps going on the server; follow it, also after the page is reopened.
  const follow = useCallback(async id => {
    try {
      const r = await api(`/api/runs/${id}`);
      setRun(r);
      if (r.status !== 'done') setErrors([]);  // the server answered again, so an old connection message goes away
      setResults(old => r.images.map(i => ({ ...i, approved: old.find(o => o.id === i.id)?.approved || false })));
      if (r.status === 'done') { setErrors(r.errors); setStep(4); }
      return r.status;
    } catch (e) {
      if (/no longer/.test(e.message)) { localStorage.removeItem(RUN_KEY); setErrors([e.message]); return 'done'; }
      // The server may be restarting; the run is saved there, so keep checking.
      setErrors(['Reconnecting to the server... Your images are safe and will appear here.']);
      return 'running';
    }
  }, []);
  useEffect(() => {
    const id = localStorage.getItem(RUN_KEY);
    if (id) follow(id).then(s => setStep(s === 'done' ? 4 : 3));
  }, [follow]);
  useEffect(() => {
    if (step !== 3 || !run || run.status === 'done') return undefined;
    const timer = setInterval(() => follow(run.id), 3000);
    return () => clearInterval(timer);
  }, [step, run, follow]);

  const patch = (key, data) => setProducts(all => all.map(p => p.key === key ? { ...p, ...data } : p));
  async function load(get, one = false) {
    setErrors([]);
    try {
      setProducts(toProducts(await get(), one));
      setQuery(''); setStep(2);
    } catch (e) { setErrors([e.message]); }
  }
  const pick = (e, one) => {
    const files = [...e.target.files];
    e.target.value = '';
    if (files.length) load(async () => files.map(file => ({ file, path: file.webkitRelativePath || file.name })), one);
  };
  function drop(e) {
    e.preventDefault();
    setDragging(false);
    const files = [...e.dataTransfer.files], data = fromDrop(e.dataTransfer); // must be read before this handler returns
    load(() => files.length === 1 && /\.zip$/i.test(files[0].name) ? fromZip(files[0]) : data);
  }
  function review() {
    const issues = !total ? ['Select a SKU and at least one image.'] : selected.map(p => checkProduct(p, settings, status.templates)).filter(Boolean);
    if (requests && !status.ai_ready) issues.unshift('The AI key is not set on the server yet. Until then only free white background and dimension images work.');
    setErrors(issues);
    if (!issues.length) setConfirm(true);
  }
  async function serverId(p) {
    if (p.serverId) return p.serverId;
    const body = new FormData();
    body.append('sku', p.sku);
    p.files.forEach(f => body.append('files', f, f.name));
    const { id } = await api('/api/products', { method: 'POST', body });
    patch(p.key, { serverId: id });
    return id;
  }
  async function generate() {
    setConfirm(false); setErrors([]); setSending(true);
    try {
      const order = [];
      for (const p of selected) order.push({ id: await serverId(p), plan: planOf(p, settings) });
      const r = await post('/api/runs', { settings: { quality: settings.quality, speed: settings.speed, retouch: settings.retouch }, products: order });
      localStorage.setItem(RUN_KEY, r.id);
      setRun(r); setResults([]); setFilter('all'); setStep(3);
    } catch (e) { setErrors([e.message]); }
    setSending(false);
  }
  async function redo(item) {
    setRedoing(item.id); setErrors([]);
    try {
      const { image } = await post(`/api/images/${item.id}/redo`, {});
      setResults(old => old.map(r => r.id === item.id ? { ...image, approved: false } : r));
    } catch (e) { setErrors([e.message]); }
    setRedoing('');
  }
  const approve = item => setResults(all => all.map(x => x.id === item.id ? { ...x, approved: !x.approved } : x));
  async function exportZip() {
    const out = new JSZip();
    setErrors([]);
    try {
      const skus = [...new Set(approved.map(r => r.sku))];
      for (const sku of skus) {
        const own = approved.filter(r => r.sku === sku).sort((a, b) => ORDER.indexOf(a.category) - ORDER.indexOf(b.category) || a.number - b.number);
        for (const [i, r] of own.entries()) {
          out.file(`${clean(sku)}/${i + 1}_${r.category}.jpg`, await imageBlob(r.id));
        }
      }
      saveBlob(await out.generateAsync({ type: 'blob' }), 'Approved_Images.zip');
    } catch (e) { setErrors([e.message]); }
  }
  const startOver = () => { localStorage.removeItem(RUN_KEY); setProducts([]); setResults([]); setRun(null); setErrors([]); setStep(1); };
  const copyInfographic = src => setProducts(all => all.map(x => ({ ...x, templates: src.templates, heading: src.heading, features: src.features, autoText: src.autoText })));

  const nav = Object.entries(PAGES).map(([key, [title, , Icon]]) => [key, title, Icon]);
  return <div className="shell">
    <aside className="sidebar">
      <div className="brand"><img src="/de-maison-logo.png" alt="" /><div><strong>DE MAISON DECOR</strong><small>PRODUCT STUDIO</small></div></div>
      <div className="nav-label">WORKSPACE</div>
      {nav.map(([key, title, Icon]) => <button key={key} className={`nav ${page === key ? 'active' : ''}`} onClick={() => setPage(key)}><Icon size={18} /> {title}</button>)}
      <button className="nav logout" onClick={onLogout}><LogOut size={18} /> Sign out</button>
    </aside>
    <main className="main">
      <header className="top"><div className="mobile-brand"><img src="/de-maison-logo.png" alt="" /> DE MAISON DECOR</div><span className="top-context">PRODUCT STUDIO</span>
        {status.demo && <span className="top-status"><i className="online" />Demo mode</span>}</header>
      <div className="container">
        <div className="heading"><h1>{PAGES[page][0]}</h1><p>{PAGES[page][1]}</p></div>
        {status.demo && <div className="banner"><AlertCircle size={18} /> Demo mode: AI images are placeholders and nothing is charged.</div>}
        {!status.ai_ready && <div className="banner"><KeyRound size={18} /><span>The AI key is not set on the server yet. Only free white background (one per photo) and dimension images work. Ask the admin to add it for everything else.</span></div>}
        {page === 'history' && <History />}
        {page === 'usage' && <Usage status={status} />}
        {page === 'create' && <>
          <div className="stepbar">{STEPS.flatMap((s, i) => [i > 0 && <ChevronRight key={`${s}-arrow`} size={15} />,
            <span key={s} className={step > i ? 'on' : ''}>0{i + 1} {s}</span>])}</div>

          {step === 1 && <div className="upload-layout">
            <section className="panel"><h2>One product</h2><p>Two to four photos from different sides give the most accurate images. One photo also works.</p>
              <button className="upload-single" onClick={() => single.current.click()}><ImagePlus size={27} /><span>Choose product photos</span><small>JPG, PNG or WEBP</small></button>
              <input ref={single} type="file" hidden multiple accept="image/jpeg,image/png,image/webp" onChange={e => pick(e, true)} /></section>
            <section className="panel batch-panel"><h2>Many products</h2><p>Each SKU folder is one product. Folder and SKU names are kept.</p>
              <div className={`dropzone ${dragging ? 'dragging' : ''}`} onDragOver={e => { e.preventDefault(); setDragging(true); }} onDragLeave={() => setDragging(false)} onDrop={drop}>
                <UploadCloud size={31} /><strong>Drag and drop a folder or ZIP</strong><div className="drop-actions">
                  <button onClick={() => folder.current.click()}><FolderOpen size={16} /> Select folder</button>
                  <button onClick={() => zip.current.click()}><FileArchive size={16} /> Select ZIP</button></div></div>
              <input ref={folder} type="file" hidden multiple webkitdirectory="" onChange={e => pick(e)} />
              <input ref={zip} type="file" hidden accept=".zip" onChange={e => { const f = e.target.files[0]; e.target.value = ''; if (f) load(() => fromZip(f)); }} /></section>
            <div className="notice full"><ShieldCheck size={18} /> Your original photos are never changed.</div>
          </div>}

          {step === 2 && <>
            <div className="section-top"><div><h2>Configure images</h2><p>{products.length} SKU(s) · {total} images · {requests} AI request(s)</p></div>
              <button className="secondary" onClick={() => setStep(1)}><ArrowLeft size={16} /> Change upload</button></div>
            <div className="options">
              <label>Speed and price<select value={settings.speed} onChange={e => setSettings({ ...settings, speed: e.target.value })}>
                <option value="batch">Batch: half price, ready in minutes</option><option value="instant">Instant: full price</option></select></label>
              <label>AI quality<select value={settings.quality} onChange={e => setSettings({ ...settings, quality: e.target.value })}>
                {QUALITY.map(([k, t]) => <option key={k} value={k}>{t}</option>)}</select></label>
              <label>White background<select value={settings.whiteMode} onChange={e => setSettings({ ...settings, whiteMode: e.target.value })}>
                <option value="ai">AI studio (new angles)</option><option value="free">Free (your own photos)</option></select></label>
              <label className="check"><input type="checkbox" checked={settings.retouch} onChange={e => setSettings({ ...settings, retouch: e.target.checked })} /> Fix dents and finish</label>
            </div>
            {products.length > 3 && <div className="toolbar"><div className="search"><Search size={16} /><input value={query} onChange={e => setQuery(e.target.value)} placeholder="Find SKU" aria-label="Find SKU" /></div></div>}
            <div className="sku-list">{visible.map(p => <ProductCard key={p.key} p={p} templates={status.templates} many={products.length > 1}
              patch={d => patch(p.key, d)} copyText={() => copyInfographic(p)} />)}</div>
            <div className="bottom-actions"><span>{total} images · about <span className="cost">{inr(cost)}</span>{selected.length > 1 && <> · {inr(cost / selected.length)} per SKU</>}</span>
              <button className="primary" disabled={sending} onClick={review}><Sparkles size={17} /> Create {total} images</button></div></>}

          {step === 3 && run && <Progress run={run} />}

          {step === 4 && <>
            <div className="section-top"><div><h2>Review & download</h2><p>{approved.length} approved of {results.length} created{run?.usd ? ` · cost ${inr(run.usd)}` : ''}</p></div><div className="review-btns">
              <button className="secondary" disabled={!results.length} onClick={() => setView(0)}><Eye size={16} /> Preview all</button>
              <button className="secondary" disabled={!results.length} onClick={() => setResults(all => all.map(r => ({ ...r, approved: true })))}>Approve all</button>
              <button className="primary" disabled={!approved.length} onClick={exportZip}><Download size={16} /> Download ZIP ({approved.length})</button></div></div>
            <div className="filterline">{[['all', 'All images'], ...CATEGORIES.map(c => [c.key, c.title])].map(([k, t]) => <button key={k} className={filter === k ? 'chosen' : ''} onClick={() => setFilter(k)}>{t}</button>)}</div>
            <div className="gallery">{shown.map((r, i) => <div className={`image-card ${redoing === r.id ? 'busy' : ''}`} key={r.id}>
              <div className="image-box"><button onClick={() => setView(i)} aria-label="Preview"><Pic thumb id={r.id} alt={`${r.sku} ${titleOf(r.category)}`} /></button>
                {redoing === r.id && <div className="remaking"><span className="spinner" /><b>Making again...</b></div>}</div>
              <div className="image-details"><strong>{titleOf(r.category)}</strong><small>{r.sku} · {r.label || `Image ${r.number}`}</small>{r.warning && <small className="warn">{r.warning}</small>}<div>
                <button className={`approve ${r.approved ? 'approved' : ''}`} onClick={() => approve(r)}><Check size={15} /> {r.approved ? 'Approved' : 'Approve'}</button>
                <button disabled={!!redoing} onClick={() => redo(r)} aria-label="Make again" title={`Make again ${redoPrice(r)}`}><RefreshCw size={15} /></button>
                <button onClick={() => setView(i)} aria-label="Preview" title="Preview"><Eye size={15} /></button>
                <button className="icon-link" onClick={() => download(r)} aria-label="Download" title="Download"><Download size={15} /></button></div></div></div>)}</div>
            {!results.length && <div className="notice">No images were created.</div>}
            <div className="bottom-actions"><button className="secondary" disabled={!products.length} onClick={() => setStep(2)}>Back to settings</button><button className="secondary" onClick={startOver}>New products</button></div></>}
          {errors.map((e, i) => <div className="error" key={i}><AlertCircle size={16} style={{ flex: 'none' }} /> {e}</div>)}
        </>}
      </div>
      <nav className="mobile-nav">{nav.map(([key, title, Icon]) => <button key={key} className={page === key ? 'active' : ''} onClick={() => setPage(key)}><Icon size={18} /> {title.split(' ')[0]}</button>)}</nav>
    </main>
    {confirm && <div className="overlay"><div className="dialog"><button className="close" onClick={() => setConfirm(false)} aria-label="Close"><X size={19} /></button>
      <h2>Create {total} images?</h2><p>{requests} AI request(s){batch ? ' at the half-price batch rate' : ''}.</p>
      <div className="cost-table">{[...ORDER, 'scenes'].filter(k => k in costs).map(k => <div key={k}><span>{titleOf(k)}</span><span>{inr(costs[k])}</span></div>)}
        <div className="sum"><span>About</span><span>{inr(cost)}</span></div></div>
      {requests > 0 && <p style={{ marginTop: 16 }}>AI estimates sides not visible in your photos, and writes the infographic text itself, so check each image in the preview before approving.</p>}
      <div className="dialog-actions"><button className="secondary" onClick={() => setConfirm(false)}>Cancel</button><button className="primary" onClick={generate}>Create</button></div></div></div>}
    {sending && <div className="overlay"><div className="dialog"><h2>Uploading photos...</h2></div></div>}
    {view >= 0 && <Preview images={shown} index={view} onIndex={setView} onClose={() => setView(-1)} onApprove={approve}
      onRedo={redo} redoText={redoPrice} busy={!!redoing} />}
  </div>;
}

function Loaded({ onLogout }) {
  const [status, setStatus] = useState(null), [error, setError] = useState('');
  useEffect(() => { api('/api/status').then(setStatus).catch(e => setError(e.message)); }, []);
  if (error) return <div className="login"><div className="error">{error}</div></div>;
  if (!status) return <div className="login"><div className="notice">Opening the studio...</div></div>;
  return <Studio status={status} onLogout={onLogout} />;
}

export default function App() {
  return <AuthGate>{signOut => <Loaded onLogout={signOut} />}</AuthGate>;
}
