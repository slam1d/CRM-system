"""Read models retain the existing template/API field names."""

from datetime import date, datetime
from django.db.models import Count, OuterRef, Q, Subquery
from django.utils import timezone
from .constants import PRIVILEGED
from .models import Deal, Proposal, Project, Company
from .services import allow


def record(obj):
    row = {field.attname: getattr(obj, field.attname) for field in obj._meta.concrete_fields}
    for key, value in row.items():
        if isinstance(value, datetime):
            row[key] = timezone.localtime(value).strftime("%Y-%m-%d %H:%M:%S")
        elif isinstance(value, date):
            row[key] = value.isoformat()
    return row


def deal_row(deal):
    return {
        **record(deal),
        "company": deal.company.name,
        "owner": deal.owner.name,
        "contact": deal.company.contact,
        "phone": deal.company.phone,
        "email": deal.company.email,
    }


def company_list(user):
    allow(user, {"manager", *PRIVILEGED})
    qs = Company.objects.order_by("id")
    return qs.filter(owner=user) if user.role == "manager" else qs


def deal_list(user):
    allow(user, {"manager", *PRIVILEGED})
    qs = Deal.objects.select_related("company", "owner").order_by("-id")
    if user.role == "manager":
        qs = qs.filter(owner=user)
    latest = Proposal.objects.filter(deal_id=OuterRef("pk")).order_by("-version")
    qs = qs.annotate(
        latest_total=Subquery(latest.values("total")[:1]),
        latest_status=Subquery(latest.values("status")[:1]),
        latest_discount=Subquery(latest.values("discount")[:1]),
    )
    return [
        {
            **deal_row(d),
            "total": d.latest_total,
            "proposal_status": d.latest_status,
            "discount": d.latest_discount,
        }
        for d in qs
    ]


def project_row(project):
    return {
        **record(project),
        "title": project.deal.title,
        "company": project.deal.company.name,
        "company_id": project.deal.company_id,
        "owner_id": project.deal.owner_id,
        "contact": project.deal.company.contact,
        "phone": project.deal.company.phone,
        "coordinator": project.coordinator.name,
        "total": project.proposal.total,
    }


def project_list(user):
    qs = Project.objects.select_related("deal__company", "coordinator", "proposal").order_by(
        "deadline", "id"
    )
    if user.role == "coordinator":
        qs = qs.filter(coordinator=user)
    elif user.role == "manager":
        qs = qs.filter(deal__owner=user)
    qs = qs.annotate(
        remaining=Count("tasks", filter=Q(tasks__completed=False)),
        overdue=Count(
            "tasks", filter=Q(tasks__completed=False, tasks__due__lt=timezone.localdate())
        ),
    )
    return [{**project_row(p), "remaining": p.remaining, "overdue": p.overdue} for p in qs]
