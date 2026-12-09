import re
import json
import os
import shutil
from typing import Tuple

from collections.abc import Iterator
from pathlib import Path
from qgis.PyQt.QtCore import QObject, pyqtSignal, QUrl
from qgis.PyQt.QtNetwork import QNetworkReply

from qgis.core import (
    Qgis,
    QgsGeometry,
    QgsProject,
    QgsMapLayer,
    QgsProviderRegistry,
    QgsVectorLayer,
    QgsEditorWidgetSetup,
    QgsDefaultValue,
    QgsExpression,
    QgsValueMapFieldFormatter,
    QgsNetworkContentFetcher,
    QgsFieldConstraints,
)

from .stored_object_manager import STORED_OBJECT_MANAGER

from .constants import CURRENT_FEATURE_TYPE_VAR_NAME
from .enums import EditMode

BASE_SCHEMAS_DIR = Path(__file__) / ".." / ".." / "schemas"
BASE_SCHEMA_URL = "https://d1jzh93b1t1cv.cloudfront.net/schema/v0.3/"


class ProjectController(QObject):
    feature_types_found = pyqtSignal(object)
    feature_types_removed = pyqtSignal(object)
    map_sheet_layer_loaded = pyqtSignal()
    map_sheet_layer_unloaded = pyqtSignal()
    label_target_layer_changed = pyqtSignal()
    schema_downloads_failed = pyqtSignal(object)

    MAP_SHEET_LAYER_NAME_SUFFIX = "_map_sheet"
    LABEL_TARGET_NAME_SUFFIX = "_carto_text"

    @staticmethod
    def schemas_path() -> str:
        """
        Returns the path to the schema files
        """
        path = STORED_OBJECT_MANAGER.get_plugin_data_path("schemas")
        if not os.path.exists(path):
            os.makedirs(path)
        return path

    def __init__(
        self, project: QgsProject, parent: QObject | None, update_schemas: bool = False
    ):
        super().__init__(parent)

        self._project = project
        self.feature_types: list[str | dict[str, list[str]]] = []

        self._pending_schema_downloads = {}
        self._schema_errors = set()
        self.initialize_schemas(update_schemas)

    def initialize_schemas(self, update_schemas: bool):
        dest_path = Path(self.schemas_path())
        reference_path = BASE_SCHEMAS_DIR.resolve()
        for p in reference_path.glob("*.json"):
            dest_schema = dest_path / p.name
            if not dest_schema.exists():
                # copy initial schema file as provided in plugin, as a starting point
                shutil.copy(p, dest_schema)

            if update_schemas:
                # trigger attempt to update
                this_schema_url = (
                    f"https://d1jzh93b1t1cv.cloudfront.net/schema/v0.3/{p.name}"
                )
                fetcher = QgsNetworkContentFetcher()
                fetcher.setProperty("schema", p.name)
                fetcher.setProperty("schema_name", p.stem)
                fetcher.finished.connect(self._schema_fetched)
                fetcher.fetchContent(QUrl(this_schema_url))
                self._pending_schema_downloads[p.name] = fetcher

        if not update_schemas:
            self._all_schemas_fetched()

    def _schema_fetched(self):
        sender = self.sender()

        schema = sender.property("schema")
        del self._pending_schema_downloads[schema]

        if sender.reply().error() == QNetworkReply.NetworkError.NoError:
            dest_path = Path(self.schemas_path())
            dest_schema = dest_path / schema
            if dest_schema.exists():
                dest_schema.unlink()

            content = sender.contentAsString()
            try:
                json.loads(content)
                with open(dest_schema, "wt", encoding="utf8") as f_out:
                    f_out.write(content)
            except json.JSONDecodeError:
                self._schema_errors.add(sender.property("schema_name"))
        else:
            self._schema_errors.add(sender.property("schema_name"))

        if not self._pending_schema_downloads:
            self._all_schemas_fetched()

    def _all_schemas_fetched(self):
        for _, layer in self._project.mapLayers().items():
            self._initialize_layer(layer)

        self._project.layersAdded.connect(self._update_project_layers)
        self._project.layersWillBeRemoved.connect(self._project_layers_removed)

        if self._schema_errors:
            self.schema_downloads_failed.emit(self._schema_errors)

    def feature_layer_names(self) -> list[Tuple[str, QgsVectorLayer]]:
        """
        Returns a list of all relevant layer names corresponding to known feature
        types
        """
        names = []
        for layer in self.feature_layers():
            parts = QgsProviderRegistry.instance().decodeUri(
                layer.providerType(), layer.source()
            )
            layer_name = parts.get("layerName")
            if not isinstance(layer_name, str) or not layer_name:
                continue

            layer_name = ProjectController.clean_layer_name(layer_name)
            names.append((layer_name, layer))

        return names

    def _update_project_layers(self, layers: list[QgsMapLayer]):
        label_layer = self.label_target_layer()

        for layer in layers:
            self._initialize_layer(layer)

        for layer in layers:
            if layer and layer == self.label_target_layer():
                # auto set labeling layer as editable
                layer.startEditing()
                self.label_target_layer_changed.emit()

    def _project_layers_removed(self, layers: list[str]):
        previous_label_layer = self.label_target_layer()

        label_layer_changed = False
        for layer_id in layers:
            label_layer_changed |= bool(
                previous_label_layer and previous_label_layer.id() == layer_id
            )
            map_layer = self._project.mapLayer(layer_id)
            if map_layer is None:
                continue

            self._remove_layer(map_layer)

        if label_layer_changed:
            self.label_target_layer_changed.emit()

    @staticmethod
    def clean_layer_name(name: str) -> str:
        match = re.match(r"(.*)_product_view", name)
        if match:
            return match.group(1)
        return name

    @staticmethod
    def _has_schema(layer: QgsMapLayer) -> bool:
        parts = QgsProviderRegistry.instance().decodeUri(
            layer.providerType(), layer.source()
        )
        layer_name = parts.get("layerName")
        if not isinstance(layer_name, str) or not layer_name:
            return False
        layer_name = ProjectController.clean_layer_name(layer_name)

        schema_file = (
            Path(ProjectController.schemas_path()) / (layer_name + ".json")
        ).resolve()
        return schema_file.exists()

    def _initialize_layer(self, layer: QgsMapLayer):
        if not isinstance(layer, QgsVectorLayer):
            return

        parts = QgsProviderRegistry.instance().decodeUri(
            layer.providerType(), layer.source()
        )
        layer_name = parts.get("layerName")
        if not isinstance(layer_name, str) or not layer_name:
            return
        layer_name = ProjectController.clean_layer_name(layer_name)

        schema_file = (
            Path(ProjectController.schemas_path()) / (layer_name + ".json")
        ).resolve()
        if schema_file.exists():
            with open(schema_file, "rt") as f:
                contents = json.loads(f.read())
            self._set_layer_schema(layer, contents)

            layer.setProperty("_parent_feature_type", layer_name)

        layer_types = self._collect_feature_types_from_layer(layer)
        if layer_types is not None:
            layer.startEditing()

        if layer_types is not None and not layer_types in self.feature_types:
            self.feature_types.append(layer_types)
            self.feature_types_found.emit(layer_types)

        if layer_name.lower().endswith(self.MAP_SHEET_LAYER_NAME_SUFFIX):
            self.map_sheet_layer_loaded.emit()

    def parent_feature_type_from_layer(self, layer: QgsVectorLayer) -> str | None:
        """
        Returns the parent feature type of the given layer
        """
        return layer.property("_parent_feature_type") or None

    def default_feature_type_from_layer(self, layer: QgsVectorLayer) -> str | None:
        """
        Returns the default feature type of the given layer
        """
        return layer.property("_default_sub_type") or None

    def _remove_layer(self, layer: QgsMapLayer):
        if not isinstance(layer, QgsVectorLayer):
            return

        parts = QgsProviderRegistry.instance().decodeUri(
            layer.providerType(), layer.source()
        )
        layer_name = parts.get("layerName")
        if not isinstance(layer_name, str) or not layer_name:
            return

        layer_name = ProjectController.clean_layer_name(layer_name)
        layer_types = self._collect_feature_types_from_layer(layer)
        if layer_types is not None:
            self.feature_types = [t for t in self.feature_types if t != layer_types]
            self.feature_types_removed.emit(layer_types)

        if layer_name.lower().endswith(self.MAP_SHEET_LAYER_NAME_SUFFIX):
            self.map_sheet_layer_unloaded.emit()

    @staticmethod
    def _set_layer_schema(layer: QgsVectorLayer, schema: dict):
        properties = schema["properties"]
        fields = layer.fields()
        edit_form_config = layer.editFormConfig()
        for name, _property in properties.items():
            field_index = fields.lookupField(name)
            if field_index < 0:
                continue

            edit_widget_setup = layer.editorWidgetSetup(field_index)
            description = _property.get("description")
            if description:
                try:
                    layer.setFieldCustomComment(field_index, str(description))
                except AttributeError:
                    # requires QGIS 4.2
                    layer.setFieldAlias(field_index, str(description))

            if "minimum" in _property:
                config = edit_widget_setup.config()
                config["Min"] = float(_property["minimum"])
                config["Max"] = float(_property["maximum"])
                edit_widget_setup = QgsEditorWidgetSetup("Range", config)
                # not nullable

            elif "$ref" in _property:
                ref = _property["$ref"][len("#/$defs/") :]
                definition = schema["$defs"][ref]
                if "enum" in definition:
                    enum_values = definition["enum"]
                    config = edit_widget_setup.config()
                    config["map"] = [{e: e} for e in enum_values]
                    edit_widget_setup = QgsEditorWidgetSetup("ValueMap", config)
                    # not nullable

            const_value = None
            is_nullable = False
            if "anyOf" in _property:
                string_options = []
                ref_options = []
                for _type in _property["anyOf"]:
                    if _type.get("type") == "null":
                        is_nullable = True
                    if _type.get("type") == "string" and "const" in _type:
                        string_options.append(_type["const"])
                    elif "$ref" in _type:
                        ref_options.append(_type["$ref"])

                if string_options:
                    if ref_options:
                        raise AssertionError("Unexpected ref_options")
                    config = edit_widget_setup.config()
                    config["map"] = [{opt: opt} for opt in string_options]
                    if is_nullable:
                        config["map"].append(
                            {"<NULL>": QgsValueMapFieldFormatter.NULL_VALUE}
                        )
                    edit_widget_setup = QgsEditorWidgetSetup("ValueMap", config)

                    # TO CONFIRM:
                    if name == "type":
                        layer.setProperty("_default_sub_type", string_options[0])
                elif ref_options:
                    if len(ref_options) != 1:
                        raise AssertionError(
                            "Unexpected ref_options length {}".format(len(ref_options))
                        )
                    ref = ref_options[0][len("#/$defs/") :]
                    definition = schema["$defs"][ref]
                    if "enum" in definition:
                        enum_values = definition["enum"]
                        config = edit_widget_setup.config()
                        config["map"] = [{e: e} for e in enum_values]
                        if is_nullable:
                            config["map"].append(
                                {"<NULL>": QgsValueMapFieldFormatter.NULL_VALUE}
                            )
                        edit_widget_setup = QgsEditorWidgetSetup("ValueMap", config)
            elif "const" in _property:
                const_value = _property["const"]

            if "default" in _property:
                default_value = QgsDefaultValue(
                    QgsExpression.quotedValue(_property["default"])
                )
                layer.setDefaultValueDefinition(field_index, default_value)

            if not is_nullable:
                layer.setFieldConstraint(
                    field_index,
                    QgsFieldConstraints.Constraint.ConstraintNotNull,
                    QgsFieldConstraints.ConstraintStrength.ConstraintStrengthHard,
                )

            # special logic that overrides schema settings:
            if name == "type":
                if const_value:
                    default_value = QgsDefaultValue(
                        QgsExpression.quotedValue(const_value)
                    )
                    edit_form_config.setReadOnly(field_index, True)
                else:
                    default_feature_type = layer.property("_default_sub_type")
                    if default_feature_type:
                        default_value = QgsDefaultValue(
                            f"coalesce(@{CURRENT_FEATURE_TYPE_VAR_NAME}, '{default_feature_type}')"
                        )
                    else:
                        default_value = QgsDefaultValue(
                            f"@{CURRENT_FEATURE_TYPE_VAR_NAME}"
                        )
                layer.setDefaultValueDefinition(field_index, default_value)
            elif name == "id":
                default_value = QgsDefaultValue("uuid('WithoutBraces')")
                layer.setDefaultValueDefinition(field_index, default_value)
                layer.setFieldSplitPolicy(
                    field_index, Qgis.FieldDomainSplitPolicy.DefaultValue
                )
                layer.setFieldMergePolicy(
                    field_index, Qgis.FieldDomainMergePolicy.LargestGeometry
                )
            elif name == "created_at":
                default_value = QgsDefaultValue("now()")
                layer.setDefaultValueDefinition(field_index, default_value)
            elif name == "updated_at":
                default_value = QgsDefaultValue("now()")
                default_value.setApplyOnUpdate(True)
                layer.setDefaultValueDefinition(field_index, default_value)
            elif const_value:
                default_value = QgsDefaultValue(QgsExpression.quotedValue(const_value))
                layer.setDefaultValueDefinition(field_index, default_value)
                edit_form_config.setReadOnly(field_index, True)

            layer.setEditorWidgetSetup(field_index, edit_widget_setup)

        # hide special columns
        field_index = fields.lookupField("product_geom")
        if field_index >= 0:
            layer.setEditorWidgetSetup(field_index, QgsEditorWidgetSetup("Hidden", {}))

        layer.setEditFormConfig(edit_form_config)

    @staticmethod
    def _collect_feature_types_from_layer(
        layer: QgsMapLayer,
    ) -> None | dict[str, list[str]] | str:
        if not isinstance(layer, QgsVectorLayer):
            return None

        parts = QgsProviderRegistry.instance().decodeUri(
            layer.providerType(), layer.source()
        )
        layer_name = parts.get("layerName")
        if not isinstance(layer_name, str) or not layer_name:
            return None

        layer_name = ProjectController.clean_layer_name(layer_name)

        feature_type_idx = layer.fields().lookupField("type")
        if feature_type_idx < 0:
            return None

        edit_widget_setup = layer.editorWidgetSetup(feature_type_idx)
        sub_types = []
        if edit_widget_setup.type() == "ValueMap":
            for _item in edit_widget_setup.config()["map"]:
                for k, v in _item.items():
                    if v != QgsValueMapFieldFormatter.NULL_VALUE and v != layer_name:
                        sub_types.append(v)

        if sub_types:
            return {layer_name: sub_types}

        return layer_name

    def editable_vector_layers(self) -> Iterator[QgsVectorLayer]:
        """
        Returns an iterator over all editable vector layers
        """
        for _, layer in self._project.mapLayers().items():
            if not isinstance(layer, QgsVectorLayer) or layer.readOnly():
                continue

            yield layer

    def layer_for_feature_type(self, parent_feature_type: str) -> QgsVectorLayer | None:
        """
        Returns the layer containing features of the specified type
        """
        for layer in self.editable_vector_layers():
            parts = QgsProviderRegistry.instance().decodeUri(
                layer.providerType(), layer.source()
            )
            layer_name = parts.get("layerName")
            if not isinstance(layer_name, str) or not layer_name:
                continue

            layer_name = ProjectController.clean_layer_name(layer_name)

            if layer_name == parent_feature_type:
                return layer
        return None

    def _find_layer_with_suffix(self, suffix: str) -> QgsVectorLayer | None:
        """
        Returns the layer matching the given suffix
        """
        for _, layer in self._project.mapLayers().items():
            if not isinstance(layer, QgsVectorLayer) or layer.readOnly():
                continue

            parts = QgsProviderRegistry.instance().decodeUri(
                layer.providerType(), layer.source()
            )
            layer_name = parts.get("layerName")
            if not isinstance(layer_name, str) or not layer_name:
                continue

            layer_name = ProjectController.clean_layer_name(layer_name)

            if layer_name.lower().endswith(suffix):
                return layer
        return None

    def map_sheet_layer(self) -> QgsVectorLayer | None:
        """
        Returns the map sheet layer
        """
        return self._find_layer_with_suffix(self.MAP_SHEET_LAYER_NAME_SUFFIX)

    def label_target_layer(self) -> QgsVectorLayer | None:
        """
        Returns the label target layer
        """
        candidate_layer = self._find_layer_with_suffix(self.LABEL_TARGET_NAME_SUFFIX)
        if candidate_layer is None or candidate_layer.labeling() is None:
            return None

        return candidate_layer

    def working_geopackage_path(self) -> str | None:
        """
        Attempts to determine the current working geopackage data path
        """
        for layer in self.feature_layers():
            if layer.readOnly():
                continue

            parts = QgsProviderRegistry.instance().decodeUri(
                layer.providerType(), layer.source()
            )
            path = parts.get("path")
            if not isinstance(path, str) or not path:
                continue

            if path and Path(path).suffix == ".gpkg":
                return path

        return None

    def feature_layers(self) -> Iterator[QgsVectorLayer]:
        """
        Returns an iterator over all feature layers
        """
        for _, layer in self._project.mapLayers().items():
            if not isinstance(layer, QgsVectorLayer):
                continue

            parts = QgsProviderRegistry.instance().decodeUri(
                layer.providerType(), layer.source()
            )

            layer_name = parts.get("layerName")
            if not isinstance(layer_name, str) or not layer_name:
                continue

            layer_name = ProjectController.clean_layer_name(layer_name)

            if not any([t for t in self.feature_types if t != layer_name]):
                continue

            yield layer

        return None

    def editable_vector_layers_in_gpkg(
        self, geopackage_path: str
    ) -> Iterator[QgsVectorLayer]:
        """
        Returns an iterator over all editable vector layers
        """
        for _, layer in self._project.mapLayers().items():
            if not isinstance(layer, QgsVectorLayer) or layer.readOnly():
                continue

            parts = QgsProviderRegistry.instance().decodeUri(
                layer.providerType(), layer.source()
            )

            path = parts.get("path")
            if path != geopackage_path:
                continue

            yield layer

    def set_edit_mode(self, geopackage_path: str, mode: EditMode):
        for layer in self.editable_vector_layers_in_gpkg(geopackage_path):
            parts = QgsProviderRegistry.instance().decodeUri(
                layer.providerType(), layer.source()
            )
            layer_name = parts.get("layerName")
            if not isinstance(layer_name, str) or not layer_name:
                continue

            if layer_name and mode == EditMode.RealWorld:
                match = re.match(r"(.*)_product_view", layer_name)
                if match:
                    parts["layerName"] = match.group(1)
                    encoded_source = QgsProviderRegistry.instance().encodeUri(
                        layer.providerType(), parts
                    )
                    layer.setDataSource(
                        encoded_source, layer.name(), layer.providerType()
                    )

            elif mode == EditMode.ProductData:
                if self._has_schema(layer):
                    product_view_name = f"{layer_name}_product_view"
                    parts["layerName"] = product_view_name
                    encoded_source = QgsProviderRegistry.instance().encodeUri(
                        layer.providerType(), parts
                    )
                    layer.setDataSource(
                        encoded_source, layer.name(), layer.providerType()
                    )

    def reset_product_view_edits(self, geopackage_path: str):
        """
        For all matching layers in the project, resets all product view edits
        """
        for layer in self.editable_vector_layers_in_gpkg(geopackage_path):
            selection = layer.selectedFeatureIds()
            if not selection or not layer.isEditable():
                continue

            parts = QgsProviderRegistry.instance().decodeUri(
                layer.providerType(), layer.source()
            )
            layer_name = parts.get("layerName")
            match = re.match(r"(.*)_product_view", layer_name)
            layer.beginEditCommand("Reset product view edits")
            if match:
                # layer is set to product view -- so directly null geometries
                for fid in selection:
                    layer.changeGeometry(fid, QgsGeometry(), True)
            else:
                # layer is set to real-world view, so null product view binary field
                product_geom_idx = layer.fields().lookupField("product_geom")
                for fid in selection:
                    layer.changeAttributeValue(
                        fid, product_geom_idx, None, skipDefaultValues=True
                    )

            layer.endEditCommand()
