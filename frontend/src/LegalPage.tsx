// Privacy Policy and Terms of Service. Every text comes from i18n, so a new
// language only needs its dictionary. Only direction-neutral styles are used,
// so right-to-left languages are mirrored automatically.
import { Link } from 'react-router'
import type { MessageKey } from './i18n/en.ts'
import { useI18n } from './i18n/context.ts'

// 24x24 outline icons.
const icons = {
  data: 'M4 6c0-1.7 3.6-3 8-3s8 1.3 8 3-3.6 3-8 3-8-1.3-8-3Zm0 0v12c0 1.7 3.6 3 8 3s8-1.3 8-3V6M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3',
  target: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18Zm0 5a4 4 0 1 0 0 8 4 4 0 0 0 0-8Zm0-7v4m0 14v4M1 12h4m14 0h4',
  cookie: 'M21 12a9 9 0 1 1-9-9 4 4 0 0 0 4 5 4 4 0 0 0 5 4ZM8 10h.01M9 15h.01M14 14h.01',
  eye: 'M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12Zm10-3a3 3 0 1 0 0 6 3 3 0 0 0 0-6Z',
  clock: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18Zm0 4v5l3 2',
  shield: 'M12 3 4 6v6c0 4.5 3.4 7.7 8 9 4.6-1.3 8-4.5 8-9V6l-8-3Zm-3 9 2 2 4-4',
  mail: 'M3 6h18v12H3V6Zm0 0 9 7 9-7',
  anchor: 'M12 8a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5Zm0 0v13m0 0c-5 0-8-3-8-7m8 7c5 0 8-3 8-7M8 12h8',
  user: 'M12 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8Zm-8 10c0-4 3.6-6 8-6s8 2 8 6',
  flag: 'M5 21V4m0 0h12l-2 4 2 4H5',
  warning: 'M12 3 2 20h20L12 3Zm0 7v4m0 3h.01',
  exit: 'M10 4H4v16h6m5-12 4 4-4 4m4-4H9',
}

type Section = { id: string; icon: keyof typeof icons; title: MessageKey; body: MessageKey }

function section(id: string, icon: keyof typeof icons, title: MessageKey, body: MessageKey): Section {
  return { id, icon, title, body }
}

const contact = section('contact', 'mail', 'legal.contactTitle', 'legal.contactBody')

const pages = {
  privacy: {
    path: '/privacy',
    icon: 'shield',
    title: 'privacy.title',
    summary: 'privacy.summary',
    sections: [
      section('data', 'data', 'privacy.dataTitle', 'privacy.dataBody'),
      section('use', 'target', 'privacy.useTitle', 'privacy.useBody'),
      section('cookies', 'cookie', 'privacy.cookiesTitle', 'privacy.cookiesBody'),
      section('sharing', 'eye', 'privacy.sharingTitle', 'privacy.sharingBody'),
      section('retention', 'clock', 'privacy.retentionTitle', 'privacy.retentionBody'),
      section('rights', 'shield', 'privacy.rightsTitle', 'privacy.rightsBody'),
      contact,
    ],
  },
  terms: {
    path: '/terms',
    icon: 'anchor',
    title: 'terms.title',
    summary: 'terms.summary',
    sections: [
      section('service', 'anchor', 'terms.serviceTitle', 'terms.serviceBody'),
      section('account', 'user', 'terms.accountTitle', 'terms.accountBody'),
      section('conduct', 'shield', 'terms.conductTitle', 'terms.conductBody'),
      section('matches', 'flag', 'terms.matchesTitle', 'terms.matchesBody'),
      section('warranty', 'warning', 'terms.warrantyTitle', 'terms.warrantyBody'),
      section('end', 'exit', 'terms.endTitle', 'terms.endBody'),
      contact,
    ],
  },
} as const

type Page = (typeof pages)[keyof typeof pages]

function Icon({ name, className }: { name: keyof typeof icons; className: string }) {
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.7"
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
    >
      <path d={icons[name]} />
    </svg>
  )
}

// Decorative sonar screen with a rotating beam and two contacts.
function Radar() {
  return (
    <div aria-hidden="true" className="relative hidden h-44 w-44 shrink-0 overflow-hidden rounded-full border border-accent/40 bg-bg sm:block">
      <div className="absolute inset-0 rounded-full bg-[conic-gradient(from_0deg,transparent_270deg,rgb(0_212_255/0.45))] motion-safe:animate-[spin_4s_linear_infinite]" />
      <div className="absolute inset-6 rounded-full border border-accent/25" />
      <div className="absolute inset-14 rounded-full border border-accent/25" />
      <div className="absolute inset-x-0 top-1/2 h-px bg-accent/20" />
      <div className="absolute inset-y-0 left-1/2 w-px bg-accent/20" />
      <span className="absolute left-10 top-12 h-2 w-2 rounded-full bg-accent motion-safe:animate-pulse" />
      <span className="absolute bottom-10 right-9 h-2 w-2 rounded-full bg-hit motion-safe:animate-pulse" />
    </div>
  )
}

function LegalPage({ page, signedOut }: { page: Page; signedOut: boolean }) {
  const { t } = useI18n()

  return (
    <article className="space-y-8">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Link to="/" className="text-accent underline">{t(signedOut ? 'auth.backToSignIn' : 'common.backToLobby')}</Link>
        <nav className="flex flex-wrap gap-1 rounded-full border border-border bg-surface p-1 text-sm font-semibold">
          {Object.values(pages).map((item) => (
            <Link
              key={item.path}
              to={item.path}
              aria-current={item.path === page.path ? 'page' : undefined}
              className={`flex items-center gap-2 rounded-full px-4 py-2 transition-colors ${
                item.path === page.path ? 'bg-accent text-bg' : 'hover:bg-surface2'
              }`}
            >
              <Icon name={item.icon} className="h-4 w-4" />
              {t(item.title)}
            </Link>
          ))}
        </nav>
      </div>

      <header className="relative overflow-hidden rounded-3xl border border-accent/30 bg-gradient-to-br from-surface2 via-surface to-bg shadow-lg shadow-accent/10">
        {/* Faint board grid behind the title. */}
        <div aria-hidden="true" className="absolute inset-0 bg-[linear-gradient(to_right,rgb(0_212_255/0.08)_1px,transparent_1px),linear-gradient(to_bottom,rgb(0_212_255/0.08)_1px,transparent_1px)] bg-[size:2rem_2rem]" />
        <div className="relative flex items-center justify-between gap-8 p-8 sm:p-12">
          <div className="space-y-4">
            <p className="text-sm font-bold uppercase tracking-[0.3em] text-accent rtl:tracking-normal">{t('app.name')}</p>
            <h1 className="text-4xl font-extrabold sm:text-5xl">{t(page.title)}</h1>
            <p className="max-w-xl text-lg leading-relaxed">{t(page.summary)}</p>
            <p className="inline-flex items-center gap-2 rounded-full border border-border bg-bg/80 px-4 py-1.5 text-sm">
              <Icon name="clock" className="h-4 w-4 text-accent" />
              {t('legal.updated')}
            </p>
          </div>
          <Radar />
        </div>
      </header>

      <div className="grid items-start gap-8 lg:grid-cols-[16rem_1fr]">
        <nav aria-label={t(page.title)} className="rounded-2xl border border-border bg-surface p-3 lg:sticky lg:top-6">
          <ul className="space-y-1">
            {page.sections.map((item) => (
              <li key={item.id}>
                <a href={`#${item.id}`} className="flex items-center gap-3 rounded-lg px-3 py-2 text-sm transition-colors hover:bg-surface2 hover:text-accent">
                  <Icon name={item.icon} className="h-4 w-4 shrink-0 text-accent" />
                  {t(item.title)}
                </a>
              </li>
            ))}
          </ul>
        </nav>

        <div className="space-y-5">
          {page.sections.map((item) => (
            <section
              key={item.id}
              id={item.id}
              className="group scroll-mt-6 rounded-2xl border border-border border-s-4 border-s-accent/60 bg-surface p-6 transition duration-200 hover:border-s-accent hover:shadow-lg hover:shadow-accent/10 target:border-accent target:bg-surface2"
            >
              <div className="flex items-center gap-4">
                <span className="flex h-12 w-12 shrink-0 items-center justify-center rounded-xl bg-accent/10 text-accent transition-colors group-hover:bg-accent group-hover:text-bg">
                  <Icon name={item.icon} className="h-6 w-6" />
                </span>
                <h2 className="text-xl font-bold">{t(item.title)}</h2>
              </div>
              <p className="mt-4 leading-7">{t(item.body)}</p>
            </section>
          ))}
        </div>
      </div>
    </article>
  )
}

export function PrivacyPage({ signedOut }: { signedOut: boolean }) {
  return <LegalPage page={pages.privacy} signedOut={signedOut} />
}

export function TermsPage({ signedOut }: { signedOut: boolean }) {
  return <LegalPage page={pages.terms} signedOut={signedOut} />
}
