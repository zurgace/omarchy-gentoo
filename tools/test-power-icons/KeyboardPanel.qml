import QtQuick

// Stand-in for Ui/KeyboardPanel.qml in tools/test-power-icons.sh: the real one
// is a layer-shell window, which an offscreen Quickshell cannot create. This
// one shows the popup's content in place, on a plain background, while open,
// and claims the bar's one popup slot the way the real one does.
Item {
  id: root

  property Item anchorItem: null
  property QtObject bar: null
  property var owner: null
  property bool open: false
  property Item focusTarget: null
  property int contentWidth: 0
  property int contentHeight: 0
  // Omarchy 4.5 popups build their content only while open, from a Component.
  property Component content: null
  property bool contentRequested: false
  readonly property Item loadedContent: contentLoader.item
  readonly property real loadedContentHeight: contentLoader.item ? contentLoader.item.implicitHeight : 0

  function ensureContent() {
    if (content) contentRequested = true
    return contentLoader.item
  }

  function fittedContentWidth(width) { return width }
  function fittedContentHeight(height) { return height }

  onOpenChanged: {
    if (!bar) return
    if (open) bar.requestPopout(owner || root)
    else bar.releasePopout(owner || root)
  }

  visible: open
  width: contentWidth
  height: contentHeight

  Rectangle {
    anchors.fill: parent
    color: "#1e1e2e"
  }

  Loader {
    id: contentLoader
    anchors.fill: parent
    active: !!root.content && (root.open || root.contentRequested)
    sourceComponent: root.content
  }
}
