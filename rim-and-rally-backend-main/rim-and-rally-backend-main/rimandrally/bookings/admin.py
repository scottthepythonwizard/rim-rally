from django.contrib import admin
from .models import Facility, Court, CourtTariff, OpenPlaySession, Hold, HoldItem

admin.site.register(Facility)
admin.site.register(Court)
admin.site.register(CourtTariff)
admin.site.register(OpenPlaySession)


class HoldItemInline(admin.TabularInline):
    model = HoldItem
    extra = 0


@admin.register(Hold)
class HoldAdmin(admin.ModelAdmin):
    list_display = ("id", "facility", "sport", "date", "mode", "state", "expires_at")
    list_filter = ("state", "mode", "sport")
    inlines = [HoldItemInline]