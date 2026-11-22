import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from io import StringIO
from threading import Barrier
from django.core.management import call_command
from django.db import close_old_connections, connections
from django.test import Client as HttpClient, TestCase, TransactionTestCase
from django.utils import timezone
from crm import services
from crm.models import User, Company, Deal, Proposal, Project, ProjectTask, Payment, Event, Ticket


class WorkflowTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo", stdout=StringIO())

    def setUp(self):
        self.clients = {}
        for role in ("manager", "leader", "coordinator", "admin"):
            client = HttpClient(enforce_csrf_checks=True)
            self.clients[role] = client
            self.post(
                role,
                "/login",
                {"email": role + "@example.test", "password": "Demo" + role.capitalize() + "2026!"},
                source="/login",
            )
        self.coordinator = User.objects.get(email="coordinator@example.test").id

    def token(self, role, source="/workspace"):
        response = self.clients[role].get(source)
        self.assertEqual(response.status_code, 200, response.content[:500])
        return re.search(r'name="csrfmiddlewaretoken"\s+value="([^"]+)', response.content.decode())[
            1
        ]

    def post(self, role, url, values, status=303, source="/workspace"):
        response = self.clients[role].post(
            url, {**values, "csrfmiddlewaretoken": self.token(role, source)}
        )
        self.assertEqual(response.status_code, status, response.content.decode()[:1600])
        return response

    def new_deal(self):
        response = self.post(
            "manager",
            "/deals/new",
            {"title": "Офис", "company_name": "Новая компания", "contact": "Иван", "phone": "123"},
        )
        return int(response["Location"].split("?")[0].split("/")[-1])

    def proposal(self, deal, base=0, discount=12):
        self.post(
            "manager",
            f"/deals/{deal}/proposals",
            {
                "item_name": ["Стол", "Стул"],
                "quantity": [2, 4],
                "price": ["10000.50", "2500"],
                "discount": discount,
                "base_version": base,
            },
        )
        return Proposal.objects.filter(deal_id=deal).latest("version")

    def win(self, deal, proposal):
        response = self.post(
            "manager",
            f"/deals/{deal}/win",
            {
                "proposal_id": proposal,
                "coordinator_id": self.coordinator,
                "deadline": (timezone.localdate() + timedelta(days=10)).isoformat(),
                "confirmed": "yes",
            },
        )
        return int(response["Location"].split("?")[0].split("/")[-1])

    def test_full_workflow_and_retries(self):
        deal = self.new_deal()
        original = self.proposal(deal)
        self.assertEqual(original.total, 2640088)
        self.post(
            "leader",
            f"/deals/{deal}/review",
            {"proposal_id": original.id, "decision": "returned", "comment": "Уточнить состав"},
        )
        replacement = self.proposal(deal, base=1, discount=10)
        self.post(
            "leader",
            f"/deals/{deal}/review",
            {"proposal_id": original.id, "decision": "approved"},
            409,
        )
        project = self.win(deal, replacement.id)
        self.assertEqual(self.win(deal, replacement.id), project)
        self.post("coordinator", f"/projects/{project}/stage", {"expected": "preparation"}, 409)
        self.post(
            "manager",
            f"/projects/{project}/payments",
            {"amount": "10000", "reference": "INV-TEST"},
            403,
        )
        for _ in range(2):
            self.post(
                "leader",
                f"/projects/{project}/payments",
                {"amount": "10000", "reference": "INV-TEST"},
            )
        self.assertEqual(Project.objects.filter(deal_id=deal).count(), 1)
        self.assertEqual(Payment.objects.filter(project_id=project).count(), 1)
        original.refresh_from_db()
        self.assertEqual(original.status, "returned")
        for stage in ("preparation", "design", "production"):
            self.post("coordinator", f"/projects/{project}/stage", {"expected": stage})
        self.post("coordinator", f"/projects/{project}/stage", {"expected": "installation"}, 409)
        for task in ProjectTask.objects.filter(project_id=project):
            self.post("coordinator", f"/projects/{project}/tasks/{task.id}", {})
        self.post("coordinator", f"/projects/{project}/stage", {"expected": "installation"})
        self.post(
            "coordinator",
            f"/projects/{project}/tasks",
            {"title": "Поздняя задача", "due": timezone.localdate().isoformat()},
            409,
        )
        self.assertEqual(Project.objects.get(pk=project).stage, "done")

    def test_scoped_pages_apis_and_mutations(self):
        other = User.objects.get(email="sales@example.test")
        deal = Deal.objects.filter(owner=other).first()
        manager = self.clients["manager"]
        self.assertEqual(manager.get(f"/deals/{deal.id}").status_code, 403)
        self.assertNotIn(deal.id, [r["id"] for r in manager.get("/api/deals").json()])
        self.post("manager", f"/deals/{deal.id}/comment", {"message": "Чужая сделка"}, 403)
        self.assertEqual(self.clients["coordinator"].get("/api/deals").status_code, 403)
        other_project = Project.objects.exclude(coordinator_id=self.coordinator).first()
        self.assertEqual(
            self.clients["coordinator"].get(f"/projects/{other_project.id}").status_code, 403
        )
        self.post(
            "coordinator",
            f"/projects/{other_project.id}/tasks",
            {"title": "Чужая задача", "due": "2027-01-01"},
            403,
        )
        self.assertEqual(manager.post("/deals/new", {"title": "No CSRF"}).status_code, 403)
        token = self.token("manager")
        self.assertEqual(
            manager.post(
                "/deals/new", {"csrfmiddlewaretoken": token}, HTTP_ORIGIN="https://evil.example"
            ).status_code,
            403,
        )
        self.assertEqual(HttpClient().get("/api/deals").status_code, 401)
        self.assertEqual(HttpClient().get("/workspace")["Location"], "/login")

    def test_duplicate_proposal_and_validation(self):
        deal = self.new_deal()
        self.proposal(deal)
        values = {
            "item_name": "Стол",
            "quantity": "1",
            "price": "12.00",
            "discount": "0",
            "base_version": "0",
        }
        self.post("manager", f"/deals/{deal}/proposals", values, 409)
        for price in ("NaN", "1.001", "-2", "Infinity", "100000001"):
            self.post("manager", f"/deals/{deal}/proposals", {**values, "price": price}, 422)
        self.assertEqual(Proposal.objects.filter(deal_id=deal).count(), 1)

    def test_payment_limits_and_reference_conflict(self):
        deal = self.new_deal()
        proposal = self.proposal(deal, discount=0)
        project = self.win(deal, proposal.id)
        self.post(
            "leader",
            f"/projects/{project}/payments",
            {"amount": "30001.01", "reference": "OVER"},
            422,
        )
        self.post(
            "leader", f"/projects/{project}/payments", {"amount": "10000", "reference": "ONE"}
        )
        self.post(
            "leader", f"/projects/{project}/payments", {"amount": "10001", "reference": "ONE"}, 409
        )
        self.assertEqual(Payment.objects.filter(project_id=project).count(), 1)

    def test_review_approval_and_client_confirmation(self):
        deal = self.new_deal()
        proposal = self.proposal(deal)
        data = {
            "proposal_id": proposal.id,
            "coordinator_id": self.coordinator,
            "deadline": "2027-12-01",
            "confirmed": "yes",
        }
        self.post("manager", f"/deals/{deal}/win", data, 409)
        self.post(
            "manager",
            f"/deals/{deal}/review",
            {"proposal_id": proposal.id, "decision": "approved"},
            403,
        )
        self.post(
            "leader",
            f"/deals/{deal}/review",
            {"proposal_id": proposal.id, "decision": "returned"},
            422,
        )
        self.post(
            "leader", f"/deals/{deal}/review", {"proposal_id": proposal.id, "decision": "approved"}
        )
        self.post("manager", f"/deals/{deal}/win", {**data, "deadline": "2000-01-01"}, 422)
        self.post(
            "manager",
            f"/deals/{deal}/win",
            {**data, "coordinator_id": User.objects.get(role="leader").id},
            422,
        )
        self.win(deal, proposal.id)

    def test_staff_access_password_upgrade_and_login(self):
        user = User.objects.get(email="manager@example.test")
        self.assertTrue(user.password.startswith("pbkdf2_sha256$"))
        self.post("admin", f"/staff/{user.id}", {"role": "coordinator", "active": "1"})
        self.assertContains(self.clients["manager"].get("/workspace"), "Проекты под контролем")
        self.post("admin", f"/staff/{user.id}", {"role": "coordinator", "active": "0"})
        self.assertEqual(self.clients["manager"].get("/workspace")["Location"], "/login")
        self.assertEqual(self.clients["manager"].get("/api/projects").status_code, 401)
        self.post(
            "admin",
            "/staff",
            {
                "name": "Новый",
                "email": "new@example.test",
                "password": "LongPassword2026!",
                "role": "manager",
            },
        )
        self.assertTrue(
            User.objects.get(email="new@example.test").check_password("LongPassword2026!")
        )
        self.post(
            "admin",
            "/staff",
            {
                "name": "Дубль",
                "email": "NEW@example.test",
                "password": "LongPassword2026!",
                "role": "manager",
            },
            409,
        )
        long_email = "a" * 64 + "@" + "b" * 63 + "." + "c" * 63 + ".com"
        self.post(
            "admin",
            "/staff",
            {
                "name": "Long email",
                "email": long_email,
                "password": "LongPassword2026!",
                "role": "manager",
            },
        )
        self.assertTrue(User.objects.get(email=long_email).check_password("LongPassword2026!"))
        admin = User.objects.get(email="admin@example.test")
        self.post("admin", f"/staff/{admin.id}", {"role": "manager", "active": "0"}, 403)

    def test_demo_repeatability_and_pages(self):
        counts = {
            m: m.objects.count()
            for m in (Company, Deal, Proposal, Project, ProjectTask, Payment, Event)
        }
        self.assertEqual(counts[Deal], 40)
        self.assertEqual(counts[Company], 22)
        Deal.objects.filter(pk=1).update(title="Сохранить моё изменение")
        call_command("seed_demo", stdout=StringIO())
        self.assertEqual(Deal.objects.get(pk=1).title, "Сохранить моё изменение")
        self.assertEqual(counts, {m: m.objects.count() for m in counts})
        titles = {
            "manager": "Мой рабочий день",
            "leader": "Решения на сегодня",
            "coordinator": "Проекты под контролем",
        }
        for role, title in titles.items():
            self.assertContains(self.clients[role].get("/workspace"), title)
        for url in (
            "/deals",
            "/deals/new",
            "/deals/1",
            "/companies",
            "/projects",
            "/projects/1",
            "/staff",
            "/docs",
            "/openapi.json",
            "/client/1",
            "/ticket/1",
        ):
            self.assertEqual(self.clients["admin"].get(url).status_code, 200, url)
        self.assertEqual(Ticket.objects.count(), 3)
        # Every imported card must render, including date fields and historic proposal versions.
        for deal in Deal.objects.all():
            self.assertEqual(self.clients["admin"].get(f"/deals/{deal.id}").status_code, 200)
        for project in Project.objects.all():
            self.assertEqual(self.clients["admin"].get(f"/projects/{project.id}").status_code, 200)

    def test_legacy_api_and_csrf_header(self):
        client = self.clients["admin"]
        token = client.get("/api/session").json()["csrf_token"]
        values = {
            "title": "Архив",
            "description": "",
            "client_id": 1,
            "assignee_id": self.coordinator,
            "status": "new",
        }
        self.assertEqual(
            client.post(
                "/api/tickets", json.dumps(values), content_type="application/json"
            ).status_code,
            403,
        )
        result = client.post(
            "/api/tickets",
            json.dumps(values),
            content_type="application/json",
            HTTP_X_CSRF_TOKEN=token,
        )
        self.assertEqual(result.status_code, 201)
        ticket = result.json()["id"]
        self.assertEqual(
            client.put(
                f"/api/tickets/{ticket}",
                json.dumps({**values, "status": "done"}),
                content_type="application/json",
                HTTP_X_CSRF_TOKEN=token,
            ).status_code,
            200,
        )
        self.assertEqual(
            client.delete(f"/api/tickets/{ticket}", HTTP_X_CSRF_TOKEN=token).status_code, 204
        )
        self.assertEqual(self.clients["manager"].get("/api/tickets").status_code, 403)

    def test_lost_comment_and_completed_task_idempotency(self):
        deal = self.new_deal()
        self.post("manager", f"/deals/{deal}/comment", {"message": "<script>alert(1)</script>"})
        response = self.clients["manager"].get(f"/deals/{deal}")
        self.assertContains(response, "&lt;script&gt;")
        self.post("manager", f"/deals/{deal}/lost", {"reason": "Отказ клиента"})
        self.post("manager", f"/deals/{deal}/lost", {"reason": "Повторный отказ"}, 409)
        project = (
            Project.objects.filter(coordinator_id=self.coordinator).exclude(stage="done").first()
        )
        self.post(
            "coordinator",
            f"/projects/{project.id}/tasks",
            {"title": "Новая задача", "due": timezone.localdate().isoformat()},
        )
        task = project.tasks.latest("id")
        before = Event.objects.count()
        for _ in range(2):
            self.post("coordinator", f"/projects/{project.id}/tasks/{task.id}", {})
        self.assertEqual(Event.objects.count(), before + 1)


class ConcurrencyTests(TransactionTestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="leader@test.local", email="leader@test.local", role="leader", name="Leader"
        )
        self.coordinator = User.objects.create_user(
            username="coord@test.local", email="coord@test.local", role="coordinator", name="Coord"
        )
        company = Company.objects.create(name="Company", contact="Person", owner=self.user)
        self.deal = Deal.objects.create(company=company, owner=self.user, title="Concurrent")

    def race(self, operation):
        barrier = Barrier(2)

        def worker(index):
            close_old_connections()
            try:
                user = User.objects.get(pk=self.user.id)
                barrier.wait(timeout=10)
                operation(user, index)
                return 200
            except services.BusinessError as exc:
                return exc.status
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            return list(pool.map(worker, range(2)))

    def test_concurrent_proposal_versions(self):
        statuses = self.race(
            lambda user, index: services.create_proposal(
                user,
                self.deal.id,
                {"base_version": 0, "discount": 0, "lines": [("Стол", 1, 10000)]},
            )
        )
        self.assertCountEqual(statuses, [200, 409])
        self.assertEqual(self.deal.proposals.count(), 1)

    def test_concurrent_payments_cannot_overpay(self):
        proposal = Proposal.objects.create(
            deal=self.deal, version=1, total=10000, discount=0, status="approved"
        )
        project = Project.objects.create(
            deal=self.deal,
            proposal=proposal,
            coordinator=self.coordinator,
            deadline=timezone.localdate(),
        )
        statuses = self.race(
            lambda user, index: services.payment(
                user, project.id, {"amount": 7000, "reference": f"RACE-{index}"}
            )
        )
        self.assertCountEqual(statuses, [200, 422])
        self.assertEqual(services.paid_amount(project), 7000)

    def test_concurrent_wins_create_one_project(self):
        proposal = Proposal.objects.create(
            deal=self.deal, version=1, total=10000, discount=0, status="approved"
        )
        data = {
            "proposal_id": proposal.id,
            "coordinator_id": self.coordinator.id,
            "deadline": timezone.localdate(),
            "confirmed": "yes",
        }
        self.assertEqual(
            self.race(lambda user, index: services.win(user, self.deal.id, data)), [200, 200]
        )
        self.assertEqual(Project.objects.filter(deal=self.deal).count(), 1)
        self.assertEqual(ProjectTask.objects.count(), 3)
