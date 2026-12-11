# tests/test_rf_coverage.py — T21 (M8): validación final de cobertura.
# Hecho cuando: `ruff check` sin errores, pytest en verde y CADA RF
# (RF-1…RF-39 de specs/001-stl-hub/spec.md) tiene test o demo asociado.
# Este fichero automatiza el «recorrido de los 39 RF»: si la spec añade un RF,
# si un test referenciado desaparece o si ruff deja de pasar, la suite falla.
# T24/T34 (C3): el rango pasó de 34 a 39 con el cambio C3 aprobado; las
# entradas C3 llevaban su marcador de pendiente hasta la tarea que las cerró —
# con T33 no queda ninguno (T35 exige exactamente eso).
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = ROOT / "specs" / "001-stl-hub" / "spec.md"

# Mapa RF → evidencia. `tests`: node ids del fichero::función (sin paréntesis
# de parametrización; se acepta cualquier variante `[...]`). `demos`: demos
# manuales/offscreen registradas en MEMORY.md (constitución nº 4) cuando la UI
# o el build no son automatizables de forma fiable.
RF_COVERAGE: dict[str, dict[str, list[str]]] = {
    # --- M1/M2: adaptadores y modos ---
    "RF-1": {
        "tests": [
            "test_adapters_base.py::test_three_modes_are_defined",
            "test_adapters_base.py::test_mode_always_one_of_three",
            "test_adapters_base.py::test_base_adapter_is_abstract",
        ],
        "demos": [],
    },
    "RF-2": {
        "tests": [
            "test_adapters_base.py::test_adapter_exposes_capability",
            "test_adapters_base.py::test_selection_uses_declared_capability",
        ],
        "demos": [],
    },
    "RF-3": {
        "tests": [
            "test_adapters_base.py::test_credentials_select_authenticated_mode",
            "test_guest_adapters.py::test_select_mode_is_authenticated_with_credentials",
            "test_auth_adapters.py::test_authenticated_mode_with_credentials",
        ],
        "demos": [],
    },
    "RF-4": {
        "tests": [
            "test_adapters_base.py::test_guest_mode_without_credentials",
            "test_guest_adapters.py::test_select_mode_is_guest_without_credentials",
            "test_auth_adapters.py::test_guest_mode_without_credentials",
        ],
        "demos": [],
    },
    "RF-5": {
        "tests": [
            "test_adapters_base.py::test_skip_mode_when_auth_required_and_no_credentials",
            "test_adapters_base.py::test_skip_is_controlled_no_error",
            "test_adapters_base.py::test_skip_carries_status_bar_notification",
            "test_auth_adapters.py::test_skip_notification_in_status_bar",
            "test_auth_adapters.py::test_thingiverse_auto_omission_sends_no_http_request",
        ],
        "demos": [],
    },
    # --- M3: búsqueda, fusión y filtrado ---
    "RF-6": {
        "tests": [
            "test_search.py::test_returns_a_page_per_active_adapter",
            "test_search.py::test_search_is_parallel_not_sequential",
        ],
        "demos": [],
    },
    "RF-7": {
        "tests": [
            "test_search.py::test_platform_error_is_omitted_and_rest_continues",
            "test_search.py::test_rate_limit_is_omitted",
            "test_search.py::test_stlh_error_messages_reach_the_notice",
        ],
        "demos": [],
    },
    "RF-8": {
        "tests": [
            "test_models.py::test_model3d_accepts_normalized_payload",
            "test_guest_adapters.py::test_printables_search_normalizes_to_model3d",
            "test_auth_adapters.py::test_cults3d_authenticated_search_normalizes",
        ],
        "demos": [],
    },
    "RF-9": {
        "tests": [
            "test_merge_pagination.py::test_merge_flattens_pages_into_single_model_list",
            "test_merge_pagination.py::test_pagination_splits_in_chunks_of_24",
            "test_merge_pagination.py::test_unified_page_merges_and_paginates",
        ],
        "demos": [],
    },
    "RF-10": {
        "tests": [
            "test_platform_filter.py::test_filter_applies_before_pagination",
            "test_platform_filter.py::test_unified_page_filters_by_active_platform",
        ],
        "demos": [],
    },
    "RF-11": {
        "tests": [
            "test_merge_pagination.py::test_no_results_message_when_empty",
            "test_merge_pagination.py::test_unified_page_of_empty_outcome_triggers_message",
        ],
        "demos": [],
    },
    # --- M6: UI (tests offscreen + demos manuales, constitución nº 4) ---
    "RF-12": {
        "tests": [
            "test_explorer_view.py::test_grid_shows_one_card_per_result_in_order",
            "test_explorer_view.py::test_card_shows_title_author_platform_and_download_button",
            "test_explorer_view.py::test_clicking_next_requests_next_page",
        ],
        "demos": ["demo offscreen T17: cuadrícula de 4 columnas con paginación y miniaturas"],
    },
    "RF-13": {
        "tests": [
            "test_thumbnails.py::test_default_cache_directory_is_platformdirs_cache_dir",
            "test_thumbnails.py::test_cache_stays_within_configured_size_limit",
            "test_thumbnails.py::test_fetch_downloads_once_then_serves_from_cache",
        ],
        "demos": [],
    },
    # --- M4: descargas ---
    "RF-14": {
        "tests": [
            "test_download_queue.py::test_default_concurrency_is_three",
            "test_download_queue.py::test_never_runs_more_than_three_simultaneously",
            "test_download_queue.py::test_waiting_tasks_stay_queued_until_a_slot_frees",
        ],
        "demos": [],
    },
    "RF-15": {
        "tests": [
            "test_downloads_view.py::test_shows_one_row_with_progress_bar_per_task",
            "test_downloads_view.py::test_progress_bar_reflects_each_download_progress",
        ],
        "demos": ["demo offscreen T18: barras de progreso en el gestor de descargas"],
    },
    "RF-16": {
        "tests": [
            "test_download_paths.py::test_full_path_structure",
            "test_download_paths.py::test_substructure_always_present",
            "test_download_paths.py::test_sanitizes_forbidden_characters",
            "test_download_paths.py::test_no_overwrite_adds_unique_suffix",
            "test_config.py::test_default_downloads_root_is_descargas",
        ],
        "demos": [],
    },
    "RF-17": {
        "tests": [
            "test_download_paths.py::test_allowed_extensions_declared",
            "test_download_paths.py::test_check_extension_accepts_allowed",
            "test_download_paths.py::test_check_extension_rejects_others",
            "test_download_paths.py::test_prepare_download_path_rejects_disallowed_extension",
            "test_guest_adapters.py::test_mymimifactory_download_url_without_extension_uses_formats",
        ],
        "demos": [],
    },
    "RF-18": {
        "tests": [
            "test_partial_and_validation.py::test_interrupted_download_discards_partial",
            "test_partial_and_validation.py::test_cancellation_discards_partial",
            "test_partial_and_validation.py::test_retry_after_interruption_succeeds",
        ],
        "demos": [],
    },
    "RF-19": {
        "tests": [
            "test_partial_and_validation.py::test_valid_stl_passes_validation",
            "test_partial_and_validation.py::test_validate_mesh_file_accepts_valid_stl",
            "test_partial_and_validation.py::test_zip_with_valid_meshes_passes",
        ],
        "demos": [],
    },
    "RF-20": {
        "tests": [
            "test_partial_and_validation.py::test_corrupt_stl_marks_failure_and_is_deleted",
            "test_partial_and_validation.py::test_corrupt_download_can_be_retried",
            "test_partial_and_validation.py::test_zip_with_one_corrupt_mesh_fails_and_is_deleted",
            "test_download_wiring.py::test_makerworld_gate_403_shows_failed_row_and_retry_works",
        ],
        "demos": [],
    },
    # --- M5: bóveda de credenciales ---
    "RF-21": {
        "tests": [
            "test_vault.py::test_vault_file_name_is_external_enc",
            "test_vault.py::test_save_and_load_vault_file_roundtrip",
            "test_vault.py::test_wrong_password_cannot_read_saved_vault",
            "test_keyring_and_connection.py::test_keyring_roundtrip_stores_master_password",
        ],
        "demos": [],
    },
    "RF-22": {
        "tests": [
            "test_vault.py::test_encrypt_decrypt_roundtrip_bytes",
            "test_vault.py::test_each_encryption_uses_fresh_salt",
            "test_vault.py::test_ciphertext_leaks_no_plaintext",
            "test_keyring_and_connection.py::test_first_run_creates_encrypted_vault_and_persists",
        ],
        "demos": [],
    },
    "RF-23": {
        "tests": [
            "test_keyring_and_connection.py::test_connection_ok_returns_true",
            "test_keyring_and_connection.py::test_connection_requires_credentials_on_auth_platform",
            "test_keyring_and_connection.py::test_connection_guest_platform_without_credentials",
        ],
        "demos": [],
    },
    "RF-24": {
        "tests": [
            "test_keyring_and_connection.py::test_connection_invalid_credentials_return_false",
            "test_keyring_and_connection.py::test_set_credentials_if_valid_rejects_and_does_not_save",
            "test_keyring_and_connection.py::test_rejected_credentials_keep_previous_valid_one",
        ],
        "demos": [],
    },
    "RF-25": {
        "tests": [
            "test_config.py::test_downloads_root_is_configurable",
            "test_vault_and_navigation.py::test_downloads_root_is_shown_and_changeable",
        ],
        "demos": [],
    },
    "RF-26": {
        "tests": [
            "test_keyring_and_connection.py::test_unlock_prefers_keyring_secret",
            "test_keyring_and_connection.py::test_unlock_falls_back_to_master_password",
            "test_keyring_and_connection.py::test_unlock_with_wrong_master_password",
        ],
        "demos": [],
    },
    "RF-27": {
        "tests": [
            "test_vault.py::test_ciphertext_leaks_no_plaintext",
            "test_vault.py::test_error_messages_do_not_leak_password_or_secret",
            "test_vault_and_navigation.py::test_secret_is_not_displayed_anywhere_in_labels",
        ],
        "demos": [],
    },
    # --- M6: puente Qt/qasync y vistas ---
    "RF-28": {
        "tests": [
            "test_ui_bridge_app.py::test_bridge_schedule_returns_immediately_without_waiting",
            "test_ui_bridge_app.py::test_ui_event_loop_keeps_ticking_while_network_waits",
            "test_ui_bridge_app.py::test_app_starts_and_network_does_not_block_ui",
        ],
        "demos": ["demo offscreen T16/T18: app arranca y la red no bloquea la interfaz"],
    },
    "RF-29": {
        "tests": ["test_ui_bridge_app.py::test_apply_native_theme_does_not_force_style_or_palette"],
        "demos": ["demo manual: tema nativo claro/oscuro del SO (constitución nº 4)"],
    },
    "RF-30": {
        "tests": [
            "test_vault_and_navigation.py::test_main_window_offers_exactly_the_three_spec_views",
            "test_vault_and_navigation.py::test_clicking_nav_buttons_navigates",
        ],
        "demos": ["demo offscreen T18: navegación Explorador/Descargas/Bóveda"],
    },
    # --- M2/M7: errores, degradación y verificación final ---
    "RF-31": {
        "tests": [
            "test_auth_adapters.py::test_connect_error_raises_network_error",
            "test_guest_adapters.py::test_connect_error_raises_network_error",
            "test_keyring_and_connection.py::test_connection_network_error_propagates",
        ],
        "demos": ["demo manual: lanzar sin conexión → estado de error, sin operación útil"],
    },
    "RF-32": {
        "tests": [
            "test_errors.py::test_controlled_degradation_pattern",
            "test_errors.py::test_user_message_is_spanish_not_empty",
            "test_search.py::test_all_platforms_failing_returns_empty_without_raising",
        ],
        "demos": [],
    },
    "RF-33": {
        "tests": [
            "test_build_scripts.py::test_scripts_embed_the_whole_stlhub_package",
            "test_build_scripts.py::test_every_script_requests_standalone_onefile_pyside6",
            "test_build_scripts.py::test_nuitka_is_pinned_in_requirements_at_installed_version",
        ],
        "demos": ["build real ./build/build_linux.sh EXIT=0 + smoke del binario exit=124 (T19)"],
    },
    "RF-34": {
        "tests": [
            "test_light_network.py::test_requirements_contains_no_browser_packages",
            "test_light_network.py::test_source_network_imports_are_exactly_the_allowed_libraries",
            "test_light_network.py::test_source_launches_no_external_processes",
        ],
        "demos": ["grep de requirements.txt sin navegadores (Hecho cuando de T20)"],
    },
    # --- C3: MMF (T27) y MakerWorld (T28/T29) cubiertos; RF-37…39 pendientes ---
    "RF-35": {
        "tests": [
            "test_download_resolving.py::test_page_url_is_resolved_before_downloading",
            "test_download_resolving.py::test_direct_file_url_skips_the_resolver",
            "test_guest_adapters.py::test_mymimifactory_download_request_targets_the_obj_id_endpoint",
            "test_guest_adapters.py::test_mymimifactory_download_follows_302_and_writes_cdn_bytes",
            "test_guest_adapters.py::test_mymimifactory_resolution_reads_the_302_location_by_hand",
            "test_auth_adapters.py::test_makerworld_download_resolves_endpoint_and_writes_file",
            "test_download_worker.py::test_mmf_end_to_end_worker_delivers_validated_mesh",
        ],
        "demos": ["demo en vivo T36: MMF 302→CDN → trimesh 17326 caras (Benchy 84304)"],
    },
    "RF-36": {
        "tests": [
            "test_download_resolving.py::test_disallowed_extension_fails_honestly_in_spanish",
            "test_download_resolving.py::test_empty_link_fails_honestly_in_spanish",
            "test_guest_adapters.py::test_mymimifactory_download_without_location_fails_in_spanish",
            "test_guest_adapters.py::test_mymimifactory_download_rejects_obj_location_before_writing",
            "test_guest_adapters.py::test_mymimifactory_download_rejects_location_without_extension",
            "test_auth_adapters.py::test_makerworld_download_without_url_in_body_fails_honestly",
            "test_auth_adapters.py::test_makerworld_download_endpoint_error_fails_honestly",
            "test_auth_adapters.py::test_makerworld_download_gate_403_explains_login_in_spanish",
            "test_auth_adapters.py::test_makerworld_cdn_denied_or_expired_fails_as_download_error",
            "test_download_wiring.py::test_makerworld_gate_403_shows_failed_row_and_retry_works",
        ],
        "demos": ["demo en vivo T36: gate 403 MW en español, sin archivo ni restos"],
    },
    "RF-37": {
        "tests": [
            "test_auth_adapters.py::test_thingiverse_auto_omission_sends_no_http_request",
            "test_auth_adapters.py::test_thingiverse_search_sends_bearer_token_header",
            "test_auth_adapters.py::test_thingiverse_download_sends_bearer_token_header",
        ],
        "demos": [
            "demo en vivo T36: auto-omisión sin token + 401 NO_TOKEN_PROVIDED "
            "medido; Bearer real pendiente de token del usuario (límite anotado)"
        ],
    },
    "RF-38": {
        "tests": [
            "test_keyring_and_connection.py::test_thingiverse_rejected_token_is_not_saved",
            "test_keyring_and_connection.py::test_thingiverse_valid_token_is_saved",
        ],
        "demos": [],
    },
    "RF-39": {
        "tests": [
            "test_auth_adapters.py::test_thangs_401_omits_with_real_reason_and_rest_intact",
            "test_auth_adapters.py::test_makeronline_error_code_omits_with_real_reason_and_rest_intact",
        ],
        "demos": [],
    },
    "RF-40": {
        "tests": [
            "test_explorer_view.py::test_pagination_is_reachable_by_scrolling_in_1100x720",
            "test_explorer_view.py::test_search_bar_stays_outside_the_scroll_area",
        ],
        "demos": ["demo C4 (T44): ventana 1100×720, scroll hasta ◀/▶ en vivo"],
    },
    "RF-41": {
        "tests": [
            "test_thumbnail_wiring.py::test_production_window_is_built_with_a_real_cache",
            "test_thumbnail_wiring.py::test_run_builds_the_window_through_the_production_helper",
            "test_thumbnail_wiring.py::test_window_without_cache_skips_thumbnail_downloads",
            "test_thumbnail_wiring.py::test_search_populates_the_thumbnail_cache_and_shows_images",
            "test_thumbnail_wiring.py::test_search_paints_grid_before_thumbnails_finish",
            "test_thumbnail_wiring.py::test_same_url_requested_twice_downloads_once",
            "test_thumbnail_wiring.py::test_stale_worker_does_not_paint_on_a_newer_page",
        ],
        "demos": ["demo C4 (T44): miniaturas reales en la ventana 1100×720"],
    },
    "RF-42": {
        "tests": [
            "test_thumbnail_wiring.py::test_thumbnail_unexpected_error_keeps_placeholder_and_emits_no_failed",
            "test_thumbnail_wiring.py::test_thumbnail_http_error_keeps_placeholder_and_view_intact",
            "test_thumbnail_wiring.py::test_thumbnail_non_image_body_shows_placeholder",
            "test_thumbnail_wiring.py::test_mixed_results_paint_ok_cards_and_keep_failed_placeholders",
        ],
        "demos": ["demo C4 (T44): fallos de miniatura → marcador, vista intacta"],
    },
    # RF-43…RF-46: cambio C5 aprobado (2026-12-05), hito M13 — tests REALES de
    # T45 (datos MMF/Printables + campo), T47 (MakerWorld patrón verificado +
    # None de las 5 sin acceso), T48 (icono RF-44) y T49 (apertura RF-45/46).
    "RF-43": {
        "tests": [
            "test_models.py::test_model3d_page_url_defaults_to_none",
            "test_models.py::test_model3d_page_url_roundtrips_in_model_dump",
            "test_guest_adapters.py::test_printables_page_url_is_its_model_page_url",
            "test_guest_adapters.py::test_mymimifactory_page_url_prefers_payload_url_over_absolute_url",
            "test_guest_adapters.py::test_all_adapters_expose_page_url_attribute",
            "test_auth_adapters.py::test_makerworld_page_url_follows_the_verified_pattern",
            "test_auth_adapters.py::test_platforms_without_verified_page_url_get_none",
        ],
        "demos": ["demo C5 (T52): page_url por plataforma (con/sin URL verificada)"],
    },
    "RF-44": {
        "tests": [
            "test_explorer_view.py::test_card_with_page_url_shows_link_button_below_download",
            "test_explorer_view.py::test_card_without_page_url_has_no_link_button",
        ],
        "demos": ["demo C5 (T52): icono «🔗 Abrir página» visible/oculto por tarjeta"],
    },
    "RF-45": {
        "tests": [
            "test_page_open_wiring.py::test_clicking_the_card_link_emits_page_open_requested_with_the_url",
            "test_page_open_wiring.py::test_window_opens_the_page_url_with_the_injected_opener",
        ],
        "demos": ["demo C5 (T52): clic con opener real → la ficha se abre en el navegador"],
    },
    "RF-46": {
        "tests": [
            "test_page_open_wiring.py::test_open_failure_shows_spanish_message_and_keeps_the_view_intact",
            "test_page_open_wiring.py::test_open_failure_raising_is_also_caught",
        ],
        "demos": ["demo C5 (T52): opener falso → mensaje en español, vista intacta"],
    },
    # --- C6: calculadora de precios de impresión (RF-47…RF-63), hito M14 —
    # tests REALES de T54 (núcleo/sanitización), T55 (las 5 fórmulas + IVA),
    # T56 (ventana 2 columnas sin scroll), T57 (botón/recálculo/moneda) y
    # T58 (persistencia en `config.json`).
    "RF-47": {
        "tests": [
            "test_calculator_wiring.py::test_main_window_has_a_calculator_button_after_the_view_buttons",
            "test_calculator_wiring.py::test_clicking_the_calculator_button_opens_the_window_without_touching_the_views",
        ],
        "demos": ["demo C6 (T61): botón «Calculadora» → ventana independiente"],
    },
    "RF-48": {
        "tests": [
            "test_calculator_wiring.py::test_calculator_window_has_two_columns_of_fields",
        ],
        "demos": ["demo C6 (T61): captura de las dos columnas de campos"],
    },
    "RF-49": {
        "tests": [
            "test_calculator_wiring.py::test_calculator_window_allows_scrolling_to_reach_all_content",
            "test_calculator_wiring.py::test_calculator_window_minimum_size_is_1100x720",
            "test_calculator_wiring.py::test_calculator_window_content_is_reachable_by_scrolling_at_minimum_size",
        ],
        "demos": ["demo C6a (T67): ventana 1100×720 con el cuerpo alcanzable desplazando"],
    },
    "RF-50": {
        "tests": [
            "test_calculator_wiring.py::test_editing_a_field_recalculates_the_total_immediately",
        ],
        "demos": ["demo C6 (T61): escribir en un campo actualiza el total"],
    },
    "RF-51": {
        "tests": [
            "test_printing_cost.py::test_time_is_decimal_hours_multiplied_by_copies",
            "test_printing_cost.py::test_copies_below_one_are_clamped_to_one",
        ],
        "demos": [],
    },
    "RF-52": {
        "tests": ["test_printing_cost.py::test_filament_cost_matches_the_source_example"],
        "demos": [],
    },
    "RF-53": {
        "tests": [
            "test_printing_cost.py::test_electricity_cost_matches_the_source_values",
        ],
        "demos": [],
    },
    "RF-54": {
        "tests": ["test_printing_cost.py::test_labor_cost_matches_the_source_values"],
        "demos": [],
    },
    "RF-55": {
        "tests": ["test_printing_cost.py::test_machine_cost_matches_the_source_values"],
        "demos": [],
    },
    "RF-56": {
        "tests": ["test_printing_cost.py::test_final_price_applies_vat_on_the_total"],
        "demos": [],
    },
    "RF-57": {
        "tests": [
            "test_printing_cost.py::test_disabled_sections_are_none_and_excluded_from_the_total",
            "test_calculator_wiring.py::test_disabling_an_optional_section_shows_dash_and_lowers_the_total",
        ],
        "demos": ["demo C6 (T61): desactivar una sección → «—» y total más bajo"],
    },
    "RF-58": {
        "tests": [
            "test_calculator_wiring.py::test_closing_the_calculator_saves_its_values_to_config",
        ],
        "demos": ["demo C6 (T61): cerrar → `config.json` con los valores"],
    },
    "RF-59": {
        "tests": [
            "test_calculator_wiring.py::test_reopening_the_calculator_restores_saved_values",
            "test_calculator_wiring.py::test_app_config_accepts_a_missing_calculator_key",
            "test_calculator_wiring.py::test_corrupt_config_shows_spanish_message_and_opens_with_defaults",
        ],
        "demos": ["demo C6 (T61): reabrir → valores restaurados"],
    },
    "RF-60": {
        "tests": ["test_printing_cost.py::test_zero_inputs_produce_zero_breakdown"],
        "demos": [],
    },
    "RF-61": {
        "tests": [
            "test_printing_cost.py::test_spool_weight_zero_yields_finite_totals_with_a_spanish_message",
            "test_printing_cost.py::test_machine_guards_zero_years_and_zero_daily_usage",
        ],
        "demos": [],
    },
    "RF-62": {
        "tests": [
            "test_printing_cost.py::test_negative_values_are_zeroed_with_a_spanish_message",
            "test_calculator_wiring.py::test_core_messages_are_shown_in_spanish_in_the_window",
        ],
        "demos": [],
    },
    "RF-63": {
        "tests": [
            "test_printing_cost.py::test_print_cost_inputs_default_to_the_usd_source_variant",
            "test_calculator_wiring.py::test_currency_combo_relabels_without_changing_values",
            "test_calculator_wiring.py::test_every_amount_shows_the_selected_currency_code",
            "test_calculator_wiring.py::test_usd_amounts_are_shown_with_the_dollar_symbol",
        ],
        "demos": [
            "demo C6a (T67): importes USD con `$` + código; al cambiar moneda solo cambia el código"
        ],
    },
}


def spec_rf_ids() -> list[str]:
    """RF declarados en la spec, en orden de aparición (`- RF-N: ...`)."""
    text = SPEC.read_text(encoding="utf-8")
    return re.findall(r"^- (RF-\d+):", text, flags=re.MULTILINE)


def collected_node_ids() -> set[str]:
    """Node ids reales de la suite (fichero::función, con parametrizaciones)."""
    out = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-o", "addopts="],
        capture_output=True,
        text=True,
        check=True,
        cwd=ROOT,
    )
    nodes: set[str] = set()
    module = None
    for line in out.stdout.splitlines():
        stripped = line.strip()
        if stripped.startswith("<Module "):
            module = stripped.removeprefix("<Module ").removesuffix(">")
        elif stripped.startswith("<Function ") and module:
            func = stripped.removeprefix("<Function ").removesuffix(">")
            nodes.add(f"{module}::{func}")
    return nodes


def test_spec_declares_exactly_rf_1_through_rf_63():
    """La spec sigue declarando los 63 RF en orden (base del recorrido).

    RF-43…RF-46 llegaron con el cambio C5 (spec aprobada 2026-12-05) y
    RF-47…RF-63 con el cambio C6 (spec aprobada 2026-12-07, hito M14); desde
    T50/T59 sus entradas en `RF_COVERAGE` apuntan a tests REALES.
    """
    assert spec_rf_ids() == [f"RF-{n}" for n in range(1, 64)]


def test_every_rf_has_at_least_one_test_or_demo():
    """Hecho cuando de T21: cada RF tiene test O demo asociado."""
    assert set(RF_COVERAGE) == set(spec_rf_ids())
    without_evidence = [
        rf
        for rf, coverage in RF_COVERAGE.items()
        if not coverage["tests"] and not coverage["demos"]
    ]
    assert not without_evidence, f"RF sin evidencia: {without_evidence}"


def test_every_mapped_test_exists_in_the_suite():
    """Todo node id del mapa está realmente colectado por pytest (no huérfanos)."""
    nodes = collected_node_ids()
    missing = []
    for rf, coverage in RF_COVERAGE.items():
        for mapped in coverage["tests"]:
            match = any(
                node == mapped or node.startswith(f"{mapped}[") for node in nodes
            )
            if not match:
                missing.append(f"{rf} → {mapped}")
    assert not missing, f"Tests referenciados que no existen: {missing}"


def test_ruff_check_reports_no_errors():
    """Hecho cuando de T21: `ruff check` sin errores (AGENTS.md)."""
    result = subprocess.run(
        [sys.executable, "-m", "ruff", "check", "."],
        capture_output=True,
        text=True,
        cwd=ROOT,
    )
    assert result.returncode == 0, result.stdout + result.stderr


# ---------- T35 (C3): validación final — criterios codificados como test ----------

C3_RANGE = range(35, 40)
# Armado por concatenación: un grep literal de este fichero NO debe confundir
# el código del test con un marcador real dentro de RF_COVERAGE.
PENDING_C3_MARKER = "[PENDIENTE " + "C3]"


def test_no_c3_pending_markers_left():
    """Hecho cuando de T35: NINGÚN marcador de C3 pendiente en RF_COVERAGE."""
    pending = [
        f"{rf} → {entry}"
        for rf, coverage in RF_COVERAGE.items()
        for entry in [*coverage["tests"], *coverage["demos"]]
        if PENDING_C3_MARKER in entry
    ]
    assert not pending, f"Marcadores de C3 sin cerrar: {pending}"


def test_c3_rfs_have_real_tests_not_only_demos():
    """Hecho cuando de T35: RF-35…RF-39 cada uno con test REAL identificado."""
    without = [f"RF-{n}" for n in C3_RANGE if not RF_COVERAGE[f"RF-{n}"]["tests"]]
    assert not without, f"RF del C3 sin tests reales: {without}"


def test_suite_has_not_regressed_below_the_c3_baseline():
    """T35: sin regresiones sobre la línea base de 386 tests (plan)."""
    assert len(collected_node_ids()) >= 386


# ---------- T43 (C4): validación final — criterios codificados como test ----------

C4_RANGE = range(40, 43)
# Armado por concatenación: un grep literal de este fichero NO debe confundir
# el código del test con un marcador real dentro de RF_COVERAGE.
PENDING_C4_MARKER = "[PENDIENTE " + "C4]"
C4_BASELINE = 421  # suite al cerrar T42 (C4): 421 tests antes de las guardias


def test_no_c4_pending_markers_left():
    """Hecho cuando de T43: NINGÚN marcador de C4 pendiente en RF_COVERAGE."""
    pending = [
        f"{rf} → {entry}"
        for rf, coverage in RF_COVERAGE.items()
        for entry in [*coverage["tests"], *coverage["demos"]]
        if PENDING_C4_MARKER in entry
    ]
    assert not pending, f"Marcadores de C4 sin cerrar: {pending}"


def test_c4_rfs_have_real_tests_not_only_demos():
    """Hecho cuando de T43: RF-40…RF-42 cada uno con test REAL identificado."""
    without = [f"RF-{n}" for n in C4_RANGE if not RF_COVERAGE[f"RF-{n}"]["tests"]]
    assert not without, f"RF del C4 sin tests reales: {without}"


def test_suite_has_not_regressed_below_the_c4_baseline():
    """T43: sin regresiones sobre la línea base de 421 tests (plan C4)."""
    assert len(collected_node_ids()) >= C4_BASELINE


# ---------- T50 (C5): cobertura RF-43…RF-46 — criterios codificados como test ----------

C5_RANGE = range(43, 47)
# Armado por concatenación: un grep literal de este fichero NO debe confundir
# el código del test con un marcador real dentro de RF_COVERAGE.
PENDING_C5_MARKER = "[PENDIENTE " + "C5]"
C5_BASELINE = 437  # suite al cerrar T44 (C4): 437 tests antes del hito C5


def test_no_c5_pending_markers_left():
    """Hecho cuando de T50: NINGÚN marcador de C5 pendiente en RF_COVERAGE."""
    pending = [
        f"{rf} → {entry}"
        for rf, coverage in RF_COVERAGE.items()
        for entry in [*coverage["tests"], *coverage["demos"]]
        if PENDING_C5_MARKER in entry
    ]
    assert not pending, f"Marcadores de C5 sin cerrar: {pending}"


def test_c5_rfs_have_real_tests_not_only_demos():
    """Hecho cuando de T50: RF-43…RF-46 cada uno con test REAL identificado."""
    without = [f"RF-{n}" for n in C5_RANGE if not RF_COVERAGE[f"RF-{n}"]["tests"]]
    assert not without, f"RF del C5 sin tests reales: {without}"


def test_suite_has_not_regressed_below_the_c5_baseline():
    """T50: sin regresiones sobre la línea base de 437 tests (plan C5)."""
    assert len(collected_node_ids()) >= C5_BASELINE


# ---------- T59 (C6): cobertura RF-47…RF-63 — criterios codificados como test ----------

C6_RANGE = range(47, 64)
# Armado por concatenación: un grep literal de este fichero NO debe confundir
# el código del test con un marcador real dentro de RF_COVERAGE.
PENDING_C6_MARKER = "[PENDIENTE " + "C6]"
C6_BASELINE = 464  # suite al cerrar T53 (C5): 464 tests (462 + 2 heredados C6)


def test_no_c6_pending_markers_left():
    """Hecho cuando de T59: NINGÚN marcador de C6 pendiente en RF_COVERAGE."""
    pending = [
        f"{rf} → {entry}"
        for rf, coverage in RF_COVERAGE.items()
        for entry in [*coverage["tests"], *coverage["demos"]]
        if PENDING_C6_MARKER in entry
    ]
    assert not pending, f"Marcadores de C6 sin cerrar: {pending}"


def test_c6_rfs_have_real_tests_not_only_demos():
    """Hecho cuando de T59: RF-47…RF-63 cada uno con test REAL identificado."""
    without = [f"RF-{n}" for n in C6_RANGE if not RF_COVERAGE[f"RF-{n}"]["tests"]]
    assert not without, f"RF del C6 sin tests reales: {without}"


def test_suite_has_not_regressed_below_the_c6_baseline():
    """T59: sin regresiones sobre la línea base de 464 tests (plan C6)."""
    assert len(collected_node_ids()) >= C6_BASELINE


# ---------- T65 (C6a): suelo y cobertura de la enmienda C6a ----------

C6A_BASELINE = 496  # suite al cerrar C6 (T62): 496 tests, verificada 2026-12-08


def test_suite_has_not_regressed_below_the_c6a_baseline():
    """T65: sin regresiones sobre la línea base de 496 tests (plan C6a)."""
    assert len(collected_node_ids()) >= C6A_BASELINE
