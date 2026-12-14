// AegisOS v6 — right-click desktop menu.
//
// A small PanelWindow anchored top-left whose margins are set to the click
// position by showAt(), so the menu opens exactly where the user
// right-clicked. It is shown by the desktop background window in shell.qml
// (a full-screen Background-layer PanelWindow whose MouseArea catches
// right-clicks) and, as a fallback, by Hyprland key/mouse binds calling
// `qs -c aegis ipc call aegis showDesktopMenu` (see README.md).
//
// Actions launch via Quickshell Process (see Exec.qml); Lock is a signal
// handled by shell.qml, which owns the WlSessionLock state.
import QtQuick
import QtQuick.Layouts
import Quickshell
import Quickshell.Wayland

PanelWindow {
    id: root

    property bool open: false
    property int anchorX: 100
    property int anchorY: 100
    property var menuScreen: null

    property bool closing: false
    property real menuOpacity: 0
    property real menuScale: 0.95
    visible: open || closing
    screen: menuScreen !== null ? menuScreen : Quickshell.screens[0]

    signal lockRequested()
    signal customiseRequested()

    anchors {
        top: true
        left: true
    }
    margins {
        top: anchorY
        left: anchorX
    }
    implicitWidth: 250
    implicitHeight: menuColumn.implicitHeight + 16
    color: "transparent"
    WlrLayershell.namespace: "aegis:desktopmenu"
    exclusionMode: ExclusionMode.Ignore
    exclusiveZone: 0

    Theme {
        id: theme
    }
    Exec {
        id: exec
    }

    Timer {
        id: exitTimer
        interval: theme.durFast + 60
        onTriggered: root.closing = false
    }

    function showAt(x, y, scr) {
        const s = scr ? scr : Quickshell.screens[0];
        root.menuScreen = s;
        // Keep the whole menu on-screen.
        root.anchorX = Math.max(8, Math.min(x, s.width - 270));
        root.anchorY = Math.max(8, Math.min(y, s.height - 370));
        root.menuOpacity = 0;
        root.menuScale = 0.95;
        root.closing = false;
        root.open = true;
        Qt.callLater(function () {
            root.menuOpacity = 1;
            root.menuScale = 1.0;
        });
    }

    function hide() {
        if (!root.open)
            return;
        root.open = false;
        root.closing = true;
        root.menuOpacity = 0;
        root.menuScale = 0.95;
        exitTimer.restart();
    }

    function doAction(action) {
        root.hide();
        if (action === "lock") {
            root.lockRequested();
        } else if (action === "poweroff") {
            exec.run(["systemctl", "poweroff"]);
        } else if (action === "reboot") {
            exec.run(["systemctl", "reboot"]);
        } else if (action === "terminal") {
            exec.runShell("foot || alacritty || xterm");
        } else if (action === "files") {
            exec.runShell("nautilus || thunar || dolphin || pcmanfm");
        } else if (action === "chrome") {
            exec.run(["google-chrome", "--ozone-platform-hint=auto"]);
        } else if (action === "tools") {
            exec.runShell("foot -e aegis-tools list || alacritty -e aegis-tools list || xterm -e aegis-tools list");
        } else if (action === "customise") {
            root.customiseRequested();
        } else if (action === "wallpaper") {
            // Pick a random wallpaper from the installed set and hand it
            // to swww (Phase 2 installs swww). Without swww, open the
            // wallpaper folder instead so the user can pick by hand.
            exec.runShell("p=$(ls /usr/share/aegis/wallpapers/*.png /usr/share/aegis/wallpapers/*.jpg 2>/dev/null | shuf -n 1); if [ -n \"$p\" ] && command -v sww >/dev/null; then sww img \"$p\" --transition-type random; else xdg-open /usr/share/aegis/wallpapers; fi");
        }
    }

    Rectangle {
        anchors.fill: parent
        radius: theme.radius
        color: theme.panelSolid
        border.color: theme.border
        border.width: 1
        opacity: root.menuOpacity
        scale: root.menuScale
        transformOrigin: Item.TopLeft
        Behavior on opacity {
            NumberAnimation { duration: root.open ? theme.durStandard : theme.durFast; easing.type: theme.easeStandard }
        }
        Behavior on scale {
            NumberAnimation { duration: root.open ? theme.durStandard : theme.durFast; easing.type: theme.easeStandard }
        }

        ColumnLayout {
            id: menuColumn
            anchors.fill: parent
            anchors.margins: 8
            spacing: 2

            Repeater {
                model: [
                    { label: "Open Terminal", action: "terminal" },
                    { label: "Files", action: "files" },
                    { label: "Google Chrome", action: "chrome" },
                    { label: "Tools", action: "tools" },
                    { label: "Change Wallpaper", action: "wallpaper" },
                    { label: "Customise…", action: "customise" },
                    { label: "Lock", action: "lock" },
                    { label: "Power Off", action: "poweroff" },
                    { label: "Reboot", action: "reboot" }
                ]
                delegate: Rectangle {
                    required property var modelData
                    Layout.fillWidth: true
                    implicitHeight: 34
                    radius: 8
                    color: itemMouse.containsMouse ? theme.panelHover : "transparent"
                    Behavior on color { ColorAnimation { duration: theme.durFast } }

                    Rectangle {
                        anchors.left: parent.left
                        anchors.leftMargin: 4
                        anchors.verticalCenter: parent.verticalCenter
                        width: 3
                        height: 18
                        radius: 2
                        color: theme.accent
                        opacity: itemMouse.containsMouse ? 1 : 0
                        Behavior on opacity { NumberAnimation { duration: theme.durFast; easing.type: theme.easeStandard } }
                    }

                    Text {
                        anchors.verticalCenter: parent.verticalCenter
                        anchors.left: parent.left
                        anchors.leftMargin: 12
                        transform: Translate {
                            x: itemMouse.containsMouse ? 6 : 0
                            Behavior on x { NumberAnimation { duration: theme.durFast; easing.type: theme.easeStandard } }
                        }
                        text: modelData.label
                        color: modelData.action === "poweroff" || modelData.action === "reboot" ? theme.ember : theme.text
                        font.family: theme.fontFamily
                        font.pixelSize: 13
                    }

                    MouseArea {
                        id: itemMouse
                        anchors.fill: parent
                        hoverEnabled: true
                        onClicked: root.doAction(modelData.action)
                    }
                }
            }
        }
    }
}
