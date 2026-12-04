# Первая публикация в X

## Starting from Review

After restarting Factory, expand the reservation in the account's Queue and choose **View prepared X post**. Factory rechecks the approved master, current rights and stored manifest. Inspect the saved destination, text and SHA-256, return to that clip in Review or open the Windows confirmation window. Opening the details only reads local state.

Select the current approved clip master, check publication readiness, enter the numeric destination X user ID and the exact post text, then reserve the job. Queue lists the attempt under the selected Factory account. For a fresh reservation on a standard Windows desktop, **Open Windows X confirmation window** starts the installed interactive pilot. The browser sends the job and manifest identity. The operator enters the rates file, approved cap, public app ID and registered loopback URI in the local window. Leaving a field blank exits before authorization.

The pilot shows the exact reservation and requires its typed confirmation before it can open X OAuth. A window request only acknowledges opening the local process. Queue shows a publication receipt only after the native publisher has confirmed the post ID. On a headless installation or for an interrupted attempt, use the commands and recovery rules below.

Пилот привязывает один оригинальный MP4 и точный текст поста к числовому ID одного тестового аккаунта X. Ручной запуск выполняется через `factory x-pilot`. Результат появляется рядом с заданием в Queue. Порядок для первой публикации — X, затем отдельно YouTube. Подготовить задание можно полностью офлайн.

## 1. Выбрать материал и аккаунт

1. Используйте тестовый X-аккаунт с известным числовым ID. Проверьте видимость публикаций в самом X. Обычный пост может стать публичным сразу после отправки.
2. Возьмите оригинальное видео с правом публикации. Разрешение на локальное тестирование другого ролика действует только для локальных тестов. В Review просмотрите и одобрите точный текущий master. Проверьте основание OWN, включая звук, для выбранного материала.
3. Получите из существующего publication-readiness идентификаторы клипа, версии, решения и артефакта, SHA-256 и версию подтверждения прав. Пилот ограничен одним MP4 до 16 МиБ и текстом длиной 1–120 символов. Для первого теста предпочтителен короткий H.264/AAC MP4. Посмотрите фактические кодеки, длительность и размер локальным ffprobe. Конкретные видеолимиты зависят от аккаунта. [Требования X к медиа](https://docs.x.com/x-api/media/quickstart/best-practices)
4. Подставьте свои значения в команду. Скопируйте из результата `job_id` и `manifest_sha256`. Повторная подготовка идентичных данных вернёт прежнее задание. Другой текст или версия для того же клипа и назначения остановят подготовку.

```text
factory x-pilot prepare --account <slug> --item-id <clip> --edit-id <version> --artifact-id <master> --decision-id <decision> --rights-version <revision> --sha256 <master-sha256> --user-id <numeric-x-id> --text "<точный текст поста>"
factory x-pilot status --account <slug> --job-id <job-id>
```

## 2. Подтвердить бюджет до входа

Владелец открывает Developer Console для своего приложения, проверяет тарифы и доступный предоплаченный баланс, отключает пополнение и по возможности выставляет лимит проекта. Покупка кредитов требует отдельного решения. Данные карты или токены передавать в Factory не требуется. [Тарифы X](https://docs.x.com/x-api/getting-started/pricing)

| Операция | Максимум за одно задание с восстановлением | Источник цены |
|---|---:|---|
| Обмен кода OAuth | 3 | Проверить применимость платы в Console / у поддержки |
| GET /2/users/me | 3 | Для расчёта зарезервировать от $0.010 за запрос |
| Initialize | 1 | Подтверждённый потолок для одного запроса |
| Append | 4 | Подтверждённый потолок для передачи до 4 МиБ за запрос |
| Finalize | 1 | Подтверждённый потолок для одного запроса |
| GET status | 6 | Подтверждённый потолок для одного запроса |
| POST /2/tweets | 1 | Зарезервировать от $0.200 с учётом тарифа для ссылок |

Публично указаны $0.015 за обычное создание поста и $0.200 за создание поста с URL. Для обеих форм применяется консервативный резерв $0.200. В штатном проходе с одной сверкой аккаунта это $0.210 плюс OAuth и медиаоперации. С тремя сверками — $0.230 плюс остальные операции. Строка «Media Metadata» не подтверждает стоимость загрузки. Контроль уже загруженного поста в браузере выполняется вручную, отдельный API lookup в эту смету не входит. [Действующие тарифы](https://docs.x.com/x-api/getting-started/pricing)

**Предлагаемый предел владельца — $0.50 за весь пилот.** Это предложение, действительное только если вычисленный максимум укладывается в предел. Сохраните локальный JSON с семь­ю ценами в USD **строками**: `oauth`, `me`, `initialize`, `append`, `finalize`, `status`, `create_post`. Указывайте верхнюю цену операции при максимальном размере пилота. Нуль допустим только для подтверждённой бесплатной операции. Сохраните отдельно основание и дату тарифа. При неизвестной цене запуск остаётся заблокирован. Расход сверяется по фактическому биллингу X.

Формула с запасом на восстановление: `3×oauth + 3×max(me,0.010) + initialize + 4×append + finalize + 6×status + max(create_post,0.200)`.

## 3. Разрешить ровно одну публикацию

1. Дождитесь обязательного CI и решения владельца о реальной публикации. Покажите владельцу текст, числовой ID аккаунта, SHA-256 master и манифеста, видимость поста и потолок расходов.
2. В X Developer Console настройте OAuth 2.0 для native/public client с правом записи. Зарегистрируйте точный loopback callback, например `http://127.0.0.1:8765/callback`. Требуются `tweet.read`, `users.read`, `tweet.write`, `media.write`. Используется PKCE S256 с одноразовым state. Выдача refresh token и долговременное хранение доступа в этот пилот не входят. [OAuth X](https://docs.x.com/fundamentals/authentication/oauth-2-0/authorization-code)
3. Только после разрешения владельца выполните команду в интерактивном терминале. Проверьте напечатанный манифест и введите требуемую фразу с ID задания, хешем и ID аккаунта. Затем войдите в **выбранный тестовый аккаунт** в официальном окне X. Factory проверит его через `/2/users/me` до загрузки первого байта.

```text
factory x-pilot publish --account <slug> --job-id <job-id> --manifest-sha256 <manifest-sha256> --user-id <numeric-x-id> --console-rates <локальный-json> --max-cost-usd <утверждённый-предел> --client-id <public-client-id> --redirect-uri http://127.0.0.1:8765/callback
```

4. После подтверждения обработки master отправляется один запрос создания поста с точным текстом и исходным media ID. Успешный ответ содержит числовой `data.id`, хранимый как строка. Сверьте его в Queue и по `https://x.com/i/web/status/<post_id>` в браузере, проверьте аккаунт, текст и воспроизведите видео. Запишите ID, время и фактический расход. [Создание поста](https://docs.x.com/x-api/posts/create-post)

## 4. Прерванная попытка

- Сначала прочитайте локальный статус задания. Для отмены выполните `factory x-pilot cancel --account <slug> --job-id <job-id>`. Отмена прекращает дальнейшие действия. Уже полученный X запрос может завершиться.
- Подтверждённые части и обработка сохраняются в SQLite. После подтверждённой части можно продолжить тот же манифест в пределах оставшегося бюджета. Для продолжения требуется явный интерактивный запуск. Дождитесь указанного X времени следующего опроса. [Протокол загрузки](https://docs.x.com/x-api/media/quickstart/media-upload-chunked)
- При потере подтверждения записи `inflight` указывает шаг. Для INITIALIZE, APPEND или FINALIZE создание поста ещё не выполнялось, на стороне X могли остаться медиаданные. Для POST исход публикации неизвестен. В обоих случаях очередь блокирует повторную запись. Проверяйте исходный аккаунт вручную. Одного совпадения текста или отсутствия поста в ленте недостаточно для новой отправки. Поздний валидный ответ исходного POST может сохранить точный ID.
- Сохраните исходное задание, чек бюджета, время и фактические квитанции. Не включайте OAuth-коды, токены, cookies и содержимое загружаемого видео в диагностические отчёты.

Опубликованные лимиты X различают пользователя и приложение. Для INIT/APPEND/FINALIZE указаны 1 875 запросов на пользователя за 15 минут и 180 000 на приложение за сутки, для STATUS — 1 000 и 100 000 соответственно, для создания постов — 100 и 10 000. GET /users/me имеет пользовательский предел 75 за 15 минут. Остаток квоты конкретного аккаунта требует собственной проверки. [Таблица лимитов X](https://docs.x.com/x-api/fundamentals/rate-limits)
