"""Business mutations. Lock each aggregate before validating and changing it."""

from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.utils import timezone
from .constants import PRIVILEGED, PROPOSAL_STATUSES, PROJECT_STAGES
from .models import (
    Company,
    Deal,
    Proposal,
    ProposalItem,
    Project,
    ProjectTask,
    Payment,
    Event,
    User,
    Refund,
    StageChange,
)
from .jinja import money
from .policy import policy


class BusinessError(Exception):
    def __init__(self, status, message):
        self.status, self.message = status, message
        super().__init__(message)


def allow(user, roles):
    if user.role not in roles:
        raise BusinessError(403, "Для этого действия требуется другая роль")


def get_record(qs, **lookup):
    record = qs.filter(**lookup).first()
    if record is None:
        raise BusinessError(404, "Запись не найдена")
    return record


def get_deal(user, deal_id, lock=False):
    qs = Deal.objects.select_for_update() if lock else Deal.objects.all()
    deal = get_record(qs, pk=deal_id)
    if user.role not in PRIVILEGED and not (user.role == "manager" and deal.owner_id == user.id):
        raise BusinessError(403, "Эта сделка закреплена за другим сотрудником")
    return deal


def get_project(user, project_id, lock=False):
    qs = Project.objects.select_for_update() if lock else Project.objects.all()
    project = get_record(qs, pk=project_id)
    if not (
        user.role in PRIVILEGED
        or user.role == "coordinator"
        and project.coordinator_id == user.id
        or user.role == "manager"
        and project.deal.owner_id == user.id
    ):
        raise BusinessError(403, "Проект назначен другому сотруднику")
    return project


def event(deal_id, user, message):
    Event.objects.create(deal_id=deal_id, author=user, message=message)


@transaction.atomic
def create_deal(user, data):
    allow(user, {"manager", *PRIVILEGED})
    if data["company_id"]:
        company = get_record(Company.objects.select_for_update(), pk=data["company_id"])
        if company.archived:
            raise BusinessError(409, "Компания находится в архиве")
        if user.role == "manager" and company.owner_id != user.id:
            raise BusinessError(403, "Компания закреплена за другим менеджером")
    else:
        company = Company.objects.create(
            name=data["company_name"], contact=data["contact"], phone=data["phone"], owner=user
        )
    deal = Deal.objects.create(company=company, owner=user, title=data["title"])
    StageChange.objects.create(deal=deal, stage=deal.stage)
    event(deal.id, user, "Создана сделка. Следующее действие — уточнить потребности клиента.")
    return deal


@transaction.atomic
def create_proposal(user, deal_id, data):
    allow(user, {"manager", *PRIVILEGED})
    deal = get_deal(user, deal_id, lock=True)
    if deal.archived or deal.stage in ("won", "lost"):
        raise BusinessError(409, "Предложения закрытой сделки зафиксированы")
    latest = deal.proposals.order_by("-version").first()
    version = latest.version + 1 if latest else 1
    if data["base_version"] != version - 1:
        raise BusinessError(409, "Уже создана новая версия. Обновите страницу перед изменениями")
    discount = data["discount"]
    discount_limit = policy()["discount_limit"]
    total = (sum(qty * price for _, qty, price in data["lines"]) * (100 - discount) + 50) // 100
    if total < 1:
        raise BusinessError(422, "Итоговая сумма должна быть не меньше копейки")
    proposal = Proposal.objects.create(
        deal=deal,
        version=version,
        discount=discount,
        total=total,
        status="pending" if discount > discount_limit else "approved",
    )
    ProposalItem.objects.bulk_create(
        [
            ProposalItem(proposal=proposal, title=name, quantity=qty, price=price)
            for name, qty, price in data["lines"]
        ]
    )
    deal.stage = "proposal" if discount > discount_limit else "negotiation"
    deal.save(update_fields=["stage"])
    StageChange.objects.create(deal=deal, stage=deal.stage)
    event(
        deal.id,
        user,
        f"Создано предложение v{version}. Скидка {discount}%. "
        + (
            "Ожидает решения руководителя."
            if discount > discount_limit
            else "Скидка в пределах полномочий."
        ),
    )
    return proposal


@transaction.atomic
def review(user, deal_id, data):
    allow(user, PRIVILEGED)
    deal = get_deal(user, deal_id, lock=True)
    latest = deal.proposals.order_by("-version").first()
    if (
        not latest
        or latest.id != data["proposal_id"]
        or latest.status != "pending"
        or deal.stage in ("won", "lost")
    ):
        raise BusinessError(409, "Предложение уже обработано или появилась новая версия")
    latest.status, latest.review_note = data["decision"], data["comment"]
    latest.save(update_fields=["status", "review_note"])
    if latest.status == "approved":
        deal.stage = "negotiation"
        deal.save(update_fields=["stage"])
    StageChange.objects.create(deal=deal, stage=deal.stage)
    event(
        deal.id,
        user,
        f"Предложение v{latest.version}: {PROPOSAL_STATUSES[latest.status]}. {latest.review_note}",
    )


@transaction.atomic
def win(user, deal_id, data):
    allow(user, {"manager", *PRIVILEGED})
    deal = get_deal(user, deal_id, lock=True)
    if deal.archived:
        raise BusinessError(409, "Сделка находится в архиве")
    if deal.stage == "won":
        project = deal.project
        if project.proposal_id != data["proposal_id"] or data["confirmed"] != "yes":
            raise BusinessError(409, "Проект уже создан по другому подтверждению")
        return project
    latest = deal.proposals.order_by("-version").first()
    if (
        deal.stage == "lost"
        or not latest
        or latest.id != data["proposal_id"]
        or latest.status != "approved"
        or data["confirmed"] != "yes"
    ):
        raise BusinessError(409, "Нужно подтверждение клиента для актуальной утверждённой версии")
    if data["deadline"] < timezone.localdate():
        raise BusinessError(422, "Выберите срок завершения не раньше сегодняшнего дня")
    coordinator = User.objects.filter(
        pk=data["coordinator_id"], role="coordinator", is_active=True
    ).first()
    if not coordinator:
        raise BusinessError(422, "Выберите действующего координатора")
    deal.closed_at = timezone.now()
    deal.save(update_fields=["closed_at"])
    deal.stage = "won"
    deal.save(update_fields=["stage"])
    StageChange.objects.create(deal=deal, stage=deal.stage)
    project = Project.objects.create(
        deal=deal,
        proposal=latest,
        coordinator=coordinator,
        deadline=data["deadline"],
        deposit_percent=policy()["deposit_percent"],
    )
    ProjectTask.objects.bulk_create(
        [
            ProjectTask(project=project, title=title, due=data["deadline"])
            for title in [
                "Согласовать чертежи и материалы",
                "Проверить изготовление и комплектацию",
                "Завершить монтаж и приёмку",
            ]
        ]
    )
    event(
        deal.id,
        user,
        f"Клиент принял предложение v{latest.version}. Сделка выиграна, создан проект №{project.id}.",
    )
    return project


@transaction.atomic
def lost(user, deal_id, data):
    deal = get_deal(user, deal_id, lock=True)
    if deal.archived or deal.stage in ("won", "lost"):
        raise BusinessError(409, "Сделка уже закрыта")
    deal.lost_reason = data["reason"]
    deal.closed_at = timezone.now()
    deal.save(update_fields=["lost_reason", "closed_at"])
    deal.stage = "lost"
    deal.save(update_fields=["stage"])
    StageChange.objects.create(deal=deal, stage=deal.stage)
    event(deal.id, user, "Сделка проиграна. Причина: " + data["reason"])


@transaction.atomic
def comment(user, deal_id, data):
    deal = get_deal(user, deal_id)
    event(deal.id, user, data["message"])


def paid_amount(project):
    gross = project.payments.aggregate(total=Sum("amount"))["total"] or 0
    refunds = (
        Refund.objects.filter(payment__project=project).aggregate(total=Sum("amount"))["total"] or 0
    )
    return gross - refunds


@transaction.atomic
def advance_project(user, project_id, expected):
    allow(user, {"coordinator", *PRIVILEGED})
    project = get_project(user, project_id, lock=True)
    if project.cancelled or project.archived:
        raise BusinessError(409, "Проект отменён или в архиве")
    if project.stage != expected or expected == "done":
        raise BusinessError(409, "Этап изменился. Обновите страницу")
    if paid_amount(project) * 100 < project.proposal.total * project.deposit_percent:
        raise BusinessError(
            409, f"Для запуска исполнения требуется предоплата {project.deposit_percent}%"
        )
    if expected == "installation" and project.tasks.filter(completed=False).exists():
        raise BusinessError(409, "Сначала выполните все обязательные задачи")
    project.stage = list(PROJECT_STAGES)[list(PROJECT_STAGES).index(expected) + 1]
    project.save(update_fields=["stage"])
    event(project.deal_id, user, "Этап проекта: " + PROJECT_STAGES[project.stage])


@transaction.atomic
def complete_task(user, project_id, task_id):
    allow(user, {"coordinator", *PRIVILEGED})
    project = get_project(user, project_id, lock=True)
    if project.cancelled or project.archived:
        raise BusinessError(409, "Проект отменён или в архиве")
    task = get_record(project.tasks, pk=task_id)
    if not task.completed:
        task.completed = True
        task.save(update_fields=["completed"])
        event(project.deal_id, user, "Выполнена задача: " + task.title)


@transaction.atomic
def add_task(user, project_id, data):
    allow(user, {"coordinator", *PRIVILEGED})
    project = get_project(user, project_id, lock=True)
    if project.cancelled or project.archived or project.stage == "done":
        raise BusinessError(409, "Проект завершён")
    ProjectTask.objects.create(project=project, **data)
    event(project.deal_id, user, "Добавлена задача: " + data["title"])


@transaction.atomic
def payment(user, project_id, data):
    allow(user, PRIVILEGED)
    project = get_project(user, project_id, lock=True)
    if project.cancelled or project.archived:
        raise BusinessError(409, "Проект отменён или в архиве")
    previous = Payment.objects.filter(reference=data["reference"]).first()
    if previous:
        if previous.project_id == project.id and previous.amount == data["amount"]:
            return previous
        raise BusinessError(409, "Этот номер платёжного документа уже зарегистрирован")
    if paid_amount(project) + data["amount"] > project.proposal.total:
        raise BusinessError(422, "Сумма превышает остаток по проекту")
    try:
        # Savepoint also handles the same reference submitted for different projects concurrently.
        with transaction.atomic():
            result = Payment.objects.create(project=project, author=user, **data)
    except IntegrityError:
        raise BusinessError(409, "Этот номер платёжного документа уже зарегистрирован")
    event(
        project.deal_id,
        user,
        f"Зарегистрирован платёж {money(data['amount'])}, документ {data['reference']}.",
    )
    return result
