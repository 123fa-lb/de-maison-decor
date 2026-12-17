import { ExternalLink } from 'lucide-react';

export default function DeMaisonReport() {
  return (
    <section className="panel">
      <h2>Google AI Studio Billing</h2>
      <p>Open your project's billing page to see its current prepaid credit balance.</p>
      <a
        className="primary"
        href="https://aistudio.google.com/billing"
        target="_blank"
        rel="noopener noreferrer"
        style={{ marginTop: 16 }}
      >
        View balance in Google AI Studio <ExternalLink size={15} />
      </a>
    </section>
  );
}
