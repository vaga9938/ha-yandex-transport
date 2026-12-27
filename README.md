# Yandex Transport Plus

Yandex Transport Plus — неофициальная интеграция для мониторинга общественного транспорта в Home Assistant. Источник данных — публичные страницы остановок Яндекс Карт.

- Несколько городов и остановок в одной интеграции.
- Отдельные сенсоры для каждого направления, ближайшего прибытия и времени обновления данных.
- Две карточки для панели Home Assistant с прогнозами и плановым расписанием.

**[Руководство по настройке](docs.md)** · [English guide](docs.md#english) · [Что изменилось](CHANGELOG.md)

Версия 0.4.2 · Россия · Home Assistant 2026.12.0 и новее. Для получения расписания нужен интернет. Ключ Яндекса и настройка YAML не требуются.

<!-- ha-marketplace:exclude-start -->
[![Открыть в Home Assistant Marketplace](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=vaga9938&repository=ha-yandex-transport&category=integration)

Установка по ссылке доступна при подключённом GitHub. Для ручной установки через Marketplace добавьте `https://github.com/vaga9938/ha-yandex-transport` в Marketplace как пользовательскую интеграцию. Установите компонент и перезапустите Home Assistant.
<!-- ha-marketplace:exclude-end -->

## Первый запуск

1. В **Настройки → Устройства и службы → Добавить интеграцию** выберите **Yandex Transport Plus**.
2. Откройте карточку нужной посадочной площадки в Яндекс Картах. Скопируйте полную ссылку из адресной строки браузера и вставьте её в форму. **Поиск по городам экспериментальный** и может показать только часть остановок.
3. Проверьте конечную и выберите нужные направления или включите «Все маршруты, включая новые». Сохраните остановку.
4. На панели добавьте карточку **Yandex Transport Plus** и выберите сводный сенсор остановки. Для нескольких ближайших рейсов выберите **Yandex Transport Plus — Detailed**.

Площадки с разными ID настраиваются отдельно через «Добавить остановку» в существующей записи интеграции.

[Формат ссылки и выбор платформы](docs.md#первая-остановка) · [Карточки и сенсоры](docs.md#табло) · [Диагностика](docs.md#диагностика)

## English

An unofficial Home Assistant integration for public transport in Russia. Monitor several stops and directions on one dashboard. Paste a full Yandex Maps stop URL for reliable platform selection. Locality search is experimental. See the [English setup guide](docs.md#english) for installation, sensors and troubleshooting.

## Источники и лицензии

Интеграция читает публичные страницы Яндекс Карт. Формат может измениться, а доступ может быть ограничен. Проект не связан с Яндексом или Home Assistant. [Условия Яндекс Карт](https://yandex.ru/legal/maps_termsofuse/ru/).

Код основан на [yandex_bus_arkhangelsk](https://github.com/Gakuzi/yandex_bus_arkhangelsk) автора Gakuzi. [Лицензия MIT](LICENSE). Developed by an OpenAI Codex assistant.

Справочник названий доступен офлайн. Раз в 30 дней HA обновляет данные населённых пунктов из [GeoNames](https://www.geonames.org/) по лицензии [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Встроенный индекс содержит названия и оценки населения без координат. Для локальной сборки используйте `python -m scripts.refresh_catalog`. Список городов адаптирован из [DaData / HFLabs](https://github.com/hflabs/city) по лицензии [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). Для 16 крупнейших городов использованы [данные на 1 января 2025 года](https://www.mojgorod.ru/cities/pop2025_1.html), для остальных доступны исторические оценки. Названия без данных о населении идут в конце. Лицензия MIT распространяется на код интеграции.

<!-- ha-marketplace:exclude-start -->
## Разработка

```sh
python -m pip install ruff pytest pytest-cov aiohttp
python -m ruff check .
python -m pytest tests --cov=custom_components/yandex_transport_plus --cov-report=term --cov-fail-under=85
node --check custom_components/yandex_transport_plus/www/transport-card.js
```

Офлайн-тесты не используют сеть Яндекса. Отдельная ограниченная проверка источника `python -m scripts.smoke_source <URL>` не выполняется в CI.
<!-- ha-marketplace:exclude-end -->
