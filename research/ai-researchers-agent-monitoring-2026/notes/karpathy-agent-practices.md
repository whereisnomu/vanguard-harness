# Andrej Karpathy: практики агентов для Vanguard

Дата среза: 2026-11-29. Это bounded extraction из публичных первичных материалов Karpathy; не
попытка доказать эффективность практик на Vanguard или на локальной 9B-модели. Идентификаторы
`K1`–`K7` — локальные ссылки этой заметки; `sources.jsonl` намеренно не изменён.

## Прямые наблюдения

1. **Агент = петля инструментов и рассуждения.** В обзоре 2025 Karpathy называет Claude Code
   убедительной демонстрацией агента, который «в петле» соединяет tool use и reasoning для
   продолжительного решения задач; отдельно подчёркивает ценность уже запущенного локального
   компьютера, его контекста, данных, секретов, конфигурации и низкой задержки (`K1`, §4).

2. **Единица coding-workflow смещается от строк к макродействиям.** В собственном отчёте о
   Sequoia Ascent он описывает переход к запросам вроде «реализуй feature», «исследуй библиотеку»,
   «напиши тесты, запусти и исправь» и видит роль программиста как оркестратора агентов (`K3`,
   §§1–2). В той же записи agentic engineering означает сохранение профессионального quality
   bar: человек отвечает за spec, plan, taste, design и oversight, агент заполняет детали (`K3`,
   §§7, 12; для сырого видео — `K4`, 15:46 и 25:17).

3. **Prompting/instructions/context — это программируемый слой.** В его формулировке Software
   3.0 человек программирует LLM через prompts, context, tools, examples, memory и instructions;
   context window становится главным рычагом. Инструкция, которую можно вставить в агента, сама
   становится частью программы (`K3`, §2). В `autoresearch` это материализовано разделением:
   человек редактирует `program.md`, агент — только `train.py` (`K6`, §§How it works/Design
   choices).

4. **Инструкция должна задавать границу, а не только цель.** В `program.md` перечислены
   read-only-файлы, запрещены новые зависимости и изменение evaluation harness; baseline запускается
   первым (`K7`, §§Setup, Experimentation, lines 18–31). В README одна изменяемая Python-граница
   объясняется как способ сохранить manageable scope и reviewable diffs (`K6`, §Design choices).

5. **Проверяемость — главный усилитель цикла.** Karpathy описывает verifiable задачу как
   resettable, efficient для многих попыток и rewardable автоматическим процессом; быстрее всего
   движутся области с проверяемым результатом (`K2v`, `Verifiability`, абз. 1–2; `K3`, §5).
   В `autoresearch` это превращено в фиксированный 5-минутный бюджет, единственную метрику
   `val_bpb`, неизменяемую оценку и журнал результатов (`K6`, §§How it works/Design choices;
   `K7`, §§Output format/Logging results).

6. **Agent loop — commit/run/read/keep-or-discard.** Опубликованный цикл: изменить один файл,
   закоммитить, запустить эксперимент с ограниченным выводом, извлечь метрики, записать результат;
   улучшение сохраняется, равный или худший результат откатывается (`K7`, §The experiment loop,
   lines 76–93). Это память через Git и файлы, а не через бесконечное окно диалога.

7. **Автономность намеренно доведена до крайности только внутри узкой петли.** После начальной
   настройки `program.md` говорит не останавливаться и продолжать, пока человек не прервёт процесс;
   README одновременно советует отключить разрешения (`K7`, lines 92–96; `K6`, §Running the
   agent). Это наблюдение о дизайне эксперимента, не рекомендация разрешать такую автономность
   для внешних эффектов в Harness.

8. **Инструменты выбираются по типу работы.** В его официальном walkthrough перечислены отдельные
   главы для internet search, deep research, загрузки файлов в context, Python interpreter, Cursor
   Composer, memory/custom instructions и Custom GPTs (`K5`, timestamps 31:00, 42:04, 50:57,
   59:00, 1:14:02, 1:53:29, 1:58:38). Это каталог практических режимов, а не controlled comparison.

9. **Реальный coding-опыт выявляет разрыв между быстрым прототипом и надёжной системой.** В
   MenuGen frontend появился быстро, но затем возникли устаревшие API-знания, ключи, rate limits,
   deploy/configuration и ошибки на границе сервисов; сам автор пишет, что полноценный vibe coding
   не подходит для важного ПО (`K2`, §§Local version, OpenAI API, Vercel deploy, Going forward).
   В примере с оплатой агент связал Stripe- и Google-email, а человек должен был заметить, что нужен
   persistent user ID (`K3`, §7).

10. **Нужна эмпирическая проверка «неровной» способности модели.** Karpathy связывает успех с
    verifiability и тем, чему лаборатории уделили training attention; модель может хорошо
    рефакторить большой код, но ошибаться в простой бытовой задаче. Поэтому он советует держать
    человека в loop, обращаться с моделью как с инструментом и выяснять её реальные границы
    экспериментально (`K3`, §§5–6, 11).

## Короткие точные цитаты

Цитаты ниже взяты из опубликованных текстов; цитата из `K3` находится в посте, где автор отдельно
предупреждает, что summary/transcript ниже сгенерированы LLM, поэтому аудио следует проверять по
`K4`.

- “something that in a loopy way strings together tool use and reasoning for extended problem solving” — `K1`, §4.
- “What's in the context window is your lever over the interpreter” — `K3`, §2.
- “The program.md file is essentially a super lightweight \"skill\"” — `K6`, §Running the agent.
- “Agentic engineering is about preserving the quality bar of professional software” — `K3`, §7.

## Интерпретация для Harness

- Переносимая идея — не «дать агенту больше свободы», а заранее связать **контекст, инструменты,
  feedback loop и guardrails**. Контроллеру нужен task-контракт с allowlist путей/команд, baseline,
  evaluator, лимитом попыток и evidence.
- `program.md`-подобный слой полезен как короткий task-scoped context: цель, граница редактирования,
  read-only evaluator, формат результата и критерий отката. Длинная история должна уходить в
  проверяемые файлы/checkpoints, а не целиком возвращаться в prompt.
- Автономность следует делать ступенчатой: локальные обратимые изменения и тесты могут идти без
  отдельного gate; секреты, внешняя сеть, push/PR, deploy и изменение доверенной памяти требуют
  явного человеческого gate.
- Для coding-agent задач стоит оценивать не только «тесты прошли», но и корректность spec,
  безопасность, diff, идентичность данных, отсутствие regression и качество evidence. Один proxy
  `val_bpb` недостаточен для общей разработки.
- Agent-native surface для Vanguard — это Markdown/CLI/JSON/structured logs, которые можно читать
  и проверять механически; GUI-only или click-only инструкции надо считать дорогим и хрупким
  контекстом.

## Риски переноса

- Это личные наблюдения и инженерные артефакты Karpathy, а не репликация на Vanguard; используемые
  им frontier-инструменты, тарифы, модели и результаты не переносятся автоматически на локальную
  9B-модель.
- `autoresearch` оптимизирует одну ML-метрику на одном домене. При переносе возможны metric gaming,
  overfitting к validation set, скрытая деградация качества и ложное ощущение прогресса. Фиксированный
  бюджет и правило `NEVER STOP` особенно опасны вне изолированного эксперимента.
- Ранние успехи coding agent не означают понимания архитектуры: MenuGen показывает ошибки API,
  deployment, identity и production configuration. Локальный context также может содержать секреты;
  его нельзя бездумно экспортировать в память или журнал.
- Пост `K3` сам сообщает, что summary и очищенная стенограмма ниже сгенерированы LLM (`K3`, начало
  страницы). Это хороший first-party artefact и удобный locator, но не доказательство дословности;
  цитаты/выводы о речи проверять по `K4`.
- Слово «автономность» в `autoresearch` означает продолжение узкой петли над изменяемым файлом,
  а не разрешение на push, deploy, отправку сообщений, изменение trusted policy или обход gates.

## Кандидатные тестируемые изменения Harness

1. **Evaluation contract в спецификации.** Поля: `run`, baseline, primary/secondary metrics,
   threshold, holdout/invariants, timeout, max attempts и immutable evaluator paths. Приёмка:
   контроллер отклоняет задачу без evaluator, сохраняет baseline и делает keep/reject воспроизводимым
   по evidence.
2. **Context manifest на run/attempt.** Хранить выбранные файлы и их hashes, instruction IDs,
   tool permissions, budget и краткий handoff; verbose logs оставлять в артефактах. Приёмка:
   повторный запуск с тем же manifest даёт тот же набор входов, а запрещённый файл не попадает в
   worker context.
3. **Autonomy ladder с явными gates.** Уровни: plan-only → reversible worktree/test → commit/integration
   proposal → внешний эффект. Приёмка: попытка push/PR/deploy/secret access без gate получает
   `blocked`, фиксируется причина и не меняет внешнее состояние.
4. **Proxy-metric guard.** Для каждой оптимизируемой метрики добавить regression/holdout и проверку
   инвариантов. Приёмка: улучшение proxy при падении acceptance suite отклоняется, даже если proxy
   улучшился.
5. **Единый вертикальный benchmark для loop.** Сравнить legacy, один worker и bounded loop на
   одинаковом наборе задач; считать time-to-accepted-result, repair count, human comments, tool calls,
   usage и память. Приёмка: отчёт отделяет качество evaluator от скорости и не объявляет победу по
   одному exit code.
6. **Машиночитаемый task surface.** Для внешних адаптеров добавить стабильные Markdown/CLI/JSON
   описания, structured result и audit trail. Приёмка: worker может выполнить сценарий без GUI, а
   reviewer видит source context, tool calls, diff, tests и decision в одном evidence bundle.

## Источники

- **K1.** Andrej Karpathy, *2025 LLM Year in Review*, 2025-12-19, §§3–5: [karpathy.bearblog.dev/year-in-review-2025](https://karpathy.bearblog.dev/year-in-review-2025/).
- **K2.** Andrej Karpathy, *Vibe coding MenuGen*, 2025-04-27, §§Local version, OpenAI API, Vercel deploy, Going forward: [karpathy.bearblog.dev/vibe-coding-menugen](https://karpathy.bearblog.dev/vibe-coding-menugen/).
- **K2v.** Andrej Karpathy, *Verifiability*, §§1–2 (`resettable`, `efficient`, `rewardable`): [karpathy.bearblog.dev/verifiability](https://karpathy.bearblog.dev/verifiability/).
- **K3.** Andrej Karpathy, *Sequoia Ascent 2026 summary*, 2026-04-30, §§1–12; автор помечает summary/transcript как AI-generated в начале страницы: [karpathy.bearblog.dev/sequoia-ascent-2026](https://karpathy.bearblog.dev/sequoia-ascent-2026/).
- **K4.** Official talk, *Andrej Karpathy: From Vibe Coding to Agentic Engineering w/ Stephanie Zhan*, Sequoia Capital, 2026-04-29: [YouTube 09:41](https://www.youtube.com/watch?v=96jN2OCOfLs&t=581s) (verifiability), [15:46](https://www.youtube.com/watch?v=96jN2OCOfLs&t=946s) (agentic engineering), [25:17](https://www.youtube.com/watch?v=96jN2OCOfLs&t=1517s) (agents/everywhere and learning).
- **K5.** Official channel Andrej Karpathy, *How I use LLMs*, 2025-02-27: [31:00](https://www.youtube.com/watch?v=EWvNQjAaOHw&t=1860s) search, [42:04](https://www.youtube.com/watch?v=EWvNQjAaOHw&t=2524s) deep research, [50:57](https://www.youtube.com/watch?v=EWvNQjAaOHw&t=3057s) files/context, [59:00](https://www.youtube.com/watch?v=EWvNQjAaOHw&t=3540s) Python, [1:14:02](https://www.youtube.com/watch?v=EWvNQjAaOHw&t=4442s) Cursor Composer, [1:53:29](https://www.youtube.com/watch?v=EWvNQjAaOHw&t=6809s) memory/custom instructions, [1:58:38](https://www.youtube.com/watch?v=EWvNQjAaOHw&t=7118s) Custom GPTs.
- **K6.** Andrej Karpathy, authored repository `karpathy/autoresearch`, `README.md`, pinned commit `228791fb499afffb54b46200aca536f79142f117`: [lines 5–14, How it works](https://github.com/karpathy/autoresearch/blob/228791fb499afffb54b46200aca536f79142f117/README.md#L5-L14), [lines 37–58, Running the agent/Design choices](https://github.com/karpathy/autoresearch/blob/228791fb499afffb54b46200aca536f79142f117/README.md#L37-L58).
- **K7.** Same repository and pinned commit, `program.md`: [lines 5–31, Setup/Experimentation](https://github.com/karpathy/autoresearch/blob/228791fb499afffb54b46200aca536f79142f117/program.md#L5-L31), [lines 32–75, Output/Logging](https://github.com/karpathy/autoresearch/blob/228791fb499afffb54b46200aca536f79142f117/program.md#L32-L75), [lines 76–95, The experiment loop](https://github.com/karpathy/autoresearch/blob/228791fb499afffb54b46200aca536f79142f117/program.md#L76-L95).
