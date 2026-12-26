"""Verified public stop links. No network access is needed to browse the catalog."""

CITIES = {
    "barnaul": {
        "ru": "Барнаул",
        "en": "Barnaul",
        "stops": {
            "stop__9894403": ("РТИ", "https://yandex.ru/maps/197/barnaul/stops/stop__9894403/"),
            "stop__9894404": ("РТИ", "https://yandex.ru/maps/197/barnaul/stops/stop__9894404/"),
            "stop__9894832": ("Почта", "https://yandex.ru/maps/197/barnaul/stops/stop__9894832/"),
        },
    },
    "novoaltaysk": {
        "ru": "Новоалтайск",
        "en": "Novoaltaysk",
        "stops": {
            "stop__10207454": (
                "Развилка",
                "https://yandex.ru/maps/11246/novoaltaysk/stops/stop__10207454/",
            ),
        },
    },
    "magadan": {
        "ru": "Магадан",
        "en": "Magadan",
        "stops": {
            "1543338485": ("Центр", "https://yandex.ru/maps/79/magadan/stops/1543338485/"),
            "2253309575": (
                "Автовокзал Магадан",
                "https://yandex.ru/maps/79/magadan/stops/2253309575/",
            ),
        },
    },
    "omsk": {
        "ru": "Омск",
        "en": "Omsk",
        "stops": {
            "stop__9728233": ("База ОПС", "https://yandex.ru/maps/66/omsk/stops/stop__9728233/"),
        },
    },
    "bryansk": {
        "ru": "Брянск",
        "en": "Bryansk",
        "stops": {
            "stop__9883491": (
                "Сквер имени Ленина",
                "https://yandex.ru/maps/191/bryansk/stops/stop__9883491/",
            ),
        },
    },
    "orel": {
        "ru": "Орёл",
        "en": "Oryol",
        "stops": {
            "2448482402": (
                "1-я Посадская улица",
                "https://yandex.ru/maps/10/orel/stops/2448482402/",
            ),
        },
    },
    "mtsensk": {
        "ru": "Мценск",
        "en": "Mtsensk",
        "stops": {
            "1543271393": (
                "Советская улица",
                "https://yandex.ru/maps/10770/mtsensk/stops/1543271393/",
            ),
        },
    },
    "susuman": {
        "ru": "Сусуман",
        "en": "Susuman",
        "stops": {
            "2455349336": (
                "Сусуман – Гостиничный комплекс",
                "https://yandex.ru/maps/79/magadan/stops/2455349336/",
            ),
        },
    },
    "saint-petersburg": {
        "ru": "Санкт-Петербург",
        "en": "Saint Petersburg",
        "districts": {
            "admiralteysky": {
                "ru": "Адмиралтейский",
                "en": "Admiralteysky",
                "stops": ("stop__10069330", "stop__10072862"),
            },
        },
        "stops": {
            "stop__10069330": (
                "Конногвардейский бульвар",
                "https://yandex.ru/maps/2/saint-petersburg/stops/stop__10069330/",
            ),
            "stop__10072862": (
                "Почтамтский переулок",
                "https://yandex.ru/maps/2/saint-petersburg/stops/stop__10072862/",
            ),
        },
    },
    "arkhangelsk": {
        "ru": "Архангельск",
        "en": "Arkhangelsk",
        "stops": {
            "1543209162": (
                "Лесозавод № 3",
                "https://yandex.ru/maps/20/arkhangelsk/stops/1543209162/",
            ),
            "1543209342": (
                "Улица Малиновского",
                "https://yandex.ru/maps/20/arkhangelsk/stops/1543209342/",
            ),
            "1543208830": (
                "Ленинградский проспект, 350",
                "https://yandex.ru/maps/20/arkhangelsk/stops/1543208830/",
            ),
        },
    },
    "serpuhov": {
        "ru": "Серпухов",
        "en": "Serpukhov",
        "stops": {
            "stop__9673085": (
                "Автошкола РОСТО",
                "https://yandex.ru/maps/10754/serpuhov/stops/stop__9673085/",
            ),
            "stop__9688757": (
                "Станция Серпухов",
                "https://yandex.ru/maps/10754/serpuhov/stops/stop__9688757/",
            ),
        },
    },
    "obolensk": {
        "ru": "Оболенск",
        "en": "Obolensk",
        "stops": {
            "stop__9682809": (
                "Оболенск",
                "https://yandex.ru/maps/10754/serpuhov/stops/stop__9682809/",
            ),
        },
    },
    "moscow": {
        "ru": "Москва",
        "en": "Moscow",
        "districts": {
            "severny": {
                "ru": "Северный",
                "en": "Severny",
                "stops": ("stop__9887464",),
            },
            "severnoye_medvedkovo": {
                "ru": "Северное Медведково",
                "en": "Severnoye Medvedkovo",
                "stops": ("stop__9641209", "stop__9641210"),
            },
            "tverskoy": {
                "ru": "Тверской",
                "en": "Tverskoy",
                "stops": ("stop__9641010",),
            },
        },
        "stops": {
            "stop__9641010": (
                "Белорусский вокзал · 2A",
                "https://yandex.ru/maps/213/moscow/stops/stop__9641010/",
            ),
            "stop__9641209": (
                "Осташковская улица",
                "https://yandex.ru/maps/213/moscow/stops/stop__9641209/",
            ),
            "stop__9641210": (
                "Осташковская улица",
                "https://yandex.ru/maps/213/moscow/stops/stop__9641210/",
            ),
            "stop__9887464": (
                "9-я Северная линия",
                "https://yandex.ru/maps/213/moscow/stops/stop__9887464/",
            ),
            "3632067864": (
                "МЦД Долгопрудная · 1A",
                "https://yandex.ru/maps/213/moscow/stops/3632067864/",
            ),
        },
    },
    "kazan": {
        "ru": "Казань",
        "en": "Kazan",
        "stops": {
            "stop__9669154": (
                "Проектная улица",
                "https://yandex.ru/maps/43/kazan/stops/stop__9669154/",
            ),
        },
    },
    "yekaterinburg": {
        "ru": "Екатеринбург",
        "en": "Yekaterinburg",
        "stops": {
            "stop__9810882": (
                "Железнодорожный вокзал",
                "https://yandex.ru/maps/54/yekaterinburg/stops/stop__9810882/",
            ),
        },
    },
    "novosibirsk": {
        "ru": "Новосибирск",
        "en": "Novosibirsk",
        "stops": {
            "stop__9981626": (
                "Метро Речной вокзал",
                "https://yandex.ru/maps/65/novosibirsk/stops/stop__9981626/",
            ),
        },
    },
    "ufa": {
        "ru": "Уфа",
        "en": "Ufa",
        "stops": {
            "stop__9905444": (
                "Республиканский выставочный комплекс",
                "https://yandex.ru/maps/172/ufa/stops/stop__9905444/",
            ),
        },
    },
    "perm": {
        "ru": "Пермь",
        "en": "Perm",
        "stops": {
            "stop__9907089": ("ТЭЦ-14", "https://yandex.ru/maps/50/perm/stops/stop__9907089/"),
        },
    },
    "vladivostok": {
        "ru": "Владивосток",
        "en": "Vladivostok",
        "stops": {
            "stop__9979924": (
                "Автовокзал",
                "https://yandex.ru/maps/75/vladivostok/stops/stop__9979924/",
            ),
        },
    },
    "krasnodar": {
        "ru": "Краснодар",
        "en": "Krasnodar",
        "stops": {
            "stop__10027225": (
                "Восточный рынок",
                "https://yandex.ru/maps/35/krasnodar/stops/stop__10027225/",
            ),
        },
    },
    "tula": {
        "ru": "Тула",
        "en": "Tula",
        "stops": {
            "stop__9795975": (
                "Улица Циолковского",
                "https://yandex.ru/maps/15/tula/stops/stop__9795975/",
            ),
        },
    },
    "tver": {
        "ru": "Тверь",
        "en": "Tver",
        "stops": {
            "stop__9885632": ("Парк Победы", "https://yandex.ru/maps/14/tver/stops/stop__9885632/"),
        },
    },
    "irkutsk": {
        "ru": "Иркутск",
        "en": "Irkutsk",
        "stops": {
            "stop__9795182": (
                "Институт зрения",
                "https://yandex.ru/maps/63/irkutsk/stops/stop__9795182/",
            ),
        },
    },
}
