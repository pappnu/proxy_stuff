from collections.abc import Iterable

from photoshop.api._artlayer import ArtLayer
from photoshop.api._layerSet import LayerSet
from photoshop.api.enumerations import ElementPlacement, RasterizeType

from src import APP
from src.helpers.adjustments import create_color_layer, create_gradient_layer
from src.helpers.colors import get_color, rgb_white
from src.helpers.layers import merge_layers
from src.helpers.masks import create_mask, enter_mask_channel, enter_rgb_channel
from src.helpers.selection import select_canvas
from src.schema.colors import GradientConfig

from ..helpers import copy, paste


# TODO fix the original function in Proxyshop
def copy_to_mask(
    target: ArtLayer | LayerSet,
    source: ArtLayer | LayerSet | None = None,
):
    docref = APP.instance.activeDocument
    if source:
        docref.activeLayer = source
    docsel = docref.selection
    select_canvas(docref)
    copy()
    docsel.deselect()

    docref.activeLayer = target
    create_mask()
    enter_mask_channel()
    # The pasting threw an error in the original function for some reason
    # even though the operation succeeded in Photoshop
    paste()
    enter_rgb_channel()


def create_mask_from(
    apply_to: Iterable[ArtLayer | LayerSet], layers: Iterable[ArtLayer]
) -> None:
    background = create_color_layer(rgb_white(), None, clipped=False)
    layers_to_merge: list[ArtLayer | LayerSet] = [background]
    for layer in layers:
        duplicate = layer.duplicate(background, ElementPlacement.PlaceBefore)
        duplicate.visible = True
        layers_to_merge.append(duplicate)
    merged = merge_layers(layers_to_merge)
    merged.rasterize(RasterizeType.EntireLayer)
    for layer in apply_to:
        copy_to_mask(layer, merged)
    merged.remove()


def copy_canvas() -> None:
    docref = APP.instance.activeDocument
    select_canvas(docref)
    docref.selection.copy()
    docref.selection.deselect()


def create_gradient_mask(
    colors: list[GradientConfig],
    layer: ArtLayer | LayerSet | None,
    rotation: float | None = None,
    scale: float | None = None,
    dither: bool | None = None,
) -> None:
    rotation = rotation if rotation is not None else 0
    scale = scale if scale is not None else 100
    dither = dither if dither is not None else True

    doc = APP.instance.activeDocument

    new_layer = doc.artLayers.add()

    gradient_layer = create_gradient_layer(
        colors,
        new_layer,
        clipped=False,
        rotation=rotation,
        scale=scale,
        dither=dither,
    )
    gradient_layer.move(doc.layers[0], ElementPlacement.PlaceBefore)
    doc.activeLayer = gradient_layer
    gradient_layer.rasterize(RasterizeType.EntireLayer)
    copy_canvas()
    gradient_layer.remove()

    create_mask(layer)
    enter_mask_channel()
    doc.paste()
    enter_rgb_channel()


def create_mask_reference_layer(
    colors: list[GradientConfig],
    mask_group: LayerSet,
    rotation: float | None = None,
    scale: float | None = None,
    dither: bool | None = None,
):
    doc = APP.instance.activeDocument

    new_layer = doc.artLayers.add()
    new_layer.move(mask_group, ElementPlacement.PlaceInside)
    create_gradient_mask(colors, new_layer, rotation, scale, dither)
    return new_layer


def create_bw_mask_colors(first: float, second: float) -> list[GradientConfig]:
    return [
        {
            "color": get_color((255, 255, 255)),
            "location": first * 4096,
            "midpoint": 50,
        },
        {
            "color": get_color((0, 0, 0)),
            "location": (second + 0.05) * 4096,
            "midpoint": 50,
        },
    ]


def create_n_horizontal_reference_masks(
    n: int, locations: list[float], mask_group: LayerSet
):
    if len(locations) < (2 * (n - 1)):
        raise ValueError(
            f"Invalid locations for {n} colors. Got {len(locations)} locations but {2 * (n - 1)} are required."
        )
    reference_masks: list[ArtLayer] = []
    for i in range(n - 1):
        mask_layer = create_mask_reference_layer(
            create_bw_mask_colors(locations[2 * i], locations[2 * i + 1]),
            mask_group,
        )
        mask_layer.name = f"{i + 1}/{n}"
        reference_masks.append(mask_layer)
    return reference_masks
