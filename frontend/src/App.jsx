import AuthGate from './AuthGate';
import './auth.css';
// DEMAISON_V18_REVIEW_FIX
// DEMAISON_V17_REFERENCE_DELIVERABLE
// DEMAISON_ALL_GEMINI_V15
// DEMAISON_SINGLE_PHOTO_V11_2
// DEMAISON_CLIENT_FINAL_V10
import DeMaisonReport from './DeMaisonReport';
import GeneratedHistory from './GeneratedHistory';
import { useEffect, useMemo, useRef, useState } from 'react';
import JSZip from 'jszip';
import { UploadCloud, ImagePlus, FolderOpen, FileArchive, Package, ChevronRight, ArrowLeft, Plus, Minus, Download, Check, RefreshCw, BarChart3, Wallet, Layers3, AlertCircle, X, Search, ShieldCheck, Sparkles } from 'lucide-react';
import './index.css';

const API = (import.meta.env.VITE_API_URL || 'http://localhost:8000').replace(/\/$/, '');
const CATEGORIES = [
  { key: 'white', title: 'White Background' }, { key: 'lifestyle', title: 'Lifestyle' },
  { key: 'infographic', title: 'Infographic' }, { key: 'dimension', title: 'Dimension' },
  { key: 'closeup', title: 'Close-up' },
];
const blankCounts = () => Object.fromEntries(CATEGORIES.map(c => [c.key, 0]));
const imgFile = name => /\.(jpe?g|png|webp)$/i.test(name) && !/(^|\/)(\.|__MACOSX)/.test(name);
const clean = name => String(name || 'Product').replace(/[\\/:*?"<>|\x00-\x1f]/g, '_').trim() || 'Product';
const display = value => Number(value || 0).toLocaleString('en-IN');
const readSaved = (key, fallback) => { try { return JSON.parse(localStorage.getItem(key)) ?? fallback; } catch { return fallback; } };
function imageURL(blob) { return URL.createObjectURL(blob); }
function FileThumb({ file }) {
  const [url, setUrl] = useState('');
  useEffect(() => { if (!file) return; const u = imageURL(file); setUrl(u); return () => URL.revokeObjectURL(u); }, [file]);
  return url ? <img className="thumb" src={url} alt={file.name} /> : null;
}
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
  const paths = valid.map(item => item.path.replace(/\\/g, '/').split('/').filter(Boolean));
  const tops = new Set(paths.map(parts => parts[0]));
  const seconds = new Set(paths.filter(parts => parts.length >= 3).map(parts => parts[1]));
  // Accept "Collection/SKU/photos", "SKU/photos", or one SKU folder.
  const rootName = paths[0]?.[0] || '';
  const stripCollectionRoot = type !== 'single' && tops.size === 1 &&
    paths.some(parts => parts.length >= 3) &&
    !paths.some(parts => parts.length === 2);
  const groups = new Map();
  for (let i = 0; i < valid.length; i++) {
    const item = valid[i];
    const parts = paths[i];
    const sku = type === 'single' ? item.file.name.replace(/\.[^.]+$/, '')
      : stripCollectionRoot ? (parts[1] || parts[0]) : parts[0];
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
  const limit = url.includes('/studio/generate') ? 240000 : 90000;
  const timer = setTimeout(() => controller.abort(), limit);
  let response;
  try {
    response = await fetch(url, { ...options, credentials: 'include', signal: controller.signal });
  } catch (e) {
    if (e.name === 'AbortError') throw new Error('The server took too long to respond. Please try again in a moment.');
    throw new Error('Could not reach the server. Please check your connection and try again.');
  } finally { clearTimeout(timer); }
  if (response.status === 401) window.dispatchEvent(new Event('maison-auth-expired'));
  return response;
};

function StudioApp({ onLogout }) {
  const imageRef = useRef(null), folderRef = useRef(null), zipRef = useRef(null);
  const [page, setPage] = useState('create'), [step, setStep] = useState(1);
  const [batchName, setBatchName] = useState('New Collection');
  const [products, setProducts] = useState([]), [results, setResults] = useState([]);
  const [query, setQuery] = useState(''), [uploading, setUploading] = useState(false), [dragging, setDragging] = useState(false);
  const [working, setWorking] = useState(false), [message, setMessage] = useState(''), [error, setError] = useState('');
  const [progress, setProgress] = useState({ done: 0, total: 0 });
  const [usage, setUsage] = useState({}), [usageHistory, setUsageHistory] = useState(() => readSaved('dmd_usage_report_v1', []));
  const [balance, setBalance] = useState(() => readSaved('dmd_balance_v1', { amount: '', date: '' }));
  const [balanceEdit, setBalanceEdit] = useState(''), [confirm, setConfirm] = useState(false);
  const [categoryFilter, setCategoryFilter] = useState('all');
  const [piecePreview, setPiecePreview] = useState({ productId: '', url: '', busy: false }); // DEMAISON_MULTI_ITEM_DIMENSIONS_V1
  const selected = products.filter(p => p.selected);
  const total = selected.reduce((s, p) => s + Object.values(p.counts).reduce((a, v) => a + v, 0), 0);
  const approved = results.filter(r => r.approved);
  const completed = progress.total > 0 && progress.done === progress.total && !working;
  const visible = useMemo(() => products.filter(p => p.sku.toLowerCase().includes(query.toLowerCase())), [products, query]);
  async function refreshUsage() { try { const r = await authFetch(`${API}/api/maison/usage`); if (!r.ok) throw Error(); setUsage(await r.json()); } catch { setUsage(old => ({ ...old, offline: true })); } }
  useEffect(() => { refreshUsage(); }, []);
  useEffect(() => { localStorage.setItem('dmd_usage_report_v1', JSON.stringify(usageHistory)); }, [usageHistory]);
  useEffect(() => { localStorage.setItem('dmd_balance_v1', JSON.stringify(balance)); }, [balance]);
  useEffect(() => () => { results.forEach(r => URL.revokeObjectURL(r.url)); }, []);
  function configure(entries, type, label) {
    const ps = groupedProducts(entries, type);
    if (!ps.length) throw new Error('No JPG, PNG or WEBP images found.');
    results.forEach(r => URL.revokeObjectURL(r.url));
    setProducts(ps); setResults([]); setProgress({ done: 0, total: 0 }); setBatchName(label || 'Product Collection');
    setPage('create'); setStep(2); setMessage(`${ps.length} SKU${ps.length === 1 ? '' : 's'} imported.`);
  }
  async function handleImport(files, type, items) {
    setUploading(true); setError('');
    try {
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
  function quantity(id, key, delta) { setProducts(prev => prev.map(p => p.id === id ? { ...p, counts: { ...p.counts, [key]: Math.max(0, Math.min(30, p.counts[key] + delta)) } } : p)); }
  function applyPreset(type) { const counts = type === 'A' ? { white: 4, lifestyle: 1, infographic: 1, dimension: 1, closeup: 1 } : { white: 4, lifestyle: 1, infographic: 1, dimension: 1, closeup: 1 }; setProducts(prev => prev.map(p => p.selected ? { ...p, counts: { ...counts } } : p)); }
  // DEMAISON_MULTI_ITEM_DIMENSIONS_V1: optional per-item measurements; the single-product flow is unchanged.
  const blankItem = () => ({ id: crypto.randomUUID(), name: '', length: '', width: '', height: '', unit: 'cm', piece: '' });
  const itemsPayload = items => items.map(({ id, ...rest }) => ({ ...rest, name: rest.name.trim() }));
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

  // DEMAISON_WHITE_VIEWS_V5: angle 1 front, 2 three-quarter, 3 side, 4 top (file names may say which).
  function angleRank(f) {
    const n = f.name.toLowerCase();
    if (/front|^1[._ -]/.test(n)) return 1;
    if (/three.?quarter|45.?deg|angled?|^2[._ -]/.test(n)) return 2;
    if (/side|profile|^3[._ -]/.test(n)) return 3;
    if (/top|overhead|^4[._ -]/.test(n)) return 4;
    return 99;
  }
  function rankFiles(files) {
    return [...files].sort((a, b) => angleRank(a) - angleRank(b));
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
    // DEMAISON_CLIENT_FINAL_V10: front / side / top / three-quarter order.
    const form = new FormData();
    const ranked = rankFiles(p.files);
    // V11.2: prefer a matching supplied angle, but accept just one photo.
    const named = type === 'white' ? ranked.find(f => angleRank(f) === number) : undefined;
    const preferred = named || ranked[0];
    // "named": this photo already shows the requested angle; "primary": the main photo for angle 1.
    const angleSource = type !== 'white' ? '' : named ? 'named' : number === 1 ? 'primary' : '';
    const sourceFiles = preferred ? [preferred, ...ranked.filter(f => f !== preferred)] : [];
    sourceFiles.slice(0, 6).forEach(f => form.append('files', f, f.name));
    // DEMAISON_CUSTOM_INFOGRAPHIC_COLOR_V1: use existing backend note field only.
    const extraInstructions = [];
    if (p.autoColourCorrection) {
      extraInstructions.push('Correct minor uneven colour, fading or discoloration in the product photo. Keep the original material, natural texture, design, and intended product colour unchanged. Do not change the product shape or details.');
    }
    if (type === 'infographic' && p.infographicText?.trim()) {
      extraInstructions.push('For this infographic, use ONLY the following client-provided wording for visible text. Do not invent specifications, measurements, claims, or additional text: ' + p.infographicText.trim());
    }
    const combinedNote = [p.note, ...extraInstructions].filter(Boolean).join('\n');
    form.append('category', type); form.append('sku', p.sku); form.append('note', type === 'dimension' && p.multiItem ? [p.dimensionNote, combinedNote].filter(Boolean).join('\n') : combinedNote);
    ['width', 'height', 'depth', 'diameter', 'unit'].forEach(k => form.append(k, p.dimensions[k] || (k === 'unit' ? 'cm' : '')));
    form.append('variation', String(number));
    if (type === 'dimension' && p.multiItem) form.append('items_json', JSON.stringify(itemsPayload(p.items || [])));
    if (type === 'infographic') form.append('infographic_theme', p.infographicTheme || 'lifestyle'); // DEMAISON_INFOGRAPHIC_THEMES_V1
    if (type === 'infographic') form.append('infographic_text', p.infographicText || '');
    if (angleSource) form.append('angle_source', angleSource);
    // DEMAISON_INFOGRAPHIC_DESIGNS_V3: design number - Generate starts at the chosen type (image N -> N-1), every
    // Regenerate sends the next number, so each click is ONE new, structurally different design.
    if (type === 'infographic') form.append('infographic_design', String(opts.designIndex ?? (number - 1)));
    // DEMAISON_PRODUCT_COUNT_V2: the seller's own item count corroborates the automatic product count.
    const setItems = p.multiItem ? itemsPayload(p.items || []) : [];
    if (['infographic', 'lifestyle', 'closeup', 'white'].includes(type) && setItems.length >= 2) {
      form.append('set_count', String(setItems.length));
      form.append('item_names', JSON.stringify(setItems.map(i => i.name))); // DEMAISON_IDENTITY_V5
    }
    const r = await authFetch(`${API}/api/studio/generate`, { method: 'POST', body: form });
    if (!r.ok) {
      const detail = await r.json().catch(() => ({}));
      if ((r.status === 422 || r.status === 503) && type === 'dimension' && p.multiItem && detail.detail && detail.detail.message) throw new Error(`${p.sku} multi-item dimensions: ${detail.detail.message}`);
      // Seller-correctable 422 (e.g. an invalid dimension value): show the server's message, no credits were used.
      if (r.status === 422 && typeof detail.detail === 'string' && detail.detail) throw new Error(`${p.sku} ${type}: ${detail.detail}`);
      if (r.status === 422 && detail.detail && detail.detail.message) throw new Error(`${p.sku} ${type}: ${detail.detail.message}`);
      throw new Error(`${p.sku} ${type}: Image generation could not be completed. Please try again.`);
    }
    const out = await r.blob();
    // DEMAISON_CLIENT_MESSAGES_V5: ready | review | failed + a professional message (no technical details).
    const review = r.headers.get('X-DeMaison-Review') || '';
    const clientMessage = r.headers.get('X-DeMaison-Client-Message') || '';
    if (review === 'review') out.maisonWarning = clientMessage || 'Manual review recommended. Please check product details and image quality.';
    const verified = r.headers.get('X-DeMaison-Dimension-Verified'); // dimension: passed | failed | unavailable
    if (verified) out.maisonVerification = verified;
    if (review === 'failed') { out.maisonVerification = 'failed'; out.maisonWarning = clientMessage; }
    const design = r.headers.get('X-DeMaison-Infographic-Design'); // "index;family;variant"
    if (design) out.maisonDesign = design;
    return out;
  }
  async function composeFromWhite(p, type, heroBlob) {
    // DEMAISON_CLIENT_FINAL_V10: local composition, no image credits.
    const form = new FormData();
    form.append('file', heroBlob, 'source.jpg');
    form.append('category', type);
    form.append('sku', p.sku);
    ['width', 'height', 'depth', 'unit'].forEach(k => form.append(k, p.dimensions[k] || (k === 'unit' ? 'cm' : '')));
    const r = await authFetch(`${API}/api/studio/compose-local`, { method: 'POST', body: form });
    if (!r.ok) throw new Error(`${p.sku} ${type}: Image generation could not be completed. Please try again.`);
    return r.blob();
  }

  async function generate() {
    const problem = validate(); if (problem) { setError(problem); setConfirm(false); setStep(2); return; }
    setConfirm(false); setWorking(true); setStep(3); setError(''); setResults([]); setProgress({ done: 0, total });
    const made = []; const log = []; let done = 0;
    generationLoop: for (const p of selected) for (const cat of [...CATEGORIES].sort((a,b) =>
      ({white:1,dimension:2,infographic:3,closeup:4,lifestyle:5}[a.key] || 99) -
      ({white:1,dimension:2,infographic:3,closeup:4,lifestyle:5}[b.key] || 99))) for (let i = 1; i <= p.counts[cat.key]; i++) {
      setMessage(`${p.sku} · ${cat.title} · ${i}/${p.counts[cat.key]}`);
      const before = await authFetch(`${API}/api/maison/usage`).then(r => r.ok ? r.json() : null).catch(() => null);
      let success = false;
      try {
        const blob = await requestImage(p, cat.key, i);
        const item = { id: crypto.randomUUID(), productId: p.id, sku: p.sku, category: cat.key, categoryTitle: cat.title, number: i, blob, url: imageURL(blob), approved: false, warning: blob.maisonWarning || '', verification: blob.maisonVerification || '', designIndex: cat.key === 'infographic' ? i - 1 : undefined, design: blob.maisonDesign || '' };
        made.push(item); setResults([...made]); window.dispatchEvent(new Event('maison-history-updated')); success = blob.maisonVerification !== 'failed';
      } catch (e) { log.push(`${p.sku} / ${cat.title}: ${e.message}`); setError(log.join(' | ')); break generationLoop; }
      const after = await authFetch(`${API}/api/maison/usage`).then(r => r.ok ? r.json() : null).catch(() => null);
      const row = { id: crypto.randomUUID(), date: new Date().toLocaleString(), sku: p.sku, category: cat.title, image: i, success,
        requests: before && after ? Math.max(0, (after.requests || 0) - (before.requests || 0)) : null,
        inputTokens: before && after ? Math.max(0, (after.input_tokens || 0) - (before.input_tokens || 0)) : null,
        outputTokens: before && after ? Math.max(0, (after.output_tokens || 0) - (before.output_tokens || 0)) : null };
      setUsageHistory(prev => [row, ...prev].slice(0, 2000)); done++; setProgress({ done, total });
    }
    setWorking(false); setStep(4); setMessage(`${made.length} images created. ${log.length} failed. Review before export.`); refreshUsage();
  }
  async function regenerate(item) {
    if (working) return; const p = products.find(p => p.id === item.productId); if (!p) return;
    setWorking(true); setError('');
    const before = await authFetch(`${API}/api/maison/usage`).then(r => r.ok ? r.json() : null).catch(() => null);
    let success = false;
    // DEMAISON_INFOGRAPHIC_DESIGNS_V3: an infographic regeneration asks for the NEXT design (one image per click).
    const nextDesign = item.category === 'infographic' ? (item.designIndex ?? item.number - 1) + 1 : undefined;
    try { const blob = await requestImage(p, item.category, item.number, { designIndex: nextDesign }); const url = imageURL(blob);
      setResults(old => old.map(r => r.id === item.id ? { ...r, blob, url, approved: false, warning: blob.maisonWarning || '', verification: blob.maisonVerification || '', designIndex: nextDesign, design: blob.maisonDesign || '' } : r));
      // Keep old URL alive until after state change so displayed image does not flash.
      setTimeout(() => URL.revokeObjectURL(item.url), 1000); success = blob.maisonVerification !== 'failed';
    } catch (e) { setError(e.message); }
    const after = await authFetch(`${API}/api/maison/usage`).then(r => r.ok ? r.json() : null).catch(() => null);
    setUsageHistory(prev => [{ id: crypto.randomUUID(), date: new Date().toLocaleString(), sku: p.sku, category: item.categoryTitle + ' (retry)', image: item.number, success,
      requests: before && after ? Math.max(0, (after.requests || 0) - (before.requests || 0)) : null,
      inputTokens: before && after ? Math.max(0, (after.input_tokens || 0) - (before.input_tokens || 0)) : null,
      outputTokens: before && after ? Math.max(0, (after.output_tokens || 0) - (before.output_tokens || 0)) : null }, ...prev].slice(0, 2000));
    setWorking(false); refreshUsage();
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
      <button className={`nav ${page === 'usage' ? 'active' : ''}`} onClick={() => { setPage('usage'); refreshUsage(); }}><BarChart3 size={18} /> Credits & Report</button>
      <button type="button" className={`nav ${page === 'history' ? 'active' : ''}`} onClick={() => setPage('history')}>▧ &nbsp; Generated Images</button>
      <button type="button" className="ma-logout" onClick={onLogout} aria-label="Log out of De Maison Decor"><span aria-hidden="true">↪</span> Logout</button>
    </aside>
    <main className="main">
      <header className="top"><div className="mobile-brand"><img src="/de-maison-logo.png" alt="" /> DE MAISON DECOR</div><span className="top-context">IMAGE CREATION WORKSPACE</span><button type="button" className="ma-logout-mobile" onClick={onLogout} aria-label="Log out">Logout</button></header>
      <div className="container">
        <div className="heading"><div><div className="eyebrow">DE MAISON DECOR / STUDIO</div><h1>{page === 'history' ? 'Generated Images' : page === 'usage' ? 'Credits & usage report' : 'Image Creation'}</h1><p>{page === 'history' ? 'All generated images, saved automatically for 30 days.' : page === 'usage' ? 'Generation activity, recorded tokens and billing balance.' : 'Create professional product images, organized beautifully by SKU.'}</p></div></div>
        {page === 'history' ? <GeneratedHistory /> : page === 'usage' ? <DeMaisonReport /> : <>
          <div className="stepbar"><span className={step >= 1 ? 'on' : ''}>01 Upload</span><ChevronRight size={15} /><span className={step >= 2 ? 'on' : ''}>02 Configure</span><ChevronRight size={15} /><span className={step >= 3 ? 'on' : ''}>03 Create</span><ChevronRight size={15} /><span className={step >= 4 ? 'on' : ''}>04 Download</span></div>
          {step === 1 && <div className="upload-layout">
            <section className="panel"><div className="section-kicker">SINGLE PRODUCT</div><h2>One image</h2><p>Upload one product photo to request the full 8-image set. Additional angles are optional.</p><button className="upload-single" disabled={uploading} onClick={() => imageRef.current?.click()}><ImagePlus size={27} /><span>Choose product image</span><small>JPG, PNG or WEBP</small></button><input ref={imageRef} type="file" hidden accept="image/jpeg,image/png,image/webp" onChange={e => { const f = [...e.target.files]; e.target.value = ''; handleImport(f, 'single'); }} /></section>
            <section className="panel batch-panel"><div className="section-kicker">MULTIPLE PRODUCTS</div><h2>SKU folder or ZIP</h2><p>Each SKU subfolder is treated as a separate product. Generated images return to the corresponding SKU folder.</p>
              <div className={`dropzone ${dragging ? 'dragging' : ''}`} onDragOver={e => { e.preventDefault(); setDragging(true); }} onDragLeave={e => { e.preventDefault(); setDragging(false); }} onDrop={e => { e.preventDefault(); setDragging(false); const files = Array.from(e.dataTransfer.files); if (files.length === 1 && /\.zip$/i.test(files[0].name)) handleImport(files, 'zip'); else handleImport(files, 'drop', e.dataTransfer.items); }}><UploadCloud size={31} /><strong>Drag & drop your folder or ZIP</strong><small>Or choose one of the options below</small><div className="drop-actions"><button disabled={uploading} onClick={() => folderRef.current?.click()}><FolderOpen size={16} /> Select folder</button><button disabled={uploading} onClick={() => zipRef.current?.click()}><FileArchive size={16} /> Select ZIP</button></div></div>
              <input ref={folderRef} type="file" hidden multiple webkitdirectory="" directory="" onChange={e => { const f = [...e.target.files]; e.target.value = ''; handleImport(f, 'folder'); }} /><input ref={zipRef} type="file" accept=".zip,application/zip" hidden onChange={e => { const f = [...e.target.files]; e.target.value = ''; handleImport(f, 'zip'); }} />
            </section><div className="notice full"><ShieldCheck size={18} /> Original images remain unchanged. The final ZIP contains one folder per SKU, with images numbered directly inside each SKU folder.</div></div>}
          {step === 2 && <><div className="section-top"><div><h2>Configure image creation</h2><p>{products.length} SKU(s) imported · {total} images selected</p></div><button className="secondary" onClick={() => setStep(1)}><ArrowLeft size={16} /> Change upload</button></div>
            <div className="toolbar"><div className="presets"><button onClick={() => applyPreset('A')}>Client preset: 8 / SKU <small>4 white + 4 others</small></button><button onClick={() => applyPreset('B')}>Client preset B <small>8 / SKU</small></button></div><div className="search"><Search size={17} /><input placeholder="Find SKU" value={query} onChange={e => setQuery(e.target.value)} /></div></div>
            <div className="sku-list">{visible.map(p => <section className="sku-card" key={p.id}><div className="sku-header"><label className="sku-title"><input type="checkbox" checked={p.selected} onChange={e => patch(p.id, { selected: e.target.checked })} /><span className="sku-icon"><Package size={19} /></span><span><strong>{p.sku}</strong><small>{p.files.length} original photo(s)</small></span></label><b>{Object.values(p.counts).reduce((s, n) => s + n, 0)} images</b></div><div className="thumbs">{p.files.slice(0, 5).map((f, i) => <FileThumb key={`${p.id}-${i}`} file={f} />)}{p.files.length > 5 && <span>+{p.files.length - 5}</span>}</div><div className="qty-grid">{CATEGORIES.map(c => <div className="qty" key={c.key}><span>{c.title}</span><div className="count"><button onClick={() => quantity(p.id, c.key, -1)} aria-label={`Decrease ${c.title}`}><Minus size={14} /></button><strong>{p.counts[c.key]}</strong><button onClick={() => quantity(p.id, c.key, 1)} aria-label={`Increase ${c.title}`}><Plus size={14} /></button></div></div>)}</div><div className="sku-extras">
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
            <div className="bottom-actions"><span>{selected.length} SKUs · {total} requested images</span><button className="primary" onClick={() => { const issue = validate(); if (issue) setError(issue); else { setError(''); setConfirm(true); } }}><Sparkles size={17} /> Create {total} images</button></div></>}
          {step === 3 && <section className="progress-panel"><div className="pulse"><Sparkles size={30} /></div><h2>{working ? 'Creating your images' : 'Generation finished'}</h2><p>{message}</p><strong>{progress.done} / {progress.total}</strong><progress value={progress.done} max={progress.total || 1} /><small>Keep this tab open until complete.</small>{completed && <button className="primary" onClick={() => setStep(4)}>Review images <ChevronRight size={16} /></button>}</section>}
          {step === 4 && <><div className="section-top"><div><h2>Review & download</h2><p>{approved.length} approved / {results.length} created · {message}</p></div><div className="review-btns"><button className="secondary" onClick={() => setResults(prev => prev.map(r => ({ ...r, approved: true })))} disabled={!results.length}>Approve all</button><button className="primary" onClick={exportZip} disabled={!approved.length}><Download size={16} /> Download SKU ZIP ({approved.length})</button></div></div>
            <div className="filterline"><button className={categoryFilter === 'all' ? 'chosen' : ''} onClick={() => setCategoryFilter('all')}>All images</button>{CATEGORIES.map(c => <button key={c.key} className={categoryFilter === c.key ? 'chosen' : ''} onClick={() => setCategoryFilter(c.key)}>{c.title}</button>)}</div>
            <div className="gallery">{results.filter(r => categoryFilter === 'all' || r.category === categoryFilter).map(r => <div className="image-card" key={r.id}><div className="image-box"><img src={r.url} alt={`${r.sku} - ${r.categoryTitle}`} /><span>{r.categoryTitle}</span></div><div className="image-details"><strong>{r.sku}</strong><small>Image {String(r.number).padStart(2, '0')}{r.design && <span style={{ color: '#c9b48f' }}> · {designLabel(r.design)}</span>}</small>{r.verification === 'failed' && <small style={{ color: '#e5484d', display: 'block', fontWeight: 600 }}>{r.category === 'dimension' ? 'Quality check unsuccessful. Approval unavailable. Please regenerate or correct the measurements.' : 'Quality check unsuccessful. Approval unavailable.'}</small>}{r.warning && r.verification !== 'failed' && <small style={{ color: '#e0b25a', display: 'block' }}>{r.warning}</small>}<div><button className={`approve ${r.approved ? 'approved' : ''}`} disabled={r.verification === 'failed'} title={r.verification === 'failed' ? 'Quality check unsuccessful. Approval unavailable.' : undefined} onClick={() => setResults(prev => prev.map(x => x.id === r.id ? { ...x, approved: !x.approved } : x))}><Check size={15} /> {r.approved ? 'Approved' : 'Approve'}</button><button disabled={working} title={r.category === 'infographic' ? 'Regenerate with a new design (one image, uses credits)' : 'Regenerate (uses credits)'} onClick={() => regenerate(r)}><RefreshCw size={15} /></button><button title="Download this image" onClick={() => downloadOne(r)}><Download size={15} /></button></div></div></div>)}</div>
            {!results.length && <div className="notice">No images were created. Check the error message and backend.</div>}
            <div className="bottom-actions"><button className="secondary" onClick={() => setStep(2)}>Back to SKU settings</button><button className="primary" disabled={!approved.length} onClick={exportZip}><Download size={16} /> Export approved images</button></div></>}
          <ErrorText value={error} />
          {confirm && <div className="overlay"><div className="dialog"><button className="close" onClick={() => setConfirm(false)} aria-label="Close"><X size={19} /></button><Sparkles size={26} className="gold" /><h2>Start creating?</h2><p>{selected.length} SKU(s), {total} images. Dimension images and white-background views that match an uploaded photo are prepared without image credits; every other image uses one paid image request (plus a small analysis request for some categories). No automatic paid retries. Views the photos do not show are recreated as faithfully as possible and should be reviewed before approval.</p><div className="dialog-actions"><button className="secondary" onClick={() => setConfirm(false)}>Cancel</button><button className="primary" onClick={generate}>Confirm & create</button></div></div></div>}
        </>}
      </div>
      <nav className="mobile-nav"><button className={page === 'create' ? 'active' : ''} onClick={() => setPage('create')}><ImagePlus size={19} /> Create</button><button className={page === 'usage' ? 'active' : ''} onClick={() => { setPage('usage'); refreshUsage(); }}><BarChart3 size={19} /> Usage</button></nav>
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
