import { useEffect, useMemo, useState } from 'react';

const apiBase = (import.meta.env.VITE_API_BASE_URL || '').replace(/\/$/, '');

const offerings = [
  { id: 'builder', category: 'Create', number: '01', title: 'Website Builder', description: 'Shape a business website, landing page or online experience with a clear path from idea to launch.', tags: ['Visual building', 'Responsive sites', 'Publishing workflow'] },
  { id: 'hosting', category: 'Host', number: '02', title: 'Web Hosting', description: 'A home for websites and applications, with room to grow as traffic, content and services expand.', tags: ['Web applications', 'Managed environments', 'Deployment workflow'] },
  { id: 'domains', category: 'Connect', number: '03', title: 'Domains & Renewals', description: 'Find a digital address, keep track of renewals and bring domain management into one workspace.', tags: ['Domain registration', 'Renewals', 'WHOIS privacy options'] },
  { id: 'dns', category: 'Connect', number: '04', title: 'DNS & Nameservers', description: 'Understand and manage the records that connect domains to websites, email and services.', tags: ['DNS records', 'Nameservers', 'Zone management'] },
  { id: 'developers', category: 'Build', number: '05', title: 'Developer Platform & APIs', description: 'A consistent integration layer for applications, services and trusted third-party connections.', tags: ['API access', 'Integration guidance', 'Access controls'] },
  { id: 'commerce', category: 'Grow', number: '06', title: 'Marketplace & Commerce', description: 'A path to showcase offerings, organize a catalog and support customer orders as commerce capabilities come online.', tags: ['Product discovery', 'Catalog foundation', 'Order workflows'] },
];

const faqs = [
  { q: 'Can I browse 1989SHACK without an account?', a: 'Yes. Public information and service discovery are intended to remain accessible without signing in.' },
  { q: 'Will one account cover all services?', a: 'That is the chosen direction: one customer identity and portal for eligible services, orders, domains, hosting, builder projects and support.' },
  { q: 'Can I transfer or register a domain today?', a: 'Domain registration, transfer, renewal and DNS actions will be enabled after the registrar and DNS integrations are verified. Availability and pricing are not represented here yet.' },
  { q: 'Is live AI support available now?', a: 'The support experience is being prepared. This page does not pretend a live agent or AI assistant is connected before its service and escalation paths are tested.' },
];

function Arrow({ diagonal = false }) {
  return <span aria-hidden="true" className="arrow">{diagonal ? '↗' : '→'}</span>;
}

function Brand() {
  return <a className="brand" href="#top" aria-label="1989SHACK home">
    <span className="brand-mark">89</span>
    <span className="brand-wordmark"><strong>1989SHACK</strong><small>GLOBAL ARCHITECTURE INFRASTRUCTURE</small></span>
  </a>;
}

function ApiStatus({ state }) {
  const label = state === 'online' ? 'API responding' : state === 'checking' ? 'Checking platform' : state === 'unconfigured' ? 'Platform services' : 'API not reachable';
  return <span className={`api-status ${state}`}><i />{label}</span>;
}

export default function App() {
  const [api, setApi] = useState({ state: apiBase ? 'checking' : 'unconfigured' });
  const [category, setCategory] = useState('All');
  const [query, setQuery] = useState('');
  const [menuOpen, setMenuOpen] = useState(false);
  const categories = ['All', 'Create', 'Host', 'Connect', 'Build', 'Grow'];

  useEffect(() => {
    if (!apiBase) return undefined;
    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort(), 5000);
    fetch(`${apiBase}/health`, { signal: controller.signal, headers: { Accept: 'application/json' } })
      .then((response) => {
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        return response.json();
      })
      .then((data) => setApi({ state: data.ok ? 'online' : 'warning' }))
      .catch((error) => setApi({ state: error.name === 'AbortError' ? 'offline' : 'offline' }))
      .finally(() => window.clearTimeout(timeout));
    return () => {
      controller.abort();
      window.clearTimeout(timeout);
    };
  }, []);

  const filteredOfferings = useMemo(() => offerings.filter((item) => {
    const matchesCategory = category === 'All' || item.category === category;
    const term = query.trim().toLowerCase();
    const matchesQuery = !term || [item.title, item.description, item.category, ...item.tags].join(' ').toLowerCase().includes(term);
    return matchesCategory && matchesQuery;
  }), [category, query]);

  const closeMenu = () => setMenuOpen(false);

  return (
    <div className="site-shell" id="top">
      <div className="announcement"><span className="announcement-dot" /> A connected digital platform, built from Liberia for the world <span className="announcement-mark">1989 / GAIHP</span></div>
      <header className="site-header">
        <Brand />
        <button className="menu-toggle" type="button" aria-expanded={menuOpen} aria-label="Toggle navigation" onClick={() => setMenuOpen(!menuOpen)}>{menuOpen ? '×' : '☰'}</button>
        <nav className={menuOpen ? 'main-nav open' : 'main-nav'} aria-label="Main navigation">
          <a href="#platform" onClick={closeMenu}>Platform</a>
          <a href="#services" onClick={closeMenu}>Services</a>
          <a href="#how-it-works" onClick={closeMenu}>How it works</a>
          <a href="#support" onClick={closeMenu}>Support</a>
          <a className="nav-account" href="#account" onClick={closeMenu}>Customer portal <Arrow diagonal /></a>
        </nav>
      </header>

      <main>
        <section className="hero">
          <div className="hero-copy">
            <p className="eyebrow"><span /> ONE CONNECTED DIGITAL HOME</p>
            <h1>Build your next<br /><em>digital chapter.</em></h1>
            <p className="hero-intro">Domains, hosting, website building and the tools to grow online — brought together in one evolving platform.</p>
            <div className="hero-actions">
              <a className="button button-primary" href="#services">Explore services <Arrow /></a>
              <a className="button button-quiet" href="#platform">Discover GAIHP <Arrow diagonal /></a>
            </div>
            <div className="hero-proof"><span className="proof-line" /><span>One platform vision. Clear service foundations.</span></div>
          </div>
          <div className="hero-art" aria-label="Abstract illustration of connected digital services">
            <div className="orbit orbit-one" /><div className="orbit orbit-two" />
            <div className="orbit-core"><span>89</span><small>GAIHP</small></div>
            <div className="orbit-node node-top"><span>⌘</span><small>BUILD</small></div>
            <div className="orbit-node node-right"><span>◎</span><small>DOMAINS</small></div>
            <div className="orbit-node node-bottom"><span>▤</span><small>HOST</small></div>
            <div className="orbit-node node-left"><span>↗</span><small>GROW</small></div>
            <div className="art-caption">A connected ecosystem<br />designed to work as one.</div>
          </div>
          <div className="hero-index"><span>01</span><span className="index-rule" /><span>1989SHACK / GLOBAL</span></div>
        </section>

        <section className="intro-strip" id="platform">
          <div className="intro-label">THE PLATFORM</div>
          <div className="intro-statement">More than a website.<br /><span>A foundation for what comes next.</span></div>
          <p>1989SHACK brings essential online services into a coherent experience. GAIHP — the Global Architecture Infrastructure Hosting Platform — is the operating foundation behind that ambition.</p>
        </section>

        <section className="services-section" id="services">
          <div className="section-topline"><span>01 / EXPLORE THE PLATFORM</span><span>TOOLS FOR YOUR DIGITAL JOURNEY</span></div>
          <div className="section-heading">
            <div><p className="eyebrow">SERVICES & CAPABILITIES</p><h2>Everything starts<br />with a <em>good foundation.</em></h2></div>
            <p className="section-description">Explore the service areas taking shape across the 1989SHACK ecosystem. Availability, pricing and account actions will appear as each connected service passes verification.</p>
          </div>
          <div className="catalog-tools">
            <div className="category-tabs" role="group" aria-label="Filter services">
              {categories.map((item) => <button key={item} type="button" className={category === item ? 'category-tab active' : 'category-tab'} onClick={() => setCategory(item)}>{item}</button>)}
            </div>
            <label className="catalog-search"><span aria-hidden="true">⌕</span><input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search services" aria-label="Search services" /></label>
          </div>
          <div className="offering-grid">
            {filteredOfferings.map((item) => <article className="offering-card" key={item.id}>
              <div className="offering-meta"><span>{item.number} / {item.category.toUpperCase()}</span><span className="offering-arrow"><Arrow diagonal /></span></div>
              <div className={`offering-symbol symbol-${item.id}`} aria-hidden="true">{item.id === 'builder' ? '⌘' : item.id === 'hosting' ? '▤' : item.id === 'domains' ? '◎' : item.id === 'dns' ? '⌁' : item.id === 'developers' ? '</>' : '◇'}</div>
              <h3>{item.title}</h3>
              <p>{item.description}</p>
              <div className="tag-list">{item.tags.map((tag) => <span key={tag}>{tag}</span>)}</div>
              <a className="text-link" href="#account">Explore this service <Arrow /></a>
            </article>)}
          </div>
          {filteredOfferings.length === 0 && <p className="no-results">No services match that search. Try another term.</p>}
          <p className="catalog-note">Service descriptions explain the platform direction; they are not a claim that every provider integration or transaction workflow is live.</p>
        </section>

        <section className="platform-band" id="how-it-works">
          <div className="band-copy"><p className="eyebrow">02 / ONE CONNECTED EXPERIENCE</p><h2>Separate services.<br /><em>One clear journey.</em></h2><p>Each capability has a defined role. The public website introduces the platform, the customer portal brings account services together, and GAIHP coordinates the administrative and infrastructure layer.</p><a className="button button-light" href="#account">See the customer experience <Arrow /></a></div>
          <div className="journey">
            <div className="journey-step"><span>01</span><div><strong>Discover</strong><small>Explore services and products publicly.</small></div><b>↘</b></div>
            <div className="journey-step"><span>02</span><div><strong>Choose</strong><small>Compare verified offerings and options.</small></div><b>↘</b></div>
            <div className="journey-step"><span>03</span><div><strong>Manage</strong><small>Use one account for eligible services.</small></div><b>↘</b></div>
            <div className="journey-step"><span>04</span><div><strong>Grow</strong><small>Manage projects, domains and services over time.</small></div><b>✓</b></div>
          </div>
        </section>

        <section className="account-section" id="account">
          <div className="account-visual"><div className="account-window">
            <div className="window-top"><span /><span /><span /><small>1989SHACK / CUSTOMER SPACE</small></div>
            <div className="window-body"><div className="window-sidebar"><i /><i /><i /><i /></div><div className="window-content"><span className="window-kicker">YOUR DIGITAL WORKSPACE</span><strong>Everything<br />in one place.</strong><div className="window-tiles"><i /><i /><i /></div><div className="window-lines"><i /><i /></div></div></div>
          </div></div>
          <div className="account-copy"><p className="eyebrow">03 / ONE CUSTOMER ACCOUNT</p><h2>Your services.<br /><em>One account.</em></h2><p>The unified customer portal is the destination for your profile, orders, domains, hosting, website projects and support requests — with one identity and permissions that follow you across services.</p>
            <div className="account-points"><span><b>01</b> One customer identity</span><span><b>02</b> A single service overview</span><span><b>03</b> Support connected to your account</span></div>
            <span className="rollout-label"><i /> PORTAL INTEGRATION IN PROGRESS</span>
            <p className="rollout-note">Account creation and sign-in will open when the shared identity and customer permissions are verified end to end.</p>
          </div>
        </section>

        <section className="support-section" id="support">
          <div className="section-topline"><span>04 / CUSTOMER CARE</span><span>HELP THAT MOVES WITH YOU</span></div>
          <div className="support-grid">
            <div><p className="eyebrow">SUPPORT & GUIDANCE</p><h2>A clearer path<br />to <em>the right help.</em></h2><p className="support-intro">Find answers about services, accounts, domains and hosting. The support center is being connected to the unified customer experience.</p>
              <div className="support-status"><span className="support-icon">✳</span><div><strong>AI-assisted support</strong><small>Planned with human escalation — not represented as live yet.</small></div></div>
            </div>
            <div className="faq-list"><h3>Common questions</h3>{faqs.map((faq, index) => <details className="faq-item" key={faq.q}><summary><span>{String(index + 1).padStart(2, '0')}</span>{faq.q}<b>+</b></summary><p>{faq.a}</p></details>)}</div>
          </div>
        </section>

        <section className="closing-cta">
          <p className="eyebrow">YOUR NEXT CHAPTER STARTS HERE</p><h2>Make room for<br /><em>what you can build.</em></h2><a className="button button-primary" href="#services">Explore 1989SHACK <Arrow diagonal /></a>
        </section>
      </main>

      <footer className="site-footer">
        <div className="footer-main"><Brand /><p>A connected digital foundation for people, businesses and ideas — from Liberia to the world.</p><ApiStatus state={api.state} /></div>
        <div className="footer-bottom"><span>© {new Date().getFullYear()} 1989SHACK. All rights reserved.</span><div><a href="#platform">About GAIHP</a><a href="#services">Services</a><a href="#support">Support</a></div><a className="back-top" href="#top">Back to top ↑</a></div>
      </footer>
    </div>
  );
}
