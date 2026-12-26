export const MOST = 99;  // images of one type for one SKU; the server has the same guard
export const CATEGORIES = [
  { key: 'white', title: 'White background' },
  { key: 'lifestyle', title: 'Lifestyle' },
  { key: 'closeup', title: 'Close-up' },
  { key: 'infographic', title: 'Infographic' },
  { key: 'dimension', title: 'Dimension' },
];
const TITLES = { scenes: 'Lifestyle and close-up' };
export const titleOf = key => TITLES[key] || CATEGORIES.find(c => c.key === key)?.title || key;
export const ORDER = CATEGORIES.map(c => c.key);

// The packages from the cost proposal.
export const PACKAGES = [
  { name: 'Option A', counts: { white: 2, lifestyle: 2, closeup: 2, dimension: 0 }, infographics: 2 },
  { name: 'Option B', counts: { white: 5, lifestyle: 4, closeup: 2, dimension: 0 }, infographics: 2 },
];
export const QUALITY = [
  ['economy', 'Economy', 'All images in 2K.'],
  ['balanced', 'Balanced', 'White background in 4K, the rest in 2K.'],
  ['best', 'Best', 'White background and lifestyle in 4K.'],
];
export const SCENES = [
  ['auto', 'Auto: AI picks from the photo'], ['living', 'Indian living room'], ['entry', 'Entrance console'],
  ['dining', 'Dining table'], ['heritage', 'Rajasthani heritage home'], ['festive', 'Diwali / festive'],
  ['pooja', 'Pooja corner'], ['bedroom', 'Bedroom'], ['balcony', 'Balcony / sit-out'], ['office', 'Home office'],
];
export const SIDES = [['length', 'Length'], ['breadth', 'Breadth'], ['height', 'Height'], ['diameter', 'Diameter']];
export const hasSize = item => SIDES.some(([k]) => Number(item[k]) > 0);

// Always the site's own address: frontend/vercel.json forwards /api to the Render server. Calling Render directly makes the
// sign-in cookie a third-party one, which phones block, and Render's bot check can stop the request.
export const API = '';
export const imageUrl = (id, thumb) => `${API}/api/images/${id}${thumb ? '?thumb=1' : ''}`;

// The free server sleeps when nobody uses it and needs about a minute to start. Until then the host itself answers, not the
// studio: such an answer is never JSON. Opening the server's own address starts it; signing in still goes through this site.
const SERVER = 'https://de-maison-decor.onrender.com';
const pause = ms => new Promise(ok => setTimeout(ok, ms));
export const fromHost = r => [429, 502, 503, 504].includes(r.status) && !/json/.test(r.headers.get('content-type') || '');
let starting = null;
/** Starts the server if it sleeps and waits until it answers. False when it did not start in time. */
export function serverReady(limit = 150000) {
  starting ||= (async () => {
    const end = Date.now() + limit;
    for (let first = true; Date.now() < end; first = false) {
      try {
        const r = await fetch(`${API}/api/health`, { cache: 'no-store', signal: AbortSignal.timeout(20000) });
        if (r.ok && (await r.json()).ok) return true;
      } catch { /* not up yet */ }
      if (first && !/^(localhost|127\.0\.0\.1)$/.test(window.location.hostname))
        fetch(`${SERVER}/api/health`, { mode: 'no-cors', cache: 'no-store', credentials: 'omit' }).catch(() => {});
      await pause(4000);
    }
    return false;
  })().finally(() => { starting = null; });
  return starting;
}

export async function api(path, options) {
  let r;
  for (let attempt = 0; ; attempt++) {
    try {
      r = await fetch(API + path, { credentials: 'include', ...options });
      // Stopped by the host before it reached the studio. A 429 was never passed on, so it is safe to send anything again.
      if (attempt < 2 && fromHost(r) && (r.status === 429 || (options?.method || 'GET') === 'GET') && await serverReady()) continue;
      break;
    }
    catch {
      // The server may be waking up: a reading request is tried again, a request that creates images never is.
      if ((options?.method || 'GET') !== 'GET' || attempt === 2) throw new Error('The studio server is not responding. Please try again in a moment.');
      await pause(3000);
    }
  }
  const data = await r.json().catch(() => ({}));
  if (r.ok) return data;
  if (r.status === 401) window.dispatchEvent(new Event('maison-auth-expired'));
  const d = data.detail;
  const error = new Error(d?.message || (typeof d === 'string' ? d : fromHost(r) ? 'The studio server is starting. Please try again in a minute.' : `Request failed (HTTP ${r.status}).`));
  error.stop = d?.stop || r.status === 401 || r.status === 403;
  throw error;
}
export const post = (path, body) =>
  api(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });

export const clean = name => String(name || 'Product').replace(/[\\/:*?"<>|]/g, '_').trim() || 'Product';
export const rupees = (usd, rate) => '₹' + (usd * rate).toLocaleString('en-IN', { maximumFractionDigits: 2, minimumFractionDigits: 2 });
export async function imageBlob(id) {
  for (let attempt = 0; attempt < 3; attempt++) {
    try {
      const r = await fetch(imageUrl(id), { credentials: 'include' });
      if (r.ok) return await r.blob();
    } catch { /* tried again below */ }
    await new Promise(ok => setTimeout(ok, 2000));
  }
  throw new Error('An image could not be downloaded. Please try again.');
}
export const fileName = r => `${clean(r.sku)}_${r.category}_${r.number}.jpg`;
export async function download(r) {
  try { saveBlob(await imageBlob(r.id), fileName(r)); } catch (e) { alert(e.message); }
}
export function saveBlob(blob, name) {
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 5000);
}
export const points = p => p.features.split('\n').map(s => s.trim()).filter(Boolean);
export const imageCount = p => p.counts.white + p.counts.lifestyle + p.counts.closeup + p.templates.length + p.counts.dimension;

/** What the server needs for one product. */
export function planOf(p, settings) {
  const items = p.isSet ? p.items : [{ ...p.size, name: '' }];
  return {
    ...p.counts, white_mode: settings.whiteMode, infographics: p.templates, scene: p.scene, note: p.note,
    heading: p.heading, points: points(p), title: p.title || p.heading, items: items.some(hasSize) ? items : [],
    dim_style: p.dimStyle || 'angled', auto_text: p.autoText !== false,
  };
}

/** The AI requests one product needs, the same way the server groups them. */
export function requestsFor(p, settings, status) {
  const q = status.quality[settings.quality], out = [], c = p.counts;
  if (c.white && settings.whiteMode === 'ai') {
    for (let i = 0; i < c.white; i += 4) out.push({ category: 'white', size: i && c.white - i === 1 ? q.single : q.white });
  }
  const panels = c.lifestyle + c.closeup;
  for (let i = 0; i < panels; i += 4)
    out.push(panels - i === 1 ? { category: c.closeup ? 'closeup' : 'lifestyle', size: q.single } : { category: 'scenes', size: q.scenes });
  p.templates.forEach(() => out.push({ category: 'infographic', size: q.infographic }));
  return out;
}

/** Approximate USD for one request, including the uploaded photos. */
export function price(size, photos, status, batch) {
  const factor = batch ? status.batch_factor : 1;
  const input = (Math.min(photos, status.max_refs) * 1120 + 900) * status.input_per_m / 1e6;
  return (status.prices[size] + input) * factor;
}
