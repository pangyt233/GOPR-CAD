"""Fixed evaluation case parameters."""

CASES = {
    "D001": {
        "module": "pedestal_family",
        "arguments": ["square_pedestal", {"G02": "side_blind", "G03": "foot_counter"}],
    },
    "D002": {
        "module": "thread_family",
        "arguments": [
            "double_thread_rod",
            {"G02": "chamfer", "G03": "through", "G04": "relief"},
        ],
    },
    "D003": {
        "module": "bush_family",
        "arguments": ["plain_bush", {"G02": "groove_a", "G03": "radial_flat"}],
    },
    "D004": {
        "module": "shaft_family",
        "arguments": [
            "shoulder",
            {
                "G02": "counter_b",
                "G03": "groove_rect",
                "G05": "flat",
                "G06": "outer_chamfer",
            },
        ],
    },
    "D005": {
        "module": "contact_foot_family",
        "arguments": [{"G02": "gland", "G03": "flat"}],
    },
    "D006": {
        "module": "angle_support_family",
        "arguments": [{"G02": "rib_pair", "G03": "base_fix"}],
    },
    "D007": {
        "module": "rectangular_plate_family",
        "arguments": ["rect_plate", {"G02": "cavity", "G03": "pair", "G04": "corners"}],
    },
    "D008": {
        "module": "post_pair_family",
        "arguments": ["two_post_bridge", {"G02": "under_blind"}],
    },
    "D009": {
        "module": "thread_family",
        "arguments": ["threaded_bush", {"G02": "internal_groove", "G04": "locating"}],
    },
    "D010": {
        "module": "bush_family",
        "arguments": [
            "taper_sleeve",
            {
                "G02": "groove_a",
                "G03": "groove_b",
                "G05": "chamfer_a",
                "G06": "round_b",
            },
        ],
    },
    "D011": {
        "module": "guide_bar_family",
        "arguments": [
            "round_bar",
            {"G02": "drill", "G03": "parallel", "G04": "bevel", "G05": "groove"},
        ],
    },
    "D012": {
        "module": "shaft_family",
        "arguments": [
            "double_journal",
            {
                "G02": "blind_a",
                "G03": "groove_rect",
                "G05": "flat_pair",
                "G07": "outer_round",
            },
        ],
    },
    "D013": {
        "module": "rectangular_plate_family",
        "arguments": ["one_round_plate", {"G02": "short_pair"}],
    },
    "D014": {
        "module": "rectangular_plate_family",
        "arguments": ["capsule_plate", {"G02": "recess", "G04": "capsule_offset"}],
    },
    "D015": {"module": "cap_family", "arguments": ["taper_contact", {"G02": "blind"}]},
    "D016": {
        "module": "rectangular_plate_family",
        "arguments": ["one_round_plate", {"G02": "vslot", "G04": "short_pair"}],
    },
    "D017": {
        "module": "pedestal_family",
        "arguments": ["round_pedestal", {"G02": "boss_socket", "G03": "foot_counter"}],
    },
    "D018": {
        "module": "contact_foot_family",
        "arguments": [{"G02": "fixings", "G03": "fillet"}],
    },
    "D019": {
        "module": "rectangular_plate_family",
        "arguments": ["capsule_plate", {"G02": "vslot", "G04": "capsule_pair"}],
    },
    "D020": {
        "module": "thread_family",
        "arguments": [
            "hex_thread_bush",
            {"G02": "bore_chamfer", "G03": "locating", "G04": "oil"},
        ],
    },
    "D021": {
        "module": "bush_family",
        "arguments": [
            "double_flange",
            {"G02": "round_b", "G03": "arc_b", "G04": "gland", "G05": "fix_b"},
        ],
    },
    "D022": {
        "module": "shaft_family",
        "arguments": [
            "double_journal",
            {
                "G02": "sink_a",
                "G03": "groove_rect",
                "G05": "flat_pair",
                "G07": "outer_chamfer",
            },
        ],
    },
    "D023": {
        "module": "guide_bar_family",
        "arguments": ["round_bar", {"G02": "blind", "G03": "drill"}],
    },
    "D024": {
        "module": "pedestal_family",
        "arguments": ["square_pedestal", {"G02": "boss_socket", "G03": "foot_step"}],
    },
    "D025": {
        "module": "post_pair_family",
        "arguments": [
            "double_boss_pedestal",
            {"G02": "ported", "G03": "fixings", "G04": "under_recess"},
        ],
    },
    "D026": {
        "module": "post_pair_family",
        "arguments": ["asym_bosses", {"G02": "mixed", "G03": "cross_slot"}],
    },
    "D027": {
        "module": "post_pair_family",
        "arguments": ["offset_locator", {"G02": "mixed", "G03": "round_corners"}],
    },
    "D028": {
        "module": "pedestal_family",
        "arguments": [
            "hex_pedestal",
            {"G02": "boss_counter", "G03": "side_blind", "G04": "foot_step"},
        ],
    },
    "D029": {
        "module": "contact_foot_family",
        "arguments": [{"G02": "square", "G03": "fillet"}],
    },
    "D030": {
        "module": "housing_family",
        "arguments": [{"G02": "side_port", "G03": "edge_round"}],
    },
    "D031": {
        "module": "tray_family",
        "arguments": [{"G02": "floor_hole", "G03": "side"}],
    },
    "D032": {
        "module": "pedestal_family",
        "arguments": ["tapered_pedestal", {"G02": "boss_drill", "G03": "foot_slots"}],
    },
    "D033": {
        "module": "rectangular_plate_family",
        "arguments": [
            "keyed_rail",
            {
                "G02": "side_pair",
                "G03": "keyed_end_holes",
                "G04": "bar_under",
                "G05": "corners",
            },
        ],
    },
    "D034": {
        "module": "pedestal_family",
        "arguments": [
            "round_pedestal",
            {"G02": "boss_radial", "G03": "foot_fixings", "G04": "foot_fillet"},
        ],
    },
    "D035": {
        "module": "post_pair_family",
        "arguments": ["two_post_bridge", {"G02": "fixings", "G03": "round_corners"}],
    },
    "D036": {
        "module": "rectangular_plate_family",
        "arguments": [
            "hex_disc",
            {"G02": "cavity", "G03": "polar_counter_hex", "G04": "annulus"},
        ],
    },
    "D037": {
        "module": "guide_bar_family",
        "arguments": [
            "round_bar",
            {"G02": "drill", "G03": "orthogonal", "G04": "bevel"},
        ],
    },
    "D038": {
        "module": "cap_family",
        "arguments": ["round_contact", {"G02": "blind", "G03": "bevel", "G04": "flat"}],
    },
    "D039": {
        "module": "pedestal_family",
        "arguments": [
            "square_pedestal",
            {
                "G02": "boss_drill",
                "G03": "side_blind",
                "G04": "foot_recess",
                "G05": "foot_fillet",
            },
        ],
    },
    "D040": {
        "module": "guide_bar_family",
        "arguments": ["hex_bar", {"G02": "blind", "G03": "parallel", "G04": "bevel"}],
    },
    "D041": {
        "module": "thread_family",
        "arguments": ["threaded_bush", {"G02": "locating", "G03": "oil"}],
    },
    "D042": {
        "module": "bush_family",
        "arguments": [
            "hex_bush",
            {"G02": "groove_a", "G03": "round_b", "G04": "radial", "G05": "locating"},
        ],
    },
    "D043": {
        "module": "angle_support_family",
        "arguments": [{"G02": "rib_pair", "G03": "base_slot"}],
    },
    "D044": {
        "module": "rectangular_plate_family",
        "arguments": [
            "round_end_stop",
            {
                "G02": "side_pair",
                "G03": "round_bar_end_holes",
                "G04": "bar_under",
                "G05": "end_fillet",
            },
        ],
    },
    "D045": {
        "module": "cap_family",
        "arguments": [
            "cap_range",
            {"G02": "blind", "G03": "gland", "G04": "bevel", "G05": "flat"},
        ],
    },
    "D046": {
        "module": "rectangular_plate_family",
        "arguments": [
            "rect_plate",
            {"G02": "cavity", "G03": "offset", "G04": "rebate"},
        ],
    },
    "D047": {
        "module": "thread_family",
        "arguments": [
            "hex_thread_bush",
            {"G02": "internal_groove", "G04": "bore_chamfer", "G05": "oil"},
        ],
    },
    "D048": {
        "module": "cap_family",
        "arguments": ["hex_contact", {"G02": "counter", "G03": "gland"}],
    },
    "D049": {
        "module": "bush_family",
        "arguments": [
            "flanged_bush",
            {
                "G02": "groove_b",
                "G04": "round_b",
                "G05": "flats",
                "G07": "flange_rim_ring/6/5/5",
            },
        ],
    },
    "D050": {
        "module": "shaft_family",
        "arguments": [
            "taper_nose",
            {"G02": "counter_b", "G03": "groove_v", "G05": "outer_chamfer"},
        ],
    },
    "D051": {
        "module": "thread_family",
        "arguments": [
            "double_thread_rod",
            {"G02": "blind", "G03": "flats", "G05": "relief"},
        ],
    },
    "D052": {
        "module": "rectangular_plate_family",
        "arguments": [
            "round_disc",
            {"G02": "vslot", "G04": "annulus", "G05": "rim_chamfer", "G06": "margin"},
        ],
    },
    "D053": {
        "module": "rectangular_plate_family",
        "arguments": ["rail_range", {"G02": "rail_slot", "G03": "rail_rebate"}],
    },
    "D054": {
        "module": "pedestal_family",
        "arguments": [
            "pedestal_range",
            {
                "G02": "boss_margin_bore/10/12/6",
                "G04": "boss_flat",
                "G05": "foot_fillet",
            },
        ],
    },
    "D055": {
        "module": "shaft_family",
        "arguments": [
            "shoulder",
            {
                "G02": "counter_b",
                "G03": "groove_round",
                "G04": "groove_v",
                "G06": "flat",
            },
        ],
    },
    "D056": {
        "module": "thread_family",
        "arguments": [
            "thread_shouldered",
            {"G02": "chamfer", "G03": "flats", "G05": "relief"},
        ],
    },
    "D057": {
        "module": "bush_family",
        "arguments": [
            "double_flange",
            {"G02": "round_b", "G03": "flats", "G05": "flange_rim_ring/6/5/5"},
        ],
    },
    "D058": {
        "module": "rectangular_plate_family",
        "arguments": ["rect_plate", {"G02": "vslot", "G04": "ledge"}],
    },
    "D059": {
        "module": "shaft_family",
        "arguments": ["journal", {"G02": "blind_b", "G04": "groove_v"}],
    },
    "D060": {
        "module": "thread_family",
        "arguments": [
            "thread_stud",
            {"G02": "chamfer", "G03": "flats", "G05": "relief", "G06": "arc"},
        ],
    },
    "T001": {
        "module": "rectangular_plate_family",
        "arguments": [
            "round_disc",
            {"G02": "cavity", "G03": "rim_chamfer", "G04": "margin"},
        ],
    },
    "T002": {
        "module": "pedestal_family",
        "arguments": [
            "round_pedestal",
            {"G02": "boss_groove", "G03": "foot_counter", "G04": "foot_fillet"},
        ],
    },
    "T003": {
        "module": "post_pair_family",
        "arguments": [
            "double_boss_pedestal",
            {"G02": "mixed_blind", "G03": "side_slots", "G04": "under_recess"},
        ],
    },
    "T004": {
        "module": "spline_family",
        "arguments": [
            "splined_collar",
            {"G02": "internal_groove", "G04": "bore_chamfer", "G05": "index"},
        ],
    },
    "T005": {
        "module": "bush_family",
        "arguments": [
            "hex_bush",
            {
                "G02": "groove_a",
                "G03": "chamfer_pair",
                "G04": "radial",
                "G05": "locating",
            },
        ],
    },
    "T006": {
        "module": "shaft_family",
        "arguments": [
            "hex_drive",
            {
                "G02": "blind_b",
                "G04": "groove_rect",
                "G06": "flat",
                "G07": "outer_round",
            },
        ],
    },
    "T007": {
        "module": "rectangular_plate_family",
        "arguments": ["one_round_plate", {"G02": "vslot"}],
    },
    "T008": {
        "module": "rectangular_plate_family",
        "arguments": ["round_end_stop", {"G02": "side_pair", "G03": "end_fillet"}],
    },
    "T009": {
        "module": "pedestal_family",
        "arguments": ["hex_pedestal", {"G02": "side_blind", "G03": "foot_fillet"}],
    },
    "T010": {
        "module": "thread_family",
        "arguments": ["hex_thread_bush", {"G02": "internal_groove", "G04": "oil"}],
    },
    "T011": {
        "module": "bush_family",
        "arguments": [
            "flanged_bush",
            {"G02": "groove_b", "G04": "chamfer_a", "G05": "radial"},
        ],
    },
    "T012": {
        "module": "shaft_family",
        "arguments": [
            "taper_nose",
            {"G02": "counter_b", "G03": "groove_rect", "G05": "flat_bore"},
        ],
    },
    "T013": {
        "module": "rectangular_plate_family",
        "arguments": ["hex_disc", {"G02": "polar_hex", "G03": "annulus"}],
    },
    "T014": {
        "module": "rectangular_plate_family",
        "arguments": ["keyed_rail", {"G02": "bar_under"}],
    },
    "T015": {
        "module": "post_pair_family",
        "arguments": [
            "offset_locator",
            {"G02": "mixed_square", "G03": "top_recess", "G04": "round_corners"},
        ],
    },
    "T016": {
        "module": "spline_family",
        "arguments": ["spline_length_range", {"G02": "relief"}],
    },
    "T017": {
        "module": "pedestal_family",
        "arguments": [
            "round_pedestal",
            {"G02": "boss_groove", "G03": "foot_slots", "G04": "foot_fillet"},
        ],
    },
    "T018": {
        "module": "rectangular_plate_family",
        "arguments": ["rail_range", {"G02": "rail_under"}],
    },
    "T019": {
        "module": "rectangular_plate_family",
        "arguments": ["capsule_plate", {"G02": "cavity"}],
    },
    "T020": {
        "module": "post_pair_family",
        "arguments": [
            "asym_bosses",
            {"G02": "through_pair", "G03": "cross_slot", "G04": "round_corners"},
        ],
    },
    "T021": {
        "module": "pedestal_family",
        "arguments": ["tapered_pedestal", {"G02": "foot_slots", "G03": "under_socket"}],
    },
    "T022": {
        "module": "bush_family",
        "arguments": [
            "plain_bush",
            {"G02": "groove_a", "G03": "round_b", "G04": "flat", "G05": "gland"},
        ],
    },
    "T023": {
        "module": "rectangular_plate_family",
        "arguments": ["keyed_rail", {"G02": "bar_rebate"}],
    },
    "T024": {
        "module": "shaft_family",
        "arguments": [
            "hex_drive",
            {
                "G02": "counter_b",
                "G03": "groove_rect",
                "G05": "groove_round",
                "G06": "outer_round",
            },
        ],
    },
    "T025": {
        "module": "angle_support_family",
        "arguments": [{"G02": "base_fix", "G03": "wall_pair", "G04": "under_pocket"}],
    },
    "T026": {
        "module": "post_pair_family",
        "arguments": ["asym_bosses", {"G02": "under_blind", "G03": "rebate"}],
    },
    "T027": {
        "module": "rectangular_plate_family",
        "arguments": ["one_round_plate", {"G02": "short_rect_pattern"}],
    },
    "T028": {
        "module": "thread_family",
        "arguments": ["thread_stud", {"G02": "cross", "G03": "arc"}],
    },
    "T029": {
        "module": "shaft_family",
        "arguments": [
            "shoulder",
            {
                "G02": "drill",
                "G03": "blind_b",
                "G05": "flat_bore",
                "G08": "outer_chamfer",
            },
        ],
    },
    "T030": {
        "module": "bush_family",
        "arguments": [
            "taper_sleeve",
            {
                "G02": "groove_a",
                "G03": "groove_b",
                "G05": "chamfer_pair",
                "G06": "counter_a",
            },
        ],
    },
    "T031": {
        "module": "rectangular_plate_family",
        "arguments": [
            "round_end_stop",
            {"G02": "side_pair", "G03": "round_bar_end_holes", "G04": "bar_rebate"},
        ],
    },
    "T032": {
        "module": "cap_family",
        "arguments": ["cap_range", {"G02": "square", "G03": "gland", "G04": "bevel"}],
    },
    "T033": {
        "module": "spline_family",
        "arguments": [
            "splined_arbor",
            {"G02": "blind", "G03": "chamfer", "G04": "flat_bore"},
        ],
    },
    "T034": {
        "module": "rectangular_plate_family",
        "arguments": ["capsule_plate", {"G02": "vslot"}],
    },
    "T035": {"module": "guide_bar_family", "arguments": ["hex_bar", {"G02": "drill"}]},
    "T036": {"module": "cap_family", "arguments": ["taper_contact", {"G02": "square"}]},
    "T037": {
        "module": "housing_family",
        "arguments": [{"G02": "floor_blind", "G03": "rim_counter"}],
    },
    "T038": {
        "module": "thread_family",
        "arguments": ["thread_shouldered", {"G02": "chamfer", "G03": "flat_bore"}],
    },
    "T039": {
        "module": "shaft_family",
        "arguments": [
            "journal",
            {
                "G02": "groove_round",
                "G03": "groove_v",
                "G05": "flat_pair",
                "G07": "outer_chamfer",
            },
        ],
    },
    "T040": {
        "module": "bush_family",
        "arguments": [
            "double_flange",
            {"G02": "groove_b", "G04": "flat", "G05": "arc_b", "G06": "fix_b"},
        ],
    },
    "T041": {
        "module": "fit_range_family",
        "arguments": [{"G02": "groove", "G04": "flats"}],
    },
    "T042": {
        "module": "rectangular_plate_family",
        "arguments": ["hex_disc", {"G02": "cavity", "G03": "polar_counter_hex"}],
    },
    "T043": {
        "module": "shaft_family",
        "arguments": [
            "hex_drive",
            {
                "G02": "sink_a",
                "G03": "counter_b",
                "G04": "groove_round",
                "G05": "flat_bore",
            },
        ],
    },
    "T044": {
        "module": "spline_family",
        "arguments": ["splined_collar", {"G02": "internal_groove", "G04": "oil"}],
    },
    "T045": {
        "module": "housing_family",
        "arguments": [
            {
                "G02": "floor_pair",
                "G03": "side_port",
                "G04": "rim_counter",
                "G05": "edge_round",
            }
        ],
    },
    "T046": {
        "module": "tray_family",
        "arguments": [{"G02": "floor_hole", "G03": "side", "G04": "gland"}],
    },
    "T047": {
        "module": "shaft_family",
        "arguments": ["double_journal", {"G02": "groove_rect", "G04": "radial"}],
    },
    "T048": {
        "module": "contact_foot_family",
        "arguments": [{"G02": "square", "G03": "fixings", "G04": "fillet"}],
    },
    "T049": {
        "module": "spline_family",
        "arguments": ["spline_length_range", {"G02": "relief", "G04": "flats"}],
    },
    "T050": {
        "module": "post_pair_family",
        "arguments": [
            "double_boss_pedestal",
            {"G02": "ported", "G03": "fixings", "G04": "round_corners"},
        ],
    },
    "T051": {
        "module": "bush_family",
        "arguments": [
            "hex_bush",
            {"G02": "round_b", "G03": "radial", "G04": "locating"},
        ],
    },
    "T052": {
        "module": "shaft_family",
        "arguments": [
            "journal",
            {"G02": "blind_b", "G04": "groove_round", "G05": "flat_bore"},
        ],
    },
    "T053": {
        "module": "rectangular_plate_family",
        "arguments": [
            "round_end_stop",
            {"G02": "round_bar_end_holes", "G03": "bar_under", "G04": "end_fillet"},
        ],
    },
    "T054": {
        "module": "angle_support_family",
        "arguments": [{"G02": "rib_pair", "G03": "base_slot", "G04": "wall_hole"}],
    },
    "T055": {
        "module": "pedestal_family",
        "arguments": ["round_pedestal", {"G02": "boss_radial", "G03": "foot_fixings"}],
    },
    "T056": {
        "module": "shaft_family",
        "arguments": [
            "taper_nose",
            {
                "G02": "blind_a",
                "G03": "blind_b",
                "G05": "flat_bore",
                "G08": "outer_round",
            },
        ],
    },
    "T057": {
        "module": "fit_range_family",
        "arguments": [{"G02": "radial", "G03": "groove"}],
    },
    "T058": {
        "module": "pedestal_family",
        "arguments": ["hex_pedestal", {"G02": "boss_counter", "G03": "foot_step"}],
    },
    "T059": {
        "module": "guide_bar_family",
        "arguments": [
            "round_bar",
            {"G02": "drill", "G03": "orthogonal", "G04": "groove"},
        ],
    },
    "T060": {
        "module": "rectangular_plate_family",
        "arguments": ["rect_plate", {"G02": "cavity", "G03": "pattern"}],
    },
    "T061": {
        "module": "spline_family",
        "arguments": [
            "splined_collar",
            {"G02": "internal_groove", "G04": "locating", "G05": "oil"},
        ],
    },
    "T062": {
        "module": "rectangular_plate_family",
        "arguments": [
            "keyed_rail",
            {"G02": "side_pair", "G03": "bar_under", "G04": "corners"},
        ],
    },
    "T063": {
        "module": "post_pair_family",
        "arguments": [
            "offset_locator",
            {"G02": "mixed", "G03": "cross_slot", "G04": "round_corners"},
        ],
    },
    "T064": {
        "module": "pedestal_family",
        "arguments": ["square_pedestal", {"G02": "boss_drill", "G03": "foot_recess"}],
    },
    "T065": {
        "module": "bush_family",
        "arguments": ["taper_sleeve", {"G02": "chamfer_a", "G03": "counter_a"}],
    },
    "T066": {
        "module": "shaft_family",
        "arguments": ["shaft_range", {"G02": "range_flats", "G04": "range_groove"}],
    },
    "T067": {
        "module": "tray_family",
        "arguments": [{"G02": "floor_hole", "G03": "side", "G04": "fillet"}],
    },
    "T068": {
        "module": "spline_family",
        "arguments": [
            "spline_length_range",
            {"G02": "relief", "G04": "blind", "G05": "flats"},
        ],
    },
    "T069": {
        "module": "post_pair_family",
        "arguments": [
            "two_post_bridge",
            {"G02": "mixed_square", "G03": "fixings", "G04": "round_corners"},
        ],
    },
    "T070": {
        "module": "guide_bar_family",
        "arguments": ["hex_bar", {"G02": "blind", "G03": "drill", "G04": "bevel"}],
    },
    "T071": {
        "module": "rectangular_plate_family",
        "arguments": ["hex_disc", {"G02": "cavity", "G03": "annulus"}],
    },
    "T072": {
        "module": "thread_family",
        "arguments": ["threaded_bush", {"G02": "bore_chamfer", "G03": "oil"}],
    },
    "T073": {
        "module": "cap_family",
        "arguments": [
            "round_contact",
            {"G02": "blind", "G03": "gland", "G04": "bevel"},
        ],
    },
    "T074": {
        "module": "housing_family",
        "arguments": [{"G02": "floor_blind", "G03": "side_port", "G04": "edge_round"}],
    },
    "T075": {
        "module": "bush_family",
        "arguments": [
            "hex_bush",
            {"G02": "groove_b", "G04": "round_b", "G05": "radial", "G06": "locating"},
        ],
    },
    "T076": {
        "module": "shaft_family",
        "arguments": [
            "taper_nose",
            {
                "G02": "blind_a",
                "G03": "groove_round",
                "G04": "flat_bore",
                "G07": "outer_chamfer",
            },
        ],
    },
    "T077": {
        "module": "thread_family",
        "arguments": [
            "thread_shouldered",
            {"G02": "blind", "G03": "cross", "G04": "relief"},
        ],
    },
    "T078": {
        "module": "cap_family",
        "arguments": [
            "hex_contact",
            {"G02": "counter", "G03": "gland", "G04": "side_blind"},
        ],
    },
    "T079": {
        "module": "shaft_family",
        "arguments": [
            "journal",
            {
                "G02": "sink_a",
                "G03": "blind_b",
                "G05": "groove_rect",
                "G07": "flat_bore",
            },
        ],
    },
    "T080": {
        "module": "bush_family",
        "arguments": [
            "flanged_bush",
            {
                "G02": "groove_a",
                "G03": "radial_flat",
                "G04": "counter_a",
                "G05": "gland",
            },
        ],
    },
    "T081": {
        "module": "bush_family",
        "arguments": [
            "taper_sleeve",
            {"G02": "groove_a", "G03": "chamfer_a", "G04": "flange_rim_ring/6/5/5"},
        ],
    },
    "T082": {
        "module": "pedestal_family",
        "arguments": ["pedestal_range", {"G02": "boss_margin_bore/10/12/6"}],
    },
    "T083": {
        "module": "rectangular_plate_family",
        "arguments": [
            "rail_range",
            {"G02": "rail_slot", "G03": "rail_rebate", "G05": "rail_holes"},
        ],
    },
    "T084": {
        "module": "shaft_family",
        "arguments": [
            "hex_drive",
            {
                "G02": "sink_a",
                "G03": "blind_b",
                "G05": "groove_round",
                "G06": "groove_v",
            },
        ],
    },
    "T085": {
        "module": "spline_family",
        "arguments": [
            "splined_arbor",
            {"G02": "blind", "G03": "chamfer", "G04": "flats", "G06": "relief"},
        ],
    },
    "T086": {
        "module": "bush_family",
        "arguments": [
            "plain_bush",
            {"G02": "groove_b", "G04": "chamfer_a", "G05": "flats", "G07": "gland"},
        ],
    },
    "T087": {
        "module": "rectangular_plate_family",
        "arguments": [
            "round_disc",
            {"G02": "vslot", "G04": "annulus", "G05": "margin"},
        ],
    },
    "T088": {
        "module": "shaft_family",
        "arguments": [
            "double_journal",
            {"G02": "drill", "G03": "blind_b", "G05": "groove_v", "G07": "flat_pair"},
        ],
    },
    "T089": {
        "module": "pedestal_family",
        "arguments": [
            "pedestal_range",
            {"G02": "boss_margin_bore/10/12/6", "G04": "boss_flat"},
        ],
    },
    "T090": {
        "module": "shaft_family",
        "arguments": [
            "shaft_range",
            {"G02": "range_blind", "G04": "range_flats", "G06": "range_groove"},
        ],
    },
    "T091": {
        "module": "rectangular_plate_family",
        "arguments": [
            "rail_range",
            {
                "G02": "rail_slot",
                "G03": "rail_rebate",
                "G05": "rail_holes",
                "G06": "rail_under",
            },
        ],
    },
    "T092": {
        "module": "bush_family",
        "arguments": [
            "plain_bush",
            {"G02": "groove_b", "G04": "round_b", "G05": "flats", "G07": "locating"},
        ],
    },
    "T093": {
        "module": "thread_family",
        "arguments": [
            "double_thread_rod",
            {"G02": "flats", "G04": "relief", "G05": "arc"},
        ],
    },
    "T094": {
        "module": "rectangular_plate_family",
        "arguments": [
            "round_disc",
            {"G02": "vslot", "G04": "rim_chamfer", "G05": "margin"},
        ],
    },
    "T095": {
        "module": "bush_family",
        "arguments": [
            "double_flange",
            {"G02": "chamfer_a", "G03": "flange_rim_ring/6/5/5", "G05": "fix_b"},
        ],
    },
    "T096": {
        "module": "spline_family",
        "arguments": [
            "splined_arbor",
            {"G02": "chamfer", "G03": "flats", "G05": "relief", "G06": "arc"},
        ],
    },
    "T097": {
        "module": "bush_family",
        "arguments": [
            "flanged_bush",
            {
                "G02": "groove_a",
                "G03": "groove_b",
                "G05": "chamfer_pair",
                "G06": "flange_rim_ring/6/5/5",
            },
        ],
    },
    "T098": {
        "module": "shaft_family",
        "arguments": [
            "shoulder",
            {
                "G02": "sink_a",
                "G03": "groove_round",
                "G04": "groove_v",
                "G06": "diametral",
            },
        ],
    },
    "T099": {
        "module": "thread_family",
        "arguments": ["thread_stud", {"G02": "sink", "G03": "flats", "G05": "relief"}],
    },
    "T100": {
        "module": "pedestal_family",
        "arguments": [
            "pedestal_range",
            {
                "G02": "boss_margin_bore/10/12/6",
                "G04": "boss_flat",
                "G05": "range_fixings",
            },
        ],
    },
}
