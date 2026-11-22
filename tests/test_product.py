import json
from io import StringIO
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from django.core.management import call_command
from django.db import connections, close_old_connections
from django.test import TestCase, Client, TransactionTestCase
from django.utils import timezone
from crm.models import User, Company, Contact, Deal, Lead, SalesTask, Project, Refund, Proposal
from crm import product_services, services


class ProductTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo", stdout=StringIO())

    def setUp(self):
        self.manager = User.objects.get(email="manager@example.test")
        self.other = User.objects.get(email="sales@example.test")
        self.admin = User.objects.get(email="admin@example.test")
        self.leader = User.objects.get(email="leader@example.test")
        self.coordinator = User.objects.get(email="coordinator@example.test")
        self.client.force_login(self.manager)
        self.company = Company.objects.filter(owner=self.manager).first()
        self.deal = Deal.objects.filter(owner=self.manager, stage="discovery").first()

    def post(self, url, data={}, status=303, **kwargs):
        response = self.client.post(url, data, **kwargs)
        self.assertEqual(response.status_code, status, response.content[:900])
        return response

    def test_company_contact_crud_and_access(self):
        self.post(
            "/companies/new",
            {
                "name": "Новая",
                "contact": "Анна",
                "phone": "123",
                "email": "anna@example.test",
                "note": "Описание",
            },
        )
        company = Company.objects.get(name="Новая")
        self.post(
            f"/companies/{company.id}/edit",
            {
                "name": "Изменена",
                "contact": "Анна",
                "phone": "456",
                "email": "anna@example.test",
                "note": "Обновлено",
            },
        )
        self.post(
            f"/companies/{company.id}/contacts/new",
            {"name": "Олег", "position": "Директор", "phone": "789", "email": "oleg@example.test"},
        )
        contact = company.contacts.get()
        self.post(
            f"/companies/{company.id}/contacts/{contact.id}/edit",
            {
                "name": "Олег Петров",
                "position": "Директор",
                "phone": "123",
                "email": "oleg@example.test",
            },
        )
        self.assertContains(self.client.get(f"/companies/{company.id}"), "Олег Петров")
        self.post(f"/companies/{self.company.id}/contacts/{contact.id}/delete", status=404)
        self.post(f"/companies/{company.id}/contacts/{contact.id}/delete")
        self.assertFalse(Contact.objects.filter(pk=contact.id).exists())
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(f"/companies/{company.id}").status_code, 403)
        self.post(f"/companies/{company.id}/edit", {"name": "Чужая"}, 403)

    def test_company_transfer_includes_deals_and_tasks(self):
        task = SalesTask.objects.create(
            owner=self.manager, deal=self.deal, title="Звонок", due=timezone.localdate()
        )
        self.client.force_login(self.leader)
        self.post(f"/assign/company/{self.deal.company_id}", {"assignee": self.other.id})
        self.deal.refresh_from_db()
        task.refresh_from_db()
        self.assertEqual(self.deal.owner_id, self.other.id)
        self.assertEqual(task.owner_id, self.other.id)
        self.client.force_login(self.manager)
        self.assertEqual(self.client.get(f"/deals/{self.deal.id}").status_code, 403)
        self.post(f"/assign/company/{self.company.id}", {"assignee": self.manager.id}, 403)

    def test_lead_conversion_rejection_deletion(self):
        self.post(
            "/leads/new",
            {
                "title": "Кофейня",
                "company_name": "Заказчик",
                "contact": "Иван",
                "source": "Телефон",
                "phone": "123",
                "note": "Мебель",
            },
        )
        lead = Lead.objects.get(title="Кофейня")
        self.post(
            f"/leads/{lead.id}/edit",
            {
                "title": "Кофейня 2",
                "company_name": "Заказчик",
                "contact": "Иван",
                "source": "Сайт",
                "phone": "123",
            },
        )
        before = Deal.objects.count()
        for _ in range(2):
            self.post(f"/leads/{lead.id}/convert")
        self.assertEqual(Deal.objects.count(), before + 1)
        lead.refresh_from_db()
        self.assertEqual(lead.status, "converted")
        self.post(f"/leads/{lead.id}/delete", status=409)
        other = Lead.objects.create(
            owner=self.manager, title="Отказ", company_name="К", contact="И"
        )
        self.post(f"/leads/{other.id}/reject")
        self.post(f"/leads/{other.id}/convert", status=409)
        fresh = Lead.objects.create(
            owner=self.manager, title="Дубль", company_name="К", contact="И"
        )
        self.post(f"/leads/{fresh.id}/delete")
        self.assertFalse(Lead.objects.filter(pk=fresh.id).exists())
        self.client.force_login(self.other)
        self.post(f"/leads/{lead.id}/convert", status=403)

    def test_tasks_calendar_and_scoping(self):
        self.post(
            "/tasks/new",
            {
                "deal": self.deal.id,
                "title": "Запланировать замер",
                "due": timezone.localdate().isoformat(),
            },
        )
        task = SalesTask.objects.get(title="Запланировать замер")
        edit = self.client.get(f"/tasks/{task.id}/edit")
        self.assertContains(edit, f'<option value="{self.deal.id}" selected>')
        self.assertContains(self.client.get("/workspace"), "Запланировать замер")
        self.assertContains(self.client.get("/tasks"), "Запланировать замер")
        self.post(
            f"/tasks/{task.id}/edit",
            {
                "deal": self.deal.id,
                "title": "Уточнить замер",
                "due": timezone.localdate().isoformat(),
            },
        )
        self.client.force_login(self.other)
        self.post(f"/tasks/{task.id}/complete", status=403)
        self.client.force_login(self.manager)
        self.post(f"/tasks/{task.id}/complete")
        self.assertContains(self.client.get("/tasks?state=done"), "Уточнить замер")
        self.post(f"/tasks/{task.id}/delete")
        self.assertFalse(SalesTask.objects.filter(pk=task.id).exists())
        self.assertEqual(self.client.get("/tasks?month=broken").status_code, 422)

    def test_policy_applies_only_to_new_snapshots(self):
        self.client.force_login(self.admin)
        old_project = Project.objects.first()
        old_deposit = old_project.deposit_percent
        self.post("/settings", {"discount_limit": 20, "deposit_percent": 50})
        proposal = services.create_proposal(
            self.manager,
            self.deal.id,
            {"base_version": 0, "discount": 15, "lines": [("Стол", 1, 10000)]},
        )
        self.assertEqual(proposal.status, "approved")
        new = services.win(
            self.manager,
            self.deal.id,
            {
                "proposal_id": proposal.id,
                "coordinator_id": self.coordinator.id,
                "deadline": timezone.localdate(),
                "confirmed": "yes",
            },
        )
        self.assertEqual(new.deposit_percent, 50)
        old_project.refresh_from_db()
        self.assertEqual(old_project.deposit_percent, old_deposit)
        self.post("/settings", {"discount_limit": 90, "deposit_percent": 0}, 422)
        self.client.force_login(self.manager)
        self.assertEqual(self.client.get("/settings").status_code, 403)

    def test_refunds_cancel_and_archive(self):
        self.client.force_login(self.leader)
        project = Project.objects.exclude(stage="done").filter(payments__isnull=False).first()
        payment = project.payments.first()
        before = services.paid_amount(project)
        data = {"amount": "1.00", "reference": "REF-TEST", "reason": "Возврат части оплаты"}
        for _ in range(2):
            self.post(f"/projects/{project.id}/refund/{payment.id}", data)
        self.assertEqual(Refund.objects.filter(reference="REF-TEST").count(), 1)
        self.assertEqual(services.paid_amount(project), before - 100)
        self.post(
            f"/projects/{project.id}/refund/{payment.id}",
            {**data, "reference": "TOO-MUCH", "amount": str(payment.amount / 100)},
            422,
        )
        self.post(f"/projects/{project.id}/cancel", {"reason": "Отмена заказчиком"})
        self.post(f"/projects/{project.id}/stage", {"expected": project.stage}, 409)
        self.post(f"/projects/{project.id}/payments", {"amount": "1.00", "reference": "LATE"}, 409)
        self.post(f"/archive/project/{project.id}")
        project.refresh_from_db()
        self.assertTrue(project.archived)
        self.post(f"/archive/project/{project.id}")
        project.refresh_from_db()
        self.assertFalse(project.archived)
        self.post(f"/archive/deal/{self.deal.id}", status=409)

    def test_offer_versions_and_current_discount_rule_on_deal_card(self):
        self.client.force_login(self.admin)
        self.post("/settings", {"discount_limit": 20, "deposit_percent": 30})
        self.client.force_login(self.manager)
        terms = {"base_version": 0, "discount": 15, "lines": [("Стол", 1, 100000)]}
        first = services.create_proposal(self.manager, self.deal.id, terms)
        latest = services.create_proposal(self.manager, self.deal.id, {**terms, "base_version": 1})
        self.post(
            f"/deals/{self.deal.id}/edit", {"title": self.deal.title, "note": "Сборка в офисе"}
        )
        card = self.client.get(f"/deals/{self.deal.id}")
        self.assertContains(card, "Скидка выше 20%")
        self.assertContains(card, "Сборка в офисе")
        for proposal in (first, latest):
            self.assertContains(card, f'href="/deals/{self.deal.id}/print/{proposal.id}"')
        acceptance = {
            "proposal_id": latest.id,
            "confirmed": "yes",
            "deadline": timezone.localdate(),
            "coordinator_id": self.coordinator.id,
        }
        self.post(f"/deals/{self.deal.id}/win", acceptance)
        self.post(f"/deals/{self.deal.id}/win", {**acceptance, "proposal_id": first.id}, 409)
        self.assertEqual(self.deal.project.proposal_id, latest.id)

    def test_cancelled_project_leaves_coordinator_work_queue(self):
        project = Project.objects.filter(coordinator=self.coordinator).exclude(stage="done").first()
        task = project.tasks.create(title="Проверить сборку перед отгрузкой", due="2000-01-01")
        self.client.force_login(self.coordinator)
        self.assertContains(self.client.get("/workspace"), task.title)
        self.client.force_login(self.leader)
        self.post(f"/projects/{project.id}/cancel", {"reason": "Отмена заказа клиентом"})
        self.client.force_login(self.coordinator)
        card = self.client.get(f"/projects/{project.id}")
        self.assertContains(card, task.title)
        self.assertNotContains(card, f'action="/projects/{project.id}/tasks/{task.id}"')
        self.assertNotContains(self.client.get("/workspace"), task.title)

    def test_archived_company_cannot_be_selected_for_new_deal(self):
        company = Company.objects.create(
            name="Архивная компания", contact="Ирина", owner=self.manager
        )
        for _ in range(2):
            self.post(f"/archive/company/{company.id}", {"archived": "1"})
        self.assertNotContains(self.client.get("/deals/new"), company.name)
        self.post("/deals/new", {"company_id": company.id, "title": "Поставка"}, 409)
        for _ in range(2):
            self.post(f"/archive/company/{company.id}", {"archived": "0"})
        self.assertContains(self.client.get("/deals/new"), company.name)

    def test_analytics_print_and_audit(self):
        self.assertEqual(self.client.get("/analytics").status_code, 403)
        self.client.force_login(self.leader)
        self.assertEqual(self.client.get("/analytics").status_code, 200)
        invalid_period = self.client.get("/analytics?start=2026-12-31&end=2026-01-01")
        self.assertContains(invalid_period, 'method="get" action="/analytics"', status_code=422)
        self.assertContains(invalid_period, "Начало периода", status_code=422)
        csv = self.client.get("/analytics?format=csv")
        self.assertIn("text/csv", csv["Content-Type"])
        proposal = Proposal.objects.first()
        self.assertContains(
            self.client.get(f"/deals/{proposal.deal_id}/print/{proposal.id}"),
            "Коммерческое предложение",
        )
        self.client.force_login(self.coordinator)
        self.assertEqual(
            self.client.get(f"/deals/{proposal.deal_id}/print/{proposal.id}").status_code, 403
        )
        self.assertEqual(self.client.get("/audit").status_code, 403)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get("/audit").status_code, 200)

    def test_api_crud_and_csrf(self):
        secure = Client(enforce_csrf_checks=True)
        secure.force_login(self.manager)
        token = secure.get("/api/session").json()["csrf_token"]
        data = {
            "name": "API Company",
            "contact": "API Person",
            "email": "a@example.test",
            "phone": "123",
            "note": "API",
        }
        self.assertEqual(
            secure.post(
                "/api/companies", json.dumps(data), content_type="application/json"
            ).status_code,
            403,
        )
        response = secure.post(
            "/api/companies",
            json.dumps(data),
            content_type="application/json",
            HTTP_X_CSRF_TOKEN=token,
        )
        self.assertEqual(response.status_code, 201)
        pk = response.json()["id"]
        response = secure.put(
            f"/api/companies/{pk}",
            json.dumps({**data, "name": "API Updated"}),
            content_type="application/json",
            HTTP_X_CSRF_TOKEN=token,
        )
        self.assertEqual(response.json()["name"], "API Updated")
        self.assertEqual(
            secure.delete(f"/api/companies/{pk}", HTTP_X_CSRF_TOKEN=token).status_code, 204
        )
        self.assertEqual(
            secure.delete(f"/api/companies/{self.company.id}", HTTP_X_CSRF_TOKEN=token).status_code,
            409,
        )
        for url in ["/api/leads", "/api/tasks", "/api/companies"]:
            self.assertEqual(secure.get(url).status_code, 200)

    def test_inline_errors_and_pagination(self):
        response = self.post(
            "/companies/new",
            {"name": "", "contact": "Person", "email": "invalid"},
            422,
            HTTP_X_REQUESTED_WITH="fetch",
        )
        self.assertIn("name", response.json()["fields"])
        self.assertIn("email", response.json()["fields"])
        for i in range(25):
            Company.objects.create(name=f"Page {i}", contact="Contact", owner=self.manager)
        response = self.client.get("/companies?p=2")
        self.assertContains(response, "Страница 2")
        self.assertContains(self.client.get("/companies?q=Page&p=2"), "q=Page")
        self.assertEqual(self.client.get("/deals?p=garbage").status_code, 200)

    def test_password_change_keeps_current_session(self):
        self.post(
            "/password",
            {
                "old_password": "bad",
                "new_password1": "NewPassword2026!",
                "new_password2": "NewPassword2026!",
            },
            422,
        )
        self.post(
            "/password",
            {
                "old_password": "DemoManager2026!",
                "new_password1": "NewPassword2026!",
                "new_password2": "NewPassword2026!",
            },
        )
        self.manager.refresh_from_db()
        self.assertTrue(self.manager.check_password("NewPassword2026!"))
        self.assertEqual(self.client.get("/workspace").status_code, 200)


class ProductConcurrencyTests(TransactionTestCase):
    def test_concurrent_lead_conversion(self):
        user = User.objects.create_user(
            username="test", email="test@example.test", role="manager", name="Test"
        )
        lead = Lead.objects.create(owner=user, title="Lead", company_name="Company", contact="Name")
        barrier = Barrier(2)

        def run(_):
            close_old_connections()
            try:
                actor = User.objects.get(pk=user.id)
                barrier.wait(timeout=10)
                return product_services.convert_lead(actor, lead.id).id
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(run, range(2)))
        self.assertEqual(results[0], results[1])
        self.assertEqual(Deal.objects.count(), 1)
