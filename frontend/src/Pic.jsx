import { useState } from 'react';
import { imageUrl } from './api';

/** Image from the server. If it fails (server waking up, weak network) it tries again by itself. */
export default function Pic({ id, thumb, alt, className, lazy }) {
  const [tries, setTries] = useState(0);
  const src = imageUrl(id, thumb) + (tries ? `${thumb ? '&' : '?'}try=${tries}` : '');
  return <img className={className} src={src} alt={alt} loading={lazy ? 'lazy' : undefined}
    onError={() => tries < 4 && setTimeout(() => setTries(t => t + 1), 1500 * (tries + 1))} />;
}

/** Covers a picture, in its own size, while a new one is made. state: {is: 'wait' | 'make'} */
export function Remaking({ state }) {
  if (!state || state.is === 'fail') return null;
  return <div className="remaking" role="status"><span className="spinner" />{state.is === 'wait' ? 'Next in line...' : 'Making a new image...'}</div>;
}
export const isBusy = state => state?.is === 'wait' || state?.is === 'make';
