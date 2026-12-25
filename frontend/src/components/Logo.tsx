/* ClaimProof mark: a claim document with a folded corner and a verified tick, on the brand tile.
   Colours come from theme tokens so it follows every theme. */
export function LogoMark({ size = 30 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden="true" className="shrink-0">
      <rect width="32" height="32" rx="6" fill="var(--color-ledger)" />
      <path d="M10.6 6.5h7.6l5.3 5.3v13.1a1.6 1.6 0 0 1-1.6 1.6H10.6A1.6 1.6 0 0 1 9 24.9V8.1a1.6 1.6 0 0 1 1.6-1.6z" fill="#fff" />
      <path d="M18.2 6.5v4.2c0 .6.5 1.1 1.1 1.1h4.2z" fill="var(--color-ledger-soft)" />
      <path d="M12.4 18.6l2.6 2.6 5.2-5.4" fill="none" stroke="var(--color-ledger)" strokeWidth="2.3" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}

export function Wordmark({ tagline = true }: { tagline?: boolean }) {
  return (
    <span className="flex flex-col justify-center leading-none whitespace-nowrap">
      <span className="text-[15px] font-semibold tracking-[-0.01em] text-ink">Claim<span className="text-ledger">Proof</span></span>
      {tagline && <span className="mt-[3px] text-[11px] text-ink-3">Starr Health claims desk</span>}
    </span>
  )
}
