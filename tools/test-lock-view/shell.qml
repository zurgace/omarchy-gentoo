import QtQuick
import Quickshell

// Test config for tools/test-lock-view.sh: renders the SDDM theme's page, then
// puts the lock screen's view through the states Service.qml drives it
// through, checking the wiring and saving a screenshot of each state.
ShellRoot {
  id: root

  readonly property string lockView: Quickshell.env("LOCK_VIEW")
  readonly property string sddmMain: Quickshell.env("SDDM_MAIN")
  readonly property string outDir: Quickshell.env("OUT_DIR")
  readonly property int screenWidth: 1366
  readonly property int screenHeight: 768

  // Stand-ins for the objects SDDM gives its theme.
  property QtObject sddm: QtObject {
    signal loginFailed()
    signal loginSucceeded()
    function login(user, password, session) {}
  }
  property QtObject userModel: QtObject { property string lastUser: "" }
  property QtObject sessionModel: QtObject {
    property int lastIndex: 0
    function rowCount() { return 0 }
  }

  property var failures: []
  property var lines: []
  property var page: null
  property var view: null
  property var input: null
  property string submitted: ""
  property int wakes: 0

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

  function named(name) { return find(view, function(it) { return it.objectName === name }) }
  function bullets() { return named("bullets").count }
  function imageSource(w, h) {
    var it = find(view, function(it) { return it.width === w && it.height === h && it.hasOwnProperty("fillMode") })
    return it ? String(it.source) : ""
  }
  function padlock() { return imageSource(34, 38) }
  function entryBox() { return imageSource(286, 48) }

  function load(url, props) {
    var c = Qt.createComponent(url, Component.PreferSynchronous)
    check(c.status === Component.Ready, "loads " + url + " " + c.errorString())
    return c.status === Component.Ready ? c.createObject(host, props) : null
  }

  FloatingWindow {
    implicitWidth: root.screenWidth
    implicitHeight: root.screenHeight
    Item { id: host; anchors.fill: parent }
  }

  // Each step returns a screenshot name, or nothing.
  property var steps: [
    function() {
      page = load(sddmMain, { width: screenWidth, height: screenHeight })
      return page ? "sddm" : ""
    },
    function() {
      if (page) page.destroy()
      view = load(lockView, { width: screenWidth, height: screenHeight })
      // Wired the way Service.qml wires it.
      view.passwordTextEdited.connect(function(p) { view.passwordText = p })
      view.submitPassword.connect(function(p) { submitted = p; view.authenticatingPassword = true })
      view.clearFailureRequested.connect(function() { view.failureMessage = "" })
      view.wakeRequested.connect(function() { wakes++ })
      input = find(view, function(it) { return it.echoMode === TextInput.Password })
      check(input !== null, "password field exists")
    },
    function() {
      var mark = named("wordmark")
      check(mark.status === Image.Ready, "wordmark loads: " + mark.source)
      check(padlock().indexOf("/lock.png") !== -1, "padlock image: " + padlock())
      check(entryBox().indexOf("/entry.png") !== -1, "entry box image: " + entryBox())
      check(bullets() === 0, "no bullets before typing")
      check(input.activeFocus, "password field has focus")
      check(!named("fingerprintIndicator").visible, "no fingerprint hint without a sensor")
      return "lock"
    },
    function() {
      input.text = "hunter22"
      check(view.passwordText === "hunter22", "typing reaches the service")
      check(bullets() === 8, "a bullet per character, got " + bullets())
      check(wakes > 0, "typing wakes the screen")
      return "lock-typed"
    },
    function() {
      input.accepted()
      check(submitted === "hunter22", "Enter submits the password")
      check(view.passwordText === "" && input.text === "", "submitting clears the field")
      check(bullets() === 8, "bullets stay up while PAM checks, got " + bullets())
      check(!input.enabled, "field is locked while PAM checks")
    },
    function() {
      view.authenticatingPassword = false
      view.failureMessage = "Authentication failed (1)"
      view.failedAttempts = 1
      check(bullets() === 0, "failure clears the bullets")
      check(padlock().indexOf("/lock-failed.png") !== -1, "failure turns the padlock red")
      check(entryBox().indexOf("/entry-failed.png") !== -1, "failure turns the entry box red")
      check(input.enabled && input.activeFocus, "field takes input again after a failure")
      return "lock-failed"
    },
    function() {
      input.text = "x"
      check(view.failureMessage === "", "typing clears the failure")
      check(padlock().indexOf("/lock.png") !== -1, "padlock back to normal")
      view.passwordText = "x".repeat(40)
      check(bullets() === 21, "bullets stop at the box's 21, got " + bullets())
      view.fingerprintConfigured = true
      check(named("fingerprintIndicator").visible, "fingerprint hint with an enrolled sensor")
      check(bullets() === 18, "bullets stop short of the hint, got " + bullets())
      return "lock-fingerprint"
    },
    function() {
      view.fingerprintConfigured = false
      view.passwordText = ""
      check(bullets() === 0, "clearing the password clears the bullets")
      view.inputEnabled = false
      check(!input.enabled, "preview view takes no input")
    },
  ]
  property int stepIndex: 0

  function finish() {
    lines.push("RESULT " + (failures.length ? "FAIL (" + failures.length + ")" : "PASS"))
    console.log("\n" + lines.join("\n"))
    Qt.quit()
  }

  Timer {
    id: runner
    interval: 150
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
      var target = shot === "sddm" ? root.page : root.view
      if (!shot || !target) {
        next()
        return
      }
      target.grabToImage(function(result) {
        result.saveToFile(root.outDir + "/" + shot + ".png")
        next()
      })
    }
  }
}
