from qgis.PyQt import uic
from qgis.PyQt.QtCore import QPointF
from qgis.PyQt.QtWidgets import QWidget
from qgis.core import (
    Qgis,
    QgsSymbolLayer,
    QgsVectorLayer,
)
from qgis.gui import (
    QgsSymbolLayerWidget,
    QgsFontButton,
)

from topographic_mapping.core.symbol_layers.magnetic_declination import (
    MagneticDeclinationMarkerSymbolLayer,
)
from ..gui_utils import GuiUtils

Ui_MagneticDeclinationMarkerBaseWidget, _ = uic.loadUiType(
    GuiUtils.get_ui_file_path("widget_declination_marker.ui")
)


class MagneticDeclinationMarkerWidget(
    QgsSymbolLayerWidget, Ui_MagneticDeclinationMarkerBaseWidget
):
    """
    Configuration widget for MagneticDeclinationMarkerSymbolLayer.
    """

    @staticmethod
    def create(vector_layer: QgsVectorLayer):
        return MagneticDeclinationMarkerWidget(vector_layer)

    def __init__(self, vector_layer: QgsVectorLayer, parent: QWidget = None):
        super().__init__(parent, vector_layer)

        self.setupUi(self)

        self._vector_layer: QgsVectorLayer | None = vector_layer
        self._layer: MagneticDeclinationMarkerSymbolLayer | None = None

        self.declination_spin.setRange(-360.0, 360.0)
        self.declination_spin.setSuffix(" °")
        self.declination_spin.setValue(15.0)
        self.declination_spin.valueChanged.connect(self._on_declination_changed)

        self.spinSize.setRange(0.1, 1000.0)
        self.spinSize.setValue(20.0)
        self.spinSize.valueChanged.connect(self._on_size_changed)

        valid_units = [
            Qgis.RenderUnit.Millimeters,
            Qgis.RenderUnit.MetersInMapUnits,
            Qgis.RenderUnit.MapUnits,
            Qgis.RenderUnit.Pixels,
            Qgis.RenderUnit.Points,
            Qgis.RenderUnit.Inches,
        ]
        self.mSizeUnitWidget.setUnits(valid_units)
        self.mSizeUnitWidget.changed.connect(self._on_size_unit_changed)

        self.mStrokeWidthUnitWidget.setUnits(valid_units)

        self.mStrokeWidthSpinBox.valueChanged.connect(self._on_stroke_width_changed)
        self.mStrokeWidthUnitWidget.changed.connect(self._on_stroke_width_unit_changed)

        self.btnChangeColorStroke.colorChanged.connect(self._on_color_changed)

        self.btnTextFormat.setMode(QgsFontButton.Mode.ModeTextRenderer)
        self.btnTextFormat.changed.connect(self._on_text_format_changed)

        self.spinOffsetX.valueChanged.connect(self._on_offset_changed)
        self.spinOffsetY.valueChanged.connect(self._on_offset_changed)

        self.mOffsetUnitWidget.setUnits(valid_units)
        self.mOffsetUnitWidget.changed.connect(self._on_offset_unit_changed)

    def setSymbolLayer(self, layer: QgsSymbolLayer):
        if not layer or not isinstance(layer, MagneticDeclinationMarkerSymbolLayer):
            return

        self._layer = layer
        self._block_signals(True)

        self.declination_spin.setValue(self._layer.declination_angle())
        self.spinSize.setValue(self._layer.size())
        self.mSizeUnitWidget.setUnit(self._layer.sizeUnit())
        self.mSizeUnitWidget.setMapUnitScale(self._layer.sizeMapUnitScale())

        self.btnChangeColorStroke.setColor(self._layer.color())

        self.mStrokeWidthSpinBox.setValue(self._layer.stroke_width())
        self.mStrokeWidthUnitWidget.setUnit(self._layer.stroke_width_unit())
        self.mStrokeWidthUnitWidget.setMapUnitScale(
            self._layer.stroke_width_map_unit_scale()
        )

        self.btnTextFormat.setText("Text")
        self.btnTextFormat.setTextFormat(self._layer.text_format())

        self.spinOffsetX.setValue(self._layer.offset().x())
        self.spinOffsetY.setValue(self._layer.offset().y())
        self.mOffsetUnitWidget.setUnit(self._layer.offsetUnit())
        self.mOffsetUnitWidget.setMapUnitScale(self._layer.offsetMapUnitScale())

        self.registerDataDefinedButton(
            self.declination_ddbtn, QgsSymbolLayer.Property.LineAngle
        )
        self.registerDataDefinedButton(self.mSizeDDBtn, QgsSymbolLayer.Property.Size)
        self.registerDataDefinedButton(
            self.mStrokeColorDDBtn, QgsSymbolLayer.Property.StrokeColor
        )
        self.registerDataDefinedButton(
            self.mOffsetDDBtn, QgsSymbolLayer.Property.Offset
        )
        self.registerDataDefinedButton(
            self.mStrokeWidthDDBtn, QgsSymbolLayer.Property.StrokeWidth
        )

        self._block_signals(False)

    def symbolLayer(self) -> QgsSymbolLayer:
        return self._layer

    def _on_declination_changed(self, value: float):
        if self._layer:
            self._layer.set_declination_angle(value)
            self.changed.emit()

    def _on_size_changed(self, value: float):
        if self._layer:
            self._layer.setSize(value)
            self.changed.emit()

    def _on_size_unit_changed(self):
        if self._layer:
            self._layer.setSizeUnit(self.mSizeUnitWidget.unit())
            self._layer.setSizeMapUnitScale(self.mSizeUnitWidget.getMapUnitScale())
            self.changed.emit()

    def _on_color_changed(self, color):
        if self._layer:
            self._layer.setColor(color)
            self.changed.emit()

    def _on_stroke_width_changed(self, value: float):
        if self._layer:
            self._layer.set_stroke_width(value)
            self.changed.emit()

    def _on_stroke_width_unit_changed(self):
        if self._layer:
            self._layer.set_stroke_width_unit(self.mStrokeWidthUnitWidget.unit())
            self._layer.set_stroke_width_map_unit_scale(
                self.mStrokeWidthUnitWidget.getMapUnitScale()
            )
            self.changed.emit()

    def _on_text_format_changed(self):
        if self._layer:
            self._layer.set_text_format(self.btnTextFormat.textFormat())
            self.changed.emit()

    def _on_offset_changed(self):
        if self._layer:
            self._layer.setOffset(
                QPointF(self.spinOffsetX.value(), self.spinOffsetY.value())
            )
            self.changed.emit()

    def _on_offset_unit_changed(self):
        if self._layer:
            self._layer.setOffsetUnit(self.mOffsetUnitWidget.unit())
            self._layer.setOffsetMapUnitScale(self.mOffsetUnitWidget.getMapUnitScale())
            self.changed.emit()

    def _block_signals(self, block: bool):
        self.declination_spin.blockSignals(block)
        self.spinSize.blockSignals(block)
        self.mSizeUnitWidget.blockSignals(block)
        self.btnChangeColorStroke.blockSignals(block)
        self.mStrokeWidthSpinBox.blockSignals(block)
        self.mStrokeWidthUnitWidget.blockSignals(block)
        self.btnTextFormat.blockSignals(block)
        self.spinOffsetX.blockSignals(block)
        self.spinOffsetY.blockSignals(block)
        self.mOffsetUnitWidget.blockSignals(block)
