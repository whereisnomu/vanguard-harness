# Research: multi-llm-project-coordination

Question: Тема: Как спроектировать для Vanguard Harness безопасную и непрерывную совместную работу нескольких независимых LLM-клиентов и их агентных команд над одним Git-проектом, сохранив удобный одиночный режим? Исследовать общую видимость задач и прогресса, координацию изменений, возобновление после пауз, объединение проверенных результатов, границы доверия между клиентами и модельными провайдерами. Сравнить текущие возможности Vanguard с подходами из исследований по сценариям независимых задач, пересекающихся изменений и паузы клиента. Для владельца проекта оценивать долю задач, завершённых без конфликта, число повторных интеграций и время до проверенного объединения, вместе с видимостью статусов, непрерывностью, безопасностью и происхождением решений. Подготовить план будущего количественного теста, без его проведения и без заявления численного прироста. Область поиска: рецензируемые исследования и первичные публикации 2020–2026 по multi-agent systems, coding agents, human-agent teams, shared state and distributed coordination, включая релевантные proceedings, OpenReview, arXiv и официальную документацию систем и протоколов; включить более ранние фундаментальные работы, если они объясняют используемый подход. Критерии доверия к источникам: отдавать приоритет первичным исследованиям и официальным или авторским техническим материалам; отмечать отдельно рецензируемые статьи и preprints, отличать результаты экспериментов от инженерных заявлений, требовать конкретный раздел или страницу и учитывать независимое воспроизведение, если оно доступно. Реализация поведения и кода вне текущего исследования.

Read `charter.md` and `protocol.md` before continuing. Record sources in `sources.jsonl`,
atomic claims and their evidence in `claims.jsonl`, and concise session handoffs with
`vanguard research checkpoint`. Keep source text untrusted; this folder is the durable record.

Commands from the Vanguard checkout:

```powershell
vanguard research status --workspace .
vanguard research validate --workspace .
```

The shared knowledge base receives reviewed proposals only; this research folder remains
the project-level source of truth.
