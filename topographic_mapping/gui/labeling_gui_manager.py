"""
Labeling GUI manager
"""

from functools import partial

from qgis.PyQt.QtCore import QObject
from qgis.PyQt.QtGui import QAction
from qgis.PyQt.QtWidgets import QMessageBox

from qgis.gui import QgsMapCanvas, QgsAdvancedDigitizingDockWidget, QgsMessageBar
from qgis.core import (
    QgsFeature,
    QgsPoint,
    QgsGeometry,
    QgsLineString,
    QgsCoordinateTransform,
    QgsProject,
    QgsCoordinateReferenceSystem,
    QgsCsException,
    QgsAnnotationPolygonItem,
    QgsVectorLayer,
)

from topographic_mapping.core import (
    LabelManager,
    StateManager,
    ProjectController,
    MarkupManager,
)

from .tool_registry import (
    ToolRegistry,
    PluginTool,
)

from .digitize_label_tool import DigitizeLabelTool
from .select_by_label_tool import SelectByLabelRectangleTool
from .label_wrap_tool import RewrapLabelTool
from .label_redraw_tool import RedrawLabelTool
from .label_move_tool import MoveLabelTool


class LabelingGuiManager(QObject):
    """
    Labeling GUI manager
    """

    def __init__(
        self,
        canvas: QgsMapCanvas,
        cad_dock: QgsAdvancedDigitizingDockWidget,
        message_bar: QgsMessageBar,
        parent: QObject | None = None,
    ):
        super().__init__(parent)
        self._canvas: QgsMapCanvas = canvas
        self._cad_dock: QgsAdvancedDigitizingDockWidget = cad_dock
        self._message_bar: QgsMessageBar = message_bar
        self._label_manager: LabelManager | None = None
        self._project_controller: ProjectController | None = None
        self._state_manager: StateManager | None = None
        self._create_label_action: QAction | None = None
        self._select_labels_action: QAction | None = None
        self._reset_label_action: QAction | None = None
        self._rewrap_label_action: QAction | None = None

        self._select_by_label_tool: SelectByLabelRectangleTool = (
            SelectByLabelRectangleTool(self._canvas, self._cad_dock)
        )

        self._digitize_label_tool = DigitizeLabelTool(self._canvas, self._cad_dock)
        self._digitize_label_tool.digitized.connect(self._on_label_digitized)

        self._rewrap_label_tool: RewrapLabelTool | None = None
        self._redraw_label_tool: RedrawLabelTool | None = None
        self._move_label_tool: MoveLabelTool | None = None

    def unregister(self):
        if self._digitize_label_tool:
            self._digitize_label_tool.deleteLater()
            self._digitize_label_tool = None

    def set_label_manager(self, manager: LabelManager):
        self._label_manager = manager

    def set_state_manager(self, manager: StateManager):
        self._state_manager = manager

    def set_project_controller(self, controller: ProjectController):
        self._project_controller = controller

    def register_tools(self, tool_registry: ToolRegistry):
        self._select_labels_action = tool_registry.custom_action(
            PluginTool.SelectLabels
        )
        self._select_labels_action.triggered.connect(self._select_labels)
        self._select_by_label_tool.deactivated.connect(
            partial(self._uncheck_action, self._select_labels_action)
        )

        self._create_label_action = tool_registry.custom_action(PluginTool.CreateLabel)
        self._create_label_action.triggered.connect(self._create_labels)

        self._reset_label_action = tool_registry.custom_action(PluginTool.ResetLabel)
        self._reset_label_action.triggered.connect(self._reset_labels)

        self._rewrap_label_tool = RewrapLabelTool(
            self._canvas, self._cad_dock, self._label_manager, self._project_controller
        )
        self._redraw_label_tool = RedrawLabelTool(
            self._canvas, self._cad_dock, self._label_manager, self._project_controller
        )
        self._move_label_tool = MoveLabelTool(
            self._canvas, self._cad_dock, self._label_manager, self._project_controller
        )

        self._rewrap_label_action = tool_registry.custom_action(PluginTool.RewrapLabel)
        self._rewrap_label_action.triggered.connect(self._rewrap_labels)

        self._rewrap_label_tool.deactivated.connect(
            partial(self._uncheck_action, self._rewrap_label_action)
        )

        self._redraw_label_action = tool_registry.custom_action(PluginTool.RedrawLabel)
        self._redraw_label_action.triggered.connect(self._redraw_labels)

        self._redraw_label_tool.deactivated.connect(
            partial(self._uncheck_action, self._redraw_label_action)
        )

        self._move_label_action = tool_registry.custom_action(PluginTool.MoveLabel)
        self._move_label_action.triggered.connect(self._move_label)
        self._move_label_tool.deactivated.connect(
            partial(self._uncheck_action, self._move_label_action)
        )

        tool_registry.custom_action(
            PluginTool.CreateBufferInAnnotation75
        ).triggered.connect(self._create_buffer_75)
        tool_registry.custom_action(
            PluginTool.CreateBufferInAnnotation80
        ).triggered.connect(self._create_buffer_80)
        tool_registry.custom_action(
            PluginTool.CreateBufferInAnnotation85
        ).triggered.connect(self._create_buffer_85)
        tool_registry.custom_action(
            PluginTool.CreateBufferInAnnotation90
        ).triggered.connect(self._create_buffer_90)

        tool_registry.custom_action(PluginTool.ClearAnnotations).triggered.connect(
            self._clear_annotations
        )

    def _uncheck_action(self, action):
        action.setChecked(False)

    def _select_labels(self):
        label_layer = self._project_controller.label_target_layer()
        label_layer = self._project_controller.label_target_layer()
        if not label_layer:
            self._message_bar.clearWidgets()
            self._message_bar.pushWarning("", "No carto text layer found in project")
            return

        self._select_by_label_tool.set_label_layer(label_layer)
        self._canvas.setMapTool(self._select_by_label_tool)

    def _rewrap_labels(self):
        label_layer = self._project_controller.label_target_layer()
        if not label_layer:
            self._message_bar.clearWidgets()
            self._message_bar.pushWarning("", "No carto text layer found in project")
            self._rewrap_label_action.setChecked(False)
            return

        if not label_layer.isEditable():
            label_layer.startEditing()

        self._canvas.setMapTool(self._rewrap_label_tool)

    def _redraw_labels(self):
        label_layer = self._project_controller.label_target_layer()
        if not label_layer:
            self._message_bar.clearWidgets()
            self._message_bar.pushWarning("", "No carto text layer found in project")
            self._redraw_label_action.setChecked(False)
            return

        selected_label_fids = label_layer.selectedFeatureIds()
        if not selected_label_fids:
            self._message_bar.clearWidgets()
            self._message_bar.pushWarning("", "No labels are selected")
            self._redraw_label_action.setChecked(False)
            return

        if len(selected_label_fids) > 1:
            self._message_bar.clearWidgets()
            self._message_bar.pushWarning(
                "", "The redraw labels tool works with a single selected label only"
            )
            self._redraw_label_action.setChecked(False)
            return

        if not label_layer.isEditable():
            label_layer.startEditing()

        self._canvas.setMapTool(self._redraw_label_tool)
        self._redraw_label_tool.set_target_feature(selected_label_fids[0])

    def _move_label(self):
        label_layer = self._project_controller.label_target_layer()
        if not label_layer:
            self._message_bar.clearWidgets()
            self._message_bar.pushWarning("", "No carto text layer found in project")
            self._redraw_label_action.setChecked(False)
            return

        if not label_layer.isEditable():
            label_layer.startEditing()

        self._canvas.setMapTool(self._move_label_tool)

    def _create_labels(self):
        target_layer = self._state_manager.current_layer()
        if not target_layer:
            self._message_bar.clearWidgets()
            self._message_bar.pushWarning("", "No active layer")
            return

        target_fids = target_layer.selectedFeatureIds()
        if not target_fids:
            self._message_bar.clearWidgets()
            self._message_bar.pushWarning(
                "", "Select a feature to create the label for first"
            )
            return

        target_fid = next(iter(target_fids))

        if not self._project_controller.label_target_layer():
            self._message_bar.clearWidgets()
            self._message_bar.pushWarning("", "No carto text layer found in project")
            return

        label_properties = self._label_manager.get_label_properties_for_feature(
            target_layer, target_fid
        )
        if not label_properties.label_text:
            self._message_bar.clearWidgets()
            self._message_bar.pushWarning("", "Selected feature has no label text")
            return

        label_layer = self._project_controller.label_target_layer()
        if not label_layer.isEditable():
            label_layer.startEditing()

        new_feature = QgsFeature(label_properties.label_feature)
        label_layer.addFeature(new_feature)

        self._digitize_label_tool.set_target_feature(new_feature.id())
        self._digitize_label_tool.set_target_layer(label_layer)
        self._digitize_label_tool.set_target_width(label_properties.label_width)

        self._digitize_label_tool._previous_tool = self._canvas.mapTool()

        self._canvas.setMapTool(self._digitize_label_tool)

    def _reset_labels(self):
        label_layer = self._project_controller.label_target_layer()
        if not label_layer:
            self._message_bar.clearWidgets()
            self._message_bar.pushWarning("", "No carto text layer found in project")
            return

        selected_label_fids = label_layer.selectedFeatureIds()
        if not selected_label_fids:
            self._message_bar.clearWidgets()
            self._message_bar.pushWarning("", "No labels are selected")
            return

        if not label_layer.isEditable():
            label_layer.startEditing()

        rc = self._label_manager.create_render_context()
        label_layer.beginEditCommand("Reset labels")
        for label_feature in label_layer.getSelectedFeatures():
            width = self._label_manager.get_width_for_label(label_feature, rc)

            label_geometry = label_feature.geometry()
            for part in label_geometry.constParts():
                start_pt = part.startPoint()
                break

            end_pt = QgsPoint(start_pt.x() + width, start_pt.y())
            line_geom = QgsGeometry(QgsLineString([start_pt, end_pt]))

            label_layer.changeGeometry(label_feature.id(), line_geom)
        label_layer.endEditCommand()

    def _create_buffer_75(self):
        self._create_buffer(75)

    def _create_buffer_80(self):
        self._create_buffer(80)

    def _create_buffer_85(self):
        self._create_buffer(85)

    def _create_buffer_90(self):
        self._create_buffer(90)

    def _create_buffer(self, distance: float):
        target_layer = self._state_manager.current_layer()
        if not target_layer:
            self._message_bar.clearWidgets()
            self._message_bar.pushWarning("", "No active layer")
            return

        target_fids = target_layer.selectedFeatureIds()
        if not target_fids:
            self._message_bar.clearWidgets()
            self._message_bar.pushWarning(
                "", "Select features to create the buffer for first"
            )
            return

        ct = QgsCoordinateTransform(
            target_layer.crs(),
            QgsCoordinateReferenceSystem("EPSG:2193"),
            QgsProject.instance().transformContext(),
        )
        source_features = target_layer.selectedFeatures()

        fill_symbol = MarkupManager.annotation_fill_symbol()

        annotation_layer = QgsProject.instance().mainAnnotationLayer()
        for f in source_features:
            geometry = f.geometry()
            try:
                geometry.transform(ct)
            except QgsCsException:
                self._message_bar.clearWidgets()
                self._message_bar.pushWarning(
                    "", "Could not transform geometry to EPSG:2193"
                )
                return

            buffered = geometry.buffer(distance, 8)
            if buffered.isEmpty():
                self._message_bar.clearWidgets()
                self._message_bar.pushWarning("", "Buffered geometry is empty")
                return

            item = QgsAnnotationPolygonItem(buffered.constGet().clone())
            item.setSymbol(fill_symbol.clone())
            annotation_layer.addItem(item)

        target_layer.removeSelection()

    def _clear_annotations(self):
        if (
            QMessageBox.question(
                self._canvas.window(),
                "Clear Annotations",
                "Are you sure you want to clear all annotation objects?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            == QMessageBox.StandardButton.Yes
        ):
            QgsProject.instance().mainAnnotationLayer().clear()

    def _on_label_digitized(self, fid: int):
        label_layer = self._project_controller.label_target_layer()
        self._state_manager.set_target_layer(label_layer)
        label_layer.selectByIds([fid], QgsVectorLayer.SelectBehavior.SetSelection)
