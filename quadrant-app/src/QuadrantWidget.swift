import Cocoa
import WebKit
import Darwin

// MARK: - Models

struct WidgetConfig {
    var defaultAi: String = "antigravity"
    var vaultName: String = "应汐记忆库"
    var vaultRoot: String
    var aiWorkdir: String
    var hubAgents: String
    var relationAgents: String
    var remPy: String
    var remCmd: String
    var wxArchivePy: String
    var wechatArchive: Bool = true
    var geminiWebUrl: String = "https://gemini.google.com/app"
    var geminiCliCommand: String = "gemini"
    var antigravityExe: String = ""
    var dsExe: String = ""
    var claudeCli: String = ""
    var bgAiEngine: String = "claude_cli"
    var pythonExe: String = ""

    init(appDir: String) {
        let rootDir = URL(fileURLWithPath: appDir).deletingLastPathComponent().path
        self.vaultRoot = "\(rootDir)/vaults/应汐记忆库"
        self.aiWorkdir = self.vaultRoot
        self.hubAgents = "\(self.vaultRoot)/00_总控台/AGENTS.md"
        self.relationAgents = "\(self.vaultRoot)/01_关系库/AGENTS.md"
        self.remPy = "\(rootDir)/tools/rem.py"
        self.remCmd = "\(rootDir)/tools/rem"
        self.wxArchivePy = "\(rootDir)/tools/wx_archive.py"
    }

    func toFrontendDict() -> [String: Any] {
        return [
            "defaultAi": defaultAi,
            "vaultName": vaultName,
            "vaultRoot": vaultRoot,
            "hubAgents": hubAgents,
            "relationAgents": relationAgents,
            "remCmd": remCmd,
            "wechatArchive": wechatArchive,
            "bgAiEngine": bgAiEngine
        ]
    }
}

struct WidgetLocalState {
    var left: Double? = nil
    var top: Double? = nil
    var width: Double? = nil
    var height: Double? = nil
    var theme: String = "light" // "light" | "dark"
    var newList: String = "灵感池"
    var alwaysOnTop: Bool = false
    var autoPasteOnSwitch: Bool = false
    var autoSyncIntervalSec: Int = 900

    func toDict() -> [String: Any] {
        var d: [String: Any] = [
            "theme": theme,
            "newList": newList,
            "alwaysOnTop": alwaysOnTop,
            "autoPasteOnSwitch": autoPasteOnSwitch,
            "autoSyncIntervalSec": autoSyncIntervalSec
        ]
        d["left"] = left ?? NSNull()
        d["top"] = top ?? NSNull()
        d["width"] = width ?? NSNull()
        d["height"] = height ?? NSNull()
        return d
    }
}

// MARK: - Keyable Borderless Desktop Window

final class WidgetWindow: NSWindow {
    override var canBecomeKey: Bool { true }
    override var canBecomeMain: Bool { true }
}

// MARK: - App Controller

final class AppController: NSObject, NSApplicationDelegate, NSWindowDelegate, WKScriptMessageHandler {
    private let defaultWindowWidth: CGFloat = 1120
    private let defaultWindowHeight: CGFloat = 740
    private let minWindowWidth: CGFloat = 860
    private let minWindowHeight: CGFloat = 580
    private let quadKeys = ["重要紧急", "重要不紧急", "紧急不重要", "不重要不紧急", "灵感池"]
    private let aiCycleKeys = ["antigravity", "claude", "ds"]
    private let aiCycleNames: [String: String] = [
        "antigravity": "Antigravity",
        "claude": "Claude CLI",
        "ds": "DeepSeek",
        "gemini_cli": "Gemini CLI",
        "gemini_web": "Gemini 网页"
    ]
    private let launchAgentLabel = "com.quadrant.workbench.widget"

    private var appDir: String = ""
    private var rootDir: String = ""
    private var configPath: String = ""
    private var statePath: String = ""
    private var isStandaloneBundle: Bool = false
    private var cfg: WidgetConfig!
    private var local = WidgetLocalState()

    private var window: WidgetWindow!
    private var visualEffect: NSVisualEffectView!
    private var webView: WKWebView!
    private var statusItem: NSStatusItem!
    private var menuTopItem: NSMenuItem!
    private var menuAutoStartItem: NSMenuItem!

    private var isWebReady = false
    private var isSyncingChat = false
    private var isGeneratingBriefing = false
    private var streamServerProc: Process? = nil
    private var lastObservedTodosMtime: Date? = nil
    private var ignoreWatcherUntil: Date = .distantPast
    private var watchTimer: Timer?
    private var wxAutoSyncTimer: Timer?
    private var activeWxChatName: String = ""
    private var activeWxChatLimit: Int = 80

    private var dragMoveMonitor: Any?
    private var dragUpMonitor: Any?

    func applicationDidFinishLaunching(_ notification: Notification) {
        resolveDirectories()
        loadConfigAndState()
        startManagedStreamServer()
        setupEditMainMenu()
        setupWindow()
        setupStatusBarItem()
        setupDistributedListener()
        setupFilePolling()
        setupWxAutoSyncTimer()
    }

    func applicationWillTerminate(_ notification: Notification) {
        if let p = streamServerProc, p.isRunning {
            p.terminate()
        }
        streamServerProc = nil
    }

    private func startManagedStreamServer() {
        // 先清理旧会话遗留的 chat_stream_server.py，确保新进程直接作为「应汐」子进程继承 TCC 权限与身份归属
        let killer = Process()
        killer.executableURL = URL(fileURLWithPath: "/usr/bin/pkill")
        killer.arguments = ["-f", "chat_stream_server.py"]
        try? killer.run()
        killer.waitUntilExit()

        let srvPy = "\((cfg.remPy as NSString).deletingLastPathComponent)/chat_stream_server.py"
        guard FileManager.default.fileExists(atPath: srvPy) else { return }
        let proc = Process()
        proc.executableURL = URL(fileURLWithPath: resolvePythonExe())
        proc.arguments = ["-X", "utf8", srvPy]
        proc.currentDirectoryURL = URL(fileURLWithPath: rootDir)
        proc.environment = enrichedEnvironment()
        proc.standardInput = FileHandle.nullDevice
        proc.standardOutput = FileHandle.nullDevice
        proc.standardError = FileHandle.nullDevice
        do {
            try proc.run()
            self.streamServerProc = proc
        } catch {
            NSLog("Failed to launch chat_stream_server.py: \(error)")
        }
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool {
        return false
    }

    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        showWidgetWindow()
        return true
    }

    func applicationDidBecomeActive(_ notification: Notification) {
        if window != nil && (!window.isVisible || window.isMiniaturized) {
            showWidgetWindow()
        }
    }

    // MARK: - Directory & Config Resolution

    private func resolveDirectories() {
        let fm = FileManager.default
        let resPath = Bundle.main.resourcePath ?? ""
        // 独立发行重包模式：tools/rem.py 内嵌在 .app/Contents/Resources/tools/ 中
        if !resPath.isEmpty && fm.fileExists(atPath: "\(resPath)/tools/rem.py") {
            self.isStandaloneBundle = true
            let home = NSHomeDirectory()
            let supportDir = "\(home)/Library/Application Support/YingXi"
            let archiveDir = "\(supportDir)/chat_archives"
            let defaultVault = "\(home)/Documents/应汐记忆库"
            try? fm.createDirectory(atPath: supportDir, withIntermediateDirectories: true)
            try? fm.createDirectory(atPath: archiveDir, withIntermediateDirectories: true)

            self.appDir = supportDir
            self.rootDir = resPath
            self.configPath = "\(supportDir)/config.json"
            self.statePath = "\(supportDir)/widget-state.json"

            // 若首次启动尚未创建知识库，从内置脱敏模板复制一份干净知识库
            if !fm.fileExists(atPath: "\(defaultVault)/00_总控台/四象限待办.md") {
                let tplDir = "\(resPath)/vault_template"
                if fm.fileExists(atPath: tplDir) && !fm.fileExists(atPath: defaultVault) {
                    try? fm.copyItem(atPath: tplDir, toPath: defaultVault)
                } else {
                    try? fm.createDirectory(atPath: "\(defaultVault)/00_总控台", withIntermediateDirectories: true)
                }
            }

            // 首次启动自动生成干净 config.json（绝不写入 .app 只读目录）
            if !fm.fileExists(atPath: self.configPath) {
                let initCfg: [String: Any] = [
                    "defaultAi": "antigravity",
                    "vaultName": "应汐记忆库",
                    "vaultRoot": defaultVault,
                    "aiWorkdir": defaultVault,
                    "hubAgents": "\(defaultVault)/00_总控台/AGENTS.md",
                    "relationAgents": "\(defaultVault)/01_关系库/AGENTS.md",
                    "remPy": "\(resPath)/tools/rem.py",
                    "remCmd": "\(resPath)/tools/rem",
                    "wxArchivePy": "\(resPath)/tools/wx_archive.py",
                    "wxExportRoots": [archiveDir],
                    "wechatArchive": true
                ]
                if let data = try? JSONSerialization.data(withJSONObject: initCfg, options: [.prettyPrinted]) {
                    try? data.write(to: URL(fileURLWithPath: self.configPath), options: .atomic)
                }
            }
            return
        }

        let bundleURL = Bundle.main.bundleURL.resolvingSymlinksInPath()
        var candidateDir: String
        if bundleURL.pathExtension == "app" {
            candidateDir = bundleURL.deletingLastPathComponent().path
        } else {
            let exeURL = URL(fileURLWithPath: CommandLine.arguments[0]).resolvingSymlinksInPath()
            candidateDir = exeURL.deletingLastPathComponent().path
        }

        if !fm.fileExists(atPath: "\(candidateDir)/config.json") && !fm.fileExists(atPath: "\(candidateDir)/config.template.json") {
            let hintFile = (NSHomeDirectory() as NSString).appendingPathComponent(".quadrant_workbench/workbench_root.txt")
            if let savedRoot = try? String(contentsOfFile: hintFile, encoding: .utf8).trimmingCharacters(in: .whitespacesAndNewlines),
               !savedRoot.isEmpty,
               fm.fileExists(atPath: "\(savedRoot)/quadrant-app") {
                candidateDir = "\(savedRoot)/quadrant-app"
            }
        }

        self.appDir = candidateDir
        self.rootDir = URL(fileURLWithPath: candidateDir).deletingLastPathComponent().path
        self.configPath = "\(appDir)/config.json"
        self.statePath = "\(appDir)/widget-state.json"
    }

    private func loadConfigAndState() {
        cfg = WidgetConfig(appDir: appDir)
        if let data = try? Data(contentsOf: URL(fileURLWithPath: configPath)),
           let d = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any] {
            if let v = d["defaultAi"] as? String, !v.isEmpty { cfg.defaultAi = v }
            if let v = d["vaultName"] as? String, !v.isEmpty { cfg.vaultName = v }
            if let v = d["vaultRoot"] as? String, !v.isEmpty { cfg.vaultRoot = v }
            if let v = d["aiWorkdir"] as? String, !v.isEmpty { cfg.aiWorkdir = v }
            if let v = d["hubAgents"] as? String, !v.isEmpty { cfg.hubAgents = v }
            if let v = d["relationAgents"] as? String, !v.isEmpty { cfg.relationAgents = v }
            if let v = d["remPy"] as? String, !v.isEmpty { cfg.remPy = v }
            if let v = d["remCmd"] as? String, !v.isEmpty { cfg.remCmd = v }
            if let v = d["wxArchivePy"] as? String, !v.isEmpty { cfg.wxArchivePy = v }
            if let v = d["wechatArchive"] as? Bool { cfg.wechatArchive = v }
            if let v = d["geminiWebUrl"] as? String, !v.isEmpty { cfg.geminiWebUrl = v }
            if let v = d["geminiCliCommand"] as? String, !v.isEmpty { cfg.geminiCliCommand = v }
            if let v = d["antigravityExe"] as? String { cfg.antigravityExe = v }
            if let v = d["dsExe"] as? String { cfg.dsExe = v }
            if let v = d["claudeCli"] as? String { cfg.claudeCli = v }
            if let v = d["pythonExe"] as? String { cfg.pythonExe = v }
            if let gw = d["aiGateway"] as? [String: Any],
               let bg = gw["backgroundEngine"] as? String, !bg.isEmpty {
                cfg.bgAiEngine = bg
            }
        }

        local = WidgetLocalState()
        if let data = try? Data(contentsOf: URL(fileURLWithPath: statePath)),
           let s = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any] {
            if let l = s["left"] as? NSNumber { local.left = l.doubleValue }
            if let t = s["top"] as? NSNumber { local.top = t.doubleValue }
            if let w = s["width"] as? NSNumber, w.doubleValue >= Double(minWindowWidth) { local.width = w.doubleValue }
            if let h = s["height"] as? NSNumber, h.doubleValue >= Double(minWindowHeight) { local.height = h.doubleValue }
            if let th = s["theme"] as? String {
                if th == "dark" || th == "glass" || th == "clear" {
                    local.theme = (th == "dark") ? "dark" : "light"
                } else if th == "light" {
                    local.theme = "light"
                }
            }
            if let nl = s["newList"] as? String, !nl.isEmpty { local.newList = nl }
            if let top = s["alwaysOnTop"] as? Bool { local.alwaysOnTop = top }
            if let ap = s["autoPasteOnSwitch"] as? Bool { local.autoPasteOnSwitch = ap }
            if let asi = s["autoSyncIntervalSec"] as? NSNumber { local.autoSyncIntervalSec = asi.intValue }
        }
    }

    private func saveLocalState() {
        guard let data = try? JSONSerialization.data(withJSONObject: local.toDict(), options: [.prettyPrinted]) else { return }
        try? data.write(to: URL(fileURLWithPath: statePath), options: .atomic)
    }

    private func saveDefaultAi(_ aiKey: String) {
        cfg.defaultAi = aiKey
        guard var text = try? String(contentsOfFile: configPath, encoding: .utf8) else { return }
        if let regex = try? NSRegularExpression(pattern: #"("defaultAi"\s*:\s*)"[^"]*""#) {
            let range = NSRange(text.startIndex..<text.endIndex, in: text)
            if regex.firstMatch(in: text, range: range) != nil {
                text = regex.stringByReplacingMatches(in: text, range: range, withTemplate: "$1\"\(aiKey)\"")
                try? text.write(toFile: configPath, atomically: true, encoding: .utf8)
                return
            }
        }
    }

    // MARK: - Edit Menu (enables Cmd+C / Cmd+V / Cmd+A / Cmd+Z in LSUIElement WKWebView)

    private func setupEditMainMenu() {
        let mainMenu = NSMenu()

        let appMenuItem = NSMenuItem()
        mainMenu.addItem(appMenuItem)
        let appMenu = NSMenu()
        appMenu.addItem(withTitle: "隐藏看板", action: #selector(hideWidgetWindow), keyEquivalent: "w")
        appMenu.addItem(NSMenuItem.separator())
        appMenu.addItem(withTitle: "退出应汐", action: #selector(quitApp), keyEquivalent: "q")
        appMenuItem.submenu = appMenu

        let editMenuItem = NSMenuItem()
        mainMenu.addItem(editMenuItem)
        let editMenu = NSMenu(title: "编辑")
        editMenu.addItem(withTitle: "撤销", action: Selector(("undo:")), keyEquivalent: "z")
        editMenu.addItem(withTitle: "重做", action: Selector(("redo:")), keyEquivalent: "Z")
        editMenu.addItem(NSMenuItem.separator())
        editMenu.addItem(withTitle: "剪切", action: #selector(NSText.cut(_:)), keyEquivalent: "x")
        editMenu.addItem(withTitle: "复制", action: #selector(NSText.copy(_:)), keyEquivalent: "c")
        editMenu.addItem(withTitle: "粘贴", action: #selector(NSText.paste(_:)), keyEquivalent: "v")
        editMenu.addItem(withTitle: "全选", action: #selector(NSText.selectAll(_:)), keyEquivalent: "a")
        editMenuItem.submenu = editMenu

        NSApp.mainMenu = mainMenu
    }

    // MARK: - Window & WebView Setup

    private func setupWindow() {
        let initialFrame = computeInitialFrame()

        window = WidgetWindow(
            contentRect: initialFrame,
            styleMask: [.titled, .closable, .miniaturizable, .resizable, .fullSizeContentView],
            backing: .buffered,
            defer: false
        )
        window.delegate = self
        window.title = "应汐 · 个人记忆与 AI 助理"
        window.titlebarAppearsTransparent = true
        window.titleVisibility = .hidden
        window.minSize = NSSize(width: minWindowWidth, height: minWindowHeight)
        window.isOpaque = true
        window.hasShadow = true
        window.isReleasedWhenClosed = false
        window.level = local.alwaysOnTop ? .floating : .normal
        window.collectionBehavior = [.fullScreenPrimary]

        let container = NSView(frame: NSRect(x: 0, y: 0, width: initialFrame.width, height: initialFrame.height))
        container.wantsLayer = true
        container.autoresizingMask = [.width, .height]

        visualEffect = NSVisualEffectView(frame: container.bounds)
        visualEffect.autoresizingMask = [.width, .height]
        visualEffect.blendingMode = .behindWindow
        visualEffect.state = .active
        visualEffect.isHidden = true
        container.addSubview(visualEffect)

        let wkConfig = WKWebViewConfiguration()
        wkConfig.userContentController.add(self, name: "bridge")

        webView = WKWebView(frame: container.bounds, configuration: wkConfig)
        webView.autoresizingMask = [.width, .height]
        container.addSubview(webView)

        window.contentView = container
        applyNativeTheme()

        // Load ui.html from .app Resources or src/ui.html
        let resourceHTML = Bundle.main.path(forResource: "ui", ofType: "html")
        let srcHTML = "\(appDir)/src/ui.html"
        let htmlPath = (resourceHTML != nil && FileManager.default.fileExists(atPath: resourceHTML!)) ? resourceHTML! : srcHTML
        let htmlURL = URL(fileURLWithPath: htmlPath)
        webView.loadFileURL(htmlURL, allowingReadAccessTo: URL(fileURLWithPath: rootDir))

        showWidgetWindow()
    }

    func windowShouldClose(_ sender: NSWindow) -> Bool {
        hideWidgetWindow()
        return false
    }

    func windowDidResize(_ notification: Notification) {
        recordWindowTopLeft()
    }

    func windowDidMove(_ notification: Notification) {
        recordWindowTopLeft()
    }

    private func primaryVisibleFrame() -> NSRect {
        return NSScreen.main?.visibleFrame ?? NSScreen.screens.first?.visibleFrame ?? NSRect(x: 0, y: 0, width: 1440, height: 900)
    }

    private func primaryFullFrame() -> NSRect {
        return NSScreen.main?.frame ?? NSScreen.screens.first?.frame ?? NSRect(x: 0, y: 0, width: 1440, height: 900)
    }

    private func computeInitialFrame() -> NSRect {
        let vf = primaryVisibleFrame()
        let sf = primaryFullFrame()
        let w = min(CGFloat(local.width ?? Double(defaultWindowWidth)), vf.width - 40)
        let h = min(CGFloat(local.height ?? Double(defaultWindowHeight)), vf.height - 40)
        if let savedLeft = local.left, let savedTop = local.top {
            let maxY = sf.maxY - CGFloat(savedTop)
            let clampedX = max(vf.minX + 12, min(vf.maxX - w - 12, CGFloat(savedLeft)))
            let clampedMaxY = max(vf.minY + h + 12, min(vf.maxY - 12, maxY))
            return NSRect(x: clampedX, y: clampedMaxY - h, width: w, height: h)
        }
        let defaultX = vf.minX + (vf.width - w) / 2
        let defaultY = vf.minY + (vf.height - h) / 2
        return NSRect(x: defaultX, y: defaultY, width: w, height: h)
    }

    private func recordWindowTopLeft() {
        guard window != nil else { return }
        let sf = primaryFullFrame()
        local.left = Double(window.frame.origin.x)
        local.top = Double(sf.maxY - window.frame.maxY)
        local.width = Double(window.frame.size.width)
        local.height = Double(window.frame.size.height)
        saveLocalState()
    }

    @objc private func resetPositionToTopRight() {
        let vf = primaryVisibleFrame()
        let w = min(defaultWindowWidth, vf.width - 40)
        let h = min(defaultWindowHeight, vf.height - 40)
        let newX = vf.minX + (vf.width - w) / 2
        let newY = vf.minY + (vf.height - h) / 2
        window.setFrame(NSRect(x: newX, y: newY, width: w, height: h), display: true, animate: true)
        showWidgetWindow()
        recordWindowTopLeft()
        pushToast("窗口已居中复位")
    }

    private func resizeWindowPreservingTopEdge(newHeight: CGFloat) {
        // Standard resizable window; no automatic vertical jumping.
    }

    private func applyNativeTheme() {
        if local.theme == "dark" {
            window.appearance = NSAppearance(named: .darkAqua)
            window.backgroundColor = NSColor(calibratedRed: 17/255, green: 19/255, blue: 24/255, alpha: 1.0)
        } else {
            window.appearance = NSAppearance(named: .aqua)
            window.backgroundColor = NSColor(calibratedRed: 245/255, green: 246/255, blue: 248/255, alpha: 1.0)
        }
    }

    // MARK: - Dragging

    private func beginManualWindowDrag() {
        endManualWindowDrag()
        let startMouse = NSEvent.mouseLocation
        let startOrigin = window.frame.origin

        dragMoveMonitor = NSEvent.addLocalMonitorForEvents(matching: [.leftMouseDragged]) { [weak self] event in
            guard let self = self else { return event }
            let cur = NSEvent.mouseLocation
            let nx = startOrigin.x + (cur.x - startMouse.x)
            let ny = startOrigin.y + (cur.y - startMouse.y)
            self.window.setFrameOrigin(NSPoint(x: nx, y: ny))
            return event
        }
        dragUpMonitor = NSEvent.addLocalMonitorForEvents(matching: [.leftMouseUp]) { [weak self] event in
            guard let self = self else { return event }
            self.recordWindowTopLeft()
            self.endManualWindowDrag()
            return event
        }
    }

    private func endManualWindowDrag() {
        if let m = dragMoveMonitor { NSEvent.removeMonitor(m); dragMoveMonitor = nil }
        if let u = dragUpMonitor { NSEvent.removeMonitor(u); dragUpMonitor = nil }
    }

    // MARK: - Menu Bar Tray Icon (NSStatusItem)

    private func makeTrayIcon() -> NSImage {
        let img = NSImage(size: NSSize(width: 16, height: 16), flipped: true) { _ in
            let colors: [NSColor] = [
                NSColor(calibratedRed: 229/255, green: 72/255, blue: 77/255, alpha: 1.0),
                NSColor(calibratedRed: 245/255, green: 165/255, blue: 36/255, alpha: 1.0),
                NSColor(calibratedRed: 233/255, green: 196/255, blue: 106/255, alpha: 1.0),
                NSColor(calibratedRed: 142/255, green: 124/255, blue: 195/255, alpha: 1.0)
            ]
            let rects = [
                NSRect(x: 1, y: 1, width: 6, height: 6),
                NSRect(x: 9, y: 1, width: 6, height: 6),
                NSRect(x: 1, y: 9, width: 6, height: 6),
                NSRect(x: 9, y: 9, width: 6, height: 6)
            ]
            for i in 0..<4 {
                colors[i].setFill()
                NSBezierPath(roundedRect: rects[i], xRadius: 1.6, yRadius: 1.6).fill()
            }
            return true
        }
        img.isTemplate = false
        return img
    }

    private func launchAgentPlistPath() -> String {
        return (NSHomeDirectory() as NSString).appendingPathComponent("Library/LaunchAgents/\(launchAgentLabel).plist")
    }

    private func setupStatusBarItem() {
        statusItem = NSStatusBar.system.statusItem(withLength: NSStatusItem.squareLength)
        if let btn = statusItem.button {
            btn.image = makeTrayIcon()
            btn.toolTip = "应汐 · 个人记忆与 AI 助理"
        }

        let menu = NSMenu()
        menu.addItem(withTitle: "显示 / 隐藏看板", action: #selector(toggleWindowVisible), keyEquivalent: "")
        menu.addItem(withTitle: "复位到右上角", action: #selector(resetPositionToTopRight), keyEquivalent: "")

        menuTopItem = NSMenuItem(title: "窗口置顶", action: #selector(toggleAlwaysOnTop), keyEquivalent: "")
        menuTopItem.state = local.alwaysOnTop ? .on : .off
        menu.addItem(menuTopItem)

        menu.addItem(withTitle: "切换背景主题", action: #selector(cycleThemeAction), keyEquivalent: "")
        menu.addItem(withTitle: "打开 Obsidian 总控台", action: #selector(openObsidianHub), keyEquivalent: "")

        menuAutoStartItem = NSMenuItem(title: "开机自启", action: #selector(toggleAutoStart), keyEquivalent: "")
        menuAutoStartItem.state = FileManager.default.fileExists(atPath: launchAgentPlistPath()) ? .on : .off
        menu.addItem(menuAutoStartItem)

        menu.addItem(NSMenuItem.separator())
        menu.addItem(withTitle: "退出应汐", action: #selector(quitApp), keyEquivalent: "")

        for item in menu.items {
            item.target = self
        }
        statusItem.menu = menu
    }

    @objc private func showWidgetWindow() {
        NSApp.unhide(nil)
        if window.isMiniaturized {
            window.deminiaturize(nil)
        }
        window.level = local.alwaysOnTop ? .floating : .normal
        window.makeKeyAndOrderFront(nil)
        window.orderFrontRegardless()
        NSApp.activate(ignoringOtherApps: true)
    }

    @objc private func toggleWindowVisible() {
        if window.isVisible && !window.isMiniaturized && !NSApp.isHidden {
            hideWidgetWindow()
        } else {
            showWidgetWindow()
        }
    }

    @objc private func hideWidgetWindow() {
        window.orderOut(nil)
        NSApp.hide(nil)
    }

    @objc private func toggleAlwaysOnTop() {
        local.alwaysOnTop.toggle()
        window.level = local.alwaysOnTop ? .floating : .normal
        menuTopItem.state = local.alwaysOnTop ? .on : .off
        saveLocalState()
        pushState([
            "local": local.toDict(),
            "toast": local.alwaysOnTop ? "已开启窗口置顶" : "已切回桌面常规层级"
        ])
    }

    @objc private func cycleThemeAction() {
        local.theme = (local.theme == "light") ? "dark" : "light"
        saveLocalState()
        applyNativeTheme()
        let label = local.theme == "dark" ? "质感深色" : "清爽浅色"
        pushState([
            "local": local.toDict(),
            "toast": "外观主题已切换为：\(label)"
        ])
    }

    @objc private func toggleAutoStart() {
        let scriptPath = "\(appDir)/配置开机自启.sh"
        let isEnabled = FileManager.default.fileExists(atPath: launchAgentPlistPath())
        if FileManager.default.fileExists(atPath: scriptPath) {
            _ = runProcess(executable: "/bin/sh", args: isEnabled ? [scriptPath, "--remove"] : [scriptPath], timeoutSec: 10)
        } else {
            if isEnabled {
                try? FileManager.default.removeItem(atPath: launchAgentPlistPath())
            } else {
                let exePath = Bundle.main.executablePath ?? CommandLine.arguments[0]
                let plist = """
                <?xml version="1.0" encoding="UTF-8"?>
                <!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
                <plist version="1.0">
                <dict>
                    <key>Label</key>
                    <string>\(launchAgentLabel)</string>
                    <key>ProgramArguments</key>
                    <array>
                        <string>\(exePath)</string>
                    </array>
                    <key>WorkingDirectory</key>
                    <string>\(appDir)</string>
                    <key>RunAtLoad</key>
                    <true/>
                </dict>
                </plist>
                """
                let dir = (launchAgentPlistPath() as NSString).deletingLastPathComponent
                try? FileManager.default.createDirectory(atPath: dir, withIntermediateDirectories: true)
                try? plist.write(toFile: launchAgentPlistPath(), atomically: true, encoding: .utf8)
            }
        }
        let nowEnabled = FileManager.default.fileExists(atPath: launchAgentPlistPath())
        menuAutoStartItem.state = nowEnabled ? .on : .off
        if !window.isVisible { window.orderFrontRegardless() }
        pushToast(nowEnabled ? "已开启开机自启" : "已关闭开机自启")
    }

    @objc private func quitApp() {
        watchTimer?.invalidate()
        wxAutoSyncTimer?.invalidate()
        NSApplication.shared.terminate(nil)
    }

    // MARK: - Periodic Fast WeChat Auto-Refresh

    private func setupWxAutoSyncTimer() {
        wxAutoSyncTimer?.invalidate()
        wxAutoSyncTimer = nil
        let sec = local.autoSyncIntervalSec
        guard sec >= 30 else { return }
        wxAutoSyncTimer = Timer.scheduledTimer(withTimeInterval: TimeInterval(sec), repeats: true) { [weak self] _ in
            self?.performQuickWeChatSync(silent: true)
        }
    }

    private func performQuickWeChatSync(silent: Bool) {
        if isSyncingChat { return }
        let syncPy = "\((cfg.remPy as NSString).deletingLastPathComponent)/sync_rion_wechat_to_archive.py"
        guard FileManager.default.fileExists(atPath: syncPy) else { return }
        isSyncingChat = true
        if !silent {
            pushState(["isSyncingChat": true, "toast": "正在快速同步微信最新消息（约 3 秒）..."])
        } else {
            pushState(["isSyncingChat": true])
        }
        let currentChat = activeWxChatName
        let currentLimit = activeWxChatLimit
        DispatchQueue.global(qos: .utility).async { [weak self] in
            guard let self = self else { return }
            let venvPy = (NSHomeDirectory() as NSString).appendingPathComponent(".local/share/rion-wechat-cli/venv/bin/python")
            let pyExe = FileManager.default.fileExists(atPath: venvPy) ? venvPy : self.resolvePythonExe()
            let res = self.runProcess(executable: pyExe, args: ["-X", "utf8", syncPy, "--quick"], timeoutSec: 45)
            let out = res.stdout
            let needsFda = out.contains("wx-needs-fda") || res.stderr.contains("Operation not permitted")
            let ok = res.exitCode == 0 && out.contains("\"ok\": true")

            var patch: [String: Any] = ["isSyncingChat": false]
            if needsFda {
                patch["wxNeedsFda"] = true
                if !silent {
                    patch["toast"] = "⚠️ 需先给「四象限桌面看板.app」开启一次完全磁盘访问权限（点设置页一键打开）"
                }
            } else if ok {
                patch["wxNeedsFda"] = false
                let doc = self.fetchWxDoctor()
                let sessions = self.fetchWxSessions()
                let avatars = self.loadWxAvatarsDict()
                let fmt = DateFormatter()
                fmt.dateFormat = "HH:mm:ss"
                patch["wxChatCount"] = doc.chats
                patch["wxMsgCount"] = doc.msgs
                patch["wxSessions"] = sessions
                patch["wxAvatars"] = avatars
                patch["lastWxSyncTime"] = fmt.string(from: Date())
                if !currentChat.isEmpty {
                    let tlRaw = self.runPython(self.cfg.wxArchivePy, ["timeline", currentChat, "--limit", "\(currentLimit)"])
                    if let d = tlRaw.data(using: .utf8),
                       let parsed = (try? JSONSerialization.jsonObject(with: d)) as? [String: Any],
                       let msgs = parsed["messages"] as? [[String: Any]] {
                        let ch = parsed["chat"] as? [String: Any]
                        patch["wxTimeline"] = [
                            "chatName": currentChat,
                            "chatType": (ch?["chat_type"] as? String) ?? "private",
                            "totalCount": (ch?["message_count"] as? Int) ?? msgs.count,
                            "limit": currentLimit,
                            "messages": msgs
                        ]
                    }
                }
                if !silent {
                    patch["toast"] = "✅ 微信最新消息与未读数已刷新"
                }
            } else if !silent {
                patch["toast"] = "微信刷新未就绪，请检查完全磁盘访问权限"
            }
            DispatchQueue.main.async {
                self.isSyncingChat = false
                self.pushState(patch)
            }
        }
    }

    // MARK: - Single Instance Activation Listener & File Watcher

    private func setupDistributedListener() {
        DistributedNotificationCenter.default().addObserver(
            forName: NSNotification.Name("com.quadrant.workbench.show"),
            object: nil,
            queue: .main
        ) { [weak self] _ in
            guard let self = self else { return }
            self.showWidgetWindow()
        }
    }

    private func todosJsonPath() -> String {
        return "\(cfg.vaultRoot)/.data/todos.json"
    }

    private func currentTodosMtime() -> Date? {
        let attrs = try? FileManager.default.attributesOfItem(atPath: todosJsonPath())
        return attrs?[.modificationDate] as? Date
    }

    private func setupFilePolling() {
        lastObservedTodosMtime = currentTodosMtime()
        watchTimer = Timer.scheduledTimer(withTimeInterval: 2.0, repeats: true) { [weak self] _ in
            guard let self = self, self.isWebReady else { return }
            if Date() < self.ignoreWatcherUntil { return }
            let mtime = self.currentTodosMtime()
            if mtime != self.lastObservedTodosMtime {
                self.lastObservedTodosMtime = mtime
                self.refreshTodosAsync()
            }
        }
    }

    // MARK: - Python & Subprocess Runner

    private func enrichedEnvironment() -> [String: String] {
        var env = ProcessInfo.processInfo.environment
        let home = NSHomeDirectory()
        let extraPaths = [
            "/opt/homebrew/bin",
            "/usr/local/bin",
            "\(home)/.local/bin",
            "\(home)/.npm-global/bin",
            "/usr/bin",
            "/bin",
            "/usr/sbin",
            "/sbin"
        ]
        let existing = env["PATH"] ?? ""
        var merged = extraPaths
        for p in existing.split(separator: ":").map(String.init) where !p.isEmpty && !merged.contains(p) {
            merged.append(p)
        }
        env["PATH"] = merged.joined(separator: ":")
        env["PYTHONUTF8"] = "1"
        env["LANG"] = env["LANG"] ?? "zh_CN.UTF-8"
        if isStandaloneBundle {
            let resPath = Bundle.main.resourcePath ?? ""
            env["YINGXI_BUNDLED"] = "1"
            if let c = cfg {
                env["QUADRANT_VAULT_ROOT"] = c.vaultRoot
            }
            env["QUADRANT_CONFIG_FILE"] = configPath
            let bundledRion = "\(resPath)/rion"
            if FileManager.default.fileExists(atPath: "\(bundledRion)/rion_wechat_reader.py") {
                env["RION_WECHAT_RUNTIME_DIR"] = bundledRion
            }
        }
        env.removeValue(forKey: "PYTHONHOME")
        env.removeValue(forKey: "PYTHONPATH")
        return env
    }

    private func resolvePythonExe() -> String {
        let fm = FileManager.default
        if let resPath = Bundle.main.resourcePath {
            let bundledPy = "\(resPath)/runtime/python/bin/python3"
            if fm.isExecutableFile(atPath: bundledPy) {
                return bundledPy
            }
        }
        if !cfg.pythonExe.isEmpty && fm.isExecutableFile(atPath: cfg.pythonExe) {
            return cfg.pythonExe
        }
        for cand in ["/opt/homebrew/bin/python3", "/usr/local/bin/python3", "/usr/bin/python3"] {
            if fm.isExecutableFile(atPath: cand) {
                return cand
            }
        }
        return "/usr/bin/python3"
    }

    private func runProcess(
        executable: String,
        args: [String],
        stdinText: String? = nil,
        timeoutSec: TimeInterval = 15.0
    ) -> (exitCode: Int32, stdout: String, stderr: String, timedOut: Bool) {
        let proc = Process()
        proc.executableURL = URL(fileURLWithPath: executable)
        proc.arguments = args
        proc.currentDirectoryURL = URL(fileURLWithPath: rootDir)
        proc.environment = enrichedEnvironment()

        let outPipe = Pipe()
        let errPipe = Pipe()
        proc.standardOutput = outPipe
        proc.standardError = errPipe

        var inPipe: Pipe? = nil
        if stdinText != nil {
            let p = Pipe()
            proc.standardInput = p
            inPipe = p
        }

        do {
            try proc.run()
        } catch {
            return (-1, "", error.localizedDescription, false)
        }

        if let text = stdinText, let p = inPipe {
            if let d = (text + "\n").data(using: .utf8) {
                p.fileHandleForWriting.write(d)
            }
            try? p.fileHandleForWriting.close()
        }

        var outData = Data()
        var errData = Data()
        let group = DispatchGroup()

        group.enter()
        DispatchQueue.global(qos: .userInitiated).async {
            outData = outPipe.fileHandleForReading.readDataToEndOfFile()
            group.leave()
        }
        group.enter()
        DispatchQueue.global(qos: .userInitiated).async {
            errData = errPipe.fileHandleForReading.readDataToEndOfFile()
            group.leave()
        }

        let deadline = Date().addingTimeInterval(timeoutSec)
        var timedOut = false
        while proc.isRunning {
            if Date() >= deadline {
                timedOut = true
                proc.terminate()
                usleep(100_000)
                if proc.isRunning { kill(proc.processIdentifier, SIGKILL) }
                break
            }
            usleep(25_000)
        }
        proc.waitUntilExit()
        _ = group.wait(timeout: .now() + 2.0)

        let outStr = String(data: outData, encoding: .utf8) ?? ""
        let errStr = String(data: errData, encoding: .utf8) ?? ""
        return (proc.terminationStatus, outStr, errStr, timedOut)
    }

    private func runPython(_ scriptPath: String, _ pyArgs: [String], timeoutSec: TimeInterval = 15.0) -> String {
        let py = resolvePythonExe()
        let res = runProcess(executable: py, args: ["-X", "utf8", scriptPath] + pyArgs, timeoutSec: timeoutSec)
        if res.timedOut {
            DispatchQueue.main.async { [weak self] in
                self?.pushToast("后台操作超时，已中止：\((scriptPath as NSString).lastPathComponent)")
            }
            return "{\"error\":\"timeout\"}"
        }
        if res.exitCode != 0 && res.stdout.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
            let cleanErr = res.stderr.trimmingCharacters(in: .whitespacesAndNewlines).replacingOccurrences(of: "\"", with: "'")
            return "{\"error\":\"\(cleanErr)\"}"
        }
        return res.stdout
    }

    // MARK: - Data Fetchers

    private func fetchTodosDict() -> [String: [[String: Any]]] {
        var result: [String: [[String: Any]]] = [:]
        for k in quadKeys { result[k] = [] }

        let raw = runPython(cfg.remPy, ["fetch"])
        guard let data = raw.data(using: .utf8),
              let obj = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any],
              let lists = obj["lists"] as? [String: Any] else {
            return result
        }

        for k in quadKeys {
            guard let arr = lists[k] as? [[String: Any]] else { continue }
            result[k] = arr.map { row in
                [
                    "id": (row["id"] as? String) ?? "",
                    "listName": k,
                    "name": (row["name"] as? String) ?? "",
                    "body": (row["body"] as? String) ?? "",
                    "due": (row["due"] as? String) ?? "",
                    "weekly": (row["weekly"] as? String) ?? ""
                ]
            }
        }
        return result
    }

    private func fetchDoneList() -> [[String: Any]] {
        let raw = runPython(cfg.remPy, ["done", "30"])
        guard let data = raw.data(using: .utf8),
              let obj = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any],
              let arr = obj["done"] as? [[String: Any]] else {
            return []
        }
        return arr.map { row in
            [
                "id": (row["id"] as? String) ?? "",
                "listName": (row["list"] as? String) ?? "",
                "name": (row["name"] as? String) ?? "",
                "body": (row["body"] as? String) ?? "",
                "doneAt": (row["doneAt"] as? String) ?? ""
            ]
        }
    }

    private func fetchWxDoctor() -> (chats: Int, msgs: Int) {
        let raw = runPython(cfg.wxArchivePy, ["doctor"])
        guard let data = raw.data(using: .utf8),
              let obj = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any] else {
            return (0, 0)
        }
        let c = (obj["chat_count"] as? Int) ?? 0
        let m = (obj["message_count"] as? Int) ?? 0
        return (c, m)
    }

    private func fetchWxSessions() -> [[String: Any]] {
        let raw = runPython(cfg.wxArchivePy, ["sessions", "--limit", "200"])
        guard let data = raw.data(using: .utf8),
              let obj = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any],
              let arr = obj["sessions"] as? [[String: Any]] else {
            return []
        }
        return arr.map { r in
            [
                "username": (r["username"] as? String) ?? "",
                "name": (r["name"] as? String) ?? "",
                "title": (r["title"] as? String) ?? "",
                "chat_type": (r["chat_type"] as? String) ?? "private",
                "chatType": (r["chat_type"] as? String) ?? "private",
                "message_count": (r["message_count"] as? Int) ?? 0,
                "messageCount": (r["message_count"] as? Int) ?? 0,
                "unread_count": (r["unread_count"] as? Int) ?? 0,
                "last_time": (r["last_time"] as? String) ?? "",
                "lastTime": (r["last_time"] as? String) ?? "",
                "summary": (r["summary"] as? String) ?? ""
            ]
        }
    }

    private func loadWxAvatarsDict() -> [String: String] {
        let p = "\(cfg.vaultRoot)/.data/wx_avatars/_avatars.json"
        guard let data = try? Data(contentsOf: URL(fileURLWithPath: p)),
              let obj = (try? JSONSerialization.jsonObject(with: data)) as? [String: String] else {
            return [:]
        }
        return obj
    }

    private func fetchWxHits(args: [String], arrayKey: String) -> [[String: Any]] {
        let raw = runPython(cfg.wxArchivePy, args)
        guard let data = raw.data(using: .utf8),
              let obj = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any],
              let arr = obj[arrayKey] as? [[String: Any]] else {
            return []
        }
        return arr.map { r in
            [
                "chatName": (r["chat_name"] as? String) ?? "",
                "sender": (r["sender"] as? String) ?? "",
                "time": (r["time"] as? String) ?? "",
                "content": (r["content"] as? String) ?? ""
            ]
        }
    }

    private func readBriefingPayload(targetSnap: String?) -> [String: Any] {
        let bDir = "\(cfg.vaultRoot)/00_总控台/复盘/每日简报"
        let fm = FileManager.default
        var dates: [String] = []
        if let files = try? fm.contentsOfDirectory(atPath: bDir) {
            let mdNames = files
                .filter { $0.hasSuffix(".md") }
                .map { ($0 as NSString).deletingPathExtension }
                .sorted(by: >)
            dates = Array(mdNames.prefix(30))
        }

        let fmt = DateFormatter()
        fmt.dateFormat = "yyyy-MM-dd"
        var want = (targetSnap ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        if want.isEmpty {
            want = dates.first ?? fmt.string(from: Date())
        } else if !dates.isEmpty && !dates.contains(want) {
            want = dates[0]
        }

        let mdPath = "\(bDir)/\(want).md"
        var text = "暂无历史简报，点击上方「✨ 一键生成简报」即可在后台生成一份当前时间快照。"
        if fm.fileExists(atPath: mdPath), var raw = try? String(contentsOfFile: mdPath, encoding: .utf8) {
            if raw.hasPrefix("---") {
                if let r = raw.range(of: "\n---", range: raw.index(raw.startIndex, offsetBy: 3)..<raw.endIndex),
                   let nl = raw.range(of: "\n", range: r.upperBound..<raw.endIndex) {
                    raw = String(raw[nl.upperBound...]).trimmingCharacters(in: .whitespacesAndNewlines)
                }
            }
            text = raw
        }

        return [
            "briefingDates": dates,
            "briefingDate": want,
            "briefingText": text
        ]
    }

    private func fetchModelCatalog() -> [String: Any] {
        let regPy = "\((cfg.remPy as NSString).deletingLastPathComponent)/model_registry.py"
        guard FileManager.default.fileExists(atPath: regPy) else { return [:] }
        let out = runPython(regPy, [])
        guard let data = out.data(using: .utf8),
              let parsed = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any] else {
            return [:]
        }
        return parsed
    }

    private func handoffToOfficialApp(appId: String, prompt: String) {
        let pb = NSPasteboard.general
        pb.clearContents()
        pb.setString(prompt, forType: .string)

        let pathMap: [String: String] = [
            "app:antigravity": "/Applications/Antigravity.app",
            "app:chatgpt": "/Applications/ChatGPT.app",
            "app:claude": "/Applications/Claude.app",
            "app:gemini": "/Applications/Gemini.app",
            "app:codexpp": "/Applications/Codex++.app"
        ]
        if let appPath = pathMap[appId], FileManager.default.fileExists(atPath: appPath) {
            let openCfg = NSWorkspace.OpenConfiguration()
            openCfg.activates = true
            NSWorkspace.shared.openApplication(at: URL(fileURLWithPath: appPath), configuration: openCfg, completionHandler: nil)
        }
    }

    private func fetchBriefingDigest(cmdArgs: [String] = ["get"]) -> [String: Any] {
        let digPy = "\((cfg.remPy as NSString).deletingLastPathComponent)/briefing_digest.py"
        guard FileManager.default.fileExists(atPath: digPy) else { return [:] }
        let out = runPython(digPy, cmdArgs)
        guard let data = out.data(using: .utf8),
              let parsed = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any] else {
            return [:]
        }
        return parsed
    }

    private func refreshTodosAsync() {
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            guard let self = self else { return }
            let lists = self.fetchTodosDict()
            DispatchQueue.main.async {
                self.lastObservedTodosMtime = self.currentTodosMtime()
                self.pushState(["lists": lists])
            }
        }
    }

    // MARK: - Obsidian, Finder, URL & AI Launchers

    @objc private func openObsidianHub() {
        var comps = URLComponents(string: "obsidian://open")!
        comps.queryItems = [
            URLQueryItem(name: "vault", value: cfg.vaultName),
            URLQueryItem(name: "file", value: "00_总控台/00_总索引")
        ]
        if let url = comps.url, NSWorkspace.shared.open(url) {
            return
        }
        pushToast("打开 Obsidian 链接失败，请确认已安装 Obsidian 并将主库加入")
    }

    private func openFinderRelative(_ relPath: String) {
        let full = "\(cfg.vaultRoot)/\(relPath)"
        let fm = FileManager.default
        if !fm.fileExists(atPath: full) {
            try? fm.createDirectory(atPath: full, withIntermediateDirectories: true)
        }
        NSWorkspace.shared.selectFile(nil, inFileViewerRootedAtPath: full)
    }

    private func setClipboard(_ text: String) {
        let pb = NSPasteboard.general
        pb.clearContents()
        pb.setString(text, forType: .string)
    }

    private func findExecutable(named names: [String], explicit: String = "") -> String? {
        let fm = FileManager.default
        if !explicit.isEmpty && fm.isExecutableFile(atPath: explicit) {
            return explicit
        }
        let pathEnv = enrichedEnvironment()["PATH"] ?? ""
        for dir in pathEnv.split(separator: ":").map(String.init) {
            for n in names {
                let cand = "\(dir)/\(n)"
                if fm.isExecutableFile(atPath: cand) {
                    return cand
                }
            }
        }
        return nil
    }

    private func findAppBundle(candidates: [String], explicit: String = "") -> String? {
        let fm = FileManager.default
        if !explicit.isEmpty && fm.fileExists(atPath: explicit) {
            return explicit
        }
        let roots = ["/Applications", (NSHomeDirectory() as NSString).appendingPathComponent("Applications")]
        for root in roots {
            for name in candidates {
                let p = "\(root)/\(name)"
                if fm.fileExists(atPath: p) {
                    return p
                }
            }
        }
        return nil
    }

    private func launchTerminalScript(_ shellBody: String) -> Bool {
        let tmpDir = (NSTemporaryDirectory() as NSString).appendingPathComponent("QuadrantWidget")
        try? FileManager.default.createDirectory(atPath: tmpDir, withIntermediateDirectories: true)
        let runnerPath = "\(tmpDir)/run_ai_\(Int(Date().timeIntervalSince1970)).command"
        let fullScript = """
        #!/bin/zsh
        export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:$PATH"
        \(shellBody)
        """
        do {
            try fullScript.write(toFile: runnerPath, atomically: true, encoding: .utf8)
            try FileManager.default.setAttributes([.posixPermissions: 0o755], ofItemAtPath: runnerPath)
        } catch {
            return false
        }
        return NSWorkspace.shared.open(URL(fileURLWithPath: runnerPath))
    }

    private func shSingleQuote(_ s: String) -> String {
        return "'" + s.replacingOccurrences(of: "'", with: "'\\''") + "'"
    }

    private func launchAi(target: String, prompt: String) {
        setClipboard(prompt)

        if target == "copy" {
            pushToast("已复制完整 Prompt 到剪贴板")
            return
        }

        if target == "gemini_web" {
            if let u = URL(string: cfg.geminiWebUrl) {
                NSWorkspace.shared.open(u)
                pushToast("已复制问题并打开 Gemini 网页版，按 ⌘V 粘贴发送")
            } else {
                pushToast("问题已复制，请打开 gemini.google.com 按 ⌘V 粘贴发送")
            }
            return
        }

        if target == "claude" {
            if let claudeBin = findExecutable(named: ["claude"], explicit: cfg.claudeCli) {
                let tmpDir = (NSTemporaryDirectory() as NSString).appendingPathComponent("QuadrantWidget")
                try? FileManager.default.createDirectory(atPath: tmpDir, withIntermediateDirectories: true)
                let pFile = "\(tmpDir)/claude_prompt.txt"
                try? prompt.write(toFile: pFile, atomically: true, encoding: .utf8)
                let cmd = """
                cd \(shSingleQuote(cfg.aiWorkdir)) || exit 1
                echo ">>> 已进入四象限工作台主库，正在启动 Claude CLI..."
                \(shSingleQuote(claudeBin)) "$(cat \(shSingleQuote(pFile)))"
                exec zsh
                """
                if launchTerminalScript(cmd) {
                    pushToast("已拉起 Claude CLI 终端并自动带入上下文（同时已复制到剪贴板）")
                    return
                }
            }
            if let claudeApp = findAppBundle(candidates: ["Claude.app"]) {
                _ = runProcess(executable: "/usr/bin/open", args: ["-a", claudeApp], timeoutSec: 5)
                pushToast("问题已复制并唤起 Claude，在对话框按 ⌘V 粘贴发送")
                return
            }
            pushToast("已复制问题到剪贴板（未检测到 claude CLI，可直接粘贴发送）")
            return
        }

        if target == "gemini_cli" {
            let want = cfg.geminiCliCommand.trimmingCharacters(in: .whitespacesAndNewlines)
            let binName = want.isEmpty ? "gemini" : want
            if let geminiBin = findExecutable(named: [binName], explicit: binName.hasPrefix("/") ? binName : "") {
                let tmpDir = (NSTemporaryDirectory() as NSString).appendingPathComponent("QuadrantWidget")
                try? FileManager.default.createDirectory(atPath: tmpDir, withIntermediateDirectories: true)
                let pFile = "\(tmpDir)/gemini_prompt.txt"
                try? prompt.write(toFile: pFile, atomically: true, encoding: .utf8)
                let cmd = """
                cd \(shSingleQuote(cfg.aiWorkdir)) || exit 1
                echo ">>> 已进入四象限工作台主库，正在用 Gemini CLI 直接执行待办任务..."
                \(shSingleQuote(geminiBin)) --include-directories \(shSingleQuote(rootDir)) -i "$(cat \(shSingleQuote(pFile)))"
                exec zsh
                """
                if launchTerminalScript(cmd) {
                    pushToast("已拉起 Gemini CLI 终端并直接执行当前待办")
                    return
                }
            }
            pushToast("未检测到 Gemini CLI，问题已复制到剪贴板")
            return
        }

        if target == "ds" {
            if let dsApp = findAppBundle(candidates: ["DeepSeek Harness.app", "DeepSeek.app"], explicit: cfg.dsExe) {
                _ = runProcess(executable: "/usr/bin/open", args: ["-a", dsApp], timeoutSec: 5)
                pushToast("问题已复制并唤起 DeepSeek，在对话框按 ⌘V 粘贴发送")
            } else {
                pushToast("未检测到 DeepSeek Harness（可在 config.json 的 dsExe 指定路径）；问题已复制到剪贴板")
            }
            return
        }

        // Default: antigravity
        if let agyApp = findAppBundle(candidates: ["Antigravity.app", "Antigravity IDE.app"], explicit: cfg.antigravityExe) {
            _ = runProcess(executable: "/usr/bin/open", args: ["-a", agyApp, cfg.aiWorkdir], timeoutSec: 5)
            pushToast("问题已复制并唤起 Antigravity，在对话框按 ⌘V 粘贴发送")
            return
        }
        pushToast("问题已复制，请切到 Antigravity 对话框按 ⌘V 粘贴发送")
    }

    // MARK: - Sync Result Parser

    private func describeSyncResult(stdout: String, exitCode: Int32) -> String {
        guard let regex = try? NSRegularExpression(pattern: #"RESULT wx=(\S+) qq=(\S+)"#),
              let match = regex.firstMatch(in: stdout, range: NSRange(stdout.startIndex..<stdout.endIndex, in: stdout)),
              let r1 = Range(match.range(at: 1), in: stdout),
              let r2 = Range(match.range(at: 2), in: stdout) else {
            return "同步结束，但未解析到结果（退出码 \(exitCode)），详情见 backups/daily_sync.log"
        }
        let wx = String(stdout[r1])
        let qq = String(stdout[r2])
        func label(_ s: String) -> String {
            switch s {
            case "ok": return "✓"
            case "fail": return "✗ 失败"
            case "skip-norun": return "未运行，跳过"
            case "skip-noauth": return "待完成一次终端密钥授权"
            case "skip-noskill": return "未装解密技能，跳过"
            case "skip-noqq": return "暂无可用密钥，跳过"
            default: return s
            }
        }
        let line = "微信 \(label(wx)) · QQ \(label(qq))"
        if wx == "fail" || qq == "fail" {
            return "同步有失败：\(line)（详情见 backups/daily_sync.log）"
        }
        if wx == "ok" || qq == "ok" {
            return "✅ 同步完成：\(line)"
        }
        return "暂无直接数据库同步源：\(line)（可将聊天文本放入导入目录）"
    }

    // MARK: - Chat Thread Persistence

    private func chatThreadsPath() -> String {
        return "\(cfg.vaultRoot)/.data/chat_threads.json"
    }

    private func loadChatThreadsFromDisk() -> [String: Any] {
        guard let data = try? Data(contentsOf: URL(fileURLWithPath: chatThreadsPath())),
              let obj = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any] else {
            return [:]
        }
        return obj
    }

    private func saveChatThreadsToDisk(_ threads: [String: Any]) {
        let p = chatThreadsPath()
        let dir = (p as NSString).deletingLastPathComponent
        try? FileManager.default.createDirectory(atPath: dir, withIntermediateDirectories: true)
        if let data = try? JSONSerialization.data(withJSONObject: threads, options: [.prettyPrinted]) {
            try? data.write(to: URL(fileURLWithPath: p), options: .atomic)
        }
    }

    // MARK: - JS Bridge Communication

    private func pushState(_ dict: [String: Any]) {
        guard isWebReady,
              let data = try? JSONSerialization.data(withJSONObject: dict),
              let json = String(data: data, encoding: .utf8) else { return }
        webView.evaluateJavaScript("window.__updateState && window.__updateState(\(json));", completionHandler: nil)
    }

    private func pushToast(_ msg: String) {
        pushState(["toast": msg])
    }

    func userContentController(_ userContentController: WKUserContentController, didReceive message: WKScriptMessage) {
        guard let body = message.body as? [String: Any],
              let action = body["action"] as? String else { return }

        switch action {
        case "ready":
            isWebReady = true
            DispatchQueue.global(qos: .userInitiated).async { [weak self] in
                guard let self = self else { return }
                let lists = self.fetchTodosDict()
                let doneList = self.fetchDoneList()
                let doc = self.fetchWxDoctor()
                let sessions = self.fetchWxSessions()
                let avatars = self.loadWxAvatarsDict()
                let brief = self.readBriefingPayload(targetSnap: nil)
                let digest = self.fetchBriefingDigest()
                let catalog = self.fetchModelCatalog()
                let chatThreads = self.loadChatThreadsFromDisk()
                let autoStart = FileManager.default.fileExists(atPath: self.launchAgentPlistPath())
                DispatchQueue.main.async {
                    self.lastObservedTodosMtime = self.currentTodosMtime()
                    var payload: [String: Any] = [
                        "cfg": self.cfg.toFrontendDict(),
                        "local": self.local.toDict(),
                        "lists": lists,
                        "doneItems": doneList,
                        "wxChatCount": doc.chats,
                        "wxMsgCount": doc.msgs,
                        "wxSessions": sessions,
                        "wxAvatars": avatars,
                        "briefingDigest": digest,
                        "modelCatalog": catalog,
                        "chatThreads": chatThreads,
                        "autoStartEnabled": autoStart
                    ]
                    for (k, v) in brief { payload[k] = v }
                    self.pushState(payload)
                }
            }

        case "setTheme":
            if let th = body["theme"] as? String, (th == "light" || th == "dark") {
                local.theme = th
                saveLocalState()
                applyNativeTheme()
                pushState([
                    "local": local.toDict(),
                    "toast": th == "dark" ? "已切换为质感深色" : "已切换为清爽浅色"
                ])
            }

        case "toggleAutoStart":
            toggleAutoStart()
            pushState(["autoStartEnabled": FileManager.default.fileExists(atPath: launchAgentPlistPath())])

        case "toggleAutoPaste":
            local.autoPasteOnSwitch.toggle()
            saveLocalState()
            if local.autoPasteOnSwitch && !AXIsProcessTrusted() {
                pushState([
                    "local": local.toDict(),
                    "toast": "已开启自动粘贴（请在「系统设置 → 隐私与安全性 → 辅助功能」勾选本应用；绝不自动按回车发送）"
                ])
            } else {
                pushState([
                    "local": local.toDict(),
                    "toast": local.autoPasteOnSwitch ? "已开启切到微信后自动 ⌘V 粘贴（绝不自动发送）" : "已关闭自动粘贴（仅复制并切换窗口）"
                ])
            }

        case "copyAndSwitchApp":
            let txt = (body["text"] as? String) ?? ""
            let appKind = (body["app"] as? String) ?? "wechat"
            let pb = NSPasteboard.general
            pb.clearContents()
            pb.setString(txt, forType: .string)

            let appPath = (appKind == "qq") ? "/Applications/QQ.app" : "/Applications/WeChat.app"
            let appDisplay = (appKind == "qq") ? "QQ" : "微信"
            if FileManager.default.fileExists(atPath: appPath) {
                let cfgOpen = NSWorkspace.OpenConfiguration()
                cfgOpen.activates = true
                NSWorkspace.shared.openApplication(at: URL(fileURLWithPath: appPath), configuration: cfgOpen) { [weak self] _, _ in
                    guard let self = self else { return }
                    if self.local.autoPasteOnSwitch && AXIsProcessTrusted() {
                        DispatchQueue.main.asyncAfter(deadline: .now() + 0.35) {
                            let src = CGEventSource(stateID: .hidSystemState)
                            // Virtual keycode 9 = 'v'
                            let keyDown = CGEvent(keyboardEventSource: src, virtualKey: 9, keyDown: true)
                            keyDown?.flags = .maskCommand
                            let keyUp = CGEvent(keyboardEventSource: src, virtualKey: 9, keyDown: false)
                            keyUp?.flags = .maskCommand
                            keyDown?.post(tap: .cghidEventTap)
                            keyUp?.post(tap: .cghidEventTap)
                        }
                    }
                }
                let hint = (local.autoPasteOnSwitch && AXIsProcessTrusted())
                    ? "已复制并切到\(appDisplay)自动粘贴，请确认联系人后按回车发送"
                    : "已复制到剪贴板并切到\(appDisplay)，按 ⌘V 粘贴确认后发送"
                pushToast(hint)
            } else {
                pushToast("已复制到剪贴板（未检测到 /Applications/\(appDisplay)）")
            }

        case "saveNoteToObsidian":
            let chatName = ((body["chatName"] as? String) ?? "未命名会话").trimmingCharacters(in: .whitespacesAndNewlines)
            let content = ((body["content"] as? String) ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
            let source = (body["source"] as? String) ?? "微信私聊"
            let kind = (body["kind"] as? String) ?? "private" // "private" | "group" | "topic"
            guard !content.isEmpty else {
                pushToast("没有可保存的内容")
                return
            }
            let fmtDate = DateFormatter()
            fmtDate.dateFormat = "yyyy-MM-dd"
            let today = fmtDate.string(from: Date())
            let fmtTime = DateFormatter()
            fmtTime.dateFormat = "HH:mm"
            let hmStr = fmtTime.string(from: Date())

            let safeName = chatName.replacingOccurrences(of: #"[/\\:*?"<>|]"#, with: "_", options: .regularExpression)
            let subDir: String
            let noteType: String
            let tagList: String
            let headingPrefix: String
            switch kind {
            case "group":
                subDir = "02_专题库/群聊沉淀"
                noteType = "群聊沉淀"
                tagList = "[AI副驾驶, 群聊沉淀]"
                headingPrefix = "群聊沉淀"
            case "topic":
                subDir = "02_专题库/AI话题沉淀"
                noteType = "话题沉淀"
                tagList = "[AI助理, 话题沉淀]"
                headingPrefix = "AI 话题沉淀"
            default:
                subDir = "01_关系库/对话复盘"
                noteType = "对话复盘"
                tagList = "[AI副驾驶, 对话复盘]"
                headingPrefix = "对话复盘"
            }

            let noteDir = "\(cfg.vaultRoot)/\(subDir)"
            try? FileManager.default.createDirectory(atPath: noteDir, withIntermediateDirectories: true)
            let filePath = "\(noteDir)/\(today)_\(safeName).md"

            let block = "\n## 沉淀记录 · \(hmStr)\n\n\(content)\n"
            if FileManager.default.fileExists(atPath: filePath),
               let existing = try? String(contentsOfFile: filePath, encoding: .utf8) {
                try? (existing + "\n---\n" + block).write(toFile: filePath, atomically: true, encoding: .utf8)
            } else {
                let full = """
                ---
                type: \(noteType)
                date: \(today)
                source: \(source)
                entity: "[[\(chatName)]]"
                tags: \(tagList)
                status: 已沉淀
                ---

                # \(headingPrefix) · \(chatName)

                > 关联实体：[[\(chatName)]] ｜ 来源：\(source)
                \(block)
                """
                try? full.write(toFile: filePath, atomically: true, encoding: .utf8)
            }
            pushToast("✅ 已规范归档至 Obsidian：\(subDir)/\(today)_\(safeName).md")

        case "saveChatThreads":
            if let threads = body["threads"] as? [String: Any] {
                saveChatThreadsToDisk(threads)
            }

        case "refreshModelCatalog":
            DispatchQueue.global(qos: .userInitiated).async { [weak self] in
                guard let self = self else { return }
                let catalog = self.fetchModelCatalog()
                DispatchQueue.main.async {
                    self.pushState(["modelCatalog": catalog, "toast": "已刷新本机 CLI 与服务商模型清单"])
                }
            }

        case "saveProvider":
            let name = (body["name"] as? String) ?? ""
            let baseUrl = (body["baseUrl"] as? String) ?? ""
            let apiKey = (body["apiKey"] as? String) ?? ""
            let manualModels = (body["manualModels"] as? String) ?? ""
            let pid = (body["id"] as? String) ?? ""
            let provPy = "\((cfg.remPy as NSString).deletingLastPathComponent)/providers_store.py"
            DispatchQueue.global(qos: .userInitiated).async { [weak self] in
                guard let self = self else { return }
                let reqObj: [String: Any] = [
                    "id": pid,
                    "name": name,
                    "baseUrl": baseUrl,
                    "apiKey": apiKey,
                    "manualModels": manualModels
                ]
                var stdinStr = "{}"
                if let d = try? JSONSerialization.data(withJSONObject: reqObj),
                   let s = String(data: d, encoding: .utf8) {
                    stdinStr = s
                }
                let py = self.resolvePythonExe()
                let res = self.runProcess(executable: py, args: ["-X", "utf8", provPy, "save"], stdinText: stdinStr, timeoutSec: 20)
                var toastMsg = "服务商已保存"
                if let d = res.stdout.data(using: .utf8),
                   let obj = (try? JSONSerialization.jsonObject(with: d)) as? [String: Any] {
                    let cnt = (obj["modelsCount"] as? Int) ?? 0
                    let fetchedOk = (obj["fetchedOk"] as? Bool) ?? false
                    let ferr = (obj["fetchError"] as? String) ?? ""
                    if fetchedOk {
                        toastMsg = "✅ 已保存「\(name)」并成功拉取 \(cnt) 个真实模型"
                    } else if cnt > 0 {
                        toastMsg = "已保存「\(name)」（自动拉取失败，已使用手动填写的 \(cnt) 个模型）"
                    } else {
                        toastMsg = "已保存「\(name)」，但拉取 /v1/models 失败：\(ferr.prefix(80))"
                    }
                }
                let catalog = self.fetchModelCatalog()
                DispatchQueue.main.async {
                    self.pushState(["modelCatalog": catalog, "toast": toastMsg])
                }
            }

        case "fetchProviderModels":
            let pid = (body["providerId"] as? String) ?? ""
            let provPy = "\((cfg.remPy as NSString).deletingLastPathComponent)/providers_store.py"
            DispatchQueue.global(qos: .userInitiated).async { [weak self] in
                guard let self = self else { return }
                let out = self.runPython(provPy, ["fetch", pid], timeoutSec: 20)
                var toastMsg = "模型列表已刷新"
                if let d = out.data(using: .utf8),
                   let obj = (try? JSONSerialization.jsonObject(with: d)) as? [String: Any] {
                    let ok = (obj["ok"] as? Bool) ?? false
                    let cnt = (obj["modelsCount"] as? Int) ?? 0
                    let err = (obj["error"] as? String) ?? ""
                    toastMsg = ok ? "✅ 已实时拉取 \(cnt) 个真实模型" : "拉取失败：\(err.prefix(90))"
                }
                let catalog = self.fetchModelCatalog()
                DispatchQueue.main.async {
                    self.pushState(["modelCatalog": catalog, "toast": toastMsg])
                }
            }

        case "deleteProvider":
            let pid = (body["providerId"] as? String) ?? ""
            let provPy = "\((cfg.remPy as NSString).deletingLastPathComponent)/providers_store.py"
            DispatchQueue.global(qos: .userInitiated).async { [weak self] in
                guard let self = self else { return }
                _ = self.runPython(provPy, ["delete", pid])
                let catalog = self.fetchModelCatalog()
                DispatchQueue.main.async {
                    self.pushState(["modelCatalog": catalog, "toast": "已删除该服务商"])
                }
            }

        case "openCliLogin":
            let cliName = (body["cli"] as? String) ?? "gemini"
            let cmd = "export PATH=\"$HOME/.local/node-current/bin:$HOME/.local/bin:/opt/homebrew/bin:$PATH\"; clear; echo '正在启动官方 \(cliName) CLI，按提示完成官方账号登录后即可关闭窗口并回到软件点「重新扫描」...'; \(cliName)"
            let esc = cmd.replacingOccurrences(of: "\\", with: "\\\\").replacingOccurrences(of: "\"", with: "\\\"")
            let osa = "tell application \"Terminal\"\nactivate\ndo script \"\(esc)\"\nend tell"
            _ = runProcess(executable: "/usr/bin/osascript", args: ["-e", osa], timeoutSec: 10)
            pushToast("已打开终端运行官方 \(cliName) CLI，登录完成后点「🔄 重新扫描」即可")

        case "refineTodoTitle":
            let todoId = (body["todoId"] as? String) ?? ""
            let rawTitle = (body["rawTitle"] as? String) ?? ""
            let rawBody = (body["rawBody"] as? String) ?? ""
            let chatName = (body["chatName"] as? String) ?? ""
            let engine = (body["engine"] as? String) ?? ""
            let model = (body["model"] as? String) ?? ""
            let chatPy = "\((cfg.remPy as NSString).deletingLastPathComponent)/chat_assistant.py"
            pushToast("✨ AI 正在提炼清晰待办标题...")
            ignoreWatcherUntil = Date().addingTimeInterval(2.0)
            DispatchQueue.global(qos: .userInitiated).async { [weak self] in
                guard let self = self else { return }
                let reqObj: [String: Any] = [
                    "scene": "refine_todo",
                    "todoId": todoId,
                    "rawTitle": rawTitle,
                    "rawBody": rawBody,
                    "chatName": chatName,
                    "engine": engine,
                    "model": model
                ]
                var stdinStr = "{}"
                if let d = try? JSONSerialization.data(withJSONObject: reqObj),
                   let s = String(data: d, encoding: .utf8) {
                    stdinStr = s
                }
                let py = self.resolvePythonExe()
                let res = self.runProcess(executable: py, args: ["-X", "utf8", chatPy], stdinText: stdinStr, timeoutSec: 90)
                var toastMsg = "提炼失败，请确认已连通内嵌 AI 模型"
                var freshLists: [String: Any]? = nil
                if let d = res.stdout.data(using: .utf8),
                   let obj = (try? JSONSerialization.jsonObject(with: d)) as? [String: Any] {
                    let ok = (obj["ok"] as? Bool) ?? false
                    if ok {
                        let nt = (obj["refinedTitle"] as? String) ?? ""
                        toastMsg = "✨ 已提炼标题：\(nt)"
                        freshLists = self.fetchTodosDict()
                    } else if let r = obj["reply"] as? String, !r.isEmpty {
                        toastMsg = r
                    }
                }
                DispatchQueue.main.async {
                    var patch: [String: Any] = ["toast": toastMsg, "refiningTodoId": ""]
                    if let fl = freshLists {
                        self.lastObservedTodosMtime = self.currentTodosMtime()
                        patch["lists"] = fl
                    }
                    self.pushState(patch)
                }
            }

        case "chatSend":
            let reqId = (body["reqId"] as? String) ?? UUID().uuidString
            let channel = (body["channel"] as? String) ?? "assistant"
            let userMsg = (body["message"] as? String) ?? ""
            let chatName = (body["chatName"] as? String) ?? ""
            let scene = (body["scene"] as? String) ?? ""
            let engine = (body["engine"] as? String) ?? ""
            let model = (body["model"] as? String) ?? ""
            let history = (body["history"] as? [[String: Any]]) ?? []
            let chatPy = "\((cfg.remPy as NSString).deletingLastPathComponent)/chat_assistant.py"
            DispatchQueue.global(qos: .userInitiated).async { [weak self] in
                guard let self = self else { return }
                let reqObj: [String: Any] = [
                    "channel": channel,
                    "message": userMsg,
                    "chatName": chatName,
                    "scene": scene,
                    "engine": engine,
                    "model": model,
                    "history": history
                ]
                var stdinStr = "{}"
                if let d = try? JSONSerialization.data(withJSONObject: reqObj),
                   let s = String(data: d, encoding: .utf8) {
                    stdinStr = s
                }
                let py = self.resolvePythonExe()
                let res = self.runProcess(executable: py, args: ["-X", "utf8", chatPy], stdinText: stdinStr, timeoutSec: 180)
                var replyObj: [String: Any] = [
                    "reqId": reqId,
                    "channel": channel,
                    "ok": false,
                    "reply": "处理消息时出现异常，请稍后再试。",
                    "cards": []
                ]
                if let data = res.stdout.data(using: .utf8),
                   let parsed = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any] {
                    for (k, v) in parsed { replyObj[k] = v }
                }
                let needRefresh = (replyObj["refreshTodos"] as? Bool) ?? false
                let freshLists = needRefresh ? self.fetchTodosDict() : nil
                let handoff = replyObj["handoff"] as? [String: Any]
                DispatchQueue.main.async {
                    if let ho = handoff,
                       let appId = ho["app"] as? String,
                       let hp = ho["prompt"] as? String {
                        self.handoffToOfficialApp(appId: appId, prompt: hp)
                    }
                    var patch: [String: Any] = ["chatResponse": replyObj]
                    if let fl = freshLists {
                        self.lastObservedTodosMtime = self.currentTodosMtime()
                        patch["lists"] = fl
                    }
                    self.pushState(patch)
                }
            }

        case "setAutoSyncInterval":
            let sec = (body["seconds"] as? Int) ?? 120
            local.autoSyncIntervalSec = sec
            saveLocalState()
            setupWxAutoSyncTimer()
            let lbl = sec <= 0 ? "已关闭自动刷新" : "已设为每 \(sec / 60) 分钟自动静默刷新微信"
            pushState(["local": local.toDict(), "toast": lbl])

        case "openFullDiskAccessSettings":
            if let url = URL(string: "x-apple.systempreferences:com.apple.preference.security?Privacy_AllFiles") {
                NSWorkspace.shared.open(url)
            }
            NSWorkspace.shared.activateFileViewerSelecting([Bundle.main.bundleURL])
            pushToast("已打开「完全磁盘访问权限」并定位本应用，将其拖入列表并勾选后重启即可")

        case "loadWxTimeline":
            let chatName = (body["chatName"] as? String) ?? ""
            let limit = (body["limit"] as? Int) ?? 80
            activeWxChatName = chatName
            activeWxChatLimit = limit
            DispatchQueue.global(qos: .userInitiated).async { [weak self] in
                guard let self = self else { return }
                let out = self.runPython(self.cfg.wxArchivePy, ["timeline", chatName, "--limit", "\(limit)"])
                var messages: [[String: Any]] = []
                var chatType = "private"
                var totalCount = 0
                if let data = out.data(using: .utf8),
                   let parsed = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any] {
                    if let arr = parsed["messages"] as? [[String: Any]] {
                        messages = arr
                    }
                    if let ch = parsed["chat"] as? [String: Any] {
                        chatType = (ch["chat_type"] as? String) ?? "private"
                        totalCount = (ch["message_count"] as? Int) ?? messages.count
                    }
                }
                DispatchQueue.main.async {
                    self.pushState([
                        "wxTimeline": [
                            "chatName": chatName,
                            "chatType": chatType,
                            "totalCount": totalCount,
                            "limit": limit,
                            "messages": messages
                        ]
                    ])
                }
            }

        case "importQqFile":
            let panel = NSOpenPanel()
            panel.title = "选择导出的 QQ 聊天记录文件"
            panel.allowsMultipleSelection = true
            panel.canChooseDirectories = false
            panel.allowedFileTypes = ["txt", "md", "json", "csv"]
            panel.beginSheetModal(for: window) { [weak self] resp in
                guard let self = self, resp == .OK, !panel.urls.isEmpty else { return }
                let destDir = "\(self.cfg.vaultRoot)/01_关系库/QQ导入"
                try? FileManager.default.createDirectory(atPath: destDir, withIntermediateDirectories: true)
                var copied = 0
                for u in panel.urls {
                    let dst = URL(fileURLWithPath: destDir).appendingPathComponent(u.lastPathComponent)
                    try? FileManager.default.removeItem(at: dst)
                    if (try? FileManager.default.copyItem(at: u, to: dst)) != nil {
                        copied += 1
                    }
                }
                DispatchQueue.global(qos: .userInitiated).async {
                    let doc = self.fetchWxDoctor()
                    let sessions = self.fetchWxSessions()
                    DispatchQueue.main.async {
                        self.pushState([
                            "wxChatCount": doc.chats,
                            "wxMsgCount": doc.msgs,
                            "wxSessions": sessions,
                            "toast": "✅ 已导入 \(copied) 个 QQ 记录文件并刷新列表"
                        ])
                    }
                }
            }

        case "resize":
            if let h = body["height"] as? NSNumber {
                resizeWindowPreservingTopEdge(newHeight: CGFloat(truncating: h))
            }

        case "startDrag":
            beginManualWindowDrag()

        case "resetPosition":
            resetPositionToTopRight()

        case "focusApp":
            NSApp.activate(ignoringOtherApps: true)
            window.makeKeyAndOrderFront(nil)

        case "hideWindow":
            hideWidgetWindow()

        case "cycleTheme":
            cycleThemeAction()

        case "toggleTopmost":
            toggleAlwaysOnTop()

        case "cycleDefaultAi":
            let curIdx = aiCycleKeys.firstIndex(of: cfg.defaultAi) ?? 0
            let next = aiCycleKeys[(curIdx + 1) % aiCycleKeys.count]
            saveDefaultAi(next)
            let name = aiCycleNames[next] ?? "Antigravity"
            pushState([
                "cfg": cfg.toFrontendDict(),
                "toast": "前台 AI 已切为：\(name)（点「交给」会打开它并复制好问题）"
            ])

        case "setNewList":
            if let ln = body["listName"] as? String, !ln.isEmpty {
                local.newList = ln
                saveLocalState()
            }

        case "openObsidian":
            openObsidianHub()

        case "openFinder":
            if let rel = body["relPath"] as? String {
                openFinderRelative(rel)
            }

        case "openUrl":
            if let uStr = body["url"] as? String, let url = URL(string: uStr) {
                NSWorkspace.shared.open(url)
            }

        case "launchAi":
            if let target = body["target"] as? String, let prompt = body["prompt"] as? String {
                launchAi(target: target, prompt: prompt)
            }

        case "saveDeepSeekKey":
            guard let key = body["key"] as? String, !key.isEmpty else { return }
            let gwPy = "\((cfg.remPy as NSString).deletingLastPathComponent)/ai_gateway.py"
            DispatchQueue.global(qos: .userInitiated).async { [weak self] in
                guard let self = self else { return }
                let py = self.resolvePythonExe()
                let res = self.runProcess(executable: py, args: ["-X", "utf8", gwPy, "set-key"], stdinText: key, timeoutSec: 15)
                let ok = res.exitCode == 0 && res.stdout.contains("\"ok\": true")
                let catalog = ok ? self.fetchModelCatalog() : nil
                DispatchQueue.main.async {
                    if ok {
                        var patch: [String: Any] = [
                            "keySavedOk": true,
                            "toast": "DeepSeek 密钥已保存到本机，V3/R1 模型已就绪"
                        ]
                        if let cat = catalog { patch["modelCatalog"] = cat }
                        self.pushState(patch)
                    } else {
                        let errMsg = (res.stderr + " " + res.stdout).trimmingCharacters(in: .whitespacesAndNewlines)
                        self.pushState(["keySaveErr": "保存失败：\(errMsg.suffix(160))"])
                    }
                }
            }

        case "todoAction":
            guard let cmd = body["cmd"] as? String else { return }
            let args = (body["args"] as? [String]) ?? []
            let toast = (body["toast"] as? String) ?? ""
            let reloadDone = (body["reloadDone"] as? Bool) ?? false
            let refocusNew = (body["refocusNewInput"] as? Bool) ?? false
            let afterLaunch = body["afterLaunchAi"] as? [String: String]

            ignoreWatcherUntil = Date().addingTimeInterval(1.0)
            DispatchQueue.global(qos: .userInitiated).async { [weak self] in
                guard let self = self else { return }
                let out = self.runPython(self.cfg.remPy, [cmd] + args)
                let trimmed = out.trimmingCharacters(in: .whitespacesAndNewlines)
                let isErr = trimmed.hasPrefix("{") && trimmed.contains("\"error\"")
                let lists = self.fetchTodosDict()
                let doneList = reloadDone ? self.fetchDoneList() : nil
                DispatchQueue.main.async {
                    self.lastObservedTodosMtime = self.currentTodosMtime()
                    var patch: [String: Any] = ["lists": lists]
                    if let d = doneList { patch["doneItems"] = d }
                    if refocusNew { patch["refocusNewInput"] = true }
                    if isErr {
                        patch["toast"] = "操作失败：\(trimmed)"
                    } else if !toast.isEmpty {
                        patch["toast"] = toast
                    }
                    self.pushState(patch)
                    if !isErr, let al = afterLaunch, let t = al["target"], let p = al["prompt"] {
                        self.launchAi(target: t, prompt: p)
                    }
                }
            }

        case "loadDone":
            DispatchQueue.global(qos: .userInitiated).async { [weak self] in
                guard let self = self else { return }
                let doneList = self.fetchDoneList()
                DispatchQueue.main.async {
                    self.pushState(["doneItems": doneList])
                }
            }

        case "loadWxSessions":
            DispatchQueue.global(qos: .userInitiated).async { [weak self] in
                guard let self = self else { return }
                let doc = self.fetchWxDoctor()
                let sessions = self.fetchWxSessions()
                let avatars = self.loadWxAvatarsDict()
                DispatchQueue.main.async {
                    self.pushState([
                        "wxChatCount": doc.chats,
                        "wxMsgCount": doc.msgs,
                        "wxSessions": sessions,
                        "wxAvatars": avatars
                    ])
                }
            }

        case "searchWx":
            let kw = (body["keyword"] as? String) ?? ""
            DispatchQueue.global(qos: .userInitiated).async { [weak self] in
                guard let self = self else { return }
                let hits = self.fetchWxHits(args: ["search", kw, "--limit", "60"], arrayKey: "hits")
                DispatchQueue.main.async {
                    self.pushState(["wxHits": hits])
                }
            }

        case "scanWxPromises":
            DispatchQueue.global(qos: .userInitiated).async { [weak self] in
                guard let self = self else { return }
                let hits = self.fetchWxHits(args: ["promises", "--limit", "60"], arrayKey: "candidates")
                DispatchQueue.main.async {
                    self.pushState(["wxHits": hits])
                }
            }

        case "syncChats":
            let isQuick = (body["quick"] as? Bool) ?? false
            if isQuick {
                performQuickWeChatSync(silent: false)
                return
            }
            if isSyncingChat {
                pushToast("正在后台同步中，请稍候...")
                return
            }
            let syncScript = "\((cfg.remPy as NSString).deletingLastPathComponent)/daily_auto_sync.sh"
            if !FileManager.default.fileExists(atPath: syncScript) {
                pushToast("未找到同步脚本：\(syncScript)")
                return
            }
            isSyncingChat = true
            pushState([
                "isSyncingChat": true,
                "toast": "已开始后台同步微信与 QQ 最新数据，完成后自动刷新..."
            ])
            DispatchQueue.global(qos: .userInitiated).async { [weak self] in
                guard let self = self else { return }
                let res = self.runProcess(executable: "/bin/sh", args: [syncScript, "--skip-briefing"], timeoutSec: 300)
                let msg = res.timedOut
                    ? "同步超过 5 分钟，已中止（详情见 backups/daily_sync.log）"
                    : self.describeSyncResult(stdout: res.stdout, exitCode: res.exitCode)
                let doc = self.fetchWxDoctor()
                let sessions = self.fetchWxSessions()
                let avatars = self.loadWxAvatarsDict()
                DispatchQueue.main.async {
                    self.isSyncingChat = false
                    self.pushState([
                        "isSyncingChat": false,
                        "wxChatCount": doc.chats,
                        "wxMsgCount": doc.msgs,
                        "wxSessions": sessions,
                        "wxAvatars": avatars,
                        "toast": msg
                    ])
                }
            }

        case "loadBriefingDrawer":
            let snap = (body["snapId"] as? String) ?? ""
            DispatchQueue.global(qos: .userInitiated).async { [weak self] in
                guard let self = self else { return }
                let b = self.readBriefingPayload(targetSnap: snap)
                let dig = self.fetchBriefingDigest(cmdArgs: ["mark-read", snap])
                DispatchQueue.main.async {
                    self.pushState([
                        "drawerBriefing": [
                            "id": b["briefingDate"] ?? snap,
                            "md": b["briefingText"] ?? ""
                        ],
                        "briefingDigest": dig
                    ])
                }
            }

        case "markBriefingRead":
            let snap = (body["snapId"] as? String) ?? ""
            DispatchQueue.global(qos: .userInitiated).async { [weak self] in
                guard let self = self else { return }
                let dig = self.fetchBriefingDigest(cmdArgs: ["mark-read", snap])
                DispatchQueue.main.async {
                    self.pushState(["briefingDigest": dig, "toast": "已标为已读"])
                }
            }

        case "markAllBriefingsRead":
            DispatchQueue.global(qos: .userInitiated).async { [weak self] in
                guard let self = self else { return }
                let dig = self.fetchBriefingDigest(cmdArgs: ["mark-all-read"])
                DispatchQueue.main.async {
                    self.pushState(["briefingDigest": dig, "toast": "✅ 所有未读简报已标为已读"])
                }
            }

        case "dismissFollowup":
            let fid = (body["followupId"] as? String) ?? ""
            DispatchQueue.global(qos: .userInitiated).async { [weak self] in
                guard let self = self else { return }
                let dig = self.fetchBriefingDigest(cmdArgs: ["dismiss-followup", fid])
                DispatchQueue.main.async {
                    self.pushState(["briefingDigest": dig, "toast": "已从跟进池移除"])
                }
            }

        case "loadBriefing":
            let snap = body["snapId"] as? String
            let payload = readBriefingPayload(targetSnap: snap)
            pushState(payload)

        case "generateBriefing":
            if isGeneratingBriefing {
                pushToast("AI 正在后台生成简报，请稍候...")
                return
            }
            let brfPy = "\((cfg.remPy as NSString).deletingLastPathComponent)/daily_briefing.py"
            if !FileManager.default.fileExists(atPath: brfPy) {
                pushToast("未找到简报脚本：\(brfPy)")
                return
            }
            isGeneratingBriefing = true
            pushState([
                "isGeneratingBriefing": true,
                "toast": "已开始后台生成 AI 简报（约 30-60 秒），完成后自动展示..."
            ])
            DispatchQueue.global(qos: .userInitiated).async { [weak self] in
                guard let self = self else { return }
                let out = self.runPython(brfPy, [], timeoutSec: 360)
                let ok = out.contains("\"ok\": true")
                let dig = self.fetchBriefingDigest()
                DispatchQueue.main.async {
                    self.isGeneratingBriefing = false
                    var patch = self.readBriefingPayload(targetSnap: nil)
                    patch["briefingDigest"] = dig
                    patch["isGeneratingBriefing"] = false
                    patch["toast"] = ok ? "✅ 新简报已生成并同步沉淀到资源库" : "简报已刷新（如 AI 未就绪请查看简报顶部提示）"
                    self.pushState(patch)
                }
            }

        case "setBgEngine":
            guard let engine = body["engine"] as? String else { return }
            let label = (body["label"] as? String) ?? engine
            cfg.bgAiEngine = engine
            let gwPy = "\((cfg.remPy as NSString).deletingLastPathComponent)/ai_gateway.py"
            DispatchQueue.global(qos: .userInitiated).async { [weak self] in
                guard let self = self else { return }
                _ = self.runPython(gwPy, ["set-bg", engine])
                DispatchQueue.main.async {
                    self.pushState([
                        "cfg": self.cfg.toFrontendDict(),
                        "toast": "简报引擎已切换为：\(label)"
                    ])
                }
            }

        default:
            break
        }
    }
}

// MARK: - Single Instance Lock & Main Entrypoint

private var globalLockFd: Int32 = -1

private func acquireSingleInstanceLock() -> Bool {
    let lockDir = (NSHomeDirectory() as NSString).appendingPathComponent(".quadrant_workbench")
    try? FileManager.default.createDirectory(atPath: lockDir, withIntermediateDirectories: true)
    let lockPath = (lockDir as NSString).appendingPathComponent("widget.lock")
    let fd = open(lockPath, O_CREAT | O_RDWR, 0o600)
    if fd < 0 { return true }
    if flock(fd, LOCK_EX | LOCK_NB) != 0 {
        close(fd)
        return false
    }
    globalLockFd = fd
    return true
}

if !acquireSingleInstanceLock() {
    DistributedNotificationCenter.default().postNotificationName(
        NSNotification.Name("com.quadrant.workbench.show"),
        object: nil,
        userInfo: nil,
        deliverImmediately: true
    )
    exit(0)
}

let app = NSApplication.shared
app.setActivationPolicy(.regular)
let delegate = AppController()
app.delegate = delegate
app.run()
