from functools import wraps
from django.contrib.auth import authenticate, login as auth_login, logout as auth_logout
from django.db import IntegrityError, transaction
from django.http import HttpResponse, JsonResponse
from django.middleware.csrf import get_token
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.http import require_http_methods
from . import forms, selectors, services
from .constants import PRIVILEGED
from .models import User, Project, ProjectTask, SalesTask
from .policy import policy
from django.core.paginator import Paginator


def redirect(path, saved=False):
    response = HttpResponse(status=303)
    response["Location"] = path + ("?saved=1" if saved else "")
    return response


def page(request, template, status=200, **context):
    user = request.user if request.user.is_authenticated else None
    return render(
        request,
        template,
        {"user": user, "csrf": get_token(request), "policy": policy(), **context},
        using="jinja2",
        status=status,
    )


def error_response(request, status, message):
    if request.path.startswith("/api/"):
        return JsonResponse({"detail": message}, status=status)
    return page(request, "error.html", status=status, error=message)


def csrf_failure(request, reason=""):
    return error_response(request, 403, "Обновите страницу и отправьте форму ещё раз")


def endpoint(methods=("GET",), roles=None, public=False):
    def decorate(fn):
        @require_http_methods(methods)
        @wraps(fn)
        def wrapped(request, *args, **kwargs):
            if not public and not request.user.is_authenticated:
                return (
                    error_response(request, 401, "Войдите в систему")
                    if request.path.startswith("/api/")
                    else redirect("/login")
                )
            try:
                if roles:
                    services.allow(request.user, roles)
                return fn(request, *args, **kwargs)
            except services.BusinessError as exc:
                if request.headers.get("X-Requested-With") == "fetch":
                    return JsonResponse(
                        {"detail": exc.message, "fields": getattr(exc, "fields", {})},
                        status=exc.status,
                    )
                return error_response(request, exc.status, exc.message)

        return wrapped

    return decorate


def clean(form_type, request):
    form = form_type(request.POST)
    if not form.is_valid():
        message = " ".join(str(message) for errors in form.errors.values() for message in errors)
        exc = services.BusinessError(422, message)
        exc.fields = dict(form.errors)
        raise exc
    return form.cleaned_data


@endpoint(public=True)
def home(request):
    return redirect("/workspace")


@endpoint(("GET", "POST"), public=True)
def login(request):
    if request.user.is_authenticated:
        return redirect("/workspace")
    if request.method == "POST":
        email = request.POST.get("email", "").strip().lower()
        user = authenticate(request, username=email, password=request.POST.get("password", ""))
        if user:
            auth_login(request, user)
            return redirect("/workspace")
        return page(
            request, "login.html", status=401, error="Неверный email или пароль", email=email
        )
    return page(request, "login.html")


@endpoint(("POST",))
def logout(request):
    auth_logout(request)
    return redirect("/login")


@endpoint()
def workspace(request):
    user = request.user
    deals = (
        []
        if user.role == "coordinator"
        else [deal for deal in selectors.deal_list(user) if not deal["archived"]]
    )
    projects = [
        p
        for p in selectors.project_list(user)
        if p["stage"] != "done" and not p["cancelled"] and not p["archived"]
    ]
    pending = [
        d for d in deals if d["proposal_status"] == "pending" and d["stage"] not in ("won", "lost")
    ]
    tasks = []
    if user.role == "coordinator":
        tasks = [
            {**selectors.record(t), "project_title": t.project.deal.title}
            for t in ProjectTask.objects.filter(
                project__coordinator=user,
                project__cancelled=False,
                project__archived=False,
                completed=False,
            )
            .exclude(project__stage="done")
            .select_related("project__deal")
            .order_by("due", "id")[:8]
        ]
    sales_tasks = (
        SalesTask.objects.filter(owner=user, completed=False, deal__archived=False)
        .exclude(deal__stage__in=["won", "lost"])
        .select_related("deal")
        .order_by("due")[:8]
    )
    return page(
        request,
        "business/workspace.html",
        sales_tasks=sales_tasks,
        deals=deals,
        projects=projects,
        pending=pending,
        tasks=tasks,
        today=timezone.localdate().isoformat(),
        active=sum(d["stage"] not in ("won", "lost") for d in deals),
        volume=sum(d["total"] or 0 for d in deals if d["stage"] not in ("won", "lost")),
    )


@endpoint()
def deals(request):
    q, stage = request.GET.get("q", ""), request.GET.get("stage", "")
    rows = [
        r
        for r in selectors.deal_list(request.user)
        if (not stage or r["stage"] == stage)
        and q.casefold() in (r["title"] + " " + r["company"]).casefold()
    ]
    archive = request.GET.get("archive") == "1"
    rows = [r for r in rows if r["archived"] == archive]
    pages = Paginator(rows, 20).get_page(request.GET.get("p"))
    return page(request, "business/deals.html", rows=list(pages), pages=pages, q=q, stage=stage)


@endpoint(("GET", "POST"), roles={"manager", *PRIVILEGED})
def new_deal(request):
    if request.method == "POST":
        deal = services.create_deal(request.user, clean(forms.DealForm, request))
        return redirect(f"/deals/{deal.id}", saved=True)
    return page(
        request,
        "business/new_deal.html",
        companies=selectors.company_list(request.user).filter(archived=False),
    )


@endpoint()
def deal(request, deal_id):
    deal = services.get_deal(request.user, deal_id)
    proposals = list(deal.proposals.order_by("-version").prefetch_related("items"))
    return page(
        request,
        "business/deal.html",
        deal=selectors.deal_row(deal),
        proposals=[selectors.record(p) for p in proposals],
        items={p.id: list(p.items.all()) for p in proposals},
        history=[
            {**selectors.record(e), "author": e.author.name}
            for e in deal.events.select_related("author").order_by("-id")
        ],
        coordinators=User.objects.filter(role="coordinator", is_active=True),
        project=Project.objects.filter(deal=deal).first(),
        today=timezone.localdate().isoformat(),
    )


@endpoint(("POST",))
def deal_action(request, deal_id, action):
    actions = {
        "proposals": (forms.ProposalForm, services.create_proposal),
        "review": (forms.ReviewForm, services.review),
        "win": (forms.WinForm, services.win),
        "lost": (forms.LostForm, services.lost),
        "comment": (forms.CommentForm, services.comment),
    }
    if action not in actions:
        raise services.BusinessError(404, "Действие не найдено")
    # Check access before form validation, including direct POST requests.
    services.get_deal(request.user, deal_id)
    if action == "review":
        services.allow(request.user, PRIVILEGED)
    form, operation = actions[action]
    result = operation(request.user, deal_id, clean(form, request))
    return redirect(
        f"/projects/{result.id}" if action == "win" else f"/deals/{deal_id}", saved=True
    )


@endpoint()
def companies(request):
    q = request.GET.get("q", "")
    rows = [
        r
        for r in selectors.company_list(request.user)
        if q.casefold() in (r.name + r.contact).casefold()
    ]
    rows = [r for r in rows if r.archived == (request.GET.get("archive") == "1")]
    pages = Paginator(rows, 20).get_page(request.GET.get("p"))
    return page(request, "business/companies.html", rows=list(pages), pages=pages, q=q)


@endpoint()
def projects(request):
    rows = selectors.project_list(request.user)
    q = request.GET.get("q", "").casefold()
    rows = [
        r
        for r in rows
        if r["archived"] == (request.GET.get("archive") == "1")
        and q in (r["title"] + " " + r["company"]).casefold()
        and (not request.GET.get("stage") or r["stage"] == request.GET["stage"])
    ]
    pages = Paginator(rows, 20).get_page(request.GET.get("p"))
    return page(request, "business/projects.html", projects=list(pages), pages=pages)


@endpoint()
def project(request, project_id):
    p = services.get_project(request.user, project_id)
    return page(
        request,
        "business/project.html",
        project=selectors.project_row(p),
        tasks=[selectors.record(t) for t in p.tasks.order_by("completed", "due", "id")],
        items=p.proposal.items.all(),
        payments=[selectors.record(v) for v in p.payments.order_by("-id")],
        paid=services.paid_amount(p),
        required=(p.proposal.total * p.deposit_percent + 99) // 100,
        refunds=p.payments.filter(refunds__isnull=False).distinct().prefetch_related("refunds"),
        today=timezone.localdate().isoformat(),
    )


@endpoint(("POST",), roles={"coordinator", *PRIVILEGED})
def project_action(request, project_id, action):
    services.get_project(request.user, project_id)
    if action == "stage":
        services.advance_project(request.user, project_id, request.POST.get("expected", ""))
    elif action == "tasks":
        services.add_task(request.user, project_id, clean(forms.TaskForm, request))
    elif action == "payments":
        services.allow(request.user, PRIVILEGED)
        services.payment(request.user, project_id, clean(forms.PaymentForm, request))
    else:
        raise services.BusinessError(404, "Действие не найдено")
    return redirect(f"/projects/{project_id}", saved=True)


@endpoint(("POST",), roles={"coordinator", *PRIVILEGED})
def complete_task(request, project_id, task_id):
    services.complete_task(request.user, project_id, task_id)
    return redirect(f"/projects/{project_id}", saved=True)


@endpoint(("GET", "POST"), roles={"admin"})
def staff(request):
    if request.method == "POST":
        data = clean(forms.StaffForm, request)
        email = data.pop("email").lower()
        try:
            with transaction.atomic():
                User.objects.create_user(
                    username=email, email=email, is_staff=data["role"] == "admin", **data
                )
        except IntegrityError:
            raise services.BusinessError(409, "Такой email уже используется")
        return redirect("/staff", saved=True)
    return page(request, "staff.html", rows=User.objects.order_by("id"))


@endpoint(("POST",), roles={"admin"})
def change_staff(request, staff_id):
    data = clean(forms.StaffAccessForm, request)
    with transaction.atomic():
        # Lock actor and target in a stable order for concurrent access changes.
        locked = {
            u.id: u
            for u in User.objects.select_for_update()
            .filter(id__in=[request.user.id, staff_id])
            .order_by("id")
        }
        actor = locked[request.user.id]
        if actor.role != "admin" or not actor.is_active or staff_id == actor.id:
            raise services.BusinessError(403, "Нельзя изменить собственный доступ")
        if staff_id not in locked:
            raise services.BusinessError(404, "Сотрудник не найден")
        target = locked[staff_id]
        target.role, target.is_active = data["role"], data["active"] == "1"
        target.is_staff = target.role == "admin"
        target.save(update_fields=["role", "is_active", "is_staff"])
        from .product_services import audit

        audit(
            request.user, "Изменение доступа", target, f"{target.role}, active={target.is_active}"
        )
    return redirect("/staff", saved=True)


@endpoint()
def api_deals(request):
    return JsonResponse(selectors.deal_list(request.user), safe=False)


@endpoint()
def api_projects(request):
    return JsonResponse(selectors.project_list(request.user), safe=False)


@endpoint()
def api_session(request):
    return JsonResponse({"csrf_token": get_token(request)})


@endpoint()
def old_list(request, section):
    return redirect(
        "/projects"
        if request.user.role == "coordinator"
        else "/deals"
        if section == "tickets"
        else "/companies"
    )


@endpoint()
def docs(request):
    return page(request, "api.html")
