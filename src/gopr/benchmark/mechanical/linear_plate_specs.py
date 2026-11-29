"""Mechanical requirement checks and fixed case parameters."""

ONE_ROUND = {
    "S200": ("vslot", None, "square_end_under"),
    "S204": ("recess", None, "square_end_offset"),
    "S218": ("cavity", "short_pair"),
    "S227": ("cavity", "short_rect_pattern"),
    "S237": ("cavity", "square_end_offset"),
    "S241": ("cavity", "square_end_under"),
}
CAPSULE = {
    "S201": ("vslot", None, "capsule_under"),
    "S207": ("recess", None, "capsule_rect_pattern"),
    "S216": ("cavity", "capsule_pair"),
    "S226": ("cavity", "capsule_offset"),
    "S238": ("cavity", "capsule_rect_pattern"),
    "S242": ("cavity", "capsule_under"),
}
RAIL_RANGE = {
    "R114": ("rail_rebate", None, "rail_holes", "rail_under"),
    "R117": ("rail_rebate",),
    "S347": ("rail_holes", "rail_under"),
    "S357": ("rail_slot", "rail_under"),
    "S358": ("rail_rebate", None, "rail_holes"),
    "S361": ("rail_slot", "rail_holes"),
    "S372": ("rail_rebate", None, "rail_under"),
    "S378": ("rail_slot",),
    "S381": ("rail_slot", "rail_holes", "rail_under"),
}
ROUND_BAR = {
    "R108": ("twin_slot", "round_bar_end_holes", "end_fillet"),
    "R115": ("end_blind_bore", "twin_slot", "bar_rebate"),
    "S350": ("bar_slot", "bar_rebate"),
    "S352": ("end_blind_bore", "twin_slot"),
    "S359": ("side_pair", "round_bar_end_holes", "end_fillet"),
    "S370": ("round_bar_end_holes", "bar_rebate", "bar_under"),
    "S380": ("end_blind_bore", "bar_slot", "end_fillet"),
    "S383": ("end_blind_bore", "side_pair", "bar_under"),
    "S391": ("side_pair", "round_bar_end_holes", "bar_rebate", "bar_under"),
}
KEYED_RAIL = {
    "R111": ("bar_slot", "keyed_end_holes", "bar_rebate"),
    "R113": ("end_blind_bore", "twin_slot", "corners"),
    "S349": ("twin_slot", "bar_rebate"),
    "S353": ("open_vee", "corners"),
    "S362": ("side_pair", "keyed_end_holes", "bar_under"),
    "S367": ("end_blind_bore", "bar_slot", "corners"),
    "S379": ("end_blind_bore", "bar_slot", "bar_rebate"),
    "S384": ("side_pair", "keyed_end_holes", "corners"),
    "S388": ("end_blind_bore", "side_pair", "bar_rebate", "bar_under"),
}
