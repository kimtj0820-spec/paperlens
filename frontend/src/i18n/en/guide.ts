import type { ReactNode } from 'react'
import type { koGuide } from '../ko/guide'

type Wrap = (s: string) => ReactNode

export const enGuide: typeof koGuide = {
  // ----- First-run tour (ReaderTour) -----
  'gd.tour.overlay': {
    title: 'Overlay on the original layout & save as PDF',
    body: 'Switch between Original, Overlay, Split and Translation from the bottom bar. Hover over Overlay to open Side by side and Save as PDF.',
    tip: 'Shortcuts: 1 Original · 2 Overlay · 3 Split · 4 Translation · D Side by side',
  },
  'gd.tour.select': {
    title: 'Drag to highlight or ask, click a figure for notes',
    body: 'Drag over a sentence to get Highlight, Underline, Explain simply and Ask. Click a figure or table to add it to your notes or have AI explain it.',
    tip: 'Highlights made on the translation follow you to the Original view, linked to the matching phrase.',
  },
  'gd.tour.region': {
    title: 'Link previews & Ask about region',
    body: 'Hover over a blue link like Fig. 1, Eq. (1) or [1] for a second to preview it without leaving the page. For equations or busy figures, draw a box with ⬚ Ask about region.',
    tip: 'Shortcuts: R Ask about region · M Comment · Ctrl+F Search original',
  },
  'gd.tour.ai': {
    title: 'Summaries and answers that jump to the source',
    body: 'Summaries and answers in the AI panel carry source chips like p.1, p.2. Click one to jump to that sentence in the paper, then use the Back button next to it to return.',
    tip: 'Shortcuts: A AI panel · S Summary · Q Ask · N Notes · Backspace Back',
  },
  'gd.tour.aria': 'PaperLens key features tour',
  'gd.tour.step': (n, total) => `Quick tour ${n} / ${total}`,
  'gd.tour.closeAria': 'Close tour',
  'gd.tour.skipTitle': 'Skip (Esc)',
  'gd.tour.skip': 'Skip',
  'gd.tour.prev': 'Back',
  'gd.tour.next': 'Next',
  'gd.tour.start': 'Get started',

  // ----- User guide (GuideModal) -----
  'gd.title': 'PaperLens guide',
  'gd.reopenHint': 'Press ? anywhere in the reader to open this again',
  'gd.closeTitle': 'Close (Esc)',
  'gd.tabsAria': 'Guide tabs',
  'gd.tab.features': 'Key features',
  'gd.tab.shortcuts': 'Keyboard shortcuts',
  'gd.tab.installWeb': 'Install free (GitHub)',
  'gd.tab.install': 'Install, tips & support',
  'gd.tab.installNoSponsor': 'Install & tips',

  'gd.card.overlay': {
    title: 'Overlay & save translated PDF',
    desc: 'Figures, equations and tables stay as they are while the translation sits in place of each paragraph. Hover over Overlay in the bottom bar for Side by side and Save as PDF.',
  },
  'gd.card.select': {
    title: 'Highlight · Explain simply · Ask',
    desc: 'Drag over the original or the translation for colored highlights (hold longer for underline), comments, Explain simply and Ask. Answer cards sit in the margin so they never cover the text.',
  },
  'gd.card.region': {
    title: 'Link previews & Ask about region',
    desc: 'Hover over Fig. 1, Table 1, Eq. (1) or [3] for a second to preview it without leaving the page. For equations and figures, draw a box with ⬚ Ask about region in the bottom bar.',
  },
  'gd.card.notes': {
    title: 'Sourced summaries & figure notes',
    desc: 'Click a p.3 chip in a summary or AI answer to jump to the source sentence, highlighted in yellow. Click a figure or table in the original and choose Add to notes to build a research note per paper.',
  },
  'gd.card.library': {
    title: 'Library search · Folder suggestions · Export',
    desc: 'Find papers instantly by title, author, journal or keyword, get folder suggestions, and export summaries to Excel (.xlsx) or Markdown (.md) in one go.',
  },
  'gd.card.multi': {
    title: 'Compare papers in chat (up to 30)',
    desc: 'Open Multi-paper chat at the bottom left of the library to compare methods and results across a folder or a set of papers. Source chips take you straight to each paper.',
  },
  'gd.replayTour': 'Replay the 4-step tour',
  'gd.trySample': 'Try it on a sample paper',
  'gd.toolbarHint': 'If the bottom toolbar hides, move the mouse to the bottom center or pin it with 📌.',

  'gd.sc.off': 'Off',
  'gd.sc.openGuide': 'Open guide / shortcuts',
  'gd.sc.edit': 'Change shortcuts in Settings →',

  'gd.install.lead': (b: Wrap) => [
    'PaperLens is ',
    b('a free, open-source app that runs on your own computer'),
    '. Translation, summaries and questions use your Claude Pro/Max subscription (Claude Code) or an API key.',
  ],
  'gd.install.s1t': '1. Download the latest release from GitHub',
  'gd.install.s1': 'Get the setup file (PaperLens-Setup.exe) for Windows, or the zip for an Apple Silicon Mac (M1 or later).',
  'gd.install.s2t': '2. Install and open',
  'gd.install.s2': (c: Wrap) => ['On Windows, just run the setup file (no Python install needed). On a Mac, unzip and double-click ', c('start.command'), ' to set up Python and packages. You’re also guided through the Claude Code sign-in used for translation, summaries and questions.'],
  'gd.install.s3t': '3. Start your library',
  'gd.install.s3': 'Papers, translations, highlights and notes are saved on your computer, with no ads. When you use AI, the paper content it needs is sent to Anthropic.',
  'gd.install.get': 'Install free from GitHub',
  'gd.install.repo': 'GitHub repository',

  // ----- Sample and web demo messages in the reader (Reader.tsx) -----
  'gd.ahaSample': 'Enjoying the overlay translation and sourced summaries? Install it on your own computer to use it with no limit on papers.',
  'gd.samplePdfFlash': 'The sample paper can’t be saved as a PDF. Try it with your own paper in the installed app.',
  'gd.samplePdfAha': 'Saving translated PDFs is available in the installed app.',
  'gd.sampleChipTitle': 'Open-access sample paper (no AI usage)',
  'gd.sampleChip': 'Sample',
  'gd.pdfFeature': 'Saving translated PDFs',
}
