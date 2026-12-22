import { saveBlob, SIDES } from './api';

const HEAD = ['SKU', 'Piece name', 'Length', 'Breadth', 'Height', 'Diameter', 'Unit'];
const KEYS = ['length', 'breadth', 'height', 'diameter'];
const UNITS = { '': 'cm', cm: 'cm', mm: 'mm', in: 'in', inch: 'in', inches: 'in' };

/** A sheet for Excel with one row per SKU (one row per piece for a set), filled with what is already known. */
export function saveSizeSheet(products) {
  const cell = v => /[",\n;]/.test(v) ? `"${String(v).replace(/"/g, '""')}"` : String(v ?? '');
  const rows = products.flatMap(p => (p.isSet && p.items.length ? p.items : [{ ...p.size, name: '' }])
    .map(i => [p.sku, i.name, ...KEYS.map(k => i[k]), i.unit]));
  saveBlob(new Blob(['\ufeff' + [HEAD, ...rows].map(r => r.map(cell).join(',')).join('\r\n')], { type: 'text/csv' }), 'Product_Sizes.csv');
}

function parse(text) {
  const mark = (text.split('\n')[0].match(/[;\t]/) || [','])[0], rows = [[]];
  let cell = '', quoted = false;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (quoted) {
      if (c === '"' && text[i + 1] === '"') { cell += '"'; i++; } else if (c === '"') quoted = false; else cell += c;
    } else if (c === '"') quoted = true;
    else if (c === mark) { rows.at(-1).push(cell); cell = ''; }
    else if (c === '\n') { rows.at(-1).push(cell); cell = ''; rows.push([]); }
    else if (c !== '\r') cell += c;
  }
  rows.at(-1).push(cell);
  return rows.map(r => r.map(c => c.trim())).filter(r => r.some(Boolean));
}

/** Puts the filled sheet's sizes on the products. Rows that cannot be used are named, never guessed. */
export function readSizeSheet(text, products) {
  const [head = [], ...rows] = parse(text.replace(/^\ufeff/, ''));
  const col = Object.fromEntries(['sku', 'piece name', ...KEYS, 'unit'].map(n => [n, head.findIndex(h => h.toLowerCase() === n)]));
  if (col.sku < 0 || KEYS.every(k => col[k] < 0)) throw new Error('This is not the size sheet. Download the sheet, fill it in Excel and save it as CSV.');
  const plain = s => s.toLowerCase().replace(/^0+(?=.)/, ''); // Excel drops zeros at the start of a number
  const found = new Map(), skipped = [];
  for (const r of rows) {
    const at = n => col[n] < 0 ? '' : r[col[n]] || '';
    const sku = at('sku'), filled = KEYS.filter(k => at(k));
    if (!filled.length) continue;
    const same = products.filter(p => p.sku === sku), like = products.filter(p => plain(p.sku) === plain(sku));
    const p = same[0] || (like.length === 1 ? like[0] : null), unit = UNITS[at('unit').toLowerCase()];
    if (!p || !unit || filled.some(k => !(Number(at(k)) > 0))) { skipped.push(sku || '(no SKU)'); continue; }
    const item = { id: crypto.randomUUID(), name: at('piece name').slice(0, 40), unit, ...Object.fromEntries(KEYS.map(k => [k, at(k)])) };
    found.set(p.key, [...(found.get(p.key) || []), item]);
  }
  const next = products.map(p => {
    const items = found.get(p.key);
    if (!items) return p;
    if (items.length === 1) return { ...p, isSet: false, size: Object.fromEntries([...SIDES.map(([k]) => [k, items[0][k]]), ['unit', items[0].unit]]) };
    return { ...p, isSet: true, items: items.slice(0, 8) };
  });
  return { products: next, filled: found.size, skipped: [...new Set(skipped)] };
}
