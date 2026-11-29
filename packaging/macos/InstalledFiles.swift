import Foundation

private func manifest(at url: URL) -> [String: Any]? {
    guard let data = try? Data(contentsOf: url) else { return nil }
    return (try? JSONSerialization.jsonObject(with: data)) as? [String: Any]
}

func installedFiles(applicationSupport: URL, desktop: URL, extensionKey: String) -> [URL] {
    let files = FileManager.default
    let host = applicationSupport.appendingPathComponent("YouTube Music Downloader")
    let registration = "com.heven1y.youtube_music_downloader"
    let browsers = [
        ("chrome", "Google/Chrome"),
        ("chromium", "Chromium"),
        ("edge", "Microsoft Edge"),
    ]

    var targets: [URL] = []
    for (browser, profile) in browsers {
        let launcher = host.appendingPathComponent("launch-\(browser)")
        let nativeManifest = applicationSupport
            .appendingPathComponent(profile)
            .appendingPathComponent("NativeMessagingHosts/\(registration).json")
        if let data = manifest(at: nativeManifest),
           data["name"] as? String == registration,
           data["path"] as? String == launcher.path {
            targets.append(nativeManifest)
        }
        targets.append(launcher)
    }

    for folder in [
        desktop.appendingPathComponent("YouTube Music Downloader Extension"),
        host.appendingPathComponent("extension"),
    ] {
        if manifest(at: folder.appendingPathComponent("manifest.json"))?["key"] as? String == extensionKey {
            targets.append(folder)
        }
    }

    targets += ["host.py", "messages.json", "messages.ru.json", "runtime"].map {
        host.appendingPathComponent($0)
    }
    return targets.filter { files.fileExists(atPath: $0.path) }
}
