# Веб-инструменты для Liquid Glass

Проверено 2026-12-27. Рассмотрены публичная документация и лицензии. Интеграции
не устанавливались, производительность и совместимость устройств не измерялись.
Утверждения авторов библиотек о качестве эффекта требуют проверки на целевых браузерах.

## Выбор реализации

| Подход | Что даёт | Ограничения и выбор |
|---|---|---|
| CSS `backdrop-filter` | Размытие и цветовые фильтры фона; прозрачная заливка, тонкая обводка и блик позволяют сделать материал без пакета. | Порядок слоёв важен. У предка с opacity, filter, mask или backdrop-filter может возникнуть граница backdrop root. Начинать с CSS, предусмотреть непрозрачную заливку и тесты контраста. Это стилизация, без физической рефракции. [MDN, Description](https://developer.mozilla.org/en-US/docs/Web/CSS/Reference/Properties/backdrop-filter#description). |
| Radix Primitives | React-примитивы с семантикой, клавиатурой, управлением фокусом; визуальный слой задаёт проект. | Подходит для собственных стеклянных меню, диалогов и вкладок. Сам по себе не рисует стекло. [Radix, WAI-ARIA compliant / Keyboard navigation / Focus management](https://www.radix-ui.com/primitives); [LICENSE, MIT](https://github.com/radix-ui/primitives/blob/main/LICENSE). |
| React Aria | Компоненты и hooks для доступного поведения, управление состояниями через CSS. | Альтернатива Radix при соответствующем стеке. Изучить data-атрибуты состояний и стилизацию. [Styling](https://react-aria.adobe.com/styling); [LICENSE, Apache-2.0](https://github.com/adobe/react-spectrum/blob/main/LICENSE). |
| shadcn/ui | Код компонентов в проекте, Tailwind и CSS-переменные; CLI и собственный registry для повторного использования. | Полезен для распространения адаптированных компонентов. Проверять зависимости выбранного компонента, версии Tailwind и алиасы. [Manual installation](https://ui.shadcn.com/docs/installation/manual), [Registry introduction](https://ui.shadcn.com/docs/registry), [LICENSE, MIT](https://github.com/shadcn-ui/ui/blob/main/LICENSE.md). |
| Liquid Glass UI (bilalgursen) | Готовые React-компоненты с WebGL2; проект перечисляет кнопки, вкладки, поля и агентный skill. | React 19, Tailwind v4, алиас @; некоторым компонентам нужны дополнительные пакеты. Автор указывает MIT. Отдельно проверить WebGL без ускорения, семантику, fallback и лицензии транзитивных зависимостей. Skill и CLI запускаются только после проверки источника. [README, Installation / AI assistants / License](https://github.com/bilalgursen/liquid-glass#ai-assistants), [LICENSE](https://github.com/bilalgursen/liquid-glass/blob/main/LICENSE). |
| @zakisheriff/liquid-glass | Автор описывает React-компоненты, CSS и интерактивные преломления. | В документации заявлены MIT и React 17+; для Safari/Firefox указаны разные способы реализации, часть поверхностей получает только прозрачность и блики. Это заявление автора, кроссбраузерная проверка не выполнена. [Docs, Common questions](https://liquidglass.theatom.lk/docs#common-questions). |

## Практические проверки

- Использовать настоящие HTML-кнопки и поля, видимый focus, подписи и
  состояние disabled. Отдельно проверять клавиатуру, закрытие диалога и возврат
  фокуса. Стекло применять преимущественно к навигации и плавающим элементам,
  сохраняя читаемые непрозрачные области для плотного текста. Это рекомендация
  для прототипа, требующая проверки на конкретном контенте.
- Предусмотреть `@supports` для фильтра и сплошной фон без него. Дать
  переключатель высокой непрозрачности. Учитывать
  [prefers-reduced-motion](https://developer.mozilla.org/en-US/docs/Web/CSS/Reference/At-rules/@media/prefers-reduced-motion)
  и [prefers-reduced-transparency](https://developer.mozilla.org/en-US/docs/Web/CSS/Reference/At-rules/@media/prefers-reduced-transparency).
  Последний запрос MDN помечает как ограниченно доступный, поэтому он не
  заменяет ручной режим. При [forced-colors](https://developer.mozilla.org/en-US/docs/Web/CSS/Reference/At-rules/@media/forced-colors)
  тени могут исчезнуть. Проверять границы и системные цвета.
- Проверять эффекты поверх светлого, тёмного и контрастного фона, масштаб
  200%, клавиатуру, уменьшение движения и принудительные цвета. Сравнить
  время кадра при прокрутке на целевом устройстве до добавления WebGL.
  До замера нельзя утверждать, что конкретная библиотека быстрее CSS.

## Макеты и плагины

Figma имеет встроенный Glass effect с параметрами refraction, depth,
dispersion и frost. [Figma Learn, Glass / Key considerations](https://help.figma.com/hc/en-us/articles/360041488473-Apply-effects-to-layers)
указывает ограничения экспорта SVG и Figma Sites, а также наложения стекла.
Параметры макета полезны для передачи намерения, но требуют отдельной реализации
в браузере. [Figma, Glassmorphism in Design](https://www.figma.com/resource-library/glassmorphism/)
описывает проверку контраста и ограничение числа слоёв. Поиск каталога плагинов
Figma был заблокирован robots.txt; конкретные сторонние плагины не проверены.
Для начала достаточно встроенного эффекта и проверки прототипа в браузере.
