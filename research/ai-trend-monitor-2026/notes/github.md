# GitHub и агрегаторы

Проверено 2026-12-27. Ссылки ниже ведут к первичным страницам соответствующих проектов; проверка документации не подтверждает безотказную работу сервисов.

- [GitHub Trending](https://github.com/trending) — публичный список; полезен для обнаружения новых репозиториев. Для регулярного наблюдения лучше дополнять его GitHub Search и снимками метрик. [GitHub REST Search](https://docs.github.com/en/rest/search/search), разделы About search, Rate limit, Search repositories: максимум 1000 результатов на запрос, до 10 запросов/мин без авторизации и 30 с авторизацией для большинства search endpoints; сортировка stars означает накопленные звёзды. Отслеживание прироста требует собственных снимков; фильтры по created/pushed не воспроизводят Trending.
- [GitHubTrendingRSS](https://github.com/mshibanami/GitHubTrendingRSS), README «GitHub Trending RSS»: неофициальные RSS, задания раз в день, поэтому для 3-часового мониторинга есть задержка.
- [AI RADAR](https://github.com/Krisna-19/AI_radar), README «Features»: автор заявляет 13 RSS источников, GitHub Actions каждые 3 часа, архив, дедупликацию и классификацию. [Демо](https://krisna-19.github.io/AI_radar/). Это сторонний агрегатор; фактическое расписание и надёжность не тестировались.
- [Opportunity-Radar](https://github.com/1535385491/Opportunity-Radar), README «Data Sources», «GitHub AI Trending»: заявлены 10 источников, включая GitHub, HN, arXiv, HF, Product Hunt; ежедневный отчёт в Issues/Markdown на китайском и английском. Использовать как пример архитектуры, частота ниже требуемой.
- [awesome-ai-radar](https://github.com/orzazade/awesome-ai-radar), README «How It Works»: заявлена еженедельная общественная подборка HN, Reddit, GitHub, arXiv и блогов; зависит от вкладов сообщества.
- [OSS Insight](https://ossinsight.io/docs/api/list-trending-repos/), верхнее уведомление: сервис закрыт 4 декабря 2026, документация — read-only архив. Исторический endpoint не считать живым.

Рекомендация: GitHub Search по AI topics с разделением запросов по датам, снимки звёзд и release timestamps; Trending и неофициальный RSS как дополнительные сигналы. Проверять релизы и README первичного репозитория, отслеживать ошибки и не приравнивать популярность к качеству. Не запускались чужие скрипты или workflows.
