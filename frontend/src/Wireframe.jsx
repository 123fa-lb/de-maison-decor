// Small sketches of each infographic layout, so the seller can see the structure before paying.
const G = '#d6ad72', P = '#7d8794', L = '#4a515b', B = '#2a3038';
const bar = (x, y, w, h = 3, c = G) => <rect x={x} y={y} width={w} height={h} rx="1.5" fill={c} />;
const product = (x, y, w, h) => <rect x={x} y={y} width={w} height={h} rx="6" fill={P} />;
const heading = <>{bar(25, 7, 50, 5)}</>;

const SKETCH = {
  callouts: <>{heading}{product(38, 28, 24, 52)}
    {[[8, 32, 38, 36], [8, 62, 38, 64], [72, 40, 62, 44], [72, 70, 62, 72]].map(([x, y, lx, ly], i) =>
      <g key={i}><line x1={x < 50 ? x + 20 : x} y1={y + 1} x2={lx} y2={ly} stroke={G} strokeWidth=".8" />{bar(x, y, 20, 3, '#c9ccd1')}</g>)}</>,
  benefits: <>{heading}{product(8, 24, 36, 62)}
    {[28, 42, 56, 70].map(y => <g key={y}><circle cx="55" cy={y + 1.5} r="4" fill="none" stroke={G} />{bar(63, y, 28, 3, '#c9ccd1')}</g>)}</>,
  zoom: <>{heading}{product(8, 24, 40, 62)}
    {[30, 52, 74].map(y => <g key={y}><circle cx="70" cy={y} r="8" fill={L} stroke={G} />{bar(82, y - 1, 12, 2.5, '#c9ccd1')}</g>)}</>,
  lifestyle_text: <><rect x="0" y="0" width="100" height="100" fill={L} />{product(58, 40, 24, 42)}
    <rect x="6" y="18" width="40" height="62" rx="4" fill="#e9e2d4" opacity=".9" />{bar(11, 26, 30, 4, '#3b342c')}
    {[40, 50, 60].map(y => <g key={y}>{bar(11, y, 28, 2.5, '#6b6258')}</g>)}</>,
  comparison: <>{heading}{bar(18, 22, 22, 3, '#c9ccd1')}{bar(62, 22, 22, 3, '#c9ccd1')}
    {[34, 48, 62, 76].map(y => <g key={y}><line x1="6" y1={y + 7} x2="94" y2={y + 7} stroke={L} strokeWidth=".6" />
      <path d={`M24 ${y} l3 3 l6 -6`} fill="none" stroke={G} strokeWidth="1.6" />
      <path d={`M66 ${y - 3} l6 6 M72 ${y - 3} l-6 6`} stroke={P} strokeWidth="1.4" /></g>)}</>,
  in_the_box: <>{heading}{[[10, 24], [55, 24], [10, 58], [55, 58]].map(([x, y]) =>
    <g key={x + y}>{product(x + 6, y, 23, 24)}{bar(x + 8, y + 28, 19, 2.5, '#c9ccd1')}</g>)}</>,
  how_to_use: <>{heading}{[6, 37, 68].map((x, i) => <g key={x}><rect x={x} y="24" width="26" height="60" rx="4" fill={B} stroke={L} />
    <circle cx={x + 7} cy="31" r="4" fill={G} /><text x={x + 7} y="33" fontSize="5" textAnchor="middle" fill="#1b1f24">{i + 1}</text>
    {product(x + 5, 40, 16, 26)}{bar(x + 4, 72, 18, 2.5, '#c9ccd1')}</g>)}</>,
  gifting: <><rect x="0" y="0" width="100" height="100" fill="#3a2a22" />{bar(20, 10, 60, 5)}{product(18, 34, 22, 48)}
    <rect x="48" y="50" width="34" height="32" rx="2" fill="#8b3a3a" /><rect x="63" y="50" width="4" height="32" fill={G} />
    <rect x="48" y="63" width="34" height="4" fill={G} />{bar(30, 88, 40, 2.5, '#c9ccd1')}</>,
  material: <><rect x="0" y="0" width="50" height="100" fill={L} />
    {[10, 22, 34, 46, 58, 70, 82].map(y => <path key={y} d={`M0 ${y} Q25 ${y - 6} 50 ${y}`} stroke={P} fill="none" strokeWidth="1.5" />)}
    {bar(58, 18, 34, 5)}{[38, 52, 66].map(y => <g key={y}>{bar(58, y, 32, 2.5, '#c9ccd1')}<line x1="58" y1={y + 7} x2="92" y2={y + 7} stroke={G} strokeWidth=".5" /></g>)}</>,
  where_to_use: <>{heading}{product(38, 34, 24, 40)}{[[6, 22], [72, 22], [6, 62], [72, 62]].map(([x, y]) =>
    <g key={x + y}><rect x={x} y={y} width="22" height="18" rx="3" fill={L} />{bar(x + 2, y + 21, 18, 2.5, '#c9ccd1')}</g>)}</>,
};

export default function Wireframe({ name }) {
  return <svg viewBox="0 0 100 100" className="wireframe" aria-hidden="true"><rect width="100" height="100" fill={B} />{SKETCH[name]}</svg>;
}
