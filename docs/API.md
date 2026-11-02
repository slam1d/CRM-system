# API Форма CRM

Документация доступна в приложении по `/docs`, спецификация — `/openapi.json`.
Это страница описания API, интерактивного Swagger UI после перехода на Django нет.

Вход через `GET /login`, затем `POST /login` с email, password и csrfmiddlewaretoken.
Сохраняйте cookies. После входа токен обновляется. `GET /api/session` возвращает новый
`csrf_token`, который передаётся в `X-CSRF-Token` для JSON-запросов изменения данных.
Проверяются также CSRF cookie и Origin/Referer. Для HTML-форм используется поле
`csrfmiddlewaretoken`, старое поле `token` заменено.

| Метод | Путь | Результат и доступ |
| --- | --- | --- |
| GET | /api/deals | Массив сделок; менеджер — свои, руководитель и администратор — все |
| GET | /api/projects | Массив проектов; координатор — назначенные, менеджер — по своим сделкам |
| GET | /api/session | CSRF-токен авторизованного сотрудника |
| GET | /api/tickets | Архив заявок, только администратор; q, status, assignee, p |
| POST | /api/tickets | Создание архивной заявки, 201 |
| GET, PUT, DELETE | /api/tickets/{ticket_id} | Чтение, изменение, удаление архивной заявки |

Денежные поля total, amount, price — целое число копеек. Даты сроков — YYYY-MM-DD,
время событий в ответах отображается в Europe/Moscow. Ответы ошибок имеют поле detail.
Коды 401 — нет сессии, 403 — роль/CSRF, 404 — запись не найдена, 409 — конфликт состояния,
422 — некорректные данные. Удаление возвращает 204.

Основные действия CRM выполняются через POST HTML-формы с ответом 303 на карточку.

| Путь | Поля |
| --- | --- |
| /deals/new | title, company_id либо company_name/contact/phone |
| /deals/{id}/proposals | base_version, discount, повторяющиеся item_name/quantity/price |
| /deals/{id}/review | proposal_id, decision (approved/returned), comment |
| /deals/{id}/win | proposal_id, coordinator_id, deadline, confirmed=yes |
| /deals/{id}/lost | reason |
| /deals/{id}/comment | message |
| /projects/{id}/stage | expected — текущий этап |
| /projects/{id}/tasks | title, due |
| /projects/{id}/tasks/{task_id} | только CSRF |
| /projects/{id}/payments | amount в рублях, reference |
| /staff | name, email, password, role |
| /staff/{id} | role, active (0/1) |

JSON API записи для новых бизнес-сущностей пока не реализован. Разграничение доступа
выполняется сервером независимо от того, видна ли кнопка в интерфейсе.
