import math

from qgis.PyQt.QtCore import Qt, QPointF, QRectF
from qgis.PyQt.QtGui import QBrush, QColor, QPen, QPolygonF, QTransform, QPainterPath
from qgis.PyQt.QtXml import QDomDocument
from qgis.core import (
    Qgis,
    QgsMarkerSymbolLayer,
    QgsSymbolLayerAbstractMetadata,
    QgsColorUtils,
    QgsUnitTypes,
    QgsSymbolLayer,
    QgsSymbolLayerUtils,
    QgsMapUnitScale,
    QgsTextFormat,
    QgsTextRenderer,
    QgsReadWriteContext,
)


class MagneticDeclinationMarkerSymbolLayer(QgsMarkerSymbolLayer):
    """
    Custom marker symbol layer for a magnetic declination / G-M Angle diagram.
    """

    # size of grid north arrow vs overall symbol size
    RATIO_ARROW_SIZE = 0.85
    # size ratio for magnetic dec arrow vs grid north arrow
    RATIO_MAGNETIC_ARROW = 0.95

    RATIO_ARROW_HEAD_LENGTH = 0.09
    RATIO_ARROW_HEAD_WIDTH = 0.15
    MAGNETIC_ARROW_HEAD_PERPENDICULARITY = 0.1

    TEXT_PADDING_GRID_NORTH = 0.01
    TEXT_PADDING_MAGNETIC_NORTH = 0.03
    TEXT_ADJUSTMENT_MAGNETIC_NORTH = 0.95

    ARC_TEXT_MARGIN = 0.01

    def __init__(
        self,
        size: float = 20.0,
        color: QColor = QColor(0, 136, 204),
        declination_angle: float = 15.0,
        stroke_width: float = 0.5,
    ):
        super().__init__()
        self.setSize(size)
        self.setColor(color)
        self.setAngle(0.0)

        self._declination_angle = declination_angle
        self._stroke_width = stroke_width
        self._stroke_width_unit: Qgis.RenderUnit = Qgis.RenderUnit.Millimeters
        self._stroke_width_map_unit_scale = QgsMapUnitScale()

        self._text_format = QgsTextFormat()
        self._text_format.setColor(color)
        self._text_format.setSize(2.5)
        self._text_format.setSizeUnit(Qgis.RenderUnit.Millimeters)

    def layerType(self) -> str:
        return "MagneticDeclinationMarker"

    def declination_angle(self) -> float:
        return self._declination_angle

    def set_declination_angle(self, angle: float):
        self._declination_angle = angle

    def stroke_width(self) -> float:
        return self._stroke_width

    def set_stroke_width(self, width: float):
        self._stroke_width = width

    def stroke_width_unit(self) -> Qgis.RenderUnit:
        return self._stroke_width_unit

    def set_stroke_width_unit(self, unit: Qgis.RenderUnit):
        self._stroke_width_unit = unit

    def stroke_width_map_unit_scale(self) -> QgsMapUnitScale:
        return self._stroke_width_map_unit_scale

    def set_stroke_width_map_unit_scale(self, scale: QgsMapUnitScale):
        self._stroke_width_map_unit_scale = scale

    def text_format(self) -> QgsTextFormat:
        return self._text_format

    def set_text_format(self, format_: QgsTextFormat):
        self._text_format = format_

    def properties(self) -> dict:
        props = {
            "size": self.size(),
            "size_unit": QgsUnitTypes.encodeUnit(self.sizeUnit()),
            "size_map_unit_scale": QgsSymbolLayerUtils.encodeMapUnitScale(
                self.sizeMapUnitScale()
            ),
            "color": QgsColorUtils.colorToString(self.color()),
            "declination_angle": self._declination_angle,
            "angle": self.angle(),
            "offset": QgsSymbolLayerUtils.encodePoint(self.offset()),
            "offset_unit": QgsUnitTypes.encodeUnit(self.offsetUnit()),
            "offset_map_unit_scale": QgsSymbolLayerUtils.encodeMapUnitScale(
                self.offsetMapUnitScale()
            ),
            "stroke_width": str(self._stroke_width),
            "stroke_width_unit": QgsUnitTypes.encodeUnit(self._stroke_width_unit),
            "stroke_width_map_unit_scale": QgsSymbolLayerUtils.encodeMapUnitScale(
                self._stroke_width_map_unit_scale
            ),
        }

        doc = QDomDocument("TextFormat")
        elem = self._text_format.writeXml(doc, QgsReadWriteContext())
        doc.appendChild(elem)
        props["text_format_xml"] = doc.toString(-1)

        return props

    def clone(self) -> "MagneticDeclinationMarkerSymbolLayer":
        cloned = MagneticDeclinationMarkerSymbolLayer(
            self.size(),
            self.color(),
            self._declination_angle,
            self._stroke_width,
        )
        cloned.setSizeUnit(self.sizeUnit())
        cloned.setSizeMapUnitScale(self.sizeMapUnitScale())
        cloned.setAngle(self.angle())

        cloned.setOffset(self.offset())
        cloned.setOffsetUnit(self.offsetUnit())
        cloned.setOffsetMapUnitScale(self.offsetMapUnitScale())

        cloned.set_stroke_width_unit(self._stroke_width_unit)
        cloned.set_stroke_width_map_unit_scale(self._stroke_width_map_unit_scale)

        cloned.set_text_format(QgsTextFormat(self._text_format))

        self.copyDataDefinedProperties(cloned)
        self.copyPaintEffect(cloned)
        return cloned

    def bounds(self, point: QPointF, context) -> QRectF:
        scaled_size = context.renderContext().convertToPainterUnits(
            self.size(), self.sizeUnit()
        )
        margin = scaled_size * 0.05
        transform = QTransform()
        transform.translate(point.x(), point.y())
        return transform.mapRect(
            QRectF(
                -scaled_size / 2 - margin,
                -scaled_size - margin,
                scaled_size + 2 * margin,
                scaled_size + 2 * margin,
            )
        )

    def renderPoint(self, point: QPointF, context):
        painter = context.renderContext().painter()
        if not painter:
            return

        symbol_size = context.renderContext().convertToPainterUnits(
            self.size(), self.sizeUnit(), self.sizeMapUnitScale()
        )

        scaled_stroke = context.renderContext().convertToPainterUnits(
            self._stroke_width,
            self._stroke_width_unit,
            self._stroke_width_map_unit_scale,
        )

        stroke_color = self.color()
        if self.dataDefinedProperties().isActive(QgsSymbolLayer.Property.StrokeColor):
            context.setOriginalValueVariable(
                QgsSymbolLayerUtils.encodeColor(stroke_color)
            )
            stroke_color, _ = self.dataDefinedProperties().valueAsColor(
                QgsSymbolLayer.Property.StrokeColor,
                context.renderContext().expressionContext(),
                stroke_color,
            )

        decl_angle = self._declination_angle
        if self.dataDefinedProperties().isActive(QgsSymbolLayer.Property.LineAngle):
            context.setOriginalValueVariable(decl_angle)
            decl_angle, _ = self.dataDefinedProperties().valueAsDouble(
                QgsSymbolLayer.Property.LineAngle,
                context.renderContext().expressionContext(),
                decl_angle,
            )

        offset_x, offset_y = self.markerOffset(context)
        origin = QPointF(point.x() + offset_x, point.y() + offset_y)

        painter.save()

        symbol_angle = self.angle()
        if symbol_angle != 0:
            painter.translate(origin.x(), origin.y())
            painter.rotate(symbol_angle)
            painter.translate(-origin.x(), -origin.y())

        pen = QPen(stroke_color)
        pen.setWidthF(scaled_stroke)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)

        arrow_len = symbol_size * self.RATIO_ARROW_SIZE
        head_len = symbol_size * self.RATIO_ARROW_HEAD_LENGTH
        head_width = head_len * self.RATIO_ARROW_HEAD_WIDTH

        top_grid = QPointF(origin.x(), origin.y() - arrow_len)
        base_grid_head = QPointF(origin.x(), top_grid.y() + head_len)

        rad_decl = math.radians(-90 + decl_angle)
        mag_arrow_len = arrow_len * self.RATIO_MAGNETIC_ARROW
        top_mag = QPointF(
            origin.x() + mag_arrow_len * math.cos(rad_decl),
            origin.y() + mag_arrow_len * math.sin(rad_decl),
        )
        base_mag_shaft = QPointF(
            origin.x() + (mag_arrow_len - head_len * 0.85) * math.cos(rad_decl),
            origin.y() + (mag_arrow_len - head_len * 0.85) * math.sin(rad_decl),
        )

        # draw "V" lines
        path = QPainterPath()
        path.moveTo(base_grid_head)
        path.lineTo(origin)
        path.lineTo(base_mag_shaft)

        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)

        # draw arrow heads
        brush = QBrush(stroke_color)
        painter.setBrush(brush)

        painter.setPen(Qt.PenStyle.NoPen)

        grid_arrow = QPolygonF(
            [
                top_grid,
                QPointF(top_grid.x() - head_width, base_grid_head.y()),
                QPointF(top_grid.x() + head_width, base_grid_head.y()),
                top_grid,
            ]
        )
        painter.drawPolygon(grid_arrow)

        perp_sign = 1.0 if decl_angle >= 0 else -1.0
        perp_x = -math.sin(rad_decl) * perp_sign
        perp_y = math.cos(rad_decl) * perp_sign

        half_stroke = scaled_stroke / 2.0
        shift_x = -perp_x * half_stroke
        shift_y = -perp_y * half_stroke

        barb_sweep = head_len * self.MAGNETIC_ARROW_HEAD_PERPENDICULARITY

        outer_base_center = QPointF(
            origin.x() + (mag_arrow_len - head_len) * math.cos(rad_decl),
            origin.y() + (mag_arrow_len - head_len) * math.sin(rad_decl),
        )
        inner_base_center = QPointF(
            origin.x() + (mag_arrow_len - head_len - barb_sweep) * math.cos(rad_decl),
            origin.y() + (mag_arrow_len - head_len - barb_sweep) * math.sin(rad_decl),
        )

        mag_tip_shifted = QPointF(top_mag.x() + shift_x, top_mag.y() + shift_y)
        mag_base_shifted = QPointF(
            inner_base_center.x() + shift_x,
            inner_base_center.y() + shift_y,
        )
        barb_tip = QPointF(
            outer_base_center.x() + head_width * perp_x,
            outer_base_center.y() + head_width * perp_y,
        )

        mag_north_arrow_head = QPolygonF(
            [
                mag_tip_shifted,
                barb_tip,
                mag_base_shifted,
            ]
        )
        painter.drawPolygon(mag_north_arrow_head)

        # curved arc
        arc_radius = arrow_len * 0.62
        arc_rect = QRectF(
            origin.x() - arc_radius,
            origin.y() - arc_radius,
            2 * arc_radius,
            2 * arc_radius,
        )

        start_angle_qt = 90.0
        span_angle_qt = -decl_angle

        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        arc_path = QPainterPath()
        arc_path.arcMoveTo(arc_rect, start_angle_qt)
        arc_path.arcTo(arc_rect, start_angle_qt, span_angle_qt)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(arc_path)

        # text labels
        arc_intersect_y = origin.y() - arc_radius - (scaled_stroke / 2.0)
        right_edge_x = (
            origin.x()
            - (scaled_stroke / 2.0)
            - (symbol_size * self.TEXT_PADDING_GRID_NORTH)
        )
        grid_text_rect = QRectF(
            right_edge_x - symbol_size,  # arbitrary wide left bound
            arc_intersect_y,
            symbol_size,
            symbol_size,
        )
        QgsTextRenderer.drawText(
            grid_text_rect,
            0.0,
            Qgis.TextHorizontalAlignment.Right,
            ["GRID", "NORTH"],
            context.renderContext(),
            self._text_format,
            True,
            Qgis.TextVerticalAlignment.Top,
        )

        mag_arc_intersect = QPointF(
            origin.x() + arc_radius * math.cos(rad_decl),
            origin.y()
            + self.TEXT_ADJUSTMENT_MAGNETIC_NORTH * arc_radius * math.sin(rad_decl),
        )

        font_metrics = QgsTextRenderer.fontMetrics(
            context.renderContext(), self._text_format
        )
        top_pad = font_metrics.ascent() - font_metrics.capHeight()
        mag_top_y = mag_arc_intersect.y() - (scaled_stroke / 2.0) - top_pad

        mag_line_y_at_first_line = mag_top_y + font_metrics.ascent()
        dy_from_origin = mag_line_y_at_first_line - origin.y()
        mag_shaft_x = origin.x() - dy_from_origin * math.tan(math.radians(decl_angle))

        mag_w = font_metrics.horizontalAdvance("MAG.")
        north_w = font_metrics.horizontalAdvance("NORTH")
        block_w = max(mag_w, north_w)

        gap = (scaled_stroke / 2.0) + (symbol_size * self.TEXT_PADDING_MAGNETIC_NORTH)

        if decl_angle >= 0:
            mag_left_x = mag_shaft_x + gap - (block_w - mag_w) / 2.0
        else:
            mag_left_x = mag_shaft_x - gap - block_w + (block_w - mag_w) / 2.0

        mag_text_rect = QRectF(
            mag_left_x,
            mag_top_y,
            block_w,
            symbol_size,
        )
        QgsTextRenderer.drawText(
            mag_text_rect,
            0.0,
            Qgis.TextHorizontalAlignment.Center,
            ["MAG.", "NORTH"],
            context.renderContext(),
            self._text_format,
            True,
            Qgis.TextVerticalAlignment.Top,
        )

        def _build_centered_arc_baseline(
            radius: float, text: str, num_segments: int = 32
        ) -> QPolygonF:
            start_deg = min(0.0, decl_angle)
            end_deg = max(0.0, decl_angle)
            span_deg = end_deg - start_deg

            total_arc_len = radius * math.radians(span_deg)
            text_w = font_metrics.horizontalAdvance(text)

            start_offset_len = max(0.0, (total_arc_len - text_w) / 2.0)
            start_offset_deg = (
                math.degrees(start_offset_len / radius) if radius > 0 else 0.0
            )

            if text_w > total_arc_len and radius > 0:
                extra_deg = math.degrees((text_w - total_arc_len) / 2.0 / radius)
                eff_start = start_deg - extra_deg
                eff_end = end_deg + extra_deg
            else:
                eff_start = start_deg + start_offset_deg
                eff_end = end_deg

            poly = QPolygonF()
            for i in range(num_segments + 1):
                t = i / num_segments
                ang_rad = math.radians(-90.0 + eff_start + t * (eff_end - eff_start))
                poly.append(
                    QPointF(
                        origin.x() + radius * math.cos(ang_rad),
                        origin.y() + radius * math.sin(ang_rad),
                    )
                )
            return poly

        half_stroke = scaled_stroke / 2.0
        line_gap = symbol_size * self.ARC_TEXT_MARGIN

        gm_radius = arc_radius + half_stroke + line_gap
        gm_baseline = _build_centered_arc_baseline(gm_radius, "G - M")
        QgsTextRenderer.drawTextOnLine(
            gm_baseline,
            "G - M",
            context.renderContext(),
            self._text_format,
        )

        angle_radius = arc_radius - half_stroke - line_gap - font_metrics.capHeight()
        if angle_radius > 0:
            angle_baseline = _build_centered_arc_baseline(angle_radius, "Angle")
            QgsTextRenderer.drawTextOnLine(
                angle_baseline,
                "Angle",
                context.renderContext(),
                self._text_format,
            )

        painter.restore()


class MagneticDeclinationMarkerMetadata(QgsSymbolLayerAbstractMetadata):
    def __init__(self):
        super().__init__(
            "MagneticDeclinationMarker",
            "Magnetic Declination",
            Qgis.SymbolType.Marker,
        )

    def createSymbolLayer(self, props: dict) -> MagneticDeclinationMarkerSymbolLayer:
        res = MagneticDeclinationMarkerSymbolLayer(
            size=float(props.get("size", 20.0)),
            color=QgsColorUtils.colorFromString(props.get("color", "#0088cc")),
            declination_angle=float(props.get("declination_angle", 15.0)),
            stroke_width=float(props.get("stroke_width", 0.5)),
        )

        if "size_unit" in props:
            res.setSizeUnit(QgsUnitTypes.decodeRenderUnit(str(props["size_unit"]))[0])
        if "size_map_unit_scale" in props:
            res.setSizeMapUnitScale(
                QgsSymbolLayerUtils.decodeMapUnitScale(
                    str(props["size_map_unit_scale"])
                )
            )

        if "offset" in props:
            res.setOffset(QgsSymbolLayerUtils.decodePoint(str(props["offset"])))
        if "offset_unit" in props:
            res.setOffsetUnit(
                QgsUnitTypes.decodeRenderUnit(str(props["offset_unit"]))[0]
            )
        if "offset_map_unit_scale" in props:
            res.setOffsetMapUnitScale(
                QgsSymbolLayerUtils.decodeMapUnitScale(
                    str(props["offset_map_unit_scale"])
                )
            )

        if "stroke_width_unit" in props:
            res.set_stroke_width_unit(
                QgsUnitTypes.decodeRenderUnit(str(props["stroke_width_unit"]))[0]
            )
        if "stroke_width_map_unit_scale" in props:
            res.set_stroke_width_map_unit_scale(
                QgsSymbolLayerUtils.decodeMapUnitScale(
                    str(props["stroke_width_map_unit_scale"])
                )
            )

        if "text_format_xml" in props:
            doc = QDomDocument()
            doc.setContent(props["text_format_xml"])
            elem = doc.documentElement()
            fmt = QgsTextFormat()
            fmt.readXml(elem, QgsReadWriteContext())
            res.set_text_format(fmt)

        return res

    def createSymbolLayerWidget(self, layer):
        from topographic_mapping.gui.symbol_layers.magnetic_declination_widget import (
            MagneticDeclinationMarkerWidget,
        )

        return MagneticDeclinationMarkerWidget(layer)
