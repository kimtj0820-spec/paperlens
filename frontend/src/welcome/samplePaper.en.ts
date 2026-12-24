// 샘플 논문의 영어 글(웹 체험판의 영어 화면). samplePaper.ts의 한국어 글과 뜻이 같고 근거 표시([[s..]])는 글자까지 같다
// (tests/samplepaper.test.ts가 견준다). 한국어 글을 고치면 여기도 고친다. 번역은 영어 화면에서도 한국어라 여기 없다.

export const EN_TITLE = 'KAN: Kolmogorov-Arnold Networks (sample paper)'
export const EN_SUMMARY_MODEL = 'PaperLens sample summary'
export const EN_ANSWER_MODEL = 'PaperLens demo reply'
export const EN_NOTE =
  'This is a sample note.\n\n- Click Fig. 1 or Table 1 in the PDF on the left, then choose "Add to notes".\n- You can also select text in the original or the translation to highlight it, get it explained simply, or ask about it.'

export const EN_SUMMARY = `## One-line summary
- Proposes **KANs**, which replace the **fixed activation functions on nodes and the linear weights** of MLPs with **learnable 1D functions (splines) on edges**, and shows that they beat MLPs in accuracy and interpretability on small-scale AI + Science tasks [[s4:"KANs have no linear weights at all - every weight parameter is replaced by a univariate function parametrized as a spline."]] [[s4:"makes KANs outperform MLPs in terms of accuracy and interpretability, on small-scale AI + Science tasks"]].

## Research question
- Are MLPs, the basic building block of deep learning, really the best nonlinear regression models we can build [[s6:"However, are MLPs the best nonlinear regressors we can build?"]]?

## Key idea
- **Kolmogorov-Arnold representation theorem**: a multivariate continuous function can be written as a composition of univariate functions and addition. $f(\\mathbf{x})=\\sum_{q=1}^{2n+1}\\Phi_q\\left(\\sum_{p=1}^{n}\\phi_{q,p}(x_p)\\right)$ [[s14:"f can be written as a finite composition of continuous functions of a single variable and the binary operation of addition"]].
- **Learnable activations on edges**: each 1D function is parametrized as a B-spline, and nodes only sum the incoming signals [[s10:"we can parametrize each 1D function as a B-spline curve"]] [[s8:"KANs' nodes simply sum incoming signals without applying any non-linearities."]].
- **Stacking deeper**: the original theorem is a composition of two KAN layers, and stacking more layers generalizes it to arbitrary widths and depths [[s18:"The Kolmogorov-Arnold representations in Eq. (1) are simply compositions of two KAN layers."]] [[s18:"simply stack more KAN layers!"]].

## Limitations and recommendations
- Training is **about 10x slower** at the same number of parameters. The authors see this as an engineering problem rather than a fundamental limitation [[s23:"KANs are usually 10x slower than MLPs, given the same number of parameters."]].
- They suggest trying KANs if interpretability and accuracy matter and slow training is not a major concern [[s24:"if you care about interpretability and/or accuracy, and slow training is not a major concern, we suggest trying KANs"]].`

export const EN_QUESTION = 'How are KANs different from MLPs?'
export const EN_ANSWER = `MLPs place **fixed activation functions** on nodes (neurons) and linear weights on edges. KANs do the opposite: they place **a learnable 1D function (a spline) on every edge** and have no linear weight matrices at all [[s8:"each weight parameter is replaced by a learnable 1D function parametrized as a spline"]].

KAN nodes **only sum** the incoming signals and apply no nonlinearity [[s8:"KANs' nodes simply sum incoming signals without applying any non-linearities."]]. In return, training is about 10x slower at the same number of parameters [[s23:"KANs are usually 10x slower than MLPs, given the same number of parameters."]].

> **Tip:** Hover over the blue \`p.1\` and \`p.2\` chips above to preview the supporting sentence, and click one to jump straight to that sentence in the paper!`

const NOTE =
  '*(This is a prewritten reply for the web sample. Upload your own PDF and the AI reads the whole paper to answer. In the installed app you can ask with your own Claude subscription.)*'

export type Topic = 'translate' | 'compare' | 'structure' | 'spline' | 'speed' | 'theorem' | 'explain' | 'other'

/** 미리 적은 답을 고르는 영어 낱말. 고른 글에는 흔한 낱말이 많으므로 물은 글에서만 찾는다 */
export const EN_WORDS: Partial<Record<Topic, RegExp>> = {
  compare: /\b(compar\w*|differ\w*|versus|vs)\b/i,
  structure: /\b(structures?|edges?|nodes?|layers?|deep(er)?)\b/i,
  speed: /\b(speed|fast(er)?|training|when|should)\b/i,
  theorem: /\b(equations?|formulas?|theory)\b/i,
}

export function enReply(topic: Topic, selected = ''): string {
  switch (topic) {
    case 'translate':
      return `Key passage you selected:\n\n> ${selected.slice(0, 180)}\n\nThis sample paper is already fully translated into Korean. See the whole translation in **Overlay** or **Split** mode on the toolbar at the bottom [[s4:"we propose Kolmogorov-Arnold Networks (KANs) as promising alternatives to Multi-Layer Perceptrons (MLPs)"]].`
    case 'compare':
      return `**MLPs vs. KANs**:\n\n- **Where the activation functions sit**: MLPs have fixed activation functions on nodes, while KANs have learnable activation functions on edges [[s4:"While MLPs have fixed activation functions on nodes"]].\n- **Linear weights**: KANs have no linear weight matrices. A learnable 1D spline function takes the place of each weight [[s8:"each weight parameter is replaced by a learnable 1D function parametrized as a spline"]].\n- **Training speed**: KANs are about 10x slower at the same number of parameters [[s23:"KANs are usually 10x slower than MLPs, given the same number of parameters."]].\n- **Table 1** on page 2 sums this up at a glance.`
    case 'structure':
      return `**KAN structure (Fig. 1)** in short:\n\n- **(a) MLP**: every node has a fixed activation function σ, and edges are learnable linear weights [[s7:"Like MLPs, KANs have fully-connected structures."]].\n- **(b) KAN**: every edge has a learnable 1D function (a small curve), and nodes only sum the incoming values [[s8:"KANs' nodes simply sum incoming signals without applying any non-linearities."]].\n- **Going deeper**: composing several KAN layers gives a deeper network (Eq. (2)) [[s18:"simply stack more KAN layers!"]].`
    case 'spline':
      return `KANs represent the 1D function on each edge as a **B-spline curve** and learn the coefficients of its local basis functions [[s10:"we can parametrize each 1D function as a B-spline curve, with learnable coefficients of local B-spline basis functions."]].\n\nSplines are good at fitting low-dimensional functions accurately, so a KAN is connected like an MLP on the outside and approximates precisely with splines on the inside.`
    case 'speed':
      return `The biggest drawback of KANs is **slow training**. At the same number of parameters they are usually 10x slower than MLPs [[s23:"KANs are usually 10x slower than MLPs, given the same number of parameters."]].\n\nSo the authors recommend MLPs when you need to train fast, and KANs when interpretability and accuracy matter more [[s24:"If one wants to train a model fast, one should use MLPs."]] [[s24:"we suggest trying KANs, at least for small-scale AI + Science problems"]].`
    case 'theorem':
      return `The **Kolmogorov-Arnold representation theorem (Eq. (1))** says that a multivariate continuous function can be written using only univariate functions and addition [[s14:"f can be written as a finite composition of continuous functions of a single variable and the binary operation of addition"]].\n\n$$f(\\mathbf{x})=\\sum_{q=1}^{2n+1}\\Phi_q\\left(\\sum_{p=1}^{n}\\phi_{q,p}(x_p)\\right)$$\n\nHowever, those 1D functions can be non-smooth or even fractal, so machine learning long regarded the theorem as impractical [[s16:"these 1D functions can be non-smooth and even fractal"]].`
    case 'explain':
      return `### In simple terms\n\n${selected ? `The passage you selected (*"${selected.slice(0, 110)}${selected.length > 110 ? '…' : ''}"*) ties into the core idea: ` : ''}**KANs replace the MLP's "fixed activations on nodes + numeric weights on edges" with "a small learnable function on every edge + nodes that only add"** [[s4:"KANs have learnable activation functions on edges"]] [[s8:"KANs' nodes simply sum incoming signals without applying any non-linearities."]].\n\n${NOTE}`
    default:
      return `Key evidence from **KAN: Kolmogorov-Arnold Networks** for your question:\n\n- **Core structure**: every edge has a learnable 1D spline function, and there are no linear weights [[s4:"every weight parameter is replaced by a univariate function parametrized as a spline"]].\n- **Theoretical background**: it generalizes the Kolmogorov-Arnold representation theorem (Eq. (1)) to arbitrary widths and depths [[s18:"simply stack more KAN layers!"]].\n- **Limitation**: training is about 10x slower at the same number of parameters [[s23:"KANs are usually 10x slower than MLPs"]].\n\n${NOTE}`
  }
}
