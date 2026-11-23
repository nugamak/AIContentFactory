const en = {
  readinessSelect: "To check publication readiness, select Current master in the player.",
  readinessCheck: "Check publication readiness",
  readinessPending: "Checking the selected master and current source rights…",
  readinessPassed: "At the time of this check, the selected master matched its approval and source rights were confirmed. Nothing was uploaded.",
  readinessRights: "Source rights could not be confirmed. Check the current rights record for the source.",
  readinessChanged: "The approval, version or master could not be confirmed. Refresh the clip and check the current master.",
  readinessFailed: "Could not check publication readiness. You can try again.",
  cutBoundaries: "Cut boundaries", savedCut: "Saved cut", initialCut: "Initial cut",
  draftCut: "Draft · not saved", playbackContext: "Playback source",
  draftCutHint: "Word-based estimate. Exact cut boundaries are determined when you save.",
  boundaryHelp: "First and last words define the draft. Selecting a transcript word only selects and seeks.",
  savedVersion: "Saved version", viewing: "Viewing", noSavedVersion: "Not saved yet", noSelectedMaster: "No current master selected",
  approvalBusy: "An action is in progress. Wait for its result before approving.",
  approvalConflict: "This clip changed elsewhere; your draft is preserved. Review your draft before choosing Discard draft & reload.",
  approvalReadError: "Current review data could not be confirmed. Use Try again below to refresh it; your draft is preserved.",
  approvalUnavailable: "This clip is unavailable for review. Check its diagnostic in the run result or choose another clip.",
  approvalInvalidRange: "The draft boundaries are invalid. Adjust the first and last words, then save the version.",
  approvalSave: "The draft has unsaved changes. Use Save new version before rendering or approving.",
  approvalAlready: "This clip already has an approval. No repeat approval is needed; the decision is shown below.",
  approvalChecking: "Checking the current master. Wait for the status before choosing your next action.",
  approvalRender: "There is no master for approval yet. Use Render master to create it from the saved cut.",
  approvalWait: "The master is not ready yet. Wait for the queued or running operation; status updates automatically.",
  approvalUnconfirmed: "A matching master for the current version cannot be confirmed. Wait for the status to synchronize before approving.",
  approvalRenderProblem: "No usable master is confirmed. Read the render status and any diagnostic below; check the queue before requesting another render.",
  approvalSelect: "Select Current master in the player, then play that file before approving.",
  approvalMediaError: "The selected master could not be loaded. Check the error below; approval stays unavailable until playback succeeds.",
  approvalPlay: "Play the selected master using the video controls, then decide whether to approve it.",
  approvalReady: "The current master is ready for your decision. Use Approve master if you accept this version.",
  runResult: "Run result", runStatus: "Run status", runCompleted: "S1 completed.",
  runNoClips: "No clips were created in this run.",
  runNoReviewable: "None of the clips in this run are currently available for review.",
  createdClips: "Clips created", runId: "Run ID", chooseSource: "Choose another source",
  accountQueue: "Open account queue", queueScope: "The queue shows jobs for the account, not only this run.",
  previewAvailable: "Preview available", previewUnavailable: "Preview unavailable",
  noDiagnostic: "No further diagnostic details were provided.",
  wordHelp: "Arrow keys move focus. Home/End jump. Enter or Space selects and seeks; then set a boundary.",
  findWord: "Find a word",
  findWordHint: "Type a word and press Enter to focus its first match.",
  invalidRange: "The first word must come before or be the last word. Adjust one boundary.",
  noteRequired: "A comment is required when the reason is Other.",
  previewView: "Preview",
  editView: "Edit cut",
  historyView: "History",
  viewLabel: "Review workspace",
  showClips: "Choose clip",
  hideClips: "Close clip list",
  filter: "Clip status",
  saveShort: "Save",
  renderShort: "Render",
  approveShort: "Approve",
  rejectShort: "Reject",
  undoShort: "Clear",
  details: "Technical details",
  sourceTime: "Source time",
  reviewCandidates: "Candidates in Review",
  openReview: "Open Review",
  candidates: "Candidate clips",
  pendingReview: "Awaiting review",
  approvedClips: "Approved clips",
  readyMasters: "Ready masters",
  libraryScope: "Candidates and working masters live in Review. This Library does not yet list exported assets.",
  libraryRights: "A ready master is not an export or a published post. Creative approval does not grant publishing rights.",
  libraryEmpty: "No finished assets listed",
  libraryEmptyText: "Your candidate clips are in Review. Exported assets and published content are separate stages.",
  renderIdle: "Render the saved cut when you are ready. The original cut can be rendered without saving a duplicate.",
  renderQueued: "Waiting for a CPU worker. This status updates automatically.",
  renderRunning: "Rendering the current saved cut. Keep editing after this operation finishes.",
  renderReady: "The current master is ready. Open and play it before approval.",
  renderFailed: "The master is unavailable. Read the diagnostic and check the queue before requesting again.",
  queueLink: "Open queue",
  renderWaiting: "Checking master status…",
  noteUnavailable: "Earlier comments are not available in this view.",
  decision: "Current decision",
  changedElsewhere: "A newer version is available.",
  appliedRefresh: "Change accepted. Refresh the clip to verify its current state.",
  savedMasterReady: "Version saved. A matching master is already available.",
  boundaryStart: "Start",
  boundaryEnd: "End",

  title: "Review studio", subtitle: "Find the moment. Shape the cut. Make the call.",
  inbox: "Review inbox", run: "Source run", all: "All clips", NEW: "To review", APPROVED: "Approved", REJECTED: "Rejected",
  clips: "Clips", empty: "Your next great clip starts here", emptyText: "Completed clipping runs appear here with their previews and transcripts. No completed runs are available for this account yet.",
  missing: "This run or clip is not in this account's inbox.", noFilter: "No clips match this filter.",
  refresh: "Refresh", suggestion: "S1 preview", master: "Current master", player: "Clip preview",
  previewHint: "Original suggestion preview. Saved edits appear only in a newly rendered master.",
  masterHint: "Master of the current saved version. Watch it before approval.",
  masterChanged: "The selected master is no longer current. Select Current master to open the new file.",
  noPreview: "No playable preview available", mediaError: "The video could not be loaded. Refresh to check the stored artifact.",
  transcript: "Transcript & cut", transcriptHint: "Choose the first and last words. Saved boundaries include the canonical lead and tail.",
  first: "First word", last: "Last word", setStart: "Set start at selected word", setEnd: "Set end at selected word", selected: "Selected word",
  source: "SOURCE", duration: "Duration", frame: "Framing", blur: "Fit with blurred background", center: "Center crop",
  captions: "Plain captions · Inter",
  captionWord: "Caption text for selected word", originalWord: "Original word", resetCaptionWord: "Use original word",
  selectCaptionWord: "Select a word inside the clip to correct its caption.",
  invalidCaptionWord: "Each correction must be one word of up to 128 characters, without spaces or control characters.",
  captionsHelp: "Save a new version, render its master, then play it before approving.",
  captionPresetUnknown: "This run has no supported Inter preset. Your draft is preserved. You can save with captions off.",
  save: "Save new version", saving: "Saving…", saved: "Version saved. Render the master to see your changes.",
  clean: "Saved", unsaved: "Unsaved changes", seed: "Original cut", version: "Version",
  render: "Render master", rendering: "Render requested. Waiting for a worker.", renderHint: "A CPU worker is required. Status updates automatically; requests are never repeated automatically.",
  approve: "Approve master", reject: "Reject clip", undo: "Clear decision", reason: "Rejection reason", note: "Note (up to 500 characters)", confirmReject: "Confirm rejection", cancel: "Cancel",
  approvalHint: "Save changes, render the current version, then open and play its master to enable approval.",
  approved: "Current master approved.", rejected: "Clip rejected.", cleared: "Decision cleared.",
  conflict: "This clip changed elsewhere. Your draft is preserved. Reload the current version before another action.",
  reload: "Discard draft & reload", busy: "Working…", history: "Version history", historyHint: "Restoring a cut creates a new version; existing history is preserved.",
  restore: "Restore as new version", current: "Current", noHistory: "The original cut has not been saved as a version yet.",
  why: "Why this moment", rights: "Source rights at the start of this run", rightsHint: "Publishing requires confirmed source rights, even after creative approval.",
  qa: "Technical check", outside: "This word is outside the displayed video. Save and render the new cut to preview it.",
  unavailable: "Review is unavailable for this clip.", previous: "Previous clip", next: "Next clip",
  pending: "Loading review…", retry: "Try again", saveFirst: "Save or discard your draft before changing clips or runs.",
  loadFailed: "Review data is unavailable.", uncertain: "Request failed. Its outcome may be unknown. Refresh before deciding whether to submit again.",
  NOT_STARTED: "Not rendered", UNAVAILABLE: "Unavailable", QUEUED: "Queued", RUNNING: "Rendering", RETRYING: "Worker retry scheduled", FAILED: "Render failed", CANCELLED: "Cancelled", READY: "Master ready",
  NOT_INTERESTING: "Not interesting", WEAK_HOOK: "Weak hook", BAD_START: "Bad start", BAD_END: "Bad ending", DUPLICATE: "Duplicate", AUDIO_ISSUE: "Audio issue", VIDEO_ISSUE: "Video issue", CONTENT_MISMATCH: "Content mismatch", RIGHTS_CONCERN: "Rights concern", OTHER: "Other",
};
type Copy = { [K in keyof typeof en]: string };
const ru: Copy = {
  readinessSelect: "Для проверки готовности к публикации выберите «Текущий master» в плеере.",
  readinessCheck: "Проверить готовность к публикации",
  readinessPending: "Проверяем выбранный master и текущие права на исходник…",
  readinessPassed: "На момент проверки выбранный master соответствовал одобрению, права на исходник подтверждены. Ничего не загружено.",
  readinessRights: "Не удалось подтвердить права на исходник. Проверьте текущую запись о правах на этот файл.",
  readinessChanged: "Не удалось подтвердить одобрение, версию или master. Обновите клип и проверьте текущий master.",
  readinessFailed: "Не удалось проверить готовность к публикации. Можно повторить проверку.",
  cutBoundaries: "Границы клипа", savedCut: "Сохранённый диапазон", initialCut: "Исходный диапазон",
  draftCut: "Черновик · не сохранён", playbackContext: "Источник воспроизведения",
  draftCutHint: "Предварительный интервал по словам. Точные границы определяются при сохранении.",
  boundaryHelp: "Первое и последнее слово задают черновик. Выбор слова в тексте только выделяет его и перематывает видео.",
  savedVersion: "Сохранённая версия", viewing: "Сейчас открыт", noSavedVersion: "Ещё не сохранена", noSelectedMaster: "Актуальный master не выбран",
  approvalBusy: "Выполняется действие. Дождитесь результата перед одобрением.",
  approvalConflict: "Клип изменился в другом окне; черновик сохранён. Проверьте свои правки перед выбором «Сбросить черновик и обновить».",
  approvalReadError: "Не удалось подтвердить актуальные данные. Нажмите «Повторить» ниже, чтобы обновить их; черновик сохранён.",
  approvalUnavailable: "Клип недоступен для проверки. Посмотрите диагностику в результате прогона или выберите другой клип.",
  approvalInvalidRange: "Границы черновика некорректны. Исправьте первое и последнее слово, затем сохраните версию.",
  approvalSave: "В черновике есть несохранённые правки. Нажмите «Сохранить новую версию» перед рендером или одобрением.",
  approvalAlready: "Для клипа уже есть одобрение. Повторять его не нужно; решение показано ниже.",
  approvalChecking: "Проверяется текущий master. Дождитесь статуса, чтобы выбрать следующий шаг.",
  approvalRender: "Master для одобрения ещё нет. Нажмите «Создать master» для сохранённой нарезки.",
  approvalWait: "Master ещё не готов. Дождитесь завершения задания в очереди или рендера; статус обновится автоматически.",
  approvalUnconfirmed: "Не удалось подтвердить master текущей версии. Дождитесь согласованного статуса перед одобрением.",
  approvalRenderProblem: "Доступный master не подтверждён. Проверьте статус рендера и диагностику ниже, затем очередь перед новым запросом.",
  approvalSelect: "Выберите «Текущий master» в плеере и воспроизведите этот файл перед одобрением.",
  approvalMediaError: "Выбранный master не удалось загрузить. Проверьте ошибку ниже; одобрение недоступно до успешного воспроизведения.",
  approvalPlay: "Воспроизведите выбранный master кнопкой плеера, затем решите, можно ли его одобрить.",
  approvalReady: "Текущий master готов к вашему решению. Нажмите «Одобрить master», если принимаете эту версию.",
  runResult: "Результат прогона", runStatus: "Статус прогона", runCompleted: "S1 завершён.",
  runNoClips: "В этом прогоне не создано клипов.",
  runNoReviewable: "Сейчас ни один клип этого прогона не доступен для проверки.",
  createdClips: "Создано клипов", runId: "ID прогона", chooseSource: "Выбрать другой исходник",
  accountQueue: "Открыть очередь аккаунта", queueScope: "Очередь показывает задания аккаунта, а не только этого прогона.",
  previewAvailable: "Превью доступно", previewUnavailable: "Превью недоступно",
  noDiagnostic: "Дополнительные диагностические сведения не предоставлены.",
  wordHelp: "Стрелки перемещают фокус. Home/End переходят к краям. Enter или пробел выбирает слово и перематывает видео; затем задайте границу.",
  findWord: "Найти слово",
  findWordHint: "Введите слово и нажмите Enter, чтобы перейти к первому совпадению.",
  invalidRange: "Начало должно быть раньше конца или совпадать с ним. Измените одну из границ.",
  noteRequired: "Для причины «Другое» нужен комментарий.",
  previewView: "Просмотр",
  editView: "Границы",
  historyView: "История",
  viewLabel: "Рабочая область Review",
  showClips: "Выбрать клип",
  hideClips: "Закрыть список",
  filter: "Статус клипов",
  saveShort: "Сохранить",
  renderShort: "Создать",
  approveShort: "Одобрить",
  rejectShort: "Отклонить",
  undoShort: "Снять",
  details: "Технические сведения",
  sourceTime: "Время источника",
  reviewCandidates: "Кандидаты в Review",
  openReview: "Открыть Review",
  candidates: "Клипы-кандидаты",
  pendingReview: "Ждут проверки",
  approvedClips: "Одобренные клипы",
  readyMasters: "Готовые master",
  libraryScope: "Кандидаты и рабочие master находятся в Review. В этой библиотеке пока нет списка экспортированных ассетов.",
  libraryRights: "Готовый master ещё не является экспортом или публикацией. Творческое одобрение не даёт прав на публикацию.",
  libraryEmpty: "Готовые ассеты пока не представлены",
  libraryEmptyText: "Клипы-кандидаты находятся в Review. Экспортированные ассеты и опубликованный контент относятся к другим этапам.",
  renderIdle: "Создайте master сохранённой нарезки. Исходную нарезку можно обработать без сохранения копии.",
  renderQueued: "Ожидается свободный CPU-воркер. Статус обновляется автоматически.",
  renderRunning: "Создаётся master текущей сохранённой нарезки.",
  renderReady: "Текущий master готов. Откройте и воспроизведите его перед одобрением.",
  renderFailed: "Master недоступен. Посмотрите диагностику и проверьте очередь перед новым запросом.",
  queueLink: "Открыть очередь",
  renderWaiting: "Проверяется состояние master…",
  noteUnavailable: "Прошлые комментарии в этом представлении недоступны.",
  decision: "Текущее решение",
  changedElsewhere: "Появилась новая версия.",
  appliedRefresh: "Изменение принято. Обновите клип, чтобы проверить текущее состояние.",
  savedMasterReady: "Версия сохранена. Подходящий master уже готов.",
  boundaryStart: "Начало",
  boundaryEnd: "Конец",

  title: "Студия Review", subtitle: "Найдите момент. Соберите клип. Примите решение.",
  inbox: "Очередь Review", run: "Исходный запуск", all: "Все клипы", NEW: "На проверку", APPROVED: "Одобрено", REJECTED: "Отклонено",
  clips: "Клипы", empty: "Здесь начинается следующий клип", emptyText: "Завершённые запуски нарезки появятся здесь с превью и расшифровкой. У этого аккаунта пока нет завершённых запусков.",
  missing: "Этот запуск или клип отсутствует в очереди выбранного аккаунта.", noFilter: "Нет клипов с таким статусом.",
  refresh: "Обновить", suggestion: "Превью S1", master: "Текущий master", player: "Просмотр клипа",
  previewHint: "Исходное превью предложения. Сохранённые правки видны только в новом master.",
  masterHint: "Master текущей сохранённой версии. Просмотрите его перед одобрением.",
  masterChanged: "Выбранный master больше не актуален. Выберите текущий master, чтобы открыть новый файл.",
  noPreview: "Нет доступного видео", mediaError: "Не удалось загрузить видео. Обновите данные, чтобы проверить артефакт.",
  transcript: "Расшифровка и границы", transcriptHint: "Выберите первое и последнее слова. При сохранении добавляются предусмотренные отступы.",
  first: "Первое слово", last: "Последнее слово", setStart: "Начать с выбранного слова", setEnd: "Закончить выбранным словом", selected: "Выбранное слово",
  source: "SOURCE", duration: "Длительность", frame: "Кадрирование", blur: "Вписать с размытым фоном", center: "Центральная обрезка",
  captions: "Обычные субтитры · Inter",
  captionWord: "Текст выбранного слова в субтитрах", originalWord: "Исходное слово", resetCaptionWord: "Вернуть исходное слово",
  selectCaptionWord: "Выберите слово в границах клипа, чтобы исправить его в субтитрах.",
  invalidCaptionWord: "Введите одно слово длиной до 128 символов без пробелов и управляющих знаков.",
  captionsHelp: "Сохраните новую версию, создайте её master и воспроизведите его перед одобрением.",
  captionPresetUnknown: "Для этого прогона нет поддерживаемого стиля Inter. Черновик сохранён. Можно сохранить версию без субтитров.",
  save: "Сохранить новую версию", saving: "Сохранение…", saved: "Версия сохранена. Создайте master, чтобы увидеть правки.",
  clean: "Сохранено", unsaved: "Есть правки", seed: "Исходная нарезка", version: "Версия",
  render: "Создать master", rendering: "Render запрошен. Ожидается worker.", renderHint: "Нужен CPU worker. Статус обновляется автоматически; запросы автоматически не повторяются.",
  approve: "Одобрить master", reject: "Отклонить клип", undo: "Снять решение", reason: "Причина отклонения", note: "Комментарий (до 500 символов)", confirmReject: "Подтвердить отклонение", cancel: "Отмена",
  approvalHint: "Сохраните правки, создайте master текущей версии, затем откройте и воспроизведите его для одобрения.",
  approved: "Текущий master одобрен.", rejected: "Клип отклонён.", cleared: "Решение снято.",
  conflict: "Клип изменился в другом окне. Черновик сохранён. Загрузите текущую версию перед следующим действием.",
  reload: "Сбросить черновик и обновить", busy: "Выполняется…", history: "История версий", historyHint: "Восстановление создаёт новую версию, сохраняя историю.",
  restore: "Восстановить новой версией", current: "Текущая", noHistory: "Исходная нарезка ещё не сохранена как версия.",
  why: "Почему этот момент", rights: "Права на исходник на момент запуска", rightsHint: "Даже после одобрения клипа для публикации нужны подтверждённые права на исходник.",
  qa: "Техническая проверка", outside: "Это слово вне показанного видео. Сохраните границы и создайте новый master.",
  unavailable: "Для этого клипа Review недоступен.", previous: "Предыдущий клип", next: "Следующий клип",
  pending: "Загрузка Review…", retry: "Повторить", saveFirst: "Сохраните или сбросьте черновик перед сменой клипа или запуска.",
  loadFailed: "Данные Review недоступны.", uncertain: "Запрос завершился ошибкой. Результат может быть неизвестен. Обновите данные перед повторной отправкой.",
  NOT_STARTED: "Не создан", UNAVAILABLE: "Недоступен", QUEUED: "В очереди", RUNNING: "Создаётся", RETRYING: "Воркер запланировал повтор", FAILED: "Ошибка создания master", CANCELLED: "Отменён", READY: "Master готов",
  NOT_INTERESTING: "Неинтересно", WEAK_HOOK: "Слабое начало", BAD_START: "Неверное начало", BAD_END: "Неверный конец", DUPLICATE: "Дубликат", AUDIO_ISSUE: "Проблема звука", VIDEO_ISSUE: "Проблема видео", CONTENT_MISMATCH: "Несоответствие содержания", RIGHTS_CONCERN: "Сомнения в правах", OTHER: "Другое",
};
export const reviewCopy = (lang: string): Copy => lang === "ru" ? ru : en;

const RU_REASONS: Record<string, [string, string]> = {
  "PAUSE_START": [
    "Начало совпадает с паузой",
    "Начало не совпадает с паузой"
  ],
  "PAUSE_END": [
    "Конец совпадает с паузой",
    "Конец не совпадает с паузой"
  ],
  "BOUNDARY_NO_PAUSE": [
    "Границы учитывают речь",
    "У границы нет паузы"
  ],
  "DURATION_FIT": [
    "Подходящая длительность клипа",
    "Длительность требует внимания"
  ],
  "PACE_FIT": [
    "Комфортный темп речи",
    "Темп речи требует внимания"
  ],
  "DEAD_AIR": [
    "Мало тишины",
    "Есть длинные паузы"
  ],
  "OPENING_DENSITY": [
    "Содержательное начало",
    "Начало малосодержательно"
  ],
  "HOOK_QUESTION": [
    "Вопрос в начале",
    "Вопрос в начале"
  ],
  "HOOK_NUMBER": [
    "Конкретные числа в начале",
    "Числа в начале"
  ],
  "HOOK_DIRECT_ADDRESS": [
    "Прямое обращение в начале",
    "Прямое обращение в начале"
  ],
  "HOOK_CONTRAST": [
    "Контраст в начале",
    "Контраст в начале"
  ],
  "FILLER_OPENING": [
    "Чёткое начало",
    "В начале есть слова-паразиты"
  ],
  "ANAPHORA_OPENING": [
    "Понятное начало",
    "Начало с отсылкой к предыдущей речи"
  ],
  "DANGLING_START": [
    "Самостоятельное начало",
    "Начало обрывает мысль"
  ],
  "DANGLING_END": [
    "Завершённая мысль",
    "Мысль обрывается в конце"
  ],
  "CLOSURE_CUE": [
    "Есть признак завершения мысли",
    "Завершение требует внимания"
  ],
  "TOPIC_BOUNDARY": [
    "Граница темы",
    "Граница темы требует внимания"
  ],
  "COHESIVE": [
    "Связный фрагмент",
    "Связность требует внимания"
  ],
  "DISTINCTIVE_TERMS": [
    "Есть характерные термины",
    "Термины требуют внимания"
  ],
  "LOW_ASR_CONFIDENCE": [
    "Распознавание уверенное",
    "Низкая уверенность распознавания"
  ],
  "HALLUCINATION_IN_WINDOW": [
    "Проверка распознавания",
    "Возможно ошибочное распознавание"
  ],
  "SCENE_ALIGNED": [
    "Граница совпадает со сменой сцены",
    "Смена сцены у границы"
  ],
  "INTRO_ZONE": [
    "Вне вступления",
    "Фрагмент из вступления"
  ],
  "OUTRO_ZONE": [
    "Вне окончания",
    "Фрагмент из окончания"
  ],
  "CTA_OR_SPONSOR": [
    "Проверка рекламных фраз",
    "Есть призыв к действию или спонсорский текст"
  ],
  "REPETITION": [
    "Без заметных повторов",
    "Есть повторы"
  ]
};
export function reasonText(code: string, kind: string, fallback: string, lang: string): string {
  const pair = RU_REASONS[code];
  return lang === "ru" && pair ? pair[kind === "CAUTION" ? 1 : 0] : fallback;
}
