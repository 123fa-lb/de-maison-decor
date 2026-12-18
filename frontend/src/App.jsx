import AuthGate from './AuthGate';
import './auth.css';
// DEMAISON_V18_REVIEW_FIX
// DEMAISON_V17_REFERENCE_DELIVERABLE
// DEMAISON_ALL_GEMINI_V15
// DEMAISON_SINGLE_PHOTO_V11_2
// DEMAISON_CLIENT_FINAL_V10
import DeMaisonReport from './DeMaisonReport';
import GeneratedHistory from './GeneratedHistory';
import { WHITE_LABELS } from './whiteLabels';
import { useEffect, useMemo, useRef, useState } from 'react';
import JSZip from 'jszip';
import { UploadCloud, ImagePlus, FolderOpen, FileArchive, Package, ChevronRight, ArrowLeft, Plus, Minus, Download, Check, RefreshCw, BarChart3, Layers, AlertCircle, X, Search, ShieldCheck, Sparkles } from 'lucide-react';
import './index.css';

const API = (import.meta.env.VITE_API_URL || 'http://localhost:8000').replace(/\/$/, '');
const WHITE_VIEW_LIMIT = 4;
const CATEGORIES = [
  { key: 'white', title: 'White Background' }, { key: 'lifestyle', title: 'Lifestyle' },
  { key: 'infographic', title: 'Infographic' }, { key: 'dimension', title: 'Dimension' },
  { key: 'closeup', title: 'Close-up' },
];
const blankCounts = () => Object.fromEntries(CATEGORIES.map(c => [c.key, 0]));
const skuFromFilename = name => name.replace(/\.[^.]+$/, '');
const imgFile = name => /\.(jpe?g|png|webp)$/i.test(name) && !/(^|\/)(\.|__MACOSX)/.test(name);
const clean = name => String(name || 'Product').replace(/[\\/:*?"<>|\x00-\x1f]/g, '_').trim() || 'Product';
function imageURL(blob) { return URL.createObjectURL(blob); }
function FileThumb({ file }) {
  const [url, setUrl] = useState('');
  useEffect(() => { if (!file) return; const u = imageURL(file); setUrl(u); return () => URL.revokeObjectURL(u); }, [file]);
  return url ? <img className="thumb" src={url} alt={file.name} /> : null;
}
const IMAGE_GENERATION_FAILED = 'Image generation failed. Please try again.';
function ErrorText({ value }) { return value ? <div className="error"><AlertCircle size={16} /> {value}</div> : null; }

// Read nested folders dropped from Chrome/Edge File Explorer. The relative path is retained.
async function droppedFiles(items) {
  const entries = Array.from(items || []).map(item => item.webkitGetAsEntry?.()).filter(Boolean);
  const files = [];
  async function walk(entry, prefix = '') {
    if (entry.isFile) {
      const file = await new Promise((resolve, reject) => entry.file(resolve, reject));
      files.push({ file, path: prefix + file.name });
    } else if (entry.isDirectory) {
      const reader = entry.createReader();
      for (;;) {
        const batch = await new Promise((resolve, reject) => reader.readEntries(resolve, reject));
        if (!batch.length) break;
        for (const child of batch) await walk(child, prefix + entry.name + '/');
      }
    }
  }
  for (const entry of entries) await walk(entry);
  return files;
}
async function unpackZip(file) {
  const zip = await JSZip.loadAsync(file);
  const entries = Object.values(zip.files).filter(e => !e.dir && imgFile(e.name));
  if (!entries.length) throw new Error('ZIP contains no supported product images.');
  const unpacked = [];
  for (const e of entries) {
    const data = await e.async('blob');
    unpacked.push({ file: new File([data], e.name.split('/').at(-1), { type: data.type || 'image/jpeg' }), path: e.name });
  }
  return unpacked;
}
function groupedProducts(entries, type) {
  const valid = entries.filter(item => imgFile(item.file.name));
  const singleSKU = type === 'single' && valid.length > 0 ? skuFromFilename(valid[0].file.name) : '';
  const paths = valid.map(item => item.path.replace(/\\/g, '/').split('/').filter(Boolean));
  const tops = new Set(paths.map(parts => parts[0]));
  // Accept "Collection/SKU/photos", "SKU/photos", or one SKU folder.
  const stripCollectionRoot = type !== 'single' && tops.size === 1 &&
    paths.some(parts => parts.length >= 3) &&
    !paths.some(parts => parts.length === 2);
  const groups = new Map();
  for (let i = 0; i < valid.length; i++) {
    const item = valid[i];
    const parts = paths[i];
    const sku = singleSKU || (parts.length === 1 ? skuFromFilename(item.file.name)
      : stripCollectionRoot ? (parts[1] || parts[0]) : parts[0]);
    const key = clean(sku);
    if (!groups.has(key)) groups.set(key, {
      id: crypto.randomUUID(), sku: key, files: [], counts: blankCounts(),
      dimensions: { width: '', height: '', depth: '', diameter: '', unit: 'cm' }, multiItem: false, items: [], note: '', selected: true, infographicText: '', infographicTheme: 'lifestyle', autoColourCorrection: false
    });
    groups.get(key).files.push(item.file);
  }
  return [...groups.values()];
}

// DEMAISON_TIMEOUT_V5: every request has a time limit and a professional message (no technical details).
const authFetch = async (url, options = {}) => {
  const controller = new AbortController();
  const limit = url.includes('/studio/generate') || url.includes('/studio/white') ? 360000 : 90000;
  const timer = setTimeout(() => controller.abort(), limit);
  let response;
  try {
    response = await fetch(url, { ...options, credentials: 'include', signal: controller.signal });
  } catch (e) {
    if (e.name === 'AbortError') throw new Error('The server took too long to respond. Please try again in a moment.');
    throw new Error('Could not reach the server. Please check your connection and try again.');
  } finally { clearTimeout(timer); }
  if (response.status === 401) {
    window.dispatchEvent(new Event('maison-auth-expired'));
    const error = new Error('Session expired. Please sign in again.');
    error.sessionExpired = true;
    throw error;
  }
  return response;
};

// DEMAISON_WHITE_VIEWS_V5: angle 1 front, 2 three-quarter, 3 side, 4 top (file names may say which).
function angleRank(f) {
  const name = f.name.toLowerCase().replace(/\.[^.]+$/, '').replace(/[._-]+/g, ' ');
  if (/\bfront\b|^0?1(?: |$)/.test(name)) return 1;
  if (/\bthree\s?quarter\b|\b45\s?(deg|degree)s?\b|\b45°|\bangle[d]? 0?2\b|^0?2(?: |$)/.test(name)) return 2;
  if (/\b(side|profile)\b|\bangle[d]? 0?3\b|^0?3(?: |$)/.test(name)) return 3;
  if (/\b(top|overhead|above)\b|\bangle[d]? 0?4\b|^0?4(?: |$)/.test(name)) return 4;
  if (/\bangle[d]?\b/.test(name)) return 2;
  return 99;
}
function rankFiles(files) {
  return [...files].sort((a, b) => angleRank(a) - angleRank(b));
}

function providerImageCount(products) {
  return products.reduce((count, { counts }) => count + counts.white + counts.lifestyle + counts.infographic + counts.closeup, 0);
}

function StudioApp({ onLogout }) {
  const imageRef = useRef(null), folderRef = useRef(null), zipRef = useRef(null);
  const [page, setPage] = useState('create'), [step, setStep] = useState(1);
  const [batchName, setBatchName] = useState('New Collection');
  const [products, setProducts] = useState([]), [results, setResults] = useState([]);
  const [query, setQuery] = useState(''), [uploading, setUploading] = useState(false), [dragging, setDragging] = useState(false);
  const [working, setWorking] = useState(false), [message, setMessage] = useState(''), [error, setError] = useState('');
  const [progress, setProgress] = useState({ done: 0, total: 0 });
  const [failedJobs, setFailedJobs] = useState([]);
  const [confirm, setConfirm] = useState(null);
  const [notStarted, setNotStarted] = useState(0);
  const [categoryFilter, setCategoryFilter] = useState('all');
  const [piecePreview, setPiecePreview] = useState({ productId: '', url: '', busy: false }); // DEMAISON_MULTI_ITEM_DIMENSIONS_V1
  const selected = products.filter(p => p.selected);
  const total = selected.reduce((s, p) => s + Object.values(p.counts).reduce((a, v) => a + v, 0), 0);
  const approved = results.filter(r => r.approved);
  const completed = progress.total > 0 && progress.done === progress.total && !working;
  const visible = useMemo(() => products.filter(p => p.sku.toLowerCase().includes(query.toLowerCase())), [products, query]);
  const liveUrls = useRef(new Set());
  const batchImagesRef = useRef(null);
  function resultUrl(blob) {
    const url = imageURL(blob);
    liveUrls.current.add(url);
    return url;
  }
  function releaseUrl(url) {
    URL.revokeObjectURL(url);
    liveUrls.current.delete(url);
  }
  useEffect(() => {
    const urls = liveUrls.current;
    return () => { urls.forEach(url => URL.revokeObjectURL(url)); urls.clear(); };
  }, []);
  function configure(entries, type, label) {
    const ps = groupedProducts(entries, type);
    if (!ps.length) throw new Error('No JPG, PNG or WEBP images found.');
    results.forEach(r => releaseUrl(r.url));
    setProducts(ps); setResults([]); setFailedJobs([]); setProgress({ done: 0, total: 0 }); setBatchName(label || 'Product Collection');
    setPage('create'); setStep(2); setMessage(`${ps.length} SKU${ps.length === 1 ? '' : 's'} imported.`);
  }
  async function handleImport(files, type, items) {
    setUploading(true); setError('');
    try {
      if (type === 'single' && files.length > 2) throw new Error('Choose up to two photos for one SKU.');
      let entries = [];
      if (type === 'zip') { const file = files[0]; if (!file) return; entries = await unpackZip(file); }
      else if (type === 'drop' && items?.length) {
        entries = await droppedFiles(items);
        if (!entries.length) entries = files.map(f => ({ file: f, path: f.webkitRelativePath || f.name }));
      } else entries = files.map(file => ({ file, path: file.webkitRelativePath || file.name }));
      const mode = type === 'single' ? 'single' : 'batch';
      configure(entries, mode, type === 'zip' ? files[0].name.replace(/\.zip$/i, '') : 'Product Collection');
    } catch (e) { setError(e.message || 'Import failed.'); }
    finally { setUploading(false); }
  }
  function patch(id, data) { setProducts(prev => prev.map(p => p.id === id ? { ...p, ...data } : p)); }
  function quantity(id, key, delta) {
    setProducts(prev => prev.map(p => {
      if (p.id !== id) return p;
      const count = Math.max(0, p.counts[key] + delta);
      const nextCount = key === 'white' ? Math.min(WHITE_VIEW_LIMIT, count) : count;
      return { ...p, counts: { ...p.counts, [key]: nextCount } };
    }));
  }
  function applyPreset() {
    const fullSet = { white: WHITE_VIEW_LIMIT, lifestyle: 1, infographic: 1, dimension: 1, closeup: 1 };
    setProducts(prev => prev.map(p => p.selected ? {
      ...p,
      counts: { ...fullSet },
    } : p));
  }
  // DEMAISON_MULTI_ITEM_DIMENSIONS_V1: optional per-item measurements; the single-product flow is unchanged.
  const blankItem = () => ({ id: crypto.randomUUID(), name: '', length: '', width: '', height: '', unit: 'cm', piece: '' });
  const itemsPayload = items => items.map(({ id: _id, ...rest }) => ({ ...rest, name: rest.name.trim() }));
  function multiItemIssue(p) {
    const items = p.items || [];
    if (items.length < 2) return `SKU ${p.sku}: multi-item mode needs at least 2 items.`;
    const names = new Set();
    for (const [n, i] of items.entries()) {
      const name = i.name.trim();
      if (!name) return `SKU ${p.sku}: enter a name for item ${n + 1}.`;
      if (names.has(name.toLowerCase())) return `SKU ${p.sku}: item names must be unique ("${name}").`;
      names.add(name.toLowerCase());
      if (!(Number(i.length) > 0) || !(Number(i.width) > 0)) return `SKU ${p.sku}: enter a real Length and Width for "${name}".`;
    }
    const pieces = items.filter(i => String(i.piece).trim() !== '').length;
    if (pieces && pieces !== items.length) return `SKU ${p.sku}: enter a Piece # for every item or for none.`;
    return '';
  }
  function multiItemPanel(p) {
    const items = p.items || [];
    const setItems = next => patch(p.id, { items: next });
    const change = (id, key, value) => setItems(items.map(i => i.id === id ? { ...i, [key]: value } : i));
    return <div className="dimension" style={{ marginTop: 10 }}>
      <label style={{ display: 'flex', gap: 8, alignItems: 'center', fontSize: 12 }}>
        <input type="checkbox" style={{ width: 'auto', margin: 0 }} checked={!!p.multiItem}
          onChange={e => patch(p.id, { multiItem: e.target.checked, items: e.target.checked && !items.length ? [blankItem(), blankItem()] : items })} />
        <span style={{ display: 'inline' }}>Multi-item set: enter each piece's own measurements (Dimension images only)</span>
      </label>
      {p.multiItem && <>
        <label style={{ display: "block", marginTop: 8 }}>Additional dimension instructions (optional)<textarea maxLength={600} style={{ width: "100%", minHeight: 64 }} value={p.dimensionNote || ""} placeholder="Describe item order or measurement line placement" onChange={e => patch(p.id, { dimensionNote: e.target.value })} /></label>
        <span style={{ marginTop: 6 }}>List the items in the order they appear in the photo (left to right). The products are taken from your photo and every line and label is drawn from your exact values, then checked automatically. Dimension images use no image credits; the piece check and preview are free too. Images that fail verification are flagged and cannot be approved. Optional Piece # maps an item to a numbered piece from the preview.</span>
        {items.map(i => <div key={i.id} style={{ marginTop: 8 }}>
          <input placeholder="Item name" maxLength={40} value={i.name} onChange={e => change(i.id, 'name', e.target.value)} />
          <select value={i.unit} onChange={e => change(i.id, 'unit', e.target.value)}><option value="cm">cm</option><option value="mm">mm</option><option value="in">in</option></select>
          <input type="number" step="any" min="0" placeholder="Length" value={i.length} onChange={e => change(i.id, 'length', e.target.value)} />
          <input type="number" step="any" min="0" placeholder="Width" value={i.width} onChange={e => change(i.id, 'width', e.target.value)} />
          <input type="number" step="any" min="0" placeholder="Height/Depth (optional)" value={i.height} onChange={e => change(i.id, 'height', e.target.value)} />
          <input type="number" step="1" min="1" placeholder="Piece # (optional)" value={i.piece} onChange={e => change(i.id, 'piece', e.target.value)} />
          <button type="button" className="secondary" style={{ gridColumn: '1 / -1' }} onClick={() => setItems(items.filter(x => x.id !== i.id))}>Remove item</button>
        </div>)}
        <div style={{ display: 'flex', gap: 8, marginTop: 8 }}>
          <button type="button" className="secondary" disabled={items.length >= 8} onClick={() => setItems([...items, blankItem()])}>+ Add item</button>
          <button type="button" className="secondary" disabled={piecePreview.busy || !p.files.length} onClick={() => previewPieces(p)}>{piecePreview.busy ? 'Detecting...' : 'Preview piece numbers'}</button>
        </div>
        {piecePreview.productId === p.id && piecePreview.url && <img src={piecePreview.url} alt="Detected pieces" style={{ maxWidth: 320, marginTop: 8, borderRadius: 8 }} />}
      </>}
    </div>;
  }
  function validate() {
    if (!selected.length) return 'Select at least one SKU.';
    if (!total) return 'Set at least one image quantity.';
    // V11.2: one genuine reference photo is enough to request AI-generated views.
    // Do not misrepresent unseen surfaces as guaranteed physically accurate.
    for (const p of selected) {
      if (!p.files.length) return `SKU ${p.sku}: upload at least one genuine product photo.`;
      if (Number(p.counts.dimension || 0) > 0 && p.multiItem) { const issue = multiItemIssue(p); if (issue) return issue; }
      else if (Number(p.counts.dimension || 0) > 0 && !['width', 'height', 'depth', 'diameter'].some(k => Number(p.dimensions[k]) > 0))
        return `Enter at least one real measurement (Length, Breadth, Height or Diameter) for ${p.sku}. Only the values you enter are drawn.`;
    }
    return '';
  }

  async function previewPieces(p) {
    setPiecePreview(old => ({ ...old, busy: true })); setError('');
    try {
      const first = rankFiles(p.files)[0];
      const form = new FormData();
      form.append('files', first, first.name); form.append('category', 'dimension'); form.append('sku', p.sku);
      form.append('items_json', JSON.stringify({ preview: true, count: (p.items || []).length })); // V4: same split as generation
      const r = await authFetch(`${API}/api/studio/generate`, { method: 'POST', body: form });
      if (!r.ok) { const d = await r.json().catch(() => ({})); throw new Error((d.detail && d.detail.message) || `Piece preview failed (HTTP ${r.status}).`); }
      const blob = await r.blob();
      setPiecePreview(old => { if (old.url) URL.revokeObjectURL(old.url); return { productId: p.id, url: URL.createObjectURL(blob), busy: false }; });
    } catch (e) { setError(e.message); setPiecePreview(old => ({ ...old, busy: false })); }
  }
  async function requestImage(p, type, number, opts = {}) {
    const form = new FormData();
    const ranked = rankFiles(p.files);
    ranked.slice(0, type === 'white' ? 2 : 6).forEach(f => form.append('files', f, f.name));
    // DEMAISON_CUSTOM_INFOGRAPHIC_COLOR_V1: use existing backend note field only.
    const extraInstructions = [];
    if (p.autoColourCorrection) {
      extraInstructions.push('Correct minor uneven colour, fading or discoloration in the product photo. Keep the original material, natural texture, design, and intended product colour unchanged. Do not change the product shape or details.');
    }
    const combinedNote = [p.note, ...extraInstructions].filter(Boolean).join('\n');
    form.append('category', type); form.append('sku', p.sku); form.append('note', type === 'dimension' && p.multiItem ? [p.dimensionNote, combinedNote].filter(Boolean).join('\n') : combinedNote);
    ['width', 'height', 'depth', 'diameter', 'unit'].forEach(k => form.append(k, p.dimensions[k] || (k === 'unit' ? 'cm' : '')));
    form.append('variation', String(number));
    if (opts.regeneration) form.append('regeneration', 'true');
    if (type === 'dimension' && p.multiItem) form.append('items_json', JSON.stringify(itemsPayload(p.items || [])));
    if (type === 'infographic') form.append('infographic_theme', p.infographicTheme || 'lifestyle'); // DEMAISON_INFOGRAPHIC_THEMES_V1
    if (type === 'infographic') form.append('infographic_text', p.infographicText || '');
    // DEMAISON_INFOGRAPHIC_DESIGNS_V3: design number - Generate starts at the chosen type (image N -> N-1), every
    // Regenerate sends the next number, so each click is ONE new, structurally different design.
    if (type === 'infographic') form.append('infographic_design', String(opts.designIndex ?? (number - 1)));
    // DEMAISON_PRODUCT_COUNT_V2: the seller's own item count corroborates the automatic product count.
    const setItems = p.multiItem ? itemsPayload(p.items || []) : [];
    if (['infographic', 'lifestyle', 'closeup'].includes(type) && setItems.length >= 2) {
      form.append('set_count', String(setItems.length));
      form.append('item_names', JSON.stringify(setItems.map(i => i.name))); // DEMAISON_IDENTITY_V5
    }
    if (type === 'white') {
      const comparisons = (opts.priorResults || []).filter(image =>
        image.productId === p.id && image.category === 'white' && image.number !== number && image.blob.size <= 6 * 1024 * 1024
      );
      comparisons.slice(0, WHITE_VIEW_LIMIT - 1).forEach(image => form.append('white_comparisons', image.blob, 'previous-view.jpg'));
    }
    const r = await authFetch(`${API}/api/studio/generate`, { method: 'POST', body: form }).finally(() => {
      if (type !== 'dimension') window.dispatchEvent(new Event('maison-usage-updated'));
    });
    if (!r.ok || !r.headers.get('Content-Type')?.startsWith('image/')) {
      // DEMAISON_WHITE_HYBRID_V6: White Background explains what photo is needed in one clear sentence.
      if (type === 'white' && r.status === 422) {
        const d = await r.json().catch(() => ({}));
        const detail = typeof d.detail === 'string' ? d.detail : d.detail?.message;
        if (typeof detail === 'string') throw new Error(`SKU ${p.sku}: ${detail}`);
      }
      throw new Error(IMAGE_GENERATION_FAILED);
    }
    const out = await r.blob();
    const verified = r.headers.get('X-DeMaison-Dimension-Verified');
    if (verified) out.maisonVerification = verified;
    if (r.headers.get('X-DeMaison-Review') === 'failed') out.maisonVerification = 'failed';
    const design = r.headers.get('X-DeMaison-Infographic-Design'); // "index;family;variant"
    if (design) out.maisonDesign = design;
    const whiteMode = r.headers.get('X-DeMaison-White-Mode');
    if (whiteMode) out.maisonWhiteMode = whiteMode;
    if (r.headers.get('X-DeMaison-History') === 'unavailable') {
      out.maisonWarning = 'Could not save to Generated Images. Download this image to keep a copy.';
    }
    return out;
  }
  function makeResult(p, category, number, blob, designIndex, id = crypto.randomUUID()) {
    return {
      id, productId: p.id, sku: p.sku, category: category.key, categoryTitle: category.title, number,
      blob, url: resultUrl(blob), approved: false, warning: blob.maisonWarning || '',
      verification: blob.maisonVerification || '', designIndex, design: blob.maisonDesign || '',
      whiteLabel: WHITE_LABELS[blob.maisonWhiteMode] || '',
    };
  }

  async function prepareGeneration() {
    const problem = validate();
    if (problem) { setError(problem); return; }
    setError('');
    const providerImages = providerImageCount(selected);
    const pending = { products: selected, total, checking: providerImages > 0, unavailable: 0 };
    setConfirm(pending);
    if (!pending.checking) return;

    try {
      const response = await authFetch(`${API}/api/studio/generation-availability`);
      // A frontend can deploy before the backend that exposes this check.
      const availability = response.status === 404 ? {} : await response.json();
      if (!response.ok && response.status !== 404) throw new Error('Availability check failed');
      setConfirm(current => current === pending ? {
        ...pending, checking: false, unavailable: availability.image_provider_configured === false ? providerImages : 0,
      } : current);
    } catch (err) {
      if (!err.sessionExpired) {
        setConfirm(current => current === pending ? {
          ...pending, checking: false, error: 'Image creation is temporarily unavailable. Please try again.',
        } : current);
      }
    }
  }

  async function generate() {
    if (working || !confirm || confirm.checking || confirm.error) return;
    const { products: batchProducts, total: requested, unavailable } = confirm;
    const batchTotal = requested - unavailable;
    if (!batchTotal) return;
    setConfirm(null); setWorking(true); setStep(3); setError(''); setFailedJobs([]); setNotStarted(unavailable);
    results.forEach(r => releaseUrl(r.url));
    setResults([]); setProgress({ done: 0, total: batchTotal });
    const made = [];
    const failures = [];
    const order = unavailable ? ['dimension'] : ['white', 'dimension', 'infographic', 'closeup', 'lifestyle'];
    let done = 0;
    try {
      for (const p of batchProducts) for (const key of order) {
        const category = CATEGORIES.find(c => c.key === key);
        for (let number = 1; number <= p.counts[key]; number++) {
          setMessage([p.sku, category.title, number + '/' + p.counts[key]].join(' · '));
          try {
            const blob = await requestImage(p, key, number, { priorResults: made });
            made.push(makeResult(p, category, number, blob, key === 'infographic' ? number - 1 : undefined));
            setResults([...made]);
            window.dispatchEvent(new Event('maison-history-updated'));
          } catch (err) {
            failures.push({ id: crypto.randomUUID(), productId: p.id, sku: p.sku, category, number, message: key === 'white' ? err.message : '' });
            setFailedJobs([...failures]);
            if (err.sessionExpired) return;
          } finally {
            done++;
            setProgress({ done, total: batchTotal });
          }
        }
      }
    } finally {
      setWorking(false); setStep(4);
      setMessage(made.length + ' images created. ' + failures.length + ' failed.');
    }
  }

  async function retryFailed(job) {
    if (working) return;
    const p = products.find(product => product.id === job.productId);
    if (!p) return;
    setWorking(true); setError('');
    try {
      const designIndex = job.category.key === 'infographic' ? job.number - 1 : undefined;
      const blob = await requestImage(p, job.category.key, job.number, { designIndex, regeneration: true, priorResults: results });
      const item = makeResult(p, job.category, job.number, blob, designIndex, job.id);
      setResults(old => [...old, item]);
      setFailedJobs(old => old.filter(failed => failed.id !== job.id));
      window.dispatchEvent(new Event('maison-history-updated'));
    } catch (err) {
      // Leave the failed image available for another retry, with its latest explanation.
      if (job.category.key === 'white') setFailedJobs(old => old.map(f => f.id === job.id ? { ...f, message: err.message } : f));
    } finally {
      setWorking(false);
    }
  }

  async function regenerate(item) {
    if (working) return;
    const p = products.find(product => product.id === item.productId);
    if (!p) return;
    setWorking(true); setError('');
    const category = CATEGORIES.find(c => c.key === item.category);
    const designIndex = item.category === 'infographic' ? (item.designIndex ?? item.number - 1) + 1 : undefined;
    try {
      const blob = await requestImage(p, item.category, item.number, { designIndex, regeneration: true, priorResults: results });
      const updated = makeResult(p, category, item.number, blob, designIndex, item.id);
      setResults(old => old.map(r => r.id === item.id ? updated : r));
      setTimeout(() => releaseUrl(item.url), 1000);
      window.dispatchEvent(new Event('maison-history-updated'));
    } catch (err) {
      if (!err.sessionExpired) setError(IMAGE_GENERATION_FAILED);
    } finally {
      setWorking(false);
    }
  }
  function downloadOne(item) { const a = document.createElement('a'); a.href = item.url; a.download = `${clean(item.sku)}_${item.category}_${String(item.number).padStart(2, '0')}.jpg`; a.click(); }
  async function exportZip() {
    const zip = new JSZip();
    for (const p of selected) {
      const own = approved.filter(r => r.productId === p.id);
      // Every SKU gets its own directory; categories have separate numbered image sets.
      // DEMAISON_EXACT_V5: flat, deterministic numbering per SKU.
      const ordered = [...own].sort((a, b) => {
        const ac = CATEGORIES.findIndex(c => c.key === a.category);
        const bc = CATEGORIES.findIndex(c => c.key === b.category);
        return ac - bc || a.number - b.number;
      });
      ordered.forEach((r, i) => zip.file(`${clean(p.sku)}/${i + 1}.jpg`, r.blob));
    }
    const out = await zip.generateAsync({ type: 'blob' }); const url = imageURL(out);
    const a = document.createElement('a'); a.href = url; a.download = `${clean(batchName)}_Approved_Images.zip`; a.click(); setTimeout(() => URL.revokeObjectURL(url), 3000);
  }
  return <div className="shell">
    <aside className="sidebar">
      <div className="brand"><img src="/de-maison-logo.png" alt="De Maison Decor logo" /><div><strong>DE MAISON DECOR</strong><small>IMAGE CREATION</small></div></div>
      <div className="nav-label">WORKSPACE</div>
      <button className={`nav ${page === 'create' ? 'active' : ''}`} onClick={() => setPage('create')}><ImagePlus size={18} /> Image Creation</button>
      <button className={`nav ${page === 'usage' ? 'active' : ''}`} onClick={() => setPage('usage')}><BarChart3 size={18} /> Credits</button>
      <button type="button" className={`nav ${page === 'history' ? 'active' : ''}`} onClick={() => setPage('history')}>▧ &nbsp; Generated Images</button>
      <button type="button" className="ma-logout" onClick={onLogout} aria-label="Log out of De Maison Decor"><span aria-hidden="true">↪</span> Logout</button>
    </aside>
    <main className="main">
      <header className="top"><div className="mobile-brand"><img src="/de-maison-logo.png" alt="" /> DE MAISON DECOR</div><span className="top-context">IMAGE CREATION WORKSPACE</span><button type="button" className="ma-logout-mobile" onClick={onLogout} aria-label="Log out">Logout</button></header>
      <div className="container">
        <div className="heading"><div><div className="eyebrow">DE MAISON DECOR / STUDIO</div><h1>{page === 'history' ? 'Generated Images' : page === 'usage' ? 'Credits' : 'Image Creation'}</h1><p>{page === 'history' ? 'All generated images, saved automatically for 30 days.' : page === 'usage' ? 'Track estimated credits and spending per SKU.' : 'Create professional product images, organized beautifully by SKU.'}</p></div></div>
        {page === 'history' ? <GeneratedHistory /> : page === 'usage' ? <DeMaisonReport api={API} authFetch={authFetch} /> : <>
          <div className="stepbar"><span className={step >= 1 ? 'on' : ''}>01 Upload</span><ChevronRight size={15} /><span className={step >= 2 ? 'on' : ''}>02 Configure</span><ChevronRight size={15} /><span className={step >= 3 ? 'on' : ''}>03 Create</span><ChevronRight size={15} /><span className={step >= 4 ? 'on' : ''}>04 Download</span></div>
          {step === 1 && <div className="upload-layout">
            <section className="panel"><div className="section-kicker">SINGLE PRODUCT</div><h2>One product</h2><p>Upload one or two photos for up to four White Background camera views of the whole product.</p><button className="upload-single" disabled={uploading} onClick={() => imageRef.current?.click()}><ImagePlus size={27} /><span>Choose product photos</span><small>JPG, PNG or WEBP</small></button><input ref={imageRef} type="file" multiple hidden accept="image/jpeg,image/png,image/webp" onChange={e => { const f = [...e.target.files]; e.target.value = ''; handleImport(f, 'single'); }} /></section>
            <section className="panel batch-panel"><div className="section-kicker">MULTIPLE PRODUCTS</div><h2>Bulk product photos</h2><p>Upload a folder or ZIP with one or two product photos per SKU.</p>
              <div className={`dropzone ${dragging ? 'dragging' : ''}`} onDragOver={e => { e.preventDefault(); setDragging(true); }} onDragLeave={e => { e.preventDefault(); setDragging(false); }} onDrop={e => { e.preventDefault(); setDragging(false); const files = Array.from(e.dataTransfer.files); if (files.length === 1 && /\.zip$/i.test(files[0].name)) handleImport(files, 'zip'); else handleImport(files, 'drop', e.dataTransfer.items); }}><UploadCloud size={31} /><strong>Drop your photos, folder or ZIP</strong><small>Or choose one of the options below</small><div className="drop-actions"><button disabled={uploading} onClick={() => batchImagesRef.current?.click()}><ImagePlus size={16} /> Select photos</button><button disabled={uploading} onClick={() => folderRef.current?.click()}><FolderOpen size={16} /> Select folder</button><button disabled={uploading} onClick={() => zipRef.current?.click()}><FileArchive size={16} /> Select ZIP</button></div></div>
              <input ref={batchImagesRef} type="file" hidden multiple accept="image/jpeg,image/png,image/webp" onChange={e => { const files = [...e.target.files]; e.target.value = ''; handleImport(files, 'photos'); }} /><input ref={folderRef} type="file" hidden multiple webkitdirectory="" directory="" onChange={e => { const f = [...e.target.files]; e.target.value = ''; handleImport(f, 'folder'); }} /><input ref={zipRef} type="file" accept=".zip,application/zip" hidden onChange={e => { const f = [...e.target.files]; e.target.value = ''; handleImport(f, 'zip'); }} />
            </section><div className="notice full"><ShieldCheck size={18} /> Original images remain unchanged. The final ZIP contains one folder per SKU, with images numbered directly inside each SKU folder.</div></div>}
          {step === 2 && <><div className="section-top"><div><h2>Configure image creation</h2><p>{products.length} SKU(s) imported · {total} images selected</p></div><button className="secondary" onClick={() => setStep(1)}><ArrowLeft size={16} /> Change upload</button></div>
            <div className="toolbar"><div className="presets"><button onClick={applyPreset}>Full set: 8 per SKU <small>4 white + 4 others</small></button></div><div className="search"><Search size={17} /><input placeholder="Find SKU" value={query} onChange={e => setQuery(e.target.value)} /></div></div>
            <div className="sku-list">{visible.map(p => <section className="sku-card" key={p.id}><div className="sku-header"><label className="sku-title"><input type="checkbox" checked={p.selected} onChange={e => patch(p.id, { selected: e.target.checked })} /><span className="sku-icon"><Package size={19} /></span><span><strong>{p.sku}</strong><small>{p.files.length} original photo(s)</small></span></label><b>{Object.values(p.counts).reduce((s, n) => s + n, 0)} images</b></div><div className="thumbs">{p.files.slice(0, 5).map((f, i) => <FileThumb key={`${p.id}-${i}`} file={f} />)}{p.files.length > 5 && <span>+{p.files.length - 5}</span>}</div>
              <div className="qty-grid">
                {CATEGORIES.map(c => <div className="qty" key={c.key}>
                  <span>{c.title}</span>
                  <div className="count">
                    <button onClick={() => quantity(p.id, c.key, -1)} aria-label={`Decrease ${c.title}`}><Minus size={14} /></button>
                    <strong>{p.counts[c.key]}</strong>
                    <button
                      disabled={c.key === 'white' && p.counts.white >= WHITE_VIEW_LIMIT}
                      onClick={() => quantity(p.id, c.key, 1)}
                      aria-label={`Increase ${c.title}`}
                    ><Plus size={14} /></button>
                  </div>
                </div>)}
              </div>
              <div className="sku-extras">
                  {/* DEMAISON_COMPACT_OPTIONS_V3: two-row compact UI; original requestImage note flow unchanged. */}
                  <label>Special instructions<input value={p.note} placeholder="Optional product-specific instructions" onChange={e => patch(p.id, { note: e.target.value })} /></label>
                  <section style={{ width: '100%', minWidth: 0, boxSizing: 'border-box', border: '1px solid #454039', borderRadius: 12, padding: 12, background: '#1b1d22', display: 'grid', gap: 10 }}>
                    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10, flexWrap: 'wrap' }}>
                      <strong style={{ fontSize: 13, color: '#f2e6d4' }}>Product Customization</strong>
                      <small style={{ color: '#aaa9a9' }}>Optional · per SKU</small>
                    </div>
                    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 240px), 1fr))', gap: 10, alignItems: 'stretch' }}>
                      <label style={{ display: 'flex', alignItems: 'center', gap: 10, padding: '9px 11px', border: p.autoColourCorrection ? '1px solid #d5ab6c' : '1px solid #44464b', background: p.autoColourCorrection ? '#332b20' : '#23262d', borderRadius: 9, cursor: 'pointer', minWidth: 0 }}>
                        <input type="checkbox" checked={!!p.autoColourCorrection} onChange={e => patch(p.id, { autoColourCorrection: e.target.checked })} style={{ width: 19, height: 19, minWidth: 19, accentColor: '#d7ac68', margin: 0, cursor: 'pointer' }} />
                        <span style={{ display: 'grid', gap: 2, minWidth: 0 }}><strong style={{ fontSize: 13, color: '#f2e6d4' }}>Auto Colour Correction</strong><small style={{ color: '#aaa9a9', fontSize: 11 }}>Fix minor colour variation</small></span>
                      </label>
                      <label style={{ display: 'grid', gap: 4, minWidth: 0, fontSize: 12, color: '#e8d7bc' }}>
                        <span>Custom Infographic Text <small style={{ color: '#aaa9a9' }}>(optional)</small></span>
                        <input value={p.infographicText || ''} maxLength={1000} placeholder="Type your infographic wording..." onChange={e => patch(p.id, { infographicText: e.target.value })} style={{ width: '100%', minWidth: 0, height: 36, boxSizing: 'border-box', padding: '7px 10px', borderRadius: 8, background: '#14171c', color: '#f4f0e8', border: '1px solid #55525a', font: 'inherit' }} />
                      </label>
                    </div>
                    {/* DEMAISON_INFOGRAPHIC_THEMES_V1: minimal theme selector, same styling as the existing controls. */}
                    <label style={{ display: 'grid', gap: 4, minWidth: 0, fontSize: 12, color: '#e8d7bc' }}>
                      <span>Infographic Layout</span>
                      <select value={p.infographicTheme || 'lifestyle'} onChange={e => patch(p.id, { infographicTheme: e.target.value })} style={{ width: '100%', height: 36, minWidth: 0, boxSizing: 'border-box', padding: '6px 9px', borderRadius: 8, background: '#23262d', color: '#e8c995', border: '1px solid #65543d' }}>
                        <option value="lifestyle">Type 1 - Luxury Lifestyle (default)</option>
                        <option value="editorial">Type 2 - Premium Editorial</option>
                        <option value="studio">Type 3 - Luxury Studio</option>
                      </select>
                    </label>
                    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 240px), 1fr))', gap: 10, alignItems: 'end' }}>
                      <label style={{ display: 'grid', gap: 4, minWidth: 0, fontSize: 12, color: '#e8d7bc' }}>
                        <span>Home Decor — Quick Examples</span>
                        <select id={`dmd-example-${p.id}`} defaultValue="" style={{ width: '100%', height: 36, minWidth: 0, boxSizing: 'border-box', padding: '6px 9px', borderRadius: 8, background: '#23262d', color: '#e8c995', border: '1px solid #65543d' }}>
                          <option value="">Choose from 15 examples...</option>
                          {['Premium Leather Finish','Elegant Home Decor','Handcrafted with Care','Timeless Classic Design','Luxury Decorative Accent','Beautiful Textured Finish','Modern Minimalist Style','Premium Quality Material','Perfect for Gifting','Stylish Tabletop Decor','Sophisticated Home Styling','Classic & Contemporary','Elegant Storage Solution','Statement Decor Piece','Designed for Everyday Elegance'].map(x => <option key={x} value={x}>{x}</option>)}
                        </select>
                      </label>
                      <button type="button" onClick={() => {
                        const el = document.getElementById(`dmd-example-${p.id}`);
                        const example = el?.value;
                        if (!example) return;
                        const current = (p.infographicText || '').trim();
                        if (current.split(' | ').includes(example)) return;
                        patch(p.id, { infographicText: [current, example].filter(Boolean).join(' | ').slice(0, 1000) });
                        el.value = '';
                      }} style={{ height: 36, border: '1px solid #b58b51', background: '#342a1c', color: '#f1ce96', borderRadius: 8, cursor: 'pointer', padding: '6px 14px', fontWeight: 600, fontSize: 12 }}>+ Add selected example</button>
                    </div>
                  </section>
                  <div className="dimension"><span>Dimensions (needed only for Dimension images)</span><div>{[{ key: 'width', label: 'Length (L)' }, { key: 'depth', label: 'Breadth (B)' }, { key: 'height', label: 'Height (H)' }, { key: 'diameter', label: 'Diameter (Ø, optional)' }].map(({ key, label }) => <input key={key} type="number" step="any" min="0" value={p.dimensions[key]} placeholder={label} onChange={e => patch(p.id, { dimensions: { ...p.dimensions, [key]: e.target.value } })} />)}<select value={p.dimensions.unit} onChange={e => patch(p.id, { dimensions: { ...p.dimensions, unit: e.target.value } })}><option value="cm">cm</option><option value="mm">mm</option><option value="in">in</option></select></div></div>{multiItemPanel(p)}</div></section>)}</div>
            <div className="bottom-actions"><span>{selected.length} SKUs · {total} requested images</span><button className="primary" onClick={prepareGeneration}><Sparkles size={17} /> Create {total} images</button></div></>}
          {step === 3 && <section className="progress-panel"><div className="pulse"><Sparkles size={30} /></div><h2>{working ? 'Creating your images' : 'Generation finished'}</h2><p>{message}</p><strong>{progress.done} / {progress.total}</strong><progress value={progress.done} max={progress.total || 1} /><small>Keep this tab open until complete.</small>{completed && <button className="primary" onClick={() => setStep(4)}>Review images <ChevronRight size={16} /></button>}</section>}
          {step === 4 && <><div className="section-top"><div><h2>Review & download</h2><p>{approved.length} approved / {results.length} created · {failedJobs.length} failed</p></div><div className="review-btns"><button className="secondary" onClick={() => setResults(prev => prev.map(r => ({ ...r, approved: r.verification !== 'failed' })))} disabled={!results.some(r => r.verification !== 'failed')}>Approve all</button><button className="primary" onClick={exportZip} disabled={!approved.length}><Download size={16} /> Download SKU ZIP ({approved.length})</button></div></div>
            {notStarted > 0 && <div className="notice full" role="status">Image generation was unavailable for {notStarted} of your selections. You can find them in SKU settings.</div>}
            <div className="filterline"><button className={categoryFilter === 'all' ? 'chosen' : ''} onClick={() => setCategoryFilter('all')}>All images</button>{CATEGORIES.map(c => <button key={c.key} className={categoryFilter === c.key ? 'chosen' : ''} onClick={() => setCategoryFilter(c.key)}>{c.title}</button>)}</div>
            <div className="gallery">{results.filter(r => categoryFilter === 'all' || r.category === categoryFilter).map(r => <div className="image-card" key={r.id}><div className="image-box"><img src={r.url} alt={`${r.sku} - ${r.categoryTitle}`} /><span>{r.categoryTitle}</span></div><div className="image-details"><strong>{r.sku}</strong><small>Image {String(r.number).padStart(2, '0')}{r.whiteLabel && <span> · {r.whiteLabel}</span>}{r.design && <span style={{ color: '#c9b48f' }}> · {designLabel(r.design)}</span>}</small>{r.verification === 'failed' && <small style={{ color: '#e5484d', display: 'block', fontWeight: 600 }}>{IMAGE_GENERATION_FAILED}</small>}{r.warning && r.verification !== 'failed' && <small style={{ color: '#e0b25a', display: 'block' }}>{r.warning}</small>}<div><button className={`approve ${r.approved ? 'approved' : ''}`} disabled={r.verification === 'failed'} onClick={() => setResults(prev => prev.map(x => x.id === r.id ? { ...x, approved: !x.approved } : x))}><Check size={15} /> {r.approved ? 'Approved' : 'Approve'}</button><button disabled={working} title={r.category === 'infographic' ? 'Regenerate with a new design' : 'Regenerate image'} onClick={() => regenerate(r)}><RefreshCw size={15} /></button><button title="Download this image" onClick={() => downloadOne(r)}><Download size={15} /></button></div></div></div>)}</div>
            {failedJobs.length > 0 && <section className="panel" aria-label="Images to retry">
              <h3>Images to retry</h3>
              {failedJobs.some(job => !job.message) && <ErrorText value={IMAGE_GENERATION_FAILED} />}
              {failedJobs.map(job => <div key={job.id} className="bottom-actions">
                <strong>{job.sku} · {job.category.title} #{job.number}{job.message && <small style={{ display: 'block', fontWeight: 400, color: '#e0b25a' }}>{job.message.replace(`SKU ${job.sku}: `, '')}</small>}</strong>
                <button className="secondary" disabled={working} onClick={() => retryFailed(job)}>Retry image</button>
              </div>)}
            </section>}
            <div className="bottom-actions"><button className="secondary" onClick={() => setStep(2)}>Back to SKU settings</button><button className="primary" disabled={!approved.length} onClick={exportZip}><Download size={16} /> Export approved images</button></div></>}
          <ErrorText value={error} />
          {confirm && <div className="overlay"><div className="dialog" role="dialog" aria-modal="true" aria-labelledby="create-dialog-title">
            <button className="close" onClick={() => setConfirm(null)} aria-label="Close"><X size={19} /></button>
            <Sparkles size={26} className="gold" />
            <h2 id="create-dialog-title">{confirm.checking ? 'Checking image availability' : 'Start creating?'}</h2>
            {confirm.error && <p role="alert">{confirm.error}</p>}
            {confirm.unavailable > 0 && <p role="status">
              Image generation is unavailable for {confirm.unavailable} of your {confirm.total} selections.
              {confirm.total > confirm.unavailable && ' You can create the available images now.'}
            </p>}
            {!confirm.checking && !confirm.error && !confirm.unavailable && <p>
              {confirm.products.length} SKU(s), {confirm.total} images. Dimension renders locally. White Background, Lifestyle, Infographic and Close-up use Gemini credits.
            </p>}
            <div className="dialog-actions">
              <button className="secondary" onClick={() => setConfirm(null)}>Cancel</button>
              {!confirm.checking && !confirm.error && confirm.total > confirm.unavailable && <button className="primary" onClick={generate}>
                {confirm.unavailable ? `Create ${confirm.total - confirm.unavailable} available images` : 'Confirm & create'}
              </button>}
            </div>
          </div></div>}
        </>}
      </div>
      <nav className="mobile-nav"><button className={page === 'create' ? 'active' : ''} onClick={() => setPage('create')}><ImagePlus size={19} /> Create</button><button className={page === 'usage' ? 'active' : ''} onClick={() => setPage('usage')}><BarChart3 size={19} /> Credits</button><button type="button" className={page === 'history' ? 'active' : ''} onClick={() => setPage('history')}><Layers size={19} /> Images</button></nav>
    </main>
  </div>;
}


// DEMAISON_INFOGRAPHIC_DESIGNS_V3: "index;family;variant" -> short card label.
const DESIGN_FAMILIES = { lifestyle: 'Type 1 Luxury Lifestyle', editorial: 'Type 2 Premium Editorial', studio: 'Type 3 Luxury Studio' };
function designLabel(value) {
  const [index, family, variant] = String(value || '').split(';');
  return DESIGN_FAMILIES[family] || (family ? `${family} ${variant || ''}`.trim() : `Design ${Number(index) + 1}`);
}

export default function App() {
  return <AuthGate>{(logout) => <StudioApp onLogout={logout} />}</AuthGate>;
}
