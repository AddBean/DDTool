"""Paint the tray popup while keeping QMenu's navigation and submenu handling."""

from pathlib import Path

from PySide6.QtCore import QRect, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter
from PySide6.QtWidgets import QApplication, QMenu, QProxyStyle, QStyle, QStyleOptionMenuItem

ICONS = Path(__file__).parent / "qml" / "icons"
SHADOW = 14
MARGIN = SHADOW + 6


class TrayStyle(QProxyStyle):
    def __init__(self, bridge):
        super().__init__("Fusion")
        self.bridge = bridge

    @property
    def dark(self):
        theme = self.bridge.theme
        return theme == "dark" or (theme == "system" and
                                   QApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark)

    def pixelMetric(self, metric, option=None, widget=None):
        pm = QStyle.PixelMetric
        if metric in (pm.PM_MenuHMargin, pm.PM_MenuVMargin):
            return MARGIN
        if metric == pm.PM_MenuPanelWidth:
            return 0
        if metric == pm.PM_SubMenuOverlap:
            return 2 * SHADOW + 2
        return super().pixelMetric(metric, option, widget)

    def styleHint(self, hint, option=None, widget=None, returnData=None):
        if hint == QStyle.StyleHint.SH_Menu_Scrollable:
            return 1
        return super().styleHint(hint, option, widget, returnData)

    def sizeFromContents(self, kind, option, size, widget=None):
        if kind == QStyle.ContentsType.CT_MenuItem:
            if option.menuItemType == QStyleOptionMenuItem.MenuItemType.Separator:
                return QSize(1, 11)
            width = option.fontMetrics.horizontalAdvance(option.text.replace("&&", "&"))
            return QSize(min(360, max(248, width + 72)), 36)
        return super().sizeFromContents(kind, option, size, widget)

    def drawPrimitive(self, element, option, painter, widget=None):
        if element != QStyle.PrimitiveElement.PE_PanelMenu:
            return super().drawPrimitive(element, option, painter, widget)
        painter.save()
        # Clear the backing store, including pixels outside the rounded panel.
        painter.setCompositionMode(QPainter.CompositionMode_Source)
        painter.fillRect(widget.rect(), Qt.transparent)
        painter.setCompositionMode(QPainter.CompositionMode_SourceOver)
        painter.setRenderHint(QPainter.Antialiasing)
        panel = QRectF(widget.rect()).adjusted(SHADOW, SHADOW, -SHADOW, -SHADOW)
        painter.setPen(Qt.NoPen)
        dark = self.dark
        for i in range(SHADOW - 3, 0, -1):
            alpha = round((SHADOW - 2 - i) * (2 if dark else 1))
            painter.setBrush(QColor(5, 12, 26, alpha))
            painter.drawRoundedRect(panel.adjusted(-i, 2-i, i, 2+i), 12+i, 12+i)
        painter.setPen(QColor("#414854" if self.dark else "#dbe1eb"))
        painter.setBrush(QColor("#22262d" if self.dark else "#fafbfd"))
        painter.drawRoundedRect(panel, 12, 12)
        painter.restore()

    @staticmethod
    def _icon(painter, icon, rect, color):
        pixmap = icon.pixmap(rect.size(), painter.device().devicePixelRatioF())
        if pixmap.isNull():
            return
        tint = QPainter(pixmap)
        tint.setCompositionMode(QPainter.CompositionMode_SourceIn)
        tint.fillRect(pixmap.rect(), color)
        tint.end()
        painter.drawPixmap(rect, pixmap)

    def drawControl(self, element, option, painter, widget=None):
        if element == QStyle.ControlElement.CE_MenuScroller:
            painter.save()
            painter.setRenderHint(QPainter.Antialiasing)
            painter.fillRect(option.rect, QColor("#22262d" if self.dark else "#fafbfd"))
            painter.translate(option.rect.center())
            if option.state & QStyle.State_UpArrow:
                painter.rotate(180)
            self._icon(painter, QIcon(str(ICONS / "chevron-down.svg")), QRect(-8, -8, 16, 16),
                       QColor("#aeb8c7" if self.dark else "#6b7587"))
            painter.restore()
            return
        if element == QStyle.ControlElement.CE_MenuEmptyArea:
            return
        if element != QStyle.ControlElement.CE_MenuItem:
            return super().drawControl(element, option, painter, widget)
        painter.save()
        try:
            self._row(option, painter, widget)
        finally:
            painter.restore()

    def _row(self, option, painter, widget):
        dark = self.dark
        rect = option.rect
        mid = rect.center().y()
        types = QStyleOptionMenuItem.MenuItemType
        if option.menuItemType == types.Separator:
            painter.setPen(QColor("#3d444e" if dark else "#e2e5e9"))
            painter.drawLine(rect.left()+7, mid, rect.right()-7, mid)
            return
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        if option.state & QStyle.State_Selected:
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor("#314665" if dark else "#e4edfa"))
            painter.drawRoundedRect(rect, 6, 6)
        blue = QColor("#9ec9ff" if dark else "#3866aa")
        muted = QColor("#aeb8c7" if dark else "#6b7587")
        action = widget.actionAt(rect.center())
        font = widget.font()
        if action and action.property("trayHeader"):
            font.setPixelSize(12)
            painter.setFont(font)
            painter.setPen(muted)
            painter.drawText(rect.adjusted(11, 0, -10, 0), Qt.AlignVCenter | Qt.AlignLeft, "常用操作")
            painter.setPen(blue)
            painter.drawText(rect.adjusted(11, 0, -10, 0), Qt.AlignVCenter | Qt.AlignRight, "管理")
            return
        self._icon(painter, option.icon, QRect(rect.x() + 10, mid - 8, 18, 18), blue)
        label = rect.adjusted(38, 0, -12, 0)
        if option.menuItemType == types.SubMenu:
            self._icon(painter, QIcon(str(ICONS / "chevron-right.svg")),
                       QRect(rect.right() - 24, mid - 7, 16, 16), muted)
            label.adjust(0, 0, -22, 0)
        status = action.property("trayStatus") if action else None
        if status:
            font.setPixelSize(12)
            painter.setFont(font)
            painter.setPen(QColor("#70d9b3" if dark else "#158357"))
            painter.drawText(label, Qt.AlignRight | Qt.AlignVCenter, status)
            label.adjust(0, 0, -painter.fontMetrics().horizontalAdvance(status)-12, 0)
        painter.setFont(widget.font())
        painter.setPen(QColor("#f0f3f8" if dark else "#25282e"))
        text = painter.fontMetrics().elidedText(option.text.replace("&&", "&"), Qt.ElideMiddle, label.width())
        painter.drawText(label, Qt.AlignLeft | Qt.AlignVCenter, text)


class TrayMenu(QMenu):
    def __init__(self, style, parent=None):
        super().__init__(parent)
        self.setStyle(style)
        # Windows needs a frameless top-level widget for per-pixel alpha.
        self.setWindowFlags(self.windowFlags() | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        font = self.font()
        font.setPixelSize(14)
        self.setFont(font)

    def group(self, icon, title):
        menu = TrayMenu(self.style(), self)
        menu.setTitle(title)
        menu.setIcon(icon)
        self.addMenu(menu)
        return menu
