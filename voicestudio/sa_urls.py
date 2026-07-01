"""Standalone Voice Studio URL patterns (top-level /studio/)."""

from django.urls import path

from . import views

app_name = "voicestudio"

urlpatterns = [
    path("",                                              views.sa_list,                  name="sa_list"),
    path("new/",                                          views.sa_create,                name="sa_create"),
    path("<int:vpk>/delete/",                             views.sa_delete,                name="sa_delete"),
    path("<int:vpk>/",                                    views.sa_studio,                name="sa_studio"),
    path("<int:vpk>/settings/",                           views.sa_save_settings,         name="sa_save_settings"),
    path("<int:vpk>/import/",                             views.sa_import_prompts,        name="sa_import_prompts"),
    path("<int:vpk>/clear/",                              views.sa_clear_all_prompts,     name="sa_clear_all_prompts"),
    path("<int:vpk>/generate/all/stream/",                views.sa_generate_all_stream,   name="sa_generate_all_stream"),
    path("<int:vpk>/generate/script/stream/",             views.sa_generate_script_stream,name="sa_generate_script_stream"),
    path("<int:vpk>/prompt/<int:prompt_id>/generate/",    views.sa_generate_single,       name="sa_generate_single"),
    path("<int:vpk>/prompt/<int:prompt_id>/update/",      views.sa_update_prompt,         name="sa_update_prompt"),
    path("<int:vpk>/prompt/<int:prompt_id>/delete/",      views.sa_delete_prompt,         name="sa_delete_prompt"),
    path("<int:vpk>/audio/<int:audio_id>/serve/",         views.sa_serve_audio,           name="sa_serve_audio"),
    path("<int:vpk>/audio/<int:audio_id>/download/",      views.sa_download_audio,        name="sa_download_audio"),
    path("<int:vpk>/download/zip/",                       views.sa_download_zip,          name="sa_download_zip"),
    path("<int:vpk>/api/voices/",                         views.sa_list_voices_api,       name="sa_list_voices_api"),
]
