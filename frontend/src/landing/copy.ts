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
    description: "Create original episodes or turn authorized recordings into shorts. Plan scenes, edit captions and review the exact video master in one studio.",
    preview: "Inside Factory",
    sample: "Review workspace · demo material",
    enlarge: "Open full-size preview",
    alt: "Factory Review showing a vertical clip preview, editable cut boundaries, and a transcript.",
  },
  workflow: {
    title: "A workflow for every release",
    description: "Build an original video from a brief or start with an authorized recording and turn it into short clips.",
    steps: [
      ["Set up a profile", "Keep a separate profile for each channel or brand, with its own language, schedule, spending limits and destinations."],
      ["Choose the story", "Write a brief for Daily production or use YouTube Discovery to shortlist ideas. Attach recordings you have permission to use."],
      ["Write & plan", "Draft or generate a local script proposal, revise it and save a versioned storyboard with the shots you intend to use."],
      ["Record & generate", "Create local voice tracks in Avatar Studio. In Daily, queue a supported ComfyUI shot or import a rendered take."],
      ["Edit & review", "Assemble takes or trim suggested clips, edit captions and keep versions in the library. Review the exact rendered master before approval."],
      ["Prepare a release", "Stage and rehearse a schedule in Social Hub. The separate YouTube private-upload and X pilot paths depend on account setup."],
    ],
    daily: {
      title: "Run Daily on a schedule",
      description: "A configured local workflow can turn a topic into a 15-second episode with three scenes, speech and optional captions or a partner PNG. Start it manually or schedule it. The master goes to human review.",
    },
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
      ["What can Daily automate?", "The current automated profile uses a Russian-language vertical storyboard with one fictional character and three five-second shots. It needs local llama.cpp, Piper and ComfyUI. A person reviews the finished master before release."],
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
    description: "Создавайте оригинальные выпуски и нарезайте клипы из записей, на которые у вас есть права. Планируйте сцены, правьте субтитры и проверяйте итоговый мастер в одной студии.",
    preview: "Интерфейс Factory",
    sample: "Раздел Review · демонстрационный материал",
    enlarge: "Открыть скриншот целиком",
    alt: "Раздел Review в Factory с предпросмотром вертикального клипа, границами нарезки и расшифровкой.",
  },
  workflow: {
    title: "От задачи до готового выпуска",
    description: "Снимите оригинальное видео по заданию или подготовьте короткие клипы из записи, которую можно использовать.",
    steps: [
      ["Настройте профиль", "Заведите отдельный профиль для каждого канала или бренда со своим языком, расписанием, лимитами и площадками."],
      ["Выберите тему", "Составьте задание для ежедневного выпуска или соберите идеи в YouTube Discovery. Прикрепите записи, на которые у вас есть права."],
      ["Подготовьте сценарий", "Напишите сценарий или создайте локальный черновик, отредактируйте его и сохраните версию раскадровки с нужными сценами."],
      ["Запишите голос и сцены", "Создайте локальную озвучку в Avatar Studio. В Daily запустите поддерживаемую сцену ComfyUI или импортируйте готовый дубль."],
      ["Смонтируйте и проверьте", "Соберите дубли или обрежьте предложенные клипы, поправьте субтитры и сохраните версии. Перед одобрением проверьте итоговый мастер в Review."],
      ["Подготовьте выпуск", "Составьте расписание и проверьте его в тестовом режиме Social Hub. Для приватной загрузки в YouTube и пилота X требуется настроенный аккаунт."],
    ],
    daily: {
      title: "Запускайте Daily по расписанию",
      description: "Настроенный локальный конвейер собирает по заданной теме 15-секундный выпуск из трёх сцен с озвучкой. Можно добавить субтитры или партнёрский PNG. Запустите выпуск сразу или по расписанию. Готовый мастер попадёт на ручную проверку.",
    },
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
      ["Что можно автоматизировать в Daily?", "Автоматический профиль работает с русскоязычной вертикальной раскадровкой, одним вымышленным персонажем и тремя сценами по пять секунд. Нужны локальные llama.cpp, Piper и ComfyUI. Готовый мастер перед выпуском проверяет человек."],
      ["Можно работать без платного ИИ?", "Локальные инструменты поддерживают сценарии, голос, расшифровку и сборку после установки нужных моделей и программ. Платные внешние вызовы учитывают лимиты установки и требуют явного одобрения."],
      ["Можно публиковать видео на своих каналах?", "Social Hub позволяет проверить расписание и сохраняет тестовые результаты. Приватная загрузка в YouTube и пилот X требуют поддерживаемого подключения с выданным доступом. Перед реальной отправкой проверяются мастер и права на исходник."],
    ],
  },
  final: { title: "Начните следующий выпуск.", description: "Откройте Factory и начните с профиля, раскадровки или готовой записи." },
  footer: { docs: "Документация проекта", top: "Наверх" },
};

export const copy = { en, ru };
