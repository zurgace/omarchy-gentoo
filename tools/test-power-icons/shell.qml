import QtQuick
import Quickshell
import Quickshell.Services.UPower
import qs.Commons
import qs.Ui
import "plugins/panels/power" as Power

// Test config for tools/test-power-icons.sh: the bar's power widgets (one per
// battery) between two ordinary bar icons, against the live UPower devices,
// checked and screenshotted: the icons, each battery's popup, a vertical bar.
ShellRoot {
  id: root

  readonly property string outDir: Quickshell.env("OUT_DIR")
  property var failures: []
  property var lines: []
  readonly property var widgets: [first, second]

  function check(ok, message) {
    if (!ok) failures.push(message)
    lines.push((ok ? "ok   " : "FAIL ") + message)
  }

  function find(item, pred) {
    if (!item) return null
    if (pred(item)) return item
    var kids = item.children || []
    for (var i = 0; i < kids.length; i++) {
      var hit = find(kids[i], pred)
      if (hit) return hit
    }
    return null
  }

  function buttonOf(widget) { return find(widget, function(it) { return it.hasOwnProperty("slotSize") }) }
  function popupOf(widget) { return find(widget, function(it) { return it.hasOwnProperty("focusTarget") }) }

  // What the widgets should show: the present laptop batteries, BAT0 first.
  function expectedBatteries() {
    var list = []
    var values = UPower.devices.values
    for (var i = 0; i < values.length; i++) {
      if (values[i].isLaptopBattery && values[i].isPresent) list.push(values[i])
    }
    return list.sort(function(a, b) { return a.nativePath.localeCompare(b.nativePath) })
  }

  // Stand-in for the bar host: what the widgets read from it, and its one
  // open popup at a time (Bar.qml's requestPopout), which is also the widget
  // the bar marks as open.
  QtObject {
    id: fakeBar
    property color foreground: "#cdd6f4"
    property color barForeground: foreground
    property color urgent: "#f38ba8"
    property string fontFamily: Style.font.family
    property bool vertical: false
    property string position: vertical ? "right" : "top"
    property int barSize: vertical ? 28 : 26
    property bool foregroundAnimationEnabled: true
    property var activePopout: null
    function showTooltip(target, text) {}
    function hideTooltip(target) {}
    function requestPopout(owner) {
      if (activePopout === owner) return
      if (activePopout) {
        if ("closeForPopoutSwitch" in activePopout) activePopout.closeForPopoutSwitch()
        else if ("close" in activePopout) activePopout.close()
      }
      activePopout = owner
    }
    function releasePopout(owner) { if (activePopout === owner) activePopout = null }
  }

  FloatingWindow {
    implicitWidth: 480
    implicitHeight: 520
    color: "#1e1e2e"

    Rectangle {
      width: strip.width
      height: strip.height
      color: "#1e1e2e"

      Grid {
        id: strip
        columns: fakeBar.vertical ? 1 : 4
        BarIconButton { bar: fakeBar; text: "󰕾" }
        Power.Panel { id: first; bar: fakeBar }
        Power.SecondBattery { id: second; bar: fakeBar }
        BarIconButton { bar: fakeBar; text: "󰃠" }
      }
    }
  }

  // Each step returns [item to screenshot, name], or nothing.
  property var steps: [
    function() {
      var want = expectedBatteries()
      check(want.length > 1, "UPower lists two batteries: " + want.map(function(d) { return d.nativePath }).join(", "))
      for (var i = 0; i < widgets.length; i++) {
        var w = widgets[i]
        var name = want[i] ? want[i].nativePath : "none"
        check(w.device === want[i] && w.visible, w.moduleName + " shows " + name)
        check(buttonOf(w).text === w.batteryIcon() && buttonOf(w).width === Style.bar.iconSlot,
          w.moduleName + " is one icon of its own: " + buttonOf(w).text)
      }
      return [strip.parent, "icons"]
    },
    function() {
      second.open()
      check(second.opened && !first.opened && fakeBar.activePopout === second,
        "opening the second battery's popup marks only it")
    },
    function() {
      // By now its status script has answered.
      checkPopup(second)
      return [popupOf(second), "popup-second"]
    },
    function() {
      first.open()
      check(first.opened && !second.opened && fakeBar.activePopout === first,
        "opening the first battery's popup closes the second's")
    },
    function() {
      checkPopup(first)
      return [popupOf(first), "popup-first"]
    },
    function() {
      first.close()
      fakeBar.vertical = true
      check(buttonOf(first).height === Style.bar.iconSlot && buttonOf(second).height === Style.bar.iconSlot,
        "vertical bar: an icon slot each")
      return [strip.parent, "vertical"]
    },
  ]
  property int stepIndex: 0

  function checkPopup(w) {
    var d = w.device
    var pct = Math.round(d.percentage * 100) + "%"
    var size = Math.floor(d.energyCapacity) + "Wh"
    check(w.batteryInfo.percentage === pct && w.batteryInfo.size === size,
      w.moduleName + " popup is about " + d.nativePath + " alone: " + w.batteryInfo.percentage + " of " + w.batteryInfo.size
      + ", " + w.heroStatusText)
  }

  function finish() {
    lines.push("RESULT " + (failures.length ? "FAIL (" + failures.length + ")" : "PASS"))
    console.log("\n" + lines.join("\n"))
    Qt.quit()
  }

  // The first run waits a moment for UPower to list its devices.
  Timer {
    id: runner
    interval: 500
    running: true
    onTriggered: {
      var shot
      try {
        shot = root.steps[root.stepIndex]()
      } catch (e) {
        root.check(false, "step " + root.stepIndex + " threw: " + e)
        root.finish()
        return
      }
      root.stepIndex++
      var next = function() { if (root.stepIndex < root.steps.length) runner.restart(); else root.finish() }
      if (!shot) {
        next()
        return
      }
      // Larger than life, to look at; the checks above use real pixels.
      var zoom = shot[0] === strip.parent ? 4 : 2
      shot[0].grabToImage(function(result) {
        result.saveToFile(root.outDir + "/" + shot[1] + ".png")
        next()
      }, Qt.size(shot[0].width * zoom, shot[0].height * zoom))
    }
  }
}
