from jinja2 import Environment
from .constants import ROLES, STAGES, PROJECT_STAGES, PROPOSAL_STATUSES, STATUSES


def money(cents):
    return f'{cents / 100:,.2f}'.replace(',', ' ').replace('.', ',') + ' ₽'


def environment(**options):
    env = Environment(**options)
    env.filters['money'] = money
    env.globals.update(roles=ROLES, deal_stages=STAGES, project_stages=PROJECT_STAGES,
                       proposal_statuses=PROPOSAL_STATUSES, statuses=STATUSES)
    return env
