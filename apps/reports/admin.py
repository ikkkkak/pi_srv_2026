from django.contrib import admin
from django.contrib.gis.admin import GISModelAdmin

from .models import Category, Report, ReportEvent, ReportPhoto


class ReadOnlyInline(admin.TabularInline):
    extra = 0
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False


class PhotoInline(ReadOnlyInline):
    model = ReportPhoto
    fields = ["kind", "image", "uploaded_by", "created_at"]
    readonly_fields = fields


class EventInline(ReadOnlyInline):
    model = ReportEvent
    fields = ["type", "actor", "note", "created_at"]
    readonly_fields = fields


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ["name_en", "code", "group", "severity", "response_hours", "is_active"]
    list_filter = ["group", "is_active"]
    search_fields = ["code", "name_fr", "name_ar", "name_en"]


@admin.register(Report)
class ReportAdmin(GISModelAdmin):
    list_display = ["reference", "category", "status", "priority", "due_at", "created_at"]
    list_filter = ["status", "priority", "category"]
    search_fields = ["reference", "description", "address"]
    inlines = [PhotoInline, EventInline]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
