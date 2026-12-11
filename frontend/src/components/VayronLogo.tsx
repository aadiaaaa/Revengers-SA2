/** VAYRON brand mark: solid white geometric V on pure black. Flat vector, no effects. */
export function VayronMark({ className = 'h-8 w-8', title = 'VAYRON' }: { className?: string; title?: string }) {
  return (
    <svg viewBox="236 302 782 650" className={`${className} shrink-0 rounded-md bg-black`} role="img" aria-label={title}>
      <rect x="236" y="302" width="782" height="650" fill="#000" />
      <g fill="#fff">
        <path d="M326 416H466L694 808L660 869H596Z" />
        <path d="M786 416H927L703 796L642 672Z" />
      </g>
    </svg>
  );
}

/** Mark + wordmark lockup. */
export function VayronLockup({ subtitle, size = 'md' }: { subtitle?: string; size?: 'sm' | 'md' }) {
  return (
    <div className="flex min-w-0 items-center gap-2.5">
      <VayronMark className={size === 'sm' ? 'h-7 w-7' : 'h-9 w-9'} />
      <div className="min-w-0">
        <div className="truncate text-sm font-semibold tracking-[0.18em] text-foreground">VAYRON</div>
        {subtitle && <div className="truncate font-mono text-[11px] text-muted-foreground">{subtitle}</div>}
      </div>
    </div>
  );
}
