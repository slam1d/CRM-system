from .db import encode_password


def populate(connection):
    connection.executemany(
        "INSERT INTO staff(email,name,password_hash,role) VALUES(?,?,?,?)",
        [
            ("admin@example.test", "Анна Волкова", encode_password("DemoAdmin2026!"), "admin"),
            ("manager@example.test", "Илья Орлов", encode_password("DemoManager2026!"), "manager"),
        ],
    )
    connection.executemany(
        "INSERT INTO clients(name,phone,email) VALUES(?,?,?)",
        [
            ("Мария Смирнова", "+7 900 000-01-01", "maria@example.test"),
            ("Алексей Иванов", "+7 900 000-01-02", "alex@example.test"),
            ("Ольга Петрова", "+7 900 000-01-03", "olga@example.test"),
        ],
    )
    connection.executemany(
        "INSERT INTO tickets(client_id,assignee_id,title,description,status) VALUES(?,?,?,?,?)",
        [
            (1, 2, "Ноутбук не включается", "Клиент привёз ноутбук и зарядное устройство.", "new"),
            (2, 2, "Замена накопителя SSD", "Согласована установка накопителя на 512 ГБ.", "progress"),
            (3, 2, "Чистка системного блока", "Системный блок очищен, проверены температуры.", "done"),
        ],
    )
