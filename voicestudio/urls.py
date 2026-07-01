from django.urls import path

from . import views

app_name = "voicestudio"

urlpatterns = [
    # ── Product-linked studio (/workspace/p/<pk>/voice/) ────────────────────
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

    # ── Standalone Voice Studio (/workspace/voice/) ─────────────────────────
    path("voice/",                                              views.sa_list,                 name="sa_list"),
    path("voice/new/",                                          views.sa_create,               name="sa_create"),
    path("voice/<int:vpk>/delete/",                             views.sa_delete,               name="sa_delete"),
    path("voice/<int:vpk>/",                                    views.sa_studio,               name="sa_studio"),
    path("voice/<int:vpk>/settings/",                           views.sa_save_settings,        name="sa_save_settings"),
    path("voice/<int:vpk>/import/",                             views.sa_import_prompts,       name="sa_import_prompts"),
    path("voice/<int:vpk>/clear/",                              views.sa_clear_all_prompts,    name="sa_clear_all_prompts"),
    path("voice/<int:vpk>/generate/all/stream/",                views.sa_generate_all_stream,  name="sa_generate_all_stream"),
    path("voice/<int:vpk>/generate/script/stream/",             views.sa_generate_script_stream, name="sa_generate_script_stream"),
    path("voice/<int:vpk>/generate/script/status/",             views.sa_generate_script_status, name="sa_generate_script_status"),
    path("voice/<int:vpk>/prompts/bulk-update/",                views.sa_bulk_update_prompts,    name="sa_bulk_update_prompts"),
    path("voice/<int:vpk>/prompt/<int:prompt_id>/generate/",    views.sa_generate_single,      name="sa_generate_single"),
    path("voice/<int:vpk>/prompt/<int:prompt_id>/update/",      views.sa_update_prompt,        name="sa_update_prompt"),
    path("voice/<int:vpk>/prompt/<int:prompt_id>/delete/",      views.sa_delete_prompt,        name="sa_delete_prompt"),
    path("voice/<int:vpk>/audio/<int:audio_id>/serve/",         views.sa_serve_audio,          name="sa_serve_audio"),
    path("voice/<int:vpk>/audio/<int:audio_id>/download/",      views.sa_download_audio,       name="sa_download_audio"),
    path("voice/<int:vpk>/download/zip/",                       views.sa_download_zip,         name="sa_download_zip"),
    path("voice/<int:vpk>/api/voices/",                         views.sa_list_voices_api,      name="sa_list_voices_api"),
]
