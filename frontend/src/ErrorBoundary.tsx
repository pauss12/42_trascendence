import { Component } from 'react'
import type { ReactNode } from 'react'
import { I18nContext } from './i18n/context.ts'
import { Button } from './shared/ui/Button.tsx'

export class ErrorBoundary extends Component<{ children: ReactNode }, { hasError: boolean }> {
  state = { hasError: false }

  static getDerivedStateFromError() {
    return { hasError: true }
  }

  render() {
    if (!this.state.hasError) return this.props.children
    return (
      <I18nContext.Consumer>
        {({ t }) => (
          <main className="flex min-h-screen items-center justify-center bg-bg p-6 text-text">
            <section className="max-w-md space-y-4 rounded-xl border border-border bg-surface p-6 text-center">
              <h1 className="text-xl font-bold">{t('error.boundaryTitle')}</h1>
              <Button onClick={() => window.location.assign('/')}>{t('common.reload')}</Button>
            </section>
          </main>
        )}
      </I18nContext.Consumer>
    )
  }
}
