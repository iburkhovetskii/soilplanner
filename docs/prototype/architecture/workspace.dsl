workspace "Soil Planner" "Фактическая архитектура сценария S-01 на основе main, коммит 8e04ed2" {
    !impliedRelationships false

    model {
        agronomist = person "Главный агроном" "Выбирает хозяйство, задаёт целевые площади и проверяет план севооборота."

        planner = softwareSystem "Soil Planner" "Рассчитывает размещение культур по полям и показывает выполнение плана." {
            web = container "Веб-клиент" "Показывает вводные, ход задачи, назначения, карту и дефициты." "React, TypeScript, Leaflet" "Браузер"
            api = container "API" "Читает справочники, ставит задания, отдаёт результаты и собирает GeoJSON." "FastAPI, Python"
            worker = container "Расчётный воркер" "Выполняет оптимизацию севооборота, проверку правил и расчёт дефицитов по культурам." "Celery, OR-Tools CP-SAT, Python"
            broker = container "Очередь solve" "Доставляет задания воркеру. Сообщение содержит job_id." "RabbitMQ" "Очередь"
            db = container "База заданий" "Хранит параметры, статусы и результаты заданий, а также отметки обработки сообщений." "PostgreSQL 16" "База данных"
            inputFiles = container "Исходная выгрузка" "История культур и обработок, агроправила и контуры полей. Монтируется на чтение через SOIL_DATA_DIR." "XLSX, CSV, Parquet" "Файлы"
            runFiles = container "Сохранённые расчёты" "Хранит JSON успешных расчётов для списка и повторного открытия по run_id." "Файловый каталог backend/results" "Файлы"
        }

        tiles = softwareSystem "OpenStreetMap" "Поставляет базовый слой интерактивной карты." "Внешняя система"

        agronomist -> planner "Планирует севооборот одного хозяйства"
        planner -> tiles "Запрашивает тайлы подложки" "HTTPS"

        agronomist -> web "Выбирает хозяйство, редактирует цели и открывает результат" "Веб-интерфейс"
        web -> api "Загружает вводные, отправляет расчёт, опрашивает статус, открывает результаты и карту" "HTTP / JSON"
        web -> tiles "Загружает тайлы подложки" "HTTPS"
        api -> inputFiles "Читает историю, справочники и контуры полей" "Файловое чтение"
        api -> db "Создаёт задание, читает статусы и результаты" "Протокол PostgreSQL"
        api -> broker "Публикует задачу с job_id после записи в БД" "AMQP"
        broker -> worker "Доставляет задачу из очереди solve" "AMQP"
        worker -> broker "Подтверждает обработку задания" "AMQP"
        worker -> db "Читает параметры и фиксирует статус, результат и отметку обработки" "Протокол PostgreSQL"
        worker -> inputFiles "Читает историю, агроправила и контуры для расчёта" "Файловое чтение"
        worker -> runFiles "Сохраняет успешный расчёт после записи результата в БД" "JSON / файловая запись"
        api -> runFiles "Читает список и открывает сохранённый результат по run_id" "JSON / файловое чтение"
    }

    views {
        systemContext planner "1-context" {
            title "C4 Context — Soil Planner"
            description "Участник сценария S-01 и внешний сервис подложки карты."
            include *
            autoLayout lr 200 120
        }

        container planner "2-container" {
            title "C4 Container — Soil Planner"
            description "Контейнеры и файловые каталоги рабочего стенда S-01. Файловые каталоги разделяются API и воркером."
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
