import { useEffect, useState } from 'react';

const apiBase = (import.meta.env.VITE_API_BASE_URL || '').replace(/\/$/, '');
const firebaseApiKey = import.meta.env.VITE_FIREBASE_WEB_API_KEY || '';
const firebaseProjectId = import.meta.env.VITE_FIREBASE_PROJECT_ID || 'shack-4649d';

const fallbackServices = [
  { id: 'web_public', name: 'Public web origin', role: 'React public experience', status: 'origin_configured' },
  { id: 'origin_api', name: 'Origin Core API', role: 'Versioned platform API and diagnostics', status: 'operational' },
  { id: 'database', name: 'Supabase PostgreSQL', role: 'Platform persistence and row-level authorization', status: 'not_configured' },
  { id: 'identity', name: 'Firebase Authentication', role: 'Authoritative identity provider', status: 'not_configured' },
  { id: 'control_plane', name: 'GAIHP Control Plane', role: 'Protected administration, policy and audit', status: 'disabled_pending_identity_and_rbac' },
];

const statusLabels = {
  operational: 'Operational',
  origin_configured: 'Origin configured',
  connected: 'Connected',
  data_api_configured_probe_pending: 'Data API configured; probe pending',
  connection_configured: 'Connection configured; probe pending',
  project_configured_verification_pending: 'Project configured; verification pending',
  trust_configuration_pending: 'Firebase trust confirmation pending',
  operator_confirmed_for_current_configuration: 'Operator confirmed; live token test pending',
  access_check_available_mutations_disabled: 'Access check available; actions disabled',
  awaiting_valid_firebase_session: 'Awaiting verified Firebase session',
  unauthorized_or_not_exposed: 'Unauthorized or not exposed',
  not_configured: 'Not configured',
  unavailable: 'Unavailable',
  disabled_pending_identity_and_rbac: 'Disabled pending identity and RBAC',
};

function Status({ children }) {
  return <span className="status">{children}</span>;
}

export default function App() {
  const [api, setApi] = useState({ state: apiBase ? 'checking' : 'unconfigured', detail: apiBase ? 'Loading platform service catalog…' : 'Set VITE_API_BASE_URL to connect the API.' });
  const [platform, setPlatform] = useState(null);
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [authBusy, setAuthBusy] = useState(false);
  const [identity, setIdentity] = useState(null);
  const [authState, setAuthState] = useState({
    state: firebaseApiKey ? 'signed_out' : 'unconfigured',
    detail: firebaseApiKey
      ? 'Sign in with your existing Firebase account. No account or role is created by this page.'
      : 'Firebase web API key is not configured. Sign-in remains disabled until VITE_FIREBASE_WEB_API_KEY is added to the static-site environment.',
  });

  useEffect(() => {
    if (!apiBase) return undefined;
    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort(), 5000);
    fetch(`${apiBase}/api/v1/platform`, { signal: controller.signal, headers: { Accept: 'application/json' } })
      .then((response) => {
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        return response.json();
      })
      .then((data) => {
        if (data.platform !== 'GAIHP' || !Array.isArray(data.components)) throw new Error('Invalid platform catalog');
        setPlatform(data);
        setApi({ state: 'online', detail: `GAIHP ${data.api_version} catalog loaded from the origin API.` });
      })
      .catch((error) => setApi({ state: 'offline', detail: error.name === 'AbortError' ? 'Platform catalog request timed out.' : 'Platform catalog could not be loaded from this deployment.' }))
      .finally(() => window.clearTimeout(timeout));
    return () => {
      controller.abort();
      window.clearTimeout(timeout);
    };
  }, []);

  const handleSignIn = async (event) => {
    event.preventDefault();
    if (!firebaseApiKey || !apiBase) return;
    setAuthBusy(true);
    setAuthState({ state: 'checking', detail: 'Authenticating with Firebase and checking the Supabase RLS session…' });
    setIdentity(null);
    try {
      const firebaseResponse = await fetch(
        `https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword?key=${encodeURIComponent(firebaseApiKey)}`,
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ email, password, returnSecureToken: true }),
        },
      );
      const firebaseResult = await firebaseResponse.json();
      if (!firebaseResponse.ok || !firebaseResult.idToken) {
        throw new Error('Firebase sign-in failed. Check the account credentials and Firebase web configuration.');
      }

      const authorization = `Bearer ${firebaseResult.idToken}`;
      const identityResponse = await fetch(`${apiBase}/api/v1/identity/me`, {
        headers: { Accept: 'application/json', Authorization: authorization },
      });
      if (identityResponse.status === 401) {
        throw new Error('Firebase accepted the sign-in, but Supabase rejected the session. Verify Third-Party Auth trust and the role: authenticated claim.');
      }
      if (!identityResponse.ok) {
        throw new Error('The identity service could not verify this session.');
      }
      const identityResult = await identityResponse.json();
      const accessResponse = await fetch(`${apiBase}/api/v1/control-plane/access`, {
        headers: { Accept: 'application/json', Authorization: authorization },
      });
      const accessResult = accessResponse.ok
        ? await accessResponse.json()
        : { allowed: false, roles: identityResult.roles || [], mutations_enabled: false };
      setIdentity({ ...identityResult, controlPlane: accessResult });
      setPassword('');
      setAuthState({
        state: 'authenticated',
        detail: accessResult.allowed
          ? 'Firebase session verified. Operator role recognized; administrative mutations remain disabled.'
          : 'Firebase session verified. This account has no assigned admin or platform_operator role.',
      });
    } catch (error) {
      setAuthState({
        state: 'error',
        detail: error instanceof Error ? error.message : 'Sign-in could not be completed.',
      });
    } finally {
      setAuthBusy(false);
    }
  };

  const handleSignOut = () => {
    setIdentity(null);
    setEmail('');
    setPassword('');
    setAuthState({ state: 'signed_out', detail: 'Signed out. No Firebase token is retained in browser storage.' });
  };

  const services = platform?.components || fallbackServices;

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
          <a href="#signin">Sign in</a>
        </nav>
      </header>

      <main>
        <section className="hero" id="overview">
          <p className="eyebrow">ONE COMPANY · ONE CONNECTED PLATFORM</p>
          <h1>Global Architecture<br /><span>Infrastructure Hosting Platform</span></h1>
          <p className="intro">The origin architecture for the 1989SHACK ecosystem — with live component status, explicit integration boundaries and protected operations.</p>
          <div className="hero-actions">
            <a className="primary-action" href="#services">Explore platform</a>
          </div>
        </section>

        <section className="summary-grid" aria-label="Platform summary">
          <article className="summary-card"><span className="card-label">Platform</span><strong>GAIHP</strong><small>Origin-core foundation</small></article>
          <article className="summary-card"><span className="card-label">Web experience</span><strong>React</strong><small>Public application</small></article>
          <article className="summary-card"><span className="card-label">Identity</span><strong>Firebase</strong><small>Verification pending</small></article>
          <article className="summary-card"><span className="card-label">Service API</span><strong>FastAPI</strong><small>Versioned origin API</small></article>
        </section>

        <section className="section" id="services">
          <div className="section-heading"><div><p className="eyebrow">PLATFORM COMPONENTS</p><h2>One system. Clear service boundaries.</h2></div><p>The catalog is read from the origin API. Components marked not configured or disabled are not represented as working services; protected workflows stay unavailable until identity and authorization are verified.</p></div>
          <div className="service-grid">
            {services.map((service) => <article className="service-card" key={service.id || service.name}>
              <div className="service-top"><span className="service-dot" /><Status>{statusLabels[service.status] || service.status}</Status></div>
              <h3>{service.name}</h3><p>{service.role}</p><div className="host-label">COMPONENT ID</div><strong className="host-value">{service.id || 'catalog-fallback'}</strong>
            </article>)}
          </div>
        </section>

        <section className="section architecture" id="architecture">
          <p className="eyebrow">INTEGRATION FLOW</p><h2>Built as a connected architecture</h2>
          <div className="flow">
            <div className="flow-node"><strong>Public web origin</strong><small>Global web experience</small></div>
            <span className="flow-arrow">↕</span>
            <div className="flow-node"><strong>GAIHP Origin Core</strong><small>Versioned API and service catalog</small></div>
            <span className="flow-arrow">↕</span>
            <div className="flow-node"><strong>Identity + Data</strong><small>Verification and database readiness pending</small></div>
          </div>
          <p className="architecture-note">The API reports database and identity readiness separately. Authenticated control-plane, business-data and orchestration capabilities remain disabled until server-side identity, RBAC, database policy and audit contracts pass acceptance.</p>
        </section>

        <section className="api-panel">
          <div><p className="eyebrow">RUNTIME CONNECTIVITY</p><h2>Origin API catalog</h2><p>{api.detail}</p></div>
          <span className={`api-indicator ${api.state}`}><i />{api.state === 'online' ? 'Catalog loaded' : api.state === 'checking' ? 'Checking' : api.state === 'unconfigured' ? 'Not configured' : 'Unavailable'}</span>
        </section>
        
        <section className="section" id="signin">
          <div className="section-heading">
            <div><p className="eyebrow">SECURE IDENTITY</p><h2>Control-plane sign-in</h2></div>
            <p>Firebase is the identity authority. Supabase validates the Firebase token and applies the existing row-level security policies. This page never grants roles or creates accounts.</p>
          </div>
          <div className="auth-grid">
            <form className="auth-card" onSubmit={handleSignIn}>
              <p className="eyebrow">FIREBASE AUTHENTICATION</p>
              <p className="auth-project">Project: <strong>{firebaseProjectId}</strong></p>
              <label htmlFor="gaihp-email">Email address</label>
              <input id="gaihp-email" type="email" autoComplete="username" value={email} onChange={(event) => setEmail(event.target.value)} required />
              <label htmlFor="gaihp-password">Password</label>
              <input id="gaihp-password" type="password" autoComplete="current-password" value={password} onChange={(event) => setPassword(event.target.value)} required />
              <button className="auth-submit" type="submit" disabled={!firebaseApiKey || !apiBase || authBusy}>
                {authBusy ? 'Verifying session…' : 'Sign in with Firebase'}
              </button>
              <p className={`auth-message ${authState.state}`} role="status">{authState.detail}</p>
            </form>
            <div className="auth-card">
              <p className="eyebrow">AUTHORIZATION RESULT</p>
              {identity ? (
                <>
                  <h3>Firebase session verified</h3>
                  <p>{identity.profile?.display_name || identity.profile?.email || (identity.profile_provisioned ? identity.firebase_uid : 'Profile not provisioned')}</p>
                  <p className="auth-project">Roles: <strong>{identity.roles.length ? identity.roles.join(', ') : 'None assigned'}</strong></p>
                  <p className="auth-message">{identity.controlPlane.allowed ? 'Operator access check passed.' : 'No control-plane role is assigned to this account.'}</p>
                  <p className="auth-message">Administrative mutations remain disabled.</p>
                  <button className="auth-secondary" type="button" onClick={handleSignOut}>Sign out</button>
                </>
              ) : (
                <>
                  <h3>Protected operations stay locked</h3>
                  <p>Sign-in only verifies the caller's identity and current role. No admin action, business-data write, role assignment, or service operation is exposed here.</p>
                  <p className="auth-message">A verified Firebase session and an owner-assigned admin/platform_operator role are both required before the control plane can be enabled.</p>
                </>
              )}
            </div>
          </div>
        </section>
      </main>

      <footer><strong>1989 SHACK</strong><span>We root and we rise together. Life Keeps Turning.</span></footer>
    </div>
  );
}
