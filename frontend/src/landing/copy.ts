const en = {
  title: "AI Content Factory · Local-first video studio",
  skip: "Skip to content",
  nav: "Main navigation",
  language: "Page language",
  links: { workflow: "Workflow", tools: "Local & connected tools", faq: "FAQ" },
  open: "Open Factory",
  explore: "Explore the workflow",
  hero: {
    label: "Local-first video production",
    first: "From first idea",
    second: "to final cut.",
    description: "Plan original videos and cut shorts from recordings you have permission to use. Keep scripts, scenes, edits and review in one workspace.",
    preview: "Inside Factory",
    sample: "Review workspace · demo material",
    alt: "Factory Review showing a vertical clip preview, editable cut boundaries, and a transcript.",
  },
  workflow: {
    title: "A workflow for every release",
    description: "Build an original video from a brief or start with an authorized recording and turn it into short clips.",
    steps: [
      ["Set up a profile", "Create a ContentAccount for each channel or brand. Set the language, schedule, budget and destinations per account."],
      ["Choose the story", "Write a brief for Daily production or use YouTube Discovery to shortlist ideas. Attach recordings you have permission to use."],
      ["Write & plan", "Draft or generate a local script proposal, revise it and save a versioned storyboard with the shots you intend to use."],
      ["Record & generate", "Create local voice tracks in Avatar Studio. In Daily, queue a supported ComfyUI shot or import a rendered take."],
      ["Edit & review", "Assemble takes or trim suggested clips, edit captions and keep versions in the library. Review the exact rendered master before approval."],
      ["Prepare a release", "Stage and rehearse a schedule in Social Hub. The separate YouTube private-upload and X pilot paths depend on account setup."],
    ],
  },
  tools: {
    title: "Use the tools you already run",
    description: "Choose local tools for processing on your machine and connect supported external services when the workflow calls for them.",
    cards: [
      { title: "On your workstation", label: "Available with setup", body: "Run local script proposals, Piper voice tracks, transcription and FFmpeg assembly. GPU and disk use depend on the models, source length and output format." },
      { title: "Connected providers", label: "Account or provider required", body: "Use supported OpenAI-compatible text endpoints and YouTube discovery. External calls depend on credentials, provider capabilities and the account’s spending controls." },
      { title: "Scene generation", label: "Local preview profile", body: "With a configured ComfyUI service and GPU worker, Daily can queue supported five-second Wan previews and collect the take. Reference-conditioned production is a separate pilot." },
    ],
    hardware: "Hardware for local production",
    requirements: "Start with a Windows workstation, storage for sources and masters, and FFmpeg. CPU processing works for preview and assembly. Local GPU models have their own VRAM requirements.",
    measured: "A 6 GB RTX 3060 Laptop was used for specific local trials. Check the setup guide for each model’s measured requirements.",
  },
  faq: {
    title: "Questions before your first cut",
    items: [
      ["Where do I start?", "Use Open Factory to reach the studio served by this installation. Open Accounts, select a profile and use the Overview shortcuts to configure tools and start production."],
      ["Do all stages run automatically?", "Factory queues supported processing jobs and retains the versions and their results. Authoring decisions, some provider handoffs and approval of the exact master still involve an operator."],
      ["Can I work without paid AI?", "Use local processing for supported script, voice, transcription and assembly tasks after installing the relevant tools and models. External paid requests require the installation’s spending controls and explicit approval."],
      ["Can Factory publish to my channels?", "Social Hub rehearses schedules and records simulated delivery. Scoped YouTube private uploads and the X pilot require supported, authorized connections. Review and source rights are checked before a real submission."],
    ],
  },
  final: { title: "Make the next cut.", description: "Open your Factory workspace to start with a profile, a storyboard or a recording." },
  footer: { docs: "Project documentation", top: "Back to top" },
};

const ru: typeof en = {
  title: "AI Content Factory · Локальная видеостудия",
  skip: "Перейти к содержанию",
  nav: "Главная навигация",
  language: "Язык страницы",
  links: { workflow: "Конвейер", tools: "Инструменты", faq: "Вопросы" },
  open: "Открыть Factory",
  explore: "Посмотреть конвейер",
  hero: {
    label: "Локальное видеопроизводство",
    first: "От идеи",
    second: "до финального кадра.",
    description: "Планируйте оригинальные видео и нарезайте клипы из разрешённых записей. Сценарий, сцены, монтаж и проверка собраны в одной студии.",
    preview: "Интерфейс Factory",
    sample: "Раздел Review · демонстрационный материал",
    alt: "Раздел Review в Factory с предпросмотром вертикального клипа, границами нарезки и расшифровкой.",
  },
  workflow: {
    title: "От задачи до готового выпуска",
    description: "Снимите оригинальное видео по заданию или подготовьте короткие клипы из записи, которую можно использовать.",
    steps: [
      ["Настройте профиль", "Создайте отдельный ContentAccount для каждого канала или бренда. Задайте язык, расписание, бюджет и площадки."],
      ["Выберите тему", "Составьте задание для ежедневного выпуска или соберите идеи в YouTube Discovery. Прикрепите записи, на которые у вас есть права."],
      ["Подготовьте сценарий", "Напишите сценарий или создайте локальный черновик, отредактируйте его и сохраните версию раскадровки с нужными сценами."],
      ["Запишите голос и сцены", "Создайте локальную озвучку в Avatar Studio. В Daily запустите поддерживаемую сцену ComfyUI или импортируйте готовый дубль."],
      ["Смонтируйте и проверьте", "Соберите дубли или обрежьте предложенные клипы, поправьте субтитры и сохраните версии. Перед одобрением проверьте итоговый мастер в Review."],
      ["Подготовьте выпуск", "Составьте расписание и проверьте его в тестовом режиме Social Hub. Для приватной загрузки в YouTube и пилота X требуется настроенный аккаунт."],
    ],
  },
  tools: {
    title: "Работайте привычными инструментами",
    description: "Выполняйте поддерживаемую обработку локально и подключайте внешние сервисы, когда они нужны вашему процессу.",
    cards: [
      { title: "На вашем компьютере", label: "Доступно после настройки", body: "Готовьте локальные черновики сценариев, озвучку Piper, расшифровки и сборки FFmpeg. Расход памяти и диска зависит от моделей, длительности материала и формата." },
      { title: "Внешние провайдеры", label: "Нужно подключение", body: "Используйте поддерживаемые OpenAI-совместимые текстовые сервисы и YouTube Discovery. Внешние вызовы зависят от доступа, возможностей провайдера и лимитов аккаунта." },
      { title: "Генерация сцен", label: "Локальный предпросмотр", body: "При настроенных ComfyUI и GPU-воркере Daily ставит в очередь поддерживаемые пятисекундные сцены Wan и получает дубль. Генерация по референсу остаётся отдельным пилотом." },
    ],
    hardware: "Оборудование для локальной работы",
    requirements: "Для начала нужен компьютер с Windows, место для исходников и мастеров и FFmpeg. Предпросмотр и сборка работают на CPU. Требования к видеопамяти зависят от выбранных моделей.",
    measured: "Отдельные прогоны выполнены на ноутбуке с RTX 3060 и 6 ГБ VRAM. Требования выбранной модели приведены в инструкции по её настройке.",
  },
  faq: {
    title: "Вопросы перед первым монтажом",
    items: [
      ["С чего начать?", "Кнопка «Открыть Factory» ведёт в студию этой установки. Откройте «Аккаунты», выберите профиль и воспользуйтесь ссылками на обзорной странице, чтобы настроить инструменты и начать работу."],
      ["Все этапы выполняются автоматически?", "Factory ставит поддерживаемые задания в очередь и сохраняет версии с результатами. Авторские решения, отдельные переходы к провайдерам и одобрение конкретного мастера требуют участия оператора."],
      ["Можно работать без платного ИИ?", "Локальные инструменты поддерживают сценарии, голос, расшифровку и сборку после установки нужных моделей и программ. Платные внешние вызовы учитывают лимиты установки и требуют явного одобрения."],
      ["Можно публиковать видео на своих каналах?", "Social Hub позволяет проверить расписание и сохраняет тестовые результаты. Приватная загрузка в YouTube и пилот X требуют поддерживаемого подключения с выданным доступом. Перед реальной отправкой проверяются мастер и права на исходник."],
    ],
  },
  final: { title: "Начните следующий выпуск.", description: "Откройте Factory и начните с профиля, раскадровки или готовой записи." },
  footer: { docs: "Документация проекта", top: "Наверх" },
};

export const copy = { en, ru };
