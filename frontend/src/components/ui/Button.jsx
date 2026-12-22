const VARIANTS = {
  primary: 'bg-primary text-white hover:bg-primary-strong disabled:bg-primary/40',
  secondary: 'border border-line-strong bg-raised text-ink hover:bg-card-hover disabled:opacity-50',
  ghost: 'text-muted hover:bg-card-hover hover:text-ink disabled:opacity-50',
  danger: 'bg-danger/15 text-danger border border-danger/30 hover:bg-danger/25 disabled:opacity-50',
}
const SIZES = { sm: 'h-8 px-2.5 text-xs gap-1.5', md: 'h-9 px-3.5 text-sm gap-2' }

export function Button({ variant = 'secondary', size = 'md', icon: Icon, loading = false, className = '', children, ...rest }) {
  return (
    <button
      type="button"
      className={`inline-flex shrink-0 items-center justify-center rounded-lg font-medium transition-colors disabled:cursor-not-allowed ${VARIANTS[variant]} ${SIZES[size]} ${className}`}
      disabled={loading || rest.disabled}
      {...rest}
    >
      {loading ? (
        <span className="size-3.5 animate-spin rounded-full border-2 border-current border-t-transparent" aria-hidden />
      ) : (
        Icon && <Icon size={size === 'sm' ? 14 : 16} aria-hidden />
      )}
      {children}
    </button>
  )
}
