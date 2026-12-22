import { useEffect } from 'react';
import { Check, ChevronLeft, ChevronRight, Download, RefreshCw, X } from 'lucide-react';
import { download, titleOf } from './api';
import Pic, { isBusy, Remaking } from './Pic';

/** Full-size viewer. Arrow keys move between images, Esc closes. */
export default function Preview({ images, index, onIndex, onClose, onApprove, onRedo, redoText, redos = {} }) {
  const image = images[index], state = redos[image?.id], busy = isBusy(state);
  useEffect(() => {
    const key = e => {
      if (e.key === 'Escape') onClose();
      if (e.key === 'ArrowRight') onIndex(Math.min(images.length - 1, index + 1));
      if (e.key === 'ArrowLeft') onIndex(Math.max(0, index - 1));
    };
    window.addEventListener('keydown', key);
    return () => window.removeEventListener('keydown', key);
  }, [index, images.length, onClose, onIndex]);
  if (!image) return null;
  return <div className="overlay viewer" onClick={onClose}>
    <div className="viewer-box" onClick={e => e.stopPropagation()}>
      <div className="viewer-top"><div><strong>{titleOf(image.category)}</strong><small>{image.sku} · {image.label || `Image ${image.number}`} · {index + 1} of {images.length}</small>
        {state?.is === 'fail' && <small className="warn">{state.text}</small>}
        {image.warning && <small className="warn">{image.warning}</small>}</div>
        <button className="icon-btn" onClick={onClose} aria-label="Close preview"><X size={20} /></button></div>
      <div className="viewer-stage">
        <button className="nav-arrow" disabled={index === 0} onClick={() => onIndex(index - 1)} aria-label="Previous image"><ChevronLeft size={26} /></button>
        <div className="viewer-pic"><Pic key={image.id} id={image.id} alt={`${image.sku} ${titleOf(image.category)}`} /><Remaking state={state} /></div>
        <button className="nav-arrow" disabled={index === images.length - 1} onClick={() => onIndex(index + 1)} aria-label="Next image"><ChevronRight size={26} /></button>
      </div>
      <div className="viewer-actions">
        {onApprove && <button className={`approve ${image.approved ? 'approved' : ''}`} onClick={() => onApprove(image)}><Check size={15} /> {image.approved ? 'Approved' : 'Approve'}</button>}
        {onRedo && <button className="secondary" disabled={busy} onClick={() => onRedo(image)}><RefreshCw size={15} /> Make again {redoText?.(image)}</button>}
        <button className="secondary" onClick={() => download(image)}><Download size={15} /> Download</button>
      </div>
    </div>
  </div>;
}
