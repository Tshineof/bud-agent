import AppKit

@main
enum App {
    @MainActor
    static func main() {
        let bud = Bud()
        NSApplication.shared.setActivationPolicy(.regular)
        NSApplication.shared.delegate = bud
        withExtendedLifetime(bud) { NSApplication.shared.run() }
    }
}
