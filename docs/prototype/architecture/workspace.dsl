workspace "Soil Planner" "Планирование одного хозяйства, фоновый расчёт и импорт снимков ERP" {
    !impliedRelationships false

    model {
        agronomist = person "Главный агроном" "Выбирает хозяйство, задаёт целевые площади и проверяет план севооборота."

        planner = softwareSystem "Soil Planner" "Рассчитывает размещение культур по полям и показывает выполнение плана." {
            web = container "Веб-клиент" "Показывает вводные, ход задачи, назначения, карту и дефициты." "React, TypeScript, Leaflet" "Браузер"
            api = container "API" "Читает справочники, ставит задания, отдаёт результаты и собирает GeoJSON." "FastAPI, Python"
            worker = container "Расчётный воркер" "Выполняет оптимизацию севооборота, проверку правил и расчёт дефицитов по культурам." "Celery, OR-Tools CP-SAT, Python"
            broker = container "Очередь solve" "Доставляет задания воркеру. Сообщение содержит job_id." "RabbitMQ" "Очередь"
            db = container "База данных" "Хранит задания, результаты, отметки обработки сообщений, версии снимков ERP и агроправил." "PostgreSQL 16" "База данных"
            inputFiles = container "Исходная выгрузка" "История культур и обработок, агроправила и контуры полей. Монтируется на чтение через SOIL_DATA_DIR." "XLSX, CSV, Parquet" "Файлы"
        }

        tiles = softwareSystem "OpenStreetMap" "Поставляет базовый слой интерактивной карты." "Внешняя система"
        erp = softwareSystem "Тестовая ERP" "Публикует каталог хозяйств и версионированные снимки за сезон." "Внешняя система"

        agronomist -> planner "Планирует севооборот одного хозяйства"
        planner -> tiles "Запрашивает тайлы подложки" "HTTPS"
        planner -> erp "Получает данные хозяйства и агроправила" "HTTP / JSON"

        agronomist -> web "Выбирает хозяйство, редактирует цели и открывает результат" "Веб-интерфейс"
        web -> api "Загружает вводные, отправляет расчёт, опрашивает статус, открывает результаты и карту" "HTTP / JSON"
        web -> tiles "Загружает тайлы подложки" "HTTPS"
        api -> inputFiles "Читает историю, справочники и контуры полей" "Файловое чтение"
        api -> erp "Читает каталог и выбранную версию снимка" "HTTP / JSON"
        api -> db "Сохраняет снимки ERP, создаёт задания, читает планы и связанные с ними контуры" "Протокол PostgreSQL"
        api -> broker "Публикует задачу с job_id после записи в БД" "AMQP"
        broker -> worker "Доставляет задачу из очереди solve" "AMQP"
        worker -> broker "Подтверждает обработку задания" "AMQP"
        worker -> db "Читает параметры и закреплённый снимок ERP, фиксирует статус, результат и отметку обработки" "Протокол PostgreSQL"
        worker -> inputFiles "Читает историю, агроправила и контуры при расчёте по файлам" "Файловое чтение"
    }

    views {
        systemContext planner "1-context" {
            title "C4 Context — Soil Planner"
            description "Главный агроном, источник снимков хозяйства и сервис подложки карты."
            include *
            autoLayout lr 200 120
        }

        container planner "2-container" {
            title "C4 Container — Soil Planner"
            description "API импортирует снимки ERP в PostgreSQL. Воркер рассчитывает планы по выбранному снимку или файловой выгрузке."
            include *
            autoLayout lr 200 120
        }

        terminology {
            person "Человек"
            softwareSystem "Программная система"
            container "Контейнер"
        }

        styles {
            element "Person" {
                shape Person
                background #173654
                color #FFFFFF
            }
            element "Software System" {
                shape RoundedBox
                background #286796
                color #FFFFFF
            }
            element "Container" {
                background #286796
                color #FFFFFF
            }
            element "Внешняя система" {
                background #595959
            }
            element "Браузер" {
                shape WebBrowser
            }
            element "Очередь" {
                shape Pipe
            }
            element "База данных" {
                shape Cylinder
            }
            element "Файлы" {
                shape Folder
            }
        }
    }
}
