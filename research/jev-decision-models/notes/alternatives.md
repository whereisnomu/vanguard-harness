# Альтернативы Jev для Vanguard

Статус: рабочая исследовательская заметка, не финальный benchmark.

- Дата доступа к источникам: 2026-11-28.
- Scope: Cloudflare Clef/Clef-flash, Convai Laya, AWS Strands Decider, Perplexity Decider, OpenJev и EvalEngine Decision-4B как два representative open/self-hosted варианта.
- Приоритет источников: официальная документация, официальные GitHub/Hugging Face карточки и provider docs.
- Все latency, accuracy, throughput и production-cost числа ниже сохраняют scope источника. Vendor/author benchmark не перенесён как независимый факт.
- Наиболее стабильная точка интеграции: typed-decision запрос (`state` + `questions` с `noul`/`choice`/`score`) и отдельный adapter к конкретному endpoint. Совпадение формы API не доказывает совпадение семантики, калибровки или обработки ошибок.

## Короткий вывод

Для Vanguard разумно сохранить provider-neutral слой, совместимый с System One/TypeSafe Jev, и выбирать backend по измеренному профилю:

1. **Общий локальный кандидат при GPU 24 GB:** Strands Decider v2 E2B — небольшой Apache-licensed backend, локальный HTTP server, несколько deployment-путей и заявленные автором 2.3B effective parameters. Его нужно проверить на точное wire/API-поведение, потому что репозиторий не называет его «drop-in Jev».
2. **Минимальный локальный footprint и multilingual/abstention-first сценарии:** Laya 0.5.6. Базовые reader-модели малы, API явно заявлен как совместимый с TypeSafe Jev; для качества нельзя автоматически принимать zero-shot результаты и нужно отдельно тестировать русский и нелатинские языки.
3. **Hosted hot path:** Clef-flash — наиболее прямой hosted drop-in кандидат: Cloudflare заявляет Jev-совместимость, текущая цена Workers AI — $0.038/M input tokens без отдельной оплаты output. Скорость и benchmark-преимущество остаются claims Cloudflare.
4. **Locate/web-grounding и высокое качество на сложных задачах:** Perplexity Decider v1.3/Flash v1.3. Это близкий, но не тот же endpoint (`/v1/decisions` вместо `/v1/systemone`); потребуется adapter, а hosted API, aliases и web-grounding усиливают provider lock-in.
5. **Независимый compatibility/self-hosting контроль:** OpenJev. Он полезен как серверный reference и fallback, но community support и лицензии базовых моделей нужно проверять отдельно. Decision-4B — скорее edge/экспериментальный baseline, чем production default.

Нельзя выбрать единственного «самого эффективного» кандидата по опубликованным таблицам: у поставщиков различаются datasets, hardware, batching, вопросные наборы, prompt/schema и определения latency/cost. Для решения нужен один Vanguard harness с одинаковыми входами, фиксированным hardware и matched p50/p95/cost/quality измерением.

## Сравнение

| Кандидат и версия/дата | API compatibility | Weights / license | Serving и deployment | Modalities | Size / hardware | Cost / latency claims | Operational lock-in и риски |
|---|---|---|---|---|---|---|---|
| **Cloudflare Clef, 27B; Clef-flash, 9B**. Launch 2026-10-01; текущие Workers AI docs проверены 2026-11-28 | Cloudflare прямо заявляет drop-in compatibility with Jev. Оба используют `state`, typed questions `noul`/`choice`/`score`; launch note указывает до 64 вопросов. HF cards показывают `/v1/systemone` с Jev/SystemOne request/response shape. | HF weights Apache-2.0; cards указывают Qwen-based backbone. У Cloudflare hosted service zero data retention заявлен на model pages. | Hosted через Workers AI account endpoint; локально HF cards документируют SGLang и OpenAI-compatible/vLLM-style serving. Это снижает lock-in на уровне weights/API, но hosted path требует Cloudflare account/network. | Hosted Clef/Clef-flash docs: text/JSON и image input; media tokenization влияет на context. Audio/video для отдельной Clef-omni модели в AI changelog; не приписывать audio Clef-flash без отдельной проверки. | Clef 27B; Clef-flash 9B. Cards: BF16 и тест на одном H200; self-host card содержит model-specific serving commands. Hosted context: Clef 65,536; Clef-flash текущие docs 24,576. Changelog отдельно говорит, что HF weights поддерживают до 256K при self-hosting. | Current Workers AI price: Clef $0.240/M input tokens, Clef-flash $0.038/M; output token charge не указан. Cloudflare launch latency: Clef median 209.3 ms/p95 238.6 ms, Clef-flash 38.8/122.4 ms over 43 benchmark runs; later changelog gives input-size-specific Clef figures. Это Cloudflare-reported scope, не independent fact. | Strongest API fit and easy hosted rollout. Risks: Cloudflare account/quotas/region/network dependency; hosted and self-host context limits differ; documentation contains an older launch table showing 64K for Clef-flash, while current price/model pages say 24,576. Pin the date and test the actual endpoint. |
| **Convai Laya 0.5.6**, released 2026-11-27 | `laya-serve` documents the same `POST /v1/systemone` request/response shape as TypeSafe Jev; clients can change base URL. Unknown fields are ignored, malformed requests return 422. This is an explicit compatibility claim by the Laya project. | Laya package/weights Apache-2.0. `vegaml-learn` continuous-learning package is separate PolyForm Noncommercial 1.0.0, so commercial continual-learning use needs a separate license review. | Local Python SDK/server; PyTorch CPU/GPU paths, plus documented packaging/deployment options. The server binds `0.0.0.0` and has no auth unless `LAYA_API_KEY` is configured. | Current card says text/email/ticket/JSON typed decisions and adds images/audio/video with 73,728-token context for the newer reader path. Classic checkpoints have tighter 512/1,024-token limits; verify the selected model rather than assuming one global context window. | Current default reader is 0.8B; repo says 4B, Gemma 1B and custom local readers are selectable. Classic English model is about 421M and multilingual about 322M. Author card reports roughly 33–35 ms GPU for one-pass routing, but reports CPU/GPU reload and resident-memory behavior separately. | No hosted price identified in the official sources reviewed. Author card reports English 39.5 ms and multilingual 32.8 ms on T4 for one question, with 10-question batches 158.6/72.3 ms; preloaded CPU is reported at 193–464 ms and GPU at 32.8 ms. These are Convai author measurements. | Core is self-hostable and small, reducing provider lock-in. Risks: quality depends heavily on reader/checkpoint and language; the card reports English collapse on non-Latin input for the English router and warns about base-model overconfidence. Continuous-learning ecosystem has a separate non-commercial license. |
| **AWS/Strands Decider v2 E2B-gemma4-v2-2611**, current card checked 2026-11-28 | Local repo exposes `POST /v1/systemone` with `state`, `questions`, `noul`/`choice`/`score` and a similar response. The repo does **not** explicitly claim Jev drop-in compatibility, so adapter and negative/error cases must be tested. | Repo and model card state Apache-2.0; model card says derived from Apache-licensed Gemma 4. | Local HTTP server (`strands-decider serve`); docs/blog describe own machine with CUDA/Mac/CPU, SageMaker real-time endpoint and quantized arm64 Lambda. Local server binds loopback and has no auth by default; deploy behind an appropriate boundary. | Text/JSON state and optional images; typed decision outputs. Model card describes v2 as a non-generative one-forward-pass decision model. | E2B: 2.3B effective parameters / 5.1B with embeddings, about 10.3 GB BF16, one 24 GB GPU; other v2 sizes listed as E4B 16 GB, 12B 24 GB, 26B-A4B 52 GB, 31B 63 GB. CPU is possible but performance must be measured. | Model card reports 62 ms for one question and 92 ms for 30 questions on H100, plus self-reported evaluation tables. These are Strands/model-author claims, not independent measurements. | Apache/local serving offers low model-provider lock-in. SageMaker/Lambda convenience can create AWS operational coupling; loopback/no-auth default is a deployment risk; no explicit Jev compatibility claim means migration cost is uncertain until contract tests pass. |
| **Perplexity Decider v1.3 / Flash v1.3**, blog dated 2026-11-12; API/HF cards checked 2026-11-28 | Native hosted endpoint is `POST /v1/decisions`, not `/v1/systemone`; supports `noul`/`choice`/`score`/`locate`, keyed questions, probabilities and confidence. The HF implementation has a similar schema but requires a Perplexity-specific serving path. A thin adapter is plausible, not proven. | HF cards state Apache-licensed weights, but the v1.3 repo is private and requires HF authentication. v1.3 is described as Qwen3.8-27B; Flash as Qwen3.5-4B. HF metadata says 5B for Flash, so pin the provider’s stated base size and record the metadata discrepancy. | Hosted Perplexity Decisions API with bearer auth; self-host card requires Python 3.12+ and CUDA plus custom checkpoint/serving code. API aliases can move; v1.3 is the only listed version supporting `locate`. | Text and images; `locate` does not accept images. Up to 8 images per question in API docs; HF card has 1.6 MP image limit and a 32,768 `max_length` limit. Optional web grounding adds another external dependency and cost. | Provider states about 49 GiB BF16 weights plus working memory for v1.3 and about 8.5 GiB for Flash. HF cards say no inference provider is currently configured. | API docs: v1.3 $0.02/M input tokens, Flash $0.01/M; output pricing/usage semantics and web-grounding extras must be included in a real cost model. Blog’s quality, stability and production-request/cost figures are Perplexity’s own report; do not compare them as independent benchmark facts. | API/aliases, bearer auth, private HF repo and optional web-grounding create moderate lock-in. Self-hosting lowers endpoint lock-in but raises serving and credential friction. `separate` vs `isolated` changes quality/calibration; the card reports answer shifts and recommends calibrating on own traffic. |
| **OpenJev 0.1 / `openjev-latest`**, community repo checked 2026-11-28 | README states the same wire API as TypeSafe Jev and OpenAI Decisions API, with typed state/questions, probabilities/confidence and a Jev-style base URL. This is the strongest open compatibility reference in the set, but implementation maturity is community-owned. | Repo Apache-2.0. The README lists third-party model choices; verify each underlying model’s license separately before redistribution. | Self-host via vLLM on NVIDIA GPU or MLX on Apple silicon; optional Codiv hosted service is a separate provider dependency. | Text and images in the listed DiffusionGemma path; typed yes/no, choice and score decisions. | Default OpenJev listing: DiffusionGemma 26B total / 4B active; README also lists Laya 421M, Verdict 151M, JevK5 4B and Clef variants. Hardware differs by model/backend. | No independent cost/latency claim used here. Optional hosted “100M tokens” offer is a provider claim and should not enter the self-host comparison. | Best used as a compatibility harness, fallback and reproducibility anchor. Risks: community maintenance, mixed third-party licenses, and different backends (vLLM vs MLX) can produce different latency/precision behavior. |
| **EvalEngine Decision-4B**, HF card checked 2026-11-28 | Jev-like typed state/options model, but card documents a Python PEFT path rather than a ready `/v1/systemone` server. Treat as an adapter experiment, not drop-in compatibility. | Apache-2.0 LoRA/model card. Base is Qwen3.5-4B; Q4_K_M GGUF is listed for llama.cpp/Ollama. | Python PEFT serving; ready quantized artifact for llama.cpp/Ollama. No HF inference provider configured. | Text-only, English-only baseline; 2–24 options; no image/audio path in the card. | 65 MB LoRA; Q4_K_M GGUF about 2.7 GB; 2,048-token context. Training was reported on an RTX PRO 6000 Blackwell; target edge/phone use is claimed but needs device validation. | Card reports a historical held-out panel and author comparison; it explicitly warns about dataset overlap, interface/precision differences and limited generalization. Use no latency/quality number as independent evidence. | Very low infrastructure lock-in and useful for an edge proof-of-concept. Risks: limited context/language/modality, no documented production server contract, and card says it is not for unattended high-stakes decisions. |

## Данные, которые нельзя смешивать без оговорки

### API compatibility

- Clef/Clef-flash, Laya and OpenJev explicitly describe Jev/System One compatibility or the same wire API.
- Strands exposes a similar `/v1/systemone` route and typed schema, but its own repo does not make the explicit Jev claim. Treat it as “compatible-looking; contract test required”.
- Perplexity uses `/v1/decisions` and adds `locate`, keyed questions and provider-specific usage/grounding. It needs an adapter even if the semantic core is similar.
- Decision-4B is a model artifact, not a complete System One server in the reviewed card.

Compatibility test must cover: empty and oversized state; multiple questions; all answer kinds; image errors; unknown fields; malformed JSON; 422/5xx/timeouts; probabilities/confidence presence; order stability; and whether a second question reuses the same state tokens or changes the model’s semantics.

### Open weights are not the same as operational independence

Apache weights plus a local server reduce vendor lock-in, but a project can still depend on a private model repository, custom serving code, CUDA/driver versions, a hosted control plane, or a separate non-commercial training package. Record all of these as independent dependencies in deployment review.

### Context and media limits

Do not compare “context length” as one number. At least four values differ: hosted limit, self-host model limit, tokenizer/media expansion, and the model’s own refusal/truncation behavior. Clef-flash is the clearest example: current hosted docs say 24,576 while the changelog says HF weights can reach 256K self-hosted; an older launch table still shows 64K.

## Provisional decision rule for Vanguard

Keep the decision interface provider-neutral and route by operational need:

```text
typed-decision adapter
        |
        +-- local GPU / balanced default  -> Strands E2B (then E4B if quality gate fails)
        +-- small CPU/GPU / multilingual  -> Laya 0.5.6, with language-specific gate
        +-- hosted low-latency hot path   -> Clef-flash
        +-- locate or web-grounded task   -> Perplexity v1.3/Flash
        +-- compatibility/fallback        -> OpenJev
        +-- edge experiment               -> Decision-4B
```

This is a routing hypothesis, not a benchmark result. For the first matched pilot, use one labeled set spanning tool gating, routing, recovery, conflict and human-escalation decisions. Measure:

- task accuracy and per-class confusion;
- Brier score/ECE and confidence calibration;
- abstention/coverage and safe fallback behavior;
- sensitivity to option ordering and to adding a second question;
- p50/p95 end-to-end latency on the same host, including model load and queueing;
- input-token cost per decision, counting repeated `state` tokens and provider extras;
- cold start, memory, restart, health check and observability burden;
- adapter defect rate and behavior under malformed/oversized requests.

Do not promote a backend because it wins a vendor table. Promote it only after the same Vanguard contract tests and matched evaluation pass the project’s safety/quality floor.

## Source index with exact locators

All URLs below were accessed 2026-11-28. Line ranges refer to the fetched page text; section names are included so the locator remains readable if rendering changes.

### Cloudflare

1. [Cloudflare launch note: Clef and Clef-flash on Workers AI](https://developers.cloudflare.com/changelog/post/2026-10-01-clef-workers-ai/) — published 2026-10-01; “Built for the hot path” lines 17–40 (availability, open weights, Cloudflare latency/benchmark scope); “Drop-in compatible with Jev” lines 41–51 (27B/9B, question kinds, 64-question launch contract).
2. [Cloudflare Workers AI Clef model page](https://developers.cloudflare.com/workers-ai/models/clef/) — current model metadata lines 19–35 (ID, hosted/vision/zero-retention, 27B, 65,536 context, $0.24/M input); media/context behavior lines 37–50; API and `state` lines 98–126 and 153–163.
3. [Cloudflare Workers AI Clef-flash model page](https://developers.cloudflare.com/workers-ai/models/clef-flash/) — current metadata lines 19–35 (ID, hosted/vision/zero-retention, 9B, 24,576 context, $0.038/M input); media/context lines 37–50; `state`, question count and image limits lines 153–170.
4. [Cloudflare AI changelog](https://developers.cloudflare.com/changelog/product-group/ai/2/) — Clef-omni/media distinction lines 1138–1151; current Clef-flash price/context and pricing table lines 1211–1232; older launch/latency table and compatibility context lines 1472–1499. The current model page is authoritative for hosted Clef-flash 24,576; the older 64K table is retained here as a documentation-version discrepancy.
5. [Cloudflare HF card: Clef](https://huggingface.co/Cloudflare/clef) — Apache-2.0 line 55; local serving lines 117–149; model/compatibility/backbone lines 242–266; SGLang `/v1/systemone` lines 301–321; input and default local length lines 354–368; benchmark table and author/internal scope lines 372–417; license/weights/provider metadata lines 428–455.
6. [Cloudflare HF card: Clef-flash](https://huggingface.co/Cloudflare/clef-flash) — 9B model and Jev/SystemOne compatibility lines 241–265; SGLang/API lines 298–320; input/length lines 353–367; author/internal benchmark scope lines 371–417; license/weights/provider metadata lines 427–454.

### Convai Laya

7. [Convai Laya GitHub repository](https://github.com/NandhaKishorM/laya) — project/API/license summary lines 118–126; reader selection and 0.8B default lines 315–330; classic checkpoint caveats and typed-decision training comparison lines 1329–1346.
8. [Convai Laya HF card](https://huggingface.co/convaiinnovations/laya) — Apache and separate `vegaml-learn` license lines 49–55 and 137–145; capabilities, context and model claims lines 113–130; benchmark/limitations and author scope lines 147–164; install/limits lines 168–184; router latency and language caveat lines 284–317; preload/reload memory lines 324–350; direct SDK and model sizes lines 354–368; TypeSafe Jev-compatible server contract lines 373–385; classic architecture lines 388–392.
9. [Convai Laya PyPI 0.5.6](https://pypi.org/project/laya/) — current release/date and license lines 1271–1286; package/model and installation details lines 299–369; model-reader/learning caveat lines 73–84 and 280–289.
10. [Convai Laya releases](https://github.com/NandhaKishorM/laya/releases) — v0.5.6 latest release, 2026-11-27, lines 142–183.

### AWS / Strands

11. [Strands Decider GitHub repository](https://github.com/strands-labs/strands-decider) — question types/state and examples lines 284–303; local server and `/v1/systemone` lines 304–336; model sizes/names lines 366–377; Apache-2.0 project license lines 450–452. Search of this repository did not find an explicit “Jev” claim.
12. [Strands Decider v2 introduction](https://strandsagents.com/blog/introducing-strands-decider-v2/) — deployment guide at line 551 (own machine, CUDA/Mac/CPU, SageMaker endpoint, Lambda arm64; AWS production example). These are project/vendor deployment claims.
13. [Strands HF card: E2B-gemma4-v2-2611](https://huggingface.co/StrandsAgents/strands-decider-E2B-gemma4-v2-2611) — model schema, types, Apache and v2 family lines 106–130; deployment/API lines 132–166; request schema/limits/inputs lines 209–235; author/self-reported evaluation and H100 latency lines 237–264; architecture/one-pass behavior lines 281–307; Apache derivation lines 346–352; parameter/provider metadata lines 370–390.

### Perplexity

14. [Perplexity Decider announcement](https://www.perplexity.ai/en-GB/hub/blog/perplexity-decider) — v1.3/Flash release, APIs and decision types lines 0–19; attention modes and distillation lines 34–47; production evaluation and Jev comparison lines 84–101; recommendations/threshold calibration lines 118–136; publication date in BibTeX lines 141–145. All benchmark/production numbers there are Perplexity’s own report.
15. [Perplexity Decisions API reference](https://docs.perplexity.ai/api-reference/decisions-post) — endpoint/models/types/auth lines 84–87; request lines 90–141; response/usage lines 328–365; limits and prices lines 377–389; state/images/question schema lines 394–411; web-grounding cost note lines 424–428.
16. [Perplexity HF card: Decider v1.3](https://huggingface.co/perplexity-ai/pplx-decider-v1.3) — model/requirements lines 74–79; request/types lines 109–129; `separate`/`isolated` calibration lines 131–136; image/fast-path author validation lines 137–145; locate/limits/serving lines 146–182; parameter/provider metadata lines 198–221.
17. [Perplexity HF card: Decider Flash v1.3](https://huggingface.co/perplexity-ai/pplx-decider-flash-v1.3) — model/requirements lines 74–79; request/types/calibration lines 109–136; image validation lines 137–145; limits/serving lines 165–182; parameter/provider metadata lines 198–221.

### Open/self-hosted representatives

18. [OpenJev GitHub repository](https://github.com/razorback16/openjev) — public Apache project lines 117–127; System One/OpenAI Decisions API compatibility, modalities and serving lines 185–191; model catalog and hardware/backend choices lines 193–202; client/base-URL example lines 203–223.
19. [EvalEngine Decision-4B HF card](https://huggingface.co/evalengine/decision-4b) — Apache/open Jev-like artifact and quantized deployment lines 53–95; historical evaluation caveats lines 96–113; PEFT/one-pass/probability interface lines 122–160; size/context/language/safety limitations lines 161–170; Apache and no provider lines 171–184.

## Что остаётся проверить локально

1. Запустить одинаковые contract tests against Clef-flash, Laya, Strands E2B and OpenJev; добавить Perplexity adapter separately.
2. Зафиксировать hardware, driver, batch size, warm/cold state, max context and image encoding before latency comparison.
3. Build a labeled Russian/multilingual set; do not infer multilingual quality from model size or a vendor’s English table.
4. Record effective cost as `state + question + output/grounding` tokens and include retries, cold starts and hosted egress where applicable.
5. Re-check licenses of base models and of Laya’s continual-learning package before any redistribution or commercial training workflow.
