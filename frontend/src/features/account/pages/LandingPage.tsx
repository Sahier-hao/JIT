import { BookOpenText, User, SlidersHorizontal } from 'lucide-react'
import { Button } from '@/components/ui/button'
import type { Route } from '@/app/navigation'
import type { UserSession } from '@/features/account/userClient'
import { useEntryLanguage } from '@/features/account/entryLanguage'
import { landingCopy } from '@/features/account/entryCopy'


import { EntryFooter, EntryHeader, EntryPage } from '@/components/layout/EntryChrome'

/** 产品介绍首页：通过两个角色入口进入各自工作区；支持中/英切换（默认中文）。 */
export function LandingPage({ navigate, session }: {
  navigate: (route: Route) => void
  session: UserSession | null
}) {
  const loggedIn = session?.authenticated === true
  const [language, toggleLanguage] = useEntryLanguage()
  const t = landingCopy[language]
  return <EntryPage>
    <EntryHeader
      onHome={() => navigate({ name: 'landing' })}
      right={<>
        <Button variant="ghost" size="sm" type="button" aria-label={t.toggleAria} onClick={toggleLanguage}>{t.toggleLabel}</Button>
        <Button variant="ghost" size="sm" asChild><a href="#/docs"><BookOpenText aria-hidden="true" size={15}/>{t.docs}</a></Button>
        <span className="hidden text-xs text-foreground-3 sm:inline">{t.tagline}</span>
      </>}
    />
    <main className="mx-auto grid w-full max-w-[1160px] flex-1 gap-10 px-5 py-10 sm:gap-14 sm:px-8 sm:py-16">
      <section className="grid items-start gap-8 md:grid-cols-[minmax(0,1.25fr)_minmax(300px,.75fr)] md:gap-14">
        <div className="grid gap-4">
          <p className="text-xs uppercase tracking-[.14em] text-foreground-3">{t.kicker}</p>
          <h1 className="max-w-[15em] font-display text-3xl leading-[1.12] tracking-tight text-foreground sm:text-5xl">{t.headline}</h1>
          <p className="max-w-[640px] text-sm leading-[1.85] text-foreground-2 sm:text-base">{t.intro}</p>
        </div>
        <div className="grid gap-3" aria-label={t.workspaceLabel}>
          <article className="grid gap-3 rounded-lg border border-border bg-card p-5">
            <div className="flex items-center gap-2"><User aria-hidden="true" focusable="false" strokeWidth={1.5} size={18} className="text-foreground-3"/><h2 className="text-base font-semibold text-foreground">{t.userTitle}</h2></div>
            <p className="text-xs leading-[1.65] text-foreground-3">{t.userDesc}</p>
            <Button variant='default' onClick={() => navigate(loggedIn ? { name: 'repositories' } : { name: 'login', role: 'user' })} className="w-full" type="button">{loggedIn ? `${t.userContinuePrefix}${session?.username}` : t.userLogin}</Button>
          </article>
          <article className="grid gap-3 rounded-lg border border-border bg-card p-5">
            <div className="flex items-center gap-2"><SlidersHorizontal aria-hidden="true" focusable="false" strokeWidth={1.5} size={18} className="text-foreground-3"/><h2 className="text-base font-semibold text-foreground">{t.adminTitle}</h2></div>
            <p className="text-xs leading-[1.65] text-foreground-3">{t.adminDesc}</p>
            <Button onClick={() => navigate({ name: 'login', role: 'admin' })} variant="outline" className="w-full" type="button">{t.adminLogin}</Button>
          </article>
        </div>
      </section>

      <section className="grid gap-0 border-t border-border md:grid-cols-3 md:divide-x md:divide-border" aria-label={t.capabilitiesLabel}>
        <article className="grid gap-2 border-b border-border py-5 md:border-b-0 md:px-5 md:first:pl-0"><h2 className="text-base font-semibold text-foreground">{t.capDataTitle}</h2><p className="text-xs leading-[1.7] text-foreground-3">{t.capDataDesc}</p></article>
        <article className="grid gap-2 border-b border-border py-5 md:border-b-0 md:px-5"><h2 className="text-base font-semibold text-foreground">{t.capPrTitle}</h2><p className="text-xs leading-[1.7] text-foreground-3">{t.capPrDesc}</p></article>
        <article className="grid gap-2 py-5 md:px-5 md:last:pr-0"><h2 className="text-base font-semibold text-foreground">{t.capIdeTitle}</h2><p className="text-xs leading-[1.7] text-foreground-3">{t.capIdeDesc}</p></article>
      </section>

      <section className="flex flex-wrap items-center justify-between gap-4 rounded-lg border border-border bg-card px-5 py-4" aria-label={t.researchLabel}>
        <div className="grid gap-1">
          <span className="text-xs uppercase tracking-[.14em] text-foreground-3">{t.researchKicker}</span>
          <h2 className="text-base font-semibold text-foreground">{t.researchTitle}</h2>
          <p className="text-xs text-foreground-3">{t.researchDesc}</p>
        </div>
        <Button onClick={() => navigate({ name: 'research-line' })} variant="outline" type="button">{t.researchButton}</Button>
      </section>

      <section className="grid gap-6 md:grid-cols-3" aria-label={t.stepsLabel}>
        <div className="grid gap-1.5"><b className="font-mono text-[11px] tracking-[.14em] text-foreground-3">01</b><span className="text-sm font-semibold text-foreground">{t.step1Title}</span><p className="text-xs leading-[1.65] text-foreground-3">{t.step1Desc}</p></div>
        <div className="grid gap-1.5"><b className="font-mono text-[11px] tracking-[.14em] text-foreground-3">02</b><span className="text-sm font-semibold text-foreground">{t.step2Title}</span><p className="text-xs leading-[1.65] text-foreground-3">{t.step2Desc}</p></div>
        <div className="grid gap-1.5"><b className="font-mono text-[11px] tracking-[.14em] text-foreground-3">03</b><span className="text-sm font-semibold text-foreground">{t.step3Title}</span><p className="text-xs leading-[1.65] text-foreground-3">{t.step3Desc}</p></div>
      </section>
    </main>
    <EntryFooter><span>{t.footerScore}</span><span>{t.footerLines}</span></EntryFooter>
  </EntryPage>
}