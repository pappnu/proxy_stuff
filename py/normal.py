from collections.abc import Callable
from enum import StrEnum
from functools import cached_property
from typing import override

from photoshop.api import SolidColor
from photoshop.api._artlayer import ArtLayer
from photoshop.api._layerSet import LayerSet
from photoshop.api.enumerations import ElementPlacement

import src.helpers as psd
from src import CON
from src.enums.layers import LAYERS
from src.helpers.bounds import get_bounds_no_effects, get_group_dimensions
from src.helpers.layers import get_reference_layer, getLayerSet
from src.layouts import AdventureLayout
from src.templates import (
    AdventureVectorTemplate,
    VectorMDFCMod,
    VectorNyxMod,
    VectorTransformMod,
)
from src.templates._vector import MaskAction
from src.templates.classes import ClassVectorTemplate
from src.templates.saga import SagaVectorTemplate
from src.utils.adobe import ReferenceLayer

from .helpers import LAYER_NAMES
from .modifiers.collapse_all_groups import CollapseAllGroupsMod
from .modifiers.collector_info import ExtraCollectorInfoMod
from .modifiers.hide_transparency import HideTransparencyMod
from .utils.mask import create_n_horizontal_reference_masks


class NormalTemplateStyle(StrEnum):
    REGULAR = "Regular"
    UB = "UB"
    SNOW = "Snow"


class NormalUnified(
    AdventureVectorTemplate,
    VectorNyxMod,
    VectorMDFCMod,
    VectorTransformMod,
    ExtraCollectorInfoMod,
    CollapseAllGroupsMod,
):
    # region Details

    @cached_property
    def is_extended(self) -> bool:
        return False

    @cached_property
    def is_multicolor(self) -> bool:
        """Whether the card is multicolor and within the color limit range."""
        return bool(1 <= len(self.identity) < self.color_limit)

    @cached_property
    def is_authentic_back(self) -> bool:
        """Return True if rendering a back face DFC card with authentic lighter colors."""
        return bool(
            (self.is_mdfc or self.is_transform)
            and not self.is_front
            and self.back_face_colors
        )

    # endregion Details

    # region Settings

    @cached_property
    def color_limit(self) -> int:
        return (
            self.config.get_int_setting(section="COLORS", key="Max.Colors", default=2)
            + 1
        )

    @cached_property
    def multicolor_textbox(self) -> bool:
        """Returns True if Textbox for multicolored cards should use blended colors."""
        return self.config.get_bool_setting(
            section="COLORS", key="Multicolor.Textbox", default=True
        )

    @cached_property
    def multicolor_twins(self) -> bool:
        """Returns True if Twins for multicolored cards should use blended colors."""
        return self.config.get_bool_setting(
            section="COLORS", key="Multicolor.Twins", default=True
        )

    @cached_property
    def multicolor_pt(self) -> bool:
        """Returns True if PT Box for multicolored cards should use the last color."""
        return self.config.get_bool_setting(
            section="COLORS", key="Multicolor.PT", default=False
        )

    @cached_property
    def hybrid_colored(self) -> bool:
        """Returns True if Twins and PT should be colored on Hybrid cards."""
        return bool(
            self.config.get_bool_setting(
                section="COLORS", key="Hybrid.Colored", default=True
            )
        )

    @cached_property
    def back_face_colors(self) -> bool:
        """Returns True if darker colors should be used on back face DFC cards."""
        return self.config.get_bool_setting(
            section="COLORS", key="Back.Face.Colors", default=True
        )

    @cached_property
    def is_nyx(self) -> bool:
        return (
            self.layout.is_enchantment
            and self.config.get_bool_setting(
                section="FRAME", key="Nyx.Background", default=True
            )
        ) or super().is_nyx

    # endregion Settings

    # region Colors

    @cached_property
    def twins_colors(self):
        # Default to twins
        colors = self.twins

        # check for cases like Argoth, Sanctum of Nature
        # that uses the regular twins even though it's a land
        if self.is_land and self.pinlines == LAYERS.LAND:
            colors = super().background_colors
        elif self.is_authentic_back:
            if self.is_multicolor and self.multicolor_twins:
                colors = [f"{n} {LAYERS.BACK}" for n in self.identity]
            else:
                colors = f"{colors} {LAYERS.BACK}"
        # Color enabled hybrid OR color enabled multicolor
        elif (self.is_hybrid and self.hybrid_colored) or (
            self.is_multicolor and self.multicolor_twins
        ):
            colors = self.identity

        return colors

    @cached_property
    def background_colors(self):
        if self.is_land or self.is_artifact:
            return super().background_colors
        return self.identity

    @cached_property
    def pt_colors(self):
        # Default to twins
        colors = self.twins

        if self.is_authentic_back:
            if self.is_multicolor and self.multicolor_twins:
                colors = [f"{n} Darkened" for n in self.identity]
            else:
                colors = f"{colors} Darkened"
        # Color enabled hybrid OR color enabled multicolor
        elif (self.is_hybrid and self.hybrid_colored) or (
            self.is_multicolor and self.multicolor_pt
        ):
            colors = self.identity

        # Use Vehicle for non-colored artifacts
        if colors == LAYERS.ARTIFACT and self.is_vehicle:
            colors = super().pt_colors

        return colors

    @cached_property
    def textbox_colors(self):
        # Default to twins
        colors = self.twins

        if self.is_authentic_back:
            if self.is_multicolor and self.multicolor_textbox:
                colors = [f"{n} {LAYERS.BACK}" for n in self.identity]
            else:
                colors = f"{colors} {LAYERS.BACK}"
        elif self.is_land:
            # Multicolor lands
            if (
                self.identity != "Land"
                and self.identity != "Gold"
                and self.is_multicolor
            ):
                colors = [f"{n} {LAYERS.LAND}" for n in self.identity]
            # Plain land background
            elif self.pinlines == LAYERS.LAND:
                colors = LAYERS.LAND
            # All other land backgrounds
            else:
                colors = f"{self.pinlines} {LAYERS.LAND}"
        elif self.is_hybrid or (self.is_multicolor and self.multicolor_textbox):
            colors = self.identity

        return colors

    # endregion Colors

    # region Method Mixins

    @cached_property
    def frame_layer_methods(self) -> list[Callable[[], None]]:
        funcs = [self.enable_normal_layers] if not self.is_adventure else []
        return [*super().frame_layer_methods, *funcs]

    # endregion Method Mixins

    # region Compatibility

    @cached_property
    def is_adventure(self) -> bool:
        return isinstance(self.layout, AdventureLayout)

    @cached_property
    def normal_text_layers_group(self) -> LayerSet | None:
        return psd.getLayerSet("Normal", self.text_group)

    @cached_property
    def adventure_text_layers_group(self) -> LayerSet | None:
        return psd.getLayerSet("Adventure", self.text_group)

    # endregion Compatibility

    # region Layers

    @cached_property
    def art_frame_outline(self):
        return psd.getLayer("Art Frame Outline")

    # endregion Layers

    # region Text Layers

    @cached_property
    def text_layer_rules(self):
        """Card rules text layer."""
        if self.is_adventure:
            if self.is_creature:
                return psd.getLayer(
                    LAYERS.RULES_TEXT_CREATURE, self.adventure_text_layers_group
                )
            return psd.getLayer(
                LAYERS.RULES_TEXT_NONCREATURE, self.adventure_text_layers_group
            )
        return super().text_layer_rules

    @cached_property
    def divider_layer(self):
        """Divider layer between rules text and flavor text."""
        if self.is_adventure:
            return psd.getLayer(LAYERS.DIVIDER, self.adventure_text_layers_group)
        return super().divider_layer

    @cached_property
    def text_layer_name_adventure(self):
        """Name for the adventure side."""
        return psd.getLayer(LAYERS.NAME_ADVENTURE, self.adventure_text_layers_group)

    @cached_property
    def text_layer_mana_adventure(self):
        """Mana cost for the adventure side."""
        return psd.getLayer(
            LAYERS.MANA_COST_ADVENTURE, self.adventure_text_layers_group
        )

    @cached_property
    def text_layer_type_adventure(self):
        """Type line for the adventure side."""
        return psd.getLayer(
            LAYERS.TYPE_LINE_ADVENTURE, self.adventure_text_layers_group
        )

    @cached_property
    def text_layer_rules_adventure(self):
        """Rules text for the adventure side."""
        return psd.getLayer(
            LAYERS.RULES_TEXT_ADVENTURE, self.adventure_text_layers_group
        )

    @cached_property
    def divider_layer_adventure(self):
        """Flavor divider for the adventure side."""
        return psd.getLayer(LAYERS.DIVIDER_ADVENTURE, self.adventure_text_layers_group)

    # endregion Text Layers

    # region Reference Layers

    @cached_property
    def textbox_reference(self):
        """Reference frame used to scale and position the rules text layer."""
        if self.is_adventure:
            return psd.get_reference_layer(
                LAYERS.TEXTBOX_REFERENCE, self.adventure_text_layers_group
            )
        return psd.get_reference_layer(
            LAYERS.MDFC if self.is_mdfc else LAYERS.NORMAL,
            psd.getLayerSet(LAYERS.TEXTBOX_REFERENCE, self.text_group),
        )

    @cached_property
    def textbox_reference_adventure(self) -> ReferenceLayer | None:
        return psd.get_reference_layer(
            LAYERS.TEXTBOX_REFERENCE_ADVENTURE, self.adventure_text_layers_group
        )

    # endregion Reference Layers

    # region Groups

    @cached_property
    def textbox_group(self):
        if self.is_adventure:
            return psd.getLayerSet(LAYERS.RIGHT, self.adventure_group)
        return psd.getLayerSet(LAYERS.TEXTBOX)

    @cached_property
    def background_group(self):
        if self.is_nyx and (
            layer := psd.getLayerSet(LAYERS.NYX, (self.docref, LAYERS.BACKGROUND))
        ):
            return layer
        return super().background_group

    @cached_property
    def pinlines_root_group(self) -> LayerSet | None:
        return getLayerSet(LAYERS.PINLINES, self.docref)

    # endregion Groups

    # region Masks

    @cached_property
    def border_mask(self) -> tuple[ArtLayer | LayerSet, ArtLayer | LayerSet] | None:
        if (
            self.is_extended
            and (
                mask := psd.getLayer(
                    LAYERS.MDFC
                    if self.is_mdfc and not self.is_legendary
                    else LAYERS.NORMAL,
                    [
                        self.mask_group,
                        LAYERS.BORDER,
                        LAYERS.EXTENDED,
                    ],
                )
            )
            and self.border_group
        ):
            return (
                mask,
                self.border_group,
            )

    @cached_property
    def background_mask(
        self,
    ) -> (
        MaskAction
        | tuple[ArtLayer | LayerSet, ArtLayer | LayerSet]
        | ArtLayer
        | LayerSet
        | None
    ):
        if self.background_group:
            if self.is_extended and (
                mask := psd.getLayer(
                    LAYERS.EXTENDED,
                    [self.mask_group, LAYERS.BACKGROUND],
                )
            ):
                return (
                    mask,
                    self.background_group,
                )
            elif mask := psd.getLayer(LAYERS.NORMAL, (self.mask_group, "Art")):
                return {"mask": mask, "layer": self.background_group, "vector": True}

    @cached_property
    def pinlines_mask(
        self,
    ) -> (
        MaskAction
        | tuple[ArtLayer | LayerSet, ArtLayer | LayerSet]
        | ArtLayer
        | LayerSet
        | None
    ):
        if self.pinlines_group:
            if self.is_extended and (
                mask := psd.getLayer(
                    LAYERS.TRANSFORM_FRONT
                    if self.is_transform and self.is_front
                    else LAYERS.NORMAL,
                    [
                        self.mask_group,
                        LAYERS.PINLINES,
                        LAYERS.EXTENDED,
                    ],
                )
            ):
                return {
                    "mask": mask,
                    "layer": self.pinlines_group,
                    # "funcs": [psd.apply_mask_to_layer_fx],
                }
            elif (
                mask := psd.getLayer(LAYERS.NORMAL, (self.mask_group, "Art"))
            ) and self.pinlines_root_group:
                return {
                    "mask": mask,
                    "layer": self.pinlines_root_group,
                    "vector": True,
                    # "funcs": [
                    #    lambda layer: psd.apply_mask_to_layer_fx(
                    #        layer, raster=False, vector=True
                    #    )
                    # ],
                }

    @cached_property
    def pinlines_crown_mask(self) -> MaskAction | None:
        if (
            self.is_nyx
            and self.is_legendary
            and (mask := psd.getLayer(LAYERS.PINLINES, self.mask_group))
            and self.pinlines_group
        ):
            return {
                "mask": mask,
                "vector": True,
                "layer": self.pinlines_group,
            }

    @cached_property
    def nyxcrown_mask(self) -> MaskAction | None:
        if (
            self.is_legendary
            and (
                mask := psd.getLayer(
                    "Nyxcrown" if self.is_nyx else LAYERS.LEGENDARY_CROWN,
                    self.mask_group,
                )
            )
            and (layer := psd.getLayerSet(LAYERS.LEGENDARY_CROWN))
        ):
            return {
                "mask": mask,
                "vector": True,
                "layer": layer,
            }

    @cached_property
    def transform_arrow_mask(self) -> MaskAction | None:
        if (
            self.is_transform
            and self.is_front
            and (mask := psd.getLayer("Arrow", self.mask_group))
            and (layer := psd.getLayerSet(LAYERS.BORDER))
        ):
            return {
                "mask": mask,
                "vector": True,
                "layer": layer,
            }

    @cached_property
    def enabled_masks(
        self,
    ) -> list[
        MaskAction
        | tuple[ArtLayer | LayerSet, ArtLayer | LayerSet]
        | ArtLayer
        | LayerSet
        | None
    ]:
        return [
            *super().enabled_masks,
            self.nyxcrown_mask,
            self.pinlines_mask,
            self.pinlines_crown_mask,
            self.transform_arrow_mask,
            self.border_mask,
            self.background_mask,
        ]

    # endregion Masks

    # region Blending Masks

    @cached_property
    def mask_layers(self) -> list[ArtLayer]:
        num_colors = len(self.identity)
        # location_map = BorderlessVectorTemplate(NormalLayout).gradient_location_map
        if num_colors > 2 and self.mask_group:
            layers = create_n_horizontal_reference_masks(
                num_colors,
                CON.gradient_locations[num_colors],
                self.mask_group,
            )
        else:
            layers = super().mask_layers
        return layers

    @cached_property
    def textbox_masks(self) -> list[ArtLayer]:
        if self.is_adventure and (
            mask := psd.getLayer(LAYERS.HALF, (LAYERS.MASKS, LAYERS.RIGHT))
        ):
            return [mask]
        return self.mask_layers

    # endregion Blending Masks

    # region Shapes

    @cached_property
    def name_box_shape(self) -> ArtLayer | None:
        name = (
            LAYERS.TRANSFORM_FRONT
            if (self.has_transform_icon and self.is_front) or self.is_mdfc
            # else LAYERS.TRANSFORM_BACK
            else LAYERS.TRANSFORM_FRONT
            if self.is_transform
            else LAYERS.NORMAL
        )
        return psd.getLayer(name, (self.twins_group, LAYERS.SHAPE))

    @cached_property
    def type_box_shape(self) -> ArtLayer | None:
        return psd.getLayer("Middle", (self.twins_group, LAYERS.SHAPE))

    @cached_property
    def textbox_shape(self) -> ArtLayer | None:
        return psd.getLayer(LAYERS.TEXTBOX, (self.textbox_group, LAYERS.SHAPE))

    @cached_property
    def border_shape(self):
        if self.is_legendary:
            border = LAYERS.LEGENDARY
        elif self.is_mdfc:
            border = f"{LAYERS.NORMAL} {LAYERS.MDFC}"
        else:
            border = LAYERS.NORMAL
        return psd.getLayer(border, self.border_group)

    @cached_property
    def border_bottom_shape(self):
        return psd.getLayer("Full Art Border", self.border_group)

    @cached_property
    def pinlines_shape_group(self) -> LayerSet | None:
        if self.is_mdfc:
            name = LAYERS.MDFC
        elif self.is_transform and self.is_front:
            name = LAYERS.TRANSFORM_FRONT
        elif self.has_transform_icon:
            name = LAYERS.TRANSFORM_BACK
        else:
            name = LAYERS.NORMAL
        return psd.getLayerSet(name, [self.pinlines_group, LAYERS.SHAPE])

    @cached_property
    def enabled_shapes(self) -> list[ArtLayer | LayerSet | None]:
        return [
            self.border_shape,
            self.border_bottom_shape,
            self.pinlines_shape_group,
            self.pinlines_legendary_shape,
            self.pt_shape,
            self.name_box_shape,
            self.type_box_shape,
            self.textbox_shape,
        ]

    # endregion Shapes

    # region Layer Methods

    def enable_normal_layers(self) -> None:
        if self.textbox_group:
            self.textbox_group.visible = True

    @override
    def enable_frame_layers(self) -> None:
        if not self.is_extended and self.art_frame_outline:
            self.art_frame_outline.visible = True
        super().enable_frame_layers()

        if self.is_colorless:
            # Make colorless name, type and text boxes slightly transparent
            if group := getLayerSet(LAYERS.SHAPE, self.textbox_group):
                group.opacity = 70
            if group := getLayerSet(LAYERS.SHAPE, self.twins_group):
                group.opacity = 70

    @override
    def enable_crown(self):
        if self.crown_group:
            if isinstance(parent := self.crown_group.parent, LayerSet):
                parent.visible = True

            # Enable Legendary Crown group and layers
            self.crown_group.visible = True
            self.generate_layer(
                group=self.crown_group, colors=self.crown_colors, masks=self.crown_masks
            )

        # Enable Hollow Crown
        if self.is_hollow_crown:
            self.enable_hollow_crown()

    @override
    def enable_hollow_crown(self) -> None:
        # The original method does too much so we have to override it.
        # Enable shadow
        if self.crown_shadow_layer:
            self.crown_shadow_layer.visible = True

    # endregion Layer Methods

    # region Transform Layers

    @override
    def enable_transform_layers_front(self):
        if layer := psd.getLayer("Arrow", [self.textbox_group, LAYERS.SHAPE]):
            layer.visible = True

    @override
    def text_layers_transform_back(self):
        # super().text_layers_transform_back()
        if self.is_authentic_back:
            self.swap_font_color()

    # endregion Transform Layers

    # region MDFC Layers

    @override
    def text_layers_mdfc_back(self) -> None:
        # super().text_layers_mdfc_back()
        if self.is_authentic_back:
            self.swap_font_color()

    # endregion MDFC Layers
    # region Adventure Layers

    @override
    def enable_adventure_layers(self) -> None:
        # self.pt_group.visible = True
        if self.adventure_group:
            self.adventure_group.visible = True
        if self.adventure_text_layers_group:
            self.adventure_text_layers_group.visible = True
        if layer := psd.getLayer("Shape 1", [self.pinlines_group, "Shape", "Normal"]):
            layer.visible = True
        super().enable_adventure_layers()

    # endregion Adventure Layers

    # region Utils

    def swap_font_color(self, color: SolidColor | None = None):
        """
        Switch the font color of each key text layer.
        @param color: SolidColor object, will use black if not provided.
        """

        # Ensure a color is chosen
        color = color or psd.rgb_white()

        # Name and Typeline
        if self.text_layer_name:
            self.text_layer_name.textItem.color = color
        if self.text_layer_type:
            self.text_layer_type.textItem.color = color

        # PT if card is creature
        if self.is_creature and not self.is_vehicle and self.text_layer_pt:
            self.text_layer_pt.textItem.color = color

    # endregion Utils


class NormalUnifiedSaga(
    SagaVectorTemplate, HideTransparencyMod, ExtraCollectorInfoMod, CollapseAllGroupsMod
):
    # region Settings

    @cached_property
    def color_limit(self) -> int:
        return (
            self.config.get_int_setting(section="COLORS", key="Max.Colors", default=2)
            + 1
        )

    @cached_property
    def multicolor_textbox(self) -> bool:
        """Returns True if Textbox for multicolored cards should use blended colors."""
        return self.config.get_bool_setting(
            section="COLORS", key="Multicolor.Textbox", default=True
        )

    @cached_property
    def multicolor_twins(self) -> bool:
        """Returns True if Twins for multicolored cards should use blended colors."""
        return self.config.get_bool_setting(
            section="COLORS", key="Multicolor.Twins", default=True
        )

    @cached_property
    def back_face_colors(self) -> bool:
        """Returns True if darker colors should be used on back face DFC cards."""
        return self.config.get_bool_setting(
            section="COLORS", key="Back.Face.Colors", default=True
        )

    @cached_property
    def is_nyx(self) -> bool:
        return (
            self.layout.is_enchantment
            and self.config.get_bool_setting(
                section="FRAME", key="Nyx.Background", default=True
            )
        ) or super().is_nyx

    # endregion Settings

    # region Groups

    @cached_property
    def banner_top_group(self) -> LayerSet | None:
        return psd.getLayerSet("Banner Top", self.docref)

    @cached_property
    def color_indicator_group(self) -> LayerSet | None:
        return psd.getLayerSet(LAYERS.COLOR_INDICATOR, self.docref)

    @cached_property
    def outline_group(self) -> LayerSet | None:
        return psd.getLayerSet(LAYERS.OUTLINE, self.docref)

    @cached_property
    def pinlines_group(self) -> LayerSet | None:
        return psd.getLayerSet(LAYERS.PINLINES, LAYERS.PINLINES)

    @cached_property
    def pinlines_shape_group(self) -> LayerSet | None:
        return psd.getLayerSet(
            LAYER_NAMES.VERTICAL, [self.pinlines_group, LAYERS.SHAPE]
        )

    @cached_property
    def saga_icon_group(self) -> LayerSet | None:
        return getLayerSet(LAYER_NAMES.ICON, self.saga_group)

    @cached_property
    def textbox_group(self) -> LayerSet | None:
        return psd.getLayerSet("Textbox Vertical", self.docref)

    # endregion Group

    # region Masks

    @cached_property
    def background_mask(
        self,
    ) -> (
        MaskAction
        | tuple[ArtLayer | LayerSet, ArtLayer | LayerSet]
        | ArtLayer
        | LayerSet
        | None
    ):
        if self.background_group and (
            layer := psd.getLayer(
                LAYERS.NORMAL,
                [self.mask_group, LAYERS.PINLINES],
            )
        ):
            return (layer, self.background_group)

    @cached_property
    def pinlines_mask(
        self,
    ) -> (
        MaskAction
        | tuple[ArtLayer | LayerSet, ArtLayer | LayerSet]
        | ArtLayer
        | LayerSet
        | None
    ):
        if isinstance((mask := super().pinlines_mask), tuple):
            return {
                "mask": mask[0],
                "layer": mask[1],
                "funcs": [psd.apply_mask_to_layer_fx],
            }

    @cached_property
    def enabled_masks(
        self,
    ) -> list[
        MaskAction
        | tuple[ArtLayer | LayerSet, ArtLayer | LayerSet]
        | ArtLayer
        | LayerSet
        | None
    ]:
        masks = super().enabled_masks
        masks.extend((self.background_mask, self.border_group))
        return masks

    # endregion Masks

    # region Reference Layers

    @cached_property
    def color_indicator_bottom_reference(self) -> ReferenceLayer | None:
        return get_reference_layer(
            f"{LAYERS.COLOR_INDICATOR} Bottom Reference", self.text_group
        )

    @cached_property
    def expansion_reference(self) -> ReferenceLayer | None:
        return get_reference_layer(
            f"{LAYERS.EXPANSION_REFERENCE} {LAYERS.BOTTOM}", self.text_group
        )

    # endregion Reference Layers

    # region Shapes

    @cached_property
    def color_indicator_shape(self) -> ArtLayer | None:
        return psd.getLayer("Circle", (self.color_indicator_group, LAYERS.SHAPE))

    @cached_property
    def twins_shape(self) -> ArtLayer | None:
        name = (
            LAYERS.TRANSFORM_FRONT
            if (self.has_transform_icon and self.is_front) or self.is_mdfc
            else LAYERS.TRANSFORM_BACK
            if self.is_transform
            else LAYERS.NORMAL
        )
        return psd.getLayer(name, (self.twins_group, LAYERS.SHAPE))

    @cached_property
    def type_box_shape(self) -> ArtLayer | None:
        return psd.getLayer("Bottom", (self.twins_group, LAYERS.SHAPE))

    @cached_property
    def pinlines_shapes(self) -> list[ArtLayer | LayerSet | None]:
        if self.is_transform and self.is_front:
            name = LAYERS.TRANSFORM_FRONT
        elif self.has_transform_icon:
            name = LAYERS.TRANSFORM_BACK
        else:
            name = LAYERS.NORMAL
        return [
            self.pinlines_shape_group,
            psd.getLayerSet(name, self.pinlines_shape_group),
        ]

    @cached_property
    def textbox_shapes(self) -> list[ArtLayer | LayerSet | None]:
        shapes = super().textbox_shapes
        if (
            self.is_layout_saga
            and (layer := psd.getLayer(LAYERS.LEFT, (self.textbox_group, LAYERS.SHAPE)))
        ) or (layer := psd.getLayer(LAYERS.RIGHT, (self.textbox_group, LAYERS.SHAPE))):
            shapes.append(layer)
        return shapes

    @cached_property
    def border_shape(self):
        if self.is_legendary:
            border = LAYERS.LEGENDARY
        elif self.is_mdfc:
            border = f"{LAYERS.NORMAL} {LAYERS.MDFC}"
        else:
            border = LAYERS.NORMAL
        return psd.getLayer(
            f"{border}{
                ' ' + LAYERS.TRANSFORM_FRONT
                if self.is_transform and self.is_front
                else ''
            }",
            self.border_group,
        )

    @cached_property
    def border_bottom_shape(self):
        return psd.getLayer("Smooth Full Art Border", self.border_group)

    @cached_property
    def pinlines_legendary_shape(self) -> ArtLayer | None:
        return psd.getLayer(LAYERS.LEGENDARY, [self.pinlines_group, LAYERS.SHAPE])

    @cached_property
    def enabled_shapes(self) -> list[ArtLayer | LayerSet | None]:
        shapes = super().enabled_shapes
        shapes.extend(
            (
                self.banner_top_group,
                self.outline_group,
                self.border_bottom_shape,
                self.pinlines_legendary_shape if self.is_legendary else None,
                self.type_box_shape,
            )
        )
        return shapes

    # endregion Shapes

    # region Text

    @cached_property
    def text_layer_flipside_pt(self) -> ArtLayer | None:
        return psd.getLayer(
            f"{LAYERS.FLIPSIDE_POWER_TOUGHNESS} {LAYERS.LEFT}", self.text_group
        )

    @cached_property
    def text_layer_type(self) -> ArtLayer | None:
        layer = psd.getLayer(f"{LAYERS.TYPE_LINE} {LAYERS.BOTTOM}", self.text_group)
        if layer and self.is_type_shifted:
            layer.visible = False
            if typeline := psd.getLayer(
                f"{LAYERS.TYPE_LINE_SHIFT} {LAYERS.BOTTOM}", self.text_group
            ):
                typeline.visible = True
            return typeline
        return layer

    @cached_property
    def saga_icon_text(self) -> ArtLayer | None:
        return psd.getLayer(LAYERS.TEXT, self.saga_icon_group)

    def get_saga_stage_icon(self, stage: str) -> ArtLayer | LayerSet:
        if self.saga_icon_group and self.saga_icon_text:
            self.saga_icon_text.textItem.contents = stage
            return self.saga_icon_group.duplicate(
                self.saga_icon_group, ElementPlacement.PlaceBefore
            )
        raise ValueError(f"Failed to get Saga stage icon: {stage}")

    # endregion Text

    # region Transform

    @cached_property
    def transform_icon_group(self) -> LayerSet | None:
        return psd.getLayerSet(LAYERS.TRANSFORM, self.text_group)

    def text_layers_transform(self) -> None:
        super().text_layers_transform()
        if self.transform_icon_group:
            self.transform_icon_group.visible = True

    def enable_transform_layers_back(self) -> None:
        super().enable_transform_layers_back()

        if self.transform_icon_group:
            dims = get_group_dimensions(self.transform_icon_group)

            # Move transform icon to the right side
            self.transform_icon_group.translate(
                self.docref.width - 2 * dims["left"] - dims["width"], 0
            )

        if (
            self.color_indicator_group
            and self.color_indicator_shape
            and self.color_indicator_bottom_reference
        ):
            bounds_color_indicator = get_bounds_no_effects(self.color_indicator_shape)
            bounds_ref = self.color_indicator_bottom_reference.bounds
            self.color_indicator_group.translate(
                0, bounds_ref[3] - bounds_color_indicator[3]
            )

    # endregion Transform


class NormalUnifiedClass(
    ClassVectorTemplate,
    HideTransparencyMod,
    ExtraCollectorInfoMod,
    CollapseAllGroupsMod,
):
    # region Settings

    @cached_property
    def color_limit(self) -> int:
        return (
            self.config.get_int_setting(section="COLORS", key="Max.Colors", default=2)
            + 1
        )

    @cached_property
    def multicolor_textbox(self) -> bool:
        """Returns True if Textbox for multicolored cards should use blended colors."""
        return self.config.get_bool_setting(
            section="COLORS", key="Multicolor.Textbox", default=True
        )

    @cached_property
    def multicolor_twins(self) -> bool:
        """Returns True if Twins for multicolored cards should use blended colors."""
        return self.config.get_bool_setting(
            section="COLORS", key="Multicolor.Twins", default=True
        )

    @cached_property
    def back_face_colors(self) -> bool:
        """Returns True if darker colors should be used on back face DFC cards."""
        return self.config.get_bool_setting(
            section="COLORS", key="Back.Face.Colors", default=True
        )

    @cached_property
    def is_nyx(self) -> bool:
        return (
            self.layout.is_enchantment
            and self.config.get_bool_setting(
                section="FRAME", key="Nyx.Background", default=True
            )
        ) or super().is_nyx

    # endregion Settings

    # region Groups

    @cached_property
    def color_indicator_group(self) -> LayerSet | None:
        return psd.getLayerSet(LAYERS.COLOR_INDICATOR, self.docref)

    @cached_property
    def outline_group(self) -> LayerSet | None:
        return psd.getLayerSet(LAYERS.OUTLINE, self.docref)

    @cached_property
    def pinlines_group(self) -> LayerSet | None:
        return psd.getLayerSet(LAYERS.PINLINES, LAYERS.PINLINES)

    @cached_property
    def pinlines_shape_group(self) -> LayerSet | None:
        return psd.getLayerSet(
            LAYER_NAMES.VERTICAL, [self.pinlines_group, LAYERS.SHAPE]
        )

    @cached_property
    def textbox_group(self) -> LayerSet | None:
        return psd.getLayerSet("Textbox Vertical", self.docref)

    # endregion Groups

    # region Reference Layers

    @cached_property
    def textbox_position_reference(self) -> ArtLayer | None:
        return self.textbox_shape

    @cached_property
    def color_indicator_bottom_reference(self) -> ReferenceLayer | None:
        return get_reference_layer(
            f"{LAYERS.COLOR_INDICATOR} Bottom Reference", self.text_group
        )

    @cached_property
    def expansion_reference(self) -> ReferenceLayer | None:
        return get_reference_layer(
            f"{LAYERS.EXPANSION_REFERENCE} {LAYERS.BOTTOM}", self.text_group
        )

    # endregion Reference Layers

    # region Shapes

    @cached_property
    def color_indicator_shape(self) -> ArtLayer | None:
        return psd.getLayer("Circle", (self.color_indicator_group, LAYERS.SHAPE))

    @cached_property
    def twins_shape(self) -> ArtLayer | None:
        name = (
            LAYERS.TRANSFORM_FRONT
            if (self.has_transform_icon and self.is_front) or self.is_mdfc
            else LAYERS.TRANSFORM_BACK
            if self.is_transform
            else LAYERS.NORMAL
        )
        return psd.getLayer(name, (self.twins_group, LAYERS.SHAPE))

    @cached_property
    def type_box_shape(self) -> ArtLayer | None:
        return psd.getLayer("Bottom", (self.twins_group, LAYERS.SHAPE))

    @cached_property
    def pinlines_shapes(self) -> list[ArtLayer | LayerSet | None]:
        if self.is_transform and self.is_front:
            name = LAYERS.TRANSFORM_FRONT
        elif self.has_transform_icon:
            name = LAYERS.TRANSFORM_BACK
        else:
            name = LAYERS.NORMAL
        return [
            self.pinlines_shape_group,
            psd.getLayerSet(name, self.pinlines_shape_group),
        ]

    @cached_property
    def textbox_shape(self) -> ArtLayer | None:
        return psd.getLayer(LAYERS.RIGHT, (self.textbox_group, LAYERS.SHAPE))

    @cached_property
    def border_shape(self):
        if self.is_legendary:
            border = LAYERS.LEGENDARY
        elif self.is_mdfc:
            border = f"{LAYERS.NORMAL} {LAYERS.MDFC}"
        else:
            border = LAYERS.NORMAL
        return psd.getLayer(
            f"{border}{
                ' ' + LAYERS.TRANSFORM_FRONT
                if self.is_transform and self.is_front
                else ''
            }",
            self.border_group,
        )

    @cached_property
    def border_bottom_shape(self):
        return psd.getLayer("Smooth Full Art Border", self.border_group)

    @cached_property
    def pinlines_legendary_shape(self) -> ArtLayer | None:
        return psd.getLayer(LAYERS.LEGENDARY, [self.pinlines_group, LAYERS.SHAPE])

    @cached_property
    def enabled_shapes(self) -> list[ArtLayer | LayerSet | None]:
        shapes = super().enabled_shapes
        shapes.extend(
            (
                self.textbox_shape,
                self.outline_group,
                self.border_bottom_shape,
                self.pinlines_legendary_shape if self.is_legendary else None,
                self.type_box_shape,
            )
        )
        return shapes

    # endregion Shapes

    # region Masks

    @cached_property
    def background_mask(
        self,
    ) -> (
        MaskAction
        | tuple[ArtLayer | LayerSet, ArtLayer | LayerSet]
        | ArtLayer
        | LayerSet
        | None
    ):
        if self.background_group and (
            layer := psd.getLayer(
                LAYERS.NORMAL,
                [self.mask_group, LAYERS.PINLINES],
            )
        ):
            return (layer, self.background_group)

    @cached_property
    def pinlines_mask(
        self,
    ) -> (
        MaskAction
        | tuple[ArtLayer | LayerSet, ArtLayer | LayerSet]
        | ArtLayer
        | LayerSet
        | None
    ):
        if isinstance((mask := super().pinlines_mask), tuple):
            return {
                "mask": mask[0],
                "layer": mask[1],
                "funcs": [psd.apply_mask_to_layer_fx],
            }

    @cached_property
    def enabled_masks(
        self,
    ) -> list[
        MaskAction
        | tuple[ArtLayer | LayerSet, ArtLayer | LayerSet]
        | ArtLayer
        | LayerSet
        | None
    ]:
        masks = super().enabled_masks
        masks.extend((self.background_mask, self.border_group))
        return masks

    # endregion Masks

    # region Text

    @cached_property
    def text_layer_type(self) -> ArtLayer | None:
        layer = psd.getLayer(f"{LAYERS.TYPE_LINE} {LAYERS.BOTTOM}", self.text_group)
        if layer and self.is_type_shifted:
            layer.visible = False
            if typeline := psd.getLayer(
                f"{LAYERS.TYPE_LINE_SHIFT} {LAYERS.BOTTOM}", self.text_group
            ):
                typeline.visible = True
            return typeline
        return layer

    # endregion Text

    def align_class_textbox(self) -> None:
        # Shift textbox backgrounds
        if self.textbox_group:
            for layer in self.textbox_group.artLayers:
                visibility = layer.visible
                psd.align_horizontal(layer=layer, ref=self.textbox_position_reference)
                layer.visible = visibility
