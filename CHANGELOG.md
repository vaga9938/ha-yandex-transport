# Изменения Yandex Transport Plus

[Руководство](docs.md) · [Релизы на GitHub](https://github.com/vaga9938/ha-yandex-transport/releases)

## [0.4.2](https://github.com/vaga9938/ha-yandex-transport/releases/tag/0.4.2) · 26 декабря 2026

Первый публичный релиз Plus. Включает исправления из [PR №1](https://github.com/vaga9938/ha-yandex-transport/pull/1).

- После прибытия транспорта сводка и сенсоры переключаются на следующий рейс без дополнительной загрузки.
- При сбое или устаревании данных прибытия скрываются. Сенсор «Данные актуальны на» сохраняет время последнего подтверждённого снимка.
- Изменение одной остановки сохраняет таймеры остальных. Общая очередь запросов учитывает ограничения источника.
- В описании Marketplace указана Россия, добавлена кнопка установки.

## Предыдущие сборки разработки

| Версия | Что появилось |
| --- | --- |
| 0.4.1 | Подсказки связанных остановок и различение площадок по конечным. Предупреждение о неполном поиске. |
| 0.4.0 | Поиск населённых пунктов по началу названия, сортировка по населению и обновляемый справочник. |
| 0.3.0 | Выбор остановок и районов в интерфейсе. |

Нумерация Plus самостоятельная. Версии 1.0.x–1.7.2 относятся к [исходному проекту Gakuzi](docs/UPSTREAM_CHANGELOG.md).

## English

0.4.2 is the first public Plus release. Arrivals advance locally, expired data is hidden and the last confirmed timestamp remains visible. Editing one stop preserves the others. Earlier development builds introduced platform hints, locality search and district selection. The [upstream changelog](docs/UPSTREAM_CHANGELOG.md) belongs to a separate integration.
