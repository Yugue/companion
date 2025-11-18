import Foundation
import AVFoundation

struct Arguments {
    var voice: String = "Samantha"
    var text: String = ""
    var warmup: Bool = false

    init() {
        var iterator = CommandLine.arguments.dropFirst().makeIterator()
        while let arg = iterator.next() {
            switch arg {
            case "--voice":
                if let value = iterator.next() {
                    voice = value
                }
            case "--text":
                if let value = iterator.next() {
                    text = value
                }
            case "--warmup":
                warmup = true
            default:
                continue
            }
        }
    }
}

class SpeechDelegate: NSObject, AVSpeechSynthesizerDelegate {
    private(set) var finished = false

    func speechSynthesizer(_ synthesizer: AVSpeechSynthesizer, didFinish utterance: AVSpeechUtterance) {
        finished = true
    }

    func speechSynthesizer(_ synthesizer: AVSpeechSynthesizer, didCancel utterance: AVSpeechUtterance) {
        finished = true
    }
}

let args = Arguments()
let textToSpeak = args.text.isEmpty ? (args.warmup ? "Prewarming voice." : "No text provided.") : args.text

let utterance = AVSpeechUtterance(string: textToSpeak)
let availableVoices = AVSpeechSynthesisVoice.speechVoices()

if let match = availableVoices.first(where: { $0.name == args.voice || $0.identifier == args.voice }) {
    utterance.voice = match
} else if let fallback = AVSpeechSynthesisVoice(language: "en-US") {
    utterance.voice = fallback
}

utterance.rate = AVSpeechUtteranceDefaultSpeechRate
utterance.preUtteranceDelay = 0.0
utterance.postUtteranceDelay = 0.0
utterance.volume = args.warmup ? 0.0 : 1.0

let synthesizer = AVSpeechSynthesizer()
let delegate = SpeechDelegate()
synthesizer.delegate = delegate
synthesizer.speak(utterance)

let runLoop = RunLoop.current
while !delegate.finished {
    _ = runLoop.run(mode: .default, before: Date(timeIntervalSinceNow: 0.05))
}

