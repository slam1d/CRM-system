from django import forms
from .models import Company, Contact, SalesTask, Lead, User, Deal
from .forms import PaymentForm


class CompanyForm(forms.ModelForm):
    class Meta:
        model = Company
        fields = ["name", "contact", "phone", "email", "note"]
        labels = {
            "name": "Компания",
            "contact": "Основной контакт",
            "phone": "Телефон",
            "email": "Email",
            "note": "Примечания",
        }
        widgets = {"note": forms.Textarea(attrs={"rows": 3})}


class ContactForm(forms.ModelForm):
    class Meta:
        model = Contact
        fields = ["name", "position", "phone", "email"]
        labels = {"name": "ФИО", "position": "Должность", "phone": "Телефон", "email": "Email"}


class LeadForm(forms.ModelForm):
    class Meta:
        model = Lead
        fields = ["title", "company_name", "contact", "phone", "source", "note"]
        labels = {
            "title": "Потребность",
            "company_name": "Компания",
            "contact": "Контактное лицо",
            "phone": "Телефон",
            "source": "Источник",
            "note": "Подробности",
        }
        widgets = {"note": forms.Textarea(attrs={"rows": 3})}


class SalesTaskForm(forms.ModelForm):
    class Meta:
        model = SalesTask
        fields = ["deal", "title", "due"]
        labels = {"deal": "Сделка", "title": "Следующее действие", "due": "Срок"}
        widgets = {"due": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")}

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        qs = Deal.objects.exclude(stage__in=["won", "lost"]).filter(archived=False)
        if user.role == "manager":
            qs = qs.filter(owner=user)
        self.fields["deal"].queryset = qs
        self.fields["deal"].label_from_instance = lambda d: d.title


class AssignForm(forms.Form):
    assignee = forms.ModelChoiceField(queryset=User.objects.none(), label="Ответственный")

    def __init__(self, *args, role="manager", **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["assignee"].queryset = User.objects.filter(is_active=True, role=role)


class SettingsForm(forms.Form):
    discount_limit = forms.IntegerField(
        min_value=0, max_value=50, label="Скидка без согласования, %"
    )
    deposit_percent = forms.IntegerField(
        min_value=1, max_value=100, label="Предоплата новых проектов, %"
    )


class RefundForm(PaymentForm):
    reason = forms.CharField(max_length=500, label="Причина возврата")
    amount = forms.CharField(label="Сумма возврата, ₽")
    reference = forms.CharField(max_length=120, label="Документ возврата")


class ReasonForm(forms.Form):
    reason = forms.CharField(
        min_length=3, max_length=500, label="Причина", widget=forms.Textarea(attrs={"rows": 3})
    )


class DealEditForm(forms.ModelForm):
    class Meta:
        model = Deal
        fields = ["title", "note"]
        labels = {"title": "Название сделки", "note": "Примечание"}


class PeriodForm(forms.Form):
    start = forms.DateField(
        required=False, label="С даты", widget=forms.DateInput(attrs={"type": "date"})
    )
    end = forms.DateField(
        required=False, label="По дату", widget=forms.DateInput(attrs={"type": "date"})
    )
    owner = forms.ModelChoiceField(
        required=False,
        queryset=User.objects.filter(role__in=["manager", "leader", "admin"]),
        label="Менеджер",
    )

    def clean(self):
        data = super().clean()
        if data.get("start") and data.get("end") and data["start"] > data["end"]:
            raise forms.ValidationError("Начало периода должно быть раньше окончания.")
        return data
