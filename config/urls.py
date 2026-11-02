from django.contrib import admin
from django.urls import path
from crm import views, legacy_views

urlpatterns = [
    path('', views.home), path('login', views.login), path('logout', views.logout),
    path('workspace', views.workspace), path('deals', views.deals), path('deals/new', views.new_deal),
    path('deals/<int:deal_id>', views.deal), path('deals/<int:deal_id>/<str:action>', views.deal_action),
    path('companies', views.companies), path('projects', views.projects), path('projects/<int:project_id>', views.project),
    path('projects/<int:project_id>/tasks/<int:task_id>', views.complete_task),
    path('projects/<int:project_id>/<str:action>', views.project_action),
    path('staff', views.staff), path('staff/<int:staff_id>', views.change_staff),
    path('api/deals', views.api_deals), path('api/projects', views.api_projects), path('api/session', views.api_session),
    path('tickets', views.old_list, {'section': 'tickets'}), path('clients', views.old_list, {'section': 'clients'}),
    path('client', legacy_views.client), path('client/<int:client_id>', legacy_views.client),
    path('ticket', legacy_views.ticket), path('ticket/<int:ticket_id>', legacy_views.ticket),
    path('ticket/<int:ticket_id>/delete', legacy_views.delete_ticket),
    path('api/tickets', legacy_views.api_tickets), path('api/tickets/<int:ticket_id>', legacy_views.api_ticket),
    path('docs', views.docs), path('openapi.json', legacy_views.openapi),
    path('admin/', admin.site.urls),
]
