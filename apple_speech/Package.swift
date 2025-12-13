// swift-tools-version:5.9
import PackageDescription

let package = Package(
    name: "AppleSpeechService",
    platforms: [
        .macOS(.v13)
    ],
    targets: [
        .executableTarget(
            name: "AppleSpeechService",
            path: "Sources"
        )
    ]
)
