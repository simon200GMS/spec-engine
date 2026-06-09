from django.apps import AppConfig


class LifecycleConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'lifecycle'

    def ready(self):
        from . import agent_specs
        agent_specs.register_all()
