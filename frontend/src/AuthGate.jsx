import { useEffect, useRef, useState } from 'react';
import { Eye, EyeOff } from 'lucide-react';
import './auth.css';

import { API, fromHost, serverReady } from './api';
import Wireframe from './Wireframe';

async function authRequest(path, options, timeout, controller = new AbortController()) {
  const timer = setTimeout(() => controller.abort(), timeout);
  try {
    return await fetch(API + '/api/auth/' + path, {
      ...options, credentials: 'include', cache: 'no-store', signal: controller.signal,
    });
  } finally {
    clearTimeout(timer);
  }
}

export default function AuthGate({ children }) {
  const [status, setStatus] = useState('login');
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [visible, setVisible] = useState(false);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [waiting, setWaiting] = useState(false);
  const [account, setAccount] = useState('');
  const sessionCheck = useRef(null);

  useEffect(() => {
    const controller = new AbortController();
    sessionCheck.current = controller;
    (async () => {
      // Opening the page starts a sleeping server, so it is usually up by the time the password is typed.
      let r = await authRequest('me', {}, 12000, controller).catch(() => null);
      if (!controller.signal.aborted && (!r || fromHost(r)) && await serverReady() && !controller.signal.aborted)
        r = await authRequest('me', {}, 12000, controller).catch(() => null);
      if (!r?.ok) return;  // the sign-in form is already there
      const data = await r.json();
      if (!controller.signal.aborted) { setAccount(data.username || ''); setStatus('ready'); }
    })().catch(() => {});
    return () => controller.abort();
  }, []);

  useEffect(() => {
    const expired = () => {
      setAccount(''); setPassword(''); setStatus('login');
      setError('Session expired. Please sign in again.');
    };
    window.addEventListener('maison-auth-expired', expired);
    return () => window.removeEventListener('maison-auth-expired', expired);
  }, []);

  async function signIn(e) {
    e.preventDefault();
    if (busy) return;
    sessionCheck.current?.abort();
    setError(''); setBusy(true);
    const waitingTimer = setTimeout(() => setWaiting(true), 3000);
    try {
      if (!await serverReady()) throw new Error('The studio server did not start. Please try again in a minute.');
      const r = await authRequest('login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ username, password }),
      }, 75000);
      const data = await r.json().catch(() => ({}));
      if (r.status >= 500 || fromHost(r)) throw new Error('The studio is temporarily unavailable. Please try again in a moment.');
      if (!r.ok) throw new Error(data.detail || 'Could not sign in. Please try again.');
      setAccount(data.username || username); setPassword(''); setStatus('ready');
    } catch (err) {
      setError(err.name === 'AbortError'
        ? 'The studio took too long to respond. Please try signing in again.'
        : err.message || 'Could not sign in');
    } finally {
      clearTimeout(waitingTimer);
      setWaiting(false);
      setBusy(false);
    }
  }

  async function signOut() {
    try {
      await authRequest('logout', { method: 'POST' }, 12000);
    } catch (err) {
      console.warn('Logout request failed:', err);
    } finally {
      setAccount(''); setPassword(''); setError(''); setStatus('login');
    }
  }

  if (status === 'ready') return children(signOut, account);

  return <div className="auth">
    <main className="auth-form">
      <div className="brand"><img src="/de-maison-logo.png" alt="" /><div><strong>De Maison Decor</strong><small>Product Studio</small></div></div>
      <form onSubmit={signIn}>
        <h1>Sign in</h1>
        <label className="field" htmlFor="ma-user">Username<input id="ma-user" autoComplete="username" value={username} onChange={e => setUsername(e.target.value)} required /></label>
        <label className="field" htmlFor="ma-password">Password</label>
        <div className="auth-pass"><input id="ma-password" type={visible ? 'text' : 'password'} autoComplete="current-password" value={password} onChange={e => setPassword(e.target.value)} required />
          <button type="button" onClick={() => setVisible(v => !v)} aria-label={visible ? 'Hide password' : 'Show password'}>{visible ? <EyeOff size={18} /> : <Eye size={18} />}</button></div>
        {error && <div className="error" role="alert">{error}</div>}
        {waiting && <p className="hint" role="status">The studio is starting. You will be signed in by itself, in about a minute.</p>}
        <button className="primary" type="submit" disabled={busy}>{busy ? 'Signing in...' : 'Sign in'}</button>
      </form>
    </main>
    <aside className="auth-side">
      <div className="auth-art" aria-hidden="true">{['callouts', 'lifestyle_text', 'zoom', 'gifting', 'benefits', 'where_to_use'].map(n => <Wireframe key={n} name={n} />)}</div>
      <h2>One product photo in. A full set for Amazon and Flipkart out.</h2>
      <ul>
        <li><b>Every image type</b>White background, lifestyle, close-up, infographic and dimensions.</li>
        <li><b>100 SKUs in one go</b>Upload a folder or ZIP. Images come back sorted by SKU.</li>
        <li><b>You approve, then download</b>Make any image again, then take the approved ones as a ZIP.</li>
      </ul>
    </aside>
  </div>;
}
