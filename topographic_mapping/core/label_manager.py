"""
Label manager
"""

import re
import json
from dataclasses import dataclass
from typing import Dict
from pathlib import Path

from qgis.PyQt.QtCore import QSizeF

from qgis.core import (
    Qgis,
    QgsVectorLayer,
    QgsFeatureRequest,
    QgsFeature,
    QgsRenderContext,
    QgsTextDocument,
    QgsTextDocumentMetrics,
    QgsMapToPixel,
    QgsTextFormat,
    QgsVectorLayerUtils,
)

from .project_controller import ProjectController
from .state_manager import StateManager

RESOURCES_DIR = Path(__file__) / ".." / ".." / "resources"


@dataclass()
class LabelProperties:
    """
    Encapsulates label properties
    """

    label_text: str | None = None
    label_feature: QgsFeature | None = None
    label_width: float | None = None


class LabelManager:
    """
    Responsible for labeling logic
    """

    _DEFINITIONS = {}

    TEXT_SOURCE = "text_string"
    FONT_SIZE = "size"
    CHARACTER_PLACEMENT = "charplace"
    CHARACTER_SPACING = "chardistance"
    WORD_SPACING = "text_word_spacing_distance"
    LINE_PLACEMENT = "placement"
    LINE_OFFSET = "offset"
    TEXT_ANCHOR = "textanchor"
    LABEL_ANCHOR = "labelanchor"

    def __init__(
        self, project_controller: ProjectController, state_manager: StateManager
    ):
        self._project_controller = project_controller
        self._state_manager = state_manager

    @staticmethod
    def label_defaults_dict() -> Dict:
        if not LabelManager._DEFINITIONS:
            definition_file = (RESOURCES_DIR / "label_defaults.json").resolve()
            with open(definition_file) as json_file:
                LabelManager._DEFINITIONS = json.load(json_file)

        return LabelManager._DEFINITIONS

    @staticmethod
    def character_placement_from_string(string: str | None) -> Qgis.CurvedLabelMode:
        """
        Converts a text string to a character placement
        """
        return {
            "default": Qgis.CurvedLabelMode.Default,
            "charactersatvertices": Qgis.CurvedLabelMode.PlaceCharactersAtVertices,
            "stretchcharacterspacingtofit": Qgis.CurvedLabelMode.StretchCharacterSpacingToFitLine,
            "stretchwordspacingtofit": Qgis.CurvedLabelMode.StretchWordSpacingToFitLine,
        }.get(string.lower() if string else None, Qgis.CurvedLabelMode.Default)

    @staticmethod
    def character_placement_to_string(placement: Qgis.CurvedLabelMode) -> str:
        """
        Converts a character placement to a text string
        """
        return {
            Qgis.CurvedLabelMode.Default: "Default",
            Qgis.CurvedLabelMode.PlaceCharactersAtVertices: "CharactersAtVertices",
            Qgis.CurvedLabelMode.StretchCharacterSpacingToFitLine: "StretchCharacterSpacingToFit",
            Qgis.CurvedLabelMode.StretchWordSpacingToFitLine: "StretchWordSpacingToFit",
        }[placement]

    @staticmethod
    def line_placement_from_string(string: str | None) -> Qgis.LabelLinePlacementFlag:
        """
        Converts a text string to a line placement
        """
        return {
            "al": Qgis.LabelLinePlacementFlag.AboveLine,
            "bl": Qgis.LabelLinePlacementFlag.BelowLine,
            "ol": Qgis.LabelLinePlacementFlag.OnLine,
        }.get(string.lower() if string else None, Qgis.LabelLinePlacementFlag.OnLine)

    @staticmethod
    def line_placement_to_string(placement: Qgis.LabelLinePlacementFlag) -> str:
        """
        Converts a line placement to a text string
        """
        return {
            Qgis.LabelLinePlacementFlag.AboveLine: "AL",
            Qgis.LabelLinePlacementFlag.BelowLine: "BL",
            Qgis.LabelLinePlacementFlag.OnLine: "OL",
        }[placement]

    @staticmethod
    def text_anchor_from_string(string: str | None) -> Qgis.TextAnchorPoint:
        """
        Converts a text string to a text anchor
        """
        return {
            "center": Qgis.TextAnchorPoint.CenterOfText,
            "start": Qgis.TextAnchorPoint.StartOfText,
            "end": Qgis.TextAnchorPoint.EndOfText,
        }.get(string.lower() if string else None, Qgis.TextAnchorPoint.StartOfText)

    @staticmethod
    def text_anchor_to_string(anchor: Qgis.TextAnchorPoint) -> str:
        """
        Converts a text anchor to a text string
        """
        return {
            Qgis.TextAnchorPoint.StartOfText: "start",
            Qgis.TextAnchorPoint.CenterOfText: "center",
            Qgis.TextAnchorPoint.EndOfText: "end",
            Qgis.TextAnchorPoint.FollowPlacement: "follow",
        }[anchor]

    @staticmethod
    def style_for_feature_type(feature_type: str, sub_type: str | None) -> str:
        """
        Returns the label style name for a given feature type and subtype
        """
        label_definitions = LabelManager.label_defaults_dict()
        if feature_type not in label_definitions["styles_for_feature_types"]:
            return label_definitions["default_style"]

        styles_for_feature_types = label_definitions["styles_for_feature_types"]
        if isinstance(styles_for_feature_types[feature_type], str):
            return styles_for_feature_types[feature_type]

        if sub_type in styles_for_feature_types[feature_type]:
            return styles_for_feature_types[feature_type][sub_type]

        return label_definitions["default_style"]

    @staticmethod
    def style_definition(style_name: str) -> Dict[str, object]:
        """
        Returns the style definition for the specified style
        """
        label_definitions = LabelManager.label_defaults_dict()
        return label_definitions["label_styles"][style_name]

    @staticmethod
    def style_definition_for_feature_type(
        feature_type: str, sub_type: str | None
    ) -> Dict[str, object]:
        """
        Returns the style definition for the specified feature type
        """
        style_name = LabelManager.style_for_feature_type(feature_type, sub_type)
        return LabelManager.style_definition(style_name)

    def label_metrics(
        self, render_context: QgsRenderContext, text: str, label_feature: QgsFeature
    ) -> QgsTextDocumentMetrics | None:
        label_target = self._project_controller.label_target_layer()
        if not label_target:
            return None

        labeling = label_target.labeling()
        if labeling is None:
            return None

        expression_context = label_target.createExpressionContext()
        expression_context.setFeature(label_feature)
        render_context.setExpressionContext(expression_context)

        label_settings = labeling.settings()
        text_format = label_settings.format()

        text_format.setDataDefinedProperties(label_settings.dataDefinedProperties())
        text_format.updateDataDefinedProperties(render_context)

        document = QgsTextDocument.fromTextAndFormat([text], text_format)

        text_metrics = QgsTextDocumentMetrics.calculateMetrics(
            document, text_format, render_context
        )
        return text_metrics

    def create_render_context(self) -> QgsRenderContext:
        """
        Creates a render context suitable for labeling calculations
        """
        label_target = self._project_controller.label_target_layer()

        rc = QgsRenderContext()

        ref_scale = 50000.0
        if (
            label_target
            and label_target.renderer()
            and label_target.renderer().referenceScale() > 0
        ):
            ref_scale = label_target.renderer().referenceScale()
        rc.setRendererScale(ref_scale)
        rc.setSymbologyReferenceScale(ref_scale)
        dpi = 96.0
        rc.setMapToPixel(
            QgsMapToPixel.fromScale(
                ref_scale,
                label_target.crs().mapUnits()
                if label_target
                else Qgis.DistanceUnit.Unknown,
                dpi,
            )
        )
        rc.setDpiTarget(dpi)
        rc.setScaleFactor(dpi / 25.4)
        return rc

    def create_label_feature(self, source_feature: QgsFeature) -> QgsFeature | None:
        """
        Creates a label feature corresponding to a source feature
        """
        label_target_layer = self._project_controller.label_target_layer()
        if label_target_layer is None:
            return None

        # todo -- move to project controller
        feature_type = source_feature["type"]
        try:
            sub_type = source_feature["subtype"]
        except KeyError:
            sub_type = None

        style_defaults = LabelManager.style_definition_for_feature_type(
            feature_type, sub_type
        )

        attributes = {}
        for p, v in style_defaults.items():
            field_index = label_target_layer.fields().lookupField(p)
            if field_index >= 0:
                attributes[field_index] = v

        attributes[
            label_target_layer.fields().lookupField(LabelManager.TEXT_SOURCE)
        ] = source_feature["name"]

        new_feature = QgsVectorLayerUtils.createFeature(
            label_target_layer, attributes=attributes
        )

        return new_feature

    def get_width_for_label(
        self, label_feature: QgsFeature, render_context: QgsRenderContext
    ) -> float:
        """
        Returns the required map unit width for a feature's label
        """
        document_metrics = self.label_metrics(
            render_context, label_feature[LabelManager.TEXT_SOURCE], label_feature
        )
        if document_metrics is None:
            return 0

        # grow by a small amount to ensure text fully fits at different sizes/styles/zoom levels
        text_width_painter_units = (
            document_metrics.documentSize(
                Qgis.TextLayoutMode.Labeling, Qgis.TextOrientation.Horizontal
            ).width()
            * 1.02
        )

        return render_context.convertToMapUnits(
            text_width_painter_units, Qgis.RenderUnit.Pixels
        )

    def get_label_properties_for_feature(
        self, layer: QgsVectorLayer, fid: int
    ) -> LabelProperties:
        """
        Returns the required map unit width for a feature's label
        """
        label_target = self._project_controller.label_target_layer()
        if not label_target:
            return LabelProperties()

        if not label_target.isEditable():
            label_target.startEditing()

        rc = self.create_render_context()

        request = QgsFeatureRequest()
        request.setFilterFid(fid)
        # todo - project not private
        request.setDestinationCrs(
            label_target.crs(), self._project_controller._project.transformContext()
        )
        for feature in layer.getFeatures(request):
            label_feature = self.create_label_feature(feature)
            if label_feature is None:
                continue

            text_width_map_units = self.get_width_for_label(label_feature, rc)

            return LabelProperties(
                label_feature[LabelManager.TEXT_SOURCE],
                label_feature,
                text_width_map_units,
            )

        return LabelProperties()

    def get_text_format(
        self, label_feature: QgsFeature, render_context: QgsRenderContext
    ) -> QgsTextFormat | None:
        """
        Returns the evaluated text format for a given label feature.
        """
        label_target = self._project_controller.label_target_layer()
        if not label_target:
            return None

        labeling = label_target.labeling()
        if labeling is None:
            return None

        expression_context = label_target.createExpressionContext()
        expression_context.setFeature(label_feature)
        render_context.setExpressionContext(expression_context)

        label_settings = labeling.settings()
        text_format = label_settings.format()
        text_format.setDataDefinedProperties(label_settings.dataDefinedProperties())
        text_format.updateDataDefinedProperties(render_context)
        return text_format

    def wrap_label_text(
        self,
        label_feature: QgsFeature,
        text_format: QgsTextFormat,
        target_map_unit_width: float | None,
        render_context: QgsRenderContext,
        line_height_multiplier: float,
    ) -> tuple[str, QSizeF]:
        """
        Calculates line breaks on whitespace/punctuation to fit label text within the target map unit width.

        Returns a tuple containing:
          1. The wrapped text string with newline characters inserted.
          2. The total size (width, height in pixels) occupied by the wrapped text document.
        """
        text_val = label_feature.attribute(LabelManager.TEXT_SOURCE)
        if text_val is None or not str(text_val):
            return "", QSizeF(0.0, 0.0)

        raw_text = str(text_val)

        # break into words on whitespace, or after special break characters (eg hyphens)
        tokens = re.findall(r"[^\s-]+[-\s]*|[-\s]+", raw_text)
        if not tokens:
            tokens = [raw_text]

        lines = []
        current_line = ""

        target_pixel_width = (
            render_context.convertToPainterUnits(
                target_map_unit_width, Qgis.RenderUnit.MapUnits
            )
            if target_map_unit_width is not None
            else None
        )

        text_format = QgsTextFormat(text_format)
        text_format.setLineHeight(text_format.lineHeight() * line_height_multiplier)

        for token in tokens:
            candidate = current_line + token

            # measure width of candidate line
            document = QgsTextDocument.fromTextAndFormat(
                [candidate.rstrip()], text_format
            )
            text_metrics = QgsTextDocumentMetrics.calculateMetrics(
                document, text_format, render_context
            )
            candidate_width = text_metrics.documentSize(
                Qgis.TextLayoutMode.Labeling, Qgis.TextOrientation.Horizontal
            ).width()

            # accept token if within max width or if starting a new line
            if (
                target_pixel_width is None or candidate_width <= target_pixel_width
            ) or not current_line:
                current_line = candidate
            else:
                lines.append(current_line.rstrip())
                current_line = token

        if current_line:
            lines.append(current_line.rstrip())

        wrapped_text = "\n".join(lines)

        # metrics for the final multi-line document
        document = QgsTextDocument.fromTextAndFormat(lines, text_format)
        final_metrics = QgsTextDocumentMetrics.calculateMetrics(
            document, text_format, render_context
        )

        doc_size = final_metrics.documentSize(
            Qgis.TextLayoutMode.Labeling, Qgis.TextOrientation.Horizontal
        )

        doc_size_map_units = QSizeF(
            render_context.convertToMapUnits(doc_size.width(), Qgis.RenderUnit.Pixels),
            render_context.convertToMapUnits(doc_size.height(), Qgis.RenderUnit.Pixels),
        )

        return wrapped_text, doc_size_map_units
