from django.contrib.auth.models import AbstractUser
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower
from django.utils import timezone
from .constants import ROLES, STAGES, PROJECT_STAGES, PROPOSAL_STATUSES, STATUSES


class User(AbstractUser):
    # Login identifiers mirror email, whose maximum length is 254.
    username = models.CharField(max_length=254, unique=True)
    email = models.EmailField(unique=True)
    name = models.CharField(max_length=120)
    role = models.CharField(max_length=20, choices=ROLES, default="manager")

    class Meta:
        db_table = "staff"
        constraints = [
            models.UniqueConstraint(Lower("email"), name="staff_email_ci"),
            models.CheckConstraint(condition=Q(role__in=list(ROLES)), name="staff_role_valid"),
        ]

    @property
    def active(self):
        return self.is_active

    def __str__(self):
        return self.name or self.email


class Company(models.Model):
    archived = models.BooleanField(default=False)
    note = models.TextField(blank=True)
    name = models.CharField(max_length=160)
    contact = models.CharField(max_length=120)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=40, blank=True)
    owner = models.ForeignKey(User, on_delete=models.PROTECT)

    class Meta:
        db_table = "companies"


class Deal(models.Model):
    archived = models.BooleanField(default=False)
    lost_reason = models.CharField(max_length=500, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    company = models.ForeignKey(Company, on_delete=models.PROTECT)
    owner = models.ForeignKey(User, on_delete=models.PROTECT)
    title = models.CharField(max_length=160)
    stage = models.CharField(max_length=20, choices=STAGES, default="discovery")
    note = models.TextField(blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "deals"
        constraints = [
            models.CheckConstraint(condition=Q(stage__in=list(STAGES)), name="deal_stage_valid")
        ]


class Proposal(models.Model):
    deal = models.ForeignKey(Deal, on_delete=models.PROTECT, related_name="proposals")
    version = models.PositiveIntegerField()
    discount = models.PositiveSmallIntegerField()
    total = models.BigIntegerField()
    status = models.CharField(max_length=20, choices=PROPOSAL_STATUSES)
    review_note = models.TextField(blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "proposals"
        constraints = [
            models.UniqueConstraint(fields=["deal", "version"], name="proposal_deal_version"),
            models.CheckConstraint(condition=Q(discount__lte=50), name="proposal_discount_valid"),
            models.CheckConstraint(
                condition=Q(total__gt=0, version__gt=0), name="proposal_positive"
            ),
            models.CheckConstraint(
                condition=Q(status__in=list(PROPOSAL_STATUSES)), name="proposal_status_valid"
            ),
        ]


class ProposalItem(models.Model):
    proposal = models.ForeignKey(Proposal, on_delete=models.PROTECT, related_name="items")
    title = models.CharField(max_length=160)
    quantity = models.PositiveIntegerField()
    price = models.BigIntegerField()

    class Meta:
        db_table = "proposal_items"
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gt=0, price__gt=0), name="item_positive")
        ]


class Project(models.Model):
    archived = models.BooleanField(default=False)
    cancelled = models.BooleanField(default=False)
    cancellation_reason = models.CharField(max_length=500, blank=True)
    deposit_percent = models.PositiveSmallIntegerField(default=30)
    deal = models.OneToOneField(Deal, on_delete=models.PROTECT)
    proposal = models.OneToOneField(Proposal, on_delete=models.PROTECT)
    coordinator = models.ForeignKey(User, on_delete=models.PROTECT)
    stage = models.CharField(max_length=20, choices=PROJECT_STAGES, default="preparation")
    deadline = models.DateField()

    class Meta:
        db_table = "projects"
        constraints = [
            models.CheckConstraint(
                condition=Q(stage__in=list(PROJECT_STAGES)), name="project_stage_valid"
            )
        ]


class ProjectTask(models.Model):
    project = models.ForeignKey(Project, on_delete=models.PROTECT, related_name="tasks")
    title = models.CharField(max_length=160)
    due = models.DateField()
    completed = models.BooleanField(default=False)

    class Meta:
        db_table = "project_tasks"


class Payment(models.Model):
    project = models.ForeignKey(Project, on_delete=models.PROTECT, related_name="payments")
    amount = models.BigIntegerField()
    reference = models.CharField(max_length=120, unique=True)
    author = models.ForeignKey(User, on_delete=models.PROTECT)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "payments"
        constraints = [models.CheckConstraint(condition=Q(amount__gt=0), name="payment_positive")]


class Event(models.Model):
    deal = models.ForeignKey(Deal, on_delete=models.PROTECT, related_name="events")
    author = models.ForeignKey(User, on_delete=models.PROTECT)
    message = models.TextField()
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "events"


class AppSetting(models.Model):
    key = models.CharField(max_length=100, primary_key=True)
    value = models.TextField()

    class Meta:
        db_table = "app_settings"


# Preserve the administrator's legacy client/ticket archive and endpoints.
class Client(models.Model):
    name = models.CharField(max_length=120)
    phone = models.CharField(max_length=40)
    email = models.EmailField(blank=True)

    class Meta:
        db_table = "clients"


class Ticket(models.Model):
    client = models.ForeignKey(Client, on_delete=models.PROTECT)
    assignee = models.ForeignKey(User, on_delete=models.PROTECT)
    title = models.CharField(max_length=160)
    description = models.TextField(blank=True)
    status = models.CharField(max_length=20, choices=STATUSES, default="new")
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "tickets"
        constraints = [
            models.CheckConstraint(
                condition=Q(status__in=list(STATUSES)), name="ticket_status_valid"
            )
        ]


class Contact(models.Model):
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name="contacts")
    name = models.CharField(max_length=120)
    position = models.CharField(max_length=120, blank=True)
    phone = models.CharField(max_length=40, blank=True)
    email = models.EmailField(blank=True)

    class Meta:
        db_table = "contacts"


class SalesTask(models.Model):
    owner = models.ForeignKey(User, on_delete=models.PROTECT)
    deal = models.ForeignKey(Deal, on_delete=models.CASCADE, related_name="sales_tasks")
    title = models.CharField(max_length=160)
    due = models.DateField(db_index=True)
    completed = models.BooleanField(default=False)

    class Meta:
        db_table = "sales_tasks"


class Lead(models.Model):
    title = models.CharField(max_length=160)
    company_name = models.CharField(max_length=160)
    contact = models.CharField(max_length=120)
    phone = models.CharField(max_length=40, blank=True)
    source = models.CharField(max_length=60, default="Сайт")
    note = models.TextField(blank=True)
    owner = models.ForeignKey(User, on_delete=models.PROTECT)
    status = models.CharField(
        max_length=16,
        choices={"new": "Новое", "converted": "В сделке", "rejected": "Отклонено"},
        default="new",
    )
    deal = models.OneToOneField(Deal, on_delete=models.PROTECT, null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "leads"
        constraints = [
            models.CheckConstraint(
                condition=Q(status__in=["new", "converted", "rejected"]), name="lead_status_valid"
            )
        ]


class AuditLog(models.Model):
    actor = models.ForeignKey(User, on_delete=models.PROTECT)
    action = models.CharField(max_length=160)
    object_type = models.CharField(max_length=60)
    object_id = models.BigIntegerField()
    detail = models.TextField(blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "audit_log"


class Refund(models.Model):
    payment = models.ForeignKey(Payment, on_delete=models.PROTECT, related_name="refunds")
    amount = models.BigIntegerField()
    reference = models.CharField(max_length=120, unique=True)
    reason = models.CharField(max_length=500)
    author = models.ForeignKey(User, on_delete=models.PROTECT)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "refunds"
        constraints = [models.CheckConstraint(condition=Q(amount__gt=0), name="refund_positive")]


class StageChange(models.Model):
    deal = models.ForeignKey(Deal, on_delete=models.CASCADE, related_name="stage_changes")
    stage = models.CharField(max_length=20, choices=STAGES)
    changed_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "stage_changes"
