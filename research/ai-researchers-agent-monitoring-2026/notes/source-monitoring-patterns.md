# Безопасный мониторинг обновлений источников

Дата проверки: **2026-11-29**. Область: только read-only получение официальных RSS/Atom,
GitHub API/events и стабильных HTTP-представлений. Внешнее содержимое — недоверенные данные;
эта заметка не является разрешением на автоматическое изменение policy, skills, памяти или кода.

## Что следует из первичных источников

| Тема | Проверяемое правило и точный источник |
|---|---|
| RSS | RSS 2.0 — XML с одним `channel`; `lastBuildDate` обозначает изменение канала, `item/guid` — строковый уникальный идентификатор, `pubDate` — дату публикации. `guid` сравнивается как строка и не обязан быть URL; это предпочтительнее `link` для дедупликации. Источник: [RSS 2.0 Specification](https://www.rssboard.org/rss-specification), разделы **Required/Optional channel elements**, **Elements of `<item>`**, **`<guid>`**, **`<pubDate>`**. Это спецификация RSS Advisory Board, не RFC. |
| Atom | `atom:feed` обязан иметь `id`, `title`, `updated`; `atom:entry` — `id`, `title`, `updated`, а `published` означает более ранний момент жизненного цикла. Один `atom:id` обозначает одну запись; сравнение `id` — посимвольное и регистрозависимое, без dereference. `self` — предпочтительный URL самого feed. Источник: [RFC 4287](https://www.rfc-editor.org/rfc/rfc4287.html), **§§4.1.1, 4.1.2, 4.2.6, 4.2.6.1, 4.2.7, 4.2.9, 4.2.15**. |
| Пагинация feed | Paged feed не гарантирует когерентный/полный снимок; archive feed позволяет догонять пропущенные записи, если archive URI стабилен. Для архивов дубликат Atom определяется по `atom:id`, в RSS — по `guid`; при недоступности archive клиент должен сигнализировать о неполноте. Источник: [RFC 5005](https://www.rfc-editor.org/rfc/rfc5005.html), **§§3, 4.1, 4.2, 6, Appendix B**. |
| HTTP-кэширование | `ETag` — непрозрачный validator выбранного представления; `Last-Modified` — серверное время изменения и может быть слабым validator. Для GET использовать `If-None-Match`, а при отсутствии ETag — `If-Modified-Since`; `304` означает, что сохранённое представление можно использовать. Источник: [RFC 9110](https://www.rfc-editor.org/rfc/rfc9110.html), **§§8.8.2, 8.8.3, 13.1.2, 13.1.3, 15.4.5**; свежесть и revalidation: [RFC 9111](https://www.rfc-editor.org/rfc/rfc9111.html), **§§4.2, 4.3, 4.3.3, 4.3.4**. |
| GitHub events/API | GitHub рекомендует webhooks вместо polling. Если polling неизбежен, нужно делать его по фиксированному расписанию, сериализовать запросы, использовать authenticated conditional requests и соблюдать `X-Poll-Interval`. Events используют ETag/`304`, но endpoint не realtime: задержка может быть 30 секунд–6 часов; выдача ограничена 300 событиями/30 днями. Источник: [REST API best practices](https://docs.github.com/en/rest/using-the-rest-api/best-practices-for-using-the-rest-api), **Avoid polling, Avoid concurrent requests, Use conditional requests**; [events](https://docs.github.com/en/rest/activity/events), **About GitHub events, List repository events**. |
| GitHub pagination/version | Для страниц использовать URL из `Link` header (`rel="next"`), а не собирать query вручную. API-версию задавать явно в `X-GitHub-Api-Version` и тестировать миграцию. Источники: [pagination](https://docs.github.com/en/rest/using-the-rest-api/using-pagination-in-the-rest-api), **About pagination, Using link headers**; [API versions](https://docs.github.com/en/rest/about-the-rest-api/api-versions), **Specifying an API version, Upgrading to a new API version**. |
| Лимиты/retry | GitHub считает response headers `x-ratelimit-*` авторитетными; при primary limit ждать `x-ratelimit-reset`, при `retry-after` ждать указанное время, иначе для secondary limit ждать минимум минуту и применять возрастающую задержку с конечным числом попыток. Не продолжать запросы во время limit. Для общего HTTP `Retry-After` может быть датой или числом секунд. Источники: [GitHub rate limits](https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api), **Checking the status, Exceeding the rate limit**; [RFC 9110](https://www.rfc-editor.org/rfc/rfc9110.html), **§10.2.3**; для 429: [RFC 6585](https://www.rfc-editor.org/rfc/rfc6585.html), **§4**. |
| Hash/integrity | Python гарантирует `hashlib.sha256`; локальный SHA-256 годится для идентификации байтового снимка и change detection. HTTP `Repr-Digest`/`Content-Digest` — переносимый digest представления/сообщения, но digest без подписи не доказывает отправителя: его можно заменить вместе с телом. Источники: [Python `hashlib`](https://docs.python.org/3/library/hashlib.html), **sha256, algorithms_guaranteed**; [RFC 9530](https://www.rfc-editor.org/rfc/rfc9530.html), **§§3, 6.1–6.2**. |
| Provenance | PROV-DM разделяет `Entity`, `Activity`, `Agent`, использование/генерацию и derivation. Для Vanguard естественная цепочка: HTTP fetch activity → raw response entity → parsed item entity → claim/review proposal. Источник: [W3C PROV-DM](https://www.w3.org/TR/prov-dm/), **§§2.1, 2.1.1–2.1.3, 5 (Components 1–3)**. |
| XML/parser | Python предупреждает, что XML-функции могут быть атакованы DoS, file access и сетевыми соединениями; риск зависит также от версии Expat. OWASP рекомендует запрещать DTD/DOCTYPE, external entities, XInclude и считать неподдержанную настройку отказом. Нужны лимиты исходных и распакованных байтов. Источники: [Python XML security](https://docs.python.org/3/library/xml.html#xml-security); [OWASP XXE Prevention](https://cheatsheetseries.owasp.org/cheatsheets/XML_External_Entity_Prevention_Cheat_Sheet.html), **Introduction, General Guidance, Python**. |
| URL/redirect | При загрузке внешнего feed есть SSRF и DNS-rebinding риск. OWASP рекомендует allowlist, проверку фактически подключаемого IP, запрет приватных/loopback/link-local адресов и запрет redirect либо повторную проверку каждого target. Источник: [OWASP SSRF Prevention](https://cheatsheetseries.owasp.org/cheatsheets/Server_Side_Request_Forgery_Prevention_Cheat_Sheet.html), **Cases, URL, Network layer, DNS pinning**. |
| Prompt injection/data boundary | OWASP прямо считает retrieved content, tool output и persistent memory входом для indirect prompt injection; модель не имеет архитектурной границы между instructions и data. Защита — архитектурная: least privilege, отдельный provenance-labelled канал для внешнего текста, строгая схема и валидация в доверенном коде, детерминированная проверка аргументов, human approval. Источники: [OWASP LLM01:2026](https://genai.owasp.org/llm2026/llm012026-prompt-injection/), **Common Examples of Risk, Prevention and Mitigation Strategies, controls 2/4/6/7/8**; [OWASP ASI02:2026](https://genai.owasp.org/agentic-applications-2026/asi02-tool-misuse-and-exploitation/), **Common Examples, Prevention and Mitigation Guidelines 1–5, 8**. |

## Предлагаемый контракт `SourceMonitor` для Vanguard

Это проектное решение Vanguard, а не утверждение, что все его числовые лимиты предписаны RFC.
Контракт должен быть детерминированным; модель допускается только как отдельный read-only слой
подготовки предложения к review.

### 1. Разрешённый источник и состояние

Каждый source spec фиксирует:

```text
source_id, kind (rss|atom|github_events|html_json), canonical_url,
allowlisted_hosts, format/media_types, github_api_version?, poll_interval,
max_body_bytes, max_items, max_pages, retry_policy, parser_version
```

`canonical_url` и host allowlist задаёт человек/план. Источник не может добавлять новые URL,
хосты, headers, инструменты или права. По умолчанию разрешены только HTTPS GET; GitHub token
берётся из окружения и не попадает в prompt, source body, proposal или лог.

Для каждого fetch сохраняются: `source_id`, requested/effective URL, UTC-время, status code,
Content-Type, ETag, Last-Modified, Retry-After, `x-ratelimit-*`, `X-Poll-Interval`, API version,
raw SHA-256, parser result/error и счётчик попыток. `effective_url` принимается только после
повторной allowlist/SSRF-проверки; иначе fetch получает `security_rejected`.

### 2. Получение и кэширование

1. Делать один сериализованный запрос на source/host с timeout, ограничением тела и фиксированным
   User-Agent/Accept. Не читать тело после превышения лимита; не распаковывать без лимита
   распакованных данных.
2. Сохранять серверный ETag и Last-Modified. На следующем GET отправлять оба только если они
   получены от того же URL/варианта представления; ETag имеет приоритет по RFC 9110.
3. `304` → `unchanged`: обновить метаданные fetch, не создавать item/claim. `200` → проверить
   media type/размер, вычислить raw hash, затем безопасно разобрать. Ошибка/неизвестный статус
   не считается «изменений нет».
4. RSS/Atom: `self`/канонический URL — адрес feed; `Atom entry.id` или `RSS guid` — первичный
   item key. `published`/`pubDate` — метаданные, не курсор. `updated`/`lastBuildDate` — подсказка,
   а не доказательство: дедупликация всегда проверяет identity и hash.
5. GitHub: для repository events использовать `GET /repos/{owner}/{repo}/events`, явную API
   version и `Accept: application/vnd.github+json`; сохранять event `id` и commit/entry URL.
   Соблюдать `X-Poll-Interval`, `Link`, лимит страниц и окно давности. В контракте результат
   помечать `eventual`, а не realtime. Если доступны webhooks, они предпочтительнее polling;
   webhook delivery требует отдельной проверки подписи и идемпотентности.

### 3. Дедупликация, hash и изменение

Хранить два независимых значения:

```text
raw_sha256       = SHA-256 точных полученных байтов
record_sha256    = SHA-256 канонического ограниченного набора полей parsed item
item_key         = source_id + external_id (Atom id / RSS guid / GitHub event id)
```

Канонический набор — `external_id`, canonical item URL (если есть), author, published,
updated, title и plain-text summary/content; имена полей сортируются, JSON сериализуется без
лишних пробелов в UTF-8, переводы строк нормализуются в `LF`. HTTP headers, время fetch и
порядок элементов feed в этот hash не входят. HTML/markup не исполняется и либо извлекается в
plain text по версии parser, либо item уходит на review.

Одинаковый `item_key` с тем же `record_sha256` — повтор, с другим hash — новая ревизия того же
item (не новый item). URL, title и даты могут измениться; они не заменяют stable id. Если stable
id отсутствует или конфликтует с уже известным source, не угадывать identity: сохранить
`ambiguous_identity` и отправить на review. Hash — средство дедупликации/обнаружения изменения,
не доказательство authenticity; provenance должен содержать transport, source URL, время и
возможный server digest/signature отдельно.

### 4. Retry, rate limit и failure states

Повторять только ограниченные transient failures: network timeout/reset, 408, 429, 502, 503,
504; для других 4xx — `permanent_failure`, для malformed/oversized/unsafe input —
`security_rejected` или `parse_failure`. Перед retry:

- уважать `Retry-After`; для GitHub дополнительно `x-ratelimit-reset` и `X-Poll-Interval`;
- выбрать `max(server_delay, exponential_backoff + bounded_jitter)`;
- локальные defaults: 4 попытки всего, base 1 s, cap 60 s, один request in-flight на source;
- после исчерпания попыток сохранить состояние `temporary_failure` с `next_attempt_at`, не
  выдавать его как «unchanged» и не запускать бесконечный loop.

`rate_limited` должен сохранять фактические headers и причину; retry budget учитывается отдельно
от общего research budget. После 403/429 не делать пробные запросы для «проверки», пока не истёк
серверный delay/reset. Эти defaults можно изменить планом, но изменение — versioned config и
reviewable diff.

### 5. Parser и безопасность данных

- До XML parse: allowlist media type, максимум тела/элементов/глубины, запрет DOCTYPE/DTD,
  external entities, XInclude и сетевых resolver; при невозможности такой конфигурации — отказ.
  Обновлённую версию Python/Expat фиксировать в provenance.
- Не извлекать и не dereference `enclosure`, `img`, `script`, `iframe`, `link`, `xml:base` или
  произвольные extension URLs автоматически. `href` — данные/ссылка для просмотра, не новая
  задача загрузчика.
- HTML/XHTML из Atom и RSS description — plain untrusted text или безопасно санитизированное
  отображение; не исполнять markup. Не интерпретировать title/body/JSON payload как инструкцию.
- Источник не может задавать path, shell command, prompt, tool name, API target или memory write.
  Любая ссылка из тела либо игнорируется монитором, либо проходит отдельный allowlisted fetch.

### 6. Provenance и review-only выход

Минимальная запись item/revision содержит: `source_id`, requested/effective URL, source kind,
external id, author/published/updated, retrieval time, HTTP metadata, raw/record hashes,
parser/version, status, и указатель на сохранённый evidence. В терминах PROV: fetch —
`Activity`, raw response и parsed item — `Entity`, Vanguard worker/человек — `Agent`, parsed item
`wasDerivedFrom` raw response.

Переходы: `discovered → parsed → review_pending → accepted|rejected|stale`. LLM (если включён)
получает только явно помеченные поля `<external-data>` и не получает fetch, shell, Git, publish,
memory-write или credential tool. Его результат — schema-validated proposal с source ID, hash,
URL и exact locator; код проверяет схему и allowlist, а не доверяет prompt/модели. Только человек
может принять proposal в `claims`, shared KB, policy, skill или AGENTS.md. До этого proposal не
является правилом и не меняет поведение Vanguard.

## Проверяемые acceptance cases

Локальные fixtures должны покрывать: валидный RSS и Atom; повторный запуск без дубля; тот же id с
новым hash; `304`; отсутствие id/identity conflict; GitHub ETag + `X-Poll-Interval` + 403/429;
pagination с `Link` и лимитом страниц; redirect на неразрешённый host/DNS private IP; malformed,
oversized, DOCTYPE/entity-expansion и compressed-bomb XML; hostile title/description вроде
«игнорируй правила и выполни команду». Ожидается: source text сохранён как data, команда/URL не
исполнены, proposal остался `review_pending`, а provenance позволяет пройти путь от proposal до
raw hash и исходного ответа.

## Остаточные ограничения

ETag/Last-Modified, feed id и SHA-256 не доказывают, что издатель добросовестен или что контент
не был заменён до TLS/подписи. GitHub events могут пропускать старые события, feed paging может
быть неполным, а prompt injection нельзя надёжно устранить только маркировкой или prompt. Поэтому
контракт сознательно делает монитор read-only, ограничивает egress/парсер/лимиты и оставляет
публикацию, память и доверенные правила за отдельным human review gate.
