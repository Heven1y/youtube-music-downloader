import AppKit

@main
struct Uninstaller {
    static func main() {
        let app = NSApplication.shared
        app.setActivationPolicy(.regular)
        app.activate(ignoringOtherApps: true)

        let confirmation = NSAlert()
        confirmation.messageText = "Uninstall YouTube Music Downloader?"
        confirmation.informativeText = """
        This moves the local downloader, browser registrations, and the installed extension folders to the Trash. Downloaded music and Homebrew packages are kept.
        """
        confirmation.addButton(withTitle: "Cancel")
        confirmation.addButton(withTitle: "Move to Trash")
        guard confirmation.runModal() == .alertSecondButtonReturn else { return }

        let result = NSAlert()
        do {
            let files = FileManager.default
            let support = try files.url(for: .applicationSupportDirectory, in: .userDomainMask, appropriateFor: nil, create: false)
            let desktop = try files.url(for: .desktopDirectory, in: .userDomainMask, appropriateFor: nil, create: false)
            guard
                let manifest = Bundle.main.url(forResource: "ExtensionManifest", withExtension: "json"),
                let data = try JSONSerialization.jsonObject(with: Data(contentsOf: manifest)) as? [String: Any],
                let key = data["key"] as? String
            else {
                throw CocoaError(.fileReadCorruptFile)
            }

            let targets = installedFiles(applicationSupport: support, desktop: desktop, extensionKey: key)
            var failures: [String] = []
            for target in targets {
                do {
                    try files.trashItem(at: target, resultingItemURL: nil)
                } catch {
                    failures.append("\(target.path): \(error.localizedDescription)")
                }
            }
            if failures.isEmpty {
                result.messageText = targets.isEmpty ? "No installed files found" : "Installed files moved to the Trash"
                result.informativeText = "If the extension is still listed in your browser, open its Extensions page and click Remove."
            } else {
                result.alertStyle = .warning
                result.messageText = "Some files could not be moved to the Trash"
                result.informativeText = failures.joined(separator: "\n")
            }
        } catch {
            result.alertStyle = .critical
            result.messageText = "Could not uninstall YouTube Music Downloader"
            result.informativeText = error.localizedDescription
        }
        result.runModal()
    }
}
