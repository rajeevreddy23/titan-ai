export function Logo({ withWordmark = true }: { withWordmark?: boolean }) {
  return (
    <span className="inline-flex items-center gap-2.5">
      <svg viewBox="0 0 28 28" className="size-7" aria-hidden>
        <rect x="0.5" y="0.5" width="27" height="27" rx="7" fill="#0e1422" stroke="rgb(148 163 184 / 0.25)" />
        <path d="M7 8.5h14v3H15.6V21h-3.2v-9.5H7z" fill="#e6eaf2" />
        <circle cx="21" cy="19.5" r="2" fill="#4c8dff" />
      </svg>
      {withWordmark ? (
        <span className="text-[15px] font-semibold tracking-[0.18em] text-fg">TITAN</span>
      ) : null}
    </span>
  );
}
