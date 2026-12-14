// AegisOS v6 — app launcher.
//
// A dropdown panel under the top bar (PanelWindow, full width, transparent
// outside the centred card). Type to filter, Enter launches the first
// match, Esc closes. Apps launch via Quickshell Process (see Exec.qml).
//
// Icons (phase-0a fix): the old code used Quickshell.iconPath(name) with no
// check, so any name the Qt platform theme could not resolve rendered as
// the magenta/black missing-texture checkerboard. Now:
//   1. shell.qml pins the icon theme (`//@ pragma IconTheme Adwaita` —
//      adwaita-icon-theme is what the build installs).
//   2. Each app carries a CHAIN of freedesktop icon names (app-specific
//      first, generic Adwaita last); resolveIcon() returns the first name
//      Quickshell.iconPath(name, true) can actually resolve (the `true`
//      check form returns "" instead of the missing texture).
//   3. If nothing resolves, a Nebula glyph tile (accent initial) shows
//      instead — a checkerboard can never appear.
//      (Modern Adwaita ships most legacy names only as *-symbolic; those
//      dark monochrome icons are shown on a light accent tile.)
import QtQuick
import QtQuick.Layouts
import QtQuick.Controls
import Quickshell
import Quickshell.Wayland
import Quickshell.Hyprland
import Quickshell.Widgets

PanelWindow {
    id: root

    property bool open: false
    // Animation state: card fades/scales in on open; on close the window
    // stays visible (closing=true) until the exit timer finishes, so the
    // exit animation is actually seen. Timer-driven, no deadlock.
    property bool closing: false
    property real cardOpacity: 0
    property real cardScale: 0.97
    visible: open || closing

    signal lockRequested()
    signal powerRequested()
    signal customiseRequested()

    anchors {
        top: theme.barPosition === "top"
        bottom: theme.barPosition === "bottom"
        left: true
        right: true
    }
    implicitHeight: 620
    color: "transparent"
    WlrLayershell.namespace: "aegis:launcher"
    WlrLayershell.keyboardFocus: WlrKeyboardFocus.Exclusive
    exclusionMode: ExclusionMode.Ignore
    exclusiveZone: 0

    Theme {
        id: theme
    }
    Exec {
        id: exec
    }

    property string query: ""
    // Keyboard selection (Up/Down move by one grid row of 4; Enter runs it).
    property int selectedIndex: 0

    // Data-driven app list. `icons` is a fallback chain of freedesktop
    // names; `glyph` is the tile letter if no icon resolves; commands use
    // `||` chains so whichever variant the image ships still launches.
    property var apps: [
        {
            name: "Google Chrome",
            desc: "Web browser",
            glyph: "C",
            icons: ["google-chrome", "chromium", "web-browser", "web-browser-symbolic"],
            command: ["google-chrome", "--ozone-platform-hint=auto"]
        },
        {
            name: "Firefox",
            desc: "Web browser",
            glyph: "F",
            icons: ["firefox-esr", "firefox", "web-browser", "web-browser-symbolic"],
            command: ["firefox-esr"]
        },
        {
            name: "Terminal",
            desc: "Command line",
            glyph: ">_",
            icons: ["org.xfce.terminal", "foot", "utilities-terminal", "utilities-terminal-symbolic"],
            command: ["sh", "-c", "foot || alacritty || xterm"]
        },
        {
            name: "Files",
            desc: "File manager",
            glyph: "Fi",
            icons: ["org.xfce.thunar", "system-file-manager", "folder", "system-file-manager-symbolic"],
            command: ["sh", "-c", "thunar || nautilus || dolphin || pcmanfm"]
        },
        {
            name: "Text Editor",
            desc: "Edit text and code",
            glyph: "Tx",
            icons: ["org.gnome.TextEditor", "accessories-text-editor", "text-editor", "accessories-text-editor-symbolic", "text-x-generic-symbolic"],
            command: ["sh", "-c", "mousepad || gnome-text-editor || gedit || kate || foot -e nano"]
        },
        {
            name: "Image Viewer",
            desc: "View pictures",
            glyph: "Im",
            icons: ["org.gnome.eog", "eog", "image-viewer", "image-x-generic", "image-x-generic-symbolic"],
            command: ["sh", "-c", "eog || loupe || ristretto || gwenview || shotwell"]
        },
        {
            name: "Media Player",
            desc: "mpv — video and audio",
            glyph: "▶",
            icons: ["mpv", "multimedia-video-player", "video-x-generic", "video-x-generic-symbolic"],
            command: ["sh", "-c", "mpv --player-operation-mode=pseudo-gui || vlc || celluloid"]
        },
        {
            name: "Archive Manager",
            desc: "Zip and tar files",
            glyph: "Ar",
            icons: ["org.gnome.FileRoller", "file-roller", "archive-manager", "package-x-generic", "package-x-generic-symbolic"],
            command: ["sh", "-c", "file-roller || xarchiver || ark || engrampa"]
        },
        {
            name: "Calculator",
            desc: "Calculator",
            glyph: "=",
            icons: ["org.gnome.Calculator", "accessories-calculator", "calculator", "accessories-calculator-symbolic"],
            command: ["sh", "-c", "gnome-calculator || galculator || kcalc || qalculate-gtk"]
        },
        {
            name: "Network",
            desc: "Wi-Fi and connections",
            glyph: "N",
            icons: ["preferences-system-network", "network-wired", "network-wireless", "network-wireless-symbolic", "network-wired-symbolic"],
            command: ["sh", "-c", "nm-connection-editor || foot -e nmtui"]
        },
        {
            name: "Bluetooth",
            desc: "Bluetooth devices",
            glyph: "B",
            icons: ["blueman", "preferences-system-bluetooth", "bluetooth", "bluetooth-symbolic"],
            command: ["sh", "-c", "blueman-manager || blueberry"]
        },
        {
            name: "Tools",
            desc: "aegis-tools — install security tools",
            glyph: "To",
            icons: ["system-software-install", "applications-system", "system-software-install-symbolic", "preferences-system-symbolic"],
            command: ["sh", "-c", "foot -e aegis-tools list || alacritty -e aegis-tools list || xterm -e aegis-tools list"]
        },
        {
            name: "Customise",
            desc: "Wallpaper, accent, cursor…",
            glyph: "Cu",
            icons: ["preferences-desktop-theme", "preferences-desktop", "preferences-desktop-wallpaper-symbolic", "preferences-system-symbolic"],
            command: [],
            action: "customise"
        },
        {
            name: "Settings",
            desc: "Edit the Hyprland config",
            glyph: "Se",
            icons: ["preferences-system", "preferences-desktop", "preferences-system-symbolic"],
            command: ["sh", "-c", "mousepad ~/.config/hypr/hyprland.conf || foot -e ${EDITOR:-nano} ~/.config/hypr/hyprland.conf"]
        },
        {
            name: "Lock",
            desc: "Lock the screen",
            glyph: "L",
            icons: ["system-lock-screen", "changes-prevent", "system-lock-screen-symbolic", "changes-prevent-symbolic"],
            command: [],
            action: "lock"
        },
        {
            name: "Power Off",
            desc: "Shut down",
            glyph: "⏻",
            icons: ["system-shutdown", "system-log-out", "system-shutdown-symbolic"],
            command: [],
            action: "power"
        }
    ]

    property var filteredApps: apps.filter(function (a) {
        const q = root.query.toLowerCase();
        return a.name.toLowerCase().includes(q) || a.desc.toLowerCase().includes(q);
    })

    // First icon name in the chain that the theme can resolve, else "".
    function resolveIcon(app) {
        if (!app || !app.icons)
            return "";
        for (let i = 0; i < app.icons.length; i++) {
            const p = Quickshell.iconPath(app.icons[i], true);
            if (p !== "")
                return p;
        }
        return "";
    }

    function activate(app) {
        if (!app)
            return;
        root.close();
        if (app.action === "lock") {
            root.lockRequested();
        } else if (app.action === "power") {
            root.powerRequested();
        } else if (app.action === "customise") {
            root.customiseRequested();
        } else {
            exec.run(app.command);
        }
    }

    function openOnFocusedScreen() {
        let s = Quickshell.screens[0];
        const mon = Hyprland.focusedMonitor;
        if (mon) {
            const found = Quickshell.screens.find(function (sc) {
                return sc.name === mon.name;
            });
            if (found)
                s = found;
        }
        root.screen = s;
    }

    Timer {
        id: exitTimer
        interval: theme.durFast + 60
        onTriggered: {
            root.closing = false;
            root.query = "";
            root.selectedIndex = 0;
        }
    }

    function show() {
        if (root.open)
            return;
        root.openOnFocusedScreen();
        // Hidden state first, then flip visible, then animate in next tick.
        root.cardOpacity = 0;
        root.cardScale = 0.97;
        root.closing = false;
        root.open = true;
        Qt.callLater(function () {
            root.cardOpacity = 1;
            root.cardScale = 1.0;
            searchBox.forceActiveFocus();
        });
    }

    function toggle() {
        if (root.open)
            root.close();
        else
            root.show();
    }

    function close() {
        if (!root.open)
            return;
        root.open = false;
        root.closing = true;
        root.cardOpacity = 0;
        root.cardScale = 0.97;
        exitTimer.restart();
    }

    Keys.onEscapePressed: root.close()

    // Clicking the dimmed area outside the card closes the launcher.
    MouseArea {
        anchors.fill: parent
        onClicked: root.close()
    }

    Rectangle {
        id: card
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.top: theme.barPosition === "top" ? parent.top : undefined
        anchors.bottom: theme.barPosition === "bottom" ? parent.bottom : undefined
        anchors.topMargin: 8
        anchors.bottomMargin: 8
        width: 620
        height: 596
        radius: theme.radius
        color: theme.panelSolid
        border.color: theme.border
        border.width: 1
        opacity: root.cardOpacity
        scale: root.cardScale
        transformOrigin: theme.barPosition === "bottom" ? Item.Bottom : Item.Top
        Behavior on opacity {
            NumberAnimation { duration: root.open ? theme.durStandard : theme.durFast; easing.type: theme.easeStandard }
        }
        Behavior on scale {
            NumberAnimation { duration: root.open ? theme.durStandard : theme.durFast; easing.type: theme.easeStandard }
        }

        // Sunset accent hairline along the card's top edge.
        Rectangle {
            anchors.top: parent.top
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.leftMargin: 18
            anchors.rightMargin: 18
            height: 2
            radius: 1
            color: theme.accent
            opacity: 0.85
            Behavior on color { ColorAnimation { duration: theme.durStandard } }
        }

        ColumnLayout {
            anchors.fill: parent
            anchors.margins: 16
            anchors.topMargin: 18
            spacing: 12

            // Header: logo (if /usr/share/aegis/logo.png exists) + wordmark.
            RowLayout {
                Layout.fillWidth: true
                spacing: 10

                Item {
                    Layout.preferredWidth: logoImg.status === Image.Ready ? 30 : 0
                    Layout.preferredHeight: 30
                    visible: logoImg.status === Image.Ready
                    Image {
                        id: logoImg
                        anchors.fill: parent
                        source: "file://" + theme.logoPath
                        fillMode: Image.PreserveAspectFit
                        asynchronous: true
                        sourceSize.width: 60
                        sourceSize.height: 60
                    }
                }
                Text {
                    text: "AegisOS"
                    color: theme.accent
                    font.family: theme.fontFamily
                    font.pixelSize: 17
                    font.bold: true
                    font.letterSpacing: 1
                    Behavior on color { ColorAnimation { duration: theme.durStandard } }
                }
                Text {
                    text: "Applications"
                    color: theme.muted
                    font.family: theme.fontFamily
                    font.pixelSize: 13
                }
                Item { Layout.fillWidth: true }
                Text {
                    text: root.filteredApps.length + " apps"
                    color: theme.muted
                    font.family: theme.fontFamily
                    font.pixelSize: 11
                }
            }

            TextField {
                id: searchBox
                Layout.fillWidth: true
                implicitHeight: 44
                padding: 10
                placeholderText: "Search apps…"
                color: theme.text
                placeholderTextColor: theme.muted
                font.family: theme.fontFamily
                font.pixelSize: 15

                background: Rectangle {
                    radius: 10
                    color: theme.panel
                    border.color: searchBox.activeFocus ? theme.accent : theme.border
                    border.width: 1
                    Behavior on border.color { ColorAnimation { duration: theme.durFast } }
                }

                onTextChanged: {
                    root.query = this.text;
                    root.selectedIndex = 0;
                }
                onAccepted: root.activate(root.filteredApps[root.selectedIndex] || root.filteredApps[0])
                Keys.onEscapePressed: root.close()
                Keys.onDownPressed: root.selectedIndex = Math.min(root.selectedIndex + 4, Math.max(0, root.filteredApps.length - 1))
                Keys.onUpPressed: root.selectedIndex = Math.max(root.selectedIndex - 4, 0)
            }

            GridView {
                id: grid
                Layout.fillWidth: true
                Layout.fillHeight: true
                model: root.filteredApps
                cellWidth: 147
                cellHeight: 106
                clip: true

                delegate: Item {
                    id: cell
                    required property var modelData
                    required property int index
                    width: grid.cellWidth
                    height: grid.cellHeight

                    readonly property string iconSource: root.resolveIcon(modelData)
                    // Staggered entrance: each tile fades/rises a beat
                    // after the previous (capped, and off with animations).
                    property real tileOpacity: root.open ? 1 : 0
                    property real tileScale: root.open ? 1.0 : 0.94
                    opacity: tileOpacity
                    scale: tileScale
                    Behavior on tileOpacity {
                        SequentialAnimation {
                            PauseAnimation { duration: root.open && theme.animationsEnabled ? Math.min(cell.index * 18, 144) : 0 }
                            NumberAnimation { duration: theme.durStandard; easing.type: theme.easeStandard }
                        }
                    }
                    Behavior on tileScale {
                        SequentialAnimation {
                            PauseAnimation { duration: root.open && theme.animationsEnabled ? Math.min(cell.index * 18, 144) : 0 }
                            NumberAnimation { duration: theme.durStandard; easing.type: theme.easeStandard }
                        }
                    }

                    Rectangle {
                        anchors.fill: parent
                        anchors.margins: 4
                        radius: 10
                        color: cellMouse.containsMouse ? theme.panelHover : "transparent"
                        scale: cellMouse.pressed ? 0.96 : 1.0
                        Behavior on color { ColorAnimation { duration: theme.durFast } }
                        Behavior on scale { NumberAnimation { duration: theme.durFast; easing.type: theme.easeStandard } }
                        border.color: cellMouse.containsMouse || cell.index === root.selectedIndex ? theme.accent : "transparent"
                        border.width: cell.index === root.selectedIndex ? 2 : 1
                        Behavior on border.color { ColorAnimation { duration: theme.durFast } }

                        ColumnLayout {
                            anchors.fill: parent
                            anchors.margins: 8
                            spacing: 4

                            Item {
                                Layout.alignment: Qt.AlignHCenter
                                Layout.preferredWidth: 40
                                Layout.preferredHeight: 40

                                // Glyph tile: always underneath, so a
                                // missing icon degrades to this, never to
                                // a checkerboard.
                                Rectangle {
                                    anchors.fill: parent
                                    radius: 11
                                    visible: cell.iconSource === ""
                                    color: theme.panelHover
                                    border.color: theme.border
                                    border.width: 1
                                    Text {
                                        anchors.centerIn: parent
                                        text: cell.modelData.glyph || cell.modelData.name.charAt(0)
                                        color: theme.accent
                                        font.family: theme.fontFamily
                                        font.pixelSize: 15
                                        font.bold: true
                                    }
                                }
                                // Symbolic icons are dark monochrome, so
                                // they sit on a light accent tile to stay
                                // visible on the navy card.
                                Rectangle {
                                    anchors.fill: parent
                                    radius: 11
                                    visible: cell.iconSource.indexOf("symbolic") >= 0
                                    color: theme.accent
                                    opacity: 0.9
                                }
                                IconImage {
                                    anchors.fill: parent
                                    anchors.margins: cell.iconSource.indexOf("symbolic") >= 0 ? 8 : 0
                                    visible: cell.iconSource !== ""
                                    source: cell.iconSource
                                }
                            }

                            Text {
                                Layout.alignment: Qt.AlignHCenter
                                Layout.fillWidth: true
                                text: modelData.name
                                color: theme.text
                                font.family: theme.fontFamily
                                font.pixelSize: 13
                                font.bold: true
                                horizontalAlignment: Text.AlignHCenter
                                elide: Text.ElideRight
                            }
                            Text {
                                Layout.alignment: Qt.AlignHCenter
                                Layout.fillWidth: true
                                text: modelData.desc
                                color: theme.muted
                                font.family: theme.fontFamily
                                font.pixelSize: 11
                                horizontalAlignment: Text.AlignHCenter
                                elide: Text.ElideRight
                            }
                        }

                        MouseArea {
                            id: cellMouse
                            anchors.fill: parent
                            hoverEnabled: true
                            onEntered: root.selectedIndex = cell.index
                            onClicked: root.activate(cell.modelData)
                        }
                    }
                }
            }

            Text {
                Layout.alignment: Qt.AlignHCenter
                visible: root.filteredApps.length === 0
                text: "No apps match \"" + root.query + "\""
                color: theme.muted
                font.family: theme.fontFamily
                font.pixelSize: 13
            }
        }
    }
}
