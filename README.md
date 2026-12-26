# Yandex Transport Plus

Developed by an OpenAI Codex assistant.

Неофициальная интеграция Home Assistant для общественного транспорта по данным публичных карточек Яндекс Карт. Форк [yandex_bus_arkhangelsk](https://github.com/Gakuzi/yandex_bus_arkhangelsk) автора Gakuzi (MIT).

**Версия 0.4.2** для России. Состояние проверок и ограничения — в [docs/STATUS.md](docs/STATUS.md). Требуемый минимум HA — 2026.12.0, более старые версии не проверены.

## Установка и настройка

<!-- ha-marketplace:exclude-start -->
[![Открыть в Home Assistant Marketplace](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=vaga9938&repository=ha-yandex-transport&category=integration)

Откройте ссылку выше или добавьте `https://github.com/vaga9938/ha-yandex-transport` в Marketplace как пользовательскую интеграцию. Для добавления по ссылке подключите GitHub в Marketplace. Установите компонент и перезапустите Home Assistant.
<!-- ha-marketplace:exclude-end -->

**Поиск по городам экспериментальный.** Списки остановок и направлений могут быть неполными. Для надёжного выбора скопируйте полную HTTPS-ссылку на карточку остановки в Яндекс Картах. ID находится в части `/stops/<id>/`. Если у остановки несколько платформ, откройте нужную платформу на карте и скопируйте её ссылку.

1. Настройки → Устройства и службы → Добавить интеграцию → Yandex Transport Plus.
2. Выберите город по численности населения или введите начало названия города, посёлка или села. Например, «Су-Су» находит Сусуман. Поиск игнорирует регистр, пробелы, дефисы и различие е/ё. Показываются до 200 совпадений, сначала наиболее населённые. Для Москвы и Санкт-Петербурга доступен выбор района и вариант «Все районы». Список включает проверенные остановки, остановки с маршрутов и уже настроенные остановки. Часть маршрутов ведёт в соседние населённые пункты. Фактический город и расписание проверяются при выборе. Если нет проверенной карточки, вставьте полную HTTPS-ссылку Яндекс Карт `/maps/<регион>/<город>/stops/<id>/`. Ссылка имеет приоритет.
3. Проверьте найденную остановку и выберите направления. Включите «Все маршруты, включая новые», чтобы автоматически добавлять сенсоры при появлении новых направлений. При включённом переключателе список выбора игнорируется. В ручном режиме пустой выбор оставляет только сводный сенсор. Ранее настроенные остановки сохраняют ручной выбор.
4. На странице интеграции добавьте другие остановки штатной кнопкой добавления подзаписи. Для каждой можно изменить название, режим выбора и интервал. Удаление выполняется средствами HA.
5. Задайте интервал от 60 до 540 секунд. Пустое поле у остановки означает общий интервал из параметров интеграции (по умолчанию 120 секунд). Верхняя граница оставляет запас до устаревания данных через 600 секунд.

При исчезновении направления сенсор сохраняет свой идентификатор, показывает `unknown` и `route_present=false`. После возвращения направления тот же сенсор снова получает данные. Чтобы убрать его, переключитесь на ручной выбор и исключите направление из списка.

Поддерживаются полные URL с `stop__<число>` или числовым ID. В список включены ссылки на ближайшие остановки и остановки на маршрутах, которые встречаются в проверенных карточках. При наличии локального списка или актуальных данных настроенной остановки список открывается без запросов. Для остальных городов с известной карточкой интеграция загружает одну страницу при выборе города. Для населённого пункта вне каталога проверяются ссылки из уже известных карточек. Ссылку на нужную остановку можно ввести прямо в форме выбора. Полного поиска по Яндекс Картам и поиска по координатам пока нет.

Одноимённые остановки с разными ID остаются отдельными вариантами. Когда в источнике есть обозначение платформы или подтверждённые конечные, они показаны рядом с названием. Например, у двух платформ «РТИ» в Барнауле различаются конечные маршрута 1. При выборе интеграция проверяет карточку и показывает доступные маршруты. При добавлении, изменении или удалении остановки остальные продолжают работать со своими данными и таймерами.

### Время и недоступность

- Сводка и сенсоры направлений переключаются на следующий рейс по локальному таймеру. Пустое корректное расписание даёт `unknown`.
- **Данные актуальны на** — отдельный сенсор времени на каждой остановке. Он сохраняет последнюю подтверждённую отметку даже при сбое. Карточка показывает, сколько времени прошло, и точное время в часовом поясе HA. Время прибытия остаётся местным для остановки.
- Ошибка сети, HTTP 502, повреждённое расписание или истечение 600 секунд скрывают все прибытия. Их сенсоры переходят в `unavailable`. Срок отсчитывается от более раннего из времени источника и получения страницы. Допустимое опережение часов источника — 30 секунд. После восстановления прогноз возвращается автоматически при успешном опросе.
- В журнал пишется предупреждение без тела ответа и полной ссылки. После HTTP 401/403 или CAPTCHA запросы прекращаются до перезапуска HA. После 429/503 все остановки ожидают `Retry-After` (минимум минута, по умолчанию пять минут). Это защитные настройки интеграции. Официальный порог запросов Яндекса неизвестен.
- Запросы к страницам остановок идут по одному, с интервалом между стартами не менее 10 секунд. При большом числе остановок фактический интервал может превышать заданный. Для автоматизаций проверяйте доступность сенсора прибытия. Для истории HA сводка сохраняет компактное состояние без массива `routes`, который доступен на работающей карточке.

Справочник названий доступен офлайн. Раз в 30 дней HA обновляет данные населённых пунктов из [GeoNames](https://www.geonames.org/) по лицензии [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Встроенный индекс содержит названия и оценки населения без координат. Для локальной сборки используйте `python -m scripts.refresh_catalog`. Список городов адаптирован из [DaData / HFLabs](https://github.com/hflabs/city) по лицензии [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). Для 16 крупнейших городов использованы [данные на 1 января 2025 года](https://www.mojgorod.ru/cities/pop2025_1.html), для остальных доступны исторические оценки. Названия без данных о населении идут в конце. Лицензия MIT распространяется на код интеграции.

## Карточки

На дашборде добавьте Yandex Transport Plus (компактная) или Yandex Transport Plus — Detailed (подробная), выберите сводный сенсор остановки. Карточка показывает направление, тип, время в часовом поясе остановки, прогноз/расписание и актуальность. Пример YAML при необходимости:

```yaml
type: custom:yandex-transport-plus-card
entity: sensor.example_stop
```

Для подробного табло — `custom:yandex-transport-plus-detailed-card`. Карточки не используют внешний CDN. Если карточка не появилась после установки, проверьте результат регистрации и журнал HA; в тестовом стенде можно добавить ресурс `/yandex_transport_plus/transport-card.js` вручную как JavaScript module.

## Обновление и удаление

Обновите интеграцию через HACS, перезапустите HA и обновите страницу дашборда. Для удаления сначала удалите интеграцию из «Устройства и службы», затем удалите компонент из HACS и перезапустите HA. Удалите карточки с дашборда и ручной ресурс (если добавляли). Миграция со старого домена не предусмотрена.

## Разработка

```sh
python -m pip install ruff pytest pytest-cov aiohttp
python -m ruff check .
python -m pytest tests --cov=custom_components/yandex_transport_plus --cov-report=term --cov-fail-under=85
node --check custom_components/yandex_transport_plus/www/transport-card.js
```

Офлайн-тесты не используют сеть Яндекса. Отдельная ограниченная проверка источника `python -m scripts.smoke_source <URL>` не выполняется в CI. Подтверждённые города и ограничения доступа перечислены в [STATUS](docs/STATUS.md).

---

## English

An unofficial Home Assistant integration based on public Yandex Maps stop pages. Version 0.4.2 for Russia requires HA 2026.12.0 or newer. See [STATUS](docs/STATUS.md) for verified features and pending tests.

<!-- ha-marketplace:exclude-start -->
Use the Marketplace badge above or add https://github.com/vaga9938/ha-yandex-transport as a custom integration with GitHub connected. Install and restart Home Assistant.
<!-- ha-marketplace:exclude-end -->

From Settings → Devices & services, add the integration and choose a city and stop or paste a full HTTPS Yandex Maps stop URL. For Moscow and Saint Petersburg, choose a district or All districts. The stop list automatically includes stops along the routes, including possible stops in nearby towns. The integration checks the actual city when you choose a stop. Manage stops as native config subentries. Select individual directions or enable “All routes, including new ones” to automatically add sensors for new directions. Existing stops keep their manual selection. Missing directions retain their sensor IDs and report `unknown` with `route_present=false` until they return. Set a polling interval of 60–540 seconds per stop or leave it blank to inherit the global option (default 120 seconds).

Add the compact or detailed Yandex Transport Plus dashboard card and select a stop summary sensor. No external CDN. The card displays destination, transport type, stop-local arrival times, forecast/schedule and stale status. Arrivals advance locally without extra requests. The separate **Data as of** sensor keeps the last confirmed timestamp across failures. Cards show relative age and the exact update time in the HA time zone. Empty valid timetables yield `unknown`. Failed requests, malformed pages and expired snapshots yield `unavailable` without arrivals. Data expires 600 seconds after the earlier of observation and receipt, with 30 seconds of tolerated clock skew. Changes to one stop preserve the others. A single shared queue spaces request starts by at least 10 seconds. HTTP 429 and 503 pause the queue according to `Retry-After` (minimum 60 seconds, default 300). HTTP 401, 403 or CAPTCHA suspend polling until HA restarts. Recorder omits the summary's large `routes` array. City-wide search, nearby, bare IDs and automatic migration are not implemented. After a successful HACS upgrade restart HA; remove the integration before uninstalling its files, and remove dashboard cards or manually configured resources.

Use the offline tests above. The public HTML structure is undocumented and may change; live access and release are not guaranteed. MIT, original copyright and history retained. No affiliation with Yandex or Home Assistant.
