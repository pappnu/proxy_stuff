from _ctypes import COMError
from collections.abc import Callable, Iterable
from functools import cached_property
from logging import getLogger
from pathlib import Path

from photoshop.api._artlayer import ArtLayer
from photoshop.api._document import Document
from photoshop.api._layerSet import LayerSet
from photoshop.api.enumerations import ElementPlacement, LayerKind, SaveOptions
from pydantic import BaseModel, ValidationError

from src._state import PATH
from src.gui.qml.models.file_dialog_model import FileMode
from src.helpers.document import save_document_psd
from src.helpers.layers import duplicate_layer, getLayer, getLayerSet
from src.helpers.masks import apply_mask_to_layer_fx, copy_layer_mask
from src.templates._core import BaseTemplate
from src.utils.adobe import ReferenceLayer
from src.utils.asynchronic import async_to_sync
from src.utils.data_structures import find_item

from .helpers import copy_layer, has_layer_mask
from .restore import find_file_in_directory

_logger = getLogger(__name__)


class ExtraLayerConfig(BaseModel):
    name: str
    after_layer: str | None
    is_clipping: bool
    is_nesting_related: bool = False


_adjustment_layer_kinds = (
    LayerKind.BlackAndWhiteLayer,
    LayerKind.BrightnessContrastLayer,
    LayerKind.ChannelMixerLayer,
    LayerKind.ColorBalanceLayer,
    LayerKind.ColorLookup,
    LayerKind.CurvesLayer,
    LayerKind.ExposureLayer,
    LayerKind.HueSaturationLayer,
    LayerKind.InversionLayer,
    LayerKind.LevelsLayer,
    LayerKind.PhotoFilterLayer,
    LayerKind.PosterizeLayer,
    LayerKind.SelectiveColorLayer,
    LayerKind.ThresholdLayer,
    LayerKind.Vibrance,
)


def is_adjustment_layer(layer: ArtLayer):
    return layer.kind in _adjustment_layer_kinds


class BackupAndRestore(BaseTemplate):
    _pending_backup_document: Document | None = None

    # region Settings

    @cached_property
    def save_backup(self) -> bool:
        return self.config.get_bool_setting(section="BACKUP", key="Save", default=False)

    @cached_property
    def load_backup(self) -> bool:
        return self.config.get_bool_setting(section="BACKUP", key="Load", default=False)

    @cached_property
    def backup_directory(self) -> Path:
        if (
            setting := (
                self.config.get_setting(section="BACKUP", key="Directory", default=None)
            )
        ) and setting:
            return Path(setting)
        return PATH.OUT / "backup"

    @cached_property
    def prompt_for_art_backup(self) -> bool:
        return self.config.get_bool_setting(
            section="BACKUP", key="Art.Prompt", default=True
        )

    @cached_property
    def backup_adjustment_layers(self) -> bool:
        return self.config.get_bool_setting(
            section="BACKUP", key="Backup.Adjustment.Layers", default=True
        )

    @cached_property
    def nest_frame_elements(self) -> bool:
        return self.config.get_bool_setting(
            section="BACKUP", key="Nest.Layers", default=False
        )

    # endregion Settings

    # region Backup Properties

    # For some reason using a cached property here leads to an error in make_backup
    # if a backup is first loaded and then made anew
    @property
    def layers_to_seek_masks_from(self) -> Iterable[ArtLayer | LayerSet | None]:
        raise NotImplementedError

    # For some reason using a cached property here leads to an error in make_backup
    # if a backup is first loaded and then made anew
    @property
    def layers_to_copy(self) -> Iterable[ArtLayer | LayerSet | None]:
        return (self.art_layer,)

    # endregion Backup Properties

    # region Nesting

    @property
    def nesting_config(
        self,
    ) -> dict[str, tuple[ArtLayer | LayerSet, ArtLayer | LayerSet]]:
        """A structure that defines which layers will be nested under which
        groups. The dict keys define the top level groups that will be created
        and the tuples tell the intervals of layers to nest.

        Example:
            ```
            {
                "frame_elements": (
                    self.pt_group,
                    self.background_group,
                )
            }
            ```"""
        return {}

    @cached_property
    def hooks(self) -> list[Callable[[], None]]:
        hooks = super().hooks
        if self.nest_frame_elements:
            hooks.extend((self._nest_layers, self._restore_nesting_backup))
        return hooks

    def _nest_layers(self) -> None:
        self.app.activeDocument = self.docref
        layers = [*self.docref.layers]
        layer_order = {layer.id: index for index, layer in enumerate(layers)}

        for name, (first_layer, last_layer) in self.nesting_config.items():
            first_index = layer_order[first_layer.id]
            last_index = layer_order[last_layer.id]
            if first_index > last_index:
                raise ValueError(
                    f"First layer for nesting group {name!r} must precede its last layer in document order."
                )

            layers_to_nest = layers[first_index : last_index + 1]
            group = self.docref.layerSets.add()
            group.name = name
            group.move(layers_to_nest[-1], ElementPlacement.PlaceAfter)
            # Photoshop API doesn't support ElementPlacement.PlaceInside
            # for moving a LayerSet inside another LayerSet so we have to
            # work around it by moving layers relative to a temp layer
            # inside the new group.
            temp_layer = group.artLayers.add()
            for layer in reversed(layers_to_nest):
                layer.move(temp_layer, ElementPlacement.PlaceAfter)
            temp_layer.remove()

    def _restore_nesting_backup(self) -> None:
        backup_doc = self._pending_backup_document
        if not backup_doc:
            return

        template_doc = self.docref
        try:
            for name in self.nesting_config:
                self.app.activeDocument = template_doc
                if not (group := getLayerSet(name, template_doc)):
                    continue

                self.app.activeDocument = backup_doc
                if (bak_layer := getLayer(name, backup_doc)) and has_layer_mask(
                    bak_layer
                ):
                    temp_layer = copy_layer(bak_layer, relative_layer=group)
                    self.app.activeDocument = template_doc
                    copy_layer_mask(temp_layer, group)
                    temp_layer.remove()
                    try:
                        apply_mask_to_layer_fx(group)
                    except COMError:
                        _logger.warning(
                            f"Couldn't apply backup mask to layer fx for: {group.name}"
                        )

            for backup_layer in backup_doc.artLayers:
                try:
                    conf = ExtraLayerConfig.model_validate_json(backup_layer.name)
                except ValidationError:
                    continue
                if not conf.is_nesting_related:
                    continue

                relative_layer: Document | ArtLayer | LayerSet = template_doc
                if conf.after_layer:
                    found_layer = find_item(
                        template_doc.layers,
                        lambda item, config=conf: item.name == config.after_layer,
                    )
                    if found_layer is not None:
                        relative_layer = found_layer

                duplicate = duplicate_layer(
                    backup_layer,
                    name=conf.name,
                    relative_to=relative_layer,
                    element_placement=ElementPlacement.PlaceAfter,
                )
                if conf.is_clipping:
                    self.app.activeDocument = template_doc
                    duplicate.grouped = True
        finally:
            backup_doc.close(SaveOptions.DoNotSaveChanges)
            self.app.activeDocument = template_doc
            self._pending_backup_document = None

    # endregion Nesting

    # region Execution

    def load_artwork(
        self,
        art_file: str | Path | None = None,
        art_layer: ArtLayer | None = None,
        art_reference: ReferenceLayer | None = None,
    ) -> None:
        art_restored = False
        if self.load_backup:
            art_restored = self.restore_backup()
        if not art_restored:
            super().load_artwork(art_file, art_layer, art_reference)

    @cached_property
    def save_mode(self) -> Callable[[Path, Document | None], None]:
        if self.save_backup:
            default = super().save_mode

            def save(path: Path, docref: Document | None = None) -> None:
                self.make_backup()
                default(path, docref)

            return save
        return super().save_mode

    # endregion Execution

    # region Backup logic

    def make_backup(self) -> bool:
        layers_to_copy = self.layers_to_copy
        layers_to_seek_masks_from = [*self.layers_to_seek_masks_from]
        if self.nest_frame_elements:
            for name in self.nesting_config:
                if group := getLayerSet(name):
                    layers_to_seek_masks_from.append(group)

        if layers_to_seek_masks_from or layers_to_copy:
            template_doc = self.app.activeDocument
            try:
                backup_doc = self.app.documents.add(
                    width=template_doc.width, height=template_doc.height
                )

                default_backup_doc_layer = backup_doc.artLayers[0]
                backed_up_something = False

                art_layer = self.art_layer
                for layer in layers_to_copy:
                    if layer:
                        if (
                            art_layer
                            and layer.name == art_layer.name
                            and self.prompt_for_art_backup
                            and self.message_dialog
                            and not async_to_sync(
                                self.message_dialog.open_message_dialog_async(
                                    title="Backup art layer?",
                                    text="Do you want to copy the art layer to the backup?",
                                )
                            )
                        ):
                            continue
                        self.app.activeDocument = template_doc
                        copy_layer(layer, relative_layer=default_backup_doc_layer)
                        backed_up_something = True

                for layer in layers_to_seek_masks_from:
                    self.app.activeDocument = template_doc
                    if layer and has_layer_mask(layer):
                        temp_layer = template_doc.artLayers.add()
                        temp_layer.name = layer.name
                        copy_layer_mask(layer, temp_layer)
                        copy_layer(temp_layer, relative_layer=default_backup_doc_layer)
                        temp_layer.remove()
                        backed_up_something = True

                if self.backup_adjustment_layers:
                    prev: ArtLayer | LayerSet | None = None
                    nesting_group_names: set[str] = (
                        set(self.nesting_config) if self.nest_frame_elements else set()
                    )
                    nesting_related_adjustments: set[int] = set()
                    for lyr in self.docref.layers:
                        is_nesting_related = (
                            not isinstance(lyr, LayerSet)
                            and is_adjustment_layer(lyr)
                            and prev is not None
                            and (
                                prev.name in nesting_group_names
                                or prev.id in nesting_related_adjustments
                            )
                        )
                        if (
                            not isinstance(lyr, LayerSet)
                            and is_adjustment_layer(lyr)
                            and not find_item(
                                layers_to_copy,
                                lambda item, layr=lyr: (
                                    bool(item) and item.name == layr.name
                                ),
                            )
                            and not find_item(
                                layers_to_seek_masks_from,
                                lambda item, layr=lyr: (
                                    bool(item) and item.name == layr.name
                                ),
                            )
                        ):
                            conf = ExtraLayerConfig(
                                name=lyr.name,
                                after_layer=prev.name if prev else None,
                                is_clipping=lyr.grouped,
                                is_nesting_related=is_nesting_related,
                            )
                            duplicate_layer(
                                lyr, name=conf.model_dump_json(), relative_to=backup_doc
                            )
                            backed_up_something = True
                        if is_nesting_related:
                            nesting_related_adjustments.add(lyr.id)
                        prev = lyr

                if backed_up_something:
                    self.app.activeDocument = backup_doc
                    default_backup_doc_layer.isBackgroundLayer = False
                    default_backup_doc_layer.remove()

                    self.backup_directory.mkdir(exist_ok=True)
                    save_document_psd(
                        self.backup_directory / self.output_file_name.name, backup_doc
                    )

                backup_doc.close(SaveOptions.DoNotSaveChanges)

                return True
            except Exception as exc:
                _logger.warning(
                    f"Failed to make a backup of <b>{self.layout.display_name}</b>",
                    exc_info=exc,
                )
            finally:
                self.app.activeDocument = template_doc
        return False

    def restore_backup(self) -> bool:
        initialfile = find_file_in_directory(
            self.backup_directory,
            self.layout.name,
        )

        # Ask which backup to use
        if self.file_dialog and (
            file := async_to_sync(
                self.file_dialog.select_files(
                    title="Select backup",
                    initial_dir=self.backup_directory,
                    file_mode=FileMode.OpenFile,
                    # Suggest backups with same card name by default
                    filters=[
                        *(
                            (
                                f"Card ({self.layout.name.strip().lower().replace(' ', '*')}*.psd)",
                            )
                            if initialfile
                            else ()
                        ),
                        self.file_dialog.PSD_FILTER,
                        self.file_dialog.ALL_FILTER,
                    ],
                    dialog_id="backup_document_selector",
                )
            )
        ):
            template_doc = self.app.activeDocument
            backup_doc = self.app.open(file[0].toLocalFile())

            was_art_restored = False

            # Copy layers from backup
            art_layer = self.art_layer
            art_layer_name = art_layer.name if art_layer else ""
            for layer in self.layers_to_copy:
                if layer:
                    self.app.activeDocument = backup_doc
                    if bak_layer := getLayer(layer.name):
                        layer_copy = copy_layer(
                            bak_layer,
                            relative_layer=layer,
                            insertion_location=ElementPlacement.PlaceBefore,
                        )
                        self.app.activeDocument = template_doc
                        layer_copy.name = layer.name
                        was_art_restored = layer.name == art_layer_name
                        # Merge is used here to work around the fact that we can't just
                        # delete the old layer and copy a new one in its place
                        # because it might be cached in a property.
                        layer_copy.merge()

            # Copy masks from backup
            for layer in self.layers_to_seek_masks_from:
                if layer:
                    self.app.activeDocument = backup_doc
                    if (
                        bak_layer := getLayer(layer.name, backup_doc)
                    ) and has_layer_mask(bak_layer):
                        temp_layer = copy_layer(bak_layer, relative_layer=layer)
                        self.app.activeDocument = template_doc
                        copy_layer_mask(temp_layer, layer)
                        temp_layer.remove()
                        try:
                            apply_mask_to_layer_fx(layer)
                        except COMError:
                            _logger.warning(
                                f"Couldn't apply backup mask to layer fx for: {layer.name}"
                            )

            template_doc_layers = [*template_doc.layers]
            for layer in backup_doc.artLayers:
                try:
                    conf = ExtraLayerConfig.model_validate_json(layer.name)
                    if self.nest_frame_elements and conf.is_nesting_related:
                        continue
                    duplicate = duplicate_layer(
                        layer,
                        name=conf.name,
                        relative_to=find_item(
                            template_doc_layers,
                            lambda item, config=conf: item.name == config.after_layer,
                        )
                        if conf.after_layer
                        else None,
                        element_placement=ElementPlacement.PlaceAfter,
                    )
                    if conf.is_clipping:
                        self.app.activeDocument = template_doc
                        duplicate.grouped = True
                except ValidationError:
                    pass

            if self.nest_frame_elements:
                self._pending_backup_document = backup_doc
            else:
                backup_doc.close()
            self.app.activeDocument = template_doc

            return was_art_restored
        return False

    # endregion Backup logic
