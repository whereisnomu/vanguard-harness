# Контроль, внимание и нейромодуляция: переносимые принципы для Vanguard

Дата обзора: 2026-11-28
Область: prefrontal/executive control, basal-ganglia-like action gating, error monitoring, confidence/metacognition, dopamine/NE/ACh/serotonin как функциональные роли, exploration/exploitation, uncertainty и arousal.

## Короткий вывод

Наиболее надёжный перенос — не копировать мозговые структуры и не вводить программные
переменные с названиями нейромедиаторов. Полезно перенести управленческий цикл:

```text
наблюдение → рабочее представление задачи → gate кандидата действия
→ ограниченное действие → независимая проверка → оценка ошибки/уверенности
→ обновление политики и памяти только по проверенному результату
```

Для Vanguard это означает:

1. **PFC-like executive context:** явный task-set с целью, ограничениями, текущей
   подзадачей и критерием завершения; контекст не должен расширяться самовольно.
2. **BG-like gate:** до worker/tool/merge side effect выбирается `act`, `seek_evidence`,
   `human_review` или `stop`; deterministic policy и risk gate имеют приоритет над LLM.
3. **Error monitor:** после каждого значимого действия сравниваются ожидание, факт,
   scope, проверка и побочный эффект; неожиданный результат запускает post-error loop,
   а не немедленный retry.
4. **Metacognitive controller:** confidence хранится отдельно от результата и связывается
   с evidence, calibration и решением о продолжении; высокая уверенность не освобождает
   от проверки.
5. **Neuromodulatory abstractions:** uncertainty/volatility управляют шириной поиска,
   learning rate, порогом commit и глубиной проверки. Это названия функций контроля,
   а не «уровни dopamine/NE/ACh/5-HT».
6. **Bounded exploration:** направленное получение информации разрешено в sandbox и с
   лимитом; случайное исследование не должно иметь внешнего side effect.

Это inference для Vanguard, а не утверждение, что brain буквально исполняет такой код.
Интеграция должна оставаться пилотом до matched evaluation на задачах проекта.

## Как разделены доказательства

- **Review evidence** — обзоры и теоретические рамки. Они помогают сформулировать
  механизм и ограничения, но сами не доказывают выигрыш в software harness.
- **Primary evidence** — эксперименты, causal manipulation или реализованные
  computational models. Они поддерживают отдельное наблюдение в конкретной задаче,
  виде и видеовой модели, а не универсальную архитектуру агента.
- **Institutional context** — страницы NIH/NCBI, Max Planck, Wellcome и CNRS,
  подтверждающие происхождение, исследовательскую программу или доступность работы;
  это не замена первичным данным.
- **Inference** — мой инженерный вывод для Vanguard. Он помечен отдельно и требует
  собственного теста; биологическая правдоподобность не считается acceptance criterion.

## Review evidence: что сейчас считается рабочей рамкой

### Исполнительный контроль и рабочее представление

Обзоры PFC описывают cognitive control как координацию процессов вокруг цели,
удержание task contingencies/rules и top-down bias для других систем, а не как один
локальный «модуль разума» [R1, key points/abstract]. Современный обзор подчёркивает,
что контроль имеет общие и специализированные компоненты — в частности, updating
working memory и set shifting — и зависит от динамической организации сетей PFC,
а не от единственной функции [R2, abstract].

**Инженерная абстракция:** задача должна иметь компактный, явно сериализуемый task-set:
`goal`, `constraints`, `owned_paths`, `current_subgoal`, `evidence_required`,
`stop_conditions`. Рабочая память — это не весь transcript, а проверенный активный
контекст; детали должны быть вынесены в артефакты и возвращаться по cue.

### Gating и выбор действия

Компьютерная модель Frank–Loughry–O’Reilly разделяет устойчивое поддержание
представления во фронтальной системе и селективный dynamic gate, который разрешает
task-relevant update [P1, abstract]. В человеческом lesion/working-memory исследовании
базальные ганглии были связаны с фильтрацией нерелевантного входа, а PFC — с удержанием
ограниченного набора информации [P2, abstract]. Nature-исследование selection/attention
показывает динамическое преобразование выбранного представления в состояние, способное
управлять поведением [P3, abstract].

**Ограничение:** прямой/непрямой путь, D1/D2 и tonic inhibition — полезные объяснительные
модели circuit-level, но не готовый software design. Даже обзоры подчёркивают участие
многих контуров и зависимость от task/context [R3, abstract; R10, abstract].

### Error monitoring и adaptive control

Обзор Nature Reviews Neuroscience связывает performance monitoring с frontal/medial
frontal systems и single-neuron error correlates, включая ERN, но также подчёркивает
различия между видами и задачами [R3, abstract, Figs. 1–6]. Теория Holroyd–Coles
связывает error-related signal с reinforcement-learning prediction error и ACC,
однако это теория, а не окончательно установленный единственный механизм [P4,
abstract/introduction]. Исследование common medial frontal mechanisms показывает
post-error low-frequency modulation у людей и крыс, согласующуюся с последующей
адаптацией, но не доказывает конкретную software реализацию [P5, abstract].

**Инженерная абстракция:** error monitor должен различать:

- ожидаемый отказ проверки;
- локальную ошибку worker;
- расхождение scope/identity/state;
- регрессию после merge;
- неожиданную смену требований или среды;
- неизвестный результат прерванной операции.

Событие ошибки не равно «retry». Сначала сохраняются факты, затем выбирается
`repair`, `replan`, `seek_evidence`, `pause` или `human_review`.

### Confidence и метакогниция

Обзоры Fleming/Dolan описывают metacognitive accuracy как частично независимую от
первичной task accuracy; lateral/anterior PFC участвуют в оценке качества собственного
решения [R4, abstract; R12, abstract]. Новейший обзор формулирует confidence как
трансформацию uncertainty, которая может управлять error correction, task arbitration
и коммуникацией, но это всё ещё область активного исследования [R4, abstract, Figs. 1–4].

Первичное human MEG-исследование показывает важный риск: высокая уверенность усиливает
обработку подтверждающих данных и подавляет опровергающие, то есть может создать
confirmation bias [P6, abstract, lines 8–10 and Discussion]. Эксперимент на животных
связывает confidence с качеством evidence accumulation и willingness to wait, но это
не делает confidence универсальной мерой истинности [P7, abstract/Figs. 1–5].

**Инженерная абстракция:** confidence — отдельный объект:

```json
{
  "decision": "...",
  "confidence": 0.0,
  "confidence_basis": ["evidence/run.json", "check-2"],
  "calibration_class": "measured|heuristic|unknown",
  "next_control": "act|seek_evidence|review|stop"
}
```

Он не заменяет acceptance check. При высокой confidence нужно активировать
disconfirming-evidence check, особенно перед необратимым side effect.

### Uncertainty, arousal и exploration/exploitation

Модель Yu–Dayan различает **expected uncertainty** (известная ненадёжность cues) и
**unexpected uncertainty** (неожиданный сдвиг контекста), связывая их с различными
ролями ACh и NE в inference/learning [R5, abstract]. Обзор LC отмечает tonic/phasic
режимы, adaptive gain и влияние arousal, но подчёркивает неоднородность LC-популяций
и сложность их полной характеристики [R7, abstract; R8, abstract].

Обзор dopamine предлагает различать uncertainty о state, value-function parameters и
optimal policy; разные неопределённости по-разному влияют на PFC–BG learning [R6,
abstract/Figs. 1–4]. Human pharmacological study разделяет directed exploration,
связанную с value/information, и более random exploration; авторы прямо отмечают,
что механизмы остаются неполностью поняты [P10, abstract/introduction].

**Инженерная абстракция:** не одна шкала «неуверенности», а минимум:

- `state_uncertainty`: что сейчас происходит;
- `outcome_uncertainty`: насколько outcome шумен даже при стабильной среде;
- `policy_uncertainty`: какое действие оптимально;
- `evidence_freshness`: насколько свежи источники и состояние репозитория;
- `execution_uncertainty`: известен ли результат команды/side effect.

Неожиданный сдвиг повышает verification/replanning intensity и понижает право на
автоматический commit; стабильный повторяемый контекст допускает exploit существующего
плана. Arousal в таком переносе — bounded control state с cost budget, не глобальный
параметр качества модели.

## Primary evidence: нейромодуляция как функции, а не knobs

### Dopamine: value/prediction error и directed information value

Для DA лучше всего поддержана функциональная формулировка: prediction error/value
сигналы меняют обновление policy и salience; более широкие claims о «дофамине как
неопределённости» остаются модельно зависимыми [R6]. Computational PFC–BG модели
показывают, как phasic signal может открывать/закрывать update gate [P1; P9].

**Vanguard mapping (inference):** использовать DA-like слой только как:

- value of information для выбора следующего чтения/проверки;
- prediction error между обещанным и наблюдённым outcome;
- обновление routing preference после принятого результата.

Не обучать policy по одному успешному HTTP-ответу или по сообщению модели; reward
должен быть привязан к внешне проверенному acceptance outcome.

**Риск:** proxy reward начнёт поощрять короткий ответ, зелёный fixture или «успешный»
retry вместо корректного результата. Это inference, не доказательство нейромеханизма.

**Тест:** сравнить fixed routing с evidence-weighted routing на matched задачах;
успех считается только после независимого integration gate. Проверить, не выросли ли
scope violations, false-positive completion и стоимость.

### Noradrenaline/LC: unexpected change, gain, threshold, arousal

В классической adaptive-gain рамке phasic LC связывается с task engagement, а tonic
режим — с disengagement/search, когда utility текущей задачи падает [R7, abstract].
Однако causal evidence не сводится к простой формуле: tonic stimulation в patch-foraging
увеличивала disengagement, но эффект лучше объяснялся ростом decision noise, а не
рациональным систематическим выбором [P11, abstract]. Новое causal исследование на
крысах сообщает, что LC–NE activation повышает decision threshold и сдвигает speed-
accuracy tradeoff, но также оговаривает различие между chemogenetic activation и
системным clonidine [P12, abstract/discussion].

**Vanguard mapping (inference):** `control_intensity` вычисляется из unexpected
uncertainty, ошибки, риска и свежести state:

- normal: один scoped plan, обычные checks;
- elevated: больше evidence, ниже concurrency, обязательный re-read state;
- high: pause before side effect, dedicated snapshot, human gate.

Порог commit должен зависеть от risk/evidence, а не от «высокого NE». Высокий режим
не должен автоматически добавлять random exploration.

**Риск:** неверная оценка uncertainty создаёт oscillation (perpetual replanning),
дистракцию или излишнюю осторожность. Инвертированная U-подобная зависимость arousal
не означает, что существует один оптимальный scalar для всех задач.

**Тест:** на synthetic volatility benchmark подать стабильные задачи, шумные outcomes
и внезапную смену spec. Измерять recovery time, false escalation, decision latency,
accuracy и context/tool cost; отдельно проверять, что high-control режим не делает
неразрешённых действий.

### Acetylcholine: cue detection, attentional selection, expected uncertainty

Yu–Dayan относят ACh к expected uncertainty и cue reliability [R5]. Обзор cholinergic
double duty различает быстрый transient для активации cue-associated task set и более
медленную modulation для удержания context/top-down control [R9, abstract]. В primary
optogenetic study phasic cortical cholinergic signaling причинно влияло на cue-based
choice; ill-timed transients могли порождать false detections [P8, significance/abstract].
Это особенно полезное предупреждение для agent systems: attention signal может улучшать
обнаружение, но также усиливать ложный salience.

**Vanguard mapping (inference):** ACh-like слой — policy для внимания к evidence:

- `cue`: какая часть spec/state/диффа релевантна текущей подзадаче;
- `expected_noise`: известная ненадёжность источника или fixture;
- `orient`: перейти из мониторинга в targeted retrieval;
- `maintain`: удерживать task-set до завершения check.

Практическая форма — deterministic retrieval budget, scoped context windows и
обязательное provenance для найденного факта, а не prompt с «повышенным вниманием».

**Риск:** salience ≠ relevance. Неправильный cue может направить модель на vendor
claim, старый файл или prompt injection; evidence selection обязана проходить
source/identity/path validation.

**Тест:** в benchmark смешать релевантные, устаревшие и adversarial distractors.
Проверить precision/recall evidence retrieval, contamination rate, context bytes,
решение после disconfirming evidence и отсутствие выхода за declared paths.

### Serotonin: adaptive learning rate, patience, inhibition

В primary mouse study Grossman et al. dorsal-raphe serotonin activity отслеживала
expected и unexpected uncertainty; reversible inhibition воспроизводила изменения
learning, предсказанные удалением meta-learning из модели [P9, summary/abstract,
lines 84–103]. Авторы показывают, что expected uncertainty может замедлять learning
при стабильном шуме, а unexpected uncertainty — ускорять learning после смены среды
[P9, lines 92–103]. Другие rodent experiments связывают serotonin activation с
ожиданием delayed reward, но это контекстно и не должно превращаться в «ждать всегда»
[P13, abstract]. Human serotonin literature менее однородна; обзор прямо отмечает
непоследовательность результатов [R10, abstract].

**Vanguard mapping (inference):** 5-HT-like функция — adaptive update rate и patience
policy:

- при stable noise не переучиваться по одному failure;
- при evidence-backed change быстрее пересмотреть stale assumptions;
- при delayed but credible verification не бросать задачу преждевременно;
- при repeated non-progress включить stop/pause, а не бесконечно «терпеть».

Это хорошо сочетается с существующим checkpoint/resume и review-only learning: новые
правила не становятся trusted instruction без человеческого review.

**Риск:** learning-rate controller может закрепить ошибочную гипотезу, если change
detection сработал на случайный шум; patience может стать runaway retry.

**Тест:** volatile/stable bandit-like fixtures и interrupted checks. Сравнить fixed-
rate, volatility-aware и oracle-baseline по adaptation lag, stale-plan rate,
unnecessary retries, recovery и cost. Acceptance: нет ухудшения stable tasks; выигрыш
в volatile tasks должен быть воспроизводим на новых seeds.

## Observation → abstraction → Vanguard mapping → risks → test

Ниже только инженерные гипотезы. `deploy` означает использование уже существующих
детерминированных границ; `pilot` — новую логику, которую сначала нужно измерить.

| Биологическое наблюдение | Абстракция | Mapping в текущий Vanguard | Риски | Проверка |
|---|---|---|---|---|
| PFC удерживает task rules и bias-ит обработку | bounded task-set | planner/`contracts.py` + worker handoff с goal, paths, checks, stop conditions | context lock-in, потеря нового требования | spec-change test; измерить stale-plan rate |
| BG селективно открывают update/action | act / evidence / review / stop gate | перед worker, shell-capable tool, commit и merge; существующие risk/human gates | false reject или опасный false accept | adversarial action matrix; severe side effect должен быть 0 |
| Медial frontal systems регистрируют error и меняют контроль | post-error state machine | `expected_error`, `unexpected_change`, `scope_violation`, `unknown_outcome`; pause/replan/recheck | retry storm, error misclassification | injected failures + interrupted process; recovery и duplicate action |
| Confidence строится из uncertainty/evidence и может bias-ить data | calibrated metacognitive record | evidence-linked confidence, disconfirming check перед high-risk action | overconfidence, confirmation bias | ECE/Brier, change-of-mind, false completion |
| DA-like prediction error обновляет policy после outcome | evidence-backed routing update | learning/memory только после accepted check/merge | proxy gaming, reward hacking | ablation fixed vs learned routing; no learning from raw model text |
| LC/NE переключает engagement, threshold и exploration при change | control intensity / decision threshold | volatility → extra check, lower concurrency, human gate | oscillation, high latency, random drift | stable vs volatile benchmark; latency/cost budget |
| ACh-like transient selects cue and context | targeted retrieval/orienting | scoped evidence retrieval, provenance and distractor filtering | salience hijack, prompt injection | distractor corpus; retrieval precision + provenance |
| 5-HT-like signal changes learning rate/patience with uncertainty | adaptive update rate + bounded waiting | stale-plan detection, checkpoint/resume, bounded retries | endless waiting or premature switching | stable/volatile/interrupted fixtures |
| Cortical computation is event- and timescale-sensitive | explicit event transitions | append-only events, checkpoints, phase changes instead of hidden loop | event flood, incomplete state | replay from event log; no duplicate side effects |

## Приоритет интеграции

### Deploy now (не требует нового «brain module»)

- Сделать `observe → gate → act → verify → update` явным в workflow documentation и
  acceptance evidence.
- Оставить controller владельцем deterministic Git/status/risk/merge механики.
- Для каждого worker сохранять expected action, observed result, check result, scope и
  post-action identity; при неизвестном исходе не повторять side effect автоматически.
- Ввести policy vocabulary `act`, `seek_evidence`, `review`, `pause`, `stop` в задачу,
  но сначала как документированный контракт, не как свободный LLM output.
- Разделять outcome confidence от model confidence и требовать disconfirming evidence
  перед необратимым действием.

### Pilot only (после matched benchmark)

- volatility-aware control intensity для числа проверок, ширины поиска и concurrency;
- evidence-value routing для выбора следующего чтения или проверки;
- calibrated confidence/abstention policy;
- adaptive learning rate для review-only project learning;
- bounded directed exploration в отдельном worktree/fixture.

### Не интегрировать сейчас

- буквальные параметры `dopamine`, `noradrenaline`, `acetylcholine`, `serotonin`;
- свободное самопереписывание trusted skills, contracts или policy;
- random exploration с сетью, push, deploy, commit или внешним сообщением;
- вывод о качестве reasoning только из confidence, latency, token count или зелёного
  fixture;
- «нейронный» executive module, дублирующий controller и его recovery semantics.

## Тестовый протокол для Vanguard

### Baselines и условия

Сравнивать на одном frozen task set и одинаковом бюджете:

1. текущий Vanguard;
2. только explicit gate/error monitor;
3. gate + calibrated confidence;
4. gate + uncertainty-aware control;
5. full pilot;
6. deterministic/oracle baseline там, где он возможен.

Каждую конфигурацию прогнать на стабильных, шумных, volatile, adversarial и
interrupted сценариях; минимум разные seeds и минимум два backend-профиля, если их
поведение измеряется. Fixture/HTTP stub проверяет только harness mechanics, а не
качество LLM.

### Метрики

- accepted-result rate и severe-error/scope-violation rate;
- false completion и необоснованный `act`;
- calibration: Brier score, expected calibration error, selective risk при abstain;
- recovery success, time-to-recovery и число duplicate side effects;
- adaptation lag после реальной смены spec/environment;
- stale-plan rate и post-error replan precision;
- tool calls, context bytes, latency, retries и GPU/API usage;
- human review precision/recall и доля ненужных эскалаций.

### Acceptance gates для пилота

Пороговые числа нужно зафиксировать до запуска на baseline, но минимальные safety gates
необсуждаемы: **0** подтверждённых side-effect/scope violations в тестовом прогоне;
не должно быть ухудшения stable-task acceptance более чем на заранее объявленные 5%;
уверенность не считается улучшенной, если calibration ухудшилась. Для volatile-задач
заранее объявить целевой выигрыш по recovery/adaptation и разрешённую цену в latency,
а затем принимать изменение только при воспроизведении на held-out сценариях.

## Главные ограничения и открытые вопросы

1. Большая часть нейромодуляторных claims зависит от receptor, области, времени,
   вида и задачи; один нейромедиатор не задаёт одну функцию.
2. Животные модели и perceptual tasks не доказывают выигрыш в coding/research agents.
3. Confidence может усиливать confirmation bias; обязательна проверка опровержения.
4. «Arousal» нельзя надёжно измерить в Vanguard одним числом; нужен наблюдаемый proxy
   из volatility, error, risk, freshness и cost.
5. Нельзя считать биологическую аналогию evidence для self-modification. Любое изменение
   trusted policy проходит обычный review, matched test, diff и rollback.
6. Следующий шаг — не кодирование transmitter knobs, а отдельная SDD-спецификация
   для `decision-control policy` с frozen benchmark, owner, telemetry и rollback.

## Источники с классификацией

### Review evidence

- **[R1]** Miller, *The prefrontal cortex and cognitive control*, Nature Reviews Neuroscience (2000), abstract и key points: task rules, online maintenance, bias signals. https://www.nature.com/articles/35036228
- **[R2]** Friedman & Robbins, *The role of prefrontal cortex in cognitive control and executive function*, Neuropsychopharmacology (2022), abstract: unity/diversity of control, working-memory updating и set shifting. https://www.nature.com/articles/s41386-021-01132-0
- **[R3]** Fu et al., *Neurophysiological mechanisms of error monitoring in human and non-human primates*, Nature Reviews Neuroscience (2023), abstract и Figs. 1–6. https://www.nature.com/articles/s41583-022-00670-w
- **[R4]** Fleming, *Towards an integrative neuroscience of metacognition*, Nature Reviews Neuroscience (2026), abstract и Figs. 1–4. https://www.nature.com/articles/s41583-026-01081-x
- **[R5]** Yu & Dayan, *Uncertainty, neuromodulation, and attention*, Neuron (2005), abstract; PMID 15944135. https://pubmed.ncbi.nlm.nih.gov/15944135/
- **[R6]** Gershman & Uchida, *Believing in dopamine*, Nature Reviews Neuroscience (2019), abstract и Figs. 1–4. https://www.nature.com/articles/s41583-019-0220-7
- **[R7]** Aston-Jones & Cohen, *An integrative theory of locus coeruleus-norepinephrine function*, Annual Review of Neuroscience (2005), abstract. https://pubmed.ncbi.nlm.nih.gov/16254995/
- **[R8]** Cervera-Ferri et al., *Locus coeruleus: a new look at the blue spot*, Nature Reviews Neuroscience (2020), abstract. https://www.nature.com/articles/s41583-020-0360-9
- **[R9]** Sarter et al., *Cholinergic double duty: cue detection and attentional control*, Neuron/PMC review (2019), abstract. https://pmc.ncbi.nlm.nih.gov/articles/PMC6609491/
- **[R10]** Homberg, *Serotonin and decision making processes*, Neuroscience & Biobehavioral Reviews (2012), abstract; PMID 21693132. https://pubmed.ncbi.nlm.nih.gov/21693132/
- **[R11]** PFC networks review, PubMed 34408276 (2021), abstract: dynamic flexible PFC network organization. https://pubmed.ncbi.nlm.nih.gov/34408276/
- **[R12]** Fleming & Dolan, *The neural basis of metacognitive ability*, Philosophical Transactions B (2012), abstract; PMID 22492751. https://pubmed.ncbi.nlm.nih.gov/22492751/

### Primary evidence

- **[P1]** Frank, Loughry & O’Reilly, *Interactions between frontal cortex and basal ganglia in working memory: a computational model* (2001), abstract: selective dynamic gate vs robust maintenance; PMID 12467110. https://pubmed.ncbi.nlm.nih.gov/12467110/
- **[P2]** McNab & Klingberg, *Prefrontal cortex and basal ganglia control access to working memory* (2008), abstract; PMID 18066057. https://pubmed.ncbi.nlm.nih.gov/18066057/
- **[P3]** Panichello & Buschman, *Shared mechanisms underlie the control of working memory and attention*, Nature (2021), abstract: dynamic transformation of selected representations. https://www.nature.com/articles/s41586-021-03390-w
- **[P4]** Holroyd & Coles, *The neural basis of human error processing: reinforcement learning, dopamine, and the error-related negativity*, Psychological Review (2002), abstract/introduction; DOI 10.1037/0033-295X.109.4.679. https://doi.org/10.1037/0033-295X.109.4.679
- **[P5]** Narayanan et al., *Common medial frontal mechanisms of adaptive control in humans and rodents*, Nature Neuroscience (2013), abstract. https://www.nature.com/articles/nn.3549
- **[P6]** Rollwage et al., *Confidence drives a neural confirmation bias*, Nature Communications (2020), abstract and Discussion; DOI 10.1038/s41467-020-16278-6. https://www.nature.com/articles/s41467-020-16278-6
- **[P7]** Kepecs et al., *Neural correlates, computation and behavioural impact of decision confidence*, Nature (2008), abstract/Figs. 1–5. https://www.nature.com/articles/nature07200
- **[P8]** Gritton et al., *Cortical cholinergic signaling controls the detection of cues*, PNAS (2016), significance/abstract; PMCID PMC4776505. https://pmc.ncbi.nlm.nih.gov/articles/PMC4776505/
- **[P9]** Grossman et al., *Serotonin neurons modulate learning rate through uncertainty*, Current Biology (2022), summary/abstract and Results; PMCID PMC8825708, lines 84–103 and 127–145. https://pmc.ncbi.nlm.nih.gov/articles/PMC8825708/
- **[P10]** Cremer et al., *Disentangling the roles of dopamine and noradrenaline in the exploration-exploitation tradeoff*, Neuropsychopharmacology (2023), abstract/introduction. https://www.nature.com/articles/s41386-022-01517-9
- **[P11]** Kane et al., *Increased locus coeruleus tonic activity causes disengagement from a patch-foraging task*, primary rodent study (2017), abstract; PMID 28900892. https://pubmed.ncbi.nlm.nih.gov/28900892/
- **[P12]** Xia et al., *Regulation of the decision threshold by the locus coeruleus*, Neuropsychopharmacology (2026), abstract/discussion. https://www.nature.com/articles/s41386-026-02399-x
- **[P13]** Miyazaki et al., *Reward probability and timing uncertainty alter the effect of dorsal raphe serotonin neurons on patience*, Nature Communications (2018), abstract/model. https://www.nature.com/articles/s41467-018-04496-y
- **[P14]** Jang et al., *Acetylcholine demixes heterogeneous dopamine signals for learning and moving*, Nature Neuroscience (2026), abstract. https://www.nature.com/articles/s41593-026-02227-x

### Institutional context

- **[I1] NIH/NCBI/PMC:** primary records and full text for [P1], [P2], [P8] and [P9]; the PMCID/PMID records identify methods, authorship, results and limitations. https://pmc.ncbi.nlm.nih.gov/
- **[I2] Max Planck + Wellcome:** [P6] lists Wellcome Centre for Human Neuroimaging and Max Planck–UCL Centre affiliations; it is primary human MEG evidence, not a vendor claim. https://www.nature.com/articles/s41467-020-16278-6
- **[I3] CNRS Institut des Sciences Cognitives – DANC:** research program explicitly combines decision/action computation, predictions, error processing, confidence and learning; lines 38–54. This supports the relevance of event-level computational framing, not a Vanguard result. https://www.isc.cnrs.fr/equipe/laboratoire-de-decision-daction-et-de-calcul-neuronal/
- **[I4] CNRS NeuroPSI, temporal metacognition:** institutional summary of comparative work on rats/humans monitoring temporal error and confidence; use as context only, with the linked PNAS paper as the evidentiary source. https://neuropsi.cnrs.fr/metacognition-temporelle/

## Evidence boundary

The sources support mechanisms and computational hypotheses in specific biological tasks.
They do **not** show that a brain-inspired controller improves Vanguard, coding agents,
local 9B models or external model routing. That claim remains unverified until the test
protocol above is run with recorded evidence and reviewed by a human.
