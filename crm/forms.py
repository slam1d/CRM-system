from decimal import Decimal, InvalidOperation
from django import forms
from .constants import ROLES, STATUSES


def parse_price(value):
    try:
        number = Decimal(str(value).replace(",", "."))
        if (
            not number.is_finite()
            or not 0 < number <= 100_000_000
            or number.as_tuple().exponent < -2
        ):
            raise ValueError()
        return int(number * 100)
    except (InvalidOperation, ValueError, TypeError):
        raise forms.ValidationError(
            "Укажите положительную сумму до 100 000 000 ₽ с точностью до копейки."
        )


class DealForm(forms.Form):
    title = forms.CharField(max_length=160)
    company_id = forms.IntegerField(min_value=0, required=False)
    company_name = forms.CharField(max_length=160, required=False)
    contact = forms.CharField(max_length=120, required=False)
    phone = forms.CharField(max_length=40, required=False)

    def clean(self):
        data = super().clean()
        if not data.get("company_id") and (not data.get("company_name") or not data.get("contact")):
            raise forms.ValidationError("Для новой компании заполните название и контактное лицо.")
        return data


class ProposalForm(forms.Form):
    discount = forms.IntegerField(min_value=0, max_value=50)
    base_version = forms.IntegerField(min_value=0)

    def clean(self):
        data = super().clean()
        names, quantities, prices = (
            self.data.getlist(key) for key in ("item_name", "quantity", "price")
        )
        if not 1 <= len(names) <= 30 or len(names) != len(quantities) or len(names) != len(prices):
            raise forms.ValidationError("Добавьте от 1 до 30 позиций с количеством и ценой.")
        lines = []
        for name, quantity, price in zip(names, quantities, prices):
            try:
                qty = int(quantity)
                if not name.strip() or len(name) > 160 or not 1 <= qty <= 10000:
                    raise ValueError()
            except (TypeError, ValueError):
                raise forms.ValidationError("Проверьте название и количество (1–10 000).")
            lines.append((name.strip(), qty, parse_price(price)))
        data["lines"] = lines
        return data


class ReviewForm(forms.Form):
    proposal_id = forms.IntegerField(min_value=1)
    decision = forms.ChoiceField(choices=[("approved", "Утвердить"), ("returned", "Вернуть")])
    comment = forms.CharField(max_length=2000, required=False)

    def clean(self):
        data = super().clean()
        if data.get("decision") == "returned" and not data.get("comment"):
            raise forms.ValidationError("Для возврата требуется комментарий.")
        return data


class WinForm(forms.Form):
    proposal_id = forms.IntegerField(min_value=1)
    coordinator_id = forms.IntegerField(min_value=1)
    deadline = forms.DateField()
    confirmed = forms.ChoiceField(choices=[("yes", "Подтверждено")])


class LostForm(forms.Form):
    reason = forms.CharField(min_length=3, max_length=500)


class CommentForm(forms.Form):
    message = forms.CharField(max_length=2000)


class TaskForm(forms.Form):
    title = forms.CharField(max_length=160)
    due = forms.DateField()


class PaymentForm(forms.Form):
    amount = forms.CharField(max_length=32)
    reference = forms.CharField(max_length=120)

    def clean_amount(self):
        return parse_price(self.cleaned_data["amount"])


class StaffForm(forms.Form):
    name = forms.CharField(max_length=120)
    email = forms.EmailField(max_length=254)
    password = forms.CharField(min_length=12, max_length=256, strip=False)
    role = forms.ChoiceField(choices=ROLES)


class StaffAccessForm(forms.Form):
    role = forms.ChoiceField(choices=ROLES)
    active = forms.ChoiceField(choices=[("0", "Заблокирован"), ("1", "Активен")])


class ClientForm(forms.Form):
    name = forms.CharField(max_length=120)
    phone = forms.CharField(min_length=3, max_length=40)
    email = forms.CharField(max_length=254, required=False)


class TicketForm(forms.Form):
    title = forms.CharField(max_length=160)
    description = forms.CharField(max_length=4000, required=False)
    client_id = forms.IntegerField(min_value=1)
    assignee_id = forms.IntegerField(min_value=1)
    status = forms.ChoiceField(choices=STATUSES)
