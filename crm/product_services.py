from django.db import transaction, IntegrityError
from django.db.models import Sum
from .models import Company, Lead, AuditLog, Refund
from .services import allow, get_record, get_project, event, BusinessError, create_deal
from .constants import PRIVILEGED


def audit(user, action, obj, detail=""):
    AuditLog.objects.create(
        actor=user, action=action, object_type=obj._meta.model_name, object_id=obj.pk, detail=detail
    )


def company_access(user, pk, lock=False):
    allow(user, {"manager", *PRIVILEGED})
    obj = get_record(Company.objects.select_for_update() if lock else Company.objects, pk=pk)
    if user.role == "manager" and obj.owner_id != user.id:
        raise BusinessError(403, "Компания закреплена за другим менеджером")
    return obj


@transaction.atomic
def convert_lead(user, pk):
    allow(user, {"manager", *PRIVILEGED})
    lead = get_record(Lead.objects.select_for_update(), pk=pk)
    if user.role == "manager" and lead.owner_id != user.id:
        raise BusinessError(403, "Чужое обращение")
    if lead.status == "converted":
        return lead.deal
    if lead.status != "new":
        raise BusinessError(409, "Обращение уже отклонено")
    deal = create_deal(
        lead.owner,
        {
            "company_id": 0,
            "company_name": lead.company_name,
            "contact": lead.contact,
            "phone": lead.phone,
            "title": lead.title,
        },
    )
    lead.deal = deal
    lead.status = "converted"
    lead.save(update_fields=["deal", "status"])
    audit(user, "Обращение переведено в сделку", lead)
    return deal


@transaction.atomic
def assign(user, kind, pk, assignee):
    allow(user, PRIVILEGED)
    if not assignee.is_active:
        raise BusinessError(422, "Сотрудник заблокирован")
    if kind == "company":
        obj = company_access(user, pk, lock=True)
        if assignee.role != "manager":
            raise BusinessError(422, "Выберите менеджера")
        obj.owner = assignee
        obj.save(update_fields=["owner"])
        # Company and its sales history are transferred together to avoid orphaned access.
        for deal in obj.deal_set.select_for_update().order_by("pk"):
            deal.owner = assignee
            deal.save(update_fields=["owner"])
            deal.sales_tasks.update(owner=assignee)
            event(deal.id, user, "Ответственный изменён: " + assignee.name)
    elif kind == "project":
        obj = get_project(user, pk, lock=True)
        if assignee.role != "coordinator":
            raise BusinessError(422, "Выберите координатора")
        obj.coordinator = assignee
        obj.save(update_fields=["coordinator"])
        event(obj.deal_id, user, "Координатор изменён: " + assignee.name)
    else:
        raise BusinessError(404, "Объект не найден")
    audit(user, "Смена ответственного", obj, assignee.name)


@transaction.atomic
def refund(user, project_id, payment_id, data):
    allow(user, PRIVILEGED)
    project = get_project(user, project_id, lock=True)
    payment = get_record(project.payments, pk=payment_id)
    previous = Refund.objects.filter(reference=data["reference"]).first()
    if previous:
        if previous.payment_id == payment.id and previous.amount == data["amount"]:
            return previous
        raise BusinessError(409, "Документ возврата уже существует")
    refunded = payment.refunds.aggregate(n=Sum("amount"))["n"] or 0
    if data["amount"] > payment.amount - refunded:
        raise BusinessError(422, "Возврат превышает сумму платежа")
    try:
        with transaction.atomic():
            result = Refund.objects.create(payment=payment, author=user, **data)
    except IntegrityError:
        raise BusinessError(409, "Документ возврата уже существует")
    event(project.deal_id, user, f"Возврат {data['amount'] / 100:.2f} ₽. {data['reason']}")
    audit(user, "Возврат оплаты", result, data["reason"])
    return result


@transaction.atomic
def cancel_project(user, pk, reason):
    allow(user, PRIVILEGED)
    project = get_project(user, pk, lock=True)
    if project.cancelled:
        return
    if project.stage == "done":
        raise BusinessError(409, "Завершённый проект нельзя отменить")
    project.cancelled = True
    project.cancellation_reason = reason
    project.save(update_fields=["cancelled", "cancellation_reason"])
    event(project.deal_id, user, "Проект отменён: " + reason)
    audit(user, "Отмена проекта", project, reason)
