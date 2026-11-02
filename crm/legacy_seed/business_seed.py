from datetime import date, timedelta
from .db import encode_password


def populate(db):
    accounts = [
        ("leader@example.test", "Мария Белова", "leader", "DemoLeader2026!"),
        (
            "coordinator@example.test",
            "Денис Орлов",
            "coordinator",
            "DemoCoordinator2026!",
        ),
    ]
    for email, name, role, password in accounts:
        db.execute(
            "INSERT OR IGNORE INTO staff(email,name,role,password_hash) VALUES(?,?,?,?)",
            (email, name, role, encode_password(password)),
        )
    manager = db.execute(
        "SELECT id FROM staff WHERE role='manager' ORDER BY id LIMIT 1"
    ).fetchone()
    if not manager:
        db.execute(
            "INSERT INTO staff(email,name,role,password_hash) VALUES(?,?,'manager',?)",
            (
                "manager@example.test",
                "Александр Кошкидько",
                encode_password("DemoManager2026!"),
            ),
        )
        manager = db.execute(
            "SELECT id FROM staff WHERE email='manager@example.test'"
        ).fetchone()
    owner = manager["id"]
    coordinator = db.execute(
        "SELECT id FROM staff WHERE email='coordinator@example.test'"
    ).fetchone()["id"]
    leader = db.execute(
        "SELECT id FROM staff WHERE email='leader@example.test'"
    ).fetchone()["id"]
    samples = [
        (
            "Ресторан «Лист»",
            "Анна Миронова",
            "Мебель для основного зала",
            "proposal",
            12,
            [
                ("Стол из массива дуба", 12, 2800000),
                ("Стул с мягким сиденьем", 48, 1250000),
            ],
        ),
        (
            "Бюро «Контур»",
            "Алексей Соколов",
            "Комплектация нового офиса",
            "negotiation",
            5,
            [("Рабочая станция", 16, 3500000), ("Шкаф для документов", 4, 2200000)],
        ),
        (
            "Отель «Сосны»",
            "Елена Волкова",
            "Номерной фонд · первая очередь",
            "won",
            8,
            [
                ("Кровать с изголовьем", 10, 7400000),
                ("Прикроватная тумба", 20, 1600000),
            ],
        ),
        (
            "Кофейня «Точка»",
            "Игорь Петров",
            "Барная стойка и посадочная зона",
            "discovery",
            0,
            [],
        ),
    ]
    for name, contact, title, stage, discount, items in samples:
        company = db.execute(
            "INSERT INTO companies(name,contact,email,phone,owner_id) VALUES(?,?,?,?,?)",
            (name, contact, "client@example.test", "+7 900 000-00-00", owner),
        ).lastrowid
        deal = db.execute(
            "INSERT INTO deals(company_id,owner_id,title,stage,note) VALUES(?,?,?,?,?)",
            (company, owner, title, stage, "Согласовать материалы и сроки поставки."),
        ).lastrowid
        db.execute(
            "INSERT INTO events(deal_id,author_id,message) VALUES(?,?,?)",
            (
                deal,
                owner,
                "Зафиксированы потребности клиента и предварительный состав заказа.",
            ),
        )
        if not items:
            continue
        total = (
            sum(quantity * price for _, quantity, price in items) * (100 - discount)
            + 50
        ) // 100
        proposal = db.execute(
            "INSERT INTO proposals(deal_id,version,discount,total,status) VALUES(?,1,?,?,?)",
            (deal, discount, total, "pending" if discount > 10 else "approved"),
        ).lastrowid
        db.executemany(
            "INSERT INTO proposal_items(proposal_id,title,quantity,price) VALUES(?,?,?,?)",
            [(proposal, *item) for item in items],
        )
        if stage == "won":
            deadline = (date.today() + timedelta(days=21)).isoformat()
            project = db.execute(
                "INSERT INTO projects(deal_id,proposal_id,coordinator_id,stage,deadline) VALUES(?,?,?,'design',?)",
                (deal, proposal, coordinator, deadline),
            ).lastrowid
            db.execute(
                "INSERT INTO payments(project_id,amount,reference,author_id) VALUES(?,?,?,?)",
                (project, (total * 30 + 99) // 100, "DEMO-PAYMENT-001", leader),
            )
            db.executemany(
                "INSERT INTO project_tasks(project_id,title,due) VALUES(?,?,?)",
                [
                    (
                        project,
                        "Согласовать чертежи и материалы",
                        (date.today() - timedelta(days=1)).isoformat(),
                    ),
                    (
                        project,
                        "Передать спецификацию в производство",
                        (date.today() + timedelta(days=3)).isoformat(),
                    ),
                    (project, "Проверить комплектацию и монтаж", deadline),
                ],
            )
