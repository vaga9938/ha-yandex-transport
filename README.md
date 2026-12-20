# Yandex Transport Plus

Неофициальная интеграция Home Assistant для общественного транспорта по данным публичных карточек Яндекс Карт. Форк [yandex_bus_arkhangelsk](https://github.com/Gakuzi/yandex_bus_arkhangelsk) автора Gakuzi (MIT).

**Статус:** предварительная версия разработки 0.1.0. Состояние проверок и ограничения — в [docs/STATUS.md](docs/STATUS.md). Требуемый минимум HA — 2026.12.0, более старые версии не проверены.

## Установка и настройка

Для проверки предварительной версии репозитория `vaga9938/ha-yandex-transport` в GitHub добавьте его в HACS → Пользовательские репозитории → Интеграция, загрузите компонент и перезапустите HA. Для локального тестирования скопируйте только `custom_components/yandex_transport_plus` в тестовый каталог `custom_components` и перезапустите тестовый HA.

1. Настройки → Устройства и службы → Добавить интеграцию → Yandex Transport Plus.
2. Откройте в Яндекс Картах нужную остановку и скопируйте полную HTTPS-ссылку на карточку `/maps/<регион>/<город>/stops/<id>/`.
3. Проверьте найденную остановку и выберите нужные направления. Пустой выбор оставляет сводный сенсор без отслеживаемых маршрутов.
4. На странице интеграции добавьте другие остановки штатной кнопкой добавления подзаписи. В каждой можно изменить название и выбор маршрутов. Удаление выполняется средствами HA.
5. В параметрах интеграции настройте общий интервал опроса (120 секунд по умолчанию, минимум 60).

Для P0 доступны URL двух наблюдаемых форматов: `stop__<число>` и числовой ID в полном URL. Поиск по одному ID, поиск города и остановок, nearby и динамический режим всех будущих маршрутов ещё не подтверждены/не реализованы. Отсутствие рейсов не равнозначно ошибке запроса. При ошибке используется последний снимок со статусом stale до порога 600 секунд. В случае 401/403/капчи опрос источника приостанавливается до рестарта HA; при 429 действует задержка источника.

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

An unofficial Home Assistant integration based on public Yandex Maps stop pages. Development preview, HA 2026.12.0 minimum; see [STATUS](docs/STATUS.md) for verified features and pending tests.

Install as a HACS custom integration once the repository is available, or copy `custom_components/yandex_transport_plus` into a separate test HA installation. Add the integration from Settings → Devices & services, paste a complete HTTPS Yandex Maps stop URL and select route directions. Add, edit and remove stops as native config subentries. Global polling interval is configured through the integration options (default 120 seconds, minimum 60).

Add the compact or detailed Yandex Transport Plus dashboard card and select a stop summary sensor. No external CDN. The card displays destination, transport type, stop-local arrival times, forecast/schedule and stale status. Source errors are distinguished from valid empty timetables. Automatic city/stop discovery, nearby, bare IDs and automatic migration are not implemented. After a successful HACS upgrade restart HA; remove the integration before uninstalling its files, and remove dashboard cards or manually configured resources.

Use the offline tests above. The public HTML structure is undocumented and may change; live access and release are not guaranteed. MIT, original copyright and history retained. No affiliation with Yandex or Home Assistant.
