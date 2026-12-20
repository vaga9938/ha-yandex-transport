# Yandex Transport Plus — статус разработки

## Исходное состояние

2026-12-19/20. Полный локальный clone `https://github.com/Gakuzi/yandex_bus_arkhangelsk.git`,
ветка разработки `yandex-transport-plus`, upstream commit `7a77db934e85073081122fd742a68cd998a13fc9` (1.7.2).
Отдельный репозиторий назначения ещё не опубликован. Лицензия MIT и copyright Gakuzi сохранены.
Исходный README, карточки и скрипты доступны в истории Git.

Baseline на Python 3.12.16: `ruff check .` — OK; `pytest tests --cov=custom_components/yandex_bus_arkhangelsk --cov-report=term --cov-fail-under=85` — 15 passed, 91.21%; `node --check` обеих копий карточки — OK.
Наличие workflow HACS, hassfest и тестов подтверждено; результатов удалённых CI на этом checkout нет.

## Аудит

- Upstream: `coordinator.py` объединяет клиент и парсер, жёсткий URL Архангельска, поиск первого числа в URL, ключ маршрута — номер. Несколько thread объединяются; сортировка прибытия по строке. Ошибка структуры и пустой ответ не различаются. Старые прогнозы сохраняются без метки.
- `config_flow.py`: отдельный config entry на остановку, выбор автобусных номеров, нет устойчивой идентичности направлений. `sensor.py`: нет отдельного устройства остановки, идентификатор маршрута зависит только от номера.
- `__init__.py`: HA-managed session и нативный coordinator полезны; карточка регистрируется несколькими механизмами. Frontend содержит городские фото, название, ссылки с `/20/arkhangelsk/`, оценку числа остановок, продублированный файл в root `www`. Архангельские ресурсы удалены из рабочего дерева нового домена, история сохранена.
- `manifest.json`: домен старой интеграции, frontend/http, версия 1.7.2. HACS минимум 2024.1.0 нельзя перенести без проверки нового API.

## Источник и доказательства

Публичный HTML Яндекс Карт содержит JSON в script, путь `config.masstransitStop` (дублируется в `stack[0].stops.data`). Наблюдаемые поля: `id`, `name`, `region.seoname`, `currentTime` (миллисекунды Unix), `tzOffset` (секунды), `transports`; маршрут `lineId`, `name`, `type`, `threads`; направление `threadId`, `EssentialStops`, `BriefSchedule.Events`; у `Scheduled` наблюдались `value` (секунды Unix, строка), `tzOffset`, `text`. Формат `Estimated` унаследован из upstream, точные временные поля проверяются парсером, отсутствующие значения не синтезируются.

Установлены обе разновидности ID в URL: `stop__<digits>` и числовой ID, безопасное извлечение из сегмента `/stops/`. Ссылка upstream `stop__9831201` с Архангельском в пути реально вернула Глаголево; город из пути недостаточен для определения фактической остановки. Новый парсер использует ID ответа и `region.seoname`.

Три исходных города, реальные страницы обработаны новым парсером:

| Город | Остановка | URL ID | Направления | Типы |
|---|---|---|---:|---|
| Архангельск | Лесозавод № 3 | 1543209162 | 11 | bus |
| Серпухов | Автошкола РОСТО | stop__9673085 | 71 | bus, minibus |
| Москва | 9-я Северная линия | stop__9887464 | 5 | bus |

Дополнительная проверка десяти городов по просьбе пользователя: по одному доступному публичному URL на город, 15 секунд между запросами, остановка при первой ошибке. 10/10 результатов (HTTP и разбор, не испытание HA). Набор городов выбран для географического разнообразия, статистически случайная выборка по всем городам РФ не проводилась.

| Город | Остановка | URL ID | Направления | Типы |
|---|---|---|---:|---|
| Казань | Проектная улица | stop__9669154 | 7 | bus, trolleybus |
| Екатеринбург | Железнодорожный вокзал | stop__9810882 | 16 | bus, trolleybus |
| Новосибирск | Метро Речной вокзал | stop__9981626 | 14 | bus, minibus, trolleybus |
| Уфа | Республиканский выставочный комплекс | stop__9905444 | 9 | bus, minibus, trolleybus |
| Пермь | ТЭЦ-14 | stop__9907089 | 4 | bus, minibus |
| Владивосток | Автовокзал | stop__9979924 | 8 | bus, minibus, trolleybus |
| Краснодар | Восточный рынок | stop__10027225 | 10 | tramway |
| Тула | Улица Циолковского | stop__9795975 | 3 | bus, tramway |
| Тверь | Парк Победы | stop__9885632 | 10 | bus |
| Иркутск | Институт зрения | stop__9795182 | 16 | bus, minibus |

Команда проверки: `python -m scripts.smoke_source <полные URL>`; реальные запросы отделены от CI. URL получены из публичных карточек Яндекс Карт. Никаких cookies, авторизации, коммерческих API и обхода CAPTCHA. Условиями источника не найдено документированного публичного API именно для этого realtime HTML, стабильность внутренней структуры и разрешение массового автоматического опроса не подтверждены. Частота ограничена, при 401/403/капче клиент прекращает запросы, при 429 учитывает Retry-After. Источники: [условия Яндекс Карт](https://yandex.ru/legal/maps_termsofuse/ru/), [пользовательское соглашение](https://yandex.ru/legal/rules/ru/), [справка транспорта](https://yandex.ru/support/m-maps/ru/transport), [API Расписаний](https://yandex.ru/dev/rasp/doc/ru/). Последний является отдельным сервисом; его пригодность для realtime городских прогнозов не подтверждена.

## Решения P0

- Нативные `ConfigSubentryFlow` и ConfigEntry (`stop`), singleton entry, маршруты и URL только в subentry, общая частота в options. Консервативный минимум HA 2026.12.0: проверены в исходниках этой версии `ConfigSubentryData`, `ConfigSubentryFlow`, уникальность subentry, add/remove/update с уведомлением listeners. Более старые версии требуют отдельной проверки. См. [HA subentries](https://contributors.home-assistant.io/core/integrations/subentries/), [исходники 2026.12](https://github.com/home-assistant/core/blob/2026.12.0/homeassistant/config_entries.py), [HACS integration](https://www.hacs.dev/docs/publish/integration/).
- Один coordinator на остановку, один общий клиент с HA-managed сессией, сериализация запросов и минимум 10 секунд между запросами. HTTPS только yandex.ru, редиректы запрещены. Состояние `stale`, последний успешный снимок, порог 600 секунд, backoff.
- Route ID состоит из `type:lineId:threadId`; наблюдаемые номера/описания не участвуют в идентичности. Прогноз хранится только при валидном времени источника, тип `predicted`/`scheduled`, timezone-aware datetime.
- Названия новых карточек не совпадают с upstream. Предыдущие городские фото и оценка числа остановок убраны; компактная и подробная карточки отображают перечисленные направления и время. Визуальный редактор реализован как выбор сущности. Регистрация проверена в HA; просмотр оформления в настоящем dashboard остаётся отдельной проверкой.

## Проверки P0

- 3 обезличенных HTML-fixture получены из фактических страниц через `scripts.smoke_source --fixtures tests/fixtures <URL>`. В них сохранены структура и расписания, заменены ID и названия остановок/пунктов назначения, исключены координаты, cookies, отзывы и остальные данные страницы. Дополнительные синтетические fixtures проверяют malformed HTML/JSON, пустое расписание, различные типы, совпадающий номер и разные направления, переход суток и timezone.
- `python -m ruff check . --output-format=concise` — OK. `python -m pytest tests --cov=custom_components/yandex_transport_plus --cov-report=term --cov-fail-under=85` — 32 passed, 93.43% по offline-срезу (HTTP client 100%, parser 95%). HA-зависимые модули проверяются отдельным тестом. `node --check custom_components/yandex_transport_plus/www/transport-card.js` — OK.
- В рабочей папке установлен отдельный HA Core **2026.12.0**, Python 3.14.11, frontend 20261125.4. `python -m pytest ha_tests -v` — отдельный реальный HA lifecycle с подставным источником: первый config flow, вторая subentry, два устройства и четыре сенсора, выбор двух разных направлений одного номера, отказ от дубля, edit с удалением старой сущности, reload, restart с сохранением идентификаторов, независимость при ошибке, stale и недоступность после TTL, восстановление, удаление subentry/entry, HTTP 200 для файла карточки, единственная frontend-регистрация и снятие URL при удалении. Служебные предупреждения HA на Windows не относятся к тестируемой интеграции.
- Оффлайн HTML `tests/frontend.html` в Edge headless показал `data-test-result="pass"` для двух карточек, доступного выбора сущности, RU/EN состояний, stale/unavailable и отсутствия горизонтального переполнения. После небольших правок текста и CSS выполнена проверка синтаксиса; повторная визуальная проверка не завершена. Отдельная попытка открыть этот `file://` через browser-use отклонена URL policy; ручной просмотр скриншота не подтверждён.
- Официальный hassfest из Core tag `2026.12.0` (`7574142344f54a1d052918c7ecb7c5172f2a7dcb`): `python -m script.hassfest --action validate --integration-path <путь к custom_components/yandex_transport_plus> --core-path <установленный пакет HA>` — `Integrations: 1`, `Invalid integrations: 0`. Валидатор получен по точному tag, без правок. При запуске на Windows необходим `PYTHONUTF8=1`.
- С согласия владельца создан публичный [fork `vaga9938/ha-yandex-transport`](https://github.com/vaga9938/ha-yandex-transport); ветка `yandex-transport-plus` отправлена с сохранением upstream-истории. Для HACS включены Issues, темы `hacs` и `home-assistant`, добавлены собственные иконки 256/512 px и официальная категория `vehicles_transport.public_transport`. На commit `33118c0b5c0e4e215582b43a1b7c5888163a3671` все GitHub Actions завершились успешно: [Tests](https://github.com/vaga9938/ha-yandex-transport/actions/runs/50598450851), [Hassfest](https://github.com/vaga9938/ha-yandex-transport/actions/runs/50598450936), [HACS Action](https://github.com/vaga9938/ha-yandex-transport/actions/runs/50598450924). Ветка `main` содержит upstream; релизы не публиковались.

## Открытые проверки

P0 реализован и проверен на офлайн-срезе, публичных страницах 13 городов, отдельном HA Core с fixture-провайдером и GitHub CI, включая HACS Action. Полная приёмка пока не закрыта: установка из опубликованного custom repository, визуальная проверка в настоящем dashboard, end-to-end live HA с реальным источником. Настоящий Home Assistant пользователя не изменялся. P1 (поиск, nearby, динамический режим всех маршрутов, индивидуальные интервалы и расширенная диагностика) не начат. Нужны данные о точном `Estimated`/`Frequencies` при наличии таких событий. Для маршрутов, исчезнувших из источника, сенсор сохраняется со стабильным identity, выдаёт unknown и `route_present=false`; сводка содержит `missing_route_ids`. Без точного времени карточка показывает соответствующее сообщение.

Следующий шаг: установить проверенную ветку через HACS на отдельный HA-стенд, проверить два фактических URL через UI и карточки в мобильном и desktop dashboard, затем закрыть P0 и перейти к P1. Источник поиска/nearby должен иметь отдельно подтверждённую схему и подходящие условия использования.
