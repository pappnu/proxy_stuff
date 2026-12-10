from collections.abc import Callable, Iterable
from enum import StrEnum
from functools import cached_property

from photoshop.api import SolidColor
from photoshop.api._artlayer import ArtLayer
from photoshop.api._layerSet import LayerSet
from photoshop.api._selection import Selection
from photoshop.api.enumerations import AnchorPosition, ElementPlacement

from src.enums.layers import LAYERS
from src.enums.settings import BorderlessTextbox
from src.helpers.colors import get_rgb
from src.helpers.effects import clear_layer_fx, enable_layer_fx
from src.helpers.layers import (
    duplicate_layer,
    get_reference_layer,
    getLayer,
    getLayerSet,
    select_layer,
)
from src.helpers.masks import (
    MaskSelectionBehaviour,
    apply_mask_to_layer_fx,
    create_mask,
    delete_mask_from_solid_color_layer,
)
from src.helpers.selection import (
    SelectionModification,
    modify_selection,
    select_layer_pixels,
)
from src.schema.colors import ColorObject
from src.templates._vector import MaskAction
from src.templates.dual_text_box import DualTextBoxMod
from src.templates.normal import BorderlessVectorTemplate
from src.templates.station import StationVectorMod
from src.utils.adobe import ReferenceLayer
from src.utils.uxp.shape import ShapeOperation, merge_shapes

from .backup import BackupAndRestore
from .helpers import LAYER_NAMES, create_clipping_mask, find_art_layer
from .modifiers.collapse_all_groups import CollapseAllGroupsMod
from .modifiers.collector_info import ExtraCollectorInfoMod
from .utils.layer import is_generated_fill_layer
from .vertical_mod import VerticalMod


class TypelineColorOptions(StrEnum):
    AUTOMATIC = "Automatic"
    YES = "Yes"
    NO = "No"


class BorderlessVertical(
    DualTextBoxMod,
    StationVectorMod,
    VerticalMod,
    ExtraCollectorInfoMod,
    CollapseAllGroupsMod,
    BackupAndRestore,
):
    # region Settings

    @cached_property
    def color_typeline(self) -> TypelineColorOptions:
        return self.config.get_option(
            section="COLORS",
            key="Color.Typeline",
            enum_class=TypelineColorOptions,
            default=TypelineColorOptions.AUTOMATIC,
        )

    @cached_property
    def should_color_typeline(self) -> bool:
        return self.color_typeline == TypelineColorOptions.YES or (
            self.color_typeline == TypelineColorOptions.AUTOMATIC and self.textbox_glow
        )

    @cached_property
    def color_textbox(self) -> bool:
        return self.config.get_bool_setting(
            section="COLORS", key="Color.Textbox", default=False
        )

    @cached_property
    def textbox_glow(self) -> bool:
        return self.config.get_bool_setting(
            section="COLORS", key="Color.Textbox.Glow", default=False
        )

    @cached_property
    def textbox_glow_contract(self) -> int:
        return self.config.get_int_setting(
            section="COLORS", key="Color.Textbox.Glow.Contract", default=0
        )

    @cached_property
    def textbox_glow_smooth(self) -> int:
        return self.config.get_int_setting(
            section="COLORS", key="Color.Textbox.Glow.Smooth", default=0
        )

    @cached_property
    def textbox_glow_feather(self) -> int:
        return self.config.get_int_setting(
            section="COLORS", key="Color.Textbox.Glow.Feather", default=0
        )

    # endregion Settings

    # region Frame Details

    @cached_property
    def size(self) -> str:
        if self.has_dual_text_box or self.is_station:
            return BorderlessTextbox.Tall
        return super().size

    @cached_property
    def has_displaced_pt_box(self) -> bool:
        return self.is_station

    # endregion Frame Details

    # region Backup

    @property
    def layers_to_seek_masks_from(self) -> Iterable[ArtLayer | LayerSet | None]:
        return ()

    @property
    def nesting_config(
        self,
    ) -> dict[str, tuple[ArtLayer | LayerSet, ArtLayer | LayerSet]]:
        if self.pt_group and self.border_group:
            return {"frame_elements": (self.pt_group, self.border_group)}
        return {}

    # endregion Backup

    # region Artwork

    @cached_property
    def art_fill_selection_hook(
        self,
    ) -> Callable[[ArtLayer, Selection], None] | None:
        if self.art_reference and (exclude_ref := self.fill_exclude_shape):

            def hook(art_layer: ArtLayer, selection: Selection) -> None:
                selection_bounds = selection.bounds

                dupe = duplicate_layer(
                    exclude_ref,
                    relative_to=art_layer,
                    element_placement=ElementPlacement.PlaceAfter,
                )

                area = (
                    (selection_bounds[0], selection_bounds[1]),
                    (selection_bounds[2], selection_bounds[1]),
                    (selection_bounds[2], selection_bounds[3]),
                    (selection_bounds[0], selection_bounds[3]),
                    (selection_bounds[0], selection_bounds[1]),
                )
                selection.select(area)

                select_layer_pixels(dupe, add_to_selection=True)

                # Avoid unnecessary filling at edges if the image reaches that far
                modify_selection(SelectionModification.EXPAND, 1, apply_at_bounds=True)
                modify_selection(
                    SelectionModification.CONTRACT, 1, apply_at_bounds=False
                )

                dupe.remove()
                select_layer(art_layer)

            return hook

    # endregion Artwork

    # region Groups

    @cached_property
    def typeline_group(self) -> LayerSet | None:
        return getLayerSet(LAYERS.TYPE_LINE, (self.twins_group, LAYERS.SHAPE))

    @cached_property
    def nickname_pinlines_group(self) -> LayerSet | None:
        if self.is_legendary:
            return getLayerSet(LAYERS.NICKNAME, (self.crown_group, LAYERS.SHAPE))
        return super().nickname_pinlines_group

    # endregion Groups

    # region Shapes

    @cached_property
    def crown_shape(self) -> ArtLayer | None:
        if not self.is_legendary:
            return None
        if (
            (layer := getLayer(LAYERS.NORMAL, [self.crown_group, LAYERS.SHAPE]))
            and self.is_nickname
            and (self.nickname_pinlines_shape)
        ):
            cutout = self.nickname_pinlines_shape.duplicate(
                layer, ElementPlacement.PlaceBefore
            )
            cutout.fillOpacity = 100
            clear_layer_fx(cutout)
            cutout.resize(99, 99, AnchorPosition.TopCenter)
            name = layer.name
            layer = merge_shapes(cutout, layer, operation=ShapeOperation.SubtractFront)
            layer.name = name
        return layer

    @cached_property
    def twins_shapes(self) -> list[ArtLayer | LayerSet | None]:
        if self.is_vertical_layout:
            _shape_group = getLayerSet(LAYERS.SHAPE, self.twins_group)
            return [
                getLayer(
                    LAYERS.TRANSFORM
                    if self.is_transform or self.is_mdfc
                    else LAYERS.NORMAL,
                    [_shape_group, LAYERS.NAME],
                ),
                getLayer(
                    LAYERS.TALL if self.has_extra_textbox else LAYER_NAMES.VERTICAL,
                    [_shape_group, LAYERS.TYPE_LINE],
                ),
            ]
        return super().twins_shapes

    @cached_property
    def pinlines_textbox_shape(self) -> ArtLayer | None:
        if not self.has_dual_text_box:
            return super().pinlines_textbox_shape

    @cached_property
    def textbox_shape(self) -> ArtLayer | None:
        if self.is_vertical_layout:
            return getLayer(
                self.vertical_mode_layer_name,
                [self.textbox_group, LAYERS.SHAPE],
            )
        return super().textbox_shape

    @cached_property
    def pt_shape(self) -> ArtLayer | None:
        if self.is_creature and not self.has_displaced_pt_box:
            return getLayer(
                LAYER_NAMES.PT_OUTER
                + (
                    f" {LAYER_NAMES.VERTICAL}"
                    if self.is_vertical_creature and not self.has_extra_textbox
                    else ""
                ),
                [self.pt_group, LAYERS.SHAPE],
            )

    @cached_property
    def pt_inner_shape(self) -> ArtLayer | None:
        if self.is_creature and not self.has_displaced_pt_box:
            return getLayer(
                LAYER_NAMES.PT_INNER
                + (
                    f" {LAYER_NAMES.VERTICAL}"
                    if self.is_vertical_creature and not self.has_extra_textbox
                    else ""
                ),
                [self.pt_group, LAYERS.SHAPE],
            )

    @cached_property
    def bottom_curve_shape(self) -> ArtLayer | None:
        if self.is_vertical_layout and not self.has_extra_textbox:
            return getLayer(
                "Curved Fill",
                self.border_group if isinstance(self.border_group, LayerSet) else None,
            )

    @cached_property
    def nickname_shape(self) -> ReferenceLayer | None:
        return get_reference_layer(
            LAYERS.NORMAL, getLayerSet(LAYERS.SHAPE, self.nickname_group)
        )

    @cached_property
    def nickname_pinlines_shape(self) -> ArtLayer | None:
        return getLayer(LAYERS.NICKNAME, self.nickname_pinlines_group)

    @cached_property
    def fill_exclude_shape(self) -> ArtLayer | None:
        return getLayer("Fill Exclude", self.references_group)

    @cached_property
    def enabled_shapes(self) -> list[ArtLayer | LayerSet | None]:
        shapes = super().enabled_shapes
        if self.is_nickname:
            shapes.append(self.nickname_pinlines_shape)
        shapes.extend((self.pt_shape, self.bottom_curve_shape))
        return shapes

    # endregion Shapes

    # region Masks

    @cached_property
    def border_mask(
        self,
    ) -> (
        MaskAction
        | tuple[ArtLayer | LayerSet, ArtLayer | LayerSet]
        | ArtLayer
        | LayerSet
        | None
    ):
        if self.is_vertical_layout:
            if self.border_group and (
                layer := getLayer(
                    LAYER_NAMES.VERTICAL, [self.mask_group, LAYERS.BORDER]
                )
            ):
                return {
                    "mask": layer,
                    "layer": self.border_group,
                    "vector": True,
                }
            return None
        return super().border_mask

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
        if self.is_vertical_layout:
            if (
                not self.has_extra_textbox
                and self.pinlines_group
                and (
                    layer := getLayer(
                        f"{LAYER_NAMES.VERTICAL}{f' {LAYERS.TRANSFORM}' if self.is_transform else ''}",
                        [self.mask_group, LAYERS.PINLINES],
                    )
                )
            ):
                return {
                    "mask": layer,
                    "layer": self.pinlines_group,
                    "funcs": [apply_mask_to_layer_fx],
                }
            return None
        return super().pinlines_mask

    @cached_property
    def crown_mask(
        self,
    ) -> (
        MaskAction
        | tuple[ArtLayer | LayerSet, ArtLayer | LayerSet]
        | ArtLayer
        | LayerSet
        | None
    ):
        if self.is_vertical_creature and self.is_transform:
            return None
        return super().crown_mask

    # endregion Masks

    # region Colors

    @cached_property
    def adventure_typeline_color_map(self) -> dict[str, ColorObject]:
        return super().adventure_typeline_accent_color_map

    def enable_frame_layers(self) -> None:
        super().enable_frame_layers()

        if self.is_creature and self.pt_group:
            # Remove unwanted group wide color fill
            for layer in self.pt_group.artLayers:
                if is_generated_fill_layer(layer):
                    layer.visible = False
                    break

            # The inner and outer parts of the PT box require different colors
            if self.pt_shape:
                self.generate_layer(group=self.pt_shape, colors=self.pt_colors)
            if self.pt_inner_shape:
                self.generate_layer(
                    group=self.pt_inner_shape, colors=self.pt_inner_colors
                )

        # Fix twins coloring
        if (
            self.twins_group
            and (layer := find_art_layer(self.twins_group, is_generated_fill_layer))
            and (
                ref := getLayerSet(
                    LAYER_NAMES.CARD_NAME, [self.twins_group, LAYERS.SHAPE]
                )
            )
        ):
            layer.move(
                ref,
                ElementPlacement.PlaceBefore,
            )

            if self.should_color_typeline and self.typeline_group:
                layer_copy = layer.duplicate(
                    self.typeline_group, ElementPlacement.PlaceBefore
                )
                create_clipping_mask(layer_copy)

            create_clipping_mask(layer)

        # Handle textbox coloring and optional glow
        if (
            self.textbox_glow
            and self.textbox_shape
            and self.textbox_group
            and (
                color_layer := find_art_layer(
                    self.textbox_group,
                    is_generated_fill_layer,
                )
            )
        ):
            delete_mask_from_solid_color_layer(color_layer)
            selection = select_layer_pixels(self.textbox_shape)
            if self.has_extra_textbox and self.bottom_textbox_shape:
                selection = select_layer_pixels(
                    self.bottom_textbox_shape, add_to_selection=True
                )
            selection.contract(self.textbox_glow_contract)
            selection.smooth(self.textbox_glow_smooth)
            selection.feather(self.textbox_glow_feather)
            create_mask(
                color_layer,
                selection_behaviour=MaskSelectionBehaviour.HIDE_SELECTION,
            )
        elif (
            not self.color_textbox
            and not self.textbox_glow
            and self.textbox_group
            and (
                layer := find_art_layer(
                    self.textbox_group,
                    is_generated_fill_layer,
                )
            )
        ):
            layer.remove()

    # endregion Colors

    # region Text

    def set_layer_font_color(
        self, layer: ArtLayer, color: SolidColor | None = None
    ) -> None:
        color = color or self.RGB_BLACK
        layer.textItem.color = color

    def handle_authentic_front_text_coloring(self) -> None:
        if self.is_authentic_front and self.text_layer_name:
            self.set_layer_font_color(self.text_layer_name)

        if (
            self.is_authentic_front
            and self.should_color_typeline
            and self.text_layer_type
        ):
            self.set_layer_font_color(self.text_layer_type)

        if (
            self.color_textbox
            and self.show_vertical_reminder_text
            and self.text_layer_reminder
        ):
            self.set_layer_font_color(self.text_layer_reminder)

    @cached_property
    def text_layer_pt(self) -> ArtLayer | None:
        if self.is_station:
            return None
        if self.is_vertical_creature and not self.has_extra_textbox:
            return getLayer(
                f"{LAYERS.POWER_TOUGHNESS} {LAYER_NAMES.VERTICAL}", [self.text_group]
            )
        return super().text_layer_pt

    # endregion Text

    # region Saga

    def text_layers_saga(self):
        if self.has_extra_textbox:
            self.show_vertical_reminder_text = False

        if self.color_textbox and self.is_authentic_front and self.text_layer_ability:
            self.set_layer_font_color(self.text_layer_ability)

        if self.is_drop_shadow:
            enable_layer_fx(self.text_layer_ability)

        return super().text_layers_saga()

    # endregion Saga

    # region MDFC

    def text_layers_mdfc_front(self) -> None:
        self.handle_authentic_front_text_coloring()

    # endregion MDFC

    # region Transform

    def text_layers_transform_front(self) -> None:
        self.handle_authentic_front_text_coloring()

        if (
            self.color_textbox
            and self.is_authentic_front
            and self.is_flipside_creature
            and self.text_layer_flipside_pt
        ):
            self.text_layer_flipside_pt.textItem.color = get_rgb(45, 45, 45)

        super(BorderlessVectorTemplate, self).text_layers_transform_front()

    # endregion Transform
