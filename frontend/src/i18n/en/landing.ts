import type { koLanding } from '../ko/landing'

const papers = (n: number) => (n === 1 ? 'your own paper' : `${n} of your own papers`)

export const enLanding: typeof koLanding = {
  'lp.docTitle': 'PaperLens — Translate research paper PDFs, layout intact',
  'lp.metaDesc': 'Read English papers in Korean, or Korean papers in English, on the original PDF. Equations, tables and figures stay put. Try it with your own paper.',

  // -- hero --
  'lp.eyebrow': 'Open-source reader for research papers',
  'lp.h1a': 'Translate papers right on the PDF.',
  'lp.h1b': 'Ask questions as you read.',
  'lp.lead': (b) => [
    'Read an English paper in Korean, or a Korean paper in English, with the translation where each paragraph was. Equations, figures and tables stay as published. Summaries and answers come in either language, and their page numbers take you to the sentences they came from. ',
    b('Try it on the web before you install anything.'),
  ],
  'lp.cta.sample': 'Open a sample paper',
  'lp.cta.upload': (n) => `Try ${papers(n)} free`,
  'lp.getInstall': 'Install it on your computer (Windows · Mac)',
  'lp.guide': 'See the full feature guide',

  // -- preview window --
  'lp.sc.aria': 'PaperLens screen preview',
  'lp.sc.tabsAria': 'Switch preview feature',
  'lp.sc.tab1': '① Original ↔ overlay',
  'lp.sc.tab2': '② Summaries with sources',
  'lp.sc.tab3': '③ Figure & equation previews',
  'lp.sc.try': 'Try it →',
  // the previews are real screenshots of the sample paper (KAN, arXiv:2404.19756, CC BY 4.0; credited in NOTICE), made by tools/dev/landing_shots.js
  'lp.sl.orig': 'Original PDF',
  'lp.sl.overlay': 'PaperLens overlay (Korean)',
  'lp.sl.aria': 'Slider comparing the original with the Korean overlay',
  'lp.sl.handle': 'Drag to compare the original and the overlay',
  'lp.shot.orig': 'The sample paper KAN opened in PaperLens, original view',
  'lp.shot.summary': 'PaperLens with the AI summary next to the paper; clicking the p.2 source chip highlights the source sentence in yellow',
  'lp.shot.hover': 'PaperLens with the mouse over the Fig. 1 link in the text, previewing the figure',
  'lp.shot.pop': 'Fig. 1 preview window',
  'lp.sum.head': 'Click the source chip (p.2) in the AI summary yourself to jump to the sentence it came from, highlighted in yellow',
  'lp.hv.hint': 'Hover over the blue Fig. 1 in the text yourself to preview the figure without leaving the page',

  // -- features --
  'lp.f.kicker': 'Features',
  'lp.f.h2': 'Read, translate, ask, organize',
  'lp.f.sub': 'No switching between a translator, a PDF viewer, a notes app and an AI chat.',
  'lp.f1.title': 'Translation on the original layout',
  'lp.f1.body': (b) => [
    'The translation, English to Korean or Korean to English, is drawn where each paragraph was, and equations, tables and figures stay as they are. Flip any confusing paragraph back to the original. The installed app can also ',
    b('save a translated PDF'),
    '.',
  ],
  'lp.f2.title': 'Summaries and answers with sources',
  'lp.f2.body': (c) => ['Click a page number like ', c('p.3'), ' in a summary or answer to go to the sentence behind it. Select text to ask about it, and the answer stays beside that text as a card.'],
  'lp.f3.title': 'Previews of figures, tables, equations and references',
  'lp.f3.body': (b, c) => [
    'Rest the mouse on a link like ',
    c('Fig. 3'),
    ', ',
    c('Eq. (5)'),
    ' or ',
    c('[12]'),
    ', and it opens in a small window. For an equation or a graph, use ',
    b('Ask about region'),
    ' to draw a box and ask about it.',
  ],
  'lp.f4.title': 'Compare papers and organize your library',
  'lp.f4.body': (b, c) => [
    'In the installed app, pick up to 30 papers and ask about them together. Answers cite paper and page, like ',
    c('Liu 2024 p.2'),
    '. Sort papers into folders, and export their summaries to ',
    b('Excel (.xlsx) or Markdown (.md)'),
    '.',
  ],

  // -- install --
  'lp.i.kicker': 'Install',
  'lp.i.h2': 'Install it on your computer',
  'lp.i.s1.title': 'Download the file for your computer',
  'lp.i.s1.body': 'Get the setup file (.exe) for Windows, or the zip for an Apple silicon Mac (M1 or later).',
  'lp.i.s2.title': 'Install and open',
  'lp.i.s2.body': (c) => ['On Windows, run the setup file. On a Mac, unzip and double-click ', c('start.command'), '. On a Mac the first run downloads what it needs, and offers to install Python if you don’t have it.'],
  'lp.i.s3.title': 'Sign in to Claude',
  'lp.i.s3.body': 'Follow the prompts to install Claude Code and sign in with your Claude account in the browser. Some prompts are in Korean; press Enter to say yes. You can skip this step if you don’t need AI.',
  'lp.i.note': (b) => ['Reading, search, highlights and notes work without a subscription. ', b('Translation, summaries and questions need Claude Pro/Max (or a Claude API key).')],
  'lp.get.win': 'Download for Windows (.exe)',
  'lp.get.mac': 'Mac (Apple silicon) zip',
  'lp.get.all': 'All files',
  'lp.i.win': (b) => [
    'Windows 10/11 64-bit · No administrator rights needed · No Python install needed. If “Windows protected your PC” appears the first time you run it, click ',
    b('More info → Run anyway'),
    '. It appears because the app isn’t code-signed yet.',
  ],
  'lp.i.guide': 'Install notes on GitHub',
  // not screen text: the end of the GitHub README address (the heading in tools/public/README.md)
  'lp.i.guideHash': '#english',

  // -- demo vs. install --
  'lp.c.kicker': 'Web demo and installed app',
  'lp.c.h2': 'Try it on the web, then install it if you like it',
  'lp.c.web.badge': 'No install, no sign-up',
  'lp.c.web.title': 'Web demo',
  'lp.c.web.sub': 'Overlay translation, summaries, questions and link previews, right in your browser.',
  'lp.c.web.l1': 'A sample paper with a Korean translation and an English summary',
  // if you change the limits in paperlens/config.py, change them here (l2–l4, FAQ 7) and in features.ts too
  'lp.c.web.l2': (b, n) => [b(n === 1 ? '1 PDF of your own' : `${n} PDFs of your own`), ' (up to 30 pages and 20 MB)'],
  'lp.c.web.l3': '1 full translation · 1 summary · 5 questions',
  'lp.c.web.l4': 'Stored on the demo server, deleted 72 hours after you last open it',
  'lp.c.web.upload': (n) => `Try ${papers(n)}`,
  'lp.c.web.sample': 'See a sample paper first',
  'lp.c.pro.badge': 'Free, open-source app',
  'lp.c.pro.title': 'Installed app (Windows · Mac)',
  'lp.c.pro.sub': 'Every feature, on your own computer. AI features need Claude Pro/Max (or a Claude API key).',
  'lp.c.pro.l1': (b) => [b('No limit on papers'), ' · folders, subfolders and AI folder suggestions'],
  'lp.c.pro.l2': (b) => [b('Chat across papers'), ' (up to 30, with paper and page cited)'],
  'lp.c.pro.l3': 'Export to translated PDF, Excel (.xlsx) and Markdown (.md)',
  'lp.c.pro.l4': (b) => [b('No ads'), ' · Chrome extension · File Explorer (Windows) · iPhone and iPad (Tailscale)'],
  'lp.c.pro.source': 'View source code',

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
  'lp.faq.items': (n, c, l) => [
    {
      q: 'How does PaperLens translate a paper?',
      a: ['It shows the translation, English to Korean or Korean to English, where each paragraph was in the PDF. Equations, tables and figures are left as they are, and the page keeps its layout. You can also put the original and the translation side by side, or flip a single paragraph back to the original.'],
    },
    {
      q: 'Which papers can it translate?',
      a: ['It translates English papers into Korean and Korean papers into English. Results follow the interface language, and you can switch between English and Korean while reading. With results in English, an English paper gets summaries and answers but no translation. The PDF needs selectable text, so scans and password-protected PDFs can’t be translated.'],
    },
    {
      q: 'How is it different from uploading a PDF to ChatGPT or Claude?',
      a: ['With PaperLens, you read the translation on the paper itself. Page numbers in summaries and answers take you to the sentence they came from, and you can select a passage or a figure and ask about it right there. Your questions, answers, highlights and notes stay with the paper for the next time you open it.'],
    },
    {
      q: 'Does it cost anything? Do I need a Claude subscription?',
      a: ['The app is free and open source, and the web demo works without a subscription, within set limits. In the installed app, translation, summaries and questions need Claude Pro/Max (or a Claude API key). A subscription uses your plan’s allowance; an API key is billed by usage. Reading, search, highlights and notes work without either.'],
    },
    {
      q: 'How is the web demo different from the installed app?',
      a: [
        `The web demo lets you try ${papers(n)} a set number of times with nothing to install, while the installed app runs on your computer with no limit on papers. Folders, chat across papers, and export to translated PDF or Excel are only in the installed app. The `,
        l('features page', 'features'),
        ' shows what works where.',
      ],
    },
    {
      q: 'What do I need to install it?',
      a: [
        'A 64-bit Windows 10/11 PC or an Apple silicon Mac (M1 or later), and an internet connection. The Windows setup file needs no separate Python install; on a Mac, the first run helps you install Python if you don’t have it. Translation, summaries and questions also need Claude Pro/Max (or a Claude API key). See the ',
        l('install notes on GitHub', 'install'),
        ' for the steps.',
      ],
    },
    {
      q: 'Where are my papers stored?',
      a: [
        'The installed app keeps them in the ',
        c('data'),
        ' folder inside the PaperLens folder on your computer, and the web demo keeps them on its server. Other visitors can’t see a paper you upload to the demo, and it is deleted automatically 72 hours after you last open it. When you translate, summarize or ask, or when the installed app fills in authors and years for your library, the paper content it needs is sent to Anthropic (installed app) or Google (web demo).',
      ],
    },
  ],
}
