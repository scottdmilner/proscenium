"""The extension's UI: the Source Select tool and minimal panels (M7 plan, settled 3).

It uses only the packages' public APIs. It exports its modules: the Source Select tool and its sidebar panel
(source_select_tool), the binding panel (binding_panel), the source inspector (source_inspector), the cook's node tree
(cook_node_types), the tree's layer (cook_tree_layer), the cook panel (cook_panel), the Viewer's stage in the widgets
(cook_inspector), the zones' pairs (zone_pairs), operators (zone_operators), outlines (zone_outlines), and their drawing
(zone_drawing), the Proscenium workspace's operator, button, and menu entry (workspace_access), and its registration
(interface_registration), which proscenium.addon calls.
"""

from . import (
    binding_panel,
    cook_inspector,
    cook_node_types,
    cook_panel,
    cook_tree_layer,
    interface_registration,
    source_inspector,
    source_select_tool,
    workspace_access,
    zone_drawing,
    zone_operators,
    zone_outlines,
    zone_pairs,
)

__all__ = [
    "binding_panel",
    "cook_inspector",
    "cook_node_types",
    "cook_panel",
    "cook_tree_layer",
    "interface_registration",
    "source_inspector",
    "source_select_tool",
    "workspace_access",
    "zone_drawing",
    "zone_operators",
    "zone_outlines",
    "zone_pairs",
]
