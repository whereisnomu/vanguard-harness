# Формализация запросов Vanguard

- [Схема и интерактивный пример](architecture.html)
- [Формализатор для диалога](formalizer.md)
- [Наблюдения по маршрутам](notes/routes.md)
- [Метод проверки](notes/verification.md)
- [Выводы и ограничения](synthesis.md)

Как формализовать требования до планирования и устранить разрывы между входами Vanguard?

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
