from datetime import timedelta
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone
from crm.models import AppSetting, Company, Contact, SalesTask, Lead, Deal


class Command(BaseCommand):
    help = "Add contacts, sales tasks and leads once to the known demonstration dataset."

    @transaction.atomic
    def handle(self, *args, **options):
        marker = (
            AppSetting.objects.select_for_update().filter(key="business_demo_activity_v1").first()
        )
        if not marker or AppSetting.objects.filter(key="product_demo_v1").exists():
            return
        today = timezone.localdate()
        for company in Company.objects.all():
            Contact.objects.get_or_create(
                company=company,
                name=company.contact,
                defaults={
                    "phone": company.phone,
                    "email": company.email,
                    "position": "Представитель заказчика",
                },
            )
        deals = list(Deal.objects.exclude(stage__in=["won", "lost"]).order_by("id"))
        for i, deal in enumerate(deals):
            SalesTask.objects.create(
                deal=deal,
                owner=deal.owner,
                title=[
                    "Уточнить размеры помещения",
                    "Позвонить по предложению",
                    "Согласовать материалы",
                    "Назначить встречу",
                ][i % 4],
                due=today + timedelta(days=i % 12 - 3),
            )
        managers = list({d.owner_id: d.owner for d in deals}.values())
        for i, title in enumerate(
            [
                "Ресепшен для клиники",
                "Мебель для нового офиса",
                "Оснащение кофейни",
                "Шкафы в гостиничные номера",
                "Переговорная на 12 мест",
                "Стойка для ресторана",
            ]
        ):
            Lead.objects.create(
                title=title,
                company_name=[
                    "Клиника «Здоровье»",
                    "ООО «Горизонт»",
                    "Кофейня «Пенка»",
                    "Отель «Волна»",
                    "Бюро «Спектр»",
                    "Ресторан «Точка»",
                ][i],
                contact=["Анна", "Максим", "Дарья", "Олег", "Виктория", "Иван"][i],
                phone=f"+7 900 100-00-0{i}",
                source=["Сайт", "Телефон", "Рекомендация"][i % 3],
                owner=managers[i % len(managers)],
            )
        AppSetting.objects.create(key="product_demo_v1", value="1")
        self.stdout.write("Added contacts, sales tasks and six leads.")
