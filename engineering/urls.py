from django.urls import path

from . import views

app_name = "engineering"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("p/<int:pk>/", views.review, name="review"),
    path("p/<int:pk>/review/save/", views.save_review, name="save_review"),
    path("p/<int:pk>/comment/", views.add_section_comment, name="add_section_comment"),
    path("p/<int:pk>/assign/", views.assign_engineer, name="assign_engineer"),
    path("p/<int:pk>/discuss/", views.add_discussion, name="add_discussion"),

    path("p/<int:pk>/hardware/", views.hardware, name="hardware"),
    path("p/<int:pk>/hardware/change/", views.change_component, name="change_component"),
    path("p/<int:pk>/hardware/toggle-na/", views.toggle_component_na, name="toggle_component_na"),
    path("p/<int:pk>/hardware/custom/", views.add_custom_component, name="add_custom_component"),

    path("p/<int:pk>/bom/", views.bom, name="bom"),
    path("p/<int:pk>/bom/seed/", views.seed_bom, name="seed_bom"),

    path("p/<int:pk>/tasks/", views.tasks, name="tasks"),
    path("p/<int:pk>/tasks/create/", views.create_task, name="create_task"),
    path("p/<int:pk>/tasks/<int:task_id>/status/", views.update_task_status, name="update_task_status"),

    path("p/<int:pk>/files/", views.files, name="files"),
    path("p/<int:pk>/files/upload/", views.upload_file, name="upload_file"),

    path("p/<int:pk>/decisions/", views.decisions, name="decisions"),
    path("p/<int:pk>/decisions/add/", views.add_decision, name="add_decision"),

    path("p/<int:pk>/assistant/", views.assistant, name="assistant"),
    path("p/<int:pk>/assistant/ask/", views.assistant_ask, name="assistant_ask"),

    path("p/<int:pk>/firmware/", views.firmware, name="firmware"),
    path("p/<int:pk>/firmware/generate/", views.generate_firmware, name="generate_firmware"),

    path("p/<int:pk>/pcb/", views.pcb, name="pcb"),
    path("p/<int:pk>/pcb/generate/", views.generate_pcb, name="generate_pcb"),
    path("p/<int:pk>/pcb/download/", views.download_pcb, name="download_pcb"),
    path("p/<int:pk>/pcb/download/netlist/", views.download_pcb_netlist, name="download_pcb_netlist"),
    path("p/<int:pk>/pcb/download/kicad/", views.download_kicad_sch, name="download_kicad_sch"),
    path("p/<int:pk>/pcb/download/kicad-pcb/", views.download_kicad_pcb, name="download_kicad_pcb"),

    path("p/<int:pk>/design/", views.design_concepts, name="design_concepts"),
    path("p/<int:pk>/design/architecture/generate/", views.generate_product_architectures, name="generate_product_architectures"),
    path("p/<int:pk>/design/architecture/<int:option_index>/select/", views.select_product_architecture, name="select_product_architecture"),
    path("p/<int:pk>/design/templates/<str:template_key>/apply/", views.apply_architecture_template, name="apply_architecture_template"),
    path("design/templates/<str:template_key>/svg/", views.serve_architecture_template_svg, name="architecture_template_svg"),
    path("p/<int:pk>/design/layout/", views.generate_internal_layout, name="generate_internal_layout"),
    path("p/<int:pk>/design/generate/", views.generate_design_concepts, name="generate_design_concepts"),
    path("p/<int:pk>/design/<int:concept_id>/select/", views.select_design_concept, name="select_design_concept"),
    path("p/<int:pk>/design/<int:concept_id>/render/", views.generate_concept_renders, name="generate_concept_renders"),
    path("p/<int:pk>/design/renders/<int:render_id>/", views.serve_render, name="serve_render"),

    path("p/<int:pk>/enclosure/", views.enclosure, name="enclosure"),
    path("p/<int:pk>/enclosure/generate/", views.generate_enclosure, name="generate_enclosure"),
    path("p/<int:pk>/enclosure/download/", views.download_enclosure, name="download_enclosure"),
    path("p/<int:pk>/enclosure/stl/", views.enclosure_stl, name="enclosure_stl"),
    path("p/<int:pk>/enclosure/mechanical/save/", views.save_mechanical_cad, name="save_mechanical_cad"),
    path("p/<int:pk>/enclosure/mechanical/part/<str:part_key>.stl", views.mechanical_part_stl, name="mechanical_part_stl"),
    path("p/<int:pk>/enclosure/mechanical/download.scad", views.mechanical_download_scad, name="mechanical_download_scad"),
    path("p/<int:pk>/enclosure/mechanical/drawing.svg", views.mechanical_drawing_svg, name="mechanical_drawing_svg"),
    path("p/<int:pk>/enclosure/mechanical/bundle.zip", views.mechanical_download_zip, name="mechanical_download_zip"),

    path("p/<int:pk>/prototype-kit/", views.prototype_kit, name="prototype_kit"),
    path("p/<int:pk>/prototype-kit/regenerate/", views.prototype_kit_regenerate, name="prototype_kit_regenerate"),
    path("p/<int:pk>/prototype-kit/enhance/", views.prototype_kit_enhance, name="prototype_kit_enhance"),
    path("p/<int:pk>/prototype-kit/item/<int:item_id>/toggle/", views.prototype_kit_toggle_item, name="prototype_kit_toggle_item"),
    path("p/<int:pk>/prototype-kit/item/add/", views.prototype_kit_add_item, name="prototype_kit_add_item"),
    path("p/<int:pk>/prototype-kit/item/<int:item_id>/delete/", views.prototype_kit_delete_item, name="prototype_kit_delete_item"),
    path("p/<int:pk>/prototype-kit/step/<int:step_id>/toggle/", views.prototype_kit_toggle_step, name="prototype_kit_toggle_step"),
    path("p/<int:pk>/prototype-kit/test/<int:test_id>/status/", views.prototype_kit_test_status, name="prototype_kit_test_status"),
    path("p/<int:pk>/prototype-kit/shopping-list.csv", views.prototype_kit_csv, name="prototype_kit_csv"),
]
