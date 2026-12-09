export default function Page() {
  return (
    <main style={{ fontFamily: "system-ui", padding: 24, maxWidth: 560 }}>
      <h1>Nova Growth Pilot · machine hooks</h1>
      <p>
        Public ingress for Stripe TEST webhooks and secret-gated cron. Customer dashboards stay on the
        private pilot app.
      </p>
      <ul>
        <li>
          <code>POST /api/checkout/webhook</code>
        </li>
        <li>
          <code>GET|POST /api/schedules/cron</code>
        </li>
      </ul>
    </main>
  );
}
