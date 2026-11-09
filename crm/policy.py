from .models import AppSetting


def policy():
    values = dict(
        AppSetting.objects.filter(key__in=["discount_limit", "deposit_percent"]).values_list(
            "key", "value"
        )
    )
    return {
        "discount_limit": int(values.get("discount_limit", 10)),
        "deposit_percent": int(values.get("deposit_percent", 30)),
    }
