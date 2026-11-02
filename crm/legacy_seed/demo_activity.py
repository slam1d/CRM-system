"""Fictional, repeatable activity for the furniture CRM demonstration."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from .db import encode_password

COMPANIES = [
    ("Ресторан «Терра»", "Екатерина Морозова", "restaurant"),
    ("Бизнес-центр «Маяк»", "Павел Крылов", "office"),
    ("Бутик-отель «Берег»", "Алина Романова", "hotel"),
    ("Коворкинг «Среда»", "Максим Белов", "office"),
    ("Кофейня «Зёрна»", "Виктория Лебедева", "restaurant"),
    ("Апарт-отель «Север»", "Андрей Новиков", "hotel"),
    ("Архитектурное бюро «Линия»", "Дарья Смирнова", "office"),
    ("Гастробар «Медь»", "Роман Соколов", "restaurant"),
    ("Загородный клуб «Поляна»", "Ольга Кузнецова", "hotel"),
    ("IT-компания «Вектор»", "Никита Фролов", "office"),
    ("Пекарня «Тёплый хлеб»", "Софья Павлова", "restaurant"),
    ("Гостиница «Панорама»", "Михаил Волков", "hotel"),
    ("Дизайн-студия «Объём»", "Анна Захарова", "office"),
    ("Ресторан «Сезоны»", "Дмитрий Орлов", "restaurant"),
    ("Отель «Тихий двор»", "Полина Васильева", "hotel"),
    ("Консалтинговая группа «Аспект»", "Илья Никитин", "office"),
    ("Кофейня «Круг»", "Марина Алексеева", "restaurant"),
    ("Гостевой комплекс «Лесной»", "Артём Егоров", "hotel"),
]

PACKAGES = {
    "office": [
        (
            "Рабочие места и переговорная",
            [
                ("Рабочий стол с кабель-каналом", 12, 32500),
                ("Шкаф для документов", 4, 24800),
                ("Стол для переговорной", 1, 89000),
                ("Доставка и сборка", 1, 28000),
            ],
        ),
        (
            "Ресепшен и зона ожидания",
            [
                ("Стойка ресепшен по эскизу", 1, 148000),
                ("Диван для зоны ожидания", 2, 67000),
                ("Журнальный стол", 2, 18500),
                ("Монтаж и регулировка", 1, 22000),
            ],
        ),
    ],
    "restaurant": [
        (
            "Оснащение основного зала",
            [
                ("Обеденный стол, шпон дуба", 10, 28500),
                ("Стул с износостойкой обивкой", 40, 14200),
                ("Диван пристенный", 3, 78000),
                ("Доставка и монтаж", 1, 35000),
            ],
        ),
        (
            "Барная зона и летняя терраса",
            [
                ("Барная стойка по проекту", 1, 215000),
                ("Барный стул", 12, 16800),
                ("Стол для террасы", 6, 21900),
                ("Монтаж на объекте", 1, 27000),
            ],
        ),
    ],
    "hotel": [
        (
            "Комплектация номерного фонда",
            [
                ("Кровать с мягким изголовьем", 12, 74500),
                ("Прикроватная тумба", 24, 16900),
                ("Шкаф гостиничный", 12, 38600),
                ("Доставка, подъём и сборка", 1, 95000),
            ],
        ),
        (
            "Лобби и гостевая зона",
            [
                ("Стойка администратора", 1, 182000),
                ("Кресло для лобби", 8, 42000),
                ("Консоль, шпон ореха", 3, 32900),
                ("Монтаж и приёмка", 1, 38000),
            ],
        ),
    ],
}

TASK_NAMES = (
    "Согласовать чертежи и образцы материалов",
    "Передать спецификацию и проверить изготовление",
    "Проверить комплектацию перед отгрузкой",
    "Провести монтаж и подписать акт приёмки",
)
STAGES = ("discovery", "proposal", "negotiation", "won", "won", "lost")
PROJECT_STAGES = ("preparation", "design", "production", "installation", "done")
REFUSALS = (
    "Клиент перенёс открытие объекта на следующий квартал.",
    "Предложение превысило утверждённый бюджет.",
    "Заказчик выбрал поставщика с более коротким сроком.",
)


def add_account(db, email, name, role, password):
    existing = db.execute(
        "SELECT id,role FROM staff WHERE email=?", (email,)
    ).fetchone()
    if existing:
        if existing["role"] != role:
            raise ValueError(f"Demo account has an unexpected role: {email}")
        return existing["id"]
    return db.execute(
        "INSERT INTO staff(email,name,role,password_hash) VALUES(?,?,?,?)",
        (email, name, role, encode_password(password)),
    ).lastrowid


def add_event(events, deal, author, message, timestamp):
    events.append((deal, author, message, timestamp))


def add_proposal(db, deal, version, items, discount, status, note, timestamp):
    cents = [(title, quantity, price * 100) for title, quantity, price in items]
    total = (
        sum(quantity * price for _, quantity, price in cents) * (100 - discount) + 50
    ) // 100
    proposal = db.execute(
        """INSERT INTO proposals(deal_id,version,discount,total,status,review_note,created_at)
        VALUES(?,?,?,?,?,?,?)""",
        (deal, version, discount, total, status, note, timestamp),
    ).lastrowid
    db.executemany(
        "INSERT INTO proposal_items(proposal_id,title,quantity,price) VALUES(?,?,?,?)",
        [(proposal, *item) for item in cents],
    )
    return proposal, total


def populate_activity(db):
    """Caller holds the transaction and records the one-time seed marker."""
    manager = db.execute(
        "SELECT id FROM staff WHERE email='manager@example.test' AND role='manager'"
    ).fetchone()
    leader = db.execute(
        "SELECT id FROM staff WHERE email='leader@example.test' AND role='leader'"
    ).fetchone()
    coordinator = db.execute(
        "SELECT id FROM staff WHERE email='coordinator@example.test' AND role='coordinator'"
    ).fetchone()
    if not all((manager, leader, coordinator)):
        raise ValueError("Initialize the base demo accounts before activity data")
    second_manager = add_account(
        db, "sales@example.test", "Анастасия Миронова", "manager", "DemoSales2026!"
    )
    second_coordinator = add_account(
        db,
        "projects@example.test",
        "Алексей Громов",
        "coordinator",
        "DemoProjects2026!",
    )
    today = datetime.now(ZoneInfo("Europe/Moscow")).date()
    project_number = 0
    activity_events = []
    for company_number, (name, contact, sector) in enumerate(COMPANIES):
        owner = second_manager if (company_number * 5) % 7 < 2 else manager["id"]
        company = db.execute(
            "INSERT INTO companies(name,contact,email,phone,owner_id) VALUES(?,?,?,?,?)",
            (
                name,
                contact,
                f"office{company_number + 1}@example.test",
                f"+7 900 000-{company_number + 10:02d}-00",
                owner,
            ),
        ).lastrowid
        for package_number, (title, items) in enumerate(PACKAGES[sector]):
            index = company_number * 2 + package_number
            stage = STAGES[(company_number + package_number * 3) % len(STAGES)]
            age = {
                "discovery": 3,
                "proposal": 12,
                "negotiation": 18,
                "won": 45,
                "lost": 29,
            }[stage]
            started = today - timedelta(days=age + index % 5)

            def timestamp(offset):
                return f"{started + timedelta(days=offset)} {9 + index % 7:02d}:20:00"

            note = (
                "Образцы отделки согласовать с дизайнером заказчика. "
                "Доставка через служебный вход, время согласовать с управляющим."
            )
            deal = db.execute(
                """INSERT INTO deals(company_id,owner_id,title,stage,note,created_at)
                VALUES(?,?,?,?,?,?)""",
                (company, owner, title, stage, note, timestamp(0)),
            ).lastrowid
            add_event(
                activity_events,
                deal,
                owner,
                f"Обращение от компании {name}. Контакт — {contact}.",
                timestamp(0),
            )
            add_event(activity_events, deal, owner, note, timestamp(1))
            if stage == "discovery":
                add_event(
                    activity_events,
                    deal,
                    owner,
                    "Запрошен план помещения. Следующий шаг — согласовать замер и бюджет.",
                    timestamp(2),
                )
                continue
            versions = 2 if stage in ("negotiation", "won", "lost") else 1
            if versions == 2:
                revised_items = [
                    (label, qty, price + 1500) for label, qty, price in items
                ]
                add_proposal(
                    db,
                    deal,
                    1,
                    revised_items,
                    15,
                    "returned",
                    "Уточните логистику и уменьшите скидку. Клиент согласовал замену отделки.",
                    timestamp(3),
                )
                add_event(
                    activity_events,
                    deal,
                    owner,
                    "Подготовлено предложение v1 со скидкой 15%.",
                    timestamp(3),
                )
                add_event(
                    activity_events,
                    deal,
                    leader["id"],
                    "Предложение v1 возвращено. Пересчитать доставку и варианты отделки.",
                    timestamp(4),
                )
            status = "approved"
            discount = (5, 8, 10)[index % 3]
            review_note = ""
            if stage == "proposal":
                discount = 12 + index % 4
                status = "returned" if company_number % 2 else "pending"
                if status == "returned":
                    review_note = "Уточните стоимость монтажа и предложите скидку в пределах бюджета."
            proposal, total = add_proposal(
                db, deal, versions, items, discount, status, review_note, timestamp(6)
            )
            add_event(
                activity_events,
                deal,
                owner,
                f"Предложение v{versions} подготовлено. Скидка {discount}%.",
                timestamp(6),
            )
            if status == "returned":
                add_event(
                    activity_events, deal, leader["id"], review_note, timestamp(7)
                )
            if stage == "negotiation":
                add_event(
                    activity_events,
                    deal,
                    owner,
                    "Клиент рассматривает предложение. Состав заказа согласован, ожидаем решение по срокам.",
                    timestamp(9),
                )
            if stage == "lost":
                add_event(
                    activity_events,
                    deal,
                    owner,
                    "Сделка проиграна. " + REFUSALS[index % 3],
                    timestamp(14),
                )
            if stage != "won":
                continue
            project_stage = PROJECT_STAGES[project_number % len(PROJECT_STAGES)]
            assigned = (
                second_coordinator if project_number % 3 == 2 else coordinator["id"]
            )
            deadline_offset = {
                "preparation": 28,
                "design": 20,
                "production": 10,
                "installation": 2,
                "done": -4,
            }[project_stage]
            deadline = today + timedelta(days=deadline_offset)
            project = db.execute(
                """INSERT INTO projects(deal_id,proposal_id,coordinator_id,stage,deadline)
                VALUES(?,?,?,?,?)""",
                (deal, proposal, assigned, project_stage, deadline.isoformat()),
            ).lastrowid
            add_event(
                activity_events,
                deal,
                owner,
                f"Клиент подтвердил предложение v{versions}. Создан проект №{project}.",
                timestamp(10),
            )
            completed_count = {
                "preparation": 0,
                "design": 0,
                "production": 1,
                "installation": 3,
                "done": 4,
            }[project_stage]
            for task_index, task_name in enumerate(TASK_NAMES):
                due = deadline - timedelta(days=(21, 14, 7, 0)[task_index])
                completed = int(task_index < completed_count)
                db.execute(
                    "INSERT INTO project_tasks(project_id,title,due,completed) VALUES(?,?,?,?)",
                    (project, task_name, due.isoformat(), completed),
                )
                if completed:
                    add_event(
                        activity_events,
                        deal,
                        assigned,
                        "Выполнена задача: " + task_name,
                        f"{due} 10:00:00",
                    )
            paid_percentages = {
                "preparation": [],
                "design": [30],
                "production": [30, 30],
                "installation": [30, 50],
                "done": [30, 50, 20],
            }[project_stage]
            paid = 0
            for payment_index, percentage in enumerate(paid_percentages):
                amount = (total * percentage + 99) // 100
                if (
                    project_stage == "done"
                    and payment_index == len(paid_percentages) - 1
                ):
                    amount = total - paid
                paid += amount
                reference = f"DEMO-ACTIVITY-{index + 1:03d}-{payment_index + 1}"
                db.execute(
                    """INSERT INTO payments(project_id,amount,reference,author_id,created_at)
                    VALUES(?,?,?,?,?)""",
                    (
                        project,
                        amount,
                        reference,
                        leader["id"],
                        timestamp(11 + payment_index * 5),
                    ),
                )
                add_event(
                    activity_events,
                    deal,
                    leader["id"],
                    f"Зарегистрирована оплата по документу {reference}.",
                    timestamp(11 + payment_index * 5),
                )
            add_event(
                activity_events,
                deal,
                assigned,
                {
                    "preparation": "Ожидаем предоплату. Уточнены ответственные на объекте.",
                    "design": "В работе чертежи и подбор образцов материалов.",
                    "production": "Спецификация передана в производство. Согласован контрольный выезд.",
                    "installation": "Мебель доставлена. Монтаж согласован с управляющим.",
                    "done": "Все задачи выполнены. Акт приёмки подписан, проект завершён.",
                }[project_stage],
                f"{today - timedelta(days=1)} 12:30:00",
            )
            project_number += 1

    db.executemany(
        "INSERT INTO events(deal_id,author_id,message,created_at) VALUES(?,?,?,?)",
        sorted(activity_events, key=lambda entry: entry[3]),
    )
