import JSZip from 'jszip';
import { clean } from './api';

const isPhoto = name => /\.(jpe?g|png|webp)$/i.test(name) && !/(^|\/)(\.|__MACOSX)/.test(name);

/** Photos inside dropped files and folders, with their paths. */
export async function fromDrop(dataTransfer) {
  const entries = Array.from(dataTransfer.items || []).map(i => i.webkitGetAsEntry?.()).filter(Boolean);
  const files = Array.from(dataTransfer.files);
  if (!entries.length) return files.map(file => ({ file, path: file.name }));
  const out = [];
  async function walk(entry, prefix) {
    if (entry.isFile) {
      out.push({ file: await new Promise((ok, no) => entry.file(ok, no)), path: prefix + entry.name });
      return;
    }
    const reader = entry.createReader();
    for (;;) {
      const batch = await new Promise((ok, no) => reader.readEntries(ok, no));
      if (!batch.length) break;
      for (const child of batch) await walk(child, `${prefix}${entry.name}/`);
    }
  }
  for (const e of entries) await walk(e, '');
  return out;
}

export async function fromZip(file) {
  const zip = await JSZip.loadAsync(file).catch(() => { throw new Error('This ZIP file could not be opened.'); });
  return Promise.all(Object.values(zip.files).filter(e => !e.dir && isPhoto(e.name)).map(async e =>
    ({ file: new File([await e.async('blob')], e.name.split('/').at(-1)), path: e.name })));
}

const rank = name => {
  const n = name.toLowerCase();
  if (/front|^1[._ -]/.test(n)) return 1;
  if (/angle|quarter|^2[._ -]/.test(n)) return 2;
  if (/side|^3[._ -]/.test(n)) return 3;
  if (/top|^4[._ -]/.test(n)) return 4;
  return 9;
};
const makeProduct = (sku, files) => ({
  key: crypto.randomUUID(), serverId: '', sku, files: files.sort((a, b) => rank(a.name) - rank(b.name)).slice(0, 12), selected: true,
  counts: { white: 2, lifestyle: 2, closeup: 2, dimension: 0 }, templates: ['callouts', 'benefits'],
  heading: '', features: '', title: '', scene: 'auto', note: '', isSet: false,
  size: { length: '', breadth: '', height: '', diameter: '', unit: 'cm' }, items: [],
});

/** single = all photos show one product. Otherwise SKU/photos or Collection/SKU/photos; loose photos are one product each. */
export function toProducts(entries, single) {
  const photos = entries.filter(e => isPhoto(e.path));
  if (!photos.length) throw new Error('No JPG, PNG or WEBP photos found.');
  if (single) return [makeProduct(clean(photos[0].file.name.replace(/\.[^.]+$/, '')), photos.map(e => e.file))];
  const parts = photos.map(e => e.path.split('/').filter(Boolean));
  const collection = new Set(parts.map(p => p[0])).size === 1 && parts.some(p => p.length > 2);
  const groups = new Map();
  photos.forEach((e, i) => {
    const p = collection ? parts[i].slice(1) : parts[i];
    const sku = clean(p.length > 1 ? p[0] : p[0].replace(/\.[^.]+$/, ''));
    groups.set(sku, [...(groups.get(sku) || []), e.file]);
  });
  return [...groups].map(([sku, files]) => makeProduct(sku, files));
}
