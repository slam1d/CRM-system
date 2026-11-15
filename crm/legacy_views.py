"""Compatibility for the administrator's original tickets and client cards."""

import json
from django.db import transaction
from django.db.models import Q
from django.http import HttpResponse, JsonResponse
from . import forms, selectors, services
from .models import Client, Ticket, User
from .views import endpoint, page, redirect, clean


def ticket_row(t):
    return {**selectors.record(t), "client_name": t.client.name, "assignee_name": t.assignee.name}


def validated_ticket(data, existing=None):
    form = forms.TicketForm(data)
    if not form.is_valid():
        raise services.BusinessError(422, "Проверьте заполнение полей заявки")
    values = form.cleaned_data
    if not Client.objects.filter(pk=values["client_id"]).exists():
        raise services.BusinessError(422, "Выберите клиента из списка")
    if existing is None or existing.assignee_id != values["assignee_id"]:
        if not User.objects.filter(pk=values["assignee_id"], is_active=True).exists():
            raise services.BusinessError(422, "Выберите действующего сотрудника")
    return values


@endpoint(("GET", "POST"), roles={"admin"})
def client(request, client_id=None):
    obj = services.get_record(Client.objects, pk=client_id) if client_id else None
    if request.method == "POST":
        data = clean(forms.ClientForm, request)
        if obj:
            for key, value in data.items():
                setattr(obj, key, value)
            obj.save()
        else:
            obj = Client.objects.create(**data)
        return redirect(f"/client/{obj.id}", saved=True)
    history = (
        [
            ticket_row(t)
            for t in Ticket.objects.filter(client=obj)
            .select_related("client", "assignee")
            .order_by("-id")
        ]
        if obj
        else []
    )
    return page(request, "client.html", record=obj or {}, client_id=client_id, history=history)


@endpoint(("GET", "POST"), roles={"admin"})
def ticket(request, ticket_id=None):
    obj = services.get_record(Ticket.objects, pk=ticket_id) if ticket_id else None
    if request.method == "POST":
        with transaction.atomic():
            data = validated_ticket(request.POST, obj)
            if obj:
                for key, value in data.items():
                    setattr(obj, key, value)
                obj.save()
            else:
                obj = Ticket.objects.create(**data)
        return redirect(f"/ticket/{obj.id}", saved=True)
    try:
        client_id = int(request.GET.get("client", 0))
    except ValueError:
        raise services.BusinessError(422, "Неверный номер клиента")
    record = obj or {"client_id": client_id, "assignee_id": request.user.id, "status": "new"}
    people = User.objects.filter(
        Q(is_active=True) | Q(pk=obj.assignee_id if obj else request.user.id)
    ).order_by("name")
    return page(
        request,
        "ticket.html",
        ticket=record,
        ticket_id=ticket_id,
        clients=Client.objects.order_by("name"),
        people=people,
    )


@endpoint(("POST",), roles={"admin"})
def delete_ticket(request, ticket_id):
    services.get_record(Ticket.objects, pk=ticket_id).delete()
    return redirect("/workspace", saved=True)


def json_body(request):
    try:
        data = json.loads(request.body)
        if not isinstance(data, dict):
            raise ValueError()
        return data
    except (ValueError, UnicodeDecodeError):
        raise services.BusinessError(422, "Ожидается JSON-объект")


@endpoint(("GET", "POST"), roles={"admin"})
def api_tickets(request):
    if request.method == "POST":
        with transaction.atomic():
            obj = Ticket.objects.create(**validated_ticket(json_body(request)))
        return JsonResponse(ticket_row(obj), status=201)
    try:
        number = int(request.GET.get("p", 1))
        assignee = int(request.GET.get("assignee", 0))
        if not 1 <= number <= 1_000_000 or assignee < 0:
            raise ValueError()
    except ValueError:
        raise services.BusinessError(422, "Неверный номер страницы или сотрудника")
    qs = Ticket.objects.select_related("client", "assignee").order_by("-id")
    if status := request.GET.get("status"):
        if status not in ("new", "progress", "done"):
            raise services.BusinessError(422, "Неверный статус")
        qs = qs.filter(status=status)
    if assignee:
        qs = qs.filter(assignee_id=assignee)
    if q := request.GET.get("q", "").strip():
        condition = Q(title__icontains=q)
        if q.removeprefix("#").isdigit():
            condition |= Q(pk=int(q.removeprefix("#")))
        qs = qs.filter(condition)
    return JsonResponse(
        {
            "items": [ticket_row(t) for t in qs[(number - 1) * 15 : number * 15]],
            "total": qs.count(),
            "page": number,
            "page_size": 15,
        }
    )


@endpoint(("GET", "PUT", "DELETE"), roles={"admin"})
def api_ticket(request, ticket_id):
    with transaction.atomic():
        obj = services.get_record(Ticket.objects, pk=ticket_id)
        if request.method == "DELETE":
            obj.delete()
            return HttpResponse(status=204)
        if request.method == "PUT":
            for key, value in validated_ticket(json_body(request), obj).items():
                setattr(obj, key, value)
            obj.save()
    return JsonResponse(ticket_row(obj))


@endpoint()
def openapi(request):
    from django.conf import settings

    schema = settings.BASE_DIR / "docs/openapi.json"
    return JsonResponse(json.loads(schema.read_text(encoding="utf-8")))
