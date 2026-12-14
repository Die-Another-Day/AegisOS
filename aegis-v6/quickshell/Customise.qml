// AegisOS v6 — Customise panel (wallpaper / accent / animations / cursor / bar).
//
// Opened from the bar ("Customise" button), the desktop right-click menu,
// the launcher, or IPC:  qs -c aegis ipc call aegis toggleCustomise
//
// Settings persist to ~/.config/aegis/customise.conf (key=value). Every
// Theme instance in the shell watches that file (FileView watchChanges),
// so accent, animation on/off + speed and bar style/position apply LIVE
// everywhere. Wallpaper applies immediately via swww; cursor via
// `hyprctl setcursor <theme> <size>` (+ gsettings for GTK apps).
// Unknown keys/comments already in the file are preserved on write.
import QtQuick
import QtQuick.Layouts
import Quickshell
import Quickshell.Wayland
import Quickshell.Hyprland
import Quickshell.Io

PanelWindow {
    id: root

    property bool open: false
    property bool closing: false
    property real cardOpacity: 0
    property real cardScale: 0.97
    visible: open || closing

    anchors {
        top: true
        bottom: true
        left: true
        right: true
    }
    color: "transparent"
    WlrLayershell.namespace: "aegis:customise"
    WlrLayershell.keyboardFocus: WlrKeyboardFocus.Exclusive
    exclusionMode: ExclusionMode.Ignore
    exclusiveZone: 0

    Theme {
        id: theme
    }
    Exec {
        id: exec
    }

    // --- Config file write-back (preserves unknown keys/comments) ------
    FileView {
        id: configFile
        path: theme.configPath
        watchChanges: true
        onFileChanged: configFile.reload()
    }

    function setKey(key, value) {
        let text = configFile.text() || "";
        const lines = text.split("\n");
        let found = false;
        for (let i = 0; i < lines.length; i++) {
            const eq = lines[i].indexOf("=");
            if (eq > 0 && lines[i].slice(0, eq).trim() === key) {
                lines[i] = key + "=" + value;
                found = true;
            }
        }
        if (!found) {
            if (text !== "" && !text.endsWith("\n"))
                lines.push("");
            lines.push(key + "=" + value);
        }
        configFile.setText(lines.join("\n"));
    }

    // --- Apply actions --------------------------------------------------
    function applyWallpaper(path) {
        root.setKey("wallpaper", path);
        // swww is the wallpaper daemon the build ships; fade transition.
        exec.runShell("swww img '" + path + "' --transition-type fade --transition-duration 1");
    }

    function applyCursor(cursorTheme, cursorSize) {
        // Explicit values (not theme.*) so this never races the config
        // file watcher reloading Theme after setKey().
        // NOTE: hyprctl setcursor only accepts hyprcursor themes (since
        // Hyprland 0.37); Adwaita is a legacy Xcursor theme, so for it
        // this is a no-op and gsettings + the persisted config (read at
        // login via XCURSOR_THEME/XCURSOR_SIZE) carry the change. If the
        // build ships a hyprcursor theme, setcursor applies it live.
        exec.runShell("hyprctl setcursor " + cursorTheme + " " + cursorSize
            + "; gsettings set org.gnome.desktop.interface cursor-theme '" + cursorTheme + "' 2>/dev/null"
            + "; gsettings set org.gnome.desktop.interface cursor-size " + cursorSize + " 2>/dev/null; true");
    }

    // --- Wallpaper discovery (no directory-listing type in Quickshell) -
    property var wallpapers: []
    Process {
        id: wallpaperListProc
        command: ["sh", "-c", "ls /usr/share/aegis/wallpapers/*.png /usr/share/aegis/wallpapers/*.jpg /usr/share/aegis/wallpapers/*.gif 2>/dev/null"]
        stdout: SplitParser {
            onRead: data => {
                const p = data.trim();
                if (p !== "")
                    root.wallpapers = root.wallpapers.concat([p]);
            }
        }
    }

    readonly property var accents: [
        { name: "Gold", value: "#ffd682" },
        { name: "Orange", value: "#ff9a5c" },
        { name: "Ember", value: "#ff5e62" },
        { name: "Violet", value: "#a78bfa" },
        { name: "Teal", value: "#4dd0c4" },
        { name: "Sky", value: "#6cb8ff" }
    ]
    // Only Adwaita is guaranteed installed (adwaita-icon-theme). Add names
    // here as the build ships more cursor themes.
    readonly property var cursorThemes: ["breeze_cursors", "Adwaita"]
    readonly property var cursorSizes: [16, 24, 32, 48]
    readonly property var speeds: [
        { name: "0.5×", value: 0.5 },
        { name: "1×", value: 1.0 },
        { name: "1.5×", value: 1.5 },
        { name: "2×", value: 2.0 }
    ]

    Timer {
        id: exitTimer
        interval: theme.durFast + 60
        onTriggered: root.closing = false
    }

    function show() {
        if (root.open)
            return;
        const mon = Hyprland.focusedMonitor;
        if (mon) {
            const found = Quickshell.screens.find(function (sc) {
                return sc.name === mon.name;
            });
            if (found)
                root.screen = found;
        }
        root.wallpapers = [];
        if (!wallpaperListProc.running)
            wallpaperListProc.running = true;
        root.cardOpacity = 0;
        root.cardScale = 0.97;
        root.closing = false;
        root.open = true;
        Qt.callLater(function () {
            root.cardOpacity = 1;
            root.cardScale = 1.0;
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

    MouseArea {
        anchors.fill: parent
        onClicked: root.close()
    }

    Rectangle {
        id: card
        anchors.centerIn: parent
        width: 580
        height: Math.min(parent.height - 70, 560)
        radius: theme.radius
        color: theme.panelSolid
        border.color: theme.border
        border.width: 1
        opacity: root.cardOpacity
        scale: root.cardScale
        Behavior on opacity {
            NumberAnimation { duration: root.open ? theme.durStandard : theme.durFast; easing.type: theme.easeStandard }
        }
        Behavior on scale {
            NumberAnimation { duration: root.open ? theme.durStandard : theme.durFast; easing.type: theme.easeStandard }
        }

        // Swallow clicks so they don't reach the close-on-outside area.
        MouseArea {
            anchors.fill: parent
        }

        ColumnLayout {
            anchors.fill: parent
            anchors.margins: 20
            spacing: 14

            RowLayout {
                Layout.fillWidth: true
                spacing: 10
                Item {
                    Layout.preferredWidth: logoImg.status === Image.Ready ? 28 : 0
                    Layout.preferredHeight: 28
                    visible: logoImg.status === Image.Ready
                    Image {
                        id: logoImg
                        anchors.fill: parent
                        source: "file://" + theme.logoPath
                        fillMode: Image.PreserveAspectFit
                        asynchronous: true
                        sourceSize.width: 56
                        sourceSize.height: 56
                    }
                }
                Text {
                    text: "Customise"
                    color: theme.text
                    font.family: theme.fontFamily
                    font.pixelSize: 20
                    font.bold: true
                }
                Item { Layout.fillWidth: true }
                Text {
                    text: "Esc to close"
                    color: theme.muted
                    font.family: theme.fontFamily
                    font.pixelSize: 11
                }
            }

            Text { text: "WALLPAPER"; color: theme.muted; font.family: theme.fontFamily; font.pixelSize: 11; font.bold: true; font.letterSpacing: 2 }
            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                Repeater {
                    model: root.wallpapers.slice(0, 5)
                    delegate: Rectangle {
                        required property var modelData
                        Layout.preferredWidth: 100
                        Layout.preferredHeight: 62
                        radius: 9
                        color: theme.panel
                        border.color: theme.wallpaper === modelData ? theme.accent : theme.border
                        border.width: theme.wallpaper === modelData ? 2 : 1
                        scale: wpMouse.pressed ? 0.96 : 1.0
                        Behavior on scale { NumberAnimation { duration: theme.durFast; easing.type: theme.easeStandard } }
                        Image {
                            anchors.fill: parent
                            anchors.margins: 2
                            source: "file://" + modelData
                            fillMode: Image.PreserveAspectCrop
                            asynchronous: true
                            sourceSize.width: 200
                            sourceSize.height: 124
                        }
                        MouseArea {
                            id: wpMouse
                            anchors.fill: parent
                            hoverEnabled: true
                            onClicked: root.applyWallpaper(modelData)
                        }
                    }
                }
                Text {
                    visible: root.wallpapers.length === 0
                    text: "No wallpapers found in /usr/share/aegis/wallpapers"
                    color: theme.muted
                    font.family: theme.fontFamily
                    font.pixelSize: 12
                }
            }

            Text { text: "ACCENT COLOUR"; color: theme.muted; font.family: theme.fontFamily; font.pixelSize: 11; font.bold: true; font.letterSpacing: 2 }
            RowLayout {
                spacing: 8
                Repeater {
                    model: root.accents
                    delegate: Rectangle {
                        required property var modelData
                        width: 34
                        height: 34
                        radius: 17
                        color: modelData.value
                        border.color: String(theme.accent).toLowerCase() === modelData.value ? theme.text : "transparent"
                        border.width: 2
                        scale: swMouse.pressed ? 0.9 : (swMouse.containsMouse ? 1.1 : 1.0)
                        Behavior on scale { NumberAnimation { duration: theme.durFast; easing.type: theme.easeStandard } }
                        MouseArea {
                            id: swMouse
                            anchors.fill: parent
                            hoverEnabled: true
                            onClicked: root.setKey("accent", modelData.value)
                        }
                    }
                }
            }

            Text { text: "ANIMATIONS"; color: theme.muted; font.family: theme.fontFamily; font.pixelSize: 11; font.bold: true; font.letterSpacing: 2 }
            RowLayout {
                spacing: 8
                CustomiseChip {
                    label: "On"
                    selected: theme.animationsEnabled
                    onClicked: root.setKey("animations", "on")
                }
                CustomiseChip {
                    label: "Off"
                    selected: !theme.animationsEnabled
                    onClicked: root.setKey("animations", "off")
                }
                Item { Layout.preferredWidth: 12 }
                Repeater {
                    model: root.speeds
                    delegate: CustomiseChip {
                        required property var modelData
                        label: modelData.name
                        selected: Math.abs(theme.animationSpeed - modelData.value) < 0.01
                        onClicked: root.setKey("animation_speed", String(modelData.value))
                    }
                }
            }

            Text { text: "CURSOR"; color: theme.muted; font.family: theme.fontFamily; font.pixelSize: 11; font.bold: true; font.letterSpacing: 2 }
            RowLayout {
                spacing: 8
                Repeater {
                    model: root.cursorThemes
                    delegate: CustomiseChip {
                        required property var modelData
                        label: modelData
                        selected: theme.cursorTheme === modelData
                        onClicked: {
                            root.setKey("cursor_theme", modelData);
                            root.applyCursor(modelData, theme.cursorSize);
                        }
                    }
                }
                Item { Layout.preferredWidth: 12 }
                Repeater {
                    model: root.cursorSizes
                    delegate: CustomiseChip {
                        required property var modelData
                        label: modelData + "px"
                        selected: theme.cursorSize === modelData
                        onClicked: {
                            root.setKey("cursor_size", String(modelData));
                            root.applyCursor(theme.cursorTheme, modelData);
                        }
                    }
                }
            }

            Text { text: "BAR"; color: theme.muted; font.family: theme.fontFamily; font.pixelSize: 11; font.bold: true; font.letterSpacing: 2 }
            RowLayout {
                spacing: 8
                CustomiseChip {
                    label: "Islands"
                    selected: theme.barStyle === "islands"
                    onClicked: root.setKey("bar_style", "islands")
                }
                CustomiseChip {
                    label: "Solid"
                    selected: theme.barStyle === "solid"
                    onClicked: root.setKey("bar_style", "solid")
                }
                CustomiseChip {
                    label: "Minimal"
                    selected: theme.barStyle === "minimal"
                    onClicked: root.setKey("bar_style", "minimal")
                }
                Item { Layout.preferredWidth: 12 }
                CustomiseChip {
                    label: "Top"
                    selected: theme.barPosition === "top"
                    onClicked: root.setKey("bar_position", "top")
                }
                CustomiseChip {
                    label: "Bottom"
                    selected: theme.barPosition === "bottom"
                    onClicked: root.setKey("bar_position", "bottom")
                }
            }

            Item { Layout.fillHeight: true }

            Text {
                Layout.fillWidth: true
                text: "Saved to ~/.config/aegis/customise.conf — accent, animations and bar apply live; wallpaper via swww, cursor via hyprctl."
                color: theme.muted
                font.family: theme.fontFamily
                font.pixelSize: 11
                wrapMode: Text.WordWrap
            }
        }
    }
}
