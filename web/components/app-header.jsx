import { ThemeToggle } from '@/components/theme-toggle';

/** Four bars of rising height: a voice waveform, the Anuvadh mark. */
export function Mark({ className = 'h-4' }) {
  return <svg viewBox="0 0 16 16" className={className} aria-hidden="true" fill="currentColor">
    <rect x="1" y="6" width="2.2" height="4" rx="1.1" /><rect x="5" y="3" width="2.2" height="10" rx="1.1" />
    <rect x="9" y="1" width="2.2" height="14" rx="1.1" /><rect x="13" y="5" width="2.2" height="6" rx="1.1" />
  </svg>;
}

/** The company's mark is its first letter on its brand colour; real logos are not shipped with the demo. */
function Brand({ enterprise }) {
  if (!enterprise) return <div className="flex items-center gap-2 font-semibold tracking-tight"><Mark /><span className="max-sm:sr-only">Anuvadh</span></div>;
  return <div className="flex min-w-0 items-center gap-2.5">
    <span aria-hidden="true" className="grid size-7 shrink-0 place-items-center rounded-md text-sm font-bold text-white shadow-sm"
      style={{ backgroundColor: enterprise.accent }}>{enterprise.name[0]}</span>
    <span className="flex min-w-0 flex-col leading-none">
      <span className="truncate font-semibold tracking-tight">{enterprise.name}</span>
      <span className="mt-1 flex items-center gap-1 whitespace-nowrap text-[0.6875rem] text-muted-foreground">
        powered by <Mark className="h-2.5" /><span className="font-medium text-foreground/80">Anuvadh</span>
      </span>
    </span>
  </div>;
}

/** Top bar: "<Company> powered by Anuvadh" once a company is chosen. The customer screen passes no nav. */
export function AppHeader({ section, mode, children, nav = true, enterprise = null }) {
  return <header className="sticky top-0 z-20 border-b bg-background/85 backdrop-blur supports-[backdrop-filter]:bg-background/70">
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-2 sm:h-14 sm:flex-nowrap sm:px-6 sm:py-0">
      <Brand enterprise={enterprise} />
      {nav ? <nav aria-label="Main" className="flex items-center gap-1 text-sm max-sm:order-last max-sm:-ml-2.5 max-sm:basis-full sm:ml-2">
        {[['Support desk', '/support/'], ['Insights', '/insights/'], ['CRM', '/crm/']].map(([label, href]) =>
          <a key={href} href={href} aria-current={section === label ? 'page' : undefined}
            className="whitespace-nowrap rounded-md px-2.5 py-1 text-muted-foreground outline-none transition-colors hover:text-foreground focus-visible:ring-[3px] focus-visible:ring-ring/50 aria-[current=page]:bg-accent aria-[current=page]:text-foreground">{label}</a>)}
      </nav> : <span className="text-sm text-muted-foreground">{section}</span>}
      <div className="ml-auto flex items-center gap-2">
        {children}
        {mode && <span className="hidden items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs text-muted-foreground sm:inline-flex">
          <span className={'size-1.5 rounded-full ' + (mode === 'cloud' ? 'bg-success' : 'bg-warning')} />
          {mode === 'cloud' ? 'Google Cloud' : 'Local demo'}
        </span>}
        <ThemeToggle />
      </div>
    </div>
  </header>;
}
