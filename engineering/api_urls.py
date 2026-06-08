from rest_framework.routers import DefaultRouter

from . import api

router = DefaultRouter()
router.register("projects", api.ProjectViewSet, basename="api-project")
router.register("components", api.ComponentViewSet, basename="api-component")
router.register("suppliers", api.SupplierViewSet, basename="api-supplier")
router.register("tasks", api.TaskViewSet, basename="api-task")
router.register("bom-lines", api.BomLineViewSet, basename="api-bomline")
router.register("project-components", api.ProjectComponentViewSet, basename="api-projectcomponent")
router.register("decisions", api.DesignDecisionViewSet, basename="api-decision")
router.register("discussions", api.DiscussionViewSet, basename="api-discussion")
router.register("files", api.ProjectFileViewSet, basename="api-file")
router.register("reviews", api.SpecReviewViewSet, basename="api-review")
router.register("section-comments", api.SectionCommentViewSet, basename="api-sectioncomment")
router.register("assignments", api.AssignmentViewSet, basename="api-assignment")

urlpatterns = router.urls
