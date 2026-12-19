# Local document generation

Vanguard can turn structured text and LaTeX mathematics into Markdown, LaTeX, PDF and Word
documents. Start with `examples/document-generation/example.json`.

```powershell
vanguard document render examples/document-generation/example.json --output my-work --format md tex
vanguard document render examples/document-generation/example.json --output my-pdf --format pdf tex --fetch
vanguard document render examples/document-generation/example.json --output my-word --format docx
```

Output paths are the supplied stem plus each extension. Existing files are never replaced.
Use a new stem for each revision. The output directory must already exist.

## Input

The UTF-8 JSON object has a `title` and a list of `blocks`. Each block contains exactly one field
named `heading`, `text`, `math`, `paragraph` or `page_break`. A paragraph is a list of parts containing
`text` or `math` and supports formulas within a sentence. Math contains LaTeX without dollar
delimiters. Use standard commands such as `\frac`, `\sqrt`, `\sum`, `\left` and
`\right`. Matrices and cases are supported. The renderer restricts commands and environments
to the sets in `src/vanguard/documents.py`. Arbitrary TeX programs are not supported.

Use `{"page_break": true}` as a block to start the next page. A leading break creates
a title page. Trailing and consecutive breaks are rejected. Handwriting layout and
LaTeX honor the break directly. Markdown includes a print-oriented HTML marker
whose behavior depends on the viewer. DOCX conversion supplies a Pandoc OpenXML
page break.

## Dependencies

Markdown and LaTeX need only Python. PDF requires Tectonic on PATH and a Unicode TrueType font.
On Windows the renderer uses Times New Roman by default. Supply another font with
`--font C:\path\to\font.ttf`. On other platforms it looks for DejaVu Serif or Times New Roman.
Tectonic uses its cached packages by default. The first compilation may need `--fetch` to
download missing TeX packages. DOCX requires Pandoc on PATH. These tools run locally. Pandoc
converts equations to Word math where supported.

The exported TeX source looks for a file named `body.ttf` beside it and otherwise uses
Times New Roman. To reproduce a PDF made with a custom font, place that font beside the
source under the name `body.ttf` before compiling with a Unicode TeX engine.

## Handwriting

For a handwritten appearance, create a TrueType font from writing you own, then pass it to
`--font`. FontForge can be used to draw or trace glyphs from scanned samples. Collect
several clear pages with uppercase and lowercase Cyrillic and Latin letters, digits and punctuation.
Check the font's coverage before generating a document. The font affects body text and headings.
Mathematics uses the TeX math font for legibility.

## SVG handwriting

### Профиль связного письма

Для крупного письма начните с `--size 28`. Используйте `--seed` для воспроизводимой
вёрстки. В режиме с профилем при наличии альтернатив соседние вхождения символа получают
разные образцы. Соединения и форма двух штрихов равенства меняются при отрисовке.

Чтобы добавить страницу с графиком двух прямых, передайте `--plot -1 7 1 -3` в команду
handwriting. Аргументы идут парами из углового коэффициента и свободного члена для
каждой прямой в форме y = mx + b. График вычисляется по аргументам, сверяйте их с
уравнениями в документе. Нужны две непараллельные прямые с конечными коэффициентами.
График использует рукописные подписи из банка, перьевые оси и линии. Точки пересечения
вычисляются по исходным уравнениям. Один PDF включает все страницы, SVG создаётся для каждой.

Команда ink-style измеряет интервалы и наклон строки по размеченным сканам. Она сохраняет
контуры слов и сочетаний в SVG вместе с измерениями. Пример карты для страницы PNG

~~~json
{"lines":[{"image":"page.png","unit":16,"threshold":150,
  "words":[["Решаем",49,395,192,448,439],["систему",214,414,376,477,441]]}]}
~~~

Положите изображения в каталог карты. Для каждой строки укажите высоту основной части
строчной буквы в пикселях (unit) и порог яркости (threshold). У каждого образца укажите
текст, левую, верхнюю, правую и нижнюю границы и высоту базовой линии от верха страницы.
Все координаты заданы в пикселях. Перечисляйте слова в порядке письма. Для отдельных
фрагментов используйте отдельные строки. Для измерения нужен хотя бы один ряд из нескольких
слов с пробелами. Ограничения составляют 500 образцов и 16 символов на образец.

~~~powershell
.venv/Scripts/python.exe -m vanguard document ink-style map.json --output profile.svg --fragments
.venv/Scripts/python.exe -m vanguard document coverage notes.json --glyphs letters.svg --style profile.svg
.venv/Scripts/python.exe -m vanguard document handwriting notes.json --glyphs letters.svg --style profile.svg --output result --size 21 --seed 19
~~~

Профиль имеет приоритет над совпадающими образцами бланка. Для незнакомых слов
рендерер подбирает фрагменты и соединяет близкие края. Варианты выбираются совместно для всего
слова с учётом положения и направления соседних штрихов. Начальное значение seed обеспечивает
повторяемость. Вероятность соединения
оценивается по белым просветам в предполагаемой области стыка двух букв.
Флаг --fragments добавляет короткие связные группы из размеченных слов. Границы
оцениваются по просветам и ширинам букв. При выборе рендерер отдаёт приоритет целым
наблюдённым формам. Разметка ручная, оценки приблизительные. Просматривайте итоговый PDF, особенно индексы
и дроби. Для толстых штрихов в карте бланка можно задать thin от 0 до 3 пикселей.

### Сканирование и пополнение набора

В этом проекте запускайте локальную версию из корня. В примере папка private уже существует
вне репозитория. Сохраните заполненный лист как scan.pdf в той же папке.

~~~powershell
.venv/Scripts/python.exe -m vanguard document worksheet --output ../private/sheet
.venv/Scripts/python.exe -m vanguard document glyph-bank ../private/sheet.json --scan ../private/scan.pdf --output ../private/bank.svg
.venv/Scripts/python.exe -m vanguard document coverage ../private/notes.json --glyphs ../private/bank.svg
.venv/Scripts/python.exe -m vanguard document handwriting ../private/notes.json --glyphs ../private/bank.svg --output ../private/notes --seed 13
~~~

Для PDF нужен pdftoppm в PATH. Сканируйте обе страницы ровно, целиком и в исходном порядке.
Для произвольного скана укажите в JSON поле canvas с шириной и высотой страницы, а в glyphs
для каждого образца text, page (с единицы) и box [лево, верх, право, низ] от верхнего левого
угла. Поле connected со значением true оставляет только крупнейший связный фрагмент.
Используйте его лишь для цельных знаков. Проверьте разметку визуально, программа не распознаёт
содержание ячеек. Для одного изображения можно передать PNG или JPEG.

К coverage и handwriting можно добавить несколько параметров --extra-glyphs с другими банками.
При нехватке букв текста укажите --fallback-font C:\Windows\Fonts\segoepr.ttf или пополните банк.
Если хотя бы один знак формулы отсутствует, вся формула набирается MathText.
В отчёте missing_text и missing_math перечислены пробелы в наборе, typeset_formulas показывает
количество таких формул. Неподдерживаемые выражения требуют отдельного экспорта TeX.

The SVG workflow traces cropped images of letters or connected groups. It then lays out
text using those shapes. It selects among multiple samples of the same text and varies the
position, scale, angle and control points. The seed makes the output repeatable. This workflow
does not ask a model to draw letters.

Install the optional tools into the project environment:

~~~powershell
uv pip install --python .venv/Scripts/python.exe -e ".[handwriting]"
~~~

Crop each letter or connected group from a clear scan onto a white background. Keep dots and
other marks with their letters. Put the images and a manifest in one private directory. For
example, the manifest can contain

~~~json
{
  "glyphs": [
    {"text": "а", "image": "a.png", "height": 55},
    {"text": "а", "image": "a-2.png", "height": 55},
    {"text": "ст", "image": "st.png", "height": 55},
    {"text": "у", "image": "u.png", "height": 65, "descent": 10}
  ]
}
~~~

The height and descent are measured in units of a 100 unit glyph cell. The baseline is at 75.
Use similar heights for letters of the same size. Supply several variants and common groups
alongside individual letters. Images must be inside the manifest directory. The threshold
controls which pixels count as ink. Adjust it for light or dark scans.

~~~powershell
vanguard document glyph-bank manifest.json --output glyphs.svg --threshold 150
vanguard document handwriting work.json --glyphs glyphs.svg --output work --format svg pdf --seed 23
~~~

The document JSON uses the same format as document render. The renderer chooses the longest
matching group and reports missing characters. Include uppercase letters, punctuation and digits
if the prose needs them. Multiple pages produce numbered SVG files and one PDF. The PDF contains
vector outlines, so its handwriting is not selectable as text. Retain the JSON for editing.

SVG formulas use Matplotlib mathtext. It supports a subset of LaTeX mathematics and produces
vector outlines. Use the TeX and Tectonic workflow when a formula needs full LaTeX support.
The example bank and sample in examples/document-generation are synthetic. Store personal
scans and banks outside the repository.

The renderer does not automatically segment full PDF pages into letters. Crop the samples first.
The SVG workflow varies text shapes and placement. MathText supplies glyph positions and fraction
rules for handwritten formulas. Review the rendered pages and the correctness of each solution before
sharing. Keep personal samples and fonts outside the repository unless you intend to distribute them.

With `--style`, the renderer also weighs neighboring lowercase forms by the estimated distance
and direction of their strokes. Short compatible gaps receive a curved connecting stroke.
The same seed reproduces the layout. Static scans do not reveal actual pen timing or pressure.
The research and limitations are recorded in `research/handwriting-rendering/synthesis.md`.

### Pen profiles for graphs

An optional `strokes` array in the ink-style map measures narrow horizontal pen marks.
Each entry names a scan beside the map, two endpoints in pixels and a search radius.
Use only clear strokes without neighboring text. The generated profile stores normalized
offsets, widths and normalized darkness. The graph renderer uses these for bounded variation
while preserving computed anchors. Tick marks follow the drawn axis trace.

~~~json
{"strokes":[{"image":"page.png","start":[120,310],"end":[260,313],"radius":5}]}
~~~

If no strokes are provided, graph lines use a seeded procedural pen stroke. Keep the profile
and source scans outside the repository. Review the labels and intersection on the PDF.

### Толщина рукописных образцов

При извлечении профиля можно указать `--thin 1`. Значения от 1 до 3 задают число
проходов утончения широких штрихов. По умолчанию утончение выключено. Алгоритм
сохраняет тонкие участки по локальным условиям связности и сглаживает контур.
Проверяйте получившиеся буквы и точки визуально. Для мелких или слабых сканов
начинайте без утончения.

### Связные фразы и детализация штриха

При подготовке личного профиля можно добавить `--phrases` к `document ink-style`.
Из соседних размеченных слов одной строки извлекаются фрагменты из двух или трёх слов.
Их исходные интервалы и наклон сохраняются. При совпадении текста рендерер использует
такой фрагмент целиком, иначе собирает слова обычным способом. Параметр необязателен.
Для новой версии профиля сохраните сканы и карту в личной папке и выполните

~~~powershell
vanguard document ink-style map.json --output style.svg --fragments --thin 1 --phrases
~~~

Профили штрихов содержат до 65 измерений поперечного сечения, включая смещение,
ширину и относительную темноту. Старые профили с 17 измерениями продолжают работать.
Для графика плавные изгибы ограничены, а начало, конец и точка пересечения прямых
сохраняют вычисленные координаты. Сверяйте подписи и положение линий на готовом PDF.
Профили из статических сканов не содержат порядка движения пера.

### Синтетический набор и изображения страниц

Для расширения личного профиля создайте отдельные банки вариантов и соединённых пар.
Команды принимают только локальные файлы и не отправляют сканы в сеть.

~~~powershell
vanguard document ink-augment style.svg --extra-bank glyphs.svg --output variants.svgz --variants 2 --seed 41
vanguard document ink-pairs style.svg --extra-bank glyphs.svg --output pairs.svgz --seed 41
vanguard document ink-phrases style.svg --extra-bank glyphs.svg --pair-bank pairs.svgz --document solution.json --output phrases.svgz --variants 2 --seed 41
vanguard document handwriting solution.json --glyphs glyphs.svg --style style.svg `
  --extra-glyphs variants.svgz --extra-glyphs phrases.svgz --pair-bank pairs.svgz `
  --output solution --format pdf png --dpi 144 --seed 41
~~~

`ink-augment` сохраняет вариации существующих контуров. `ink-pairs` создаёт варианты соединённых и раздельных
строчных кириллических букв. Наблюдённые пары имеют приоритет.
`ink-phrases` собирает новые фразы из текста решения и сохраняет их варианты со смещениями.
Уже имеющиеся фразы пропускаются. Если новых фраз нет, команда завершится с ошибкой и
банк не создастся. В этом случае достаточно исходного профиля и банков вариантов и пар.

Файлы SVGZ содержат векторные контуры, метку происхождения, хеш входных файлов и seed.
Рендер использует исходные и синтетические формы совместно. Синтетические формы не
содержат нового наблюдения движения пера. Недостающие буквы требуют новых образцов.
PNG создаётся отдельно для каждой страницы с разрешением 72–300 dpi. PDF и PNG используют
одну геометрию. Фото задания сначала нужно прочитать и проверить, затем подготовить JSON
решения. Автоматическое распознавание фото этой командой не выполняется.

### Открытые образцы букв и соединения

Личный профиль остаётся основным источником форм. Дополнительные буквы можно подобрать
из шрифтов с SIL Open Font License по близости контура к локальным образцам.
Для этого создайте JSON-манифест рядом с файлами шрифтов и их лицензиями.

~~~json
{"fonts":[{"font":"reference.ttf","license":"OFL.txt","url":"https://example.org/font"}]}
~~~

~~~powershell
vanguard document ink-reference style.svg fonts.json --extra-bank glyphs.svg --output reference.svgz
vanguard document handwriting solution.json --glyphs glyphs.svg --style style.svg `
  --reference-glyphs reference.svgz --output solution --format pdf png
~~~

Порог `--max-distance` задаёт среднее расстояние между нормированными границами
в пикселях изображения 96 × 96. По умолчанию используется 3,5. Сравнение учитывает
до шести исходных форм буквы. Оно не оценивает узнаваемость автора или читаемость.
В SVGZ сохраняются адреса источников, хеши и тексты лицензий. Проверяйте условия
распространения перед передачей банка. При рендеринге исходные формы имеют приоритет.

Новые профили сохраняют число приблизительно соединённых границ каждой пары букв.
При генерации учитываются частоты соседних букв и общая частота. На редких парах
оценка опирается на более общие наблюдения. Данные из сканов не определяют порядок
движения пера. Если траектории не согласуются, соединение пропускается.

### Диаграмма цикла Карно

Команда добавляет отдельную страницу с p–V диаграммой идеального газа.

~~~powershell
vanguard document handwriting solution.json --glyphs glyphs.svg --style style.svg `
  --carnot 588 323.4 1.333333 --output solution --format pdf png --seed 41
~~~

Первые два числа задают температуры нагревателя и холодильника в кельвинах.
Третье число задаёт отношение теплоёмкостей γ = C_P/C_V. Требуется
T_1 > T_2 > 0 и γ > 1. Оси нормированы по давлению и объёму в первой точке.
Масштаб промежуточного расширения выбран для читаемости схемы. Изотермы и
адиабаты вычисляются по уравнениям идеального газа. Стрелки показывают направление
прямого цикла. Диаграмма иллюстрирует процессы и не задаёт абсолютные значения p и V.
Если в профиле не хватает букв для легенды, используется читаемый запасной контур.

### Ограничитель мостиков

В метаданных профиля можно включить необязательный флаг `bridge_guard`. Тогда
синтетическое соединение не рисуется, если оно пересекает контур буквы или закрывает
просвет. Для команды handwriting включите оба механизма параметром `--careful-joins`
вместе с `--style`. По умолчанию флаг выключен, старые профили работают без изменений. Флаг
`forward_contacts` включает выбор точек входа и выхода по направлению штриха; он
оставлен экспериментальным. Синтетическую проверку и сравнение выполняет
`tools/handwriting-benchmark.py`, описание — в
`research/handwriting-rendering/notes/synthetic-benchmark.md`.

### Варианты букв и изменение темпа по строкам

Команда создаёт до десяти вариантов каждой имеющейся в исходном банке кириллической
буквы. Варианты строятся из контуров с небольшими изменениями формы, ширины и наклона.
При наличии дополнительных банков часть вариантов берётся из подобранных
рукописных и печатноподобных форм. Источник каждого варианта отмечен в SVGZ.

~~~powershell
vanguard document ink-augment glyphs.svg --extra-bank style.svg `
  --letter-reference cursive.svgz --letter-print print.svgz `
  --letters-only --variants 10 --output letters.svgz --seed 41
vanguard document handwriting solution.json --glyphs glyphs.svg --style style.svg `
  --letter-variants letters.svgz --size 24 --pace-variation .35 `
  --output solution --format pdf png --seed 41
~~~

Оба дополнительных банка необязательны. При отсутствии формы для конкретной буквы
используется исходный контур. Подобранные формы должны иметь подходящую лицензию.
Синтетические варианты не являются новыми записями почерка автора. Исходные формы
имеют приоритет при выборе. Параметр размера задаётся в пунктах, по умолчанию 22.
Для учёта пропорций слов создайте профиль заново командой ink-style. Старые профили
продолжают работать без этой поправки.

Параметр pace-variation принимает значения от 0 до 1. При 0 изменения темпа отключены.
При положительном значении небольшой сдвиг размера и наклона плавно меняется между
строками. Это модель вариативности, она не определяет реальную усталость автора.
Одинаковый seed воспроизводит результат. Для проверки покрытия используйте
vanguard document coverage с теми же --glyphs, --style и --letter-variants.

### Проверка читаемости

При выборе форм для связного письма рендерер сравнивает ширину цельного
кириллического слова с суммой типичных ширин его букв. Слишком узкие или широкие
фрагменты пропускаются, если доступны отдельные буквы. Для сочетаний ля и аз
используется более короткий допустимый переход. Геометрическая проверка может
оставить разрыв, если безопасное соединение построить не удалось.

Проверяйте страницы при обычном масштабе и в увеличении. Особое внимание уделяйте
малым словам, нижним выносам букв, индексам, единицам и численным подстановкам.
Размер текста можно увеличить параметром `--size`. Метрики соединений не измеряют
разборчивость и требуют визуальной проверки.

### Handwritten math forms

When a digit 3 has both open and closed-loop variants, the renderer prefers the open
variants to reduce confusion with 8. The check uses enclosed vector contours and
keeps the available forms when no open variant exists. It cannot recognize every
ambiguous handwritten shape, so inspect numerical answers in the rendered pages.

### Синтетические образцы из изображений

Для локально проверенных сгенерированных образцов укажите `origin: "imagegen-synthetic"`
в манифесте `glyph-bank`. У каждой записи остаются обычные поля `text`, `image`,
`height`, `descent`. Изображения и банк храните вне Git. Проверяйте подписи вручную
перед трассировкой, особенно для похожих букв и математических знаков.

~~~powershell
vanguard document glyph-bank manifest.json --output specimens.svg --threshold 175
vanguard document handwriting solution.json --glyphs fine.svg --style personal.svg `
  --specimen-bank specimens.svg --output solution --format pdf png --seed 57
~~~

Банк подключается отдельно от наблюдённых форм. Группы подгоняются к пропорциям
исходного профиля в ограниченном диапазоне. При повторном выборе формы рендерер
избегает немедленного повтора, когда есть альтернативы. Сгенерированные формы
могут отличаться от почерка автора. Для проверки используйте масштаб страницы.

### Плавное изменение пера

Флаг `--natural-ink` включает небольшие связанные изменения наклона, размера,
базовой линии и оттенка по словам и строкам. Он требует `--style`. Контуры меняются
плавно, после чего рендерер рассчитывает соединения. Параметр воспроизводим при
одинаковом `--seed`. Цвет и движение моделируются приблизительно и требуют
визуальной проверки на странице.

Для более неровной строки базовая линия плавно меняется и внутри строки. Ширина
замкнутых контуров слегка меняется вдоль штриха. Это приближённая модель движения
пера. Скан не содержит измерений силы нажима. Проверяйте формулы и мелкие детали
на готовой странице.

### Scan texture and measurements

Use `--scan-texture --ink-report` with `document handwriting` to export a textured
PDF/PNG and a JSON report. The PDF becomes raster-based at the selected `--dpi`
(72–300). SVG remains vector. Without `--scan-texture`, PDF remains vector.
The seed controls the texture. A new page uses the next seed.
The texture preserves the rasterized ink edges without applying a blur. For a
sharper raster PDF, use `--dpi 216` or `--dpi 300`. Higher resolution increases
file size. Carnot diagram labels use available handwriting samples before
falling back to drawn symbols.
With `--natural-ink`, diagram lines use a varying pen width and ink tone. Long
strokes incorporate the available pen-line samples. The Carnot state labels 1
and 4 use open pen trajectories when the available specimens are ambiguous.
This simulates ink appearance and does not measure physical pen pressure.

`vanguard document ink-metrics page.png` measures visible ink in a local image.
The report includes the fraction of dark pixels, ink darkness percentiles, edge
fraction, variation of ink coverage across occupied tiles, and approximate line
slope and baseline residual. Pixel metrics depend on resolution, threshold and
page content. Line bands can merge or include diagrams. These are descriptive
measurements and do not establish authorship, pressure or legibility.

The renderer modestly enlarges small Cyrillic words using visible bounds.
The adjustment is capped at 18% horizontally and 28% vertically. It prefers a
different available outline for repeated capital Cyrillic Т. Single-form banks
still render normally. Inspect the resulting text at page size.

### Simulated writing mood

With `--natural-ink`, a seeded timeline varies care and energy across the text.
It influences letter motion, spacing, baseline variation and ink appearance.
It is a fictional writing schedule, not an inference about the writer's emotions.
With `--ink-report`, the renderer also writes `-mood-map.json` and a visual
`-mood-map.svg`. Supply the JSON with `--mood-map PATH` to reuse or edit it.
Each point has `at`, `care` and `energy` in the range 0–1. Points must start at
0, end at 1 and have strictly increasing `at` values. Interpolation is smooth.

```json
{"points": [{"at": 0, "care": 0.9, "energy": 0.8},
            {"at": 0.45, "care": 0.3, "energy": 0.5},
            {"at": 1, "care": 0.7, "energy": 0.6}]}
```

Progress is measured by text tokens and formulas. Diagram pages retain their
separate pen-stroke model.

### Writing care scale

With `--natural-ink` and a style profile, `--care-level` sets a constant
level from 0 to 100. It changes outline curvature, variation and selection of
available forms. The scale no longer deliberately stretches the glyph width or
height. Formulas retain their separate layout rules. Use `--roundness` to
control curvature independently, or `--shape-map` to vary curvature and joins.

```text
vanguard document handwriting solution.json --glyphs bank.svg --style style.svg --natural-ink --care-level 75 --output notes --format pdf png
vanguard document ink-care-scale --text "Разность энергий и температура" --glyphs bank.svg --style style.svg --output care-preview
```

The comparison command writes a PNG and a PDF with the same text and seed at
0, 25, 50, 75 and 100. Its JSON output includes measured ink bounds in pixels.
Add `--extra-glyphs` and `--pair-bank` to use
additional local samples. Existing output files are preserved. For changes
within a document, use `--mood-map` with `care` values from 0 to 1.
The constant level and timeline options are mutually exclusive.

For photo samples, synthetic Cyrillic letter constructions, and writing scenarios,
see [Handwriting shape generation](specs/handwriting-shape-generation.md).

### Direction by text section

`ink-direction-map` creates a repeatable, editable timeline. Angles are
additional letter slant in degrees relative to the selected style. Positive
values lean the top of a letter right. Negative values lean it left. The
generator interpolates between points across text tokens and formulas.
Handedness is a user preference and is not inferred from a scan.

```text
vanguard document ink-direction-map --output direction.json --base -3 --spread 5 --segments 6 --seed 42
vanguard document handwriting solution.json --glyphs bank.svg --style style.svg --natural-ink --care-level 75 --slant-map direction.json --output notes --format pdf png
vanguard document ink-slant scan.png
```

`ink-slant` reports an exploratory projection-profile estimate per horizontal
ink band. Rotation, diagrams and letter shapes affect the result. The score gap
is uncalibrated and cannot establish handedness or physical pen pressure.
Projection profiles and the distinction between baseline slope and letter slant
are discussed in [Normalization of unconstrained handwritten words in terms of
Slope and Slant Correction](https://www.sciencedirect.com/science/article/pii/S0167865519303046).

### Improved graph and formula layout

Add `--graph-layout v2` to stack equation headings, avoid overlapping or clipped
labels and choose a readable tick stride while keeping every tick mark. It
changes `--plot` and `--carnot` pages only. Add `--formula-layout v2` to add
clearance between fraction rules and nearby glyphs; formulas with an incomplete
ink bank still use vector mathtext. Both flags default to `legacy` and keep
reproducible output for the same seed. The same code is packaged as
`vanguard.ink_graph_v2` and remains available in installed wheels.

```powershell
vanguard document handwriting solution.json --glyphs glyphs.svg --style style.svg `
  --output solution --format pdf --plot -1 7 1 -3 --carnot 588 323.4 1.33333 `
  --graph-layout v2 --formula-layout v2
```

Both v2 flags also work with `--natural-ink`, `--care-level`, `--slant-map`,
`--roundness` and the other writing controls. The v2 graph gets the legacy
baseline metrics only from the unstyled reference, so it does not render an
unused legacy page.

Use `ink-layout-compare` to measure the opt-in layout on a local fixture file.
It prints JSON, keeps the seed from the fixture and does not change any file.

```powershell
vanguard document ink-layout-compare examples/document-generation/ink-v2-fixtures/fixtures.json
```

### Local handwriting onboarding

For photos, printable worksheets and reviewed SVG banks, see [the Russian workflow guide](specs/handwriting-ink-v2-onboarding.md).

### Standalone Handwriting Studio

Для генерации и проверки разнообразных SVG-форм см. [атлас рукописных форм](specs/handwriting-atlas.md).

The [Studio package](../packages/handwriting-studio/README.md) provides a local
review interface and shares its extraction core with `document ink-onboard`.
The portable [skill](../packages/handwriting-studio/skills/handwriting-studio/SKILL.md)
can also be installed in other Agent Skills clients.
