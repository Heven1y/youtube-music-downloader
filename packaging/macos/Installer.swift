import AppKit

let browserPages = [
    ("com.google.Chrome", "chrome://extensions"),
    ("com.microsoft.edgemac", "edge://extensions"),
    ("org.chromium.Chromium", "chrome://extensions"),
]

func browserForSetup() -> (app: URL, page: String)? {
    let workspace = NSWorkspace.shared
    if let url = workspace.urlForApplication(toOpen: URL(string: "https://music.youtube.com")!),
       let identifier = Bundle(url: url)?.bundleIdentifier,
       let page = browserPages.first(where: { $0.0 == identifier })?.1 {
        return (url, page)
    }

    let running = workspace.runningApplications
    for (identifier, page) in browserPages {
        if let url = running.first(where: { $0.bundleIdentifier == identifier })?.bundleURL {
            return (url, page)
        }
    }
    for (identifier, page) in browserPages {
        if let url = workspace.urlForApplication(withBundleIdentifier: identifier) {
            return (url, page)
        }
    }
    return nil
}

func showBrowserSetup(folder: String) {
    let browser = browserForSetup()
    let alert = NSAlert()
    alert.messageText = "Add YouTube Music Downloader to your browser"
    alert.informativeText = """
    Turn on Developer mode and click Load unpacked. Select “YouTube Music Downloader Extension” on your Desktop. You can also press ⌘⇧G and paste the copied path.
    """
    alert.addButton(withTitle: browser == nil ? "Copy Folder Path" : "Open Browser Extensions")
    alert.addButton(withTitle: "Done")
    guard alert.runModal() == .alertFirstButtonReturn else { return }

    NSPasteboard.general.clearContents()
    NSPasteboard.general.setString(folder, forType: .string)
    guard let browser else { return }

    let open = Process()
    open.executableURL = URL(fileURLWithPath: "/usr/bin/open")
    open.arguments = ["-a", browser.app.path, browser.page]
    do {
        try open.run()
        open.waitUntilExit()
        if open.terminationStatus == 0 { return }
    } catch {}

    let fallback = NSAlert()
    fallback.messageText = "Open the Extensions page in your browser"
    fallback.informativeText = "Enter \(browser.page) in the address bar. The folder path is on your clipboard."
    fallback.runModal()
}

let app = NSApplication.shared
app.setActivationPolicy(.regular)
app.activate(ignoringOtherApps: true)

let alert = NSAlert()
do {
    let process = Process()
    let output = Pipe()
    process.executableURL = URL(fileURLWithPath: "/bin/sh")
    let desktop = try FileManager.default.url(for: .desktopDirectory, in: .userDomainMask, appropriateFor: nil, create: false)
    process.arguments = [Bundle.main.resourceURL!.appendingPathComponent("payload/setup.sh").path, desktop.path]
    process.standardOutput = output
    process.standardError = output
    try process.run()
    let log = String(decoding: output.fileHandleForReading.readDataToEndOfFile(), as: UTF8.self)
    process.waitUntilExit()

    if process.terminationStatus == 0, let path = log.split(separator: "\n").last {
        showBrowserSetup(folder: String(path))
    } else {
        alert.alertStyle = .critical
        alert.messageText = "Installation failed"
        alert.informativeText = log
        alert.runModal()
    }
} catch {
    alert.alertStyle = .critical
    alert.messageText = "Installation failed"
    alert.informativeText = error.localizedDescription
    alert.runModal()
}
