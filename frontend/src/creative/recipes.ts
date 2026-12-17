import type { Message } from "./types";

type Beat = [scene: string, action: string, dialogue: string, camera: "static" | "dolly_in" | "dolly_out"];
type Category = "OWN_PRODUCT" | "SPONSORSHIP" | "AFFILIATE" | "PLATFORM_REVENUE";
export interface Recipe {
  category: Category;
  angle: string;
  name: string;
  alternate: string;
  beats: [Beat, Beat, Beat];
  placement: string;
  checks: string;
}

// Original scripts for an owned design or a layout service. The visual instructions describe desired takes.
// Editing copy is allowed. A new opening alone does not count as a new story.
export function recipes(t: Message): Recipe[] {
  const own = {
    category: "OWN_PRODUCT", placement: t("Работа в кадре с начала. В конце оставьте место для названия.", "Show the work from the start. Leave room for a title at the end."),
    checks: t("Права на рисунок, голос и макеты. Сверьте результат с оригиналом и подтвердите условия показа.",
      "Verify artwork, voice and mockup rights. Check the original against the result and confirm placement terms."),
  } as const;
  return [
    { ...own, angle: "demo", name: t("Демонстрация", "Demonstration"),
      alternate: t("Как рисунок выглядит на обложке?", "How does the artwork look on a cover?"),
      beats: [
        [t("Оригинал на листе", "Original on a sheet"), t("Показать весь рисунок по центру без обрезки", "Center the original with all edges visible"),
          t("Вот мой рисунок в полный размер.", "Here is my full illustration."), "static"],
        [t("Деталь рисунка", "Artwork detail"), t("Приблизить край рисунка до крупного плана", "Move in on the edge of the artwork"),
          t("Вблизи хорошо видно контур.", "Look closely at the outline."), "dolly_in"],
        [t("Обложка", "Cover reveal"), t("Открыть макет обложки с тем же рисунком и полями", "Reveal the cover with the same design and margins"),
          t("Хотите такую обложку? Пришлите формат.", "Want a cover like this? Send the dimensions."), "dolly_out"],
      ] },
    { ...own, angle: "problem", name: t("Проблема и решение", "Problem and solution"),
      alternate: t("При обрезке пропала важная деталь?", "Did the crop hide an important detail?"),
      beats: [
        [t("Тесная рамка", "Tight frame"), t("Начать с правого края рисунка, обрезанного рамкой", "Start on the artwork clipped at the right edge"),
          t("Видите, край ушёл за рамку?", "See the edge outside the frame?"), "static"],
        [t("Поля вокруг силуэта", "Space around the shape"), t("Уменьшить рисунок до появления всего силуэта", "Pull back until the entire outline fits"),
          t("Уменьшим масштаб и вернём поля.", "Scale it down to restore the margins."), "dolly_out"],
        [t("Исправленная версия", "Corrected layout"), t("Удержать исправленный вариант с запасом справа", "Hold the correction with space on the right"),
          t("Для подгонки пришлите размер рамки.", "Send the frame size for a custom fit."), "static"],
      ] },
    { ...own, angle: "comparison", name: t("Сравнение", "Comparison"),
      alternate: t("Какой фон подойдёт к рисунку?", "Which background suits the design?"),
      beats: [
        [t("Светлая подложка", "Light mount"), t("Показать лист на светлой подложке в левой части кадра", "Place the sheet to the left on a light mount"),
          t("Сначала посмотрим на светлый фон.", "First look at the light background."), "static"],
        [t("Тёмная подложка", "Dark mount"), t("Сменить только подложку на тёмную при том же масштабе", "Cut to a dark mount at the same scale"),
          t("Теперь сменим только фон на тёмный.", "Now change only the background to dark."), "static"],
        [t("Два оформления", "Two layouts"), t("Поставить оба оформления рядом для прямого сравнения", "Reveal both versions side by side"),
          t("Какой вариант вам ближе? Напишите.", "Which do you prefer? Tell me."), "dolly_out"],
      ] },
    { ...own, angle: "howto", name: t("Инструкция", "How-to"),
      alternate: t("С чего начать макет открытки?", "Where do you start a postcard layout?"),
      beats: [
        [t("Поле открытки", "Card canvas"), t("Разместить лист в нижней половине пустой открытки", "Place the image in the lower half of a blank card"),
          t("Поставьте рисунок внизу открытки.", "Place the artwork near the bottom."), "dolly_out"],
        [t("Линия отступа", "Margin guide"), t("Подвести левый край рисунка к линии отступа", "Align the left edge with the margin guide"),
          t("Выровняйте его по левому краю.", "Line it up with the left margin."), "static"],
        [t("Место для подписи", "Space for a message"), t("Убрать направляющую и показать пустое поле сверху", "Remove the guide and show the empty space above"),
          t("Оставьте место для подписи. Сохраните пример.", "Leave room for a note. Save this example."), "static"],
      ] },
    { ...own, angle: "objection", name: t("Ответ на возражение", "Answer an objection"),
      alternate: t("Что останется видно в миниатюре?", "What will still show in a thumbnail?"),
      beats: [
        [t("Проверка миниатюры", "Thumbnail check"), t("Отдалить до маленькой копии в центре экрана", "Pull back to a small centered thumbnail"),
          t("А если в миниатюре потеряются детали?", "What if the details disappear at this size?"), "dolly_out"],
        [t("Проверка читаемости", "Readability test"), t("Увеличить миниатюру, сохранив пропорции оригинала", "Enlarge the thumbnail with its proportions fixed"),
          t("Увеличим и сравним с оригиналом.", "Zoom in and compare it to the original."), "dolly_in"],
        [t("Проба размера", "Size proof"), t("Разместить маленькую пробу под крупным оригиналом", "Place a small proof under the larger original"),
          t("Для проверки пришлите размер значка.", "Send your icon size for a proof."), "static"],
      ] },
    { category: "SPONSORSHIP", angle: "sponsor", name: t("Размещение для спонсора", "Sponsor placement"),
      placement: t("Маркировка по условиям. Отдельно согласуйте плашку и интервал в Daily.",
        "Check disclosure rules. Clear the graphic and its Daily interval separately."),
      checks: t("Договор, рекламные права, согласованная реплика и точная версия ролика.",
        "Check the agreement, commercial grants, approved wording and exact master."),
      alternate: t("Покажу оформление для партнёра.", "Here is the partner layout."),
      beats: [
        [t("Партнёрский проект", "Partner project"), t("Показать собственный эскиз на столе", "Show the original sketch on the desk"),
          t("Это макет для партнёрского проекта.", "This layout is for a partner project."), "static"],
        [t("Резерв под знак", "Space for the mark"), t("Опустить рисунок ниже зоны согласованной плашки", "Keep the artwork below the cleared banner area"),
          t("Сверху оставим место для знака.", "Leave space for the mark above."), "dolly_out"],
        [t("Макет партнёра", "Partner layout"), t("Удержать макет целиком, не дорисовывать логотип", "Hold the entire layout without generating a logo"),
          t("Посмотрите условия в описании.", "See the terms in the description."), "static"],
      ] },
    { category: "AFFILIATE", angle: "affiliate", name: t("Партнёрский выбор", "Affiliate selection"),
      placement: t("Привязка товара выполняется отдельно в VK AdBlogger. Сверьте ссылку и маркировку.",
        "Attach the product separately in VK AdBlogger. Check the issued link and disclosures."),
      checks: t("Подтвердите оффер, срок, права на изображение, правила об ИИ и точность карточки.",
        "Confirm offer, expiry, image rights, AI terms and listing accuracy."),
      alternate: t("Сравниваете несколько вариантов?", "Comparing a few options?"),
      beats: [
        [t("Форма предмета", "Object shape"), t("Показать предмет целиком на однотонном фоне", "Show the full product on a plain background"),
          t("На что посмотреть перед выбором?", "What should you look at before choosing?"), "static"],
        [t("Видимая отделка", "Visible finish"), t("Приблизить деталь без изменения её формы", "Move closer without altering the shape"),
          t("Рассмотрите форму и отделку.", "Look at the shape and finish."), "dolly_in"],
        [t("Проверка по карточке", "Listing check"), t("Вернуть исходный ракурс для сверки с карточкой", "Return to the reference angle for a listing check"),
          t("Сверьте характеристики в карточке товара.", "Check the specifications on the product page."), "dolly_out"],
      ] },
    { category: "PLATFORM_REVENUE", angle: "creator", name: t("Авторское наблюдение", "Creator study"),
      placement: t("Без товарной ссылки и рекламной плашки.", "No product link or sponsor graphic."),
      checks: t("Проверьте авторство, лицензии и условия программы платформы. Выплаты неизвестны.",
        "Check authorship, licenses and platform eligibility. Payout is unknown."),
      alternate: t("Как крупность меняет восприятие?", "How does framing change what you see?"),
      beats: [
        [t("Общий план", "Wide shot"), t("Оставить исходник по центру с широкими полями", "Frame the original with broad margins"),
          t("Что видно на общем плане?", "What do you see in the wide shot?"), "static"],
        [t("Фрагмент контура", "A section of outline"), t("Перевести внимание на одну линию", "Move close to one line in the illustration"),
          t("Что вы заметили вблизи?", "What do you notice up close?"), "dolly_in"],
        [t("Возврат к целому", "Pull back"), t("Отойти от линии и показать её место в рисунке", "Reveal where the line belongs in the artwork"),
          t("Сравните с общим планом.", "Compare it with the wide shot."), "dolly_out"],
      ] },
  ];
}
