import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import JSZip from 'jszip';
import { AlertCircle, ArrowLeft, BarChart3, Check, Clock, Download, FileArchive, FolderOpen, ImagePlus, Images, KeyRound,
  LogOut, RefreshCw, Search, Sparkles, UploadCloud, X } from 'lucide-react';
import { api, CATEGORIES, clean, imageBlob, imageCount, MOST, ORDER, planOf, points, post, price, QUALITY, requestsFor, rupees, saveBlob, SCENES, titleOf } from './api';
import AuthGate from './AuthGate';
import { Counts, InfographicTypes, Segmented } from './Controls';
import { fromDrop, fromZip, toProducts } from './importer';
import ProductCard, { countOf, withCount } from './ProductCard';
import { History, Usage } from './Pages';
import { isBusy } from './Pic';
import Review from './Review';
import { readSizeSheet, saveSizeSheet } from './sizes';

const PAGES = {
  create: ['Create images', 'Turn product photos into images for Amazon and Flipkart.', ImagePlus],
  history: ['Generated images', 'Everything made in the last 30 days, newest first.', Images],
  usage: ['Cost report', 'What was made and what it cost.', BarChart3],
};
const STEPS = ['Upload', 'Choose images', 'Creating', 'Check and download'];
const RUN_KEY = 'studio-run', OK_KEY = 'studio-approved';
const MAX_SKUS = 200;  // the server takes this many in one order
const REDO_AT_ONCE = 2;  // more wait in line, so the small server does not run out of memory
const ZIP_IMAGES = 200;  // a bigger download is split, so the browser does not run out of memory

const SPEED = [['batch', 'Half price', 'Usually ready in 5 to 20 minutes, at most 24 hours.'], ['instant', 'Instant', 'Full price, images start coming straight away.']];
const WHITE = [['ai', 'AI studio', 'AI makes new angles on pure white.'], ['free', 'My photos', 'Free. Only the background is removed, one image per photo.']];

const STAGES = ['Looking at your photos', 'Setting up the light', 'Straightening and cleaning the product',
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

/** What is still missing for a SKU: a short word for the list and a full sentence. */
function issueOf(p, settings, templates) {
  const c = p.counts, say = (short, text) => ({ short, text: `${p.sku}: ${text}` });
  if (!imageCount(p)) return say('No images', 'choose at least one image.');
  if (settings.whiteMode === 'free' && c.white > p.files.length)
    return say('Few photos', `free white background makes one image per photo, and there are ${p.files.length}.`);
  if (p.templates.length && !(p.autoText !== false && !points(p).length)) {
    if (!p.heading.trim() && p.autoText === false) return say('Add heading', 'write the infographic heading.');
    const n = points(p).length;
    for (const t of templates.filter(x => p.templates.includes(x.key)))
      if (n < t.points[0] || n > t.points[1]) return say('Check points', `${t.name} needs ${t.points[0]} to ${t.points[1]} points. You wrote ${n}.`);
  }
  if (c.dimension && !planOf(p, settings).items.length) return say('Add size', 'enter the product size for the dimension image.');
  return null;
}

/** Free white background makes one image per photo, so the count never goes above the number of photos. */
const fit = (p, mode) => mode === 'free' && p.counts.white > p.files.length ? { ...p, counts: { ...p.counts, white: p.files.length } } : p;
const savedApprovals = () => { try { return new Set(JSON.parse(localStorage.getItem(OK_KEY)) || []); } catch { return new Set(); } };

function Studio({ status, onLogout }) {
  const single = useRef(null), folder = useRef(null), zip = useRef(null), sheet = useRef(null), redoLine = useRef({ active: 0, waiting: [] });
  const [page, setPage] = useState('create'), [step, setStep] = useState(1);
  const [products, setProducts] = useState([]), [made, setMade] = useState([]), [run, setRun] = useState(null);
  const [okIds, setOkIds] = useState(savedApprovals);
  const [settings, setSettings] = useState({ quality: 'balanced', speed: 'batch', whiteMode: status.ai_ready ? 'ai' : 'free', retouch: true });
  const [query, setQuery] = useState(''), [show, setShow] = useState('all'), [open, setOpen] = useState(''), [dragging, setDragging] = useState(false);
  const [sending, setSending] = useState(null), [redos, setRedos] = useState({}), [swaps, setSwaps] = useState({}), [confirm, setConfirm] = useState(false);
  const [zipping, setZipping] = useState(''), [errors, setErrors] = useState([]), [note, setNote] = useState('');
  const batch = settings.speed === 'batch', many = products.length > 1;

  const results = useMemo(() => made.map(r => ({ ...r, approved: okIds.has(r.id) })), [made, okIds]);
  const { rows, costs, requests } = useMemo(() => {
    const by = {};
    let n = 0;
    const list = products.map(p => {
      let usd = 0;
      for (const r of requestsFor(p, settings, status)) {
        const one = price(r.size, p.files.length, status, batch);
        usd += one;
        if (p.selected) { by[r.category] = (by[r.category] || 0) + one; n += 1; }
      }
      return { p, usd, issue: issueOf(p, settings, status.templates) };
    });
    return { rows: list, costs: by, requests: n };
  }, [products, settings, status, batch]);
  const ticked = rows.filter(r => r.p.selected), selected = ticked.filter(r => imageCount(r.p) > 0).map(r => r.p);
  const need = ticked.filter(r => r.issue).length;
  const total = selected.reduce((s, p) => s + imageCount(p), 0);
  const cost = Object.values(costs).reduce((a, b) => a + b, 0);
  const inr = usd => usd ? rupees(usd, status.usd_inr) : 'Free';
  // The open SKU stays in the list, so it does not vanish while its last missing detail is typed.
  const visible = rows.filter(({ p, issue }) => p.key === open
    || (p.sku.toLowerCase().includes(query.trim().toLowerCase()) && (show === 'all' || (p.selected && issue))));
  const redoText = r => ['dimension'].includes(r.category) || (r.category === 'white' && r.label?.startsWith('Photo'))
    ? '(free)' : `(${inr(price(status.redo_size, 1, status, false))})`;

  useEffect(() => { window.scrollTo(0, 0); }, [step, page]);
  useEffect(() => { localStorage.setItem(OK_KEY, JSON.stringify([...okIds])); }, [okIds]);
  useEffect(() => {
    if (!sending) return undefined;
    const stay = e => e.preventDefault();  // the browser asks before the page is closed in the middle of an upload
    window.addEventListener('beforeunload', stay);
    return () => window.removeEventListener('beforeunload', stay);
  }, [sending]);

  // A run keeps going on the server; follow it, also after the page is reopened.
  const follow = useCallback(async id => {
    try {
      const r = await api(`/api/runs/${id}`);
      setRun(r); setMade(r.images);
      if (r.status !== 'done') setErrors([]);  // the server answered again, so an old connection message goes away
      if (r.status === 'done') { setErrors(r.errors.length > 5 ? [...r.errors.slice(0, 4), `${r.errors.length - 4} more images could not be made.`] : r.errors); setStep(4); }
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

  const patch = (key, data) => {
    if (!('pieces' in data || 'serverId' in data)) setErrors([]);  // the seller changed something, so an old message goes away
    setProducts(all => all.map(p => p.key === key ? fit({ ...p, ...data }, settings.whiteMode) : p));
  };
  const patchAll = change => { setErrors([]); setProducts(all => all.map(p => p.selected ? fit({ ...p, ...change(p) }, settings.whiteMode) : p)); };
  /** The value all ticked SKUs share, or null when they differ. */
  const shared = get => {
    const values = ticked.map(r => get(r.p));
    return values.every(v => v === values[0]) ? values[0] ?? null : null;
  };
  function setWhite(mode) {
    setSettings({ ...settings, whiteMode: mode });
    setProducts(all => all.map(p => mode === 'free' ? fit({ ...p, whiteAi: p.counts.white }, mode)
      : { ...p, counts: { ...p.counts, white: p.whiteAi ?? p.counts.white }, whiteAi: undefined }));
  }
  async function load(get, one = false) {
    setErrors([]);
    try {
      const list = toProducts(await get(), one).map(p => fit(p, settings.whiteMode));
      setProducts(list);
      setOpen(list.length === 1 ? list[0].key : ''); setQuery(''); setShow('all'); setNote(''); setStep(2);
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
  async function fillSizes(e) {
    const file = e.target.files[0];
    e.target.value = '';
    if (!file) return;
    setErrors([]); setNote('');
    try {
      const { products: next, filled, skipped } = readSizeSheet(await file.text(), products);
      setProducts(next);
      setNote(`Sizes filled for ${filled} SKU${filled === 1 ? '' : 's'}.`);
      if (skipped.length) setErrors([`Not used, check the SKU, number or unit: ${skipped.slice(0, 8).join(', ')}${skipped.length > 8 ? ` and ${skipped.length - 8} more` : ''}.`]);
    } catch (err) { setErrors([err.message]); }
  }
  function review() {
    const wrong = ticked.filter(r => r.issue), issues = wrong.slice(0, 3).map(r => r.issue.text);
    if (wrong.length > 3) issues.push(`${wrong.length - 3} more SKUs need something. They are shown in the list above.`);
    if (!ticked.length) issues.push('Tick at least one SKU.');
    if (ticked.length > MAX_SKUS) issues.push(`One order can have ${MAX_SKUS} SKUs. Untick ${ticked.length - MAX_SKUS} and create them in the next order.`);
    if (requests && !status.ai_ready) issues.unshift('The AI key is not set on the server yet. Until then only free white background and dimension images work.');
    setErrors(issues);
    if (wrong.length) { setQuery(''); setShow(many ? 'need' : 'all'); setOpen(wrong[0].p.key); }
    if (!issues.length) setConfirm(true);
  }
  async function serverId(p) {
    if (p.serverId) return p.serverId;
    const body = new FormData();
    body.append('sku', p.sku);
    p.files.forEach(f => body.append('files', f, f.name));
    for (let attempt = 1; ; attempt++) {
      try {
        const { id } = await api('/api/products', { method: 'POST', body });
        patch(p.key, { serverId: id });
        return id;
      } catch (e) {
        if (e.stop || attempt === 3) throw e;
        await new Promise(ok => setTimeout(ok, 2000 * attempt));
      }
    }
  }
  async function generate() {
    setConfirm(false); setErrors([]);
    const order = [];
    try {
      for (const p of selected) {
        setSending({ done: order.length, total: selected.length, sku: p.sku });
        order.push({ id: await serverId(p), plan: planOf(p, settings) });
      }
      setSending({ done: order.length, total: selected.length, sku: '' });
      const r = await post('/api/runs', { settings: { quality: settings.quality, speed: settings.speed, retouch: settings.retouch }, products: order });
      localStorage.setItem(RUN_KEY, r.id);
      setRun(r); setMade([]); setOkIds(new Set()); setStep(3);
    } catch (e) {
      setErrors([e.message, ...(order.length && order.length < selected.length
        ? [`${order.length} of ${selected.length} SKUs are uploaded. Press Create again and it continues from there.`] : [])]);
    }
    setSending(null);
  }
  /** Makes one image again and gives the new image's id. Several can be asked for; the page can be changed meanwhile. */
  async function redo(item) {
    if (isBusy(redos[item.id])) return '';
    const mark = state => setRedos(old => ({ ...old, [item.id]: state }));
    const line = redoLine.current;
    mark({ is: 'wait' });
    if (line.active >= REDO_AT_ONCE) await new Promise(go => line.waiting.push(go));
    else line.active += 1;
    mark({ is: 'make' });
    let id = '';
    try {
      const { image } = await post(`/api/images/${item.id}/redo`, {});
      id = image.id;
      setMade(old => old.map(r => r.id === item.id ? image : r));
      setSwaps(old => ({ ...old, [item.id]: image }));
      mark(undefined);
    } catch (e) { mark({ is: 'fail', text: e.message }); }
    const next = line.waiting.shift();
    if (next) next(); else line.active -= 1;
    return id;
  }
  const setApproved = (ids, on) => setOkIds(old => { const next = new Set(old); ids.forEach(i => on ? next.add(i) : next.delete(i)); return next; });
  async function exportZip() {
    const approved = results.filter(r => r.approved);
    let out = new JSZip(), inside = 0, done = 0, part = 1;
    const save = async last => {
      saveBlob(await out.generateAsync({ type: 'blob' }), last && part === 1 ? 'Approved_Images.zip' : `Approved_Images_${part}.zip`);
      out = new JSZip(); inside = 0; part += 1;
    };
    setErrors([]);
    try {
      for (const sku of new Set(approved.map(r => r.sku))) {
        const own = approved.filter(r => r.sku === sku).sort((a, b) => ORDER.indexOf(a.category) - ORDER.indexOf(b.category) || a.number - b.number);
        if (inside && inside + own.length > ZIP_IMAGES) await save(false);
        for (const [i, r] of own.entries()) {
          setZipping(`Packing ${done += 1} of ${approved.length}`);
          out.file(`${clean(sku)}/${i + 1}_${r.category}.jpg`, await imageBlob(r.id));
        }
        inside += own.length;
      }
      await save(true);
    } catch (e) { setErrors([e.message]); }
    setZipping('');
  }
  const startOver = () => { localStorage.removeItem(RUN_KEY); setProducts([]); setMade([]); setOkIds(new Set()); setRun(null); setErrors([]); setNote(''); setStep(1); };
  const copyInfographic = src => {
    setProducts(all => all.map(x => ({ ...x, templates: src.templates, heading: src.heading, features: src.features, autoText: src.autoText })));
    setNote(`Infographic from ${src.sku} is now on all SKUs.`);
  };

  const nav = Object.entries(PAGES).map(([key, [title, , Icon]]) => [key, title, Icon]);
  const problems = errors.map((e, i) => <div className="error" role="alert" key={i}><AlertCircle size={17} /> {e}</div>);
  const sameTypes = shared(p => p.templates.join()), scene = shared(p => p.scene);
  const anyInfographic = ticked.some(r => r.p.templates.length), anyLifestyle = ticked.some(r => r.p.counts.lifestyle);
  const anySize = ticked.some(r => r.p.counts.dimension);
  return <div className="shell">
    <aside className="sidebar">
      <div className="brand"><img src="/de-maison-logo.png" alt="" /><div><strong>De Maison Decor</strong><small>Product Studio</small></div></div>
      {nav.map(([key, title, Icon]) => <button key={key} className={`nav ${page === key ? 'active' : ''}`} aria-current={page === key ? 'page' : undefined} onClick={() => setPage(key)}><Icon size={19} /> {title}</button>)}
      <button className="nav logout" onClick={onLogout}><LogOut size={19} /> Sign out</button>
    </aside>
    <main className="main">
      <header className="mobile-top"><img src="/de-maison-logo.png" alt="" /> De Maison Decor<button className="icon-btn" onClick={onLogout} aria-label="Sign out"><LogOut size={17} /></button></header>
      <div className="container">
        <div className="heading"><h1>{PAGES[page][0]}</h1><p>{PAGES[page][1]}</p></div>
        {status.demo && <div className="banner"><AlertCircle size={17} /> Demo mode: AI images are placeholders and nothing is charged.</div>}
        {!status.ai_ready && <div className="banner"><KeyRound size={17} /><span>The AI key is not set on the server yet. Only free white background and dimension images work until the admin adds it.</span></div>}
        {page === 'history' && <History redo={redo} redos={redos} swaps={swaps} redoText={redoText} />}
        {page === 'usage' && <Usage status={status} />}
        {page === 'create' && <>
          <div className="stepbar">{STEPS.map((s, i) => <span key={s} className={step > i ? 'on' : ''} aria-current={step === i + 1 ? 'step' : undefined}>{s}</span>)}</div>

          {step === 1 && <div className="upload-layout">
            <section className="panel"><h2>One product</h2><p>Add 2 to 4 photos from different sides for the best result.</p>
              <button className="dropzone" onClick={() => single.current.click()}><ImagePlus size={30} />Choose photos<small>JPG, PNG or WEBP</small></button>
              <input ref={single} type="file" hidden multiple accept="image/jpeg,image/png,image/webp" onChange={e => pick(e, true)} /></section>
            <section className="panel"><h2>Many products</h2><p>Keep each product's photos in a folder named with its SKU.</p>
              <div className={`dropzone ${dragging ? 'dragging' : ''}`} onDragOver={e => { e.preventDefault(); setDragging(true); }} onDragLeave={() => setDragging(false)} onDrop={drop}>
                <UploadCloud size={32} />Drop a folder or ZIP here<small>100 SKUs at once is fine</small><div className="row-btns" style={{ justifyContent: 'center' }}>
                  <button className="secondary" onClick={() => folder.current.click()}><FolderOpen size={16} /> Choose folder</button>
                  <button className="secondary" onClick={() => zip.current.click()}><FileArchive size={16} /> Choose ZIP</button></div></div>
              <input ref={folder} type="file" hidden multiple webkitdirectory="" onChange={e => pick(e)} />
              <input ref={zip} type="file" hidden accept=".zip" onChange={e => { const f = e.target.files[0]; e.target.value = ''; if (f) load(() => fromZip(f)); }} /></section>
          </div>}

          {step === 2 && <>
            <section className="panel">
              <div className="panel-top"><h2>How to make them</h2><button className="link" onClick={() => setStep(1)}><ArrowLeft size={14} style={{ display: 'inline', verticalAlign: '-2px' }} /> Change photos</button></div>
              <div className="options">
                <Segmented label="Speed" options={SPEED} value={settings.speed} onChange={speed => setSettings({ ...settings, speed })} />
                <Segmented label="Quality" options={QUALITY} value={settings.quality} onChange={quality => setSettings({ ...settings, quality })} />
                <Segmented label="White background" options={WHITE} value={settings.whiteMode} onChange={setWhite} />
              </div>
              <label className="check after"><input type="checkbox" checked={settings.retouch} onChange={e => setSettings({ ...settings, retouch: e.target.checked })} /> Remove dents and marks from the product</label>
            </section>

            {many && <section className="panel">
              <div className="panel-top"><h2>Images for every SKU</h2><p>Changes all {ticked.length} ticked SKUs. Open one below to make it different.</p></div>
              <Counts value={k => shared(p => countOf(p, k))} from={k => ticked.length ? countOf(ticked[0].p, k) : 0} onSet={(k, n) => patchAll(p => withCount(p, k, n, status.templates))} />
              {anyInfographic && <div className="stack after"><h3>Infographic type</h3>
                <InfographicTypes chosen={sameTypes ? sameTypes.split(',') : []} mixed={!sameTypes} templates={status.templates}
                  onChange={t => patchAll(p => p.templates.length ? { templates: t } : {})} /></div>}
              {(anyLifestyle || anySize) && <div className="two after">
                {anyLifestyle && <label className="field">Lifestyle background<select value={scene ?? ''} onChange={e => patchAll(() => ({ scene: e.target.value }))}>
                  {scene === null && <option value="" disabled>Different per SKU</option>}{SCENES.map(([k, t]) => <option key={k} value={k}>{t}</option>)}</select></label>}
                {anySize && <div className="field">Product sizes<div className="row-btns" style={{ marginTop: 6 }}>
                  <button className="secondary" onClick={() => saveSizeSheet(ticked.filter(r => r.p.counts.dimension).map(r => r.p))}><Download size={16} /> Get size sheet</button>
                  <button className="secondary" onClick={() => sheet.current.click()}><UploadCloud size={16} /> Upload filled sheet</button></div>
                  <p className="hint" style={{ marginTop: 7 }}>Fill it in Excel and save as CSV. For a set, add one row per piece.</p>
                  <input ref={sheet} type="file" hidden accept=".csv,text/csv" onChange={fillSizes} /></div>}
              </div>}
            </section>}

            {many && <div className="toolbar">
              <label className="check"><input type="checkbox" checked={ticked.length === products.length} ref={el => { if (el) el.indeterminate = ticked.length > 0 && ticked.length < products.length; }}
                onChange={e => setProducts(all => all.map(p => ({ ...p, selected: e.target.checked })))} /> {ticked.length} of {products.length} SKUs</label>
              <div className="chosen-row">{[['all', 'All'], ['need', `Needs attention (${need})`]].map(([k, t]) =>
                <button key={k} className={`pill ${show === k ? 'chosen' : ''}`} aria-pressed={show === k} onClick={() => { setShow(k); setOpen(''); }}>{t}</button>)}</div>
              <label className="search"><Search size={16} /><input value={query} onChange={e => setQuery(e.target.value)} placeholder="Find a SKU" aria-label="Find a SKU" /></label></div>}
            {note && <div className="notice" role="status" style={{ margin: '0 0 10px' }}><Check size={17} /> {note}</div>}
            <div className="sku-list" style={many ? undefined : { marginTop: 16 }}>{visible.map(({ p, usd, issue }) => <ProductCard key={p.key} p={p} templates={status.templates} many={many}
              open={open === p.key} onOpen={() => setOpen(open === p.key ? '' : p.key)} issue={issue} cost={inr(usd)} whiteMax={settings.whiteMode === 'free' ? p.files.length : MOST}
              patch={d => patch(p.key, d)} copyText={() => copyInfographic(p)} />)}
              {!visible.length && <div className="notice" style={{ margin: 0 }}>{show === 'need' && !query ? 'Every SKU is ready.' : 'No SKU matches.'}</div>}</div>
            <div className="action-bar">{problems}
              <span><b>{total} images, about {inr(cost)}</b><small>{selected.length} SKU{selected.length === 1 ? '' : 's'}{selected.length > 1 && `, ${inr(cost / selected.length)} each`}</small></span>
              <button className="primary" disabled={!!sending} onClick={review}><Sparkles size={17} /> Create images</button></div></>}

          {step === 3 && run && <Progress run={run} />}

          {step === 4 && <Review results={results} cost={run?.usd ? inr(run.usd) : ''} redos={redos} redo={redo} redoText={redoText} setApproved={setApproved}
            exportZip={exportZip} zipping={zipping} footer={<>
              {products.length > 0 && <button className="secondary" onClick={() => setStep(2)}><ArrowLeft size={16} /> Back to settings</button>}
              <button className="secondary" onClick={startOver}><ImagePlus size={16} /> New products</button></>} />}
          {step !== 2 && problems}
        </>}
      </div>
      <nav className="mobile-nav">{nav.map(([key, title, Icon]) => <button key={key} className={page === key ? 'active' : ''} onClick={() => setPage(key)}><Icon size={20} /> {title.split(' ')[0]}</button>)}</nav>
    </main>
    {confirm && <div className="overlay"><div className="dialog" role="dialog" aria-modal="true"><button className="icon-btn" onClick={() => setConfirm(false)} aria-label="Close"><X size={18} /></button>
      <h2>Create {total} images?</h2><p>{selected.length} SKU{selected.length === 1 ? '' : 's'}{batch ? ', at half price' : ', at full price'}.</p>
      <div className="cost-table">{[...ORDER, 'scenes'].filter(k => k in costs).map(k => <div key={k}><span>{titleOf(k)}</span><span>{inr(costs[k])}</span></div>)}
        <div className="sum"><span>About</span><span>{inr(cost)}</span></div></div>
      {requests > 0 && <p className="hint">AI guesses the sides your photos do not show, so check every image before you use it.</p>}
      <div className="dialog-actions"><button className="secondary" onClick={() => setConfirm(false)}>Cancel</button><button className="primary" onClick={generate}>Create images</button></div></div></div>}
    {sending && <div className="overlay"><div className="dialog" role="status"><h2>Uploading photos</h2>
      <div className="bar"><span style={{ width: `${Math.max(3, sending.done / sending.total * 100)}%` }} /></div>
      <p>{sending.sku ? `SKU ${sending.done + 1} of ${sending.total}: ${sending.sku}` : 'Starting your order...'}</p><p className="hint">Keep this page open until the upload finishes.</p></div></div>}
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
