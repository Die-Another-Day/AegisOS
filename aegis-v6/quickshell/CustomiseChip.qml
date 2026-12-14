// AegisOS v6 — pill chip used by the Customise panel.
// Separate file (not an inline component) so it can own its Theme instance
// and react live to accent/animation changes in customise.conf.
import QtQuick

Rectangle {
    id: root
    required property string label
    required property bool selected
    signal clicked()

    Theme {
        id: theme
    }

    implicitWidth: chipText.implicitWidth + 22
    implicitHeight: 30
    radius: 15
    color: selected ? theme.accent : (chipMouse.containsMouse ? theme.panelHover : theme.panel)
    border.color: selected ? theme.accent : theme.border
    border.width: 1
    scale: chipMouse.pressed ? 0.95 : 1.0
    Behavior on color { ColorAnimation { duration: theme.durFast } }
    Behavior on scale { NumberAnimation { duration: theme.durFast; easing.type: theme.easeStandard } }

    Text {
        id: chipText
        anchors.centerIn: parent
        text: root.label
        color: root.selected ? theme.navy : theme.text
        font.family: theme.fontFamily
        font.pixelSize: 12
        font.bold: root.selected
    }
    MouseArea {
        id: chipMouse
        anchors.fill: parent
        hoverEnabled: true
        onClicked: root.clicked()
    }
}
