from django.urls import path

from . import views

app_name = "voicestudio"

# Product-linked studio (under /workspace/p/<pk>/voice/)
urlpatterns = [
    path("p/<int:pk>/voice/",                                   views.studio,                  name="studio"),
    path("p/<int:pk>/voice/settings/",                          views.save_settings,           name="save_settings"),
    path("p/<int:pk>/voice/import/",                            views.import_prompts,          name="import_prompts"),
    path("p/<int:pk>/voice/clear/",                             views.clear_all_prompts,       name="clear_all_prompts"),
    path("p/<int:pk>/voice/generate/all/stream/",               views.generate_all_stream,     name="generate_all_stream"),
    path("p/<int:pk>/voice/generate/script/stream/",            views.generate_script_stream,  name="generate_script_stream"),
    path("p/<int:pk>/voice/prompt/<int:prompt_id>/generate/",   views.generate_single,         name="generate_single"),
    path("p/<int:pk>/voice/prompt/<int:prompt_id>/update/",     views.update_prompt,           name="update_prompt"),
    path("p/<int:pk>/voice/prompt/<int:prompt_id>/delete/",     views.delete_prompt,           name="delete_prompt"),
    path("p/<int:pk>/voice/audio/<int:audio_id>/serve/",        views.serve_audio,             name="serve_audio"),
    path("p/<int:pk>/voice/audio/<int:audio_id>/download/",     views.download_audio,          name="download_audio"),
    path("p/<int:pk>/voice/download/zip/",                      views.download_zip,            name="download_zip"),
    path("p/<int:pk>/voice/api/voices/",                        views.list_voices_api,         name="list_voices_api"),
]
