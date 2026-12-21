import type { ReactNode } from 'react'
import type { koDemo } from '../ko/demo'

type Wrap = (s: string) => ReactNode
const s = (n: number) => (n === 1 ? '' : 's')
const papers = (n: number) => `${n} paper${s(n)}`

export const enDemo: typeof koDemo = {
  // -- Server limits --
  'dm.kind.upload': 'Papers',
  'dm.kind.translate': 'Full translations',
  'dm.kind.summary': 'Summaries',
  'dm.kind.ask': 'Questions',
  'dm.limit': (kind, n) =>
    (
      {
        upload: `The web demo lets you upload up to ${papers(n)}. The desktop version has no limit.`,
        translate: "You've used all full translations in the web demo. Translate as much as you like in the desktop version.",
        summary: "You've used all summaries in the web demo. Summarize as much as you like in the desktop version.",
        ask: "You've used all questions in the web demo. Ask as much as you like in the desktop version.",
        ip: "This network has used up today's demo allowance. Come back tomorrow or use the desktop version.",
        budget: "Today's AI allowance for the web demo is used up. You can keep reading. Come back tomorrow or use the desktop version.",
        rate: 'Too many requests. Please try again in a moment.',
      } as Record<string, string>
    )[kind],
  'dm.limitDefault': "You've reached the web demo limit.",
  'dm.locked': (feature) => `${feature} is available in the desktop version.`,
  // -- Ad slot (landing page) --
  'dm.ad.aria': 'Sponsored ad',
  'dm.ad.label': 'Sponsored · Support slot A',
  'dm.ad.title': 'Sponsor space that helps cover the costs of the free PaperLens web demo',
  'dm.ad.copy': 'Reserved at a fixed height (CLS=0) so it can later be swapped 1:1 for an AdSense / EthicalAds / Carbon Ads script.',
  'dm.ad.size': '728 × 90 (mobile 320 × 100)',
  'dm.ad.noAd': 'Install locally, ad-free →',
  // -- Quota badge, sidebar card --
  'dm.badge.title': (limit) => `The web demo is free for ${papers(limit)} of your own + 1 sample. Click to see how to install free from GitHub.`,
  'dm.badge.label': (used, limit) => `Web demo ${used}/${limit}`,
  'dm.side.aria': 'Free install and developer support',
  'dm.side.tag': (used, limit) => `Web demo · ${used}/${limit}`,
  'dm.side.compareTitle': 'Compare the web demo and the desktop version',
  'dm.side.compare': 'Compare',
  'dm.side.desc': 'Install free on your PC for unlimited papers, multi-paper comparison and no ads.',
  'dm.ghInstall': 'Install free from GitHub',
  // -- Install dialog (LimitModal) --
  'dm.lm.multichat': 'Multi-paper chat is free in the desktop version',
  'dm.lm.upload': (limit) => `The web demo lets you try up to ${papers(limit)} of your own`,
  'dm.lm.limit': 'Install it to use without limits',
  'dm.lm.info': 'PaperLens is a free, open-source app with no limits on your own PC',
  'dm.lm.badge': 'Open Source · Free',
  'dm.closeEsc': 'Close (Esc)',
  'dm.lm.lead': (b: Wrap) => [
    'PaperLens is not a paid subscription app. Download it free from GitHub and run it on your computer, and with the Claude subscription (or API key) you already have you can keep papers for good — ',
    b('no paper limit, no ads, no worries about your files leaking'),
    '.',
  ],
  'dm.lm.perk1': (b: Wrap) => [b('Unlimited papers & folders'), ' — upload as many PDFs as you like, with AI folder suggestions and Excel/Markdown export'],
  'dm.lm.perk2': (b: Wrap) => [b('Multi-paper chat (up to 30 papers)'), ' — chat with a whole folder and compare methods and results across papers, with cited pages'],
  'dm.lm.perk3': (b: Wrap, c: Wrap) => [b('100% local & ad-free'), ' — 3-minute install on Windows (', c('start.bat'), ') · Mac (', c('start.command'), '), Chrome extension included'],
  'dm.lm.install': 'Install free from GitHub',
  'dm.lm.repo': 'View repository',
  'dm.lm.replaceText': (b: Wrap, title: string) => ['To keep trying with a different paper on the web, you can replace your current demo paper (', b(title), ').'],
  'dm.lm.replaceWith': (name) => `Replace with '${name}'`,
  'dm.lm.replace': 'Replace and upload',
  'dm.lm.sampleText': "No PDF at hand? Try an open-access sample paper that's already translated and summarized — it takes 10 seconds.",
  'dm.lm.sample': 'Open the sample paper',
  // -- Post-aha card --
  'dm.aha.tag': 'Enjoying PaperLens?',
  'dm.sponsorShort': 'Sponsor',
  // -- Library demo text --
  'dm.pickOne': 'Drag one PDF to try below, or click [Choose PDF].',
  'dm.trimmed': (limit) => `The web demo lets you try up to ${papers(limit)} of your own, so only the first file${s(limit)} will be uploaded.`,
  'dm.replacing': 'Removing your current demo paper…',
  'dm.toLanding': 'Go to the PaperLens intro page',
  'dm.strip.aria': 'Web demo notice',
  'dm.strip.tag': 'Web demo',
  'dm.strip.left': (left, aiOpen, hours) =>
    `Remaining: ${left}${aiOpen ? '' : " · Today's AI allowance is used up (reading still works)"}. Papers are deleted ${hours} hour${s(hours)} after you last open them.`,
  'dm.strip.trying': (limit) => `You're trying ${papers(limit)} of your own + 1 sample for free.`,
  'dm.strip.pitch': 'Unlimited papers, multi-paper comparison and an ad-free experience are free in the desktop version.',
  'dm.strip.sample': 'Try the sample',
  'dm.strip.close': 'Dismiss notice',
}
