from rest_framework.routers import SimpleRouter

from .views import CategoryViewSet, ReportViewSet

router = SimpleRouter()
router.register("categories", CategoryViewSet, basename="category")
router.register("reports", ReportViewSet, basename="report")

urlpatterns = router.urls
