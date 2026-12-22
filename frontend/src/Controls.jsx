import { Check, Info, Minus, Plus } from 'lucide-react';
import { CATEGORIES, MOST } from './api';
import Wireframe from './Wireframe';

/** A few choices side by side, with one line that explains the chosen one. options: [key, title, explanation] */
export function Segmented({ label, options, value, onChange }) {
  return <div role="group" aria-label={label}><div className="seg-label">{label}</div>
    <div className="seg">{options.map(([k, title]) => <button key={k} className={k === value ? 'on' : ''} aria-pressed={k === value} onClick={() => onChange(k)}>{title}</button>)}</div>
    <p>{options.find(o => o[0] === value)?.[2]}</p></div>;
}

/** How many images of each type: buttons, or type a number. value(key) is null when the ticked SKUs differ. */
export function Counts({ value, from = value, max, onSet }) {
  return <div className="counts">{CATEGORIES.map(c => {
    const v = value(c.key), top = max?.(c.key) ?? MOST, set = n => onSet(c.key, Math.max(0, Math.min(top, n)));
    return <div className="qty" key={c.key}><span>{c.title}</span><div className="stepper">
      <button disabled={v === 0} onClick={() => set((from(c.key) || 0) - 1)} aria-label={`Fewer ${c.title}`}><Minus size={15} /></button>
      <input inputMode="numeric" value={v ?? ''} placeholder="Mixed" aria-label={`${c.title} images`} onFocus={e => e.target.select()}
        onChange={e => set(parseInt(e.target.value.replace(/\D/g, ''), 10) || 0)} />
      <button disabled={v !== null && v >= top} onClick={() => set((from(c.key) || 0) + 1)} aria-label={`More ${c.title}`}><Plus size={15} /></button></div></div>;
  })}</div>;
}

/** n infographic types: the ones already chosen first, then unused ones. When every type is used they start again. */
export const fillTypes = (chosen, n, templates) => {
  const list = chosen.slice(0, n), all = templates.map(t => t.key);
  while (list.length < n) list.push(all.find(k => !list.includes(k)) || all[list.length % all.length]);
  return list;
};

/** All infographic types at once. Tick as many as wanted; each tick is one image. mixed: the ticked SKUs differ. */
export function InfographicTypes({ chosen, templates, onChange, mixed }) {
  const about = templates.filter(t => chosen.includes(t.key));
  const click = key => {
    if (!chosen.includes(key)) onChange([...chosen, key]);
    else if (about.length > 1) onChange(chosen.filter(k => k !== key));  // the last one goes with the minus button above
  };
  return <>
    <p className="hint">{mixed ? 'The SKUs have different types now. Pick one here to use it for all.' : 'Pick one or more. Each type is one more image. Click again to remove it.'}</p>
    <div className="types">{templates.map(t => {
      const times = chosen.filter(k => k === t.key).length;
      return <button key={t.key} className={`type ${times ? 'on' : ''}`} aria-pressed={!!times} title={t.structure} onClick={() => click(t.key)}>
        <Wireframe name={t.key} /><span>{t.name}</span>{times > 0 && <b className="times">{times > 1 ? `x${times}` : <Check size={13} />}</b>}</button>;
    })}</div>
    {about.length < 3 && about.map(t => <div className="type-about" key={t.key}><Info size={15} /><span><b>{t.name}:</b> {t.structure}</span></div>)}
  </>;
}
