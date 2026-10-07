// Offscreen check of gentoo-update's tray icon: finds the item through
// Quickshell's SystemTray client (as Omarchy's bar does), draws its icon the
// way plugins/bar/widgets/Tray.qml draws a symbolic icon, and saves it at the
// bar's size and enlarged. Run by tools/test-gentoo-update-tray.sh.
import QtQuick
import QtQuick.Effects
import Quickshell
import Quickshell.Services.SystemTray

ShellRoot {
  id: root
  readonly property string outDir: Quickshell.env("OUT_DIR")
  readonly property string shot: Quickshell.env("SHOT") || "tray"
  readonly property int size: Number(Quickshell.env("ICON_SIZE") || 12)
  property var item: null

  function find() {
    var items = SystemTray.items.values
    for (var i = 0; i < items.length; i++)
      if (items[i].id === "gentoo-update") return items[i]
    return null
  }

  Timer {
    interval: 200; running: true; repeat: true
    property int tries: 0
    onTriggered: {
      root.item = root.find()
      if (root.item && icon.status === Image.Ready) {
        stop()
        console.log("icon " + root.item.icon)
        console.log("tooltip " + (root.item.tooltipTitle || root.item.title))
        console.log("status " + root.item.status)
        grabDelay.start()
      } else if (++tries > 50) {
        console.log("FAIL item=" + (root.item ? root.item.icon : "none") + " imageStatus=" + icon.status)
        Qt.quit()
      }
    }
  }

  Timer {
    id: grabDelay; interval: 300
    onTriggered: strip.grabToImage(function(r) { r.saveToFile(root.outDir + "/" + root.shot + ".png"); Qt.quit() })
  }

  // The bar tints symbolic icons with a MultiEffect, which the software
  // renderer used offscreen can't run; the icon's own lilac is drawn instead.
  FloatingWindow {
    implicitWidth: 260; implicitHeight: 80
    color: "#1e1e2e"
    Row {
      id: strip
      spacing: 16
      padding: 8
      // At the bar's size, on a dark and a light bar.
      Repeater {
        model: ["#1e1e2e", "#7c7f93"]
        Rectangle {
          width: 28; height: 28; color: modelData
          Image {
            anchors.centerIn: parent
            width: root.size; height: root.size
            sourceSize.width: root.size; sourceSize.height: root.size
            fillMode: Image.PreserveAspectFit
            source: root.item ? String(root.item.icon) : ""
          }
        }
      }
      // The bar-size render enlarged 5x, to look at.
      Rectangle {
        width: root.size * 5 + 8; height: root.size * 5 + 8; color: "#1e1e2e"
        Image {
          id: icon
          anchors.centerIn: parent
          width: root.size; height: root.size; scale: 5; smooth: false
          sourceSize.width: root.size; sourceSize.height: root.size
          source: root.item ? String(root.item.icon) : ""
        }
      }
    }
  }
}
