import { useEffect, useState } from 'react';

const apiBase = (import.meta.env.VITE_API_BASE_URL || '').replace(/\/$/, '');

const services = [
  { name: 'React application', role: 'Web experience', host: 'Vercel', state: 'Foundation' },
  { name: 'PHP application', role: 'Legacy member and commerce pages', host: 'PHP-compatible host', state: 'Needs validation' },
  { name: 'Python API', role: 'Versioned service API', host: 'Render', state: 'Foundation' },
  { name: 'Data and identity', role: 'Shared profiles and authentication', host: 'Supabase / Firebase', state: 'Integration pending' },
];

function Status({ children }) {
  return <span className="status">{children}</span>;
}

export default function App() {
  const [api, setApi] = useState({ state: apiBase ? 'checking' : 'unconfigured', detail: apiBase ? 'Checking API…' : 'Set VITE_API_BASE_URL to connect the API.' });

  useEffect(() => {
    if (!apiBase) return undefined;
    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort(), 5000);
    fetch(`${apiBase}/health`, { signal: controller.signal, headers: { Accept: 'application/json' } })
      .then((response) => {
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        return response.json();
      })
      .then((data) => setApi({ state: data.ok ? 'online' : 'warning', detail: data.ok ? 'API health check passed.' : 'API returned an unhealthy response.' }))
      .catch((error) => setApi({ state: 'offline', detail: error.name === 'AbortError' ? 'API health check timed out.' : 'API could not be reached from this deployment.' }))
      .finally(() => window.clearTimeout(timeout));
    return () => {
      controller.abort();
      window.clearTimeout(timeout);
    };
  }, []);

  return (
    <div className="app-shell">
      <header className="topbar">
        <a className="brand" href="/" aria-label="1989SHACK home">
          <span className="brand-mark">89</span>
          <span><strong>1989 SHACK</strong><small>GLOBAL ARCHITECTURE INFRASTRUCTURE</small></span>
        </a>
        <nav aria-label="Primary navigation">
          <a className="active" href="#overview">Overview</a>
          <a href="#services">Services</a>
          <a href="#architecture">Architecture</a>
          <a href="/control-plane.html">Legacy control plane (API pending)</a>
        </nav>
      </header>

      <main>
        <section className="hero" id="overview">
          <p className="eyebrow">ONE COMPANY · ONE CONNECTED PLATFORM</p>
          <h1>Global Architecture<br /><span>Infrastructure Hosting Platform</span></h1>
          <p className="intro">A connected foundation for the 1989SHACK digital ecosystem — with each service in its proper role, securely integrated and independently deployable.</p>
          <div className="hero-actions">
            <a className="primary-action" href="#services">Explore platform</a>
            <a className="secondary-action" href="/control-plane.html">Open legacy dashboard ↗</a>
          </div>
        </section>

        <section className="summary-grid" aria-label="Platform summary">
          <article className="summary-card"><span className="card-label">Platform</span><strong>GAIHP</strong><small>Unified architecture</small></article>
          <article className="summary-card"><span className="card-label">Web experience</span><strong>React</strong><small>Vite application</small></article>
          <article className="summary-card"><span className="card-label">Application layer</span><strong>PHP</strong><small>Existing member services</small></article>
          <article className="summary-card"><span className="card-label">Service API</span><strong>Python</strong><small>FastAPI foundation</small></article>
        </section>

        <section className="section" id="services">
          <div className="section-heading"><div><p className="eyebrow">PLATFORM COMPONENTS</p><h2>One system. Clear service boundaries.</h2></div><p>These are implementation states, not claims that every external service is already connected. The legacy control-plane screen is preserved for reference; its administrative actions are not yet wired to the versioned API.</p></div>
          <div className="service-grid">
            {services.map((service) => <article className="service-card" key={service.name}>
              <div className="service-top"><span className="service-dot" /><Status>{service.state}</Status></div>
              <h3>{service.name}</h3><p>{service.role}</p><div className="host-label">HOST / PLATFORM</div><strong className="host-value">{service.host}</strong>
            </article>)}
          </div>
        </section>

        <section className="section architecture" id="architecture">
          <p className="eyebrow">INTEGRATION FLOW</p><h2>Built as a connected architecture</h2>
          <div className="flow">
            <div className="flow-node"><strong>React + PHP</strong><small>User experiences</small></div>
            <span className="flow-arrow">↕</span>
            <div className="flow-node"><strong>Python FastAPI</strong><small>Versioned API boundary</small></div>
            <span className="flow-arrow">↕</span>
            <div className="flow-node"><strong>Identity + Data</strong><small>Validated shared services</small></div>
          </div>
          <p className="architecture-note">Authentication provider alignment, database schema compatibility, production secrets and external-service credentials must be verified before enabling cross-service writes.</p>
        </section>

        <section className="api-panel">
          <div><p className="eyebrow">RUNTIME CONNECTIVITY</p><h2>API connection</h2><p>{api.detail}</p></div>
          <span className={`api-indicator ${api.state}`}><i />{api.state === 'online' ? 'Connected' : api.state === 'checking' ? 'Checking' : api.state === 'unconfigured' ? 'Not configured' : 'Unavailable'}</span>
        </section>
      </main>

      <footer><strong>1989 SHACK</strong><span>We root and we rise together. Life Keeps Turning.</span><small>In Memory of Mommy.</small></footer>
    </div>
  );
}
