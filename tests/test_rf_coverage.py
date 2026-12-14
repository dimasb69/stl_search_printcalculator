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
# Armado por concatenación: un grep literal de este fichero NO debe confundir
# el código del test con un marcador real dentro de RF_COVERAGE.
PENDING_C8_MARKER = "[PENDIENTE " + "C8]"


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
            "test_explorer_view.py::test_card_shows_title_author_platform_without_download_controls",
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
            "test_vault_and_navigation.py::test_main_window_offers_exactly_the_two_spec_views",
            "test_vault_and_navigation.py::test_clicking_nav_buttons_navigates",
        ],
        "demos": ["demo offscreen T18: navegación Explorador/Bóveda (C8)"],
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
    "RF-37": {
        "tests": [
            "test_auth_adapters.py::test_thingiverse_auto_omission_sends_no_http_request",
            "test_auth_adapters.py::test_thingiverse_search_sends_bearer_token_header",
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
            "test_explorer_view.py::test_card_with_page_url_shows_link_button_below_the_thumbnail",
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
    # --- C8: baja del flujo de descargas + zoom de miniaturas (M16) ---
    "RF-64": {
        "tests": [
            "test_zoom_window.py::test_clicking_a_thumbnail_with_a_cached_image_opens_the_zoom_window",
            "test_zoom_window.py::test_thumbnail_without_image_does_not_open_the_zoom_window",
            "test_zoom_window.py::test_zoom_fits_the_image_at_the_largest_possible_size_keeping_aspect",
            "test_zoom_window.py::test_opening_another_thumbnail_reuses_a_single_zoom_window",
            "test_zoom_window.py::test_clicking_a_thumbnail_does_not_change_the_grid_or_pagination",
        ],
        "demos": [],
    },
    "RF-65": {
        "tests": [
            "test_zoom_window.py::test_mouse_wheel_zooms_in_and_out_within_the_limits",
        ],
        "demos": [],
    },
    "RF-66": {
        "tests": [
            "test_zoom_window.py::test_dragging_the_image_pans_it",
        ],
        "demos": [],
    },
    "RF-67": {
        "tests": [
            "test_zoom_window.py::test_escape_closes_the_zoom_window_and_the_explorer_stays_usable",
            "test_zoom_window.py::test_close_button_closes_the_zoom_window",
        ],
        "demos": [],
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


def test_spec_declares_exactly_rf_1_through_rf_67_minus_the_c8_gaps():
    """La spec declara los 57 RF vigentes tras el cambio C8 (base del recorrido).

    El cambio C8 (spec aprobada 2026-12-11) **borró 10 RF sin renumerar**:
    RF-14…RF-20 (cola/gestor/rutas/validación de descargas), RF-25 (ruta de
    descargas en la Bóveda) y RF-35/RF-36 (resolución de fichero MMF/MakerWorld).
    RF-64…RF-67 (zoom de miniaturas) entran como RF nuevos vigentes.
    """
    gaps = set(range(14, 21)) | {25, 35, 36}
    assert spec_rf_ids() == [
        f"RF-{n}" for n in range(1, 68) if n not in gaps
    ]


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

# RF-35 y RF-36 fueron eliminadas de la spec por el cambio C8 (2026-12-11,
# baja del flujo de descargas) → el guardia del C3 cubre ahora RF-37…RF-39.
C3_RANGE = range(37, 40)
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
    """Hecho cuando de T35: RF-37…RF-39 cada uno con test REAL identificado."""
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
# C4_BASELINE DEROGADO por C8 (2026-12-11): la caída a 392 tests es la baja
# de spec aprobada (borrado de 116 tests de descargas), no una regresión.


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


# ---------- T50 (C5): cobertura RF-43…RF-46 — criterios codificados como test ----------

C5_RANGE = range(43, 47)
# Armado por concatenación: un grep literal de este fichero NO debe confundir
# el código del test con un marcador real dentro de RF_COVERAGE.
PENDING_C5_MARKER = "[PENDIENTE " + "C5]"
# C5_BASELINE DEROGADO por C8 (2026-12-11): ver comentario de C4_BASELINE.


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


# ---------- T59 (C6): cobertura RF-47…RF-63 — criterios codificados como test ----------

C6_RANGE = range(47, 64)
# Armado por concatenación: un grep literal de este fichero NO debe confundir
# el código del test con un marcador real dentro de RF_COVERAGE.
PENDING_C6_MARKER = "[PENDIENTE " + "C6]"
# C6_BASELINE DEROGADO por C8 (2026-12-11): ver comentario de C4_BASELINE.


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


# ---------- T65 (C6a): suelo y cobertura de la enmienda C6a ----------

# C6A_BASELINE DEROGADO por C8 (2026-12-11): ver comentario de C4_BASELINE.
# El suelo que SÍ se mantiene es el de C3 (386), intacto en su sección.


# ---------- T68 (C8): cobertura de la baja de descargas + zoom ----------

C8_RANGE = range(64, 68)  # RF-64…RF-67 (zoom): tests en T69


def test_no_c8_pending_markers_left():
    """T69: NINGÚN marcador de C8 pendiente en RF_COVERAGE (nace en verde)."""
    pending = [
        f"{rf} → {entry}"
        for rf, coverage in RF_COVERAGE.items()
        for entry in [*coverage["tests"], *coverage["demos"]]
        if PENDING_C8_MARKER in entry
    ]
    assert not pending, f"Marcadores de C8 sin cerrar: {pending}"


def test_c8_rfs_have_real_tests_not_only_demos():
    """T69: RF-64…RF-67 cada uno con test REAL identificado (nace en verde)."""
    without = [f"RF-{n}" for n in C8_RANGE if not RF_COVERAGE[f"RF-{n}"]["tests"]]
    assert not without, f"RF del C8 sin tests reales: {without}"


# Recuento medido en T70: 506 − 120 tests de descargas borrados (93 en 7
# ficheros dedicados + 27 en 26 funciones compartidas; la de CDN MW estaba
# parametrizada ×2) + 1 suelo propio = 387. Caída autorizada por la baja C8:
# tests eliminados por spec aprobada, no regresión. Suelo C3 (386) intacto.
C8_BASELINE = 387


def test_suite_has_not_regressed_below_the_c8_baseline():
    """T70: sin regresiones sobre la línea base de 387 tests (plan C8)."""
    assert len(collected_node_ids()) >= C8_BASELINE
