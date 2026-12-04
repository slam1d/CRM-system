import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "diagrams"
WIDTH = 1560
HEIGHT = 1040
INK = "#162d29"
MUTED = "#36534f"
LINE = "#476966"
TINT = "#eef4f1"
ACCENT = "#245d52"


def load_fonts():
    for regular, bold in (("DejaVuSans.ttf", "DejaVuSans-Bold.ttf"), ("arial.ttf", "arialbd.ttf")):
        try:
            return (
                ImageFont.truetype(bold, 39),
                ImageFont.truetype(bold, 31),
                ImageFont.truetype(regular, 27),
                ImageFont.truetype(regular, 25),
            )
        except OSError:
            continue
    raise SystemExit("Для подписей схем установите DejaVu Sans или Arial.")


TITLE, HEADING, BODY, LABEL = load_fonts()


def canvas(title):
    image = Image.new("RGB", (WIDTH, HEIGHT), "white")
    draw = ImageDraw.Draw(image)
    draw.text((42, 18), title, font=TITLE, fill=INK)
    return image, draw


def box(draw, x, y, width, title, *lines, height=162):
    draw.rounded_rectangle(
        (x, y, x + width, y + height), radius=12, fill=TINT, outline=ACCENT, width=3
    )
    for index, value in enumerate((title, *lines)):
        font = HEADING if index == 0 else BODY
        if draw.textlength(value, font=font) > width - 32:
            raise ValueError(f"Текст выходит за границу блока: {value}")
        draw.text((x + 16, y + 11 + index * 36), value, font=font, fill=INK)


def arrow(draw, points, *, dashed=False):
    for (x1, y1), (x2, y2) in zip(points, points[1:]):
        if dashed:
            length = math.hypot(x2 - x1, y2 - y1)
            for offset in range(0, math.ceil(length), 18):
                end = min(offset + 10, length)
                draw.line(
                    [
                        (x1 + (x2 - x1) * d / length, y1 + (y2 - y1) * d / length)
                        for d in (offset, end)
                    ],
                    fill=LINE,
                    width=3,
                )
        else:
            draw.line((x1, y1, x2, y2), fill=LINE, width=3)
    x, y = points[-1]
    px, py = points[-2]
    angle = math.atan2(y - py, x - px)
    draw.polygon(
        [(x, y)]
        + [(x - 17 * math.cos(angle + a), y - 17 * math.sin(angle + a)) for a in (-0.42, 0.42)],
        fill=LINE,
    )


def caption(draw, x, y, value, anchor="mm"):
    draw.text(
        (x, y), value, font=LABEL, fill=MUTED, anchor=anchor, stroke_width=3, stroke_fill="white"
    )


def footer(draw, lines):
    draw.line((42, 903, WIDTH - 42, 903), fill=ACCENT, width=2)
    for index, text in enumerate(lines):
        draw.text((48, 916 + index * 35), text, font=LABEL, fill=MUTED)


def save(image, name):
    OUT.mkdir(exist_ok=True)
    image.save(OUT / f"{name}.png", dpi=(240, 240), optimize=True)


def architecture():
    image, d = canvas("Компоненты внутренней CRM-системы")
    box(d, 450, 94, 660, "Рабочее место сотрудника", "Браузер, HTML, CSS, JavaScript", height=111)
    box(
        d,
        385,
        301,
        790,
        "Django: представления и формы",
        "Сессия, роль сотрудника, CSRF, проверка полей",
        height=115,
    )
    box(d, 65, 533, 650, "Изменение данных", "Сервисы, транзакции, бизнес-правила", height=111)
    box(d, 845, 533, 650, "Чтение данных", "Выборки по роли и владельцу записи", height=111)
    box(d, 425, 762, 710, "PostgreSQL", "Таблицы, внешние ключи и ограничения", height=109)
    arrow(d, [(620, 205), (620, 301)])
    caption(d, 600, 248, "HTTP-запрос", "rm")
    arrow(d, [(945, 301), (945, 205)])
    caption(d, 965, 249, "HTML или JSON", "lm")
    arrow(d, [(610, 416), (610, 470), (390, 470), (390, 533)])
    caption(d, 489, 446, "Команда")
    arrow(d, [(950, 416), (950, 470), (1170, 470), (1170, 533)])
    caption(d, 1060, 446, "Запрос")
    arrow(d, [(390, 644), (390, 703), (600, 703), (600, 762)])
    caption(d, 485, 679, "Запись ORM")
    arrow(d, [(1170, 644), (1170, 703), (960, 703), (960, 762)])
    caption(d, 1070, 679, "Чтение ORM")
    footer(
        d,
        [
            "HTML-страницы используют шаблоны Jinja2. Методы API возвращают JSON.",
            "При изменении взаимосвязанных записей приложение открывает транзакцию.",
        ],
    )
    save(image, "architecture")


def er_sales():
    image, d = canvas("Связи таблиц продаж и клиентской базы")
    width, left, mid, right = 400, 40, 580, 1120
    top, center, bottom = 99, 378, 661
    box(d, left, top, width, "contacts", "id PK", "company_id FK", "name, phone, email")
    box(
        d,
        mid,
        top,
        width,
        "leads",
        "id PK, owner_id FK",
        "deal_id FK, UNIQUE, NULL",
        "title, status",
    )
    box(d, right, top, width, "proposal_items", "id PK, proposal_id FK", "title, quantity, price")
    box(d, left, center, width, "companies", "id PK, owner_id FK", "name, contact, archived")
    box(d, mid, center, width, "deals", "id PK, company_id FK", "owner_id FK, stage")
    box(d, right, center, width, "proposals", "id PK, deal_id FK", "version, total, status")
    box(d, left, bottom, width, "staff", "id PK, email UNIQUE", "role, is_active")
    box(d, mid, bottom, width, "sales_tasks", "id PK, deal_id FK", "owner_id FK, due")
    box(d, right, bottom, width, "stage_changes", "id PK, deal_id FK", "stage, changed_at")
    for x, val in [(240, "0..N"), (780, "0..1"), (1320, "0..N")]:
        arrow(d, [(x, center), (x, top + 162)])
        caption(d, x + 13, 314, val, "lm")
    for x in (left + width, mid + width):
        arrow(d, [(x, 452), (x + 140, 452)])
        caption(d, x + 67, 425, "0..N")
    arrow(d, [(240, bottom), (240, center + 162)])
    caption(d, 255, 602, "0..N", "lm")
    arrow(d, [(780, center + 162), (780, bottom)])
    caption(d, 795, 602, "0..N", "lm")
    arrow(d, [(mid + 300, center + 162), (mid + 300, 596), (1320, 596), (1320, bottom)])
    caption(d, 1185, 572, "0..N")
    arrow(d, [(left + width, 741), (mid, 741)])
    caption(d, 509, 714, "0..N")
    footer(
        d,
        [
            "На конце стрелки указано число связанных записей для одной исходной записи.",
            "PK — первичный ключ, FK — внешний ключ. Все поля owner_id ссылаются на staff.id.",
            "Для каждой сделки номер версии предложения уникален.",
        ],
    )
    save(image, "er-sales")


def er_projects():
    image, d = canvas("Связи таблиц исполнения, оплат и истории")
    width, left, mid, right = 400, 40, 580, 1120
    top, center, bottom = 99, 378, 661
    box(d, left, top, width, "deals", "id PK", "company_id FK, stage")
    box(d, mid, top, width, "projects", "id PK, deal_id FK", "proposal_id FK", "coordinator_id FK")
    box(d, right, top, width, "proposals", "id PK, deal_id FK", "version, total, status")
    box(d, left, center, width, "events", "id PK, deal_id FK", "author_id FK, message")
    box(
        d,
        mid,
        center,
        width,
        "payments",
        "id PK, project_id FK",
        "author_id FK, amount",
        "reference UNIQUE",
    )
    box(d, right, center, width, "project_tasks", "id PK, project_id FK", "title, due, completed")
    box(d, left, bottom, width, "staff", "id PK, role", "name, email")
    box(
        d,
        mid,
        bottom,
        width,
        "refunds",
        "id PK, payment_id FK",
        "author_id FK, amount",
        "reference UNIQUE",
    )
    box(
        d,
        right,
        bottom,
        width,
        "audit_log",
        "id PK, actor_id FK",
        "action, object_type,",
        "object_id",
    )
    for a, b in [(440, 580), (1120, 980)]:
        arrow(d, [(a, 177), (b, 177)])
        caption(d, (a + b) / 2, 150, "0..1")
    for x in (240, 780):
        arrow(d, [(x, top + 162), (x, center)])
        caption(d, x + 13, 315, "0..N", "lm")
    arrow(d, [(880, top + 162), (880, 315), (1320, 315), (1320, center)])
    caption(d, 1180, 292, "0..N")
    arrow(d, [(240, bottom), (240, center + 162)])
    caption(d, 255, 602, "0..N", "lm")
    arrow(d, [(780, center + 162), (780, bottom)])
    caption(d, 795, 602, "0..N", "lm")
    arrow(d, [(240, bottom + 162), (240, 868), (1320, 868), (1320, bottom + 162)])
    caption(d, 1020, 846, "0..N")
    footer(
        d,
        [
            "На конце стрелки указано число связанных записей для одной исходной записи.",
            "В projects уникальны оба внешних ключа: deal_id и proposal_id.",
            "Поля coordinator_id, author_id и actor_id ссылаются на staff.id.",
        ],
    )
    save(image, "er-projects")


def api():
    image, d = canvas("API компаний: чтение и изменение карточки")
    client, app, db = 204, 820, 1370
    for x, title in [(client, "Клиент"), (app, "Django API"), (db, "PostgreSQL")]:
        d.rounded_rectangle(
            (x - 150, 88, x + 150, 151), radius=10, fill=TINT, outline=ACCENT, width=2
        )
        d.text((x, 119), title, font=HEADING, anchor="mm", fill=INK)
        d.line((x, 151, x, 881), fill="#a2b6b0", width=2)

    def section(y, title):
        d.rectangle((40, y, WIDTH - 40, y + 43), fill=TINT)
        d.text((58, y + 4), title, font=LABEL, fill=INK)

    def message(src, dst, y, label, reply=False):
        arrow(d, [(src, y), (dst, y)], dashed=reply)
        caption(d, (src + dst) / 2, y - 18, label)

    section(167, "Вход сотрудника и получение токена")
    message(client, app, 253, "POST /login · email, пароль, CSRF")
    message(app, client, 307, "303 · cookie сессии", reply=True)
    message(client, app, 361, "GET /api/session")
    message(app, client, 415, "200 · csrf_token", reply=True)
    section(437, "Чтение компании")
    message(client, app, 523, "GET /api/companies/{id} · cookie")
    message(app, db, 576, "Компания и её контакты")
    message(app, client, 629, "200 · карточка с контактами", reply=True)
    section(650, "Изменение компании")
    message(client, app, 736, "PUT /api/companies/{id}")
    message(app, db, 789, "Блокировка и запись в транзакции")
    message(app, client, 842, "200 · обновлённая карточка", reply=True)
    footer(
        d,
        [
            "PUT передаёт cookie, JSON и X-CSRF-Token. Для менеджера проверяется владелец компании.",
            "POST /api/companies — 201 при создании. DELETE /api/companies/{id} — 204 при удалении.",
            "Ошибки: 401 — вход; 403 — права или CSRF; 404 — нет записи; 409 — есть сделки; 422 — поля.",
        ],
    )
    save(image, "api")


if __name__ == "__main__":
    architecture()
    er_sales()
    er_projects()
    api()
