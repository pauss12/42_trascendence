import { useEffect, useId, useRef, useState } from 'react'
import { Link, useLocation } from 'react-router'
import { useI18n } from './i18n/context.ts'

// Account circle in the header; opens a dropdown with the account page and sign out.
export function UserMenu({
  username,
  signingOut,
  onSignOut,
}: {
  username: string
  signingOut: boolean
  onSignOut: () => void
}) {
  const { t } = useI18n()
  const { pathname } = useLocation()
  const [open, setOpen] = useState(false)
  const rootRef = useRef<HTMLDivElement>(null)
  const buttonRef = useRef<HTMLButtonElement>(null)
  const menuId = useId()
  const onAccount = pathname === '/account'

  useEffect(() => {
    if (!open) return
    function onPointerDown(event: PointerEvent) {
      if (!rootRef.current?.contains(event.target as Node)) setOpen(false)
    }
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === 'Escape') {
        setOpen(false)
        buttonRef.current?.focus()
      }
    }
    document.addEventListener('pointerdown', onPointerDown)
    document.addEventListener('keydown', onKeyDown)
    return () => {
      document.removeEventListener('pointerdown', onPointerDown)
      document.removeEventListener('keydown', onKeyDown)
    }
  }, [open])

  const itemClass =
    'block w-full px-4 py-2 text-start font-bold transition-colors duration-200 hover:bg-surface2 hover:text-accent cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed'

  return (
    <div ref={rootRef} className="relative max-w-full">
      <button
        ref={buttonRef}
        type="button"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls={menuId}
        onClick={() => setOpen((value) => !value)}
        className="group flex max-w-full cursor-pointer items-center gap-2 font-bold text-text hover:text-accent"
      >
        <span
          aria-hidden="true"
          className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-full border-2 border-accent text-lg uppercase transition-colors duration-200 ${
            open || onAccount
              ? 'bg-accent text-bg'
              : 'bg-surface2 text-accent group-hover:bg-accent group-hover:text-bg'
          }`}
        >
          {username.charAt(0)}
        </span>
        <span className={`truncate ${onAccount ? 'text-accent' : ''}`}>{username}</span>
        <svg
          aria-hidden="true"
          viewBox="0 0 20 20"
          fill="currentColor"
          className={`h-4 w-4 shrink-0 transition-transform duration-200 ${open ? 'rotate-180' : ''}`}
        >
          <path d="M5.3 7.3a1 1 0 0 1 1.4 0L10 10.6l3.3-3.3a1 1 0 1 1 1.4 1.4l-4 4a1 1 0 0 1-1.4 0l-4-4a1 1 0 0 1 0-1.4Z" />
        </svg>
      </button>
      {open && (
        <div
          id={menuId}
          role="menu"
          className="absolute end-0 z-20 mt-2 w-60 max-w-[calc(100vw-2rem)] overflow-hidden rounded-lg border border-border bg-surface shadow-lg"
        >
          <Link
            to="/account"
            role="menuitem"
            aria-current={onAccount ? 'page' : undefined}
            onClick={() => setOpen(false)}
            className={`${itemClass} ${onAccount ? 'text-accent' : 'text-text'}`}
          >
            {t('account.link')}
          </Link>
          <div className="border-t border-border" />
          <button
            type="button"
            role="menuitem"
            disabled={signingOut}
            onClick={() => {
              setOpen(false)
              onSignOut()
            }}
            className={`${itemClass} text-danger`}
          >
            {t('common.signOut')}
          </button>
        </div>
      )}
    </div>
  )
}
