# Cursive methods

## Evidence

- Wang et al., Learning-based Cursive Handwriting Synthesis, abstract and section 2.1, pp. 1–2: https://www.cse.lehigh.edu/prr/Biometrics/Archive/Papers/Jue_Synthesis.pdf . The authors separate letter bodies and adjacent ligatures and model strokes with cubic B-splines. The study is a method precedent, not evidence that a specific Cyrillic writer can be reproduced from scans.
- Chen et al., Data-driven Handwriting Synthesis in a Conjoined Manner, abstract and appendix English character-pair analysis: https://graphics.im.ntu.edu.tw/docs/pg15.pdf . They model character variation, estimate whether neighboring pairs join, and optimize the trajectory. The appendix reports English pair coverage, which cannot be transferred numerically to Russian. Collect Russian pairs by their observed frequency and leave some unjoined.
- Korovai et al., Samsung Research, sections 1–2 and Fig. 1: https://research.samsung.com/blog/Online-Cursive-Handwriting-Generation-Using-Trace-Transformation-and-Symbol-Independent-Point-Classification-Model . Structural segmentation plus trace transformation connects symbols. Tested on Latin-based languages according to section 1; adaptation to Cyrillic is proposed, not demonstrated. Online trajectories are richer than static scans.
- Lin and Wan, Style-preserving English handwriting synthesis, sections 5–7 and Fig. 10: https://zhouchenlin.github.io/Publications/2007-PR-Handwriting_Synthesis.pdf . Pressure-dependent width and degree of cursiveness were modeled using tablet samples. The authors identify constant speed and geometric deformation as limitations. Scans cannot establish timing or pressure.
- Bogatenkova et al., Generation of Russian handwritten text images, pp. 29–31, tables 3–5: https://www.mathnet.ru/links/7f93fbaa2bf072e856bb1a6c0845a328/tisp767.pdf . Russian image generation was evaluated for recognition augmentation. Font-based and compositing approaches performed competitively; synthetic GAN data gave little gain on one dataset. Recognition gains do not measure writer likeness.

## Practical implications

Prefer complete observed connected words and common letter pairs where available. For unseen pairs, choose entry/exit variants jointly, preserve distinct dots and crossbars, and join only when the observed pair pattern supports it. Vary scale and baseline slowly across words and lines, preserving relative letter proportions. Independent noise on every point can make strokes jagged. Keep fixed seeds for comparisons. For diagrams, construct axes, ticks and labels in the same vector ink system, keeping geometric coordinates accurate while adding low-amplitude correlated deviations and separate pen lifts. This is an engineering hypothesis requiring visual review, not a result proven by these papers.

## Alternative

A community Russian diffusion prototype reports imperfect unseen-word character accuracy and word-level composition: https://github.com/Levos06/handwriting-diffusion , README sections Results and Connected text. Its metrics are self-reported, and neither its weights nor its ability to reproduce this writer were tested here. Avoid treating the prototype as a verified drop-in replacement.
## Further evidence

Haines, Mac Aodha and Brostow, My Text in Your Handwriting, sections 5–6 and
https://doi.org/10.1145/2886099 . The authors jointly select glyphs and optimize their spacing,
and model ligatures and ink texture. Their study includes human judgments. Its results do not
establish similarity to the local Cyrillic samples [C-011].

InkSight, section 2, https://arxiv.org/abs/2402.05804 . Geometric vectorization alone does not
recover stroke order. The paper explores learned recovery and evaluates it with human judgments.
No InkSight model was run here [C-012].

Zhang and Suen, https://doi.org/10.1145/357994.358023 , section 3, describe two
subiterations using local neighbor conditions [C-013]. The local implementation limits
removal to broad regions and smooths contours. This adaptation is heuristic and requires
visual review.
