import type { koLanding } from '../ko/landing'

const papers = (n: number) => (n === 1 ? 'your own paper' : `${n} of your own papers`)

export const enLanding: typeof koLanding = {
  'lp.docTitle': 'PaperLens — AI paper reader that keeps the original layout',

  // -- top bar --
  'lp.nav.aria': 'Jump to section',
  'lp.nav.features': 'Features',
  'lp.nav.trust': 'Why free?',
  'lp.nav.compare': 'Demo vs. install',
  'lp.nav.sponsor': 'Sponsor',
  'lp.theme': 'Theme',
  'lp.themeTitle': 'Switch between light and dark',
  'lp.openApp': 'Open my demo library',
  'lp.tryFree': 'Try it free',

  // -- hero --
  'lp.eyebrow': 'Local, open-source paper reader with translation and AI analysis, built for researchers',
  'lp.h1a': 'Translated right on the PDF.',
  'lp.h1b': 'Ask AI as you read.',
  'lp.lead': (b) => [
    'Equations, figures and tables stay exactly as published; only the paragraphs get a translation overlay. Summaries that jump straight to their source sentences, plus inline AI questions — all running on your own computer with your Claude subscription, ',
    b('free, with no extra API fees'),
    '.',
  ],
  'lp.cta.sample': 'Open a sample paper in 10 seconds',
  'lp.cta.upload': (n) => `Try ${papers(n)} free`,
  'lp.getInstall': 'Get the free Windows / Mac app (GitHub)',
  'lp.guide': 'See the full feature guide',

  // -- preview window --
  'lp.sc.aria': 'PaperLens screen preview',
  'lp.sc.tabsAria': 'Switch preview feature',
  'lp.sc.tab1': '① Original ↔ overlay',
  'lp.sc.tab2': '② Summaries with sources',
  'lp.sc.tab3': '③ Figure & equation previews',
  'lp.sc.try': 'Try it →',
  'lp.ov.meta': 'arXiv 2024 · PaperLens overlay (equations & figures kept)',
  'lp.sl.orig': 'Original PDF',
  'lp.sl.overlay': 'PaperLens overlay',
  'lp.sl.aria': 'Slider comparing the original with the translated overlay',
  // the preview text below is an excerpt from the sample paper (KAN, arXiv:2404.19756, CC BY 4.0; credited in NOTICE)
  'lp.sum.para': (m) => [
    'Currently, the biggest bottleneck of KANs lies in its slow training. ',
    m('KANs are usually 10x slower than MLPs, given the same number of parameters.'),
    " We should be honest that we did not try hard to optimize KANs' efficiency though, so we deem KANs' slow training more as an engineering problem to be improved in the future rather than a fundamental limitation.",
  ],
  'lp.sum.head': 'AI summary · click a source chip to jump to the sentence',
  'lp.sum.items': [
    { title: 'Key idea', text: 'turns the Kolmogorov-Arnold representation theorem (functions as compositions of 1D functions and addition) into a network' },
    { title: 'Going deeper', text: 'the original theorem is a composition of two KAN layers; stacking more layers generalizes it' },
    { title: 'Limitation', text: 'training is about 10x slower than MLPs at the same number of parameters' },
  ],
  'lp.hv.meta': 'p.1 · 1. Introduction (preview without leaving the page)',
  'lp.hv.para': (x) => [
    'However, while MLPs place fixed activation functions on nodes ("neurons"), KANs place learnable activation functions on edges ("weights"), as illustrated in ',
    x('Fig. 1'),
    '.',
  ],
  'lp.hv.popHead': 'Fig. 1 · p.1 preview (no AI usage)',
  'lp.hv.go': 'Go →',

  // -- features --
  'lp.f.kicker': 'Features',
  'lp.f.h2': 'We took the hassle out of reading papers',
  'lp.f.sub': 'No more juggling a translator tab, PDF viewer, notes app and AI chat — do it all on one screen.',
  'lp.f1.title': 'Overlay on the original PDF layout & save a translated PDF',
  'lp.f1.body': (b) => [
    'PaperLens measures two-column layouts, equations, tables and figure captions precisely and lays the translation right over the original. Keep any paragraphs you want in the original, then ',
    b('save it as a translated PDF'),
    ' to read on your iPad just as it looks.',
  ],
  'lp.f2.title': 'Summaries with sources & inline questions',
  'lp.f2.body': (c) => [
    'Every summary and answer carries ',
    c('p.3'),
    ' source chips that jump to the original sentence in one click. Drag over text to ask, and the question card sits in the margin without covering the text.',
  ],
  'lp.f3.title': 'One-second previews of figures, tables, equations & references',
  'lp.f3.body': (b, c) => [
    'Hover over ',
    c('Fig. 3'),
    ', ',
    c('Eq. (5)'),
    ' or ',
    c('[12]'),
    ' to see a crop of the original without leaving the page. For an equation or graph, draw a box with ',
    b('Region question'),
    ' and ask about it.',
  ],
  'lp.f4.title': 'Multi-paper chat & an auto-organized lab library',
  'lp.f4.body': (b, c) => [
    'Compare up to 30 papers per folder at once, with sources cited like ',
    c('Liu 2024 p.2'),
    '. AI folder suggestions, reading status, and bulk export to ',
    b('Excel (.xlsx) / Markdown (.md)'),
    ' are all included.',
  ],

  // -- free & safe --
  'lp.t.kicker': 'Why is it free, and why is it safe?',
  'lp.t.h2': 'No extra fees, no server uploads to worry about',
  'lp.t1.num': '$0',
  'lp.t1.title': 'Runs on your Claude subscription',
  'lp.t1.body': 'It calls the Claude Pro/Max account (Claude Code) you already have, so there are no separate API fees. You can also choose an API key in Settings.',
  'lp.t2.title': '100% stored on your computer',
  'lp.t2.body': (c) => [
    'The installed app opens only on your own PC. Unpublished manuscripts, PDFs, highlights and notes never pile up in an outside database — they stay safely in your own folder (',
    c('data/'),
    ').',
  ],
  'lp.t3.num': '3 min',
  'lp.t3.title': 'Double-click install + Chrome extension',
  'lp.t3.body': (c) => [
    'Double-click ',
    c('start.bat'),
    ' on Windows or ',
    c('start.command'),
    ' on an Apple Silicon Mac and you’re done. Reading a paper PDF in Chrome? Send it to your library with one click.',
  ],

  // -- demo vs. install --
  'lp.c.kicker': 'Web demo vs. local install',
  'lp.c.h2': 'Try it on the web, then install it free if you like it',
  'lp.c.web.badge': 'No install · Start now',
  'lp.c.web.title': 'Web demo',
  'lp.c.web.sub': 'Try the core PaperLens reading experience right in your browser.',
  'lp.c.web.l1': 'Open an open-access sample paper in 10 seconds',
  'lp.c.web.l2': (b, n) => ['Try ', b(n === 1 ? '1 PDF of your own' : `${n} PDFs of your own`), ' free'],
  'lp.c.web.l3': 'Overlay · side by side · translation · summary · link previews',
  'lp.c.web.l4': 'Kept temporarily in your browser session (with a banner that helps cover hosting)',
  'lp.c.web.upload': (n) => `Try ${papers(n)}`,
  'lp.c.web.sample': 'See a sample paper first',
  'lp.c.pro.badge': 'Recommended · 100% free & open source',
  'lp.c.pro.title': 'Free local install (GitHub)',
  'lp.c.pro.sub': 'Install it once on your computer and use every feature without limits, free forever.',
  'lp.c.pro.l1': (b) => [b('Unlimited papers'), ' · folders/subfolders & AI folder suggestions'],
  'lp.c.pro.l2': (b) => [b('Multi-paper chat'), ' (compare sources across up to 30 papers)'],
  'lp.c.pro.l3': 'Unlimited translated PDF · Excel (.xlsx) · Markdown (.md) exports',
  'lp.c.pro.l4': (b) => [b('No ads'), ' · Chrome extension · File Explorer right-click · mobile (Tailscale)'],
  'lp.c.pro.install': 'Install free from GitHub',
  'lp.c.pro.source': 'Source code & install guide',

  // -- sponsor --
  'lp.s.h2': 'A tool one researcher built for daily use, now open to everyone',
  'lp.s.body':
    'PaperLens started as a fix for the everyday frustrations of reading papers — broken translation layouts, missing equations, and switching windows for every AI question. If it helps you, please star it on GitHub, or buy a coffee to keep the web demo server running and development going.',
  'lp.s.bodyNoSponsor':
    'PaperLens started as a fix for the everyday frustrations of reading papers — broken translation layouts, missing equations, and switching windows for every AI question. If it helps you, please star it on GitHub.',
  'lp.s.star': 'Star on GitHub',

  // -- FAQ --
  'lp.faq.kicker': 'FAQ',
  'lp.faq.h2': 'Questions before you start',
  'lp.faq.items': (n) => [
    {
      q: 'Is it really free? What about AI translation costs?',
      a: 'The PaperLens app itself is 100% free and open source. Install it on your computer and it uses the Claude Pro/Max subscription (Claude Code) you already have, so you are not billed any separate API fees. You can also choose a Claude API key instead.',
    },
    {
      q: 'How is the web demo different from the local install?',
      a: `The web demo lets you try the sample paper and ${papers(n)} right away, with nothing to install. Get the free local install from GitHub for unlimited papers, folders, multi-paper chat (up to 30 papers), the Chrome extension, and permanent local storage with no ads — all free.`,
    },
    {
      q: 'Can the local install leak my paper files?',
      a: 'The local install opens only on your own computer (127.0.0.1), and PDFs, translations, highlights and notes are saved only in a folder on your PC (data/). Text is sent to Claude only when you ask for a translation, summary or answer.',
    },
    {
      q: 'Which operating systems are supported?',
      a: 'Windows (double-click start.bat) and Apple Silicon Macs (M1 or later, double-click start.command). The first launch sets up Python and its packages automatically, and with Tailscale you can open your library on an iPhone or iPad too.',
    },
  ],

  // -- footer --
  'lp.foot.tag': '— a quiet reading room: open-source paper reading, translation and analysis',
  'lp.foot.sample': 'Try the sample paper',
  'lp.foot.app': 'Web demo library',
  'lp.foot.guide': 'User guide',
  'lp.foot.sponsor': 'Sponsor',
}
