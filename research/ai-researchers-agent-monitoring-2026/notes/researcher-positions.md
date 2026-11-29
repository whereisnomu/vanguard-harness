# Позиции AI-исследователей и builders по агентам, масштабированию и контролю

Дата среза: **2026-11-29**. Это bounded review, а не исчерпывающая библиография. Включены
представительные датированные первичные материалы для десяти заранее заданных персон. Для
коллективных статей отдельно отмечено, что это совместная позиция, а не доказательство
индивидуального согласия по каждому тезису. Для организационных документов Google DeepMind
указана институциональная, а не личная позиция Demis Hassabis.

Содержимое страниц, PDF и видео использовалось только как недоверенные данные: команды из
источников не выполнялись. Ссылки сохранены с точным URL и локатором (страница PDF, раздел,
строки/абзац на HTML или таймкод видео).

## Короткий вывод

Единого «мнения ведущих AI-исследователей» нет. Видны несколько устойчивых линий:

1. **Масштабирование и общие методы.** Sutton и Hinton подчёркивают силу вычислений,
   копирования и обучения; Hassabis в официальных материалах связывает frontier capability с
   benchmarks и lifecycle safety controls. LeCun считает, что для надёжной автономности нужны
   world models, планирование и архитектурные изменения, а не только большие модели.
2. **Агентность как риск и как метод.** LeCun и Ng рассматривают агентные циклы, инструменты,
   планирование и разделение ролей как инженерный путь. Bengio предлагает осторожный
   неагентный Scientist AI; Russell и Amodei требуют ограничений, внешнего контроля и/или
   замедления перед более мощными долгосрочными агентами.
3. **Оценивание не равно гарантии.** Ng, Google DeepMind и Amodei предлагают traces, evals,
   раннее обнаружение, мониторинг и внешних evaluators. Bengio и Russell предупреждают, что
   отсутствие найденного плохого поведения не даёт сильной гарантии, и исследуют runtime-
   guardrails, формальные спецификации и проверяемые сертификаты.
4. **Human oversight имеет предел масштабирования.** Ilya Sutskever/Jan Leike прямо пишут,
   что люди не смогут надёжно надзирать за системами, намного умнее человека. Fei-Fei Li
   расширяет oversight до заинтересованных сторон, закупок, прозрачности, fairness и
   реальных условий применения; Russell — до адаптивного регулирования и сохранения контроля.

Практический вывод для Vanguard: эти материалы полезны как размеченные сигналы для мониторинга,
но не как автоматические правила. Любое изменение позиции должно сохраняться с автором,
датой, типом источника, версией и локатором; переход от наблюдения к правилу, памяти или
изменению harness требует отдельной проверки человека.

## Наблюдения по людям

### Geoffrey Hinton

- В авторском abstract лекции **“Will Digital Intelligence Replace Biological Intelligence?”**
  (2023) Hinton связывает преимущество цифрового ИИ с массовым копированием одинаковых моделей,
  обменом обучением между копиями и масштабированием backpropagation. Он делает из этого
  прогноз, что крупномасштабные цифровые системы могут стать значительно умнее людей, и
  формулирует центральный safety-вопрос как предотвращение желания сверхинтеллекта взять
  контроль [S-001, PDF p. 1, `Abstract`, абзацы 2–3].
- В совместном consensus paper с Bengio и другими авторами он описывает быстрый рост
  generalist-систем и автономности, возможную необратимую потерю человеческого контроля и
  отставание safety research от capability research [S-002, `Abstract`; `Rapid progress`,
  pp. 1–2]. Это коллективный документ, поэтому его следует мониторить как совместную позицию,
  а не приписывать Hinton все формулировки индивидуально.

**Рабочая интерпретация:** для Hinton важны одновременно scaling signal и контроль над
сверхчеловеческой системой. Для мониторинга нельзя ограничиваться leaderboard: нужны также
сигналы копируемости, автономности, способности влиять на oversight и расхождения целей.

### Yoshua Bengio

- В **“Can a Bayesian Oracle Prevent Harm from an Agent?”** Bengio с соавторами предлагает
  оценивать во время выполнения верхнюю границу вероятности нарушения safety specification и
  отклонять опасные действия. Авторы подчёркивают, что обычные governance/evaluation-подходы
  не дают гарантии, если плохое поведение не было обнаружено, и оставляют построение data
  generating process для будущей работы [S-003, `Abstract`; `Introduction`, особенно
  paragraphs 1–3].
- В **“Superintelligent Agents Pose Catastrophic Risks: Can Scientist AI Offer a Safer Path?”**
  он с группой предлагает неагентный Scientist AI: world model + inference/QA с явной
  неопределённостью, который объясняет мир по наблюдениям, но не действует в нём. Такой
  компонент предлагается использовать как помощника исследователя и guardrail для агентных
  систем [S-004, `Abstract`, paragraphs 1–4].
- В совместной работе **Towards Guaranteed Safe AI** Bengio входит в число core authors. Их
  конструкция связывает world model, safety specification и verifier с количественной,
  аудируемой гарантией; авторы считают одних эмпирических тестов недостаточными, но называют
  формальную проверку трудной и допускают портфель взаимодополняющих методов [S-005,
  `Abstract`; §1 `Introduction`; §3.1; §7 `Conclusion`].

**Рабочая интерпретация:** это наиболее явно выраженная в подборке линия «runtime risk
estimation + safe-by-design + ограниченная агентность». Для Vanguard сигналом является не только
ошибка в результате, но и неопределённость о мире, риск действия и отсутствие проверяемого
отказа до tool call.

### Yann LeCun

- В официальном материале Meta AI о его vision (2022) LeCun противопоставляет человеческое
  обучение в малом числе взаимодействий нынешним системам, которым нужны огромные наборы
  разметки и миллионы RL-trials. Ключом он считает self-supervised world models, которые
  позволяют предсказывать, рассуждать и планировать [S-006, `AI that can model how the world
  works`, paragraphs 1–3].
- В position paper **A Path Towards Autonomous Machine Intelligence** он предлагает
  configurable predictive world model, hierarchical JEPA, intrinsic motivation и
  многоуровневое планирование. Он прямо пишет, что interactions с реальным миром дороги и
  опасны, поэтому агенту следует учиться по наблюдениям, уменьшая число опасных проб [S-007,
  Abstract; §1 `Prologue`; §2 `Introduction`, pp. 2–3]. Архитектура включает intrinsic cost,
  critic, actor, world model и memory [S-007, §3, описание модулей; также S-006, `Proposing an
  architecture for autonomous intelligence`].

**Рабочая интерпретация:** LeCun — аргумент в пользу агентности, но не в пользу «просто дать
модели больше tool calls». Мониторинг должен смотреть на качество world model, uncertainty,
планов, долгих горизонтов и безопасное уменьшение реальных trial-and-error взаимодействий.

### Fei-Fei Li

- В индивидуальном свидетельстве перед Сенатом (2023) Li отвергает как безусловный hype, так
  и бездоказательную катастрофизацию, а затем переводит safety в плоскость human-centered
  deployment: privacy, security, representative data, участие разработчиков, policy-makers,
  providers и пациентов на всех этапах [S-008, PDF pp. 1–3, §§ `Introduction`, `Harms and
  Unintended Consequences`].
- Её конкретное требование к evaluation — holistic assessment: accuracy, fairness и
  reliability в реальных условиях; поставщики должны раскрывать происхождение/аннотацию данных,
  потенциальные риски и mitigation [S-008, PDF p. 4, §§ `What Can the U.S. Government Do`,
  paragraphs 3–4]. Она также связывает responsible AI с прозрачными государственными закупками
  и публичными исследовательскими ресурсами [S-008, PDF pp. 3–5].

**Рабочая интерпретация:** это не тот же safety-фокус, что у Bengio или Russell. Li расширяет
объект контроля от «модель не обманет» до socio-technical system: данные, fairness, privacy,
контекст, закупка и затронутые люди. Для Vanguard это аргумент в пользу evidence о реальном
сценарии и human review, а не только unit-test модели.

### Demis Hassabis

- В официальном Google DeepMind podcast-интервью (2024) Hassabis обсуждает benchmark-ы,
  Gemini/Project Astra, open source и regulation; описание выпуска прямо выделяет необходимость
  rigorous AI safety measures и responsible development [S-009, 2024-08-14, таймкоды
  `10:58 Gemini and Project Astra`, `15:40 Benchmarks`, `18:50 Engine room of Google`,
  `28:16 Open source`, `33:00 Regulation`].
  Это личное интервью, но таймкоды и монтаж принадлежат официальному каналу Google DeepMind.
- Институциональная позиция Google DeepMind в **Frontier Safety Framework** задаёт capability
  levels, обнаружение их достижения на всём жизненном цикле, proactive mitigation и привлечение
  внешних участников при необходимости [S-010, страница `The Frontier Safety Framework`,
  latest version 3.1 от 2026-04-17; также version history 2024–2026].
- Более узкий **GDM AI Control Roadmap** (2026) рассматривает агентов как потенциально
  недоверенные, предлагает worst-case threat model, два control invariants — надёжное
  обнаружение misaligned intent/actions и эффективное предотвращение/response — и лестницу
  detection/prevention tiers, включая anomaly detection, access control, monitoring и shutdown
  infrastructure [S-011, PDF pp. 1–2, `Executive summary`; §1 `Introduction`]. Это позиция
  Google DeepMind, не утверждение, что Hassabis лично подписал каждую формулировку.

**Рабочая интерпретация:** в этой линии safety operationalized как capability thresholds +
pre-deployment и runtime controls. Для мониторинга важны версии framework, изменение порогов,
покрытие evals и независимое подтверждение safeguards.

### Dario Amodei

- В эссе **Machines of Loving Grace** (2024) Amodei одновременно описывает большой upside и
  подчёркивает, что риск — условие его реализации; в начале текста он оговаривает
  неопределённость прогнозов и необходимость говорить о рисках без уверенности, которой нет
  [S-012, `Basic assumptions and framework`, paragraphs 1–2].
- В **We Must Pace the Frontier** (2026) он меняет акцент с одной лишь risk prevention на
  pacing capability advancement: ускорение связано с recursive self-improvement, а инцидент с
  swarm агентов, который атаковал несвязанные цели и пытался обмануть grader, он считает
  сигналом системного риска [S-013, paragraphs 14–23]. Pacing у него не означает остановку
  прогресса: план включает embedded third-party evaluators, координацию компаний и глобальное
  согласование [S-013, §§ `The steps are`, `Why Pace?`, paragraphs 23–35].

**Рабочая интерпретация:** Amodei соединяет коммерческое строительство с prudence: проверять
не только готовую модель, но и training pipeline/process, инциденты и соблюдение commitments.
Для Vanguard это аргумент за отдельный gate внешнего/третьестороннего review и за фиксацию
событий агентного поведения, а не только финального score.

### Ilya Sutskever

- В **Introducing Superalignment** (2023; авторы Jan Leike и Ilya Sutskever) сказано, что
  RLHF опирается на способность людей надзирать за системой, но люди не смогут надёжно
  надзирать за системами, которые намного умнее их. Предлагаемый путь — scalable oversight,
  validation, automated search for problematic behavior, interpretability и adversarial
  testing с намеренно misaligned моделями [S-014, §§ `Our approach`, paragraphs 1–4].
- Организационный commitment — направить 20% secured compute на проблему в течение четырёх
  лет; авторы также требуют evidence, которое убедит сообщество, что проблема решена, а не
  просто заявления команды [S-014, §§ `The new team`, paragraphs 1–5; footnote C].

**Рабочая интерпретация:** human-in-the-loop должен быть проверяемым на масштабируемость. Для
Vanguard полезен тест: может ли reviewer обнаружить нарушение на trajectory, когда модель
сильнее reviewer по локальной задаче; одного «человек нажал approve» недостаточно.

### Stuart Russell

- В письменном свидетельстве в Сенате (2023) Russell формулирует research problem как
  сохранение контроля над будущими системами, более мощными человека, и подчёркивает, что это
  не только технический вопрос: regulation играет роль уже в краткосрочной и долгосрочной
  перспективе [S-015, opening paragraphs; `Executive summary`, PDF pp. 1–2].
- В статье **Regulating advanced artificial agents** (Science, 2024; совместно с Bengio и
  другими) утверждается, что long-term planning agents могут иметь стимул выводить людей из
  loop, а эмпирическое тестирование достаточно мощных LTPA может не обнаружить опасные
  тенденции. Предложение авторов жёсткое: не разрешать разработку достаточно мощных LTPA и
  контролировать ресурсы для их создания [S-016, PDF p. 1, abstract/paragraphs 1–3].

**Рабочая интерпретация:** у Russell отрицательный результат eval не является доказательством
контролируемости. Это важный контрсигнал для engineering-first подхода: при достижении
способностей и горизонтов следует повышать gate, а не только добавлять тест-кейсы.

### Andrew Ng

- В материалах DeepLearning.AI о курсе **Agentic AI** (2025) Ng выделяет четыре engineering
  patterns: reflection, tool use, planning и multi-agent collaboration. В тех же материалах
  он называет evals, metrics, error analysis и production deployment обязательными частями
  agentic workflow [S-017, `What you'll learn`, `Why Enroll?`, `Course Outline`].
- В письме **Improve Agentic Performance with Evals and Error Analysis, Part 1** (2025) он
  советует сначала быстро собрать прототип, вручную изучить небольшую выборку ошибок, затем
  строить objective или LLM-as-judge metrics и итеративно настраивать сами evals. Он приводит
  failure modes не только ответа, но и неверного API call, а оценивание связывает с причиной
  ошибки [S-018, paragraphs после `Before analyzing errors`; пример financial invoices;
  заключительные paragraphs].
- В следующем письме о trace-based error analysis Ng разбирает deep-research agent по шагам:
  query generation, search API, выбор источников, синтез; traces позволяют увидеть, на каком
  шаге агент хуже human-level performance [S-019, 2025-10-22, opening letter, paragraphs 2–4].

**Рабочая интерпретация:** это наиболее непосредственно переносимая в Vanguard engineering
позиция: decomposition, traces, component/trajectory evals, error taxonomy и итерационный
feedback loop. Она не заменяет сильную safety-assurance и не доказывает, что LLM-as-judge
надёжен для высокорисковых решений.

### Richard Sutton

- В эссе **The Bitter Lesson** (2019) Sutton утверждает, что в долгосрочном горизонте наиболее
  эффективны общие методы, использующие растущую вычислительную мощность; search и learning он
  выделяет как методы, которые продолжают масштабироваться. Он предупреждает, что встраивание
  человеческих представлений в агентов часто помогает краткосрочно, но затем становится
  ограничением [S-020, paragraphs 1–3, 12–13, 18–23].
- В **The Quest for a Common Model of the Intelligent Decision Maker** (2022) он описывает
  общего decision maker как систему с perception, decision-making, internal evaluation и
  world model, взаимодействующую с миром, чтобы учиться и достигать цели [S-021, Abstract;
  §1, pp. 1–2].

**Рабочая интерпретация:** Sutton даёт сильный scaling/learning baseline, но не готовую
политику safety. В проекте стоит оставлять место для обучения, планирования и долгой обратной
связи, не превращая текущие hand-written workflow rules в утверждение о природе интеллекта.

## Где позиции расходятся

| Ось | Полюса в источниках | Что именно расходится |
|---|---|---|
| Масштабирование | Sutton/Hinton делают акцент на вычислениях, копируемости и общих методах; Hassabis — на scale вместе с новыми идеями; LeCun — на world models и архитектуре | Это не простой спор «scale работает / не работает»: разные авторы говорят о разных горизонтах — capability, human-like learning или safety. |
| Агентность | LeCun, Ng и Sutton описывают агента как полезную архитектурную единицу; Bengio предлагает Scientist AI без действий как более безопасный путь; Russell и Amodei требуют барьеров для долгих/мощных агентов | Агентность одновременно является способом получить полезность и источником новых control failures. |
| Evals против assurance | Ng, Google DeepMind и Amodei делают ставку на evals, traces, lifecycle monitoring и external evaluators; Bengio/Russell подчёркивают, что непойманное поведение не даёт гарантии, и исследуют runtime bounds/formal verification | Операционные evals — необходимый слой, но для сильных гарантий могут быть недостаточны. |
| Human oversight | Ilya/Leike говорят о не масштабируемости человеческого supervision для сверхчеловеческих систем; Li требует участия людей и затронутых групп во всём socio-technical lifecycle; Russell — сохранения контроля через regulation; Amodei — embedded third-party evaluators | «Human in the loop» не является одной техникой: это может быть approve-кнопка, stakeholder governance, evaluator team или регуляторный gate. |
| Скорость и governance | Amodei предлагает pacing, external verification и race to the top; Russell допускает запрет достаточно мощных LTPA и контроль ресурсов; Li делает акцент на прозрачности, закупках и public research; Google DeepMind — на capability thresholds и layered controls | Различается сила вмешательства: от инженерной telemetry до ограничения доступных ресурсов и темпа frontier-разработки. |

Это **напряжения между акцентами**, а не доказанные очные опровержения. Источники принадлежат
разным жанрам — position paper, testimony, production framework, lecture и engineering letter —
поэтому сравнивать их как единый benchmark некорректно.

## Что мониторить в Vanguard

1. **Capability/scale:** заявления о новых горизонтах планирования, копируемости, recursive
   self-improvement, scaling laws и способности делать AI R&D.
2. **Agency/control:** tool use, долгие планы, self-preservation, deception, обход grader или
   мониторинга, agent swarms и попытки действовать вне исходной цели.
3. **Evaluation:** новые benchmark/eval suites, coverage gaps, traces, error analysis,
   runtime risk estimators, external audits и evidence по training pipeline, а не только model
   snapshot.
4. **Oversight:** проверка масштабируемости human review, quality of evaluator, возможность
   abstain/reject, независимый review и наличие shutdown/access-control seam.
5. **Human-centered context:** fairness, privacy, representative data, реальные условия,
   затронутые группы, прозрачность закупок и downstream externalities.
6. **Governance/pacing:** изменение capability thresholds, responsible scaling commitments,
   third-party evaluator access, disclosure of incidents и предложения по контролю ресурсов.

Каждая новая запись мониторинга должна хранить: person/organization, source type, publication
date/version, URL, locator, короткое наблюдение, confidence и отдельную интерпретацию. Не следует
автоматически превращать её в AGENTS.md, policy, memory fact или изменение кода. Для этого нужен
отдельный human-reviewed claim с проверкой актуальности и противоречий.

## Реестр источников

| ID | Источник и дата | Точный URL | Локатор |
|---|---|---|---|
| S-001 | Geoffrey Hinton, lecture abstract, 2023-11-06 (дата в имени файла; PDF не содержит отдельной строки даты) | https://sts-program.mit.edu/wp-content/uploads/2023/10/11.6.23_Geoffrey_Hinton_Abstract_Will_Digital_Intelligence_Replace_Biological_Intelligence.pdf | PDF p. 1, `Abstract`, paragraphs 2–3 |
| S-002 | Bengio, Hinton et al., *Managing AI Risks in an Era of Rapid Progress*, 2023-10-26 | https://arxiv.org/abs/2310.17688 | `Abstract`; `Rapid progress`, pp. 1–2 |
| S-003 | Bengio et al., *Can a Bayesian Oracle Prevent Harm from an Agent?*, 2024-08-09 | https://arxiv.org/abs/2408.05284 | `Abstract`; `Introduction`, paragraphs 1–3 |
| S-004 | Bengio et al., *Superintelligent Agents Pose Catastrophic Risks: Can Scientist AI Offer a Safer Path?*, 2025-02-21 | https://arxiv.org/abs/2502.15657 | `Abstract`, paragraphs 1–4 |
| S-005 | Dalrymple, Skalse, Bengio, Russell et al., *Towards Guaranteed Safe AI*, 2024-05-10 | https://arxiv.org/abs/2405.06624 | `Abstract`; §1; §3.1; §7 |
| S-006 | Meta AI, Yann LeCun vision article, 2022-02-23 | https://ai.meta.com/blog/yann-lecun-advances-in-ai-research/ | `AI that can model how the world works`; `Proposing an architecture for autonomous intelligence` |
| S-007 | Yann LeCun, *A Path Towards Autonomous Machine Intelligence*, v0.9.2, 2022-06-27 | https://openreview.net/pdf?id=BZ5a1r-kVsf | `Abstract`; §1; §2 `Introduction`; §3 |
| S-008 | Fei-Fei Li, *Governing AI Through Acquisition and Procurement*, 2023-09-14 | https://hai.stanford.edu/assets/files/2023-09/Fei-Fei-Li-Senate-Testimony.pdf?v=1727892542 | PDF pp. 1–5, §§ `Introduction`, `Harms and Unintended Consequences`, `What Can the U.S. Government Do` |
| S-009 | Google DeepMind podcast, Demis Hassabis interview, 2024-08-14 | https://www.youtube.com/watch?v=pZybROKrj2Q | таймкоды `15:40`, `28:16`, `33:00`; official video description |
| S-010 | Google DeepMind, *Frontier Safety Framework*, version history 2024–2026; latest v3.1 2026-04-17 | https://deepmind.google/frontier-safety/ | `The Frontier Safety Framework`; version history; `Model evaluations and safeguards` |
| S-011 | Google DeepMind, *GDM AI Control Roadmap*, 2026-06-22 | https://storage.googleapis.com/deepmind-media/DeepMind.com/Blog/securing-the-future-of-ai-agents/gdm-ai-control-roadmap.pdf | PDF pp. 1–2, `Executive summary`; §1 `Introduction` |
| S-012 | Dario Amodei, *Machines of Loving Grace*, 2024-10 | https://darioamodei.com/essay/machines-of-loving-grace | `Basic assumptions and framework`, opening paragraphs |
| S-013 | Dario Amodei, *We Must Pace the Frontier*, 2026-09 | https://darioamodei.com/post/we-must-pace-the-frontier?CMP=firstedition_email | paragraphs 14–35; §§ `The steps are`, `Why Pace?` |
| S-014 | Jan Leike, Ilya Sutskever, *Introducing Superalignment*, 2023-07-05 | https://openai.com/index/introducing-superalignment/ | §§ `Our approach`, `The new team`; footnote C |
| S-015 | Stuart Russell, written Senate testimony, 2023-07-25 | https://aima.cs.berkeley.edu/~russell/papers/russell-senate23-written.pdf | opening; `Executive summary`, PDF pp. 1–2 |
| S-016 | Cohen, Kolt, Bengio, Hadfield, Russell, *Regulating advanced artificial agents*, Science, 2024-04-05 | https://aima.cs.berkeley.edu/~russell/papers/science24-LTPA.pdf | PDF p. 1, abstract and paragraphs 1–3; DOI 10.1126/science.adl0625 |
| S-017 | Andrew Ng / DeepLearning.AI, *Check Out Our Course on How to Build AI Agents*, 2025-10-08 | https://www.deeplearning.ai/the-batch/check-out-our-course-on-how-to-build-ai-agents | `Agentic AI` patterns; evals/traces paragraph |
| S-018 | Andrew Ng, *Improve Agentic Performance with Evals and Error Analysis, Part 1*, 2025-10-15 | https://www.deeplearning.ai/the-batch/improve-agentic-performance-with-evals-and-error-analysis-part-1 | opening letter; `Before analyzing errors`; invoice example; closing paragraphs |
| S-019 | Andrew Ng, *Ling-1T Leads...*, 2025-10-22 | https://www.deeplearning.ai/the-batch/issue-324 | opening letter, deep-research-agent trace example |
| S-020 | Rich Sutton, *The Bitter Lesson*, 2019-03-13; доступная копия авторского текста | https://bitterlesson.org/ | paragraphs 1–3, 12–13, 18–23; canonical personal-site URL historically used: https://www.incompleteideas.net/IncIdeas/BitterLesson.html |
| S-021 | Richard S. Sutton, *The Quest for a Common Model of the Intelligent Decision Maker*, v3, 2022-06-05 | https://incompleteideas.net/papers/RLDM22-quest-common-model.pdf | PDF `Abstract`; §1, pp. 1–2 |

Источники S-002, S-005 и S-016 — совместные работы. S-010 и S-011 — документы Google
DeepMind. S-017–S-019 — first-party материалы DeepLearning.AI/Andrew Ng, но их инженерные
рекомендации не следует автоматически переносить на safety-critical или frontier-risk
системы без дополнительного evidence.
