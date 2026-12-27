# Apple Liquid Glass

Проверено 2026-12-27. Первичные источники Apple, доступные через публичную документацию и транскрипты WWDC. Применимость к web и Windows требует самостоятельной реализации и проверки.

## Наблюдения

- [Materials, HIG](https://developer.apple.com/design/human-interface-guidelines/materials), раздел **Liquid Glass** (строки 19–39 Markdown-версии). Материал служит функциональному слою навигации и контролов поверх контента. Apple рекомендует ограничивать его применение важными элементами, а контентные поверхности оформлять обычными материалами. Исключение — временное состояние интерактивного контрола. Системные компоненты уже получают материал автоматически.
- Там же, **regular / clear**. Regular размывает фон и корректирует яркость ради читаемости. Clear предназначен для элементов поверх визуально насыщенных медиа. Для яркого фона Apple предлагает рассмотреть затемнение около 35%; достаточность контраста нужно проверить на конкретном изображении. Не следует считать этот процент универсальным порогом доступности.
- [Applying Liquid Glass to custom views](https://developer.apple.com/documentation/swiftui/applying-liquid-glass-to-custom-views), разделы **Apply and configure**, **Combine multiple views**, **Morph**, **Optimize performance**. `glassEffect(_:in:)` по умолчанию использует regular и капсулу; поддерживаются форма, tint, interactive. Для нескольких близких элементов предусмотрен `GlassEffectContainer`, расстояние влияет на объединение форм. `glassEffectID` и переходы помогают связать сменяющиеся элементы. Apple предупреждает о нагрузке от множества контейнеров и эффектов.
- [glassEffect(_:in:)](https://developer.apple.com/documentation/swiftui/view/glasseffect(_:in:)), метаданные availability и **Discussion**. API доступен с iOS/iPadOS/macOS/tvOS/watchOS 26 и Mac Catalyst 26. Эффект привязывается к границам представления с учётом padding. Для старых версий нужен отдельный fallback.
- [NSGlassEffectView](https://developer.apple.com/documentation/appkit/nsglasseffectview), метаданные availability и **Instance Properties**. С macOS 26 доступны `contentView`, `cornerRadius`, `effectIsInteractive`, `style`, `tintColor`. [NSGlassEffectContainerView](https://developer.apple.com/documentation/appkit/nsglasseffectcontainerview), **Overview / Instance Properties**, объединяет близкие представления и может сократить число проходов рендеринга.
- [Meet Liquid Glass, WWDC25](https://developer.apple.com/videos/play/wwdc2025/219/), фрагменты транскрипта о tinting и accessibility. Apple рекомендует выделять tint прежде всего важным действиям; системный материал учитывает Reduced Transparency, Increased Contrast и Reduced Motion. Для собственных web-эффектов аналогичное поведение надо реализовать и проверить отдельно.

## Применение к переносимому интерфейсу

Это проектные выводы, требующие проверки в целевом окружении. Выделить плавающую навигацию и панель действий, оставить рабочий контент спокойным и непрозрачным. Установить достаточно плотный фон текста, тонкую световую кромку и умеренное размытие подложки. Сохранять видимые состояния клавиатурного фокуса и активного элемента. Предусмотреть непрозрачный режим при снижении прозрачности и отключить необязательное движение при reduced motion. Проверить светлую и тёмную темы, яркий и тёмный фон, работу без поддержки backdrop-filter.

## Ограничения

Документы описывают нативные API и рекомендации Apple. Они не подтверждают визуальную эквивалентность CSS-имитации, производительность на конкретном устройстве или соответствие WCAG. Независимые измерения пользовательского восприятия не проводились.
