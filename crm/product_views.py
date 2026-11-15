import calendar
import csv
from datetime import date
from django.db import transaction
from django.db.models import Sum, Count, Q
from django.core.paginator import Paginator
from django.http import JsonResponse, HttpResponse
from django.utils import timezone
from .views import endpoint, page, redirect
from . import product_forms as forms, product_services as service
from .services import get_record, get_deal, get_project, BusinessError, allow
from .models import Company, Deal, SalesTask, Lead, Project, Payment, Refund, AppSetting, AuditLog
from .constants import PRIVILEGED, STAGES
from .policy import policy

SALES = {"manager", *PRIVILEGED}


def editor(request, form, title, back, save, hint=""):
    if request.method == "POST" and form.is_valid():
        result = save(form)
        return redirect(result or back, saved=True)
    status = 422 if form.is_bound else 200
    if status == 422 and request.headers.get("X-Requested-With") == "fetch":
        return JsonResponse(
            {"detail": "Проверьте поля формы", "fields": dict(form.errors)}, status=422
        )
    return page(
        request, "product/form.html", form=form, title=title, back=back, hint=hint, status=status
    )


def paginate(request, rows):
    return Paginator(rows, 20).get_page(request.GET.get("p"))


@endpoint(("GET", "POST"), roles=SALES)
def company_edit(request, company_id=None):
    obj = service.company_access(request.user, company_id) if company_id else None
    form = forms.CompanyForm(request.POST if request.method == "POST" else None, instance=obj)

    def save(form):
        with transaction.atomic():
            record = (
                service.company_access(request.user, obj.id, lock=True)
                if obj
                else Company(owner=request.user)
            )
            for key, value in form.cleaned_data.items():
                setattr(record, key, value)
            record.save()
            service.audit(
                request.user, "Изменение компании" if obj else "Создание компании", record
            )
        return f"/companies/{record.id}"

    return editor(request, form, "Карточка компании", "/companies", save)


@endpoint(roles=SALES)
def company(request, company_id):
    obj = service.company_access(request.user, company_id)
    deals = obj.deal_set.select_related("owner").order_by("-id")
    if request.user.role == "manager":
        deals = deals.filter(owner=request.user)
    return page(
        request,
        "product/company.html",
        company=obj,
        contacts=obj.contacts.order_by("name"),
        company_deals=deals,
    )


@endpoint(("GET", "POST"), roles=SALES)
def contact_edit(request, company_id, contact_id=None):
    company = service.company_access(request.user, company_id)
    obj = get_record(company.contacts, pk=contact_id) if contact_id else None
    form = forms.ContactForm(request.POST if request.method == "POST" else None, instance=obj)

    def save(form):
        with transaction.atomic():
            service.company_access(request.user, company.id, lock=True)
            if contact_id:
                contact = obj
                if not company.contacts.filter(pk=contact_id).update(**form.cleaned_data):
                    raise BusinessError(404, "Контакт уже удалён")
            else:
                contact = company.contacts.create(**form.cleaned_data)
            service.audit(request.user, "Сохранение контакта", contact)

    return editor(request, form, "Контактное лицо", f"/companies/{company.id}", save)


@endpoint(("POST",), roles=SALES)
def contact_delete(request, company_id, contact_id):
    company = service.company_access(request.user, company_id)
    with transaction.atomic():
        service.company_access(request.user, company.id, lock=True)
        obj = get_record(company.contacts, pk=contact_id)
        service.audit(request.user, "Удаление контакта", obj, obj.name)
        obj.delete()
    return redirect(f"/companies/{company.id}", saved=True)


@endpoint(("GET", "POST"), roles=PRIVILEGED)
def assign(request, kind, pk):
    if kind not in ["company", "project"]:
        raise BusinessError(404, "Объект не найден")
    if kind == "company":
        service.company_access(request.user, pk)
    else:
        get_project(request.user, pk)
    back = f"/companies/{pk}" if kind == "company" else f"/projects/{pk}"
    form = forms.AssignForm(
        request.POST if request.method == "POST" else None,
        role="manager" if kind == "company" else "coordinator",
    )
    return editor(
        request,
        form,
        "Смена ответственного",
        back,
        lambda f: service.assign(request.user, kind, pk, f.cleaned_data["assignee"]),
        "При передаче компании её сделки и задачи продаж переходят новому менеджеру."
        if kind == "company"
        else "",
    )


@endpoint(("POST",), roles=SALES)
def archive(request, kind, pk):
    with transaction.atomic():
        if kind == "company":
            obj = service.company_access(request.user, pk, lock=True)
        elif kind == "deal":
            obj = get_deal(request.user, pk, lock=True)
        elif kind == "project":
            allow(request.user, PRIVILEGED)
            obj = get_project(request.user, pk, lock=True)
        else:
            raise BusinessError(404, "Объект не найден")
        desired = request.POST.get("archived")
        if desired not in (None, "0", "1"):
            raise BusinessError(422, "Некорректное состояние архива")
        archived = not obj.archived if desired is None else desired == "1"
        if archived != obj.archived:
            if archived:
                if kind == "company" and obj.deal_set.exclude(stage__in=["won", "lost"]).exists():
                    raise BusinessError(409, "Сначала закройте активные сделки компании")
                if kind == "deal" and obj.stage not in ["won", "lost"]:
                    raise BusinessError(409, "Сначала закройте сделку")
                if kind == "project" and obj.stage != "done" and not obj.cancelled:
                    raise BusinessError(409, "Сначала завершите или отмените проект")
            obj.archived = archived
            obj.save(update_fields=["archived"])
            service.audit(request.user, "Архив" if archived else "Восстановление", obj)
    return redirect(
        "/companies" if kind == "company" else "/deals" if kind == "deal" else "/projects",
        saved=True,
    )


@endpoint(("GET", "POST"), roles=SALES)
def deal_edit(request, deal_id):
    obj = get_deal(request.user, deal_id)
    if obj.archived or obj.stage in ["won", "lost"]:
        raise BusinessError(409, "Закрытая сделка зафиксирована")
    form = forms.DealEditForm(request.POST if request.method == "POST" else None, instance=obj)

    def save(f):
        with transaction.atomic():
            locked = get_deal(request.user, deal_id, lock=True)
            if locked.stage in ["won", "lost"] or locked.archived:
                raise BusinessError(409, "Сделка уже закрыта")
            locked.title = f.cleaned_data["title"]
            locked.note = f.cleaned_data["note"]
            locked.save(update_fields=["title", "note"])
            service.audit(request.user, "Изменение сделки", locked)

    return editor(request, form, "Изменение сделки", f"/deals/{deal_id}", save)


@endpoint(roles=SALES)
def leads(request):
    rows = Lead.objects.select_related("owner").order_by("-id")
    if request.user.role == "manager":
        rows = rows.filter(owner=request.user)
    if q := request.GET.get("q"):
        rows = rows.filter(Q(title__icontains=q) | Q(company_name__icontains=q))
    if status := request.GET.get("status"):
        rows = rows.filter(status=status)
    return page(request, "product/leads.html", pages=paginate(request, rows))


@endpoint(("GET", "POST"), roles=SALES)
def lead_edit(request, lead_id=None):
    obj = get_record(Lead.objects, pk=lead_id) if lead_id else None
    if obj and request.user.role == "manager" and obj.owner_id != request.user.id:
        raise BusinessError(403, "Чужое обращение")
    if obj and obj.status != "new":
        raise BusinessError(409, "Обращение уже обработано")
    form = forms.LeadForm(request.POST if request.method == "POST" else None, instance=obj)

    def save(f):
        with transaction.atomic():
            if obj:
                current = get_record(Lead.objects.select_for_update(), pk=obj.pk)
                if current.status != "new":
                    raise BusinessError(409, "Обращение уже обработано")
            lead = f.save(commit=False)
            if not obj:
                lead.owner = request.user
            lead.save()
            service.audit(request.user, "Сохранение обращения", lead)

    return editor(request, form, "Обращение клиента", "/leads", save)


@endpoint(("POST",), roles=SALES)
def lead_action(request, lead_id, action):
    if action == "convert":
        obj = service.convert_lead(request.user, lead_id)
        return redirect(f"/deals/{obj.id}", saved=True)
    with transaction.atomic():
        obj = get_record(Lead.objects.select_for_update(), pk=lead_id)
        if request.user.role == "manager" and obj.owner_id != request.user.id:
            raise BusinessError(403, "Чужое обращение")
        if obj.status != "new":
            raise BusinessError(409, "Обращение уже обработано")
        if action == "reject":
            obj.status = "rejected"
            obj.save(update_fields=["status"])
        elif action == "delete":
            service.audit(request.user, "Удаление обращения", obj, obj.title)
            obj.delete()
        else:
            raise BusinessError(404, "Действие не найдено")
    return redirect("/leads", saved=True)


@endpoint(roles=SALES)
def tasks(request):
    rows = SalesTask.objects.select_related("deal", "owner").order_by("due", "id")
    if request.user.role == "manager":
        rows = rows.filter(owner=request.user)
    state = request.GET.get("state", "open")
    rows = rows.filter(completed=(state == "done"))
    if state == "overdue":
        rows = rows.filter(due__lt=timezone.localdate())
    today = timezone.localdate()
    try:
        month = date.fromisoformat(request.GET.get("month", today.strftime("%Y-%m")) + "-01")
    except ValueError:
        raise BusinessError(422, "Неверный месяц")
    month_rows = list(rows.filter(due__year=month.year, due__month=month.month))
    weeks = [
        [(day, [t for t in month_rows if t.due.day == day]) for day in week]
        for week in calendar.monthcalendar(month.year, month.month)
    ]
    return page(
        request,
        "product/tasks.html",
        pages=paginate(request, rows),
        weeks=weeks,
        month=month.strftime("%Y-%m"),
        today=today,
    )


@endpoint(("GET", "POST"), roles=SALES)
def task_edit(request, task_id=None):
    obj = get_record(SalesTask.objects, pk=task_id) if task_id else None
    if obj and request.user.role == "manager" and obj.owner_id != request.user.id:
        raise BusinessError(403, "Чужая задача")
    form = forms.SalesTaskForm(
        request.POST if request.method == "POST" else None,
        instance=obj,
        user=request.user,
        initial={"deal": request.GET.get("deal")} if obj is None else None,
    )

    def save(f):
        with transaction.atomic():
            deal = get_deal(request.user, f.cleaned_data["deal"].id, lock=True)
            if deal.stage in ["won", "lost"] or deal.archived:
                raise BusinessError(409, "Сделка закрыта")
            if obj:
                record = get_record(SalesTask.objects.select_for_update(), pk=task_id)
                if request.user.role == "manager" and record.owner_id != request.user.id:
                    raise BusinessError(403, "Задача передана другому менеджеру")
            else:
                record = SalesTask()
            record.title = f.cleaned_data["title"]
            record.due = f.cleaned_data["due"]
            record.deal = deal
            record.owner = deal.owner
            record.save()
            service.audit(request.user, "Сохранение задачи", record)

    return editor(request, form, "Задача менеджера", "/tasks", save)


@endpoint(("POST",), roles=SALES)
def task_action(request, task_id, action):
    with transaction.atomic():
        obj = get_record(SalesTask.objects.select_for_update(), pk=task_id)
        if request.user.role == "manager" and obj.owner_id != request.user.id:
            raise BusinessError(403, "Чужая задача")
        if action == "complete":
            obj.completed = True
            obj.save(update_fields=["completed"])
        elif action == "delete":
            service.audit(request.user, "Удаление задачи", obj, obj.title)
            obj.delete()
        else:
            raise BusinessError(404, "Действие не найдено")
    return redirect("/tasks", saved=True)


@endpoint(("GET", "POST"), roles={"admin"})
def settings(request):
    form = forms.SettingsForm(request.POST if request.method == "POST" else None, initial=policy())

    def save(f):
        with transaction.atomic():
            for key, value in f.cleaned_data.items():
                obj, _ = AppSetting.objects.update_or_create(
                    key=key, defaults={"value": str(value)}
                )
            # AppSetting has a string PK; audit the acting user's ID.
            service.audit(request.user, "Изменение порогов", request.user, str(f.cleaned_data))

    return editor(
        request,
        form,
        "Правила согласования",
        "/settings",
        save,
        "Порог скидки применяется к новым версиям. Предоплата фиксируется при создании проекта и не меняет существующие проекты.",
    )


@endpoint(roles=PRIVILEGED)
def analytics(request):
    form = forms.PeriodForm(request.GET)
    if not form.is_valid():
        return page(request, "product/analytics.html", form=form, status=422)
    data = form.cleaned_data
    qs = Deal.objects.select_related("owner").all()
    if data["owner"]:
        qs = qs.filter(owner=data["owner"])
    # Cohort report: dates select deals by creation; cashflow is independently selected by payment date.
    if data["start"]:
        qs = qs.filter(created_at__date__gte=data["start"])
    if data["end"]:
        qs = qs.filter(created_at__date__lte=data["end"])
    groups = list(
        qs.values("owner_id", "owner__name")
        .annotate(
            count=Count("id"),
            won=Count("id", filter=Q(stage="won")),
            lost=Count("id", filter=Q(stage="lost")),
        )
        .order_by("owner__name", "owner_id")
    )
    stages = [(label, qs.filter(stage=key).count()) for key, label in STAGES.items()]
    reasons = list(
        qs.filter(stage="lost").values("lost_reason").annotate(count=Count("id")).order_by("-count")
    )
    payments = Payment.objects.all()
    refunds = Refund.objects.all()
    if data["owner"]:
        payments = payments.filter(project__deal__owner=data["owner"])
        refunds = refunds.filter(payment__project__deal__owner=data["owner"])
    for key, lookup in [("start", "gte"), ("end", "lte")]:
        if data[key]:
            payments = payments.filter(**{f"created_at__date__{lookup}": data[key]})
            refunds = refunds.filter(**{f"created_at__date__{lookup}": data[key]})
    received = payments.aggregate(n=Sum("amount"))["n"] or 0
    returned = refunds.aggregate(n=Sum("amount"))["n"] or 0
    projects = Project.objects.filter(cancelled=False)
    if data["owner"]:
        projects = projects.filter(deal__owner=data["owner"])
    project_total = projects.aggregate(total=Sum("proposal__total"))["total"] or 0
    project_payments = Payment.objects.filter(project__in=projects)
    gross_paid = project_payments.aggregate(total=Sum("amount"))["total"] or 0
    refunded = Refund.objects.filter(payment__in=project_payments).aggregate(total=Sum("amount"))
    debt = project_total - gross_paid + (refunded["total"] or 0)
    if request.GET.get("format") == "csv":
        response = HttpResponse(content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = 'attachment; filename="sales.csv"'
        response.write("\ufeff")
        writer = csv.writer(response)
        writer.writerow(["Менеджер", "Сделок", "Выиграно", "Проиграно"])
        for row in groups:
            writer.writerow(
                [
                    ("'" + row["owner__name"])
                    if row["owner__name"].startswith(("=", "+", "-", "@"))
                    else row["owner__name"],
                    row["count"],
                    row["won"],
                    row["lost"],
                ]
            )
        return response
    return page(
        request,
        "product/analytics.html",
        form=form,
        groups=groups,
        stages=stages,
        reasons=reasons,
        received=received,
        returned=returned,
        debt=debt,
        total=qs.count(),
    )


@endpoint(roles=SALES)
def print_proposal(request, deal_id, proposal_id):
    deal = get_deal(request.user, deal_id)
    proposal = get_record(deal.proposals, pk=proposal_id)
    return page(
        request, "product/print.html", deal=deal, proposal=proposal, items=proposal.items.all()
    )


@endpoint(("GET", "POST"), roles=PRIVILEGED)
def refund(request, project_id, payment_id):
    project = get_project(request.user, project_id)
    get_record(project.payments, pk=payment_id)
    form = forms.RefundForm(request.POST if request.method == "POST" else None)

    def save(f):
        service.refund(request.user, project_id, payment_id, f.cleaned_data)

    return editor(request, form, "Возврат оплаты", f"/projects/{project_id}", save)


@endpoint(("GET", "POST"), roles=PRIVILEGED)
def cancel(request, project_id):
    get_project(request.user, project_id)
    form = forms.ReasonForm(request.POST if request.method == "POST" else None)

    def save(f):
        service.cancel_project(request.user, project_id, f.cleaned_data["reason"])

    return editor(
        request,
        form,
        "Отмена проекта",
        f"/projects/{project_id}",
        save,
        "Оплаты сохраняются. При необходимости оформите возврат отдельной операцией.",
    )


@endpoint(roles={"admin"})
def audit(request):
    return page(
        request,
        "product/audit.html",
        pages=paginate(request, AuditLog.objects.select_related("actor").order_by("-id")),
    )


@endpoint(("GET", "POST"), roles=SALES)
def api_companies(request):
    from .legacy_views import json_body
    from .selectors import company_list, record

    if request.method == "GET":
        rows = company_list(request.user)
        if q := request.GET.get("q"):
            rows = rows.filter(name__icontains=q)
        pages = paginate(request, rows)
        return JsonResponse(
            {
                "items": [record(c) for c in pages],
                "total": pages.paginator.count,
                "page": pages.number,
            }
        )
    form = forms.CompanyForm(json_body(request))
    if not form.is_valid():
        return JsonResponse({"detail": "Проверьте поля", "fields": dict(form.errors)}, status=422)
    with transaction.atomic():
        obj = form.save(commit=False)
        obj.owner = request.user
        obj.save()
        service.audit(request.user, "Создание компании через API", obj)
    return JsonResponse(record(obj), status=201)


@endpoint(("GET", "PUT", "DELETE"), roles=SALES)
def api_company(request, company_id):
    from .legacy_views import json_body
    from .selectors import record

    with transaction.atomic():
        obj = service.company_access(request.user, company_id, lock=request.method != "GET")
        if request.method == "DELETE":
            if obj.deal_set.exists():
                raise BusinessError(409, "Компания связана со сделками. Используйте архив.")
            service.audit(request.user, "Удаление пустой компании", obj, obj.name)
            obj.delete()
            return HttpResponse(status=204)
        if request.method == "PUT":
            form = forms.CompanyForm(json_body(request), instance=obj)
            if not form.is_valid():
                return JsonResponse(
                    {"detail": "Проверьте поля", "fields": dict(form.errors)}, status=422
                )
            obj = form.save()
            service.audit(request.user, "Изменение компании через API", obj)
    return JsonResponse({**record(obj), "contacts": [record(c) for c in obj.contacts.all()]})


@endpoint(roles=SALES)
def api_leads(request):
    from .selectors import record

    rows = Lead.objects.order_by("-id")
    if request.user.role == "manager":
        rows = rows.filter(owner=request.user)
    pages = paginate(request, rows)
    return JsonResponse(
        {"items": [record(r) for r in pages], "total": pages.paginator.count, "page": pages.number}
    )


@endpoint(roles=SALES)
def api_tasks(request):
    from .selectors import record

    rows = SalesTask.objects.order_by("due", "id")
    if request.user.role == "manager":
        rows = rows.filter(owner=request.user)
    pages = paginate(request, rows)
    return JsonResponse(
        {"items": [record(r) for r in pages], "total": pages.paginator.count, "page": pages.number}
    )


@endpoint(("GET", "POST"))
def password(request):
    from django.contrib.auth.forms import PasswordChangeForm
    from django.contrib.auth import update_session_auth_hash

    form = PasswordChangeForm(request.user, request.POST if request.method == "POST" else None)

    def save(f):
        user = f.save()
        update_session_auth_hash(request, user)
        service.audit(user, "Смена пароля", user)

    return editor(request, form, "Смена пароля", "/workspace", save)
