# Smart Subscription Registry

AI-платформа для управления личными подписками и регулярными платежами.

---

## 1. Как запустить проект

### Docker Compose (рекомендуется)

```bash
docker compose up --build
```

Проект запускается одной командой. PostgreSQL и API-сервер стартуют автоматически, миграции применяются при старте контейнера API через `alembic upgrade head`.

API будет доступен по адресу `http://localhost:8000`. Swagger UI: `http://localhost:8000/docs`.

### Локальная разработка

```bash
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload
```

## 2. Как запустить тесты

```bash
pip install -r requirements.txt
python -m pytest tests/ -v
```

Тесты используют in-memory SQLite через aiosqlite - в соответствии с требованием «внешних зависимостей в тестах быть не должно». Все 26 тестов работают полностью изолированно, без PostgreSQL и сети.

## 3. Почему lazy expiry не применяется к рекуррентным обязательствам

Рекуррентные обязательства (monthly/quarterly/yearly) представляют собой текущие финансовые обязательства, которые должны всегда оставаться видимыми для пользователя. Если подписка на ежемесячный платёж была создана и её `next_payment_date` ушёл в прошлое — это значит, что платёж просрочен, а не что обязательство исчезло. Отображение таких записей как `expired` скрыло бы от пользователя информацию о задолженности.

Разовые обязательства (recurrence = null) - это единичные платежи, которые после наступления даты оплаты теряют актуальность и переводятся в `expired`.

## 4. Как обрабатываются граничные случаи с датами при рекуррентности

Для сдвига `next_payment_date` используется `python-dateutil.relativedelta`, который корректно обрабатывает:

- **31 января + 1 месяц** -> 28 февраля (невисокосный год) или 29 февраля (високосный)
- **31 марта + 1 месяц** -> 30 апреля
- **31 декабря + 1 год**-> 31 декабря следующего года

Сдвиг всегда выполняется от текущей `next_payment_date`, а не от текущей даты. Это гарантирует, что дата платежа смещается последовательно: 31.01 -> 28.02 -> 31.03 -> 30.04 и т.д.

## 5. Какие компромиссы сделал и что бы сделал иначе

### Компромиссы

- **Аутентификация не реализована** - текущий API работает без авторизации, что допустимо для MVP, но в продакшене потребуется JWT/OAuth2.
- **SSE через in-memory очередь** - работает для одного инстанса, но не масштабируется на несколько воркеров. В продакшене стоит использовать Redis Pub/Sub.

### Что сделал бы иначе при наличии большего времени

- Добавил бы pagination для `GET /obligations` при большом объёме данных
- Реализовал бы rate limiting на API-endpoints
- Добавил бы background-задачи для автоматической проверки просроченных платежей (cron-подобный механизм)
- Внёс бы аудит-лог (кто и когда оплатил/удалил обязательство)
- Реализовал бы интеграционные тесты с реальным PostgreSQL через testcontainers

## 6. Примеры запросов

### Создание обязательства

```bash
curl -X POST http://localhost:8000/obligations \
  -H "Content-Type: application/json" \
  -d '{
    "title": "Netflix",
    "amount": 999.99,
    "currency": "RUB",
    "category": "subscription",
    "recurrence": "monthly",
    "next_payment_date": "2026-08-01"
  }'
```

Ответ:
```json
{
  "obligation": {
    "id": "...",
    "title": "Netflix",
    "amount": 999.99,
    "currency": "RUB",
    "category": "subscription",
    "recurrence": "monthly",
    "next_payment_date": "2026-08-01",
    "status": "active",
    "created_at": "...",
    "updated_at": "..."
  },
  "warning": null
}
```

### Создание с дублем и warning

```bash
curl -X POST http://localhost:8000/obligations \
  -H "Content-Type: application/json" \
  -d '{
    "title": "Netflix",
    "amount": 999.99,
    "currency": "RUB",
    "category": "subscription",
    "recurrence": "monthly",
    "next_payment_date": "2026-08-01"
  }'
```

Ответ:
```json
{
  "obligation": { "..." },
  "warning": "Active obligation with title 'Netflix' already exists. Duplicate created."
}
```

### Список обязательств с фильтрами

```bash
# Все обязательства
curl http://localhost:8000/obligations

# Только подписки
curl "http://localhost:8000/obligations?category=subscription"

# Только активные
curl "http://localhost:8000/obligations?status=active"

# Подписки + активные
curl "http://localhost:8000/obligations?category=subscription&status=active"
```

### Ближайшие платежи

```bash
# На 7 дней (по умолчанию)
curl http://localhost:8000/obligations/upcoming

# На 30 дней
curl "http://localhost:8000/obligations/upcoming?days=30"
```

Ответ:
```json
{
  "obligations": [ { "..." } ],
  "totals": [
    { "currency": "RUB", "total": 2999.97, "count": 3 },
    { "currency": "USD", "total": 15.00, "count": 1 }
  ],
  "renewal_alerts": [ { "..." } ]
}
```

### Оплата обязательства

```bash
curl -X POST http://localhost:8000/obligations/{id}/pay
```

### Удаление обязательства (с SSE-событием)

```bash
curl -X DELETE http://localhost:8000/obligations/{id}
```

### SSE-поток событий

```bash
curl -N http://localhost:8000/obligations/events
```

При удалении любого обязательства клиент получит:
```
data: {"event": "obligation_deleted", "id": "..."}
```

---

## API Endpoints

| Метод | Путь | Описание |
|-------|------|----------|
| `GET` | `/health` | Health check |
| `POST` | `/obligations` | Создание обязательства |
| `GET` | `/obligations` | Список обязательств (фильтрация по `category`, `status`) |
| `GET` | `/obligations/upcoming?days=N` | Ближайшие платежи (по умолчанию N=7) |
| `POST` | `/obligations/{id}/pay` | Фиксация оплаты |
| `DELETE` | `/obligations/{id}` | Удаление обязательства |
| `GET` | `/obligations/events` | SSE-поток событий удаления |

## Архитектура

- **Repository pattern** — изоляция работы с БД
- **Service layer** — бизнес-логика
- **SQLAlchemy 2.0 async** + asyncpg — асинхронные операции с PostgreSQL
- **Pydantic v2** — валидация запросов и ответов
- **Alembic** — миграции
- **pytest-asyncio** + httpx — тестирование через ASGI-транспорт


## Почему этот проект интересен?

Автоматизация рутинных процессов - это неотъемлемая часть прогресса: создавая подобные инструменты, мы делаем вклад в развитие человеческого потенциала. Учёт подписок и регулярных платежей - это повседневная задача, которая в настоящее время решается вручную или при помощи примитивных таблиц. Автоматизация этого процесса сокращает время обработки до минимума, исключает ошибки, вызванные человеческим фактором, и обеспечивает надёжное хранение финансовых обязательств пользователя.

## Роль в команде

Как backend-разработчик, я сосредоточен на создании надёжных и пригодных к тестированию API, которые станут фундаментом для интеллектуальных систем управления финансами. Опыт работы с принципами чистой архитектуры и тщательное unit-тестирование гарантируют надёжность и удобство сопровождения системы в долгосрочной перспективе.

## Сколько времени я готов уделять проекту

Я готов вкладываться в проект на постоянной основе, уделяя до 40 часов в неделю. Масштабность и серьёзность задачи требуют соответствующего уровня вовлечённости, и я настроен на результат
