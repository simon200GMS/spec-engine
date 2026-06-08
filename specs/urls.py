from django.urls import path

from . import views

app_name = "specs"

urlpatterns = [
    path("", views.home, name="home"),
    path("p/<int:pk>/", views.product_detail, name="product_detail"),
    path("p/<int:pk>/answers/", views.save_answers, name="save_answers"),
    path("p/<int:pk>/requestions/", views.regenerate_questions, name="regenerate_questions"),
    path("p/<int:pk>/generate/", views.generate, name="generate"),
    path("p/<int:pk>/spec/", views.spec_detail, name="spec_detail"),
    path("p/<int:pk>/delete/", views.delete_product, name="delete_product"),
]
