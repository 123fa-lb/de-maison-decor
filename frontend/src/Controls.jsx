import { Info, Minus, Plus } from 'lucide-react';
import { CATEGORIES } from './api';
import Wireframe from './Wireframe';

/** A few choices side by side, with one line that explains the chosen one. options: [key, title, explanation] */
export function Segmented({ label, options, value, onChange }) {
  return <div role="group" aria-label={label}><div className="seg-label">{label}</div>
    <div className="seg">{options.map(([k, title]) => <button key={k} className={k === value ? 'on' : ''} aria-pressed={k === value} onClick={() => onChange(k)}>{title}</button>)}</div>
    <p>{options.find(o => o[0] === value)?.[2]}</p></div>;
}

/** How many images of each type. value(key) is null when the chosen SKUs differ. */
export function Counts({ value, max, onStep }) {
  return <div className="counts">{CATEGORIES.map(c => {
    const v = value(c.key), top = max?.(c.key) ?? c.max;
    return <div className="qty" key={c.key}><span>{c.title}</span><div className="stepper">
      <button disabled={v === 0} onClick={() => onStep(c.key, -1)} aria-label={`Fewer ${c.title}`}><Minus size={15} /></button>
      <strong className={v === null ? 'mixed' : ''}>{v === null ? 'Mixed' : v}</strong>
      <button disabled={v !== null && v >= top} onClick={() => onStep(c.key, 1)} aria-label={`More ${c.title}`}><Plus size={15} /></button></div></div>;
  })}</div>;
}

/** n infographic types: the ones already chosen first, then the next unused ones. */
export const fillTypes = (chosen, n, templates) => {
  const keep = chosen.slice(0, n);
  return [...keep, ...templates.map(t => t.key).filter(k => !keep.includes(k))].slice(0, n);
};

/** All infographic types at once. A click swaps the type; it never adds an image, so the price stays the same. */
export function InfographicTypes({ chosen, templates, onChange }) {
  const about = templates.filter(t => chosen.includes(t.key));
  return <>
    <div className="types">{templates.map(t => {
      const on = chosen.includes(t.key);
      return <button key={t.key} className={`type ${on ? 'on' : ''}`} aria-pressed={on} title={t.structure} onClick={() => !on && onChange([...chosen.slice(1), t.key])}>
        <Wireframe name={t.key} /><span>{t.name}</span></button>;
    })}</div>
    {about.map(t => <div className="type-about" key={t.key}><Info size={15} /><span><b>{t.name}:</b> {t.structure}</span></div>)}
  </>;
}
