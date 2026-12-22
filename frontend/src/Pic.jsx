import { useState } from 'react';
import { imageUrl } from './api';

/** Image from the server. If it fails (server waking up, weak network) it tries again by itself. */
export default function Pic({ id, thumb, alt, className, lazy }) {
  const [tries, setTries] = useState(0);
  const src = imageUrl(id, thumb) + (tries ? `${thumb ? '&' : '?'}try=${tries}` : '');
  return <img className={className} src={src} alt={alt} loading={lazy ? 'lazy' : undefined}
    onError={() => tries < 4 && setTimeout(() => setTries(t => t + 1), 1500 * (tries + 1))} />;
}
