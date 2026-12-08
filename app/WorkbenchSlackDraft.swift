import AppKit
import ApplicationServices
import Foundation

struct Draft: Decodable {
    let team: String
    let conversation: String
    let composer: String
    let text: String
}

let slackBundle = "com.tinyspeck.slackmacgap"

func attribute(_ element: AXUIElement, _ key: String) -> CFTypeRef? {
    var value: CFTypeRef?
    guard AXUIElementCopyAttributeValue(element, key as CFString, &value) == .success else { return nil }
    return value
}

func elementAttribute(_ element: AXUIElement, _ key: String) -> AXUIElement? {
    guard let value = attribute(element, key), CFGetTypeID(value) == AXUIElementGetTypeID() else { return nil }
    return (value as! AXUIElement)
}

func verifiedPage(_ element: AXUIElement, path: String) -> Bool {
    guard attribute(element, kAXRoleAttribute) as? String == "AXWebArea" else { return false }
    let raw = attribute(element, kAXURLAttribute)
    let url = (raw as? URL) ?? (raw as? String).flatMap { URL(string: $0) }
    return url?.scheme == "https" && url?.host == "app.slack.com" && url?.path == path
}

func find(_ root: AXUIElement, until: Date, limit: Int, match: (AXUIElement) -> Bool) -> [AXUIElement] {
    var queue = [root]
    var matches: [AXUIElement] = []
    var index = 0
    while index < queue.count && Date() < until {
        let current = queue[index]
        index += 1
        if match(current) {
            matches.append(current)
            continue
        }
        if let role = attribute(current, kAXRoleAttribute) as? String,
           [kAXListRole, kAXOutlineRole, kAXTableRole, kAXToolbarRole].contains(role) { continue }
        if queue.count < limit, let children = attribute(current, kAXChildrenAttribute) as? [AXUIElement] {
            queue.append(contentsOf: children.prefix(limit - queue.count))
        }
    }
    // An incomplete inspection cannot prove that a matching field is unique.
    return index == queue.count && queue.count < limit ? matches : []
}

func messageBox(_ field: AXUIElement, named label: String) -> Bool {
    guard attribute(field, kAXRoleAttribute) as? String == kAXTextAreaRole else { return false }
    let names = [kAXDescriptionAttribute, kAXTitleAttribute, kAXHelpAttribute].compactMap {
        attribute(field, $0) as? String
    }
    return names.contains("Message to \(label)") || names.contains("Message \(label)")
}

func samePage(_ field: AXUIElement, path: String) -> Bool {
    var node: AXUIElement? = field
    for _ in 0..<18 {
        guard let current = node else { return false }
        if verifiedPage(current, path: path) { return true }
        node = elementAttribute(current, kAXParentAttribute)
    }
    return false
}

func pasteDraft(_ draft: Draft) -> String {
    guard draft.team.range(of: "^[TE][A-Z0-9]{6,}$", options: .regularExpression) != nil,
          draft.conversation.range(of: "^[CDG][A-Z0-9]{6,}$", options: .regularExpression) != nil,
          !draft.composer.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty,
          !draft.text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty,
          draft.text.count <= 6500 else { return "manual" }
    guard AXIsProcessTrusted() else { return "permission_required" }
    let workspace = NSWorkspace.shared
    guard let appURL = workspace.urlForApplication(withBundleIdentifier: slackBundle),
          let destination = URL(string: "slack://channel?team=\(draft.team)&id=\(draft.conversation)") else { return "manual" }
    let config = NSWorkspace.OpenConfiguration()
    config.activates = true
    var openingFinished = false
    var opened = false
    workspace.open([destination], withApplicationAt: appURL, configuration: config) { app, error in
        DispatchQueue.main.async {
            opened = error == nil && app?.bundleIdentifier == slackBundle
            openingFinished = true
        }
    }
    let path = "/client/\(draft.team)/\(draft.conversation)"
    let deadline = Date().addingTimeInterval(7)
    while Date() < deadline {
        RunLoop.current.run(until: Date().addingTimeInterval(0.12))
        if openingFinished && !opened { return "manual" }
        guard opened, let slack = workspace.frontmostApplication, slack.bundleIdentifier == slackBundle else { continue }
        let app = AXUIElementCreateApplication(slack.processIdentifier)
        AXUIElementSetMessagingTimeout(app, 0.25)
        guard let window = elementAttribute(app, kAXFocusedWindowAttribute) else { continue }
        let pages = find(window, until: deadline, limit: 1500) { verifiedPage($0, path: path) }
        guard pages.count == 1 else { continue }
        let fields = find(pages[0], until: deadline, limit: 1500) { messageBox($0, named: draft.composer) }
        guard fields.count == 1, let box = fields.first, samePage(box, path: path),
              workspace.frontmostApplication?.processIdentifier == slack.processIdentifier,
              let before = attribute(box, kAXValueAttribute) as? String else { continue }
        let trim = CharacterSet.whitespacesAndNewlines
        if before.trimmingCharacters(in: trim) == draft.text.trimmingCharacters(in: trim) { return "inserted" }
        guard before.trimmingCharacters(in: trim).isEmpty else { return "existing_draft" }
        var settable = DarwinBoolean(false)
        guard AXUIElementIsAttributeSettable(box, kAXValueAttribute as CFString, &settable) == .success,
              settable.boolValue else { return "manual_opened" }
        guard AXUIElementSetAttributeValue(box, kAXValueAttribute as CFString, draft.text as CFString) == .success else {
            return "unverified"
        }
        let after = attribute(box, kAXValueAttribute) as? String
        return samePage(box, path: path) && after?.trimmingCharacters(in: trim) == draft.text.trimmingCharacters(in: trim)
            ? "inserted" : "unverified"
    }
    return opened ? "manual_opened" : "manual"
}

if CommandLine.arguments.dropFirst().first == "--check" {
    print(AXIsProcessTrusted() ? "ready" : "permission_required")
} else if let draft = try? JSONDecoder().decode(Draft.self, from: FileHandle.standardInput.readDataToEndOfFile()) {
    print(pasteDraft(draft))
} else {
    print("manual")
}
