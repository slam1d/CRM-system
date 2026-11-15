from django.utils.timezone import localtime
from jinja2 import Environment
from .constants import ROLES, STAGES, PROJECT_STAGES, PROPOSAL_STATUSES, STATUSES


def money(cents):
    return f"{cents / 100:,.2f}".replace(",", " ").replace(".", ",") + " ₽"


def page_url(request, number):
    query = request.GET.copy()
    query["p"] = number
    return request.path + "?" + query.urlencode()


def export_url(request):
    query = request.GET.copy()
    query["format"] = "csv"
    return request.path + "?" + query.urlencode()


def environment(**options):
    env = Environment(**options)
    env.filters["localtime"] = localtime
    env.filters["money"] = money
    env.globals.update(
        page_url=page_url,
        export_url=export_url,
        roles=ROLES,
        deal_stages=STAGES,
        project_stages=PROJECT_STAGES,
        proposal_statuses=PROPOSAL_STATUSES,
        statuses=STATUSES,
    )
    return env
