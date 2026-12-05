import { ThemeToggle } from '@/components/theme-toggle';

/** Four bars of rising height: a voice waveform, the Anuvadh mark. */
export function Mark({ className = 'h-4' }) {
  return <svg viewBox="0 0 16 16" className={className} aria-hidden="true" fill="currentColor">
    <rect x="1" y="6" width="2.2" height="4" rx="1.1" /><rect x="5" y="3" width="2.2" height="10" rx="1.1" />
    <rect x="9" y="1" width="2.2" height="14" rx="1.1" /><rect x="13" y="5" width="2.2" height="6" rx="1.1" />
  </svg>;
}

export function AppHeader({ section, mode, children }) {
  return <header className="sticky top-0 z-20 border-b bg-background/85 backdrop-blur supports-[backdrop-filter]:bg-background/70">
    <div className="flex h-14 items-center gap-3 px-4 sm:px-6">
      <div className="flex items-center gap-2 font-semibold tracking-tight"><Mark /> Anuvadh</div>
      <span className="text-border" aria-hidden="true">/</span>
      <span className="truncate text-sm text-muted-foreground">{section}</span>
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
