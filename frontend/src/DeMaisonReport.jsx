import { useCallback, useEffect, useRef, useState } from 'react';
import { ExternalLink } from 'lucide-react';

const currency = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR' });
const money = value => value == null ? '—' : currency.format(value);

export default function DeMaisonReport({ api, authFetch }) {
  const [data, setData] = useState(null);
  const [days, setDays] = useState(30);
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);
  const latest = useRef(0);

  const load = useCallback(async () => {
    const request = ++latest.current;
    try {
      const response = await authFetch(`${api}/api/maison/report?days=${days}`);
      if (!response.ok) throw new Error('Could not load credits.');
      const report = await response.json();
      if (request === latest.current) {
        setData(report);
        setError('');
      }
    } catch (err) {
      if (request === latest.current && !err.sessionExpired) setError(err.message);
    }
  }, [api, authFetch, days]);

  useEffect(() => {
    const requests = latest;
    const refresh = () => { void load(); };
    refresh();
    window.addEventListener('maison-usage-updated', refresh);
    return () => {
      ++requests.current;
      window.removeEventListener('maison-usage-updated', refresh);
    };
  }, [load]);

  async function saveCheckpoint(event) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    setSaving(true);
    setError('');
    try {
      const response = await authFetch(`${api}/api/maison/credits`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ starting_balance_inr: fields.get('balance'), usd_inr: fields.get('rate') }),
      });
      if (!response.ok) throw new Error('Could not save your starting balance.');
      await load();
    } catch (err) {
      if (!err.sessionExpired) setError(err.message);
    } finally {
      setSaving(false);
    }
  }

  const credits = data?.credits;
  return (
    <div className="credits-report">
      <section className="panel">
        <div className="credits-heading">
          <div>
            <h2>Estimated credit balance</h2>
            <strong className="credits-amount">{money(credits?.estimated_balance_inr)}</strong>
          </div>
          <a className="secondary credits-link" href="https://aistudio.google.com/billing" target="_blank" rel="noopener noreferrer">
            Google AI Studio billing <ExternalLink size={15} />
          </a>
        </div>
        {credits?.checkpoint_at ? (
          <p>Starting balance {money(credits.starting_balance_inr)} · Studio spend since {new Date(credits.checkpoint_at).toLocaleString('en-IN')} {money(credits.spend_since_checkpoint_inr)}</p>
        ) : <p>Enter your current Google AI Studio prepaid balance to start tracking.</p>}
        <p>Estimate based on Studio usage and the exchange rate below. Google billing can include taxes and charges from other apps.</p>
        {credits?.requests_with_unpriced_usage > 0 && <p role="status">Usage is partially priced for {credits.requests_with_unpriced_usage} image requests.</p>}
        {credits && (
          <form className="credits-form" onSubmit={saveCheckpoint} key={credits.checkpoint_at || 'new'}>
            <label>Current prepaid balance (₹)
              <input name="balance" type="number" inputMode="decimal" min="0" max="1000000000" step="0.01" required placeholder="Enter balance" />
            </label>
            <label>Estimated ₹ per USD
              <input name="rate" type="number" inputMode="decimal" min="0.0001" max="1000" step="0.0001" required defaultValue={credits.usd_inr} />
            </label>
            <button className="primary" disabled={saving}>{saving ? 'Saving…' : 'Set starting balance'}</button>
          </form>
        )}
        {error && <p className="error" role="alert">{error}</p>}
        {!data && !error && <p role="status">Loading credits…</p>}
      </section>
      {data && (
        <section className="panel">
          <div className="credits-heading">
            <h2>Estimated spend by SKU</h2>
            <label>Period <select value={days} onChange={event => setDays(Number(event.target.value))}>
              <option value={7}>Last 7 days</option>
              <option value={30}>Last 30 days</option>
              <option value={90}>Last 90 days</option>
            </select></label>
          </div>
          <p>Includes recorded generation, analysis and retries. Dimension images use no Gemini credits.</p>
          {data.skus?.length ? (
            <div className="credits-table">
              <table>
                <thead><tr><th scope="col">SKU</th><th scope="col">Images created</th><th scope="col">Requests</th><th scope="col">Estimated cost</th></tr></thead>
                <tbody>{data.skus.map(sku => (
                  <tr key={sku.sku}>
                    <th scope="row">{sku.sku}</th><td>{sku.images}</td><td>{sku.requests}</td>
                    <td>{sku.unpriced_requests && !sku.estimated_cost_inr ? 'Estimate unavailable' : money(sku.estimated_cost_inr)}
                      {sku.unpriced_requests > 0 && sku.estimated_cost_inr > 0 && <small>Partial estimate</small>}</td>
                  </tr>
                ))}</tbody>
              </table>
            </div>
          ) : <p>No image usage in this period.</p>}
        </section>
      )}
    </div>
  );
}
