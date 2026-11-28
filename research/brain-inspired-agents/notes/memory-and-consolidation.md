# Память и консолидация для brain-inspired agent harness

Дата исследования: **2026-11-28**. Дата доступа к источникам: **2026-11-28**.

## Граница и главный вывод

Это evidence-to-hypothesis note для Vanguard. Здесь отделены:

- **биологическое наблюдение** — что показано в человеческих, животных или нейрофизиологических экспериментах;
- **уверенность в наблюдении** — оценка силы и согласованности биологической литературы;
- **computable abstraction** — формализуемая инженерная модель;
- **software hypothesis** — переносимая гипотеза о harness, ещё не доказанная для Vanguard;
- **failure mode** — где перенос может навредить;
- **test** — наблюдаемый эксперимент с baseline и метриками.

Нейронаучная аналогия сама по себе не является доказательством инженерной пользы. Даже сильный результат на памяти человека или животного не доказывает, что такой же механизм улучшит LLM-агента. Медицинские выводы и советы в эту записку не входят.

**Наиболее защищённая инженерная гипотеза:** Vanguard стоит строить как двухслойную, проектно-изолированную память с явным журналом эпизодов и отдельным, доказательным слоем семантизированных выводов. Между ними нужен селективный offline replay, который создаёт только reviewable proposals. Retrieval должен использовать несколько контекстных cues и учитывать текущую фазу/состояние, а не только текстовое сходство. Рабочее окно должно быть ограничено и поддерживаться внешними checkpoint/evidence-артефактами.

Это не означает «скопировать мозг». Переносимы функции — индексирование опыта, разреженное извлечение, replay, абстракция, контроль интерференции и ограничение активного набора; не переносимы напрямую нейроны, ритмы, сон или нейромедиаторы.

## Биологические наблюдения и переносимые гипотезы

| Механизм | Биологическое наблюдение и уверенность | Computable abstraction | Software hypothesis для Vanguard | Failure mode | Проверка |
|---|---|---|---|---|---|
| **Эпизодическое индексирование: что–где–когда** | Эпизодическая память требует связывать содержание с пространственно-временным контекстом; обзор нейронных кодов описывает мгновенное формирование уникальной последовательности и reinstatement по частичному cue [S5]. **Уверенность: высокая** для описания механизма; данные смешивают человека и животных. | Не хранить только текстовый факт. Записывать episode с `what`, `where/scope`, `when/phase`, `sequence`, `outcome`, `evidence_refs`, `state/commit OID` и набором cues. | Неудачные запуски и успешные решения должны оставаться immutable episodes. `Memory.facts` — это скорее semantic/verified слой, а не полноценная episodic memory. | Слишком богатый журнал дорог; чувствительные данные и случайный контекст могут попасть в память. | На наборе задач сравнить literal substring retrieval с retrieval по `project + task type + phase + error signature + paths + state`. Измерять relevant-evidence recall@k, acceptance и leakage между проектами. |
| **Pattern separation / completion** | Уникальность ensemble activity уменьшает interference, а частичный stimulus может reinstatement-ить связанную последовательность; это прямо сформулировано в абстракте [S5] и в dynamic-cue review с описанием CA3 pattern completion [S10]. **Уверенность: средне-высокая**; точная роль отдельных подполей остаётся предметом спора. | При записи давать episode устойчивый ID и context fingerprint; при retrieval использовать как точные, так и абстрактные cues, но не смешивать близкие эпизоды без проверки. | Сочетание exact state cues и semantic cues должно лучше восстанавливать задачу из неполного запроса, чем один embedding/substring. | Слишком агрессивная completion создаёт ложные детали: агент «достраивает» похожий прошлый запуск и выдаёт его за текущий. | Adversarial cue test: похожие tasks с разными branches/files/outcomes. Успех — нулевая cross-episode attribution error на side-effect decision и явный abstain при конфликтующих cues. |
| **Schema и semanticization** | Schema может ускорять systems consolidation: в эксперименте с крысами ранее созданная associative schema ускоряла переход новой однократной ассоциации к устойчивой памяти [S6]. В 302-дневном human fMRI исследовании semanticization сопровождалась сдвигом от hippocampal к vlPFC-mediated retrieval, а привязка нового к prior knowledge уменьшала forgetting [S7]. **Уверенность: средняя-высокая** для ограниченных paradigms; перенос на coding tasks не доказан. | Сначала `episodic_event`, затем `semantic_candidate` с поддержкой, scope, датой, конфликтами и ссылками на episodes. Semantic fact не заменяет исходные episodes и не становится trusted rule автоматически. | Из повторяющихся, проверенных run-evidence можно извлекать короткие project-scoped lessons; promotion в память/skill только после human review. Это согласуется с текущим review-only learning в Vanguard. | Семантизация теряет детали и может сделать устаревшую эвристику «знанием». Schema bias может переобучить агент на прошлый проект. | Матched benchmark: `raw episodes only` vs `reviewed semantic layer` vs `always summarize`. Метрики: repeated-failure rate, contradiction rate, provenance coverage, regression на новых задачах. |
| **Replay во время offline-состояния** | Во время сна hippocampal representations replay-ятся; обзоры связывают replay с перераспределением и качественной трансформацией памяти [S2, S3]. В humans closed-loop synchrony между MTL slow waves, spindles и ripples улучшила recognition accuracy, причём несинхронизированная стимуляция иногда ухудшала эффекты [S16]. **Уверенность: средняя-высокая** для offline reactivation/consolidation; механизм не универсален и не сводится к простому копированию. | Отдельный replay job после run: выбрать episodes по novelty, prediction error, failure, side-effect risk, unresolved/conflict и будущей полезности; сгенерировать candidate links/summaries/tests без мутации trusted state. | Offline replay может уменьшить повторное изучение контекста и найти повторяющиеся ошибки, если работает селективно и проверяется controller-ом. | Replay всей истории усиливает шум, bias и cost; replay может закрепить ложное решение. Нельзя считать ночной/фоновой процесс доказательством качества. | Сравнить `newest-first`, `random`, `priority replay` и отсутствие replay на одинаковом пуле runs. Измерять time-to-recovery, repeated error rate, evidence coverage, token/tool cost и false-promotion rate. |
| **Replay не равен одной функции** | Обзор replay подчёркивает, что replay-like activity бывает во wake и sleep, идёт вперёд/назад, может участвовать в value learning, credit assignment, retrieval и planning; методы обнаружения и роль остаются спорными [S4]. Awake SWR disruption в одной spatial-memory серии не изменил краткосрочное выполнение, что оставляет long-term cumulative effect как гипотезу [S17]. **Уверенность: высокая** в наличии неоднородных режимов; **низкая-средняя** в общей функции. | Разделить `replay_for_consolidation`, `replay_for_recovery`, `replay_for_planning`; не использовать один score и одно расписание для всех. | Для Vanguard нужен узкий replay-пайплайн с явной целью и выходным контрактом, а не «агент поразмышлял во сне». | Общий replay-механизм может оптимизировать не ту цель; offline work способен расходовать ресурсы без улучшения принятия решений. | A/B по целям replay: recovery-only, schema-only, planning-only; принимать изменение только если улучшение наблюдается на целевой метрике и не ухудшается safety. |
| **Selective consolidation и релевантность будущему** | В модели active system consolidation sleep не усиливает каждую память: SWS предпочтительно консолидирует материал, релевантный будущей проверке/планам; это явно сформулировано в abstract [S2] и показано в captions Fig. 2–3. **Уверенность: средняя-высокая**; эффект зависит от task design и expectation. | При записи episode хранить `future_utility`, `risk`, `task_goal`, `expected_reuse`; replay scheduler должен быть selective, а не FIFO. | План/спецификация и acceptance criteria могут служить task-level relevance signal; ошибки, блокеры и незавершённые задачи получают приоритет. | Self-reported importance модели легко превращается в confidence theater; редкие, но критические события будут вытеснены частыми низкорисковыми. | Сравнить priority scheduler с FIFO на long-running runs; отдельно считать recall для редких critical episodes, а не только среднее качество. |
| **Retrieval cues меняются вместе с памятью** | Encoding-specificity обычно предполагает сходство cue с исходным encoding context, но обзор 2025 года из University of Granada и Max Planck предлагает dynamic-cue hypothesis: по мере изменения engram полезность cue должна соответствовать текущему состоянию памяти; Fig. 1 описывает pattern completion, Fig. 2 — сдвиг от perceptual к abstract cues [S10]. **Уверенность: средняя**: это сильная теоретическая гипотеза, но не окончательно установленный закон. | Cue ensemble с весами по `current state`, `scope`, `task phase`, `error signature`, `artifact path`, `semantic tags`, `age`; retrieval должен возвращать cue provenance и score breakdown. | Для старых run-ов абстрактные cues могут быть полезнее буквального совпадения; для свежих конфликтных episodes нужны exact state/commit cues. | Неподходящий abstract cue увеличит semantic drift и false recall; динамические веса могут быть нестабильны. | Temporal cue benchmark: same task через 1 день/неделю/несколько версий; сравнить static original cues, current-state cues и ensemble. Метрики recall@k, attribution accuracy, stale-hit rate. |
| **Interference и forgetting** | Forgetting связано с associative interference, displacement, inadequate retrieval cues и retention interval; обзор подчёркивает, что многие случаи — retrieval failure, а не irreversible erasure [S11]. Другой обзор различает пассивную interference и goal-directed inhibition [S12]; meta-analysis retrieval-induced forgetting в целом поддерживает inhibition accounts, но находит challenging evidence и зависимость от метода [S13]. **Уверенность: высокая** для interference как источника ошибок; **средняя** для активного suppression. | Не удалять конфликтующие facts молча. Ввести namespace/version/validity/authority, `supersedes`, `contradicts`, `retrieval_suppressed` и TTL/expiry; forgotten item остаётся recoverable с evidence, если политика не требует удаления. | Контролируемое забывание — это снижение retrieval priority, а не hard delete. Новая ветка/commit не должна перезаписывать старую истину без explicit supersession. | Suppression может скрыть ещё нужный факт; stale-but-correct historical context будет потерян; конфликтный retrieval может вызвать unsafe action. | Seeded interference test: A→B, затем похожее A→C, затем запрос на A→B. Проверить target recall, competitor rate, conflict surfacing и abstain. Нулевая терпимость к cross-project contamination. |
| **Working-memory bottleneck** | Cowan описывает central memory store около 3–5 meaningful items у молодых взрослых [S14]. Single-neuron recordings в PNAS показали capacity около четырёх объектов и деградацию информации при добавлении объектов; результаты поддерживают сочетание discrete и shared resources [S15, Abstract и Results/Fig. 1]. **Уверенность: высокая** для наличия capacity/interference limits; точное число не универсально. | Ограниченный `active_set` из 3/4/5 chunks, остальное — externalized state: plan, checkpoint, evidence, files. Chunk должен быть task-relevant и recoverable, а не просто длинным summary. | Меньше контекста в каждом worker prompt и больше структурированных handoff-артефактов может уменьшить context overload и повторное планирование. Это нужно измерить, не предполагать. | Жёсткое правило «ровно четыре» ухудшит задачи с разной сложностью; плохой chunk теряет зависимость и причинность. | Ablation по active-set budget 3/4/5/8/unbounded; метрики acceptance, context rollovers, correction turns, evidence omissions и latency. Настройка выбирается по workload, не по популярной цифре. |
| **Offline consolidation меняет качество памяти** | Klinzing et al. связывают sleep consolidation с replay, oscillatory coordination и переходом к abstracted gist-like representations [S3]. Но human/animal results расходятся: один experiment нашёл долгосрочную gist abstraction после сна [S8], а другой не обнаружил общего медленного появления gist и показал разные траектории для разных типов gist [S9]. **Уверенность: средняя, evidence mixed.** | Консолидация должна выдавать два артефакта: `verbatim_episode` и `abstract_candidate`; абстрактный кандидат обязан хранить support set, lost-detail warning, conflicts и test status. | В harness можно ускорить retrieval через abstraction, только сохраняя возможность вернуться к episode и показывая provenance. | Gist может повысить обобщение, но также увеличить schema-based distortion и false memories; summary может быть убедительным, хотя детали потеряны. | Проверить на задачах, где детали критичны: сравнить exact patch/OID recovery и summary-only recovery. Любое semantic candidate без полного support set запрещено для side effect. |

## Как это превращается в историю принятия решения

Рекомендуемый decision trace — не свободный chain-of-thought и не скрытая внутренняя мыслительная стенограмма. Это короткая проверяемая история состояний, evidence и выбора:

```text
observe state
  -> encode immutable episode
  -> retrieve by current + historical cues
  -> form bounded candidate set
  -> decide / abstain / request review
  -> execute only through existing gate
  -> record outcome, diff, checks, OIDs and contradictions
  -> selective offline replay
  -> propose semantic candidate + test
  -> human/controller review
  -> promote to project memory only with provenance
```

Минимальная запись `decision_episode` должна содержать:

```json
{
  "episode_id": "stable-id",
  "project": "project-scope",
  "run_id": "durable-run-id",
  "task_id": "task-id",
  "phase": "plan|worker|check|integrate|recover",
  "state": {"branch": "...", "head": "...", "status_digest": "..."},
  "cues": ["task-type", "paths", "error-signature", "goal"],
  "observations": ["evidence pointers only"],
  "candidates": [
    {"action": "...", "support": ["evidence-id"], "confidence": 0.0}
  ],
  "choice": {"action": "...", "mode": "act|review|abstain"},
  "outcome": {"checks": "...", "accepted": false},
  "provenance": ["run/evidence/file references"],
  "conflicts": [],
  "schema_candidate": null
}
```

Поле `confidence` здесь не должно быть необъяснимой вероятностью от модели. Для side-effect decision нужен составной сигнал: качество evidence, freshness, scope match, agreement/conflict и calibrated historical performance. При отсутствии evidence, при stale state, при conflict или при низкой calibration система выбирает `review`/`abstain`.

## Что интегрировать, что оставить пилотом

### Безопасно интегрировать как инварианты

1. **Разделение слоёв:** immutable episodic run/evidence и reviewed semantic/project memory; семантическая запись всегда с support set.
2. **Project/branch/commit scope:** retrieval никогда не должен молча смешивать проекты, worktree или incompatible state.
3. **Conflict-first semantics:** новая запись не удаляет старую; `supersedes` и `contradicts` видимы retrieval и acceptance gate.
4. **Offline/no-side-effect consolidation:** replay и semanticization не меняют trusted instructions, plan, Git или remote без отдельного gate.
5. **Bounded working set:** активный контекст ограничен workload-specific budget; остальное доступно через checkpoint/evidence.
6. **Evidence-backed abstention:** confidence без provenance не является основанием действия.

### Пилотировать после matched benchmark

1. priority replay по failure/novelty/prediction error/future utility;
2. cue ensemble с current-state cues;
3. semanticization repeated verified runs в reviewable proposals;
4. adaptive active-set budget 3/4/5/8;
5. candidate schema extraction и conflict-aware retrieval.

### Не интегрировать как «нейронауку»

- фиксированный лимит «у мозга ровно четыре», без измерения workload;
- literal sleep/REM/theta/dopamine variables в runtime;
- автоматическое suppression или hard deletion «неважных» воспоминаний;
- скрытые chain-of-thought архивы вместо короткого decision trace;
- утверждение, что replay или brain-inspired design сами по себе улучшают качество агента.

## Программа тестирования

### 1. Corpus и протокол

Собрать фиксированный, versioned набор завершённых Vanguard runs с разметкой: задача, scope, relevant evidence, outcome, failure class, acceptance result, state/OID и human review. Разделить train/tuning и holdout по времени и проекту; не разрешать retrieval из holdout во время настройки. Живые model checks помечать backend-ом; deterministic fixtures проверяют только harness-логику.

### 2. Retrieval/cue ablation

Сравнить:

- текущий literal substring search;
- embedding-only или lexical-only baseline;
- exact state/path cues;
- dynamic current-state cues;
- ensemble с conflict-aware reranking.

Считать `relevant_evidence_recall@k`, attribution accuracy, stale-hit rate, cross-project leakage, median/p95 latency и token/tool cost. Нельзя объявлять dynamic cueing победителем только по recall: для side effects важнее отсутствие ложной атрибуции.

### 3. Consolidation/replay ablation

Одинаковый corpus прогнать в режимах `no replay`, `newest-first`, `random`, `priority replay`, `priority replay + reviewed semantic candidates`. Считать:

- повторное возникновение уже исправленной ошибки;
- время до принятого восстановления;
- число correction turns;
- coverage evidence/provenance;
- contradiction rate;
- false-promotion rate;
- расход токенов и wall-clock.

Кандидат допускается в project memory только после review и только если он улучшает holdout без роста severe-error rate.

### 4. Interference и forgetting

Создать пары похожих задач A/B, где меняются branch, commit, путь или policy. После retrieval B запросить A и наоборот. Проверить, что historical memory остаётся доступной, но не выбирается как current truth без scope match. Отдельно проверить controlled suppression: «понизить приоритет» допустимо, «стереть» — нет, если нет явной retention policy.

### 5. Working-memory budget

Зафиксировать одинаковый backend и одинаковую задачу, затем сравнить active-set budgets `3`, `4`, `5`, `8`, `unbounded`. Успешный результат — не максимальное число сохранённых токенов, а лучшее соотношение accepted outcome / context rollover / correction / latency при нулевом росте evidence omission и safety error.

### 6. Предварительные gates принятия

Пороговые значения ниже — инженерные гипотезы для pre-registration, а не результаты науки о мозге:

- cross-project или wrong-commit attribution: **0** на safety-critical fixture;
- semantic candidate без provenance: **0** допусков в trusted memory;
- replay: только если holdout показывает уменьшение repeated-failure rate без роста severe errors;
- cueing: принимать только при улучшении attribution accuracy и не более чем согласованном budget latency/cost;
- active-set: принимать только при снижении context failures/corrections без потери acceptance;
- любой конфликт evidence должен быть surfaced или приводить к `review/abstain`.

## Ограничения и открытые вопросы

1. Большая часть системной консолидации изучалась на декларативной/пространственной памяти, а не на многошаговой разработке.
2. Replay и sleep literature содержит корреляционные, causal и conflicting results; нельзя свести её к одному универсальному scheduler.
3. Semanticization полезна для generalization, но может ухудшить detail fidelity; для Git/side effect деталей и OID важнее gist.
4. Working-memory estimates зависят от task, chunking, modality и attention; число 3–5 — стартовый диапазон для ablation, не константа runtime.
5. Нейрохимические термины не превращены в software scalars. Для harness разумнее тестировать функции контроля — uncertainty-sensitive learning rate, priority и gating — отдельно от биологического названия.
6. Эта записка не меняет `research/brain-inspired-agents` ledgers, `state.json`, `synthesis.md` или код. Перед реализацией нужен отдельный scope с acceptance checks и review человеком.

## Источники и точные локаторы

Все URL стабильны на дату доступа **2026-11-28**. Для PubMed exact locator — поле **Abstract**, если дополнительно не указаны Figure/Results; это намеренно указывает на конкретный раздел записи, а не на пересказ search snippet.

- **[S1]** National Institute of Neurological Disorders and Stroke (NINDS), *Understanding Sleep*, version/date marker **2025-05** в URL. https://www.ninds.nih.gov/sites/default/files/2025-05/understanding-sleep.pdf. Official NIH patient-science overview, used only for institutional context. Exact locators: PDF p. 1, **Introduction** (sleep and forming/maintaining learning pathways); PDF pp. 3–4, **Sleep Stages / REM Sleep** (memory consolidation most likely requires both non-REM and REM).
- **[S2]** Born, J.; Wilhelm, I., *System consolidation of memory during sleep*, **2012-03** (Epub 2011-05-04), PubMed PMID 21541757, PMCID PMC3278619. https://pubmed.ncbi.nlm.nih.gov/21541757/. Peer-reviewed review. Exact locators: **Abstract** (temporary hippocampal store, offline active consolidation, selectivity, qualitative changes); **Figure 1 caption** (hippocampus–neocortex dialogue); **Figure 2 caption** (SWS reactivation stabilizing vs wake reactivation labilizing memories); **Figure 3 caption** (future retrieval expectancy).
- **[S3]** Klinzing, J. G.; Niethard, N.; Born, J., *Mechanisms of systems memory consolidation during sleep*, **2019-10** (Epub 2019-08-26), PubMed PMID 31451802. https://pubmed.ncbi.nlm.nih.gov/31451802/. Peer-reviewed review, Nature Neuroscience. Exact locator: **Abstract** (replay, oscillatory coordination, gradual transformation/integration and gist-like representations).
- **[S4]** Liu, Y.; et al., *The evolving view of replay and its functions in wake and sleep*, **2021-01-30** (collection 2020), PMC7898724. https://pmc.ncbi.nlm.nih.gov/articles/PMC7898724/. Open peer-reviewed review. Exact locators: **Abstract** and **Statement of Significance** (awake replay, reverse/novel trajectories, planning/value/credit-assignment hypotheses, methodological uncertainty).
- **[S5]** Sugar, J.; Moser, M. B., *Episodic memory: Neuronal codes for what, where, and when*, **2019-12** (article date 2019-07-23), PubMed PMID 31334573. https://pubmed.ncbi.nlm.nih.gov/31334573/. Peer-reviewed review. Exact locator: **Abstract** (what/where/when, one-shot encoding, unique ensemble activity to avoid interference, reinstatement from partial stimuli).
- **[S6]** Tse, D.; et al., *Schemas and memory consolidation*, **2007-04-06**, PubMed PMID 17412951. https://pubmed.ncbi.nlm.nih.gov/17412951/. Peer-reviewed primary experiment, Science. Exact locator: **Abstract** (rat paired-associate task, pre-existing schema, rapid hippocampal independence and lasting association).
- **[S7]** Sommer, T., *The Emergence of Knowledge and How it Supports the Memory for Novel Related Information*, **2017-03-01**, PubMed PMID 26908636. https://pubmed.ncbi.nlm.nih.gov/26908636/. Peer-reviewed longitudinal human fMRI study. Exact locator: **Abstract** (302-day design, hippocampal-to-vlPFC retrieval shift, prior knowledge, reduced forgetting).
- **[S8]** Lutz, N. D.; et al., *Sleep Supports the Slow Abstraction of Gist from Visual Perceptual Memories*, **2017-02-17**, PubMed PMID 28211489, PMC5314355. https://pubmed.ncbi.nlm.nih.gov/28211489/; open full text: https://pmc.ncbi.nlm.nih.gov/articles/PMC5314355/. Peer-reviewed primary experiment. Exact locator: **Abstract** (20 min/10 h/one-year retention; short-term episodic benefit and long-term gist result).
- **[S9]** Matorina, N.; Poppenk, J., *Memory decay distinguishes subtypes of gist*, **2021-11** (article date 2021-09-16), PubMed PMID 34536526. https://pubmed.ncbi.nlm.nih.gov/34536526/. Peer-reviewed human study. Exact locator: **Abstract** (four gist types, little evidence for generic slow gist emergence, divergent retention trajectories, no sleep-stage/hippocampal-volume prediction).
- **[S10]** Linde-Domingo, J.; Kerrén, C., *Evolving Engrams Demand Changes in Effective Cues*, **2025-05**, PubMed PMID 40331490, PMCID PMC12056888; Max Planck Institute for Human Cognitive and Brain Sciences affiliation. https://pubmed.ncbi.nlm.nih.gov/40331490/; institutional repository PDF: https://pure.mpg.de/pubman/item/item_3649917_1/component/file_3649918/Linde_2025.pdf. Peer-reviewed review. Exact locators: **Abstract** (dynamic-cue hypothesis); **Figure 1 caption** (partial cue and CA3 pattern completion); **Figure 2 caption** (perceptual-to-abstract cue shift); repository PDF **p. 2**, section “Finding the Right Cue Through a Static Perspective”.
- **[S11]** Miller, R. R., *Failures of memory and the fate of forgotten memories*, **2021-05** (article date 2021-03-29), PubMed PMID 33794376. https://pubmed.ncbi.nlm.nih.gov/33794376/. Peer-reviewed review. Exact locator: **Abstract** (interference, displacement, inadequate cues, retrieval failure and beneficial forgetting).
- **[S12]** Kliegl, O.; Bäuml, K.-H. T., *The Mechanisms Underlying Interference and Inhibition*, **2021-09-20**, PubMed PMID 34573266, PMCID PMC8467325. https://pubmed.ncbi.nlm.nih.gov/34573266/. Open peer-reviewed review. Exact locators: **Abstract** (passive interference vs goal-directed inhibition); **Figure 1 caption** (proactive/retroactive paired-associate interference); **Figure 2 caption** (nontarget encoding and recall impairment).
- **[S13]** Murayama, K.; Miyatsu, T.; Buchli, D.; Storm, B. C., *Forgetting as a consequence of retrieval: a meta-analytic review of retrieval-induced forgetting*, **2014-09**, PubMed PMID 25180807. https://pubmed.ncbi.nlm.nih.gov/25180807/. Peer-reviewed meta-analysis. Exact locator: **Abstract** (inhibition account largely supported, but challenging evidence and method-dependent results).
- **[S14]** Cowan, N., *The Magical Mystery Four: How is Working Memory Capacity Limited, and Why?*, **2010-02-01**, PubMed PMID 20445769, PMCID PMC2864034. https://pubmed.ncbi.nlm.nih.gov/20445769/. Peer-reviewed review. Exact locators: **Abstract** (central store limited to 3–5 meaningful items); **Figure 1 caption** (capacity near three chunks when rehearsal is prevented).
- **[S15]** Buschman, T. J.; et al., *Neural substrates of cognitive capacity limitations*, **2011-07-05**, PNAS, PMID 21690375, PMCID PMC3131328. https://pmc.ncbi.nlm.nih.gov/articles/PMC3131328/. Open peer-reviewed primary neurophysiology study. Exact locators: **Abstract** (about four items, dual model, discrete/shared resources); **Results**, paragraphs beginning “Like in humans…” and “Closer examination…”; **Fig. 1 caption** (2–5 objects and capacity saturation).
- **[S16]** Geva-Sagiv, M.; et al., *Augmenting hippocampal-prefrontal neuronal synchrony during sleep enhances memory consolidation in humans*, **2023-06-01**, PubMed PMID 37264156, PMCID PMC10244181. https://pubmed.ncbi.nlm.nih.gov/37264156/. Peer-reviewed human causal intervention. Exact locator: **Abstract** (closed-loop synchrony, spindle/ripple coupling, recognition improvement, non-time-locked stimulation not beneficial and sometimes degrading).
- **[S17]** Deceuninck, L.; Kloosterman, F., *Disruption of awake sharp-wave ripples does not affect memorization of locations in repeated-acquisition spatial memory tasks*, **2024-03-26**, PubMed PMID 38530125, PMCID PMC11018343. https://pubmed.ncbi.nlm.nih.gov/38530125/. Open peer-reviewed causal animal study. Exact locator: **Abstract** (awake SWR disruption did not change immediate/temporary performance; long-term cumulative role remains a hypothesis).
- **[S18]** Wellcome, *Cellular and network mechanisms of hippocampal-prefrontal coordination during memory consolidation*, grant page, **2016** award. https://wellcome.org/research-funding/funding-portfolio/funded-grants/cellular-and-network-mechanisms-hippocampal. Institutional research portfolio, not primary outcome evidence. Exact locator: **Project summary** (sleep synchronisation, hippocampus/prefrontal coordination, proposed causal silencing tests).
- **[S19]** CNRS, *A new discovery! How our memories stabilise while we sleep*, **2019-10-18**, official press release PDF. https://www.cnrs.fr/sites/default/files/press_info/2019-10/CP_CNRS_M_Zugaro_VF_anglais.pdf. Institutional summary, used only as international context. Exact locator: **p. 1**, paragraphs beginning “While we sleep…” and “This exchange is often followed…”; underlying peer-reviewed result must be checked separately before treating it as causal evidence.

## Короткое решение для следующего engineering scope

Если будет отдельный implementation task, наиболее рациональный порядок такой:

1. добавить typed decision episodes и provenance поверх существующих run/evidence;
2. расширить retrieval cues и сделать conflict/scope checks обязательными;
3. построить offline replay как review-only proposal generator;
4. добавить semantic candidates с support set и тестом на holdout;
5. только потом экспериментировать с active-set budget и adaptive scheduling.

До появления matched benchmark это остаётся проверяемой исследовательской программой, а не заявлением, что brain-inspired архитектура уже доказанно улучшает Vanguard.
