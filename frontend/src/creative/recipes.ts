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
    { category: "SPONSORSHIP", angle: "ugc", name: t("UGC · показ от автора", "UGC · creator demo"),
      placement: t("Назовите рекламу в начале. Согласуйте маркировку, плашку и срок показа.",
        "Disclose the ad up front. Clear the label, overlay and display window."),
      checks: t("Согласуйте бриф и голос. Не придумывайте отзыв, покупку или результат.",
        "Clear the brief and voice. Do not invent a review, purchase or outcome."),
      alternate: t("Реклама. Покажу макет изнутри.", "Ad. Here is a closer look at the layout."),
      beats: [
        [t("Рекламный эскиз", "Ad sketch"), t("Показать эскиз и место для названия", "Show the sketch and leave room for a title"),
          t("Реклама. Вот эскиз для обложки.", "Ad. Here is a cover sketch."), "static"],
        [t("Авторская правка", "Creator edit"), t("Сместить иллюстрацию вправо под плашкой", "Move the illustration right below the label"),
          t("Я оставляю слева место для текста.", "I leave some room on the left for text."), "static"],
        [t("Пример для брифа", "Brief example"), t("Показать рамку заголовка слева от рисунка", "Show a title box to the left of the artwork"),
          t("Какая надпись сюда подойдёт?", "What title would fit here?"), "static"],
      ] },
    { category: "PLATFORM_REVENUE", angle: "lesson", name: t("Урок · проверка полей", "Lesson · check the margins"),
      placement: t("Без рекламного слоя. Оставьте направляющие видимыми.", "No placement. Keep the guides visible."),
      checks: t("Сверьте границы с макетом. Поля в примере условные.", "Check the layout. The guides are illustrative."),
      alternate: t("Как проверить поля на обложке?", "How can you check the cover margins?"),
      beats: [
        [t("Макет у края", "Artwork at the edge"), t("Придвинуть рисунок к левому краю листа", "Place the artwork against the left edge"),
          t("Слева почти нет отступа.", "There is almost no margin on the left."), "static"],
        [t("Линии полей", "Margin guides"), t("Наложить две вертикальные направляющие", "Show two vertical guides over the layout"),
          t("Левая линия заходит на рисунок.", "The left guide crosses the artwork."), "static"],
        [t("Проверка зазора", "Check the gap"), t("Поставить весь рисунок между линиями", "Fit the entire picture between the guides"),
          t("Проверьте оба отступа на своём макете.", "Check both margins on your own layout."), "static"],
      ] },
    { category: "PLATFORM_REVENUE", angle: "story", name: t("История · две карточки", "Story · two cards"),
      placement: t("Без рекламы. Покажите исходник и оба результата.", "No ad. Show the original and both outputs."),
      checks: t("Сверьте факты по двум исходным макетам. Не приписывайте им продажи.",
        "Verify the facts against the two layouts. Never infer sales."),
      alternate: t("Как из одного рисунка вышло две карточки?", "How did one picture become two cards?"),
      beats: [
        [t("Исходный лист", "Original sheet"), t("Показать единственный рисунок на листе", "Show a single illustration on the page"),
          t("Сначала был только один рисунок.", "It started with just one drawing."), "static"],
        [t("Парная раскладка", "Paired layout"), t("Повторить рисунок на второй половине", "Repeat the drawing on the other half"),
          t("На листе поместились две копии.", "Two copies fit on one page."), "static"],
        [t("Линия разреза", "Cut line"), t("Провести линию ровно между копиями", "Draw a cut line halfway between the copies"),
          t("Посчитайте, сколько вышло карточек.", "Count the cards after the cut."), "static"],
      ] },
  ];
}

export interface RecipeCard {
  id: string;
  version: 1;
  name: string;
  category: Category;
  selection: "editorial";
  open: { section: "storyboard"; template: string; angle: string } | { section: "review"; action: "choose-source" };
  inputs: string;
  process: string;
  capability: string;
  resources: { externalCalls: 0; localEngine: string; durationSeconds: 15 | null; ratio: "9:16" | null };
  voiceAndCaptions: string;
  rights: string;
  placement: string;
  cta: string | null;
  preview: { kind: "storyboard"; shots: Recipe["beats"] } | { kind: "source"; steps: string[] };
}

const templates: Record<Category, string> = {
  OWN_PRODUCT: "original.own", SPONSORSHIP: "original.sponsor",
  AFFILIATE: "original.affiliate", PLATFORM_REVENUE: "original.creator",
};

// Planning data only. Do not associate a demonstration with a user's account or Review master.
export function recipeCard(r: Recipe, t: Message): RecipeCard {
  return {
    id: "story." + r.angle, version: 1, selection: "editorial", name: r.name, category: r.category,
    open: {section:"storyboard", template:templates[r.category], angle:r.angle},
    inputs: t("Предмет PNG и три макета или дубля с правами. Сверьте каждую сцену с оригиналом.",
      "One prop PNG plus three cleared layouts or takes. Check each against the original."),
    process: t("Сохраните раскадровку. В Daily выберите три вида, соберите выпуск и откройте текущий мастер в Review.",
      "Freeze the storyboard. Select three views in Daily, assemble and open its current master in Review."),
    capability: t("Для PNG достаточно монтажа на CPU. Генерация видео не требуется.",
      "Stills need CPU assembly only. Video generation is optional."),
    resources: {externalCalls:0, localEngine:"FFmpeg", durationSeconds:15, ratio:"9:16"},
    voiceAndCaptions: t("Три реплики до 5 с. Локальный голос или свои WAV. Подтвердите права и проверьте субтитр каждой сцены.",
      "Three lines up to 5 s. Local voice or your own WAVs. Verify rights and each caption."),
    rights:r.checks, placement:r.placement, cta:r.beats[2][2], preview:{kind:"storyboard", shots:r.beats},
  };
}

export function sourceCard(t: Message): RecipeCard {
  return {
    id:"source.excerpt", version:1, selection:"editorial", category:"PLATFORM_REVENUE",
    name:t("Отрывок из своей записи", "Excerpt from an owned recording"),
    open:{section:"review", action:"choose-source"},
    inputs:t("Разрешённая запись с расшифровкой и исходным превью в Review.",
      "A cleared recording with a transcript and source preview in Review."),
    process:t("Откройте клип. Проверьте начало и конец по исходнику. Сохраните новую версию и соберите её мастер.",
      "Open a clip. Check both edges in the source. Save a new edit and render that version."),
    capability:t("Нужны таймкоды слов. При готовой расшифровке повторное распознавание не требуется.",
      "Requires timed words. No new transcription for an existing transcript."),
    resources:{externalCalls:0, localEngine:"FFmpeg", durationSeconds:null, ratio:null},
    voiceAndCaptions:t("Сохраните оригинальную речь. Сверьте текст с записью.", "Keep original speech. Check captions against the recording."),
    rights:t("Проверьте право на монтаж, голоса и музыку. Выплаты не гарантированы.",
      "Check editing, voice and music rights. Payouts are not guaranteed."),
    placement:t("Без рекламной вставки.", "No placement."), cta:null,
    preview:{kind:"source",steps:[t("Вопрос","Question"),t("Ответ","Answer"),t("Пауза после ответа","Pause after the answer")]},
  };
}
