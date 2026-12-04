-- Учебный пример для отдельной базы PostgreSQL после применения миграций.
-- Показывает, как из спецификации получается сумма предложения.
BEGIN;

INSERT INTO staff
    (id, password, is_superuser, username, first_name, last_name, is_staff,
     is_active, date_joined, email, name, role)
VALUES
    (-101, '!', false, 'example-sql@example.test', '', '', false,
     false, CURRENT_TIMESTAMP, 'example-sql@example.test', 'Учебный менеджер', 'manager');

INSERT INTO companies (id, name, contact, email, phone, owner_id, archived, note)
VALUES (-101, 'Мебельная студия «Пример»', 'Анна', '', '', -101, false, '');

INSERT INTO deals
    (id, company_id, owner_id, title, stage, note, created_at, archived, lost_reason)
VALUES
    (-101, -101, -101, 'Оснащение переговорной', 'negotiation', '', CURRENT_TIMESTAMP, false, '');

INSERT INTO proposals (id, deal_id, version, discount, total, status, review_note, created_at)
VALUES (-101, -101, 1, 15, 2550000, 'pending', '', CURRENT_TIMESTAMP);

-- Цена единицы и итог хранятся в копейках.
INSERT INTO proposal_items (id, proposal_id, title, quantity, price) VALUES
    (-101, -101, 'Стол', 2, 1000000),
    (-102, -101, 'Стул', 4, 250000);

-- Ожидается 30 000,00 руб. до скидки и 25 500,00 руб. после скидки.
SELECT d.title, p.version, p.discount,
       sum(i.quantity * i.price) / 100.0 AS gross_rub,
       round(sum(i.quantity * i.price) * (100 - p.discount) / 10000.0, 2) AS net_rub,
       p.total / 100.0 AS stored_rub
FROM deals AS d
JOIN proposals AS p ON p.deal_id = d.id
JOIN proposal_items AS i ON i.proposal_id = p.id
WHERE d.id = -101
GROUP BY d.title, p.version, p.discount, p.total;

SET CONSTRAINTS ALL IMMEDIATE;
ROLLBACK;
