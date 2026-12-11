"""The cook's node definitions loader (docs/phase3/node-tree.md "Node definitions").

The shipped definitions and the node registry name the same node types, and a malformed definition is refused, naming
its problem.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from pxr import Sdf

import proscenium_cook
from fixtures.scenes import Scene, copy_scene
from proscenium_cook.tree_cook import NodeDefinitions

SHIPPED_DEFINITIONS = Path(proscenium_cook.__file__).parent / "node_definitions.usda"


def test_shipped_definitions_match_the_registry() -> None:
    # Loading checks each definition against the registry and the reverse, that each type's role fits its shape and is
    # its implementation's, that Create Prim's computes its Prim with no stage, and that Value's and Set Attribute's
    # dynamic types name closed menus of socket types: step 12's types (docs/plans/cook-module.md).
    assert NodeDefinitions(str(SHIPPED_DEFINITIONS)).type_names() == [
        "CreatePrim",
        "EditPrim",
        "LayerFromFile",
        "MatchPrims",
        "NewLayerZoneBegin",
        "NewLayerZoneEnd",
        "Prim",
        "SetAttribute",
        "StageOutput",
        "Sublayer",
        "Value",
        "Viewer",
    ]


def _type_menu(type_name: str) -> list[str]:
    """A shipped definition's Type menu. The caller needn't hold the layer: the tokens are copied out."""
    layer = Sdf.Layer.FindOrOpen(str(SHIPPED_DEFINITIONS))
    return [str(token) for token in layer.GetAttributeAtPath(f"/{type_name}.props:type").allowedTokens]


def test_values_type_menu_is_every_socket_type() -> None:
    # A socket type the cook adds is offered by Value, so the list it keeps and the menu can't drift apart.
    assert _type_menu("Value") == list(proscenium_cook.socket_value_types())


def test_set_attributes_type_menu_is_every_socket_type_then_every_role_of_one() -> None:
    socket_types = proscenium_cook.socket_value_types()
    menu = _type_menu("SetAttribute")
    assert menu[: len(socket_types)] == list(socket_types)
    # Then each role USD gives a socket type, such as color3f for float3, once: a role left out, or listed twice, fails.
    roles = menu[len(socket_types) :]
    assert len(roles) == len(set(roles))
    assert set(roles) == _roles_of(socket_types)


def _roles_of(socket_types: tuple[str, ...]) -> set[str]:
    """Every USD value type with a role whose stored type is one of socket_types, such as color3f and point3f."""
    names = (getattr(Sdf.ValueTypeNames, name) for name in dir(Sdf.ValueTypeNames))
    return {
        str(value)
        for value in names
        if isinstance(value, Sdf.ValueTypeName)
        and value.role
        and not value.isArray
        and proscenium_cook.tree_value_type(str(value)) in socket_types
    }


def test_definitions_without_implementations_are_refused(tmp_path: Path) -> None:
    definitions = copy_scene(Scene.COOK_DEFINITIONS, tmp_path) / "test_node_definitions.usda"
    with pytest.raises(ValueError, match="malformed") as raised:
        NodeDefinitions(str(definitions))
    for type_name in ("TestSockets", "TestValues", "TestNoInputs"):
        assert f"{type_name}: no implementation" in str(raised.value)


@pytest.mark.parametrize(
    ("type_name", "problem"),
    [
        ("NotAClass", "a definition must be a class prim"),
        ("NoVersion", "node:version must be an int of at least 1"),
        ("UnknownSocketKind", 'unknown socket kind "Mesh"'),
        ("LayerNotOpaque", "a Layer socket must be opaque"),
        ("OpaqueWithoutSocket", "an opaque attribute must name its socket kind"),
        ("AttributeOutsideNamespaces", "not an inputs:, outputs:, or props: attribute"),
        ("MultiInputOutput", "only a Layer input takes several links"),
        ("MultiInputPrim", "only a Layer input takes several links"),
        ("OptionalInput", "only a property is optional"),
        ("PassThroughToNothing", "mutePassThrough names no input"),
        ("PassThroughOtherKind", "mutePassThrough names an input of another kind or type"),
        ("TwoEditableLayerInputs", "a node has at most one Editable Layer input"),
        ("ZoneUnknownEdge", 'customData zone must be "begin" or "end"'),
        ("ZoneWithoutPartner", "a zone's begin or end names its zonePartner"),
        ("PartnerWithoutZone", "only a zone's begin or end has a zonePartner"),
        ("ZonePartnerMissing", "zonePartner Nowhere names no definition"),
        ("ZonePartnerSameEdge", "must be the zone's other end, naming this type as its partner"),
        ("EditableLayerOutputTaken", "only a Layer input also takes an Editable Layer"),
        ("ClosedMenuWithoutItems", "only a menu is closed"),
        ("FilePathToken", "only a string property names a file"),
        ("FilePathInput", "only a string property names a file"),
        ("DynamicTypeFlag", "customData dynamicType must be a string"),
        ("DynamicTypeOnSocket", "only a value is dynamically typed"),
        ("DynamicTypeWithoutMenu", "dynamicType names no closed token menu among its properties"),
        ("DynamicTypeOpenMenu", "dynamicType names no closed token menu among its properties"),
        ("DynamicTypeMenuOfArrays", 'its type menu\'s "float3[]" names no socket type'),
        ("DynamicTypeOtherThanDefault", "its type must be the one its type property's default names"),
        ("DynamicTypeAssetNotString", "its type must be the one its type property's default names"),
        ("DynamicTypeOwnDefault", "its default must be 0, the default value of its type, float"),
        ("UsedWhenNotDictionary", "customData usedWhen must be a dictionary of token arrays"),
        ("UsedWhenNotTokens", "customData usedWhen must be a dictionary of token arrays"),
        ("UsedWhenOnProperty", "only an input other than an Editable Layer is used conditionally"),
        ("UsedWhenOnEditableLayer", "only an input other than an Editable Layer is used conditionally"),
        ("UsedWhenWithoutMenu", "usedWhen names no token menu among its properties, props:mode"),
        ("UsedWhenOutsideMenu", "usedWhen's \"paint\" isn't in props:mode's menu"),
        # Registered types defined against their implementations' roles:
        ("NoRole", 'customData role must be "value", "authoring", "zone", or "task"'),
        ("ZoneRoleOutsideZone", "a zone's begin or end, and only one, has the zone role"),
        ("AuthoringWithoutEditableLayer", "an authoring node has an Editable Layer input"),
        ("Prim", "its implementation is another role's than its definition's"),
        ("CreatePrim", "computes its value outputs, with no stage, exactly when its definition has them"),
        ("LayerFromFile", "a value node or a task has no Editable Layer input"),
        ("NewLayerZoneEnd", "a zone's implementation computes its end's outputs exactly when its definition has them"),
        ("StageOutput", 'customData role must be "value", "authoring", "zone", or "task"'),
    ],
)
def test_malformed_definition_names_its_problem(tmp_path: Path, type_name: str, problem: str) -> None:
    definitions = copy_scene(Scene.COOK_DEFINITIONS, tmp_path) / "malformed_node_definitions.usda"
    with pytest.raises(ValueError, match="malformed") as raised:
        NodeDefinitions(str(definitions))
    assert [line for line in str(raised.value).splitlines() if line.startswith(type_name) and problem in line]


def test_definition_without_a_role_is_not_compared_with_its_implementation(tmp_path: Path) -> None:
    # StageOutput, registered as a task, has no role: that is its problem, and its implementation isn't.
    definitions = copy_scene(Scene.COOK_DEFINITIONS, tmp_path) / "malformed_node_definitions.usda"
    with pytest.raises(ValueError, match="malformed") as raised:
        NodeDefinitions(str(definitions))
    assert not [line for line in str(raised.value).splitlines() if line.startswith("StageOutput: its implementation")]
