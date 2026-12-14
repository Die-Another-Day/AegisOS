// AegisOS v6 — shared Nebula theme tokens + user customisation state.
//
// Plain QtObject component (instantiated per file as `Theme { id: theme }`).
// Every instance watches ~/.config/aegis/customise.conf (key=value, see
// Customise.qml) via Quickshell.Io FileView, so accent colour, animation
// on/off + speed and bar style/position apply LIVE in the bar, launcher,
// menu and lock screen the moment the file changes — no shell restart.
// Missing file / missing keys / invalid values all fall back to defaults.
//
// customise.conf keys:
//   wallpaper=/usr/share/aegis/wallpapers/aegis-nebula-logo.png
//   accent=#ffd682            (hex colour)
//   animations=on|off
//   animation_speed=1.0       (multiplier: 0.5 slow … 2.0 fast)
//   cursor_theme=breeze_cursors
//   cursor_size=24
//   bar_style=islands|solid|minimal
//   bar_position=top|bottom
import QtQuick
import Quickshell
import Quickshell.Io

QtObject {
    id: root

    readonly property color navy: "#0b1026"       // deep navy background
    readonly property color navyDeep: "#070b1d"   // darker navy
    readonly property color panel: "#141b3d"      // floating island fill
    readonly property color panelSolid: "#171f45"
    readonly property color panelHover: "#1e2760"
    readonly property color border: "#2a3468"
    readonly property color text: "#e8eaf6"
    readonly property color muted: "#9aa3c7"
    readonly property color gold: "#ffd682"       // sunset accent (default)
    readonly property color orange: "#ff9a5c"
    readonly property color ember: "#ff5e62"
    readonly property color danger: "#ff5e62"
    readonly property int radius: 14
    readonly property int islandRadius: 12
    readonly property string fontFamily: "Sans"
    readonly property string logoPath: "/usr/share/aegis/logo.png"

    // --- Customisation state (defaults; overwritten from the config) ---
    property color accent: gold
    property string wallpaper: "/usr/share/aegis/wallpapers/aegis-nebula-logo.png"
    property bool animationsEnabled: true
    property real animationSpeed: 1.0
    property string cursorTheme: "breeze_cursors"
    property int cursorSize: 24
    property string barStyle: "islands"
    property string barPosition: "top"

    // Motion tokens (animation pack 2026-12-13). Durations honour the
    // customise settings: animations=off collapses them to 0, and
    // animation_speed scales them (2.0 = twice as fast = half duration).
    readonly property int durFast: root.animationsEnabled ? Math.max(1, Math.round(100 / root.animationSpeed)) : 0
    readonly property int durStandard: root.animationsEnabled ? Math.max(1, Math.round(150 / root.animationSpeed)) : 0
    readonly property int durMajor: root.animationsEnabled ? Math.max(1, Math.round(200 / root.animationSpeed)) : 0
    readonly property int easeStandard: Easing.OutCubic
    readonly property int easeSharp: Easing.InOutCubic

    readonly property string configPath: {
        const home = Quickshell.env("HOME");
        return (home ? home : "/home/analyst") + "/.config/aegis/customise.conf";
    }

    function applyConfig(raw) {
        // Start from defaults every time so deleting a key resets it.
        let accent = "#ffd682";
        let wallpaper = "/usr/share/aegis/wallpapers/aegis-nebula-logo.png";
        let animations = true;
        let speed = 1.0;
        let cursorTheme = "breeze_cursors";
        let cursorSize = 24;
        let barStyle = "islands";
        let barPosition = "top";

        const lines = String(raw || "").split("\n");
        for (let i = 0; i < lines.length; i++) {
            const line = lines[i].trim();
            if (line === "" || line.startsWith("#"))
                continue;
            const eq = line.indexOf("=");
            if (eq < 0)
                continue;
            const key = line.slice(0, eq).trim();
            const value = line.slice(eq + 1).trim();
            if (key === "accent" && /^#[0-9a-fA-F]{6}$/.test(value))
                accent = value;
            else if (key === "wallpaper" && value !== "")
                wallpaper = value;
            else if (key === "animations")
                animations = !(value === "off" || value === "false" || value === "0");
            else if (key === "animation_speed") {
                const n = parseFloat(value);
                if (!isNaN(n))
                    speed = Math.min(3.0, Math.max(0.25, n));
            } else if (key === "cursor_theme" && value !== "")
                cursorTheme = value;
            else if (key === "cursor_size") {
                const n = parseInt(value, 10);
                if (!isNaN(n))
                    cursorSize = Math.min(96, Math.max(8, n));
            } else if (key === "bar_style" && (value === "islands" || value === "solid" || value === "minimal"))
                barStyle = value;
            else if (key === "bar_position" && (value === "top" || value === "bottom"))
                barPosition = value;
        }

        root.accent = accent;
        root.wallpaper = wallpaper;
        root.animationsEnabled = animations;
        root.animationSpeed = speed;
        root.cursorTheme = cursorTheme;
        root.cursorSize = cursorSize;
        root.barStyle = barStyle;
        root.barPosition = barPosition;
    }

    // FileView.text() behaves like a property (emits textChanged), so this
    // binding re-runs on first load and on every watched reload.
    property string _configRaw: configFile.text()
    on_ConfigRawChanged: root.applyConfig(root._configRaw)

    property FileView _configFile: FileView {
        id: configFile
        path: root.configPath
        watchChanges: true
        onFileChanged: configFile.reload()
        onLoaded: root.applyConfig(configFile.text())
    }
}
